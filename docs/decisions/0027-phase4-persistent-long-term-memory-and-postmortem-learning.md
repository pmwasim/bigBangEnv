# ADR-0027: Phase 4 — Persistent Long-Term Memory & Postmortem Learning

## Context
Through Phase 3, `research_briefs`, `plan_briefs`, `code_reports`, and `postmortems` lived only in `ObservatoryBackend` in-memory lists and were lost on service restarts. Organisms also lacked a mechanism to recall prior postmortems or failed patches before planning new work.

## Decision
1. **Zero-Dependency SQLite + FTS5 Store (`src/bigbang/long_term_memory.py`)**:
   - Implemented `LongTermMemory` using stdlib `sqlite3` (WAL mode, `RLock` thread-safety) with an `episodes` table and an `episodes_fts` FTS5 full-text index (with graceful `LIKE` fallback).
2. **Postmortem & Episode Recall in `Research` + `Planning`**:
   - `run_research()` and `create_plan()` accept `memory: LongTermMemory | None`, query matching past episodes before synthesis, surface `recalled_memories` and `memory_warnings` (flagging past `postmortem` / `rolled_back` / `failed` episodes), and record new outcomes automatically.
3. **Observatory Persistence, CLI & UI**:
   - `ObservatoryBackend` hydrates recent briefs/plans/code reports/postmortems from `BIGBANG_MEMORY_DB` (or `memory_db_path`) on startup, exposes `world.memory_stats`, and adds `POST /api/pulse` (`kind="memory_search"`) + `bigbang memory {search,recent,stats}` + **Recall Memory** in the Web UI.
