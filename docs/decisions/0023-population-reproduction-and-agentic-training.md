# ADR 0023: Population Reproduction (Crossover + Live Genome Rewiring) and Agentic Training

- **Status**: Accepted
- **Date**: 2026-12-02
- **Scope**: `src/bigbang/evolution.py`, `src/bigbang/lifecycle.py`, `src/bigbang/world.py`, `src/bigbang/training.py`, `src/bigbang/cli.py`, `src/bigbang/observatory.py`

## Context

While individual organisms evolved `Character` traits and `Genome` configs offline (`evolve_generation`), live `memory.myelin` and `deliberation.cortex` cells did not dynamically rewire during reproduction/evolution, `SharedWorld` lacked sexual crossover breeding with carrying capacity, and there was no dedicated multi-step agentic training curriculum (`bigbang train` / Observatory `train` & `breed`).

## Decision

1. **Crossover & Live Genome Rewiring (`evolution.py`, `lifecycle.py`)**:
   - `evolution.crossover_genomes(parent_a, parent_b, generation, seed)` recombines `myelin_min_support`, `myelin_min_span`, `myelin_shadow_needed`, `max_tool_steps`, and `max_lifespan` with bounded mutation while leaving `allowed_labels` and `forbidden_verbs` strictly immutable.
   - `lifecycle.crossover_characters(a, b, seed_text)` blends parental `Character` drives safely inside `[0.15..0.98]`.
   - `LifecycleCell._reproduce_offspring` and `LifecycleCell.force_evolve` persist `verifier_mem["genome"]` and immediately rewire live `memory.myelin` (`min_support`, `min_tick_span`, `shadow_needed`) and `deliberation.cortex` (`max_tool_steps`) parameters.

2. **Population Carrying Capacity & Trial Champion Breeding (`world.py`)**:
   - `SharedWorld.breed_offspring(parent_a_id, parent_b_id, zone=...)` spawns `Gen N+1` offspring (auto-selecting top-2 bodies when omitted), maintains `self.offspring` and `self.lineage_events`, enforces `max_population=14` via `cull_weakest_offspring()`, and auto-breeds top-2 trial champions in `finish_competition()` / trial completion.

3. **Agentic Training Curriculum (`training.py`, `cli.py`, `observatory.py`)**:
   - `AGENTIC_TRAINING_PROBLEMS` and `run_training_epoch()` evaluate `Body` (`AgentCell` + `ToolOrganRegistry` + `LifecycleCell`) across triage, injection traps, scarce fuel, noisy telemetry storms, and cross-zone relays, triggering evolutionary crossover/adversity tuning when accuracy or fitness lags.
   - `bigbang train` (`--role`, `--epochs`, `--seed`, `--out`) exposes curriculum execution via CLI.
   - `ObservatoryBackend.pulse()` supports `kind="train"` and `kind="breed"`, and `/api/universe` exposes `world.offspring`, `world.lineage_events`, `world.population`, and `world.max_population`.
