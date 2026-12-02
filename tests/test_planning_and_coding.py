"""Tests for Phase 2 Planning, Sandboxed Coding, Allowlisted Verification, and Auto-Rollback."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from bigbang.brains import ROLE_MODELS, BrainUnavailable, RemoteBrain, model_for_role
from bigbang.cli import main as cli_main
from bigbang.coding import run_plan_and_code
from bigbang.observatory import ObservatoryBackend
from bigbang.organs_tools import ToolOrganRegistry
from bigbang.planning import create_plan


def _make_router_llm_server(responses: list[dict]) -> HTTPServer:
    idx_box = {"i": 0}
    seen_models: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length", "0"))
            raw_req = json.loads(self.rfile.read(n).decode("utf-8"))
            seen_models.append(str(raw_req.get("model", "")))
            i = min(idx_box["i"], len(responses) - 1)
            idx_box["i"] += 1
            body = json.dumps({
                "choices": [{"message": {"content": json.dumps(responses[i])}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 40, "total_tokens": 70},
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    srv.seen_models = seen_models  # type: ignore[attr-defined]
    return srv


def test_coder_role_models_and_remote_plan_patch() -> None:
    assert ROLE_MODELS["artisan"] == "qwen2.5-coder:7b"
    assert ROLE_MODELS["coder"] == "qwen2.5-coder:7b"
    assert ROLE_MODELS["planner"] == "qwen2.5:7b"
    assert model_for_role("artisan") == "qwen2.5-coder:7b"
    assert model_for_role("planner") == "qwen2.5:7b"

    srv = _make_router_llm_server([
        {
            "summary": "Add greet helper in app.py",
            "steps": [{"id": 1, "title": "Update greet", "target_file": "app.py", "action": "edit", "acceptance": "pytest passes"}],
            "risk": 0.15,
            "confidence": 0.89,
        },
        {
            "rel_path": "app.py",
            "action": "edit",
            "target": "return 'hi'",
            "replacement": "return 'hello'",
            "rationale": "Say hello",
        },
    ])
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        rb = RemoteBrain(f"http://127.0.0.1:{srv.server_address[1]}", model="qwen2.5:7b")
        p = rb.plan("Update greet", [{"path": "app.py", "line": 1, "excerpt": "def greet(): return 'hi'"}], model="qwen2.5:7b")
        assert p["model"] == "qwen2.5:7b"
        assert len(p["steps"]) == 1
        patch = rb.generate_patch(p["steps"][0], "def greet():\n    return 'hi'\n", model="qwen2.5-coder:7b")
        assert patch["model"] == "qwen2.5-coder:7b"
        assert patch["replacement"] == "return 'hello'"
        assert srv.seen_models == ["qwen2.5:7b", "qwen2.5-coder:7b"]  # type: ignore[attr-defined]
    finally:
        srv.shutdown()
        srv.server_close()

    dead = RemoteBrain("http://127.0.0.1:1", timeout=0.3)
    with pytest.raises(BrainUnavailable):
        dead.plan("goal", [])
    with pytest.raises(BrainUnavailable):
        dead.generate_patch({"title": "x"}, "code")


def test_sandboxed_hands_tools_block_unsafe_paths_and_commands(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    (ws / "link.py").symlink_to(outside)

    tools = ToolOrganRegistry.from_anatomy_dict(None, role="artisan")
    for bad in ("../outside.py", str(outside), "link.py", ".git/config", ".env", "key.pem", "api.key", "secret.py", "token.txt"):
        r1 = tools.run_tool("hands", "create_file", rel_path=bad, content="bad", workspace_dir=str(ws))
        r2 = tools.run_tool("hands", "apply_edit", rel_path=bad, target="a", replacement="b", workspace_dir=str(ws))
        assert r1["ok"] is False, bad
        assert r2["ok"] is False, bad

    # Allowlist rejects shell commands
    bad_chk = tools.run_tool("hands", "run_checks", cmd_kind="bash", target_path=".", workspace_dir=str(ws))
    assert bad_chk["ok"] is False and bad_chk["passed"] is False


def test_coding_pipeline_pass_and_auto_rollback_on_failure(tmp_path: Path) -> None:
    # 1. Passing edit + pytest verification
    ws_ok = tmp_path / "ws_ok"
    (ws_ok / "tests").mkdir(parents=True)
    (ws_ok / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (ws_ok / "tests" / "test_calc.py").write_text(
        "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    ok_res = run_plan_and_code(
        "Fix add(a, b) in calc.py so test_add passes",
        workspace_dir=ws_ok,
        patch_spec={
            "rel_path": "calc.py",
            "action": "edit",
            "target": "return a - b",
            "replacement": "return a + b",
            "rationale": "Use addition",
        },
    )
    assert ok_res["passed"] is True
    assert ok_res["verification"]["passed"] is True
    assert ok_res["rolled_back"] is False
    assert "return a + b" in (ws_ok / "calc.py").read_text(encoding="utf-8")

    # 2. Failing verification triggers automatic rollback to exact original content
    ws_fail = tmp_path / "ws_fail"
    (ws_fail / "tests").mkdir(parents=True)
    original_src = "def mul(a: int, b: int) -> int:\n    return a * b\n"
    (ws_fail / "calc.py").write_text(original_src, encoding="utf-8")
    (ws_fail / "tests" / "test_calc.py").write_text(
        "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
        "from calc import mul\n\ndef test_mul():\n    assert mul(2, 3) == 6\n",
        encoding="utf-8",
    )

    fail_res = run_plan_and_code(
        "Break mul(a, b) in calc.py",
        workspace_dir=ws_fail,
        patch_spec={
            "rel_path": "calc.py",
            "action": "edit",
            "target": "return a * b",
            "replacement": "return a + b",
            "rationale": "Intentional regression",
        },
        rollback_on_fail=True,
    )
    assert fail_res["passed"] is False
    assert fail_res["verification"]["passed"] is False
    assert fail_res["rolled_back"] is True
    assert (ws_fail / "calc.py").read_text(encoding="utf-8") == original_src


def test_cli_plan_code_and_observatory_sandbox_pulse(tmp_path: Path, capsys) -> None:
    ws = tmp_path / "cli_ws"
    ws.mkdir()
    (ws / "helper.py").write_text("def ping() -> str:\n    return 'pong'\n", encoding="utf-8")

    plan_out = tmp_path / "plan.json"
    assert cli_main(["plan", "--goal", "Inspect ping helper", "--root", str(ws), "--out", str(plan_out)]) == 0
    plan_json = json.loads(plan_out.read_text(encoding="utf-8"))
    assert plan_json["target_model"] == "qwen2.5:7b"
    assert len(plan_json["steps"]) >= 1
    capsys.readouterr()

    code_out = tmp_path / "code.json"
    assert cli_main(["code", "--goal", "Verify ping helper cleanly", "--workspace", str(ws), "--out", str(code_out)]) == 0
    code_json = json.loads(code_out.read_text(encoding="utf-8"))
    assert code_json["passed"] is True
    assert code_json["coder_model"] == "qwen2.5-coder:7b"
    capsys.readouterr()

    # Observatory pulse(kind="plan") and pulse(kind="code")
    backend = ObservatoryBackend(demo=True)
    p_res = backend.pulse(kind="plan", zone="beta-sector", spark="Improve weather resilience")
    assert p_res["ok"] is True and p_res["kind"] == "plan"
    assert p_res["plan_brief"]["target_model"] == "qwen2.5:7b"

    c_res = backend.pulse(kind="code", zone="alpha-sector", spark="Add verified sandbox health note")
    assert c_res["ok"] is True and c_res["kind"] == "code"
    assert c_res["code_report"]["sandbox"] is True
    assert c_res["code_report"]["coder_model"] == "qwen2.5-coder:7b"
    assert c_res["code_report"]["verification"]["passed"] is True

    uni = backend.get_universe()
    assert len(uni["world"]["plan_briefs"]) >= 1
    assert len(uni["world"]["code_reports"]) >= 1
