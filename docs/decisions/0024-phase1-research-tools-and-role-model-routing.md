# ADR 0024: Phase 1 Research Capability and Role-Based Model Routing

- **Status**: Accepted
- **Date**: 2026-12-02
- **Scope**: `src/bigbang/brains.py`, `src/bigbang/organs_tools.py`, `src/bigbang/research.py`, `src/bigbang/cli.py`, `src/bigbang/observatory.py`

## Context

Organisms previously shared a single default model (`qwen2.5:1.5b`) and had issue-classification tools (`inspect_issue`, `scan_environment`) rather than bounded workspace investigation tools capable of grounded code search, excerpt reading, and research synthesis.

## Decision

1. **Role-Based Model Specialization (`brains.py`)**:
   - `ROLE_MODELS` routes fast reflex/triage/action roles (`sentinel`, `triage`, `executor`, `general`) to `"qwen2.5:1.5b"` and deep research/synthesis/planning roles (`scout`, `weaver`, `planner`, `auditor`, `arbiter`, `artisan`) to `"qwen2.5:7b"` via `model_for_role(role, override=None)`.
   - `RemoteBrain.research(question, evidence, model=...)` calls `{url}/v1/chat/completions` with `response_format={"type": "json_object"}` (sharing HTTP/JSON handling via `_post_json_completion`) and raises `BrainUnavailable` on failure.

2. **Sandboxed Read-Only Research Tools (`organs_tools.py`, `research.py`)**:
   - `ToolOrganRegistry` adds `eyes` tools `list_workspace_files`, `search_code`, and bounded `read_excerpt`, strictly confined to `root_dir` (`..` traversal, absolute escapes, outside symlinks, and `.env`, `*.pem`, `*.key`, `*secret*`, `*token*` paths are blocked and recorded as failed organ checks), plus `tongue.compose_research_brief`.
   - `research.run_research()` orchestrates `eyes` workspace survey -> keyword search -> bounded excerpts -> `RemoteBrain.research()` (or deterministic grounded fallback if unavailable) -> `tongue.compose_research_brief`, returning `findings` with `path:line` citations, `gaps`, `confidence`, `model_used`, `target_model`, and `eyes`/`tongue` organ metrics.

3. **CLI & Observatory Integration (`cli.py`, `observatory.py`)**:
   - `bigbang research --question "..." [--root .] [--role scout] [--model ...] [--out ...]` runs research from the CLI.
   - `ObservatoryBackend.pulse(kind="research")` runs `run_research` against the workspace, appends recent briefs to `world.research_briefs` on `/api/universe`, and returns `research_brief` cleanly in `/api/pulse`.
