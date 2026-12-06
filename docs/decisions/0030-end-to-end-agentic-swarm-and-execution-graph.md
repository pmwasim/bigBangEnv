# ADR-0030: End-to-End Agentic Loop, Swarm, Execution Graph & Team

- **Date**: 2026-12-07
- **Status**: Accepted

## Context
Phases 1–6 delivered individual capabilities (Research, Planning, Worktree Coding, Safe Operations + Approval Queue, Persistent SQLite Memory, and Span Tracing). An end-to-end lifecycle layer was needed to coordinate those capabilities across development, testing, review, security audit, debugging, release, production health, management, and maintenance.

## Decision
1. **Execution Graph (`src/bigbang/orchestration.py`)**:
   - Added `ExecutionGraph` and `GraphNode` with dependency validation, cycle detection, and topological scheduling (`full`, `debug`, `release`, `audit` presets).
2. **Team & Swarm (`SwarmCoordinator`, `SwarmBoard`)**:
   - Defined specialized team roles (`architect`, `developer`, `tester`, `reviewer`, `auditor`, `debugger`, `release_manager`, `operator`) coordinating over `SwarmBoard`.
   - Added bounded `run_loop(..., max_debug_iterations=2)` that dispatches `debugger` on stage failure and retries the failed stage before blocking downstream nodes.
   - Linked every stage execution to `SpanRecorder` (`swarm.loop`, `swarm.<stage>`).
3. **Observatory, CLI & GitHub Actions**:
   - Exposed `world.swarm` in `GET /api/universe` and `kind="swarm"` in `POST /api/pulse`, plus `Swarm Graph` in the Observatory UI.
   - Added `bigbang swarm --goal ... --mode ...` CLI command and `.github/workflows/agentic-sdlc.yml` (`workflow_dispatch`).
