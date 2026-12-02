# ADR 0025: Phase 2 Planning, Coding, Verification, and Coder Model Routing

- **Status**: Accepted
- **Date**: 2026-12-02
- **Scope**: `src/bigbang/brains.py`, `src/bigbang/organs_tools.py`, `src/bigbang/research.py`, `src/bigbang/planning.py`, `src/bigbang/coding.py`, `src/bigbang/cli.py`, `src/bigbang/observatory.py`

## Context

Phase 1 introduced grounded workspace investigation (`eyes` research tools and `RemoteBrain.research`) and role-based 7B/1.5B routing. To support bounded planning and safe autonomous coding, organisms need specialized coding model routing (`qwen2.5-coder:7b`), sandboxed file-modification and verification tools, and automatic rollback whenever checks fail.

## Decision

1. **Role Specialization & Planner/Coder LLM Methods (`brains.py`, `research.py`)**:
   - `ROLE_MODELS` assigns `"artisan"` and `"coder"` to `"qwen2.5-coder:7b"`, `"planner"` / `"scout"` / `"weaver"` / `"auditor"` / `"arbiter"` to `"qwen2.5:7b"`, and fast triage/action roles to `"qwen2.5:1.5b"`.
   - `research.py` increases `RemoteBrain` timeout to `30.0s` for deep 7B GPU synthesis.
   - `RemoteBrain.plan()` (timeout `30.0s`) and `RemoteBrain.generate_patch()` (default `"qwen2.5-coder:7b"`, timeout `35.0s`) produce structured JSON plans and surgical edits, raising `BrainUnavailable` cleanly on failure.

2. **Sandboxed `hands` Mutation & Allowlisted Verification (`organs_tools.py`)**:
   - `apply_edit`, `create_file`, `rollback_edit`, and `run_checks` strictly confine all paths inside `workspace_dir` (blocking `..` traversal, external symlinks, `.git/`, `.env`, `*.pem`, `*.key`, `*secret*`, `*token*`).
   - `run_checks` permits only `shell=False` allowlisted `py_compile` and `pytest` invocations with a 20s timeout.

3. **Pipeline & Isolated Observatory Sandbox (`planning.py`, `coding.py`, `cli.py`, `observatory.py`)**:
   - `create_plan()` combines `run_research()` with `RemoteBrain.plan()` (or deterministic grounded steps).
   - `run_plan_and_code()` executes `Research (eyes) -> Plan (planner/7B) -> Edit (hands/coder:7B) -> Verify (run_checks) -> Auto-Rollback`.
   - `bigbang plan` and `bigbang code` expose planning and coding via CLI.
   - `ObservatoryBackend.pulse(kind="plan"|"code")` runs `create_plan` against the repo and `run_plan_and_code` inside an isolated temporary sandbox copy so live repository state is never mutated by web pulses.
