# Agentic SDLC and Swarm

`src/bigbang/orchestration.py` unifies bigBangEnv's subsystems into a dependency-aware DAG (`ExecutionGraph`) and role-specialized team (`SwarmCoordinator` + `SwarmBoard`).

## Team Roles
`architect`, `developer`, `tester`, `reviewer`, `auditor`, `debugger`, `release_manager`, `operator`

## Execution Graph Modes
- **`full`**: `research` → `plan` → `develop` → `test` → (`review` ∥ `audit`) → `release` → `production` → `manage` → `maintain`
- **`debug`**: `research` → `debug` → `test` → `review`
- **`release`**: `test` ∥ `audit` → `release` → `production` → `maintain`
- **`audit`**: `audit` → `review` → `manage`

## Bounded Debug-Retry Loop
When a stage fails, `SwarmCoordinator.run_loop` dispatches `debugger` (bounded by `max_debug_iterations`), retries the failed stage, and records `swarm.loop` / `swarm.<stage>` spans into `SpanRecorder`.

## CLI & GitHub Actions
```bash
bigbang swarm --goal "verify and release" --mode full
```
Also runnable manually from GitHub Actions via `.github/workflows/agentic-sdlc.yml` (`workflow_dispatch`).
