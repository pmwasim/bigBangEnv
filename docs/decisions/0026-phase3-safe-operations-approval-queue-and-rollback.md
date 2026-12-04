# ADR 0026: Phase 3 Safe Operations, Approval Queue (`Trust.OWNER`), Post-Op Health Check & Postmortems

- **Status**: Accepted
- **Date**: 2026-12-02
- **Scope**: `src/bigbang/operations.py`, `src/bigbang/cli.py`, `src/bigbang/observatory.py`

## Context

Phase 1 and Phase 2 enabled read-only research (`eyes`) and sandboxed planning/coding (`planner`, `artisan` / `qwen2.5-coder:7b`). Infrastructure maintenance operations (service checks, cleanup, recovery) carry higher blast radius and must never execute from untrusted inputs (`Trust.WORLD`) or arbitrary shell commands.

## Decision

1. **Read-Only `eyes` Diagnostics & Strict Unit Allowlist (`operations.py`)**:
   - `ops_health_check()` and `ops_journal_tail()` use `shell=False` and validate service names against `^(bigbang-[a-z0-9-]+|ollama)(\.service)?$`, degrading gracefully when systemd is absent (macOS / CI).

2. **Owner Approval Queue, Post-Check, Auto-Rollback & Postmortems (`operations.py`)**:
   - `OperationsQueue` restricts proposals to `ALLOWED_ACTION_KINDS` (`cleanup_issues`, `restart_service`, `vacuum_logs`, `adjust_container_mem`, `world_choreograph_recovery`) and rejects arbitrary shell characters or `..` paths.
   - `propose()` always enters `status="pending_approval"` regardless of caller trust (`Trust.WORLD` never auto-executes).
   - `approve()` requires `owner_trust >= Trust.OWNER` (raising `PermissionError` otherwise), records pre-op state, executes, runs post-op `health_checker`, and automatically runs `rollback_fn`, sets `status="rolled_back"`, and records a structured `Postmortem` whenever execution or post-checks fail.
   - `reject()` marks proposals `status="rejected"` without execution.

3. **CLI & Observatory Integration (`cli.py`, `observatory.py`)**:
   - `bigbang ops {diagnose,propose,list,approve,reject}` exposes host diagnostics and approval queue workflows via CLI.
   - `/api/universe` exposes `world.ops_queue`, `world.postmortems`, and `world.ops_diagnostic`; `POST /api/pulse` handles `ops_diagnose`, `ops_propose`, `ops_approve`, and `ops_reject`.
