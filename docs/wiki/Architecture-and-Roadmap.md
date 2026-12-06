# Architecture and Roadmap

## Core Runtime (M0–M8)
- **Kernel & Membrane (`kernel.py`, `runtime.py`, `cell.py`)**: Deterministic ticks, kernel-stamped trust and taint, topic floors, capabilities, declassification, metered energy, fail-safe inhibition, atomic steps with quarantine, snapshot/restore, and replay.
- **Embodied Organism (`body.py`, `organ.py`, `soul.py`, `chemistry.py`, `physics.py`)**: 5-organ `Body` with immutable `Genome`, `Soul`/`Character`/`BeliefSystem`, `MyelinCompiler`, `StemCell` mitosis/apoptosis, and `SharedWorld` (`world.py`).

## Agentic Engineering Phases (Phases 1–7)
1. **Phase 1 — Research & Model Routing** (`research.py`, ADR-0024)
2. **Phase 2 — Grounded Planning & Coding** (`planning.py`, `coding.py`, ADR-0025)
3. **Phase 3 — Safe Operations, Approval Queue & Auto-Rollback** (`operations.py`, ADR-0026)
4. **Phase 4 — Persistent SQLite FTS5 Long-Term Memory** (`long_term_memory.py`, ADR-0027)
5. **Phase 5 — Isolated Git Worktree Coding & Diff Approval** (`worktree_coding.py`, ADR-0028)
6. **Phase 6 — Zero-Dependency Span Tracing & Zero-Subdomain WARP** (`tracing.py`, `deploy/setup-warp-tunnel.sh`, ADR-0029)
7. **Phase 7 — End-to-End ExecutionGraph, Swarm & Team** (`orchestration.py`, ADR-0030)
