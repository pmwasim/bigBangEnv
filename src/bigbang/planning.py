"""Grounded Planning: combine workspace research with role-routed 7B planner reasoning."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .brains import BrainUnavailable, RemoteBrain, model_for_role
from .research import run_research


def _deterministic_plan(goal: str, research_brief: dict[str, Any], target_model: str) -> dict[str, Any]:
    citations = research_brief.get("citations") or []
    candidate_files: list[str] = []
    for cite in citations:
        path = str(cite).split(":", 1)[0].strip()
        if path and path not in candidate_files:
            candidate_files.append(path)
    primary_file = next((p for p in candidate_files if p.endswith(".py")), candidate_files[0] if candidate_files else "sandbox_feature.py")
    action_kind = "edit" if primary_file.endswith(".py") and candidate_files else "create"
    if not candidate_files:
        primary_file = "sandbox_module.py"
        action_kind = "create"

    steps = [
        {
            "id": 1,
            "title": "Inspect grounded references and module boundaries",
            "target_file": primary_file,
            "action": "verify",
            "acceptance": "Target path exists inside confined workspace with clear entry point.",
        },
        {
            "id": 2,
            "title": f"Implement minimal change for: {goal[:90]}",
            "target_file": primary_file,
            "action": action_kind,
            "acceptance": "Focused change preserves Kernel/Trust invariants and compiles cleanly.",
        },
        {
            "id": 3,
            "title": "Run verification checks and rollback if failing",
            "target_file": primary_file,
            "action": "verify",
            "acceptance": "Allowlisted py_compile / pytest checks pass with zero regressions.",
        },
    ]
    return {
        "summary": f"Bounded 3-step plan targeting `{primary_file}` for \"{goal[:110]}\".",
        "steps": steps,
        "risk": 0.22,
        "confidence": min(0.86, max(0.55, float(research_brief.get("confidence", 0.65)))),
        "model": f"{target_model} (grounded-fallback)",
    }


def create_plan(
    goal: str,
    *,
    root_dir: str | Path = ".",
    role: str = "planner",
    brain: RemoteBrain | None = None,
    model_override: str | None = None,
    memory: Any = None,
) -> dict[str, Any]:
    """Build a bounded, verifiable plan grounded in sandboxed eyes research."""
    cleaned_goal = str(goal).strip() or "Add a modular helper with verification"
    root_str = str(Path(root_dir).resolve())
    selected_model = model_for_role(role, override=model_override)

    research_brief = run_research(
        cleaned_goal,
        root_dir=root_str,
        role=role,
        brain=brain,
        model_override=model_override,
        memory=memory,
    )
    evidence = [
        {
            "path": str(f.get("citation", "")).split(":", 1)[0],
            "line": int(str(f.get("citation", "1")).split(":", 1)[1]) if ":" in str(f.get("citation", "")) and str(f.get("citation", "")).split(":", 1)[1].isdigit() else 1,
            "excerpt": str(f.get("claim", "")),
        }
        for f in research_brief.get("findings", [])
    ]

    llm_brain = brain
    if llm_brain is None:
        llm_url = os.environ.get("BIGBANG_LLM_URL", "").strip()
        if llm_url:
            llm_brain = RemoteBrain(llm_url, model=selected_model, timeout=30.0)

    synthesis_mode = "deterministic"
    plan_data: dict[str, Any] | None = None
    if llm_brain is not None:
        try:
            plan_data = llm_brain.plan(cleaned_goal, evidence, model=selected_model)
            if plan_data.get("steps"):
                synthesis_mode = "remote"
            else:
                plan_data = None
        except BrainUnavailable:
            plan_data = None

    if plan_data is None:
        plan_data = _deterministic_plan(cleaned_goal, research_brief, selected_model)

    recalled = list(research_brief.get("recalled_memories", []))
    memory_warnings = [
        f"{m.get('kind', 'episode')}: {m.get('title', '')} ({m.get('outcome', 'note')})"
        for m in recalled
        if m.get("kind") == "postmortem" or m.get("outcome") in ("rolled_back", "failed")
    ]
    out = {
        "goal": cleaned_goal,
        "role": role,
        "target_model": selected_model,
        "model_used": str(plan_data.get("model") or selected_model),
        "synthesis_mode": synthesis_mode,
        "summary": plan_data["summary"],
        "steps": plan_data["steps"],
        "risk": plan_data["risk"],
        "confidence": plan_data["confidence"],
        "research": research_brief,
        "recalled_memories": recalled,
        "memory_warnings": memory_warnings,
        "organs": research_brief.get("organs", {}),
    }
    if memory is not None:
        try:
            memory.record(
                "plan",
                cleaned_goal,
                plan_data["summary"],
                outcome=synthesis_mode,
                tags=[role, selected_model],
                payload=out,
            )
        except Exception:
            pass
    return out


__all__ = ["create_plan"]
