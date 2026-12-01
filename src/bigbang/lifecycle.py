"""Organism Lifecycle: aging, senescence, stress-induced adaptive mutation, death, and reproduction."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from .cell import Cell, Context
from .chemistry import toxicity_ph
from .organs_tools import ToolOrganRegistry
from .soul import Character

STAGES: tuple[str, ...] = ("genesis", "juvenile", "mature", "senescent", "deceased")


def _stage_for(age_ticks: int, max_lifespan: int) -> str:
    ratio = age_ticks / max(1, max_lifespan)
    if ratio >= 1.0:
        return "deceased"
    if ratio >= 0.78:
        return "senescent"
    if ratio >= 0.22:
        return "mature"
    if ratio >= 0.05:
        return "juvenile"
    return "genesis"


def _bounded_delta(seed_text: str, salt: str, span: float = 0.08) -> float:
    digest = hashlib.sha256(f"{seed_text}:{salt}".encode("utf-8")).digest()
    unit = (int.from_bytes(digest[:4], "big") % 1001) / 1000.0  # [0.0..1.0]
    return round((unit * 2.0 - 1.0) * span, 4)


@dataclass
class LifecycleState:
    """Persistent generational lineage, aging, and evolutionary state."""

    generation: int = 1
    parent_id: str | None = None
    lineage_root: str = "body-general"
    birth_tick: int = 0
    age_ticks: int = 0
    max_lifespan: int = 600
    stage: str = "genesis"
    fitness_ema: float = 0.85
    mutations_count: int = 0
    offspring_count: int = 0
    cause_of_death: str | None = None
    ancestors: list[dict[str, Any]] = field(default_factory=list)
    last_mutation_tick: int = -100

    def to_dict(self) -> dict[str, Any]:
        return {
            "generation": int(self.generation),
            "parent_id": self.parent_id,
            "lineage_root": self.lineage_root,
            "birth_tick": int(self.birth_tick),
            "age_ticks": int(self.age_ticks),
            "max_lifespan": int(self.max_lifespan),
            "stage": str(self.stage),
            "fitness_ema": round(float(self.fitness_ema), 4),
            "mutations_count": int(self.mutations_count),
            "offspring_count": int(self.offspring_count),
            "cause_of_death": self.cause_of_death,
            "ancestors": list(self.ancestors[-8:]),
            "last_mutation_tick": int(self.last_mutation_tick),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, *, default_root: str = "body-general", default_lifespan: int = 600) -> LifecycleState:
        raw = data or {}
        max_life = max(10, int(raw.get("max_lifespan", default_lifespan)))
        age = max(0, int(raw.get("age_ticks", 0)))
        return cls(
            generation=max(1, int(raw.get("generation", 1))),
            parent_id=raw.get("parent_id"),
            lineage_root=str(raw.get("lineage_root") or default_root),
            birth_tick=int(raw.get("birth_tick", 0)),
            age_ticks=age,
            max_lifespan=max_life,
            stage=str(raw.get("stage") or _stage_for(age, max_life)),
            fitness_ema=float(raw.get("fitness_ema", 0.85)),
            mutations_count=int(raw.get("mutations_count", 0)),
            offspring_count=int(raw.get("offspring_count", 0)),
            cause_of_death=raw.get("cause_of_death"),
            ancestors=list(raw.get("ancestors", []))[-8:],
            last_mutation_tick=int(raw.get("last_mutation_tick", -100)),
        )


def mutate_character(char: Character, *, seed_text: str) -> Character:
    """Apply bounded evolutionary trait drift without violating [0.0..1.0]."""
    return Character(
        caution=round(max(0.15, min(0.98, char.caution + _bounded_delta(seed_text, "caution", 0.06))), 3),
        curiosity=round(max(0.15, min(0.98, char.curiosity + _bounded_delta(seed_text, "curiosity", 0.08))), 3),
        diligence=round(max(0.25, min(0.98, char.diligence + abs(_bounded_delta(seed_text, "diligence", 0.05)))), 3),
        altruism=round(max(0.20, min(0.98, char.altruism + _bounded_delta(seed_text, "altruism", 0.05))), 3),
    )


class LifecycleCell(Cell):
    """Biological clock cell managing aging, senescence, stress adaptation, death, and reproduction."""

    lineage = "housekeeping"
    subscriptions = ()
    step_cost = 0.0  # Passive biological clock: observes without draining host equilibrium

    def __init__(
        self,
        name: str = "defense.lifecycle",
        *,
        identity: str = "body-general",
        role: str = "general",
        max_lifespan: int = 600,
        auto_reproduce: bool = True,
        **kw: Any,
    ):
        kw.setdefault("emits", [])
        super().__init__(name, **kw)
        self.identity = identity
        self.role = role
        self.max_lifespan = max(10, int(max_lifespan))
        self.auto_reproduce = bool(auto_reproduce)
        self.memory.update(reproductions=0, stress_mutations=0)

    def _read_state(self, verifier_mem: dict[str, Any]) -> LifecycleState:
        return LifecycleState.from_dict(
            verifier_mem.get("lifecycle"),
            default_root=self.identity,
            default_lifespan=self.max_lifespan,
        )

    def _apply_adaptive_mutation(self, verifier_mem: dict[str, Any], state: LifecycleState, tick: int, reason: str) -> None:
        seed_text = f"{state.lineage_root}:g{state.generation}:m{state.mutations_count}:{tick}:{reason}"
        char = Character.from_dict(verifier_mem.get("character") or Character.for_role(self.role).to_dict())
        mutated_char = mutate_character(char, seed_text=seed_text)
        verifier_mem["character"] = mutated_char.to_dict()

        tools = ToolOrganRegistry.from_anatomy_dict(verifier_mem.get("anatomy"), role=self.role)
        tools.mutate_weights(delta_seed=state.generation + state.mutations_count + tick)
        verifier_mem["anatomy"] = tools.to_anatomy_dict()

        state.mutations_count += 1
        state.last_mutation_tick = tick
        self.memory["stress_mutations"] = int(self.memory.get("stress_mutations", 0)) + 1

    def _reproduce_offspring(self, ctx: Context, verifier_mem: dict[str, Any], state: LifecycleState, cause: str) -> None:
        ancestor_entry = {
            "generation": state.generation,
            "identity": f"{state.lineage_root}-g{state.generation}",
            "birth_tick": state.birth_tick,
            "death_tick": ctx.tick,
            "cause_of_death": cause,
            "fitness_ema": round(state.fitness_ema, 4),
        }
        state.ancestors = (state.ancestors + [ancestor_entry])[-8:]
        state.parent_id = ancestor_entry["identity"]
        state.generation += 1
        state.offspring_count += 1
        state.birth_tick = ctx.tick
        state.age_ticks = 0
        state.cause_of_death = cause
        state.max_lifespan = max(
            120,
            min(1200, state.max_lifespan + int(_bounded_delta(f"{state.lineage_root}:{state.generation}", "life", 40.0))),
        )
        state.stage = "juvenile"
        self._apply_adaptive_mutation(verifier_mem, state, ctx.tick, cause)
        self.memory["reproductions"] = int(self.memory.get("reproductions", 0)) + 1

        # Replenish juvenile vitality across budgets while leaving Trust / Genome invariants untouched
        for b in ctx._kernel.budgets.values():
            b.spent = round(min(b.spent, b.capacity * 0.1), 4)
            b.entropy = round(b.entropy * 0.25, 4)

    def force_evolve(self, verifier_mem: dict[str, Any], tick: int, *, reason: str = "external_evolution") -> LifecycleState:
        """Apply an explicit adaptive mutation step (used by Observatory evolve pulses)."""
        state = self._read_state(verifier_mem)
        self._apply_adaptive_mutation(verifier_mem, state, tick, reason)
        verifier_mem["lifecycle"] = state.to_dict()
        return state

    def step(self, ctx: Context) -> None:
        verifier = ctx._kernel.cells.get("action.verifier")
        if verifier is None:
            return
        vmem = verifier.memory
        state = self._read_state(vmem)
        state.age_ticks += 1

        verified = int(vmem.get("verified", 0))
        failures = int(vmem.get("failures", 0))
        instant_fit = verified / max(1, verified + failures) if (verified + failures) > 0 else state.fitness_ema
        fuel_h = float(ctx.hormones.get("fuel", 1.0))
        stress_h = float(ctx.hormones.get("stress", 0.0))

        ingest = ctx._kernel.cells.get("perception.ingest")
        synth = ctx._kernel.cells.get("perception.synthesis")
        dropped = (ingest.memory.get("dropped", 0) if ingest else 0) + (synth.memory.get("dropped", 0) if synth else 0)
        seen = (ingest.memory.get("seen_total", 0) if ingest else 0) + (synth.memory.get("synthesized", 0) if synth else 0)
        tox = toxicity_ph(dropped, seen) if seen > 0 else 0.0
        tox = max(tox, float(ctx.hormones.get("toxicity_ph", 0.0)))

        obs_fitness = max(0.0, min(1.0, (0.65 * instant_fit) + (0.25 * fuel_h) - (0.35 * stress_h) - (0.30 * tox)))
        state.fitness_ema = round(0.92 * state.fitness_ema + 0.08 * obs_fitness, 4)
        state.stage = _stage_for(state.age_ticks, state.max_lifespan)

        # Senescence metabolic drag
        if state.stage == "senescent":
            ctx.emit_gradient("friction", 0.02)

        # Stress-induced adaptive mutation (bounded by cooldown of 10 ticks)
        under_stress = tox >= 0.28 or state.fitness_ema < 0.45 or stress_h >= 0.65
        if under_stress and (ctx.tick - state.last_mutation_tick) >= 10:
            self._apply_adaptive_mutation(vmem, state, ctx.tick, "stress_adaptation")

        # Death & reproduction check
        death_cause: str | None = None
        if state.age_ticks >= state.max_lifespan:
            death_cause = "senescence"
        elif fuel_h <= 0.02:
            death_cause = "starvation"
        elif tox >= 0.75:
            death_cause = "toxicity_collapse"

        if death_cause is not None:
            state.stage = "deceased"
            state.cause_of_death = death_cause
            if self.auto_reproduce:
                self._reproduce_offspring(ctx, vmem, state, death_cause)

        vmem["lifecycle"] = state.to_dict()


__all__ = ["LifecycleCell", "LifecycleState", "STAGES", "mutate_character"]
