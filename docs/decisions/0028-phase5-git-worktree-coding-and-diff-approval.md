# ADR-0028: Phase 5 — Isolated `git worktree` Coding & Diff Approval Workflow

## Context
Phase 2 (`kind="code"`) verified edits inside an ephemeral `TemporaryDirectory` copy without git history or an interactive diff review flow.

## Decision
1. **Isolated `git worktree` Engine (`src/bigbang/worktree_coding.py`)**:
   - `run_worktree_code()` creates a temporary `git worktree` on a new `bigbang/wt/*` branch (`shell=False`), executes `run_plan_and_code()` inside it without touching the main working tree, and captures `changed_files` + bounded `git_diff`.
   - `commit_worktree_change()` stages and commits on the feature worktree branch only (never pushing to `main`), then cleans up the temporary worktree directory.
2. **`Trust.OWNER` Diff Approval Integration**:
   - Added `"worktree_commit"` to `ALLOWED_ACTION_KINDS` and `payload` support on `OpsProposal` (`src/bigbang/operations.py`).
   - `POST /api/pulse` (`kind="worktree_code"`) queues a `pending_approval` `worktree_commit` proposal carrying `git_diff`, `branch`, and `changed_files` into the Owner Approval Inbox; `ops_approve` commits on the feature branch and `ops_reject` discards both worktree and branch cleanly.
