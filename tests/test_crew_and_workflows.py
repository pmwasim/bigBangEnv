from __future__ import annotations

import pytest

from bigbang.cli import main as cli_main
from bigbang.crew import AgenticCrew, CrewAgent, CrewTask, build_default_crew
from bigbang.observatory import ObservatoryBackend
from bigbang.workflows import WorkflowRunner, list_workflows, load_workflow


def test_agentic_crew_sequential_and_hierarchical_modes() -> None:
    seq = build_default_crew(goal="ship feature", preset="engineering", process="sequential")
    res_seq = seq.kickoff(goal="ship feature")
    assert res_seq["ok"] is True
    assert res_seq["crew"]["process"] == "sequential"
    assert res_seq["crew"]["backend"] == "native"
    assert len(res_seq["graph"]["nodes"]) == 5

    hier = build_default_crew(goal="cut release", preset="release", process="hierarchical")
    res_hier = hier.kickoff(goal="cut release")
    assert res_hier["ok"] is True
    assert res_hier["crew"]["process"] == "hierarchical"
    node_ids = [n["node_id"] for n in res_hier["graph"]["nodes"]]
    assert "crew_manager_signoff" in node_ids
    assert all(n["status"] == "completed" for n in res_hier["graph"]["nodes"])


def test_agentic_crew_custom_graph_and_debug_recovery() -> None:
    calls = {"build": 0}
    dev = CrewAgent("Dev", "Build cleanly", team_role="developer")
    qa = CrewAgent("QA", "Verify cleanly", team_role="tester")

    def flaky_build(task, graph, board):
        calls["build"] += 1
        if calls["build"] == 1:
            return {"ok": False, "error": "lint error"}
        return {"ok": True, "summary": "build clean"}

    t1 = CrewTask("build", "Build package", "Wheel ready", dev, runner=flaky_build)
    t2 = CrewTask("verify", "Run tests", "Tests green", qa, depends_on=("build",))
    crew = AgenticCrew("custom", [dev, qa], [t1, t2], process="graph")
    res = crew.kickoff(goal="build and test", max_debug_iterations=1)
    assert res["ok"] is True
    assert res["debug_cycles"] == 1
    assert calls["build"] == 2


def test_declarative_workflows_list_and_run() -> None:
    specs = list_workflows(".bigbang/workflows")
    names = {s.name for s in specs}
    assert {"feature-delivery", "release-train", "incident-response"}.issubset(names)

    runner = WorkflowRunner()
    spec = load_workflow(".bigbang/workflows/feature-delivery.json")
    res = runner.run(spec, goal="verify crew workflow")
    assert res["ok"] is True
    assert res["workflow"]["name"] == "feature-delivery"
    assert len(res["graph"]["nodes"]) == 6


def test_observatory_crew_and_workflow_pulses() -> None:
    backend = ObservatoryBackend(demo=True)
    r_crew = backend.pulse(kind="crew", spark="incident: investigate latency")
    assert r_crew["ok"] is True
    assert r_crew["kind"] == "crew"
    assert r_crew["crew"]["name"] == "incident-crew"

    r_wf = backend.pulse(kind="workflow", spark="release-train: prepare v1")
    assert r_wf["ok"] is True
    assert r_wf["kind"] == "workflow"
    assert r_wf["workflow"]["name"] == "release-train"

    uni = backend.get_universe()
    assert uni["world"]["crew"] is not None
    assert uni["world"]["workflows"]["run_count"] == 1


def test_cli_crew_and_workflow(capsys) -> None:
    assert cli_main(["crew", "--preset", "incident", "--process", "hierarchical", "--goal", "check"]) == 0
    out1 = capsys.readouterr().out
    assert '"name": "incident-crew"' in out1

    assert cli_main(["workflow", "list"]) == 0
    out2 = capsys.readouterr().out
    assert "feature-delivery" in out2

    assert cli_main(["workflow", "run", "--name", "release-train", "--goal", "verify"]) == 0
    out3 = capsys.readouterr().out
    assert '"name": "release-train"' in out3
