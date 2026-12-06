# ADR-0031: AgenticCrew & Declarative Agentic Workflows

- **Date**: 2026-12-07
- **Status**: Accepted

## Context
Building on ADR-0030 (`ExecutionGraph` + `SwarmCoordinator`), users also expect CrewAI-style role/task ergonomics (`Agent`, `Task`, `Crew`, sequential/hierarchical/graph processes) and declarative repository workflow files without introducing mandatory heavy dependencies.

## Decision
1. **AgenticCrew (`src/bigbang/crew.py`)**:
   - Implemented `CrewAgent`, `CrewTask`, `AgenticCrew` (`sequential`, `hierarchical`, `graph`), and `build_default_crew` (`engineering`, `release`, `incident`).
   - Compiles crews onto `ExecutionGraph` + `SwarmCoordinator` so every task inherits `SpanRecorder` tracing, `SwarmBoard` messaging, and bounded debug recovery.
   - Reports `crewai_available()` honestly without requiring `crewai` at install time.
2. **Declarative Workflows (`src/bigbang/workflows.py`, `.bigbang/workflows/*.json`)**:
   - Added `WorkflowSpec`, `load_workflow`, `list_workflows`, and `WorkflowRunner` with built-in `feature-delivery.json`, `release-train.json`, and `incident-response.json` specs.
3. **CLI, Observatory & GitHub Actions**:
   - Added `bigbang crew` and `bigbang workflow list|run`, Observatory `crew` & `workflow` pulses, and `.github/workflows/agentic-crew.yml`.
