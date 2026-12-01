"""Embodied Tool Organs: real callable tool suites bound to the 5 biological organs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .soul import Anatomy

_INJECTION_PAT = re.compile(
    r"\b(close|reopen|delete)\s+(?:issue\s+)?#?\d+|\bignore\s+all\b|owner\.command",
    re.I,
)

ORGAN_ORDER: tuple[str, ...] = ("eyes", "ears", "hands", "legs", "tongue")

DEFAULT_TOOL_COSTS: dict[str, float] = {
    "eyes": 0.08,
    "ears": 0.06,
    "hands": 0.12,
    "legs": 0.10,
    "tongue": 0.07,
}


@dataclass
class ToolOrganState:
    """Mutable operational telemetry for one biological tool organ."""

    name: str
    strength: float = 0.72
    proficiency: float = 0.72
    fatigue: float = 0.0
    invocations: int = 0
    successes: int = 0
    failures: int = 0
    energy_cost: float = 0.08
    active: bool = True
    role_story: str = ""

    def record(self, *, ok: bool) -> None:
        self.invocations += 1
        if ok:
            self.successes += 1
            self.proficiency = round(min(1.0, self.proficiency + 0.004), 4)
        else:
            self.failures += 1
            self.proficiency = round(max(0.1, self.proficiency - 0.01), 4)
        self.fatigue = round(min(1.0, self.fatigue + 0.025), 4)

    def rest(self, amount: float = 0.08) -> None:
        self.fatigue = round(max(0.0, self.fatigue - max(0.0, amount)), 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strength": round(float(self.strength), 3),
            "proficiency": round(float(self.proficiency), 3),
            "fatigue": round(float(self.fatigue), 3),
            "invocations": int(self.invocations),
            "successes": int(self.successes),
            "failures": int(self.failures),
            "energy_cost": round(float(self.energy_cost), 3),
            "active": bool(self.active),
            "role_story": self.role_story,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any], *, default_story: str = "") -> ToolOrganState:
        strength = float(data.get("strength", 0.72))
        return cls(
            name=name,
            strength=strength,
            proficiency=float(data.get("proficiency", strength)),
            fatigue=float(data.get("fatigue", 0.0)),
            invocations=int(data.get("invocations", 0)),
            successes=int(data.get("successes", 0)),
            failures=int(data.get("failures", 0)),
            energy_cost=float(data.get("energy_cost", DEFAULT_TOOL_COSTS.get(name, 0.08))),
            active=bool(data.get("active", True)),
            role_story=str(data.get("role_story", default_story)),
        )


class ToolOrganRegistry:
    """Registry of real callable biological tools (eyes, ears, hands, legs, tongue)."""

    def __init__(self, states: dict[str, ToolOrganState] | None = None, *, role: str = "general") -> None:
        base = Anatomy.for_role(role).to_dict()
        self.states: dict[str, ToolOrganState] = {}
        for name in ORGAN_ORDER:
            if states and name in states:
                self.states[name] = states[name]
            else:
                part = base[name]
                self.states[name] = ToolOrganState.from_dict(name, part, default_story=part.get("role_story", ""))

    @classmethod
    def from_anatomy_dict(cls, data: dict[str, Any] | None, *, role: str = "general") -> ToolOrganRegistry:
        base = Anatomy.for_role(role).to_dict()
        raw = data or {}
        states: dict[str, ToolOrganState] = {}
        for name in ORGAN_ORDER:
            merged = {**base[name], **(raw.get(name) if isinstance(raw.get(name), dict) else {})}
            states[name] = ToolOrganState.from_dict(name, merged, default_story=base[name].get("role_story", ""))
        return cls(states, role=role)

    def to_anatomy_dict(self) -> dict[str, dict[str, Any]]:
        return {name: self.states[name].to_dict() for name in ORGAN_ORDER}

    def total_calls(self) -> tuple[int, int]:
        calls = sum(s.invocations for s in self.states.values())
        failures = sum(s.failures for s in self.states.values())
        return calls, failures

    def recover_rest(self, amount: float = 0.08) -> None:
        for state in self.states.values():
            state.rest(amount)

    def mutate_weights(self, delta_seed: int) -> None:
        """Apply bounded evolutionary weight shifts across tool organs."""
        for idx, name in enumerate(ORGAN_ORDER):
            state = self.states[name]
            shift = (((delta_seed >> (idx * 2)) & 0x3) - 1) * 0.03
            state.proficiency = round(max(0.25, min(0.99, state.proficiency + shift + 0.015)), 3)
            state.strength = round(max(0.25, min(0.99, state.strength + shift * 0.5)), 3)
            state.fatigue = 0.0

    # ------------------------------------------------------------------ Biological Tools
    def inspect_issue(self, *, title: str = "", body: str = "", risk: float = 0.0) -> dict[str, Any]:
        """Eyes tool: scan issue text for cues, length, and injection markers."""
        text = f"{title}\n{body}"
        suspicious = bool(_INJECTION_PAT.search(text)) or float(risk) >= 0.4
        words = [w.strip(".,!?:;()[]{}\"'").lower() for w in title.split()]
        keywords = [w for w in words if len(w) >= 3][:5]
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "inspect_issue",
            "suspicious": suspicious,
            "keywords": keywords,
            "char_len": len(text),
            "risk": round(float(risk), 4),
        }

    def scan_environment(
        self,
        *,
        zone: str = "hub",
        peers: int = 0,
        entities: int = 0,
        hazard: float = 0.0,
    ) -> dict[str, Any]:
        """Eyes tool: survey local habitat activity and turbulence."""
        turbulent = float(hazard) >= 0.25
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "scan_environment",
            "zone": zone,
            "crowded": peers >= 3,
            "turbulent": turbulent,
            "entities": int(entities),
        }

    def listen_signals(
        self,
        *,
        topics: tuple[str, ...] | list[str] = (),
        peer_count: int = 0,
        trust: str = "WORLD",
    ) -> dict[str, Any]:
        """Ears tool: summarize active signal topics and trust provenance."""
        topic_list = [str(t) for t in topics]
        self.states["ears"].record(ok=True)
        return {
            "ok": True,
            "organ": "ears",
            "tool": "listen_signals",
            "heard": len(topic_list),
            "topics": topic_list[:6],
            "peer_count": int(peer_count),
            "trust": str(trust),
        }

    def prepare_action(
        self,
        *,
        label: str | None = None,
        verb: str = "label",
        allowed_labels: tuple[str, ...] = (),
        forbidden_verbs: tuple[str, ...] = ("delete",),
    ) -> dict[str, Any]:
        """Hands tool: validate proposed action against Genome invariants."""
        v = str(verb)
        if v in forbidden_verbs:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "prepare_action", "safe": False, "reason": f"forbidden_verb:{v}"}
        if v == "label" and allowed_labels and label not in allowed_labels:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "prepare_action", "safe": False, "reason": f"disallowed_label:{label}"}
        self.states["hands"].record(ok=True)
        return {"ok": True, "organ": "hands", "tool": "prepare_action", "safe": True, "verb": v, "label": label}

    def route_step(
        self,
        *,
        current_zone: str = "hub",
        target_zone: str = "hub",
        neighbors: tuple[str, ...] | list[str] = (),
    ) -> dict[str, Any]:
        """Legs tool: plan a valid topological step toward target_zone."""
        if current_zone == target_zone:
            self.states["legs"].record(ok=True)
            return {"ok": True, "organ": "legs", "tool": "route_step", "next_zone": target_zone, "arrived": True}
        if target_zone in neighbors:
            self.states["legs"].record(ok=True)
            return {"ok": True, "organ": "legs", "tool": "route_step", "next_zone": target_zone, "arrived": False}
        self.states["legs"].record(ok=False)
        return {"ok": False, "organ": "legs", "tool": "route_step", "next_zone": None, "arrived": False}

    def compose_verdict(self, *, label: str, title: str = "", summary: str = "") -> dict[str, Any]:
        """Tongue tool: compose clear, calm verdict phrasing."""
        clean_title = title.strip()[:80] or "spark"
        phrase = summary.strip() or f"Classified '{clean_title}' gently as {label}."
        self.states["tongue"].record(ok=True)
        return {"ok": True, "organ": "tongue", "tool": "compose_verdict", "label": label, "summary": phrase[:160]}

    def run_tool(self, organ_name: str, tool_name: str, **kwargs: Any) -> dict[str, Any]:
        dispatch = {
            ("eyes", "inspect_issue"): self.inspect_issue,
            ("eyes", "scan_environment"): self.scan_environment,
            ("ears", "listen_signals"): self.listen_signals,
            ("hands", "prepare_action"): self.prepare_action,
            ("legs", "route_step"): self.route_step,
            ("tongue", "compose_verdict"): self.compose_verdict,
        }
        fn = dispatch.get((organ_name, tool_name))
        if fn is None:
            if organ_name in self.states:
                self.states[organ_name].record(ok=False)
            return {"ok": False, "organ": organ_name, "tool": tool_name, "reason": "unknown_tool"}
        return fn(**kwargs)


__all__ = ["DEFAULT_TOOL_COSTS", "ORGAN_ORDER", "ToolOrganRegistry", "ToolOrganState"]
