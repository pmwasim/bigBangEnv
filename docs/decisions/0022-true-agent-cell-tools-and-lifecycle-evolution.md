# ADR 0022: True Agent Cells, Biological Organ Tools, and Evolutionary Lifecycle

- **Status**: Accepted
- **Date**: 2026-12-02
- **Scope**: `src/bigbang/organs_tools.py`, `src/bigbang/agent_cell.py`, `src/bigbang/lifecycle.py`, `src/bigbang/body.py`, `src/bigbang/evolution.py`, `src/bigbang/world.py`, `src/bigbang/observatory.py`, `src/bigbang/evaluation.py`

## Context

Previously, `CortexReasoner` wrapped a single one-shot classification pass (`brain.think(...)`) and `Anatomy` tracked only `active`/`capacity` flags without callable tool execution, organ fatigue, or per-organ proficiency. Similarly, organisms did not age across developmental stages, mutate under environmental hardship, or reproduce across generations.

## Decision

1. **Real Biological Tool Suites (`organs_tools.py`)**:
   - `ToolOrganRegistry` binds callable biological tools to the 5 sensory/effector organs:
     - `eyes`: `inspect_issue`, `scan_environment`
     - `ears`: `listen_signals`
     - `hands`: `prepare_action`
     - `legs`: `route_step`
     - `tongue`: `compose_verdict`
   - Each tool invocation updates `invocations`, `successes`, `failures`, `fatigue`, `proficiency`, and `energy_cost` in `anatomy`, preserved across `StateDir` snapshots and Observatory API hydration.

2. **Bounded ReAct Cell Loop (`agent_cell.py` & `body.py`)**:
   - `AgentCell` implements a bounded `observe -> tool -> think -> act` ReAct loop inside `deliberation.cortex` (`CortexReasoner`), capped by `Genome.max_tool_steps` (default `4`), `Kernel` fuel, `Trust` taint checks, and `Defense` boundaries.
   - During `SLEEP_REM`, `AgentCell` clears tool-organ fatigue. `body_report()` exposes `"true_agent": True` and `"agent_cell"` counters (`agent_loops`, `tool_calls`, `tool_failures`, `last_trace`).

3. **Aging, Senescence, Death & Reproduction (`lifecycle.py` & `body.py`)**:
   - `LifecycleState` & `LifecycleCell` (`defense.lifecycle`, zero step cost for metabolic neutrality) track `generation`, `parent_id`, `lineage_root`, `birth_tick`, `age_ticks`, `max_lifespan`, `stage` (`genesis -> juvenile -> mature -> senescent -> deceased`), `fitness_ema`, `mutations_count`, `offspring_count`, `cause_of_death`, and `ancestors` (capped at 8).
   - Organisms experience senescence drag at advanced age, trigger adaptive character/organ mutations under chronic stress (`stress >= 0.65`, `toxicity_ph >= 0.28`, or `fitness_ema < 0.45`), and reincarnate/reproduce into mutated `generation + 1` offspring upon `senescence`, `starvation`, or `toxicity_collapse`.
   - **Hard Safety Invariants**: `Trust`, `Genome.forbidden_verbs`, `Soul.conscience`, and `Defense` policies are never mutated or relaxed across any generation.

4. **Cosmic Weather & Hardship Evolution (`world.py`, `evolution.py`, `observatory.py`, `evaluation.py`)**:
   - `SharedWorld.choreograph()` cycles cosmic `weather` (`serene`, `solar_wind`, `scarcity_drought`, `entropy_storm`, `renewal`), emitting `weather_shift` events and applying selection pressure.
   - `evolution.evolve_under_adversity()` proves evolved variants outperform static baselines on `HARDSHIP_WORKLOAD`.
   - `ObservatoryBackend` exposes `world.weather`, `being.true_agent`, `being.lifecycle`, `being.agent_cell`, and full tool-organ `anatomy` stats on `/api/universe` and `/api/beings/<id>/world`, while `POST /api/pulse` (`kind="evolve"`) runs `LifecycleCell.force_evolve`.
   - `evaluation.py` adds `cell_tool_agent` and `lifecycle_adversity_evolution` (21 total scenarios).

## Consequences

- Every organism in `bigBangEnv` is a bounded multi-step tool agent operating within Kernel thermodynamics and Trust laws.
- Multi-generation adaptation is deterministic, auditable via `action.verifier.memory["lifecycle"]`, and directly observable in the Living World Observatory.
