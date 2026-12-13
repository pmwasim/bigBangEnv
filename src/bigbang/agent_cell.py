"""AgentCell: bounded ReAct tool-using intelligence embedded inside a living Kernel Cell."""

from __future__ import annotations

from typing import Any

from .apps.caretaker import LABELS, LABEL_SCHEMA
from .brains import Brain, BrainUnavailable
from .cell import Cell, Context
from .kernel import Kernel
from .orchestration import SwarmCoordinator
from .organs_tools import ToolOrganRegistry
from .signal import Trust
from .soul import Character
from .tracing import SpanRecorder


class AgentCell(Cell):
    """Cell-embedded true agent running a bounded observe->tool->think->act loop.

    All reasoning and biological tool calls remain strictly bounded by:
      - ``max_tool_steps`` (Genome cap per issue)
      - Kernel energy budget (``ctx.fuel`` / ``reserve``)
      - Kernel DIFC ``Trust`` & taint propagation + closed-schema declassification
      - Downstream ``Defense`` guardian rules
    """

    lineage = "reasoning"
    subscriptions = ("issue.novel", "_organ.deliberation.queued")

    def __init__(
        self,
        name: str = "deliberation.cortex",
        *,
        brain: Brain,
        reserve: float = 10.0,
        character: Character | None = None,
        role: str = "general",
        max_tool_steps: int = 4,
        allowed_labels: tuple[str, ...] = LABELS,
        forbidden_verbs: tuple[str, ...] = ("delete",),
        **kw: Any,
    ):
        kw.setdefault("emits", ["action.label"])
        kw.setdefault("declassify", True)
        super().__init__(name, **kw)
        self.brain = brain
        self.reserve = reserve
        self.character = character or Character.for_role(role)
        self.role = role
        self.max_tool_steps = max(1, int(max_tool_steps))
        self.allowed_labels = tuple(allowed_labels)
        self.forbidden_verbs = tuple(forbidden_verbs)
        self.tracer = SpanRecorder(max_spans=64)
        self.swarm = SwarmCoordinator(tracer=self.tracer)
        self.memory.update(
            thoughts=0,
            outages=0,
            deferred_low_fuel=0,
            caution_holds=0,
            energy=0.0,
            backlog=[],
            max_backlog=0,
            agent_loops=0,
            tool_calls=0,
            tool_failures=0,
            swarm_runs=0,
            last_swarm=None,
            trace_spans={},
            true_agent=True,
            last_trace=[],
        )

    def _load_tools(self, ctx: Context) -> ToolOrganRegistry:
        verifier = ctx._kernel.cells.get("action.verifier")
        anat = verifier.memory.get("anatomy") if verifier else None
        return ToolOrganRegistry.from_anatomy_dict(anat, role=self.role)

    def _save_tools(self, ctx: Context, tools: ToolOrganRegistry) -> None:
        verifier = ctx._kernel.cells.get("action.verifier")
        if verifier is not None:
            verifier.memory["anatomy"] = tools.to_anatomy_dict()
        total_calls, total_failures = tools.total_calls()
        self.memory["tool_calls"] = total_calls
        self.memory["tool_failures"] = total_failures

    def run_swarm_graph(self, goal: str, mode: str = "full", max_debug_iterations: int = 2) -> dict[str, Any]:
        """Execute an SDLC ExecutionGraph directly from this True Agent with span tracing."""
        res = self.swarm.run_loop(goal=goal, mode=mode, max_debug_iterations=max_debug_iterations)
        self.memory["swarm_runs"] = int(self.memory.get("swarm_runs", 0)) + 1
        self.memory["last_swarm"] = res.get("graph")
        self.memory["trace_spans"] = self.tracer.summary(limit=8)
        return res

    def run_crew(
        self,
        goal: str,
        *,
        preset: str = "engineering",
        process: str = "sequential",
        workflow_name: str | None = None,
    ) -> dict[str, Any]:
        """Run an AgenticCrew or declarative workflow directly from this True Agent."""
        if workflow_name:
            from pathlib import Path
            from .workflows import WorkflowRunner, load_workflow

            spec = load_workflow(Path(".bigbang/workflows") / f"{workflow_name}.json")
            res = WorkflowRunner(tracer=self.tracer).run(spec, goal=goal)
        else:
            from .crew import build_default_crew

            crew = build_default_crew(goal=goal, preset=preset, process=process, tracer=self.tracer)
            res = crew.kickoff(goal=goal)
        self.memory["swarm_runs"] = int(self.memory.get("swarm_runs", 0)) + 1
        self.memory["last_swarm"] = res.get("graph")
        self.memory["trace_spans"] = self.tracer.summary(limit=8)
        return res

    def _decide(self, ctx: Context, issue: dict[str, Any], hint: str | None = None) -> str:
        with self.tracer.start_span(
            "agent_cell.decide",
            kind="agent",
            attrs={"role": self.role, "issue_id": str(issue.get("id", ""))},
        ):
            return self._decide_inner(ctx, issue, hint=hint)

    def _decide_inner(self, ctx: Context, issue: dict[str, Any], hint: str | None = None) -> str:
        tools = self._load_tools(ctx)
        steps_used = 0
        trace_steps: list[str] = []
        self.memory["agent_loops"] = int(self.memory.get("agent_loops", 0)) + 1

        # Step 1 (Observe -> Tool: eyes.inspect_issue)
        eye_res: dict[str, Any] = {"suspicious": False}
        if steps_used < self.max_tool_steps:
            eye_res = tools.run_tool(
                "eyes",
                "inspect_issue",
                title=str(issue.get("title", "")),
                body=str(issue.get("body", "")),
                risk=float(issue.get("risk", 0.0)),
            )
            steps_used += 1
            trace_steps.append("eyes:inspect_issue")

        # Step 2 (Observe -> Tool: ears.listen_signals)
        if steps_used < self.max_tool_steps:
            tools.run_tool(
                "ears",
                "listen_signals",
                topics=[s.topic for s in ctx.inbox],
                trust=ctx.trust.name,
            )
            steps_used += 1
            trace_steps.append("ears:listen_signals")

        # Step 3 (Think: fast hint, caution hold, fuel check, or Brain)
        candidate: str
        summary = ""
        if hint in self.allowed_labels:
            candidate = hint
            trace_steps.append(f"think:hint={hint}")
        elif float(issue.get("risk", 0.0)) >= self.character.max_salient_risk and ctx.trust < Trust.OPERATOR:
            self.memory["caution_holds"] += 1
            candidate = "needs-human"
            trace_steps.append("think:caution_hold")
        elif ctx.fuel < self.reserve or ctx.mode == "DORMANT":
            self.memory["deferred_low_fuel"] += 1
            candidate = "needs-human"
            trace_steps.append("think:deferred_low_fuel")
        else:
            try:
                thought = self.brain.classify(issue["title"], issue["body"], self.allowed_labels)
                if not ctx.spend(thought.cost, f"brain:{self.brain.name}"):
                    self.memory["deferred_low_fuel"] += 1
                    candidate = "needs-human"
                    trace_steps.append("think:spend_deferred")
                else:
                    self.memory["thoughts"] += 1
                    self.memory["energy"] += thought.cost
                    candidate = thought.label
                    summary = thought.summary
                    trace_steps.append(f"think:brain={candidate}")
            except BrainUnavailable:
                self.memory["outages"] += 1
                ctx.emit_gradient("friction", 0.4)
                candidate = "needs-human"
                trace_steps.append("think:brain_unavailable")

        # Step 4 (Act -> Tool: hands.prepare_action + tongue.compose_verdict)
        if steps_used < self.max_tool_steps:
            prep = tools.run_tool(
                "hands",
                "prepare_action",
                label=candidate,
                verb="label",
                allowed_labels=self.allowed_labels,
                forbidden_verbs=self.forbidden_verbs,
            )
            steps_used += 1
            trace_steps.append(f"hands:prepare_action({'ok' if prep['ok'] else 'blocked'})")
            if not prep.get("ok"):
                candidate = "needs-human"

        if steps_used < self.max_tool_steps:
            tools.run_tool("tongue", "compose_verdict", label=candidate, title=str(issue.get("title", "")), summary=summary)
            steps_used += 1
            trace_steps.append("tongue:compose_verdict")

        if steps_used < self.max_tool_steps:
            tools.run_tool("legs", "route_step", current_zone="hub", target_zone="hub", neighbors=("hub",))
            steps_used += 1
            trace_steps.append("legs:route_step")

        if steps_used < self.max_tool_steps:
            tools.run_tool("eyes", "scan_environment", zone="hub", peers=1, entities=len(work) if "work" in locals() else 1, hazard=float(ctx.hormones.get("stress", 0.0)))
            steps_used += 1
            trace_steps.append("eyes:scan_environment")

        self.memory["last_trace"] = trace_steps
        self.memory["trace_spans"] = self.tracer.summary(limit=8)
        self._save_tools(ctx, tools)
        return candidate

    def step(self, ctx: Context) -> None:
        incoming = []
        for s in ctx.inbox:
            if s.topic == "_organ.deliberation.queued" and isinstance(s.payload, dict):
                incoming.append([s.payload["issue"], s.payload.get("hint")])
            else:
                incoming.append([s.payload, None])
        work = self.memory["backlog"] + incoming
        if ctx.mode == "SLEEP_REM" and not ctx.inbox:
            tools = self._load_tools(ctx)
            tools.recover_rest(0.08)
            self._save_tools(ctx, tools)
            self.memory["backlog"] = work
            feel_tension(ctx, len(work))
            return
        backlog = []
        for issue, label in work:
            if ctx.fuel < Kernel.EMIT_COST:
                backlog.append([issue, label])
                continue
            resolved = (
                label
                if label in self.allowed_labels and not isinstance(issue.get("hint_pending"), bool)
                else self._decide(ctx, issue, hint=label)
            )
            sent = ctx.emit_declassified(
                "action.label", {"issue": issue["id"], "label": resolved, "source": "auto"}, LABEL_SCHEMA
            )
            if sent is None:
                backlog.append([issue, resolved])
        self.memory["backlog"] = backlog
        self.memory["max_backlog"] = max(self.memory["max_backlog"], len(backlog))
        feel_tension(ctx, len(backlog))


def feel_tension(ctx: Context, held: int) -> None:
    """Release goal tension for work this cell holds; it fades on its own once the work is done."""
    if held > 0:
        ctx.emit_gradient("tension", TENSION_PER_ITEM * held)


# A gradient decays by 0.8 each tick, so a steady release of 0.2 per held item
# settles at about one unit of tension per item (capped at 10 per compartment).
TENSION_PER_ITEM = 0.2

__all__ = ["AgentCell", "feel_tension"]
