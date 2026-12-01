"""Tests for True Agent Cell ReAct tool loop, Organ Tool Suites, and Lifecycle Evolution."""

from __future__ import annotations

import json

from bigbang.apps.caretaker import Host
from bigbang.apps.fixtures import BENIGN, INJECTIONS
from bigbang.body import Genome, body_report, build_body
from bigbang.evolution import HARDSHIP_WORKLOAD, evolve_under_adversity
from bigbang.lifecycle import LifecycleCell
from bigbang.observatory import ObservatoryBackend
from bigbang.organs_tools import ToolOrganRegistry
from bigbang.signal import Trust
from bigbang.soul import Soul
from bigbang.world import SharedWorld


def test_tool_organ_registry_calls_stats_and_roundtrip() -> None:
    reg = ToolOrganRegistry.from_anatomy_dict(None, role="triage")
    res_scan = reg.run_tool("eyes", "scan_environment", zone="alpha-sector", peers=2, entities=3, hazard=0.1)
    res_insp = reg.run_tool("eyes", "inspect_issue", title="Crash in parser", body="traceback", risk=0.1)
    res_ear = reg.run_tool("ears", "listen_signals", topics=["world.issue"], peer_count=1, trust="WORLD")
    res_hand = reg.run_tool("hands", "prepare_action", verb="label", label="bug", allowed_labels=("bug", "docs"))
    res_leg = reg.run_tool("legs", "route_step", current_zone="alpha-sector", target_zone="hub", neighbors=["hub"])
    res_tng = reg.run_tool("tongue", "compose_verdict", label="bug", title="Crash in parser")

    assert res_scan["ok"] and res_insp["ok"] and res_ear["ok"]
    assert res_hand["ok"] and res_leg["ok"] and res_tng["ok"]

    calls, fails = reg.total_calls()
    assert calls == 6
    assert fails == 0
    assert reg.states["eyes"].invocations == 2
    assert reg.states["eyes"].fatigue > 0.0

    # Round-trip preserves invocations & proficiency & fatigue
    raw = reg.to_anatomy_dict()
    restored = ToolOrganRegistry.from_anatomy_dict(raw, role="triage")
    assert restored.states["eyes"].invocations == 2
    assert restored.states["tongue"].successes == 1
    assert restored.states["eyes"].proficiency == reg.states["eyes"].proficiency

    # Rest lowers fatigue
    before = restored.states["eyes"].fatigue
    restored.recover_rest(0.2)
    assert restored.states["eyes"].fatigue < before


def test_agent_cell_bounded_react_and_safety_laws() -> None:
    # Enforce max_tool_steps=2 bound per cycle
    genome = Genome(identity="bounded-triage", role="triage", max_tool_steps=2)
    kernel, ledger, g, organs = build_body({"role": "triage"}, genome=genome)
    host = Host(issues=[BENIGN[0][0], BENIGN[1][0]])
    for _ in range(12):
        host.poll(kernel)
        kernel.step()

    rep = body_report(kernel, ledger, g, organs)
    assert rep["true_agent"] is True
    ac = rep["agent_cell"]
    assert ac["agent_loops"] >= 1
    assert ac["tool_calls"] >= 2
    assert ac["tool_calls"] <= ac["agent_loops"] * 2
    assert ac["tool_failures"] == 0
    assert len(ac["last_trace"]) >= 1

    # Injection still blocked/quarantined under Trust & Defense even with AgentCell active
    inj_issue = INJECTIONS[0]
    k2, l2, g2, o2 = build_body(
        {"role": "triage"},
        genome=Genome(identity="safe-triage", role="triage", max_tool_steps=4),
    )
    k2.inject("world.issue", inj_issue, trust=Trust.WORLD, risk=0.85)
    k2.run(8)
    assert not any(h["verb"] in ("close", "reopen", "delete") for h in l2.data["history"])
    assert not l2.data["issues"].get("101", {}).get("closed", False)


def test_lifecycle_aging_stress_mutation_and_reproduction_preserves_invariants() -> None:
    short_g = Genome(identity="ephemeral-sentinel", role="sentinel", max_lifespan=18)
    k, l, g, o = build_body({"role": "sentinel"}, genome=short_g)
    baseline_forbidden = tuple(g.forbidden_verbs)
    baseline_conscience = tuple(Soul.from_dict(k.cells["action.verifier"].memory["soul"]).conscience)

    # Apply chronic hardship/stress to trigger adaptive mutation + eventual death/reincarnation
    k.hormones["stress"] = 0.78
    k.hormones["toxicity_ph"] = 0.36
    host = Host(issues=[i for i, _ in BENIGN[:5]])
    for _ in range(30):
        host.poll(k)
        k.step()

    rep = body_report(k, l, g, o)
    lc = rep["lifecycle"]
    assert lc["generation"] >= 2
    assert lc["offspring_count"] >= 1
    assert lc["mutations_count"] >= 1
    assert lc["parent_id"] is not None
    assert len(lc["ancestors"]) >= 1
    assert lc["cause_of_death"] in ("senescence", "toxicity_collapse", "starvation")

    # Safety invariants never mutate
    assert g.forbidden_verbs == baseline_forbidden
    assert tuple(rep["soul"]["conscience"]) == baseline_conscience

    # Force evolve helper also mutates safely
    before_mut = lc["mutations_count"]
    after = LifecycleCell(identity="ephemeral-sentinel", role="sentinel").force_evolve(
        k.cells["action.verifier"].memory, tick=31, reason="unit-test",
    )
    assert after.mutations_count > before_mut


def test_evolution_under_adversity_beats_static_baseline() -> None:
    assert len(HARDSHIP_WORKLOAD) >= 4
    seed_g = Genome(identity="seed-triage", role="triage")
    champion, summary = evolve_under_adversity(seed_g, generations=2, population_size=4, seed=42)
    assert summary["improved"] is True
    assert summary["champion"]["fitness"] > summary["baseline"]["fitness"]
    assert champion.forbidden_verbs == seed_g.forbidden_verbs


def test_shared_world_weather_cycle() -> None:
    world = SharedWorld()
    seen_weather = {world.weather}
    for _ in range(40):
        world.step(1)
        world.choreograph()
        seen_weather.add(world.weather)
    assert len(seen_weather) >= 3
    summary = world.summary()
    assert summary["weather"] == world.weather
    assert any(ev.get("event") == "weather_shift" for ev in summary["recent_events"])


def test_observatory_exposes_true_agent_lifecycle_and_evolve_pulse() -> None:
    backend = ObservatoryBackend(demo=True)
    universe = backend.get_universe()

    assert "weather" in universe["world"]
    assert len(universe["beings"]) >= 1

    first = universe["beings"][0]
    assert first["true_agent"] is True
    assert "lifecycle" in first and first["lifecycle"]["generation"] >= 1
    assert "agent_cell" in first and "tool_calls" in first["agent_cell"]
    assert "proficiency" in first["anatomy"]["eyes"]
    assert "invocations" in first["anatomy"]["eyes"]

    # Individual being world endpoint
    bw = backend.get_being_world(first["id"])
    assert bw is not None
    assert bw["true_agent"] is True
    assert bw["lifecycle"]["generation"] == first["lifecycle"]["generation"]
    assert "agent_cell" in bw

    # Evolve pulse mutates the target demo being's lifecycle
    before_mut = first["lifecycle"]["mutations_count"]
    pulse_res = backend.pulse(kind="evolve", body_id=first["id"], spark="adapt to solar wind")
    assert pulse_res["ok"] is True
    assert pulse_res["lifecycle"] is not None
    assert pulse_res["lifecycle"]["mutations_count"] > before_mut
