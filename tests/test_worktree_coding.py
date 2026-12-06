"""Tests for Phase 5: Isolated Git Worktree Coding & Diff Approval Workflow."""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.request
from pathlib import Path

from bigbang.cli import build_parser, main as cli_main
from bigbang.observatory import ObservatoryBackend, make_observatory_server
from bigbang.operations import OperationsQueue
from bigbang.signal import Trust
from bigbang.worktree_coding import cleanup_worktree, commit_worktree_change, run_worktree_code


def _init_temp_git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    (repo / "app.py").write_text("def greet() -> str:\n    return 'hello'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def test_worktree_code_isolates_main_and_commits_on_approve(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path)
    rep = run_worktree_code(
        "Create a small helper module in app",
        repo_dir=repo,
        keep_worktree=True,
    )
    assert rep["verification"]["passed"] is True
    assert rep["branch"].startswith("bigbang/wt/")
    assert len(rep["changed_files"]) >= 1
    assert rep["git_diff"]
    # Main working tree must remain completely untouched
    status_main = subprocess.run(["git", "status", "--short"], cwd=repo, capture_output=True, text=True, check=True)
    assert status_main.stdout.strip() == ""

    q = OperationsQueue()
    prop = q.propose(
        f"Commit {rep['branch']}",
        "worktree_commit",
        rep["branch"],
        rationale="Verified in isolated worktree",
        payload=rep,
    )
    res = q.approve(
        prop.op_id,
        executor=lambda p: commit_worktree_change(
            p.payload["repo_dir"], p.payload["worktree_dir"], p.payload["branch"], message=p.title
        ),
        owner_trust=Trust.OWNER,
    )
    assert res["ok"] is True
    assert res["status"] == "executed"
    assert res["proposal"]["outcome"]["branch"] == rep["branch"]
    assert res["proposal"]["outcome"]["commit"]
    assert not Path(rep["worktree_dir"]).exists()


def test_worktree_reject_cleans_up_branch_and_dir(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path)
    rep = run_worktree_code("Add helper to discard", repo_dir=repo, keep_worktree=True)
    assert Path(rep["worktree_dir"]).exists()
    cl = cleanup_worktree(repo, rep["worktree_dir"], branch=rep["branch"], delete_branch=True)
    assert cl["ok"] is True
    assert cl["worktree_removed"] is True
    assert cl["branch_deleted"] is True


def test_observatory_worktree_pulse_queues_diff_proposal(tmp_path: Path, monkeypatch) -> None:
    repo = _init_temp_git_repo(tmp_path)
    b = ObservatoryBackend(demo=True)
    # Point candidate repo lookup / cwd at temp git repo so main workspace stays clean
    monkeypatch.chdir(repo)
    import bigbang.observatory as obs_mod
    monkeypatch.setattr(obs_mod, "__file__", str(tmp_path / "fake" / "src" / "bigbang" / "observatory.py"))

    srv = make_observatory_server(b, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=json.dumps({"zone": "hub", "kind": "worktree_code", "spark": "Add helper utility"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        assert res["ok"] is True
        assert res["kind"] == "worktree_code"
        prop = res["ops_proposal"]
        assert prop["action_kind"] == "worktree_commit"
        assert prop["status"] == "pending_approval"
        assert prop["payload"]["git_diff"]

        # Reject cleanly via /api/pulse
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=json.dumps({"zone": "hub", "kind": "ops_reject", "op_id": prop["op_id"], "spark": "Discard test diff"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req2, timeout=10) as resp2:
            rej = json.loads(resp2.read().decode("utf-8"))
        assert rej["ops_result"]["status"] == "rejected"
    finally:
        srv.shutdown()
        srv.server_close()
        b.memory.close()


def test_cli_worktree_subcommand(tmp_path: Path, capsys) -> None:
    repo = _init_temp_git_repo(tmp_path)
    args = build_parser().parse_args(["worktree", "--goal", "CLI helper", "--repo", str(repo), "--cleanup"])
    assert args.cleanup is True
    rc = cli_main(["worktree", "--goal", "CLI helper", "--repo", str(repo), "--cleanup"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cleaned_up"] is True
    assert out["verification"]["passed"] is True
