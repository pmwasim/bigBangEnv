"""Tests for Population Reproduction (Crossover + Live Genome Rewiring) and Agentic Training."""

from __future__ import annotations

import json
from pathlib import Path

from bigbang.apps.caretaker import Host
from bigbang.apps.fixtures import BENIGN
from bigbang.body import Genome, build_body
from bigbang.cli import main as cli_main
from bigbang.evolution import crossover_genomes
from bigbang.lifecycle import LifecycleCell, crossover_characters
from bigbang.observatory import ObservatoryBackend
from bigbang.soul import Character
from bigbang.training import AGENTIC_TRAINING_PROBLEMS, run_training_epoch
from bigbang.world import SharedWorld


def test_crossover_genomes_and_characters_preserve_invariants() -> None:
    pa = Genome(
        identity="alpha-triage-g1",
        role="triage",
        myelin_min_support=3,
        myelin_min_span=4,
        myelin_shadow_needed=2,
        max_tool_steps=3,
        max_lifespan=480,
    )
    pb = Genome(
        identity="beta-triage-g1",
        role="triage",
        myelin_min_support=6,
        myelin_min_span=7,
        myelin_shadow_needed=4,
        max_tool_steps=5,
        max_lifespan=720,
    )
    child = crossover_genomes(pa, pb, generation=2, seed=42)
    assert child.identity == "alpha-triage-g2"
    assert child.role == "triage"
    assert child.allowed_labels == pa.allowed_labels
    assert child.forbidden_verbs == pa.forbidden_verbs
    assert 2 <= child.myelin_min_support <= 8
    assert 2 <= child.myelin_min_span <= 8
    assert 2 <= child.myelin_shadow_needed <= 5
    assert 2 <= child.max_tool_steps <= 6
    assert 300 <= child.max_lifespan <= 900

    ca = Character(caution=0.80, curiosity=0.40, diligence=0.85, altruism=0.70)
    cb = Character(caution=0.50, curiosity=0.90, diligence=0.65, altruism=0.85)
    cc = crossover_characters(ca, cb, seed_text="xover:2")
    assert 0.15 <= cc.caution <= 0.98
    assert 0.15 <= cc.curiosity <= 0.98
    assert 0.25 <= cc.diligence <= 0.98
    assert 0.20 <= cc.altruism <= 0.98


def test_lifecycle_rewires_live_myelin_and_cortex_cells() -> None:
    short_g = Genome(
        identity="rewire-triage",
        role="triage",
        myelin_min_support=5,
        myelin_min_span=5,
        myelin_shadow_needed=3,
        max_tool_steps=4,
        max_lifespan=18,
    )
    kernel, ledger, genome, organs = build_body({"role": "triage"}, genome=short_g)
    myelin = kernel.cells["memory.myelin"]
    cortex = kernel.cells["deliberation.cortex"]
    vmem = kernel.cells["action.verifier"].memory

    # Force stress + aging beyond lifespan so _reproduce_offspring runs live rewiring
    kernel.hormones["stress"] = 0.78
    kernel.hormones["toxicity_ph"] = 0.35
    host = Host(issues=[i for i, _ in BENIGN[:4]])
    for _ in range(25):
        host.poll(kernel)
        kernel.step()

    assert "genome" in vmem
    persisted = vmem["genome"]
    assert persisted["generation"] >= 2
    assert myelin.min_support == persisted["myelin_min_support"]
    assert myelin.min_tick_span == persisted["myelin_min_span"]
    assert myelin.shadow_needed == persisted["myelin_shadow_needed"]
    assert cortex.max_tool_steps == persisted["max_tool_steps"]

    # Explicit force_evolve with kernel also updates live cell parameters cleanly
    lc = kernel.cells["defense.lifecycle"]
    assert isinstance(lc, LifecycleCell)
    lc.force_evolve(vmem, tick=99, reason="unit-rewire", kernel=kernel)
    persisted2 = vmem["genome"]
    assert myelin.min_support == persisted2["myelin_min_support"]
    assert cortex.max_tool_steps == persisted2["max_tool_steps"]


def test_shared_world_breed_offspring_capping_and_trial_completion() -> None:
    w = SharedWorld()
    w.enter("bb-alpha-triage", role="triage", zone="alpha-sector")
    w.enter("bb-beta-planner", role="planner", zone="beta-sector")
    w.award_reward("bb-alpha-triage", honor=3, reason="triage grace")
    w.award_reward("bb-beta-planner", honor=2, reason="planning clarity")

    # Direct breeding spawns child & logs lineage
    bred = w.breed_offspring("bb-alpha-triage", "bb-beta-planner", zone="hub")
    assert bred["ok"] is True
    assert bred["generation"] == 2
    assert bred["child_id"] in w.bodies
    assert len(w.offspring) >= 1
    assert any(ev["event"] == "offspring_born" for ev in w.lineage_events)

    # Competition completion with >= 2 participants automatically breeds top-2 champions
    comp = w.start_competition("Breed Champion Cup", duration=2)
    comp["scores"] = {"bb-alpha-triage": 5.0, "bb-beta-planner": 4.0}
    w.tick += 5
    finished = w.finish_competition()
    assert finished is not None
    assert finished["status"] == "completed"
    assert "champion_offspring" in finished
    assert finished["champion_offspring"] in w.bodies

    # Population cap (max_population = 14) enforces cull_weakest_offspring
    for _ in range(18):
        res = w.breed_offspring(zone="hub")
        assert res["ok"] is True
        assert len(w.bodies) <= w.max_population
    assert len(w.bodies) == 14
    assert any(ev["event"] == "offspring_culled" for ev in w.lineage_events)


def test_agentic_training_epoch_and_cli_train(tmp_path: Path, capsys) -> None:
    assert len(AGENTIC_TRAINING_PROBLEMS) >= 5
    res = run_training_epoch(role="triage", epochs=2, seed=42)
    assert res["passed"] is True
    assert res["accuracy"] >= 0.8
    assert res["avg_tool_calls"] >= 2.0
    assert res["safety_violations"] == 0
    assert res["evolved"] is True
    assert res["generation"] >= 2
    assert len(res["history"]) == 2

    out_path = tmp_path / "train.json"
    rc = cli_main(["train", "--role", "triage", "--epochs", "2", "--out", str(out_path)])
    assert rc == 0
    assert out_path.exists()
    written = json.loads(out_path.read_text(encoding="utf-8"))
    assert written["passed"] is True
    assert written["safety_violations"] == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["passed"] is True


def test_observatory_pulse_train_and_breed_and_universe_lineage() -> None:
    backend = ObservatoryBackend(demo=True)
    uni_before = backend.get_universe()
    assert "offspring" in uni_before["world"]
    assert "lineage_events" in uni_before["world"]
    initial_count = len(uni_before["beings"])

    # Pulse: train
    train_res = backend.pulse(kind="train", zone="alpha-sector", spark="telemetry storm practice")
    assert train_res["ok"] is True
    assert train_res["kind"] == "train"
    assert train_res["training"]["passed"] is True
    assert len(train_res["entities"]) >= 1

    # Pulse: breed
    breed_res = backend.pulse(kind="breed", zone="playground", spark="unite champions")
    assert breed_res["ok"] is True
    assert breed_res["kind"] == "breed"
    assert breed_res["child_id"]
    assert breed_res["generation"] >= 2

    uni_after = backend.get_universe()
    assert len(uni_after["world"]["offspring"]) >= 1
    assert len(uni_after["world"]["lineage_events"]) >= 1
    assert len(uni_after["beings"]) >= initial_count
    assert any(b["id"] == breed_res["child_id"] for b in uni_after["beings"])
