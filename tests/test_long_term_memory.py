"""Tests for Phase 4: Persistent Long-Term Memory (SQLite FTS5) & Postmortem Learning."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

from bigbang.cli import build_parser, main as cli_main
from bigbang.long_term_memory import LongTermMemory
from bigbang.observatory import ObservatoryBackend, make_observatory_server
from bigbang.planning import create_plan
from bigbang.research import run_research


def test_long_term_memory_persists_and_searches_fts5(tmp_path: Path) -> None:
    db_file = tmp_path / "memory.db"
    mem = LongTermMemory(db_file)
    mem.record("research", "Inspect AgentCell tools", "Eyes and Tongue tools are bounded.", tags=["scout"])
    mem.record("postmortem", "Postmortem op-9", "Disk threshold spike triggered rollback.", outcome="rolled_back", tags=["ops"])
    mem.close()

    # Re-open from disk to prove restart persistence
    mem2 = LongTermMemory(db_file)
    try:
        st = mem2.stats()
        assert st["total_count"] == 2
        assert st["by_kind"] == {"research": 1, "postmortem": 1}

        hits = mem2.search("rollback threshold")
        assert len(hits) >= 1
        assert hits[0]["kind"] == "postmortem"
        assert hits[0]["outcome"] == "rolled_back"
    finally:
        mem2.close()


def test_research_and_plan_recall_postmortems(tmp_path: Path) -> None:
    db_file = tmp_path / "learn.db"
    mem = LongTermMemory(db_file)
    try:
        mem.record(
            "postmortem",
            "Postmortem observatory restart",
            "Restarting observatory during disk storm failed post-check and rolled back.",
            outcome="rolled_back",
            tags=["observatory", "storm"],
            payload={"op_id": "op-77", "cause": "disk storm", "rollback_ok": True},
        )
        repo_root = Path(__file__).resolve().parents[1]
        brief = run_research("How to handle observatory disk storm?", root_dir=repo_root, memory=mem)
        assert len(brief["recalled_memories"]) >= 1
        assert any(m["kind"] == "postmortem" for m in brief["recalled_memories"])

        plan = create_plan("Improve observatory disk storm resilience", root_dir=repo_root, memory=mem)
        assert len(plan["memory_warnings"]) >= 1
        assert mem.stats()["by_kind"]["plan"] >= 1
    finally:
        mem.close()


def test_observatory_memory_hydration_and_pulse_search(tmp_path: Path) -> None:
    db_file = tmp_path / "obs_mem.db"
    b1 = ObservatoryBackend(demo=True, memory_db_path=db_file)
    try:
        r1 = b1.pulse(zone="frontier", spark="How does LifecycleCell age organisms?", kind="research")
        assert r1["ok"] is True
        p1 = b1.pulse(zone="hub", spark="cleanup_issues: Clean old test queue", kind="ops_propose")
        assert p1["ok"] is True
        assert b1.memory.stats()["by_kind"]["research"] >= 1
    finally:
        b1.memory.close()

    # Recreate ObservatoryBackend pointing to same SQLite DB -> hydrates previous briefs & exposes memory_stats
    b2 = ObservatoryBackend(demo=True, memory_db_path=db_file)
    srv = make_observatory_server(b2, host="127.0.0.1", port=0)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/universe", timeout=5) as resp:
            uni = json.loads(resp.read().decode("utf-8"))
        assert uni["world"]["memory_stats"]["total_count"] >= 1
        assert len(uni["world"]["research_briefs"]) >= 1

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/pulse",
            data=json.dumps({"zone": "hub", "kind": "memory_search", "spark": "LifecycleCell"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        assert res["ok"] is True
        assert res["kind"] == "memory_search"
        assert len(res["memory_hits"]) >= 1
    finally:
        srv.shutdown()
        srv.server_close()
        b2.memory.close()


def test_cli_memory_subcommand(tmp_path: Path, capsys) -> None:
    db_file = tmp_path / "cli_mem.db"
    mem = LongTermMemory(db_file)
    mem.record("code", "Sandbox helper", "Added verified helper module", outcome="passed")
    mem.close()

    args = build_parser().parse_args(["memory", "search", "--db", str(db_file), "--query", "Sandbox"])
    assert args.action == "search"
    rc = cli_main(["memory", "search", "--db", str(db_file), "--query", "Sandbox"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["hits"]) == 1
    assert out["stats"]["total_count"] == 1
