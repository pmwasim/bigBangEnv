# ADR-0036: Simulated swarm stages say so

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

`SwarmCoordinator` runs an SDLC graph (research, plan, develop, test, review, audit, release, and so on). A stage with no worker attached fell back to `_default_stage_handler`, which returned `ok` in about 0.01 ms with a summary such as "Verified unit tests and evaluation invariants". Nothing had run. Reports, the board, the Observatory and the `agentic-sdlc` workflow then showed work that never happened. A living thing that reports work it did not do misleads its owner, and the True Agent's "honest labelling" principle forbids it.

## Decision

1. The default handler still lets the graph move on (so callers and existing flows keep working), but its result carries `simulated: true` and a summary that says "Simulated <stage> (no worker attached; nothing was done)".
2. `run_loop` reports `stages_real` and `stages_simulated` beside `ok`, so a reader sees at once which stages actually ran a worker.

## Consequences

- No more false claims of tests, audits or releases from the swarm.
- `ok: true` still means "the graph finished", not "work was done"; readers check `stages_real`.
- Giving stages real workers (for example `test` running the test suite in an isolated workspace) is separate work, added stage by stage when a caller needs it (P5).
