from __future__ import annotations

from bigbang.agent_cell import AgentCell
from bigbang.brains import RuleBrain
from bigbang.organs_tools import ToolOrganRegistry


def test_tool_organ_registry_runs_swarm_crew_and_workflow() -> None:
    reg = ToolOrganRegistry(role="architect")

    sw = reg.run_tool("hands", "delegate_swarm", goal="audit body", mode="audit")
    assert sw["ok"] is True
    assert sw["tool"] == "delegate_swarm"
    assert sw["swarm"]["graph"]["mode"] == "audit"

    cr = reg.run_tool("hands", "run_crew", goal="check release", preset="release", process="hierarchical")
    assert cr["ok"] is True
    assert cr["crew_run"]["crew"]["process"] == "hierarchical"

    wf = reg.run_tool("hands", "run_workflow", name="incident-response", goal="triage spike")
    assert wf["ok"] is True
    assert wf["workflow_run"]["workflow"]["name"] == "incident-response"

    missing = reg.run_tool("hands", "run_workflow", name="does-not-exist")
    assert missing["ok"] is False

    calls, failures = reg.total_calls()
    assert calls >= 4
    assert failures >= 1


def test_agent_cell_runs_swarm_crew_and_workflow_with_spans() -> None:
    cell = AgentCell("deliberation.cortex", brain=RuleBrain(), role="architect")

    sw = cell.run_swarm_graph("verify true agent", mode="debug")
    assert sw["ok"] is True
    assert cell.memory["swarm_runs"] == 1
    assert cell.memory["last_swarm"]["mode"] == "debug"
    assert cell.memory["trace_spans"]["total_spans"] >= 5

    cr = cell.run_crew("review true agent", preset="engineering", process="hierarchical")
    assert cr["ok"] is True
    assert cell.memory["swarm_runs"] == 2

    wf = cell.run_crew("ship true agent", workflow_name="feature-delivery")
    assert wf["ok"] is True
    assert wf["workflow"]["name"] == "feature-delivery"
    assert cell.memory["swarm_runs"] == 3
