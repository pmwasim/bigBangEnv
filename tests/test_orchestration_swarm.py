from __future__ import annotations

import pytest

from bigbang.cli import main as cli_main
from bigbang.observatory import ObservatoryBackend
from bigbang.orchestration import (
    ExecutionGraph,
    GraphNode,
    SwarmCoordinator,
    TEAM_ROLES,
    NESTED_GUARD,
    build_sdlc_graph,
    make_test_stage_handler,
)


def test_execution_graph_cycle_detection_and_missing_dep() -> None:
    g = ExecutionGraph(goal="cycle check")
    g.add_node(GraphNode(node_id="a", stage="research", role="architect", depends_on=("b",)))
    g.add_node(GraphNode(node_id="b", stage="plan", role="architect", depends_on=("a",)))
    with pytest.raises(ValueError, match="cycle"):
        g.validate()

    g2 = ExecutionGraph(goal="missing dep")
    g2.add_node(GraphNode(node_id="a", stage="plan", role="architect", depends_on=("nope",)))
    with pytest.raises(ValueError, match="missing node"):
        g2.validate()


def test_full_sdlc_swarm_loop_completes_all_stages_and_spans() -> None:
    coord = SwarmCoordinator()
    res = coord.run_loop(goal="ship phase 7", mode="full")
    assert res["ok"] is True
    assert res["debug_cycles"] == 0
    nodes = res["graph"]["nodes"]
    assert len(nodes) == 10
    assert all(n["status"] == "completed" for n in nodes)
    assert all(n["span_id"] for n in nodes)
    assert set(res["roles"]) == set(TEAM_ROLES)
    assert coord.tracer.summary()["total_spans"] >= 11


def test_swarm_debug_retry_loop_recovers_from_transient_failure() -> None:
    attempts = {"test": 0, "debug": 0}

    def flaky_test(node, graph, board):
        attempts["test"] += 1
        if attempts["test"] == 1:
            return {"ok": False, "error": "assertion failed on first try"}
        return {"ok": True, "summary": "all tests green after fix"}

    def fix_bug(node, graph, board):
        attempts["debug"] += 1
        return {"ok": True, "summary": "patched failing edge case"}

    coord = SwarmCoordinator(handlers={"test": flaky_test, "debug": fix_bug})
    g = build_sdlc_graph(goal="recover flaky test", mode="debug")
    res = coord.run_loop(goal="recover flaky test", mode="debug", max_debug_iterations=2, graph=g)
    assert res["ok"] is True
    assert res["debug_cycles"] == 1
    assert attempts == {"test": 2, "debug": 2}


def test_observatory_swarm_pulse_and_universe_state() -> None:
    backend = ObservatoryBackend(demo=True)
    resp = backend.pulse(kind="swarm", spark="audit: check taint boundaries")
    assert resp["ok"] is True
    assert resp["kind"] == "swarm"
    assert resp["swarm"]["graph"]["mode"] == "audit"
    assert resp["trace_spans"]["total_spans"] >= 4
    uni = backend.get_universe()
    assert uni["world"]["swarm"]["run_count"] == 1
    assert uni["world"]["swarm"]["latest"]["graph"]["mode"] == "audit"


def test_cli_swarm_command(capsys) -> None:
    rc = cli_main(["swarm", "--goal", "release check", "--mode", "release"])
    assert rc == 0
    out = capsys.readouterr().out
    assert '"ok": true' in out
    assert '"mode": "release"' in out


def test_stages_without_a_worker_are_labelled_simulated_not_done():
    coord = SwarmCoordinator(handlers={"test": lambda node, graph, board: {"ok": True, "summary": "ran 3 tests"}})
    res = coord.run_loop(goal="honest swarm", mode="debug")
    assert res["ok"] is True
    assert res["stages_real"] == ["test"]
    assert sorted(res["stages_simulated"]) == ["debug", "research", "review"]
    research = res["graph"]["nodes"]["research"] if isinstance(res["graph"]["nodes"], dict) else next(
        n for n in res["graph"]["nodes"] if n["node_id"] == "research")
    assert research["output"]["simulated"] is True
    assert "nothing was done" in research["output"]["summary"]


def _suite(tmp_path, body):
    (tmp_path / "test_tiny.py").write_text(body)
    return make_test_stage_handler(str(tmp_path), timeout=120)


def test_test_stage_really_runs_the_suite_and_reports_its_count(tmp_path, monkeypatch):
    monkeypatch.delenv(NESTED_GUARD, raising=False)
    coord = SwarmCoordinator(handlers={"test": _suite(tmp_path, "def test_a():\n    assert True\n\ndef test_b():\n    assert 1\n")})
    res = coord.run_loop(goal="real test stage", mode="release")
    assert res["ok"] is True
    assert "test" in res["stages_real"] and "test" not in res["stages_simulated"]
    test = next(n for n in (res["graph"]["nodes"].values() if isinstance(res["graph"]["nodes"], dict)
                            else res["graph"]["nodes"]) if n["node_id"] == "test")
    assert test["output"]["exit_code"] == 0
    assert "2 passed" in test["output"]["summary"]


def test_a_failing_suite_fails_the_test_stage_and_blocks_release(tmp_path, monkeypatch):
    monkeypatch.delenv(NESTED_GUARD, raising=False)
    coord = SwarmCoordinator(handlers={"test": _suite(tmp_path, "def test_bad():\n    assert False\n")})
    res = coord.run_loop(goal="real test stage", mode="release", max_debug_iterations=0)
    assert res["ok"] is False
    nodes = res["graph"]["nodes"]
    nodes = nodes if isinstance(nodes, dict) else {n["node_id"]: n for n in nodes}
    assert nodes["test"]["status"] == "failed" and "1 failed" in nodes["test"]["error"]
    assert nodes["release"]["status"] == "blocked"


def test_test_stage_refuses_to_run_inside_itself(tmp_path, monkeypatch):
    monkeypatch.setenv(NESTED_GUARD, "1")
    handler = _suite(tmp_path, "def test_a():\n    assert True\n")
    out = handler(GraphNode(node_id="test", stage="test", role="tester"), ExecutionGraph(goal="g"), None)
    assert out["ok"] is False and "already inside" in out["error"]
