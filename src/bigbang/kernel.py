"""The Genesis kernel: clock, bus, energy, trust laws, persistence and trace."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .cell import Cell, Context
from .signal import Kind, Signal, Trust

MAX_CHOICES = 64
MAX_INT = 2**31


class KernelHalted(RuntimeError):
    """Raised when stepping a kernel that was stopped by its kill switch."""


def topic_matches(pattern: str, topic: str) -> bool:
    """Exact match, ``*`` for everything, or ``prefix.*`` for a subtree."""
    if pattern in ("*", topic):
        return True
    return pattern.endswith(".*") and topic.startswith(pattern[:-1])


def _veto_ids(signal: Signal) -> frozenset[int] | None:
    """The ids a veto names, or None for a plain (topic-wide) inhibition."""
    payload = signal.payload
    if isinstance(payload, dict) and isinstance(payload.get("veto"), list):
        return frozenset(i for i in payload["veto"] if isinstance(i, int))
    return None


def _vetoes(veto: Signal, signal: Signal) -> bool:
    ids = _veto_ids(veto)
    return ids is not None and signal.id in ids and topic_matches(veto.topic, signal.topic)


def validate_schema(payload: Any, schema: dict[str, Any]) -> str | None:
    """Check a declassified payload against a closed schema. Returns an error or None.

    Each schema value is ``int``, ``bool`` or a finite collection of allowed
    primitive values. Free-form strings can never be declassified.
    """
    if not isinstance(payload, dict) or set(payload) != set(schema):
        return "fields do not match schema"
    for key, rule in schema.items():
        value = payload[key]
        if rule is int:
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < MAX_INT:
                return f"{key}: not a bounded non-negative int"
        elif rule is bool:
            if not isinstance(value, bool):
                return f"{key}: not a bool"
        elif isinstance(rule, (set, frozenset, tuple, list)):
            if len(rule) > MAX_CHOICES:
                return f"{key}: too many choices"
            if not isinstance(value, (str, int, bool)) or value not in rule:
                return f"{key}: value not in allowed choices"
        else:
            return f"{key}: unsupported rule"
    return None


@dataclass
class Budget:
    capacity: float
    spent: float = 0.0
    regen: float = 0.0  # energy restored at the start of every tick
    kinetic: float = 0.0
    entropy: float = 0.0
    bound_mass: float = 0.0

    @property
    def remaining(self) -> float:
        return self.capacity - self.spent

    def try_charge(self, amount: float) -> bool:
        if amount < 0 or amount > self.remaining:
            return False
        self.spent += amount
        self.kinetic = round(self.kinetic + amount, 4)
        return True

    def regenerate(self) -> None:
        if self.regen:
            self.spent = max(0.0, self.spent - self.regen)

    def add_entropy(self, units: float) -> None:
        self.entropy = round(self.entropy + max(0.0, units), 4)

    def cool(self, factor: float = 0.85) -> None:
        if self.entropy > 0.0:
            self.entropy = round(self.entropy * factor, 4)
            if self.entropy < 0.01:
                self.entropy = 0.0

    def condense(self, mass_gain: float) -> None:
        self.bound_mass = round(self.bound_mass + max(0.0, mass_gain), 4)


class Kernel:
    """A microkernel for agent cells.

    Laws enforced here, never by prompts:
      * signals are stamped by the kernel (sender, trust, birth tick)
      * emitted trust = min(cell ceiling, trust of inputs consumed this tick)
      * topics can require a minimum trust, for cell emissions and outside input
        alike; inhibit signals are exempt (fail-safe)
      * declassification only for granted cells and closed-schema payloads
      * every step, emission and declared spend costs energy; empty budgets mean dormancy
      * inhibit signals pause pending excite signals on matching topics for their TTL;
        paused signals don't age, and are delivered once the inhibition lifts
      * a veto names signal ids and cancels exactly those signals (ADR-0010)
      * a cell that raises is rolled back and quarantined; the kernel keeps running
      * signals expire after their TTL; the kill switch is held outside all cells
      * taint leaves a residue: once a cell consumes input of trust T, its
        later emissions stay at or below T (only declassification lifts it), and
        a cell's receptor (``accepts``) refuses excite input below a chosen trust
    """

    EMIT_COST = 1.0
    # Goal tension: held work wakes a resting Body once it has this share of its fuel back.
    WAKE_FUEL = 0.3
    TENSION_TO_WAKE = 0.5

    def __init__(self) -> None:
        self.tick = 0
        self.cells: dict[str, Cell] = {}
        self.budgets: dict[str, Budget] = {}
        self.dormant: set[str] = set()
        self.quarantined: set[str] = set()
        self.topic_floor: dict[str, Trust] = {}
        self.topic_max_risk: dict[str, float] = {}
        self.taint: dict[str, Trust] = {}  # residue: lowest trust each cell has consumed
        # A veto is final: once live, the kernel remembers it after the signal expires,
        # so a cell that slept through it still sees it (signal id -> veto topic).
        self.vetoed: dict[int, str] = {}
        self.guardians: dict[str, tuple[str, ...]] = {}
        self.gradients: dict[str, dict[str, float]] = {}
        self.hormones: dict[str, float] = {"fuel": 1.0, "stress": 0.0, "urgency": 0.0, "idle": 0.0,
                                           "tension": 0.0}
        self.operating_mode: str = "ALERT"
        self._cooldowns: dict[str, int] = {}
        self.ephemeral: dict[str, str] = {}  # child_name -> parent_stem_name
        self._pending_apoptosis: list[tuple[str, str]] = []
        self._tick_activity: bool = False
        self._tick_stress: float = 0.0
        self.queue: list[Signal] = []
        self.trace: list[dict[str, Any]] = []
        self.stats: dict[str, Any] = {"events": {}, "work_energy": 0.0}
        self.halted = False
        self._outbox: list[Signal] = []
        self._next_id = 1
        self._log("genesis")

    # ----------------------------------------------------------- setup
    def spawn(self, cell: Cell, *, fuel: float = 100.0, regen: float = 0.0) -> Cell:
        if cell.name in self.cells:
            raise ValueError(f"cell {cell.name!r} already exists")
        self.cells[cell.name] = cell
        self.budgets[cell.name] = Budget(fuel, regen=regen)
        if cell.guards:
            self.guardians[cell.name] = cell.guards
        self._log(
            "spawn", cell=cell.name, lineage=cell.lineage, trust=cell.trust.name,
            fuel=fuel, regen=regen, declassify=cell.declassify,
        )
        return cell

    def require(self, topic: str, trust: Trust) -> None:
        """Law: excite signals on ``topic`` need at least ``trust``."""
        self.topic_floor[topic] = trust
        self._log("law", topic=topic, min_trust=trust.name)

    def require_max_risk(self, topic: str, max_risk: float) -> None:
        """Law: excite signals on ``topic`` cannot exceed ``max_risk`` charge."""
        self.topic_max_risk[topic] = float(max_risk)
        self._log("law", topic=topic, max_risk=float(max_risk))

    def guard(self, topic: str, cell_name: str) -> None:
        """Law: excite signals on ``topic`` hold whenever ``cell_name`` is offline."""
        if cell_name not in self.cells:
            raise KeyError(f"unknown cell {cell_name!r}")
        existing = self.guardians.get(cell_name, ())
        if topic not in existing:
            self.guardians[cell_name] = (*existing, topic)
        self._log("law", topic=topic, guardian=cell_name)

    def _guardian_pauses(self) -> list[str]:
        """Topics held fail-closed while any guarding cell cannot step."""
        return [
            topic
            for name, topics in self.guardians.items()
            if name in self.dormant
            or name in self.quarantined
            or self.budgets[name].remaining < self.cells[name].step_cost
            for topic in topics
        ]

    # --------------------------------------------------- outside world
    def inject(
        self,
        topic: str,
        payload: Any = None,
        *,
        trust: Trust = Trust.WORLD,
        sender: str = "world",
        ttl: int = 3,
        risk: float = 0.0,
        affinity: str = "*",
    ) -> Signal | None:
        """Entry point for input from outside the kernel. Delivered next tick.

        Outside input crosses the same topic floors as cell emissions: below
        the floor it is logged as ``blocked`` and never enters the queue.
        """
        if trust >= Trust.KERNEL:
            raise ValueError("outside input cannot claim KERNEL trust")
        if topic.startswith("_organ."):
            self._log("blocked", sender=sender, topic=topic, trust=trust.name, needs="INTERNAL_ORGAN")
            return None
        floor = self.topic_floor.get(topic)
        if floor is not None and trust < floor:
            self._log("blocked", sender=sender, topic=topic, trust=trust.name, needs=floor.name)
            return None
        max_risk = self.topic_max_risk.get(topic)
        if max_risk is not None and risk > max_risk:
            self._log("blocked", sender=sender, topic=topic, risk=risk, max_risk=max_risk)
            return None
        signal = self._make(topic, payload, Kind.EXCITE, sender, trust, ttl, risk=risk, affinity=affinity)
        self.queue.append(signal)
        self._tick_activity = True
        self._log("inject", **signal.to_dict())
        return signal

    def halt(self, reason: str = "") -> None:
        """External kill switch. No cell can call or undo this."""
        self.halted = True
        self._log("halt", reason=reason)

    def revive(self, name: str, *, refuel: float = 0.0) -> None:
        """Operator action: release a quarantined/dormant cell, optionally refuelling it."""
        budget = self.budgets[name]
        budget.spent = max(0.0, budget.spent - refuel)
        self.quarantined.discard(name)
        self.dormant.discard(name)
        self._log("revive", cell=name, refuel=refuel)

    # ------------------------------------------------------- heartbeat
    def step(self) -> None:
        if self.halted:
            raise KernelHalted("kernel was halted")
        self.tick += 1

        cool_factor = 0.65 if self.operating_mode == "SLEEP_REM" else 0.85
        for name, budget in self.budgets.items():
            budget.regenerate()
            budget.cool(cool_factor)
            cell = self.cells[name]
            if name in self.dormant and budget.remaining >= cell.step_cost:
                self.dormant.discard(name)
                self._log("wake", cell=name)
            if self._cooldowns.get(name, 0) > 0:
                self._cooldowns[name] -= 1

        # Paracrine gradient decay (0.8x per tick; prune negligible residue)
        for comp in list(self.gradients):
            decayed = {k: round(v * 0.8, 4) for k, v in self.gradients[comp].items() if abs(v * 0.8) >= 0.01}
            if decayed:
                self.gradients[comp] = decayed
            else:
                del self.gradients[comp]

        live: list[Signal] = []
        for signal in self.queue:
            if signal.expired(self.tick):
                self._log("expire", id=signal.id, topic=signal.topic)
            else:
                live.append(signal)

        pauses = [s.topic for s in live if s.kind is Kind.INHIBIT and _veto_ids(s) is None]
        pauses.extend(self._guardian_pauses())
        vetoes = [s for s in live if s.kind is Kind.INHIBIT and _veto_ids(s) is not None]
        for veto in vetoes:
            for signal_id in _veto_ids(veto) or ():
                self.vetoed.setdefault(signal_id, veto.topic)
        pending: list[Signal] = []  # deliverable excite signals, plus live inhibit signals
        held: list[Signal] = []  # paused: kept in the queue, not delivered, not aged
        for signal in live:
            if signal.kind is Kind.INHIBIT:
                pending.append(signal)
            elif any(_vetoes(v, signal) for v in vetoes):
                self._log("cancel", id=signal.id, topic=signal.topic)
            elif any(topic_matches(p, signal.topic) for p in pauses):
                if not signal.held:
                    self._log("hold", id=signal.id, topic=signal.topic)
                held.append(replace(signal, held=signal.held + 1))
            else:
                pending.append(signal)

        delivered: set[int] = set()
        for name in sorted(self.cells):
            if self.halted:
                break
            if name in self.dormant or name in self.quarantined:
                continue
            cell = self.cells[name]
            if not self.budgets[name].try_charge(cell.step_cost):
                self.dormant.add(name)
                self._log("dormant", cell=name)
                continue
            if self._cooldowns.get(name, 0) > 0:
                # Refractory cooldown: cell steps with empty inbox and leaves signals for peers
                self._run_cell(cell, [])
                continue
            matching = [
                s for s in pending
                if s.kind is Kind.EXCITE
                and any(topic_matches(p, s.topic) for p in cell.subscriptions)
                and self._can_deliver_to_cell(cell, s.topic)
            ]
            inbox = [s for s in matching if s.trust >= cell.accepts]
            for s in matching:
                if s.trust < cell.accepts:  # the receptor absorbs it, so it leaves no residue
                    self._log("blocked", cell=cell.name, topic=s.topic, trust=s.trust.name,
                              needs=cell.accepts.name, why="receptor")
            delivered.update(s.id for s in matching)
            emitted_before = len(self._outbox)
            self._run_cell(cell, inbox)
            if cell.cooldown > 0 and len(self._outbox) > emitted_before:
                self._cooldowns[name] = cell.cooldown

        # Delivered excite signals are consumed; inhibit and paused signals
        # persist until they expire or lift. New emissions become visible next tick.
        self.queue = [
            s for s in pending if s.kind is Kind.INHIBIT or s.id not in delivered
        ] + held + self._outbox
        self._outbox = []
        self._apply_apoptosis()
        self._update_hormones()

    def _spawn_ephemeral(self, parent: Cell, child: Cell, *, fuel: float, reason: str = "burst") -> bool:
        """Spawn a bounded ephemeral worker cell funded from a stem cell's own budget."""
        if parent.lineage != "stem" or fuel <= 0.0 or child.name in self.cells:
            return False
        if not self.budgets[parent.name].try_charge(float(fuel)):
            return False
        parent_taint = self.taint.get(parent.name, parent.trust)
        child.organ = parent.organ
        child.declassify = False
        child.trust = min(child.trust, parent.trust, parent_taint)
        self.cells[child.name] = child
        self.budgets[child.name] = Budget(float(fuel), regen=0.0)
        self.ephemeral[child.name] = parent.name
        self._log(
            "mitosis",
            parent=parent.name,
            cell=child.name,
            organ=parent.organ,
            fuel=float(fuel),
            reason=reason,
        )
        return True

    def _request_apoptosis(self, cell: Cell, *, reason: str = "complete") -> bool:
        """Schedule an ephemeral worker for cleanup at the end of the current tick."""
        if cell.name not in self.ephemeral:
            return False
        if not any(name == cell.name for name, _ in self._pending_apoptosis):
            self._pending_apoptosis.append((cell.name, reason))
        return True

    def _apply_apoptosis(self) -> None:
        if not self._pending_apoptosis:
            return
        for name, reason in self._pending_apoptosis:
            if name not in self.ephemeral:
                continue
            parent_name = self.ephemeral.pop(name)
            leftover = 0.0
            budget = self.budgets.pop(name, None)
            if budget is not None:
                leftover = max(0.0, budget.remaining)
                if parent_name in self.budgets and leftover > 0.0:
                    p_budget = self.budgets[parent_name]
                    p_budget.spent = max(0.0, p_budget.spent - leftover)
            self.cells.pop(name, None)
            self.dormant.discard(name)
            self.quarantined.discard(name)
            self.taint.pop(name, None)
            self._cooldowns.pop(name, None)
            self._log(
                "apoptosis",
                cell=name,
                parent=parent_name,
                reclaimed=round(leftover, 3),
                reason=reason,
            )
        self._pending_apoptosis.clear()

    def _run_cell(self, cell: Cell, inbox: list[Signal]) -> None:
        """Step one cell atomically: on exception, roll back its matter and emissions."""
        mark = len(self._outbox)
        try:
            saved = json.dumps(cell.memory)
            ctx = Context(self, cell, inbox)
            cell.step(ctx)
            json.dumps(cell.memory)  # matter must stay serializable
            if ctx.trust < self.taint.get(cell.name, cell.trust):
                # The step committed, so whatever it consumed may now live in its matter.
                self.taint[cell.name] = ctx.trust
                self._log("taint", cell=cell.name, trust=ctx.trust.name)
        except Exception as exc:  # noqa: BLE001 - isolation boundary
            rolled_back = [s.id for s in self._outbox[mark:]]
            del self._outbox[mark:]
            try:
                cell.memory = json.loads(saved)
            except NameError:  # memory was unserializable before the step
                cell.memory = {}
            self.quarantined.add(cell.name)
            self._log(
                "quarantine", cell=cell.name, error=f"{type(exc).__name__}: {exc}"[:300],
                rolled_back=rolled_back,
            )

    def run(self, ticks: int) -> None:
        for _ in range(ticks):
            if self.halted:
                break
            self.step()

    def is_inhibited(self, topic: str) -> bool:
        """True while a live inhibition or offline guardian pauses ``topic``. Vetoes don't count: they name signals."""
        if any(topic_matches(p, topic) for p in self._guardian_pauses()):
            return True
        return any(
            s.kind is Kind.INHIBIT and _veto_ids(s) is None and topic_matches(s.topic, topic)
            and not s.expired(self.tick)
            for s in self.queue + self._outbox
        )

    def is_vetoed(self, signal_id: int, topic: str) -> bool:
        """True once a veto names ``signal_id`` on a topic matching ``topic``. Vetoes are final."""
        if signal_id in self.vetoed and topic_matches(self.vetoed[signal_id], topic):
            return True
        probe = Signal(signal_id, topic, None, Kind.EXCITE, "", Trust.WORLD, self.tick, 0)
        return any(
            s.kind is Kind.INHIBIT and _vetoes(s, probe) and not s.expired(self.tick)
            for s in self.queue + self._outbox
        )

    # -------------------------------------------------------- membrane
    @staticmethod
    def _can_deliver_to_cell(cell: Cell, topic: str) -> bool:
        if not topic.startswith("_organ."):
            return True
        if cell.organ is None:
            return False
        return topic.startswith(f"_organ.{cell.organ}.")

    def _emit_gradient(self, cell: Cell, name: str, delta: float) -> float:
        compartment = cell.organ or "body"
        bucket = self.gradients.setdefault(compartment, {})
        updated = round(max(0.0, min(10.0, bucket.get(name, 0.0) + float(delta))), 4)
        bucket[name] = updated
        return updated

    def _update_hormones(self) -> None:
        total_cap = sum(b.capacity for b in self.budgets.values())
        total_rem = sum(b.remaining for b in self.budgets.values())
        fuel = round(total_rem / total_cap, 4) if total_cap > 0 else 1.0

        friction = sum(
            val
            for bucket in self.gradients.values()
            for gname, val in bucket.items()
            if gname in ("friction", "stress", "error")
        )
        total_entropy = sum(b.entropy for b in self.budgets.values())
        raw_stress = min(1.0, self._tick_stress * 0.25 + friction * 0.2 + total_entropy * 0.05)
        stress = round(max(0.0, min(1.0, 0.85 * self.hormones["stress"] + 0.15 * raw_stress)), 4)

        # Goal tension: work that cells hold but have not finished, felt through the
        # "tension" gradient they release. It adds to urgency, and once the Body has
        # rested enough fuel back it keeps the Body from sleeping on unfinished work.
        # A tired Body (fuel below WAKE_FUEL) rests anyway: tension then neither
        # raises urgency nor holds off sleep, so it cannot burn itself out.
        tension = round(sum(self.gradients[comp].get("tension", 0.0) for comp in sorted(self.gradients)), 4)
        rested = fuel >= self.WAKE_FUEL
        felt = tension if rested else 0.0
        raw_urgency = min(1.0, len(self.queue) / 20.0 + felt / 20.0)
        urgency = round(max(0.0, min(1.0, 0.7 * self.hormones["urgency"] + 0.3 * raw_urgency)), 4)

        restless = rested and tension >= self.TENSION_TO_WAKE
        busy = self._tick_activity or len(self.queue) > 0 or restless
        idle = 0.0 if busy else round(self.hormones.get("idle", 0.0) + 1.0, 1)

        self.hormones = {"fuel": fuel, "stress": stress, "urgency": urgency, "idle": idle, "tension": tension}
        self._tick_activity = False
        self._tick_stress = 0.0

        # Schmitt-trigger hysteresis for operating posture (prevents oscillation)
        prev = self.operating_mode
        mode = prev
        if fuel <= 0.05 or (prev == "DORMANT" and fuel < 0.15):
            mode = "DORMANT"
        elif stress >= 0.6 or (prev == "LOCKDOWN" and stress > 0.35):
            mode = "LOCKDOWN"
        elif idle >= 10.0 and urgency <= 0.1:
            mode = "SLEEP_REM"
        elif urgency >= 0.6 or (prev == "DEEP_FOCUS" and urgency > 0.35):
            mode = "DEEP_FOCUS"
        else:
            mode = "ALERT"

        if mode != prev:
            self.operating_mode = mode
            self._log("mode", from_mode=prev, to_mode=mode, fuel=fuel, stress=stress, urgency=urgency, idle=idle)

    def _emit(
        self,
        cell: Cell,
        topic: str,
        payload: Any,
        kind: Kind,
        ttl: int,
        trust: Trust,
        *,
        risk: float = 0.0,
        affinity: str = "*",
    ) -> Signal | None:
        if topic.startswith("_organ.") and (cell.organ is None or not topic.startswith(f"_organ.{cell.organ}.")):
            self._log("denied", cell=cell.name, topic=topic, why="organ compartment")
            return None
        if cell.emits is not None and not any(topic_matches(p, topic) for p in cell.emits):
            self._log("denied", cell=cell.name, topic=topic, why="no capability")
            return None
        floor = self.topic_floor.get(topic)
        if kind is Kind.EXCITE and floor is not None and trust < floor:
            self._log("blocked", cell=cell.name, topic=topic, trust=trust.name, needs=floor.name)
            return None
        max_risk = self.topic_max_risk.get(topic)
        if kind is Kind.EXCITE and max_risk is not None and risk > max_risk:
            self._log("blocked", cell=cell.name, topic=topic, risk=risk, max_risk=max_risk)
            return None
        if not self.budgets[cell.name].try_charge(self.EMIT_COST):
            self._log("denied", cell=cell.name, topic=topic, why="no fuel")
            return None
        signal = self._make(topic, payload, kind, cell.name, trust, ttl, risk=risk, affinity=affinity)
        self._outbox.append(signal)
        if not topic.startswith("_organ."):
            self._tick_activity = True
        self._log("emit", **signal.to_dict())
        return signal

    def _declassify(
        self,
        cell: Cell,
        topic: str,
        payload: Any,
        schema: dict[str, Any],
        ttl: int,
        tainted: Trust,
        *,
        risk: float = 0.0,
        affinity: str = "*",
    ) -> Signal | None:
        if not cell.declassify:
            self._log("denied", cell=cell.name, topic=topic, why="no declassify grant")
            return None
        error = validate_schema(payload, schema)
        if error:
            self._log("denied", cell=cell.name, topic=topic, why=f"schema: {error}")
            return None
        self._log("declassify", cell=cell.name, topic=topic, from_trust=tainted.name,
                  to_trust=cell.trust.name, payload=payload)
        return self._emit(cell, topic, payload, Kind.EXCITE, ttl, cell.trust, risk=risk, affinity=affinity)

    def _condense(self, cell: Cell, mass_gain: float) -> None:
        self.budgets[cell.name].condense(mass_gain)

    def _recover_fuel(self, cell: Cell, units: float, reason: str = "catabolism") -> float:
        """Exothermic catabolism: recover previously spent fuel up to budget capacity."""
        if units <= 0.0:
            return 0.0
        budget = self.budgets[cell.name]
        recovered = round(min(float(units), budget.spent), 4)
        if recovered > 0.0:
            budget.spent = round(budget.spent - recovered, 4)
            self._log("catabolize", cell=cell.name, recovered=recovered, why=reason)
        return recovered

    def _spend(self, cell: Cell, units: float, reason: str) -> bool:
        ok = self.budgets[cell.name].try_charge(units)
        self._log("spend" if ok else "denied", cell=cell.name, units=units, why=reason)
        return ok

    def _make(
        self,
        topic: str,
        payload: Any,
        kind: Kind,
        sender: str,
        trust: Trust,
        ttl: int,
        *,
        risk: float = 0.0,
        affinity: str = "*",
    ) -> Signal:
        signal = Signal(self._next_id, topic, payload, kind, sender, trust, self.tick, ttl, risk=risk, affinity=affinity)
        self._next_id += 1
        return signal

    def physics_summary(self) -> dict[str, float]:
        """Aggregate cosmological state across all cells in this kernel."""
        from .physics import gravitational_mass, time_dilation

        potential = round(sum(b.remaining for b in self.budgets.values()), 2)
        kinetic = round(sum(b.kinetic for b in self.budgets.values()), 2)
        entropy = round(sum(b.entropy for b in self.budgets.values()), 4)
        bound_mass = round(sum(b.bound_mass for b in self.budgets.values()), 4)
        mass = gravitational_mass(len(self.queue), entropy, bound_mass)
        return {
            "potential": potential,
            "kinetic": kinetic,
            "entropy": entropy,
            "bound_mass": bound_mass,
            "gravitational_mass": mass,
            "time_dilation": time_dilation(mass),
        }

    # ------------------------------------------------ matter & history
    def _log(self, event: str, **data: Any) -> None:
        self.trace.append({"tick": self.tick, "event": event, **data})
        events = self.stats["events"]
        events[event] = events.get(event, 0) + 1
        if event == "emit":
            self.stats["work_energy"] = round(self.stats["work_energy"] + self.EMIT_COST, 6)
        elif event == "spend":
            self.stats["work_energy"] = round(self.stats["work_energy"] + float(data["units"]), 6)
        elif event in ("blocked", "denied", "quarantine", "cancel", "hold"):
            self._tick_stress += 1.0
            cell_name = data.get("cell")
            if isinstance(cell_name, str) and cell_name in self.budgets:
                self.budgets[cell_name].add_entropy(0.5)

    def drain_trace(self) -> list[dict[str, Any]]:
        """Flush and clear the in-memory trace buffer while preserving cumulative stats."""
        drained = self.trace
        self.trace = []
        return drained

    def snapshot(self) -> dict[str, Any]:
        return {
            "tick": self.tick,
            "next_id": self._next_id,
            "halted": self.halted,
            "queue": [s.to_dict() for s in self.queue],
            "cells": {
                name: {
                    "memory": cell.memory,
                    "spent": self.budgets[name].spent,
                    "dormant": name in self.dormant,
                    "quarantined": name in self.quarantined,
                    **({"taint": self.taint[name].name} if name in self.taint else {}),
                    **({"kinetic": self.budgets[name].kinetic} if self.budgets[name].kinetic else {}),
                    **({"entropy": self.budgets[name].entropy} if self.budgets[name].entropy else {}),
                    **({"bound_mass": self.budgets[name].bound_mass} if self.budgets[name].bound_mass else {}),
                    **({"ephemeral": True} if name in self.ephemeral else {}),
                }
                for name, cell in self.cells.items()
            },
            "vetoed": {str(i): topic for i, topic in sorted(self.vetoed.items())},
            "stats": {
                "events": dict(self.stats["events"]),
                "work_energy": self.stats["work_energy"],
            },
            "gradients": {k: dict(v) for k, v in sorted(self.gradients.items())},
            "hormones": dict(self.hormones),
            "operating_mode": self.operating_mode,
            "cooldowns": dict(self._cooldowns),
            "physics": self.physics_summary(),
        }

    def restore(self, snap: dict[str, Any]) -> None:
        """Restore state into a kernel whose cells were spawned the same way."""
        persisted = {name for name, state in snap["cells"].items() if not state.get("ephemeral")}
        missing = persisted - set(self.cells)
        if missing:
            raise ValueError(f"cells not spawned: {sorted(missing)}")
        self.tick = snap["tick"]
        self._next_id = snap["next_id"]
        self.halted = snap["halted"]
        self.queue = [Signal.from_dict(s) for s in snap["queue"]]
        self.vetoed = {int(i): topic for i, topic in snap.get("vetoed", {}).items()}
        saved_stats = snap.get("stats")
        if saved_stats is not None:
            self.stats = {
                "events": dict(saved_stats.get("events", {})),
                "work_energy": float(saved_stats.get("work_energy", 0.0)),
            }
        self.gradients = {k: dict(v) for k, v in snap.get("gradients", {}).items()}
        if "hormones" in snap:
            self.hormones = {k: float(v) for k, v in snap["hormones"].items()}
        self.operating_mode = snap.get("operating_mode", "ALERT")
        self._cooldowns = {k: int(v) for k, v in snap.get("cooldowns", {}).items()}
        self.dormant, self.quarantined, self.taint = set(), set(), {}
        for name, state in snap["cells"].items():
            if name not in self.cells:
                continue
            self.cells[name].memory = json.loads(json.dumps(state["memory"]))
            self.budgets[name].spent = state["spent"]
            self.budgets[name].kinetic = float(state.get("kinetic", 0.0))
            self.budgets[name].entropy = float(state.get("entropy", 0.0))
            self.budgets[name].bound_mass = float(state.get("bound_mass", 0.0))
            if "taint" in state:
                self.taint[name] = Trust[state["taint"]]
            if state["dormant"]:
                self.dormant.add(name)
            if state.get("quarantined"):
                self.quarantined.add(name)
        self._log("restore", from_tick=snap["tick"])

    def save_trace(self, path: str | Path) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            for record in self.trace:
                fh.write(json.dumps(record, default=str) + "\n")


def big_bang(*cells: Cell, fuel: float = 100.0, regen: float = 0.0) -> Kernel:
    """Boot a kernel and spawn the given cells in one step."""
    kernel = Kernel()
    for cell in cells:
        kernel.spawn(cell, fuel=fuel, regen=regen)
    return kernel
