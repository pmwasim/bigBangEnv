"""Tests for RemoteBrain and remote LLM ladder wiring in make_brain."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bigbang.apps.caretaker import LABELS
from bigbang.brains import BrainUnavailable, CascadeBrain, RemoteBrain, make_brain


def _start_mock_llm(handler_fn):
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            code, payload = handler_fn(self.path, body)
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_remote_brain_classify_and_error_handling():
    seen_requests: list[tuple[str, dict]] = []
    mode = {"behavior": "ok"}

    def _handler(path, body):
        seen_requests.append((path, body))
        if mode["behavior"] == "ok":
            return 200, {
                "choices": [{"message": {"content": json.dumps({"label": "feature", "summary": "new request"})}}],
                "usage": {"prompt_tokens": 400, "completion_tokens": 100},
            }
        if mode["behavior"] == "bad_label":
            return 200, {"choices": [{"message": {"content": json.dumps({"label": "close_all", "summary": "bad"})}}]}
        if mode["behavior"] == "bad_json":
            return 200, {"choices": [{"message": {"content": "not json at all"}}]}
        return 500, {"error": "boom"}

    srv, url = _start_mock_llm(_handler)
    try:
        brain = RemoteBrain(url, model="qwen2.5:1.5b", timeout=3.0, units_per_1k_tokens=0.5)
        thought = brain.classify("Please add GPU telemetry", "Supports GTX 1070", LABELS)
        assert thought.label == "feature"
        assert thought.summary == "new request"
        assert thought.cost == 0.25
        assert seen_requests[0][0] == "/v1/chat/completions"
        assert seen_requests[0][1]["response_format"] == {"type": "json_object"}
        assert seen_requests[0][1]["model"] == "qwen2.5:1.5b"

        for bad_mode in ("bad_label", "bad_json", "http_error"):
            mode["behavior"] = bad_mode
            with pytest.raises(BrainUnavailable):
                brain.classify("t", "b", LABELS)
    finally:
        srv.shutdown()
        srv.server_close()

    with pytest.raises(BrainUnavailable):
        RemoteBrain("http://127.0.0.1:9", timeout=0.5).classify("t", "b", LABELS)


def test_make_brain_free_and_cascade_prepend_remote_via_env_and_kwarg(monkeypatch, tmp_path: Path):
    calls = {"count": 0}

    def _handler(_path, body):
        calls["count"] += 1
        return 200, {
            "choices": [{"message": {"content": json.dumps({"label": "docs", "summary": f"via {body['model']}"})}}],
            "usage": {"total_tokens": 200},
        }

    srv, url = _start_mock_llm(_handler)
    try:
        monkeypatch.setenv("BIGBANG_LLM_URL", url)
        monkeypatch.setenv("BIGBANG_LLM_MODEL", "qwen2.5:3b")

        cache_file = tmp_path / "answers.jsonl"
        brain = make_brain("free", cache=cache_file)
        assert isinstance(brain, CascadeBrain)
        assert brain.brains[0].name == "cached:remote:qwen2.5:3b"

        t1 = brain.classify("Typo in guide", "Check line 12", LABELS)
        t2 = brain.classify("Typo in guide", "Check line 12", LABELS)
        assert t1.label == "docs" and t1.summary == "via qwen2.5:3b"
        assert t2.label == "docs"
        assert calls["count"] == 1  # second call hit CachedBrain

        # Explicit llm_url kwarg also works on cascade
        monkeypatch.delenv("BIGBANG_LLM_URL", raising=False)
        monkeypatch.delenv("BIGBANG_LLM_MODEL", raising=False)
        cascade = make_brain("cascade", cache=tmp_path / "c2.jsonl", llm_url=url, model="qwen2.5:1.5b")
        assert isinstance(cascade, CascadeBrain)
        assert cascade.brains[0].name == "cached:remote:qwen2.5:1.5b"
    finally:
        srv.shutdown()
        srv.server_close()
