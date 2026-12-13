"""End-to-end Agentic Loop, Swarm, Execution Graph & Team Orchestration (ADR-0030).

Unifies existing bigBangEnv subsystems (Research, Planning, WorktreeCoding,
Operations, LongTermMemory, SpanRecorder) into a dependency-aware DAG
(`ExecutionGraph`), a role-specialized `SwarmCoordinator` with a shared
`SwarmBoard`, and a bounded debug-retry `run_loop` covering the full SDLC:
research -> plan -> develop -> test -> review & audit -> release -> production -> maintain.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
import uuid

from .tracing import SpanRecorder

TEAM_ROLES: Tuple[str, ...] = (
    "architect",
    "developer",
    "tester",
    "reviewer",
    "auditor",
    "debugger",
    "release_manager",
    "operator",
)

SDLC_MODES: Tuple[str, ...] = ("full", "debug", "release", "audit")


@dataclass
class GraphNode:
    """Single stage in an `ExecutionGraph`."""

    node_id: str
    stage: str
    role: str
    depends_on: Tuple[str, ...] = ()
    status: str = "pending"  # pending | running | completed | failed | blocked
    output: Dict[str, Any] = field(default_factory=dict)
    error: str = ""
    attempts: int = 0
    span_id: str = ""
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "stage": self.stage,
            "role": self.role,
            "depends_on": list(self.depends_on),
            "status": self.status,
            "output": dict(self.output),
            "error": self.error,
            "attempts": self.attempts,
            "span_id": self.span_id,
            "duration_ms": round(self.duration_ms, 2),
        }


class ExecutionGraph:
    """Directed Acyclic Graph (DAG) of lifecycle stages with cycle detection."""

    def __init__(self, graph_id: Optional[str] = None, goal: str = "", mode: str = "full") -> None:
        self.graph_id = graph_id or uuid.uuid4().hex[:10]
        self.goal = str(goal or "").strip()
        self.mode = mode if mode in SDLC_MODES else "full"
        self.nodes: Dict[str, GraphNode] = {}
        self._order: List[str] = []

    def add_node(self, node: GraphNode) -> GraphNode:
        if node.node_id in self.nodes:
            raise ValueError(f"Duplicate node_id: {node.node_id}")
        if node.role not in TEAM_ROLES:
            raise ValueError(f"Unknown team role: {node.role!r}")
        self.nodes[node.node_id] = node
        self._order.append(node.node_id)
        return node

    def validate(self) -> List[str]:
        """Validate dependencies and return topological order; raise on cycles/missing deps."""
        for nid in self._order:
            for dep in self.nodes[nid].depends_on:
                if dep not in self.nodes:
                    raise ValueError(f"Node {nid!r} depends on missing node {dep!r}")
        indeg: Dict[str, int] = {nid: len(self.nodes[nid].depends_on) for nid in self._order}
        children: Dict[str, List[str]] = {nid: [] for nid in self._order}
        for nid in self._order:
            for dep in self.nodes[nid].depends_on:
                children[dep].append(nid)
        q: deque[str] = deque(nid for nid in self._order if indeg[nid] == 0)
        topo: List[str] = []
        while q:
            cur = q.popleft()
            topo.append(cur)
            for nxt in children[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    q.append(nxt)
        if len(topo) != len(self.nodes):
            raise ValueError("ExecutionGraph contains a dependency cycle")
        return topo

    def ready_nodes(self) -> List[GraphNode]:
        """Return pending nodes whose dependencies are all completed."""
        ready: List[GraphNode] = []
        for nid in self._order:
            node = self.nodes[nid]
            if node.status != "pending":
                continue
            if all(self.nodes[dep].status == "completed" for dep in node.depends_on):
                ready.append(node)
        return ready

    def edges(self) -> List[Dict[str, str]]:
        return [
            {"from": dep, "to": nid}
            for nid in self._order
            for dep in self.nodes[nid].depends_on
        ]

    def to_dict(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {}
        for node in self.nodes.values():
            counts[node.status] = counts.get(node.status, 0) + 1
        return {
            "graph_id": self.graph_id,
            "goal": self.goal,
            "mode": self.mode,
            "node_count": len(self.nodes),
            "status_counts": counts,
            "nodes": [self.nodes[nid].to_dict() for nid in self._order],
            "edges": self.edges(),
        }


@dataclass
class SwarmMessage:
    """Message posted on the shared `SwarmBoard`."""

    seq: int
    sender: str
    stage: str
    kind: str
    summary: str
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "sender": self.sender,
            "stage": self.stage,
            "kind": self.kind,
            "summary": self.summary,
            "timestamp": round(self.timestamp, 3),
        }


class SwarmBoard:
    """Shared message board for team coordination across graph stages."""

    def __init__(self, max_messages: int = 120) -> None:
        self._messages: deque[SwarmMessage] = deque(maxlen=max(1, int(max_messages)))
        self._seq = 0

    def post(self, sender: str, stage: str, kind: str, summary: str) -> SwarmMessage:
        self._seq += 1
        msg = SwarmMessage(
            seq=self._seq,
            sender=str(sender),
            stage=str(stage),
            kind=str(kind),
            summary=str(summary)[:240],
        )
        self._messages.append(msg)
        return msg

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        if limit <= 0:
            return []
        return [m.to_dict() for m in list(self._messages)[-limit:]]


def build_sdlc_graph(goal: str, mode: str = "full") -> ExecutionGraph:
    """Build a canonical SDLC `ExecutionGraph` for `full`, `debug`, `release`, or `audit`."""
    cleaned_mode = mode if mode in SDLC_MODES else "full"
    graph = ExecutionGraph(goal=goal, mode=cleaned_mode)
    if cleaned_mode == "debug":
        specs = [
            ("research", "research", "architect", ()),
            ("debug", "debug", "debugger", ("research",)),
            ("test", "test", "tester", ("debug",)),
            ("review", "review", "reviewer", ("test",)),
        ]
    elif cleaned_mode == "release":
        specs = [
            ("test", "test", "tester", ()),
            ("audit", "audit", "auditor", ()),
            ("release", "release", "release_manager", ("test", "audit")),
            ("production", "production", "operator", ("release",)),
            ("maintain", "maintain", "operator", ("production",)),
        ]
    elif cleaned_mode == "audit":
        specs = [
            ("audit", "audit", "auditor", ()),
            ("review", "review", "reviewer", ("audit",)),
            ("manage", "manage", "release_manager", ("review",)),
        ]
    else:  # full end-to-end
        specs = [
            ("research", "research", "architect", ()),
            ("plan", "plan", "architect", ("research",)),
            ("develop", "develop", "developer", ("plan",)),
            ("test", "test", "tester", ("develop",)),
            ("review", "review", "reviewer", ("test",)),
            ("audit", "audit", "auditor", ("test",)),
            ("release", "release", "release_manager", ("review", "audit")),
            ("production", "production", "operator", ("release",)),
            ("manage", "manage", "release_manager", ("production",)),
            ("maintain", "maintain", "operator", ("manage",)),
        ]
    for nid, stage, role, deps in specs:
        graph.add_node(GraphNode(node_id=nid, stage=stage, role=role, depends_on=deps))
    graph.validate()
    return graph


StageHandler = Callable[[GraphNode, ExecutionGraph, SwarmBoard], Dict[str, Any]]


def _default_stage_handler(node: GraphNode, graph: ExecutionGraph, board: SwarmBoard) -> Dict[str, Any]:
    """Placeholder for a stage with no worker attached: it passes the graph along but claims no work.

    The stage is marked ``simulated`` so reports, traces and the board never present it
    as research, tests or an audit that actually ran (honest labelling, ADR-0036).
    """
    goal = graph.goal or "maintain bigBangEnv runtime"
    summary = f"Simulated {node.stage} (no worker attached; nothing was done) for: {goal}"
    return {"ok": True, "stage": node.stage, "role": node.role, "summary": summary, "simulated": True}


NESTED_GUARD = "BIGBANG_SWARM_TEST_RUNNING"


def make_test_stage_handler(
    root: str,
    command: Optional[Sequence[str]] = None,
    timeout: float = 900.0,
) -> StageHandler:
    """A real worker for the ``test`` stage: it runs the test suite in ``root`` (ADR-0039).

    The stage passes only when the command exits 0. Its summary is the last line the
    command printed (for pytest, the pass/fail count), so the board reports what ran.
    A run inside a run is refused, so a suite that exercises the swarm cannot recurse.
    """
    import os
    import subprocess
    import sys

    cmd = list(command) if command else [sys.executable, "-m", "pytest", "-q"]
    shown = " ".join(["python", *cmd[1:]] if cmd[0] == sys.executable else cmd)

    def handler(node: GraphNode, graph: ExecutionGraph, board: SwarmBoard) -> Dict[str, Any]:
        if os.environ.get(NESTED_GUARD):
            return {"ok": False, "stage": node.stage, "role": node.role,
                    "error": "test stage refused: already inside a swarm test run"}
        env = dict(os.environ, **{NESTED_GUARD: "1"})
        try:
            done = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"ok": False, "stage": node.stage, "role": node.role,
                    "error": f"test suite did not finish within {int(timeout)} s"}
        except OSError as exc:
            return {"ok": False, "stage": node.stage, "role": node.role, "error": f"could not start tests: {exc}"}
        lines = [ln.strip() for ln in (done.stdout or "").splitlines() if ln.strip()]
        last = lines[-1] if lines else "(no output)"
        result = {"ok": done.returncode == 0, "stage": node.stage, "role": node.role,
                  "summary": f"Ran {shown}: {last}", "exit_code": done.returncode}
        if done.returncode != 0:
            result["error"] = f"tests failed (exit {done.returncode}): {last}"
        return result

    return handler


class SwarmCoordinator:
    """Executes `ExecutionGraph` stages via role workers with a bounded debug-retry loop."""

    def __init__(
        self,
        tracer: Optional[SpanRecorder] = None,
        handlers: Optional[Dict[str, StageHandler]] = None,
        max_runs: int = 20,
    ) -> None:
        self.tracer = tracer or SpanRecorder(max_spans=120)
        self.board = SwarmBoard(max_messages=120)
        self.handlers: Dict[str, StageHandler] = dict(handlers or {})
        self._runs: deque[Dict[str, Any]] = deque(maxlen=max(1, int(max_runs)))

    def _run_node(self, node: GraphNode, graph: ExecutionGraph) -> bool:
        handler = self.handlers.get(node.stage, _default_stage_handler)
        node.status = "running"
        node.attempts += 1
        t0 = time.monotonic()
        try:
            with self.tracer.start_span(
                f"swarm.{node.stage}",
                kind="swarm",
                attrs={"graph_id": graph.graph_id, "role": node.role, "attempt": node.attempts},
            ) as span:
                node.span_id = span.span_id
                result = handler(node, graph, self.board) or {}
                if not isinstance(result, dict):
                    result = {"ok": True, "summary": str(result)}
                ok = bool(result.get("ok", True))
                node.output = result
                node.duration_ms = (time.monotonic() - t0) * 1000.0
                if ok:
                    node.status = "completed"
                    node.error = ""
                    self.board.post(
                        sender=node.role,
                        stage=node.stage,
                        kind="done",
                        summary=str(result.get("summary") or f"{node.stage} completed"),
                    )
                    return True
                err = str(result.get("error") or result.get("summary") or f"{node.stage} failed")
                node.status = "failed"
                node.error = err
                span.status = "error"
                span.error = err
                self.board.post(sender=node.role, stage=node.stage, kind="error", summary=err)
                return False
        except Exception as exc:
            node.duration_ms = (time.monotonic() - t0) * 1000.0
            node.status = "failed"
            node.error = str(exc)
            self.board.post(sender=node.role, stage=node.stage, kind="error", summary=str(exc))
            return False

    def run_loop(
        self,
        goal: str,
        mode: str = "full",
        max_debug_iterations: int = 2,
        graph: Optional[ExecutionGraph] = None,
    ) -> Dict[str, Any]:
        """Run the full graph; on node failure, invoke bounded debugger recovery and retry."""
        active_graph = graph or build_sdlc_graph(goal=goal, mode=mode)
        active_graph.validate()
        self.board.post("coordinator", "init", "start", f"Starting {active_graph.mode} graph: {active_graph.goal}")

        debug_cycles = 0
        with self.tracer.start_span(
            "swarm.loop",
            kind="swarm",
            attrs={"graph_id": active_graph.graph_id, "mode": active_graph.mode},
        ) as root_span:
            while True:
                ready = active_graph.ready_nodes()
                if not ready:
                    break
                for node in ready:
                    ok = self._run_node(node, active_graph)
                    if ok:
                        continue
                    # Bounded agentic debug-retry loop if stage failed and budget remains
                    if debug_cycles < max(0, int(max_debug_iterations)) and node.stage != "debug":
                        debug_cycles += 1
                        dbg = GraphNode(
                            node_id=f"debug_fix_{node.node_id}_{debug_cycles}",
                            stage="debug",
                            role="debugger",
                        )
                        self.board.post(
                            "coordinator",
                            "debug",
                            "retry",
                            f"Dispatching debugger for {node.node_id} (cycle {debug_cycles}): {node.error}",
                        )
                        dbg_ok = self._run_node(dbg, active_graph)
                        if dbg_ok:
                            node.status = "pending"
                            ok = self._run_node(node, active_graph)
                    if not ok:
                        # Mark downstream dependents blocked
                        for other in active_graph.nodes.values():
                            if other.status == "pending" and node.node_id in other.depends_on:
                                other.status = "blocked"
                        root_span.status = "error"
                        root_span.error = f"Stage {node.node_id} failed: {node.error}"
                        break
                if root_span.status == "error":
                    break

        all_ok = all(n.status == "completed" for n in active_graph.nodes.values())
        simulated = sorted(
            nid for nid, n in active_graph.nodes.items()
            if n.status == "completed" and isinstance(n.output, dict) and n.output.get("simulated")
        )
        real = sorted(nid for nid, n in active_graph.nodes.items() if n.status == "completed" and nid not in simulated)
        summary = {
            "ok": all_ok,
            "stages_real": real,
            "stages_simulated": simulated,
            "graph": active_graph.to_dict(),
            "debug_cycles": debug_cycles,
            "roles": list(TEAM_ROLES),
            "board": self.board.recent(limit=25),
        }
        self._runs.append(summary)
        return summary

    def summary(self, limit: int = 5) -> Dict[str, Any]:
        runs = list(self._runs)[-max(1, int(limit)):] if limit > 0 else []
        latest = runs[-1] if runs else None
        return {
            "roles": list(TEAM_ROLES),
            "modes": list(SDLC_MODES),
            "run_count": len(self._runs),
            "latest": latest,
            "board": self.board.recent(limit=20),
        }
