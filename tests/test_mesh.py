"""Forensic security & resilience tests for deploy/bigbang-mesh.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

_MESH_PATH = Path(__file__).resolve().parent.parent / "deploy" / "bigbang-mesh.py"
_SPEC = importlib.util.spec_from_file_location("bigbang_mesh", _MESH_PATH)
assert _SPEC and _SPEC.loader
mesh = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mesh)


def test_mesh_validation_rejects_unsafe_inputs():
    assert mesh._validate_token("alpha", "tier") == "alpha"
    assert mesh._validate_branch("claude/forensic-hardening") == "claude/forensic-hardening"

    for bad in ("main\nrm -rf /", "bad;id", "../etc", "has space", "$(whoami)"):
        with pytest.raises(ValueError):
            mesh._validate_token(bad, "role")
        with pytest.raises(ValueError):
            mesh._validate_branch(bad)

    with pytest.raises(ValueError):
        mesh._validate_description("good\nExecStart=/bin/sh")
    assert mesh._escape_systemd_value("100% safe %i") == "100%% safe %%i"


def test_install_persistent_service_escapes_percent_and_quotes_args(monkeypatch):
    captured: list[list[str]] = []
    unit_bodies: list[str] = []

    def _fake_run(cmd, check=True, capture=True):
        captured.append(cmd)
        if cmd[:2] == ["sudo", "install"]:
            unit_bodies.append(Path(cmd[-2]).read_text(encoding="utf-8"))
        return ""

    monkeypatch.setattr(mesh, "run_cmd", _fake_run)
    mesh._install_persistent_service(
        "bigbang-synapse-a-to-b",
        "Relay 100% safe",
        ["/usr/bin/python3", "/opt/mesh.py", "relay-loop", "a", "b", "--tag", "50%"],
    )
    assert len(unit_bodies) == 1
    body = unit_bodies[0]
    assert "Description=Relay 100%% safe\n" in body
    assert "50%%" in body
    assert ["sudo", "systemctl", "enable", "--now", "bigbang-synapse-a-to-b.service"] in captured


def test_provision_keys_uses_private_tempfile_and_cleans_up(monkeypatch, tmp_path):
    created_paths: list[Path] = []

    monkeypatch.setattr(
        mesh,
        "get_incus_containers",
        lambda: [{"name": "bb-alpha-sentinel", "status": "Running"}],
    )
    monkeypatch.setattr(mesh, "_load_peer_secrets", lambda _p=None: {})

    def _fake_run(cmd, check=True, capture=True):
        if cmd[:2] == ["sudo", "install"]:
            src = Path(cmd[-2])
            created_paths.append(src)
            assert src.name != "peer_secrets.json.tmp"
            assert (src.stat().st_mode & 0o777) == 0o600
        elif cmd[:2] == ["incus", "file"]:
            raise RuntimeError("simulated push failure")
        return ""

    monkeypatch.setattr(mesh, "run_cmd", _fake_run)
    with pytest.raises(RuntimeError, match="simulated push failure"):
        mesh.cmd_provision_keys(SimpleNamespace())

    assert len(created_paths) == 1
    assert not created_paths[0].exists()
    assert not Path("/tmp/peer_secrets.json.tmp").exists()
