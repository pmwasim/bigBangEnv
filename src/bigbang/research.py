"""Grounded Workspace Research: sandboxed eyes tools, role-routed model synthesis, and deterministic fallback."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from .brains import BrainUnavailable, RemoteBrain, model_for_role
from .organs_tools import ToolOrganRegistry

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "about",
    "what", "when", "where", "which", "how", "does", "do", "are", "can",
    "why", "who", "you", "your", "have", "has", "been", "use", "using",
})


def _extract_keywords(question: str) -> list[str]:
    tokens = [
        tok.strip(".,!?:;()[]{}\"'`")
        for tok in re.split(r"[\s/\\]+", question)
    ]
    seen: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if len(low) >= 3 and low not in _STOPWORDS and low not in seen:
            seen.append(tok)
    if not seen and question.strip():
        seen.append(question.strip()[:40])
    return seen[:5]


def _deterministic_synthesis(
    question: str,
    evidence: list[dict[str, Any]],
    keywords: list[str],
    target_model: str,
) -> dict[str, Any]:
    if not evidence:
        return {
            "summary": (
                f"Searched the workspace for '{question.strip()}' ({target_model} offline fallback), "
                "but no directly matching code excerpts were found."
            ),
            "findings": [],
            "gaps": [f"No workspace matches found for keywords: {', '.join(keywords) or question}."],
            "confidence": 0.25,
            "model_used": f"{target_model} (grounded-fallback)",
        }

    findings: list[dict[str, str]] = []
    for ev in evidence[:5]:
        path = str(ev.get("path", ""))
        line = int(ev.get("line", 1))
        snippet = str(ev.get("match_line") or ev.get("excerpt", "").splitlines()[0] if ev.get("excerpt") else "").strip()
        findings.append({
            "claim": f"Observed `{snippet[:140]}` in {path}." if snippet else f"Referenced implementation in {path}.",
            "citation": f"{path}:{line}",
        })

    top_paths = ", ".join(dict.fromkeys(str(ev["path"]) for ev in evidence[:3]))
    summary = (
        f"Grounded inspection across {top_paths} found {len(evidence)} relevant excerpt(s) "
        f"for \"{question.strip()[:120]}\"."
    )
    gaps = [
        f"Remote model ({target_model}) unavailable or unconfigured; synthesized deterministically from eyes excerpts."
    ]
    conf = min(0.88, round(0.45 + 0.09 * len(findings), 3))
    return {
        "summary": summary,
        "findings": findings,
        "gaps": gaps,
        "confidence": conf,
        "model_used": f"{target_model} (grounded-fallback)",
    }


def run_research(
    question: str,
    *,
    root_dir: str | Path = ".",
    role: str = "scout",
    brain: RemoteBrain | None = None,
    model_override: str | None = None,
    max_files: int = 120,
    max_excerpts: int = 4,
    memory: Any = None,
) -> dict[str, Any]:
    """Investigate root_dir via sandboxed read-only eyes tools and synthesize a cited brief."""
    cleaned_q = str(question).strip() or "How do organisms and SharedWorld work?"
    root_str = str(Path(root_dir).resolve())
    selected_model = model_for_role(role, override=model_override)
    tools = ToolOrganRegistry.from_anatomy_dict(None, role=role)

    recalled: list[dict[str, Any]] = []
    if memory is not None:
        try:
            recalled = [
                {
                    "id": m.get("id"),
                    "kind": m.get("kind"),
                    "title": m.get("title"),
                    "summary": m.get("summary"),
                    "outcome": m.get("outcome"),
                }
                for m in memory.search(cleaned_q, limit=4)
            ]
        except Exception:
            recalled = []

    # 1. Sandboxed workspace survey
    listed = tools.run_tool("eyes", "list_workspace_files", root_dir=root_str, limit=max_files)
    keywords = _extract_keywords(cleaned_q)

    hits: list[dict[str, Any]] = []
    seen_coords: set[tuple[str, int]] = set()
    for kw in keywords:
        res = tools.run_tool("eyes", "search_code", root_dir=root_str, query=kw, max_results=6)
        for m in res.get("matches", []):
            coord = (str(m["path"]), int(m["line"]))
            if coord not in seen_coords:
                seen_coords.add(coord)
                hits.append(m)

    # If keyword search found nothing, fall back to inspecting top safe files
    if not hits and listed.get("ok") and listed.get("files"):
        for rel in listed["files"][:2]:
            hits.append({"path": rel, "line": 1, "text": ""})

    # 2. Gather bounded excerpts per unique file
    evidence: list[dict[str, Any]] = []
    seen_files: set[str] = set()
    for hit in hits:
        rel = str(hit["path"])
        if rel in seen_files:
            continue
        seen_files.add(rel)
        line_no = max(1, int(hit.get("line", 1)))
        ex = tools.run_tool(
            "eyes",
            "read_excerpt",
            root_dir=root_str,
            rel_path=rel,
            start_line=max(1, line_no - 4),
            max_lines=24,
        )
        if ex.get("ok"):
            evidence.append({
                "path": rel,
                "line": line_no,
                "citation": f"{rel}:{line_no}",
                "match_line": str(hit.get("text", "")),
                "excerpt": str(ex.get("content", "")),
            })
        if len(evidence) >= max(1, int(max_excerpts)):
            break

    # 3. Synthesize via specialized RemoteBrain if provided/configured, else deterministic fallback
    llm_brain = brain
    if llm_brain is None:
        llm_url = os.environ.get("BIGBANG_LLM_URL", "").strip()
        if llm_url:
            llm_brain = RemoteBrain(llm_url, model=selected_model, timeout=30.0)

    synthesis_mode = "deterministic"
    synth: dict[str, Any] | None = None
    if llm_brain is not None:
        try:
            synth = llm_brain.research(cleaned_q, evidence, model=selected_model)
            synthesis_mode = "remote"
        except BrainUnavailable:
            synth = None

    if synth is None:
        synth = _deterministic_synthesis(cleaned_q, evidence, keywords, selected_model)
        model_used = synth["model_used"]
    else:
        model_used = str(synth.get("model") or selected_model)

    brief = tools.run_tool(
        "tongue",
        "compose_research_brief",
        question=cleaned_q,
        summary=synth["summary"],
        findings=synth["findings"],
        gaps=synth["gaps"],
        confidence=synth["confidence"],
        model_used=model_used,
    )

    result = {
        "question": brief["question"],
        "role": role,
        "target_model": selected_model,
        "model_used": brief["model_used"],
        "synthesis_mode": synthesis_mode,
        "summary": brief["summary"],
        "findings": brief["findings"],
        "gaps": brief["gaps"],
        "confidence": brief["confidence"],
        "citations": [f["citation"] for f in brief["findings"] if f.get("citation")],
        "evidence_count": len(evidence),
        "recalled_memories": recalled,
        "organs": {
            "eyes": tools.states["eyes"].to_dict(),
            "tongue": tools.states["tongue"].to_dict(),
        },
        "anatomy": tools.to_anatomy_dict(),
    }
    if memory is not None:
        try:
            memory.record(
                "research",
                cleaned_q,
                brief["summary"],
                outcome=synthesis_mode,
                tags=[role, selected_model],
                payload=result,
            )
        except Exception:
            pass
    return result


__all__ = ["run_research"]
