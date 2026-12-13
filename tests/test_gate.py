"""The Skin's write gate on the Observatory and SharedWorld HTTP services."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from bigbang.gate import GateError, authorized, client_headers, resolve_write_token
from bigbang.observatory import ObservatoryBackend, make_observatory_server
from bigbang.world import SharedWorld, WorldClient, make_world_server


@pytest.fixture(autouse=True)
def _no_ambient_token(monkeypatch):
    monkeypatch.delenv("BIGBANG_WRITE_TOKEN", raising=False)


def _post(url, payload, headers=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def _serve(srv):
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


def test_public_bind_without_token_fails_closed():
    with pytest.raises(GateError):
        resolve_write_token("0.0.0.0", None)
    assert resolve_write_token("127.0.0.1", None) is None
    assert resolve_write_token("0.0.0.0", None, allow_open=True) is None
    assert resolve_write_token("0.0.0.0", "s3cret") == "s3cret"


def test_token_comes_from_environment(monkeypatch):
    monkeypatch.setenv("BIGBANG_WRITE_TOKEN", "from-env")
    assert resolve_write_token("0.0.0.0", None) == "from-env"
    assert client_headers() == {"Authorization": "Bearer from-env"}


def test_authorized_accepts_only_the_exact_token():
    assert authorized({}, None) is True
    assert authorized({"Authorization": "Bearer abc"}, "abc") is True
    assert authorized({"X-Bigbang-Token": "abc"}, "abc") is True
    assert authorized({"Authorization": "Bearer abd"}, "abc") is False
    assert authorized({}, "abc") is False
    assert authorized(None, "abc") is False


def test_world_server_refuses_public_bind_without_token(tmp_path):
    with pytest.raises(GateError):
        make_world_server(SharedWorld(state_path=tmp_path / "w.json"), host="0.0.0.0", port=0)


def test_world_writes_need_the_token_and_reads_stay_open(tmp_path):
    world = SharedWorld(state_path=tmp_path / "w.json")
    srv = make_world_server(world, host="127.0.0.1", port=0, write_token="t0k")
    url = _serve(srv)
    try:
        code, _ = _post(f"{url}/spawn", {"zone": "hub", "title": "[bug] x"})
        assert code == 401
        assert not world.entities
        # reads stay open
        with urllib.request.urlopen(f"{url}/world", timeout=5) as resp:
            assert resp.status == 200
        # the client carries the token and its writes land
        spawned = WorldClient(url, write_token="t0k").spawn_entity("hub", title="[bug] y")
        assert spawned["entity_id"] in world.entities
    finally:
        srv.shutdown()
        srv.server_close()


def test_observatory_pulse_needs_the_token():
    backend = ObservatoryBackend(demo=True)
    srv = make_observatory_server(backend, host="127.0.0.1", port=0, write_token="t0k")
    url = _serve(srv)
    try:
        code, body = _post(f"{url}/api/pulse", {"zone": "hub", "kind": "curiosity", "spark": "hello"})
        assert code == 401 and body["ok"] is False
        code, body = _post(
            f"{url}/api/pulse",
            {"zone": "hub", "kind": "curiosity", "spark": "hello"},
            headers={"Authorization": "Bearer t0k"},
        )
        assert code == 200
        with urllib.request.urlopen(f"{url}/api/universe", timeout=5) as resp:
            assert resp.status == 200
    finally:
        srv.shutdown()
        srv.server_close()


def test_observatory_passes_its_explicit_token_to_world_writes():
    from bigbang.observatory import ObservatoryBackend

    backend = ObservatoryBackend(world_url="http://127.0.0.1:9", world_token="s3cret")
    client = backend._world_client(1.0)
    assert client.write_token == "s3cret" and client.timeout == 1.0
    assert ObservatoryBackend(world_url="http://127.0.0.1:9")._world_client(1.0).write_token is None
