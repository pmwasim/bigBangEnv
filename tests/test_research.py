"""Tests for Phase 1 Research Capability, Sandboxed Read-Only Tools, and Role-Based Model Routing."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from bigbang.brains import ROLE_MODELS, BrainUnavailable, RemoteBrain, model_for_role
from bigbang.cli import main as cli_main
from bigbang.observatory import ObservatoryBackend
from bigbang.organs_tools import ToolOrganRegistry
from bigbang.research import run_research


def _make_mock_llm_server(reply_payload: dict) -> HTTPServer:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length", "0"))
            raw_req = json.loads(self.rfile.read(n).decode("utf-8"))
            self.server.last_model = raw_req.get("model")  # type: ignore[attr-defined]
            body = json.dumps({
                "choices": [{"message": {"content": json.dumps(reply_payload)}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50},
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return HTTPServer(("127.0.0.1", 0), _Handler)


def test_role_models_and_routing() -> None:
    for fast in ("sentinel", "triage", "executor", "general"):
        assert ROLE_MODELS[fast] == "qwen2.5:1.5b"
        assert model_for_role(fast) == "qwen2.5:1.5b"
    for deep in ("scout", "weaver", "planner", "auditor", "arbiter"):
        assert ROLE_MODELS[deep] == "qwen2.5:7b"
        assert model_for_role(deep) == "qwen2.5:7b"
    for coder_role in ("artisan", "coder"):
        assert ROLE_MODELS[coder_role] == "qwen2.5-coder:7b"
        assert model_for_role(coder_role) == "qwen2.5-coder:7b"
    assert model_for_role("scout", override="qwen2.5:14b") == "qwen2.5:14b"


def test_sandboxed_eyes_tools_block_traversal_symlinks_and_secrets(tmp_path: Path) -> None:
    ws = tmp_path / "workspace"
    ws.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("TOP_SECRET_OUTSIDE", encoding="utf-8")

    (ws / "src").mkdir()
    (ws / "src" / "world_note.py").write_text(
        "def energy_cycle():\n    return 'harmonic resonance'\n",
        encoding="utf-8",
    )
    # Secret files that must NEVER be listed, searched, or read
    (ws / ".env").write_text("API_KEY=do_not_leak", encoding="utf-8")
    (ws / "cert.pem").write_text("PRIVATE CERT", encoding="utf-8")
    (ws / "auth.key").write_text("PRIVATE KEY", encoding="utf-8")
    (ws / "my_secret.txt").write_text("SECRET_NEEDLE", encoding="utf-8")
    (ws / "api_token.json").write_text('{"token": "SECRET_NEEDLE"}', encoding="utf-8")
    # Symlink escaping workspace root
    escape_link = ws / "escape_link.txt"
    escape_link.symlink_to(outside)

    tools = ToolOrganRegistry.from_anatomy_dict(None, role="scout")

    listed = tools.run_tool("eyes", "list_workspace_files", root_dir=str(ws))
    assert listed["ok"] is True
    assert listed["files"] == ["src/world_note.py"]

    # Search ignores secrets and finds safe source code
    found = tools.run_tool("eyes", "search_code", root_dir=str(ws), query="harmonic")
    assert found["ok"] is True
    assert len(found["matches"]) == 1
    assert found["matches"][0]["path"] == "src/world_note.py"
    secret_hit = tools.run_tool("eyes", "search_code", root_dir=str(ws), query="SECRET_NEEDLE")
    assert secret_hit["matches"] == []

    # Direct traversal / symlink / secret reads are blocked
    for bad_path in (
        "../outside.txt",
        str(outside),
        "escape_link.txt",
        ".env",
        "cert.pem",
        "auth.key",
        "my_secret.txt",
        "api_token.json",
    ):
        r = tools.run_tool("eyes", "read_excerpt", root_dir=str(ws), rel_path=bad_path)
        assert r["ok"] is False, f"expected blocked read for {bad_path}"

    # Valid bounded excerpt succeeds
    ok_read = tools.run_tool(
        "eyes", "read_excerpt", root_dir=str(ws), rel_path="src/world_note.py", start_line=1, max_lines=2, max_bytes=128
    )
    assert ok_read["ok"] is True
    assert "harmonic resonance" in ok_read["content"]
    assert ok_read["start_line"] == 1


def test_remote_brain_research_and_unavailability() -> None:
    srv = _make_mock_llm_server({
        "summary": "SharedWorld regenerates zone energy per step.",
        "findings": [{"claim": "Zone reserves replenish on step", "citation": "src/bigbang/world.py:745"}],
        "gaps": ["None observed in excerpts"],
        "confidence": 0.91,
    })
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        rb = RemoteBrain(f"http://127.0.0.1:{srv.server_address[1]}", model="qwen2.5:1.5b")
        res = rb.research(
            "How does zone energy regenerate?",
            [{"path": "src/bigbang/world.py", "line": 745, "excerpt": "zone.energy_reserve += regen"}],
            model="qwen2.5:7b",
        )
        assert res["model"] == "qwen2.5:7b"
        assert getattr(srv, "last_model", None) == "qwen2.5:7b"
        assert res["confidence"] == 0.91
        assert res["findings"][0]["citation"] == "src/bigbang/world.py:745"
    finally:
        srv.shutdown()
        srv.server_close()

    # Unreachable endpoint raises BrainUnavailable
    dead = RemoteBrain("http://127.0.0.1:1", model="qwen2.5:7b", timeout=0.4)
    with pytest.raises(BrainUnavailable):
        dead.research("Anything?", [])


def test_run_research_remote_and_deterministic_fallback(tmp_path: Path) -> None:
    ws = tmp_path / "repo"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "energy.py").write_text(
        "def zone_energy_flow(reserve: float) -> float:\n    return reserve + 10.0\n",
        encoding="utf-8",
    )

    # 1. Deterministic fallback when RemoteBrain raises BrainUnavailable
    dead_brain = RemoteBrain("http://127.0.0.1:1", model="qwen2.5:7b", timeout=0.3)
    brief = run_research(
        "How does zone energy flow work?",
        root_dir=ws,
        role="scout",
        brain=dead_brain,
    )
    assert brief["target_model"] == "qwen2.5:7b"
    assert brief["synthesis_mode"] == "deterministic"
    assert len(brief["findings"]) >= 1
    assert any("src/energy.py:" in f["citation"] for f in brief["findings"])
    assert brief["organs"]["eyes"]["invocations"] >= 2
    assert brief["organs"]["tongue"]["invocations"] == 1

    # 2. Remote synthesis succeeds when LLM server responds
    srv = _make_mock_llm_server({
        "summary": "Zone energy flow increases reserve by 10.0.",
        "findings": [{"claim": "zone_energy_flow adds 10.0", "citation": "src/energy.py:1"}],
        "gaps": [],
        "confidence": 0.93,
    })
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        live_brain = RemoteBrain(f"http://127.0.0.1:{srv.server_address[1]}", model="qwen2.5:1.5b")
        live_brief = run_research(
            "How does zone energy flow work?",
            root_dir=ws,
            role="planner",
            brain=live_brain,
        )
        assert live_brief["target_model"] == "qwen2.5:7b"
        assert live_brief["model_used"] == "qwen2.5:7b"
        assert live_brief["synthesis_mode"] == "remote"
        assert live_brief["confidence"] == 0.93
    finally:
        srv.shutdown()
        srv.server_close()


def test_cli_research_and_observatory_pulse_research(tmp_path: Path, capsys) -> None:
    ws = tmp_path / "mini"
    ws.mkdir()
    (ws / "README.md").write_text("# Living Sanctuary\nSharedWorld tracks cosmic weather.\n", encoding="utf-8")

    out_file = tmp_path / "brief.json"
    rc = cli_main([
        "research",
        "--question", "How does SharedWorld track cosmic weather?",
        "--root", str(ws),
        "--role", "scout",
        "--out", str(out_file),
    ])
    assert rc == 0
    assert out_file.exists()
    written = json.loads(out_file.read_text(encoding="utf-8"))
    assert written["target_model"] == "qwen2.5:7b"
    assert written["evidence_count"] >= 1
    assert json.loads(capsys.readouterr().out)["role"] == "scout"

    backend = ObservatoryBackend(demo=True)
    res = backend.pulse(kind="research", zone="beta-sector", spark="How does AgentCell use ToolOrganRegistry?")
    assert res["ok"] is True
    assert res["kind"] == "research"
    rb = res["research_brief"]
    assert rb["target_model"] == "qwen2.5:7b"
    assert len(rb["findings"]) >= 1
    assert any(":" in f["citation"] for f in rb["findings"])

    uni = backend.get_universe()
    assert len(uni["world"]["research_briefs"]) >= 1
