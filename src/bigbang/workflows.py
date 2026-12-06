"""Declarative Agentic Workflows runner (ADR-0031).

Loads JSON workflow definitions from `.bigbang/workflows/` (or explicit path)
and executes them as `AgenticCrew` / `ExecutionGraph` pipelines with `SpanRecorder`
tracing and bounded debug-retry recovery.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .crew import AgenticCrew, CrewAgent, CrewTask
from .tracing import SpanRecorder


@dataclass
class WorkflowSpec:
    """Parsed declarative agentic workflow."""

    name: str
    description: str = ""
    process: str = "graph"
    agents: List[Dict[str, Any]] = field(default_factory=list)
    steps: List[Dict[str, Any]] = field(default_factory=list)
    source_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "process": self.process,
            "agent_count": len(self.agents),
            "step_count": len(self.steps),
            "source_path": self.source_path,
        }


def load_workflow(path: str | Path) -> WorkflowSpec:
    """Load a `.json` workflow spec from disk."""
    p = Path(path)
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Workflow spec must be a JSON object: {p}")
    return WorkflowSpec(
        name=str(raw.get("name") or p.stem),
        description=str(raw.get("description") or ""),
        process=str(raw.get("process") or "graph"),
        agents=list(raw.get("agents") or []),
        steps=list(raw.get("steps") or []),
        source_path=str(p),
    )


def list_workflows(workflows_dir: str | Path = ".bigbang/workflows") -> List[WorkflowSpec]:
    """Discover all `.json` workflow specs in `workflows_dir`."""
    root = Path(workflows_dir)
    if not root.is_dir():
        return []
    specs: List[WorkflowSpec] = []
    for p in sorted(root.glob("*.json")):
        specs.append(load_workflow(p))
    return specs


class WorkflowRunner:
    """Compiles and runs `WorkflowSpec` definitions via `AgenticCrew`."""

    def __init__(self, tracer: Optional[SpanRecorder] = None) -> None:
        self.tracer = tracer or SpanRecorder(max_spans=120)
        self._history: List[Dict[str, Any]] = []

    def run(
        self,
        spec: WorkflowSpec,
        goal: str = "",
        max_debug_iterations: int = 2,
    ) -> Dict[str, Any]:
        agents_by_role: Dict[str, CrewAgent] = {}
        agents: List[CrewAgent] = []
        for a in spec.agents:
            ca = CrewAgent(
                role=str(a.get("role") or "Developer"),
                goal=str(a.get("goal") or goal or spec.description),
                backstory=str(a.get("backstory") or ""),
                team_role=str(a.get("team_role") or "developer"),
                allow_delegation=bool(a.get("allow_delegation", False)),
                tools=tuple(a.get("tools") or ()),
            )
            agents_by_role[ca.role] = ca
            agents.append(ca)

        default_agent = agents[0] if agents else CrewAgent("Workflow Agent", goal or spec.name)
        tasks: List[CrewTask] = []
        for idx, step in enumerate(spec.steps):
            tid = str(step.get("id") or f"step_{idx + 1}")
            role_name = str(step.get("agent") or default_agent.role)
            agent = agents_by_role.get(role_name, default_agent)
            tasks.append(
                CrewTask(
                    task_id=tid,
                    description=str(step.get("description") or tid),
                    expected_output=str(step.get("expected_output") or "completed"),
                    agent=agent,
                    stage=str(step.get("stage") or "develop"),
                    depends_on=tuple(step.get("depends_on") or ()),
                )
            )

        crew = AgenticCrew(
            name=spec.name,
            agents=agents or [default_agent],
            tasks=tasks,
            process=spec.process,
            tracer=self.tracer,
        )
        res = crew.kickoff(goal=goal or spec.description or spec.name, max_debug_iterations=max_debug_iterations)
        res["workflow"] = spec.to_dict()
        self._history.append(res)
        return res

    def summary(self) -> Dict[str, Any]:
        return {
            "run_count": len(self._history),
            "latest": self._history[-1] if self._history else None,
        }
