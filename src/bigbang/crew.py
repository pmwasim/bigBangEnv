"""AgenticCrew (CrewAI-compatible mental model + native SwarmCoordinator backend, ADR-0031).

Provides `CrewAgent`, `CrewTask`, and `AgenticCrew` with `sequential`, `hierarchical`,
and `graph` execution modes compiled onto `ExecutionGraph` + `SwarmCoordinator`.
If the optional `crewai` package is installed, `crewai_available()` reports True;
execution defaults to the deterministic kernel-traced `bigBangEnv` backend.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib.util
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .orchestration import (
    ExecutionGraph,
    GraphNode,
    SwarmBoard,
    SwarmCoordinator,
    TEAM_ROLES,
)
from .tracing import SpanRecorder

CREW_PROCESSES: Tuple[str, ...] = ("sequential", "hierarchical", "graph")


def crewai_available() -> bool:
    """Return True if optional `crewai` package is importable."""
    return importlib.util.find_spec("crewai") is not None


@dataclass
class CrewAgent:
    """Role-driven agent definition compatible with CrewAI concepts."""

    role: str
    goal: str
    backstory: str = ""
    team_role: str = "developer"
    allow_delegation: bool = False
    tools: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.team_role not in TEAM_ROLES:
            raise ValueError(f"Unknown team_role: {self.team_role!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "goal": self.goal,
            "backstory": self.backstory,
            "team_role": self.team_role,
            "allow_delegation": self.allow_delegation,
            "tools": list(self.tools),
        }


@dataclass
class CrewTask:
    """Single task assigned to a `CrewAgent`."""

    task_id: str
    description: str
    expected_output: str
    agent: CrewAgent
    stage: str = "develop"
    depends_on: Tuple[str, ...] = ()
    runner: Optional[Callable[["CrewTask", ExecutionGraph, SwarmBoard], Dict[str, Any]]] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "description": self.description,
            "expected_output": self.expected_output,
            "agent_role": self.agent.role,
            "team_role": self.agent.team_role,
            "stage": self.stage,
            "depends_on": list(self.depends_on),
        }


class AgenticCrew:
    """Compiles `CrewAgent` + `CrewTask` definitions into an `ExecutionGraph` and executes them."""

    def __init__(
        self,
        name: str,
        agents: Sequence[CrewAgent],
        tasks: Sequence[CrewTask],
        process: str = "sequential",
        tracer: Optional[SpanRecorder] = None,
    ) -> None:
        self.name = str(name or "default-crew").strip()
        self.agents = list(agents)
        self.tasks = list(tasks)
        if process not in CREW_PROCESSES:
            raise ValueError(f"process must be one of {CREW_PROCESSES}")
        self.process = process
        self.tracer = tracer or SpanRecorder(max_spans=120)

    def compile_graph(self, goal: str = "") -> Tuple[ExecutionGraph, Dict[str, Callable]]:
        """Compile tasks into an `ExecutionGraph` and per-stage handlers."""
        graph = ExecutionGraph(goal=goal or self.name, mode="full")
        handlers: Dict[str, Callable] = {}
        task_by_id = {t.task_id: t for t in self.tasks}

        prev_id: Optional[str] = None
        for idx, task in enumerate(self.tasks):
            if self.process == "sequential":
                deps = (prev_id,) if prev_id else ()
            elif self.process == "hierarchical":
                deps = task.depends_on if task.depends_on else ((prev_id,) if prev_id else ())
            else:
                deps = task.depends_on
            prev_id = task.task_id

            node = GraphNode(
                node_id=task.task_id,
                stage=task.task_id,
                role=task.agent.team_role,
                depends_on=deps,
            )
            graph.add_node(node)

            def _make_handler(t: CrewTask):
                def _handle(gnode: GraphNode, g: ExecutionGraph, board: SwarmBoard) -> Dict[str, Any]:
                    if t.runner is not None:
                        return t.runner(t, g, board)
                    # No runner: nothing was done, so the report must not call it real (ADR-0039).
                    return {
                        "ok": True,
                        "crew": self.name,
                        "agent": t.agent.role,
                        "task_id": t.task_id,
                        "expected_output": t.expected_output,
                        "summary": f"Simulated [{t.agent.role}] (no runner attached; nothing was done): {t.description}",
                        "simulated": True,
                    }

                return _handle

            handlers[task.task_id] = _make_handler(task)

        if self.process == "hierarchical" and self.tasks:
            leaf_deps = tuple(t.task_id for t in self.tasks[-1:])
            mgr_id = "crew_manager_signoff"
            while mgr_id in task_by_id:
                mgr_id += "_gate"
            graph.add_node(
                GraphNode(
                    node_id=mgr_id,
                    stage=mgr_id,
                    role="release_manager",
                    depends_on=leaf_deps,
                )
            )
            # The manager only checks that the tasks before it completed; it is real only
            # when at least one of them did real work.
            real_work = any(t.runner is not None for t in self.tasks)
            handlers[mgr_id] = lambda n, g, b: {
                "ok": True,
                "crew": self.name,
                "agent": "Crew Manager",
                "summary": (f"Hierarchical manager validated {len(self.tasks)} task(s) for {g.goal}"
                            if real_work else
                            f"Simulated sign-off (no task had a runner; nothing was done) for {g.goal}"),
                **({} if real_work else {"simulated": True}),
            }

        graph.validate()
        return graph, handlers

    def kickoff(self, goal: str = "", max_debug_iterations: int = 2) -> Dict[str, Any]:
        """Run the crew end-to-end via `SwarmCoordinator`."""
        graph, handlers = self.compile_graph(goal=goal)
        coord = SwarmCoordinator(tracer=self.tracer, handlers=handlers)
        res = coord.run_loop(
            goal=goal or self.name,
            max_debug_iterations=max_debug_iterations,
            graph=graph,
        )
        res["crew"] = {
            "name": self.name,
            "process": self.process,
            "backend": "native",
            "crewai_installed": crewai_available(),
            "agents": [a.to_dict() for a in self.agents],
            "task_count": len(self.tasks),
        }
        return res


def build_default_crew(
    goal: str,
    preset: str = "engineering",
    process: str = "sequential",
    tracer: Optional[SpanRecorder] = None,
) -> AgenticCrew:
    """Build a ready-to-run `AgenticCrew` preset (`engineering`, `release`, or `incident`)."""
    cleaned_goal = str(goal or "verify and improve bigBangEnv").strip()
    architect = CrewAgent("Lead Architect", f"Design clean plan for: {cleaned_goal}", team_role="architect", allow_delegation=True)
    developer = CrewAgent("Core Developer", f"Implement changes for: {cleaned_goal}", team_role="developer")
    tester = CrewAgent("QA Engineer", f"Verify tests & evals for: {cleaned_goal}", team_role="tester")
    reviewer = CrewAgent("Code Reviewer", f"Review diff quality for: {cleaned_goal}", team_role="reviewer")
    auditor = CrewAgent("Security Auditor", f"Audit trust & taint for: {cleaned_goal}", team_role="auditor")
    debugger = CrewAgent("Incident Debugger", f"Diagnose & fix: {cleaned_goal}", team_role="debugger")
    release_mgr = CrewAgent("Release Manager", f"Coordinate release for: {cleaned_goal}", team_role="release_manager", allow_delegation=True)
    operator = CrewAgent("SRE Operator", f"Verify production health for: {cleaned_goal}", team_role="operator")

    if preset == "release":
        agents = [tester, auditor, release_mgr, operator]
        tasks = [
            CrewTask("verify_suite", "Run pytest and bigbang eval gate", "All tests and evals green", tester, stage="test"),
            CrewTask("security_audit", "Audit diff, secrets, and trust boundaries", "Zero policy violations", auditor, stage="audit"),
            CrewTask("cut_release", "Prepare release notes, wheel check, and tag", "Release artifact verified", release_mgr, stage="release", depends_on=("verify_suite", "security_audit")),
            CrewTask("prod_rollout", "Verify production health and rollback readiness", "Service healthy", operator, stage="production", depends_on=("cut_release",)),
        ]
    elif preset == "incident":
        agents = [architect, debugger, tester, operator]
        tasks = [
            CrewTask("triage_incident", f"Gather logs and root cause for: {cleaned_goal}", "Root cause brief", architect, stage="research"),
            CrewTask("apply_fix", "Patch fault in isolated worktree", "Minimal reversible patch", debugger, stage="debug", depends_on=("triage_incident",)),
            CrewTask("regression_test", "Add regression test and run suite", "Tests green", tester, stage="test", depends_on=("apply_fix",)),
            CrewTask("verify_recovery", "Confirm host health and postmortem memory", "Incident closed", operator, stage="maintain", depends_on=("regression_test",)),
        ]
    else:  # engineering
        agents = [architect, developer, tester, reviewer, auditor]
        tasks = [
            CrewTask("design_plan", f"Research codebase and plan: {cleaned_goal}", "Grounded plan", architect, stage="plan"),
            CrewTask("implement_slice", f"Implement in isolated worktree: {cleaned_goal}", "Clean diff", developer, stage="develop", depends_on=("design_plan",)),
            CrewTask("run_tests", "Run unit tests and evaluation suite", "All checks green", tester, stage="test", depends_on=("implement_slice",)),
            CrewTask("peer_review", "Review code quality and edge cases", "Approved diff", reviewer, stage="review", depends_on=("run_tests",)),
            CrewTask("trust_audit", "Verify kernel trust and taint invariants", "Audit passed", auditor, stage="audit", depends_on=("run_tests",)),
        ]

    return AgenticCrew(
        name=f"{preset}-crew",
        agents=agents,
        tasks=tasks,
        process=process,
        tracer=tracer,
    )
