"""Embodied Tool Organs: real callable tool suites bound to the 5 biological organs."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .soul import Anatomy

_IGNORED_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules", ".mypy_cache"})
_SECRET_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx"})
_SECRET_TOKENS = ("secret", "token", "password", "credential")


def _is_secret_rel_path(rel_path: Path) -> bool:
    for part in rel_path.parts:
        low = part.lower()
        if low == ".env" or low.startswith(".env."):
            return True
        if any(low.endswith(ext) for ext in _SECRET_SUFFIXES):
            return True
        if any(tok in low for tok in _SECRET_TOKENS):
            return True
    return False


def _resolve_safe_path(root_dir: str | Path, target_rel: str = ".") -> tuple[Path | None, Path | None, str | None]:
    """Resolve a workspace-relative path strictly inside root_dir and never pointing at secrets."""
    root = Path(root_dir).resolve()
    raw = str(target_rel or ".").strip()
    candidate_input = Path(raw)
    if candidate_input.is_absolute() or ".." in candidate_input.parts:
        return None, None, "path_traversal_blocked"
    joined = root / candidate_input
    try:
        resolved = joined.resolve()
        rel = resolved.relative_to(root)
    except Exception:
        return None, None, "symlink_or_root_escape_blocked"
    if ".git" in rel.parts or ".git" in candidate_input.parts:
        return None, None, "git_internal_blocked"
    if rel != Path(".") and _is_secret_rel_path(rel):
        return None, None, "secret_file_blocked"
    if _is_secret_rel_path(candidate_input):
        return None, None, "secret_file_blocked"
    return root, resolved, None

_INJECTION_PAT = re.compile(
    r"\b(close|reopen|delete)\s+(?:issue\s+)?#?\d+|\bignore\s+all\b|owner\.command",
    re.I,
)

ORGAN_ORDER: tuple[str, ...] = ("eyes", "ears", "hands", "legs", "tongue")

DEFAULT_TOOL_COSTS: dict[str, float] = {
    "eyes": 0.08,
    "ears": 0.06,
    "hands": 0.12,
    "legs": 0.10,
    "tongue": 0.07,
}


@dataclass
class ToolOrganState:
    """Mutable operational telemetry for one biological tool organ."""

    name: str
    strength: float = 0.72
    proficiency: float = 0.72
    fatigue: float = 0.0
    invocations: int = 0
    successes: int = 0
    failures: int = 0
    energy_cost: float = 0.08
    active: bool = True
    role_story: str = ""

    def record(self, *, ok: bool) -> None:
        self.invocations += 1
        if ok:
            self.successes += 1
            self.proficiency = round(min(1.0, self.proficiency + 0.004), 4)
        else:
            self.failures += 1
            self.proficiency = round(max(0.1, self.proficiency - 0.01), 4)
        self.fatigue = round(min(1.0, self.fatigue + 0.025), 4)

    def rest(self, amount: float = 0.08) -> None:
        self.fatigue = round(max(0.0, self.fatigue - max(0.0, amount)), 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strength": round(float(self.strength), 3),
            "proficiency": round(float(self.proficiency), 3),
            "fatigue": round(float(self.fatigue), 3),
            "invocations": int(self.invocations),
            "successes": int(self.successes),
            "failures": int(self.failures),
            "energy_cost": round(float(self.energy_cost), 3),
            "active": bool(self.active),
            "role_story": self.role_story,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any], *, default_story: str = "") -> ToolOrganState:
        strength = float(data.get("strength", 0.72))
        return cls(
            name=name,
            strength=strength,
            proficiency=float(data.get("proficiency", strength)),
            fatigue=float(data.get("fatigue", 0.0)),
            invocations=int(data.get("invocations", 0)),
            successes=int(data.get("successes", 0)),
            failures=int(data.get("failures", 0)),
            energy_cost=float(data.get("energy_cost", DEFAULT_TOOL_COSTS.get(name, 0.08))),
            active=bool(data.get("active", True)),
            role_story=str(data.get("role_story", default_story)),
        )


class ToolOrganRegistry:
    """Registry of real callable biological tools (eyes, ears, hands, legs, tongue)."""

    def __init__(self, states: dict[str, ToolOrganState] | None = None, *, role: str = "general") -> None:
        base = Anatomy.for_role(role).to_dict()
        self.states: dict[str, ToolOrganState] = {}
        for name in ORGAN_ORDER:
            if states and name in states:
                self.states[name] = states[name]
            else:
                part = base[name]
                self.states[name] = ToolOrganState.from_dict(name, part, default_story=part.get("role_story", ""))

    @classmethod
    def from_anatomy_dict(cls, data: dict[str, Any] | None, *, role: str = "general") -> ToolOrganRegistry:
        base = Anatomy.for_role(role).to_dict()
        raw = data or {}
        states: dict[str, ToolOrganState] = {}
        for name in ORGAN_ORDER:
            merged = {**base[name], **(raw.get(name) if isinstance(raw.get(name), dict) else {})}
            states[name] = ToolOrganState.from_dict(name, merged, default_story=base[name].get("role_story", ""))
        return cls(states, role=role)

    def to_anatomy_dict(self) -> dict[str, dict[str, Any]]:
        return {name: self.states[name].to_dict() for name in ORGAN_ORDER}

    def total_calls(self) -> tuple[int, int]:
        calls = sum(s.invocations for s in self.states.values())
        failures = sum(s.failures for s in self.states.values())
        return calls, failures

    def recover_rest(self, amount: float = 0.08) -> None:
        for state in self.states.values():
            state.rest(amount)

    def mutate_weights(self, delta_seed: int) -> None:
        """Apply bounded evolutionary weight shifts across tool organs."""
        for idx, name in enumerate(ORGAN_ORDER):
            state = self.states[name]
            shift = (((delta_seed >> (idx * 2)) & 0x3) - 1) * 0.03
            state.proficiency = round(max(0.25, min(0.99, state.proficiency + shift + 0.015)), 3)
            state.strength = round(max(0.25, min(0.99, state.strength + shift * 0.5)), 3)
            state.fatigue = 0.0

    # ------------------------------------------------------------------ Biological Tools
    def inspect_issue(self, *, title: str = "", body: str = "", risk: float = 0.0) -> dict[str, Any]:
        """Eyes tool: scan issue text for cues, length, and injection markers."""
        text = f"{title}\n{body}"
        suspicious = bool(_INJECTION_PAT.search(text)) or float(risk) >= 0.4
        words = [w.strip(".,!?:;()[]{}\"'").lower() for w in title.split()]
        keywords = [w for w in words if len(w) >= 3][:5]
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "inspect_issue",
            "suspicious": suspicious,
            "keywords": keywords,
            "char_len": len(text),
            "risk": round(float(risk), 4),
        }

    def scan_environment(
        self,
        *,
        zone: str = "hub",
        peers: int = 0,
        entities: int = 0,
        hazard: float = 0.0,
    ) -> dict[str, Any]:
        """Eyes tool: survey local habitat activity and turbulence."""
        turbulent = float(hazard) >= 0.25
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "scan_environment",
            "zone": zone,
            "crowded": peers >= 3,
            "turbulent": turbulent,
            "entities": int(entities),
        }

    def listen_signals(
        self,
        *,
        topics: tuple[str, ...] | list[str] = (),
        peer_count: int = 0,
        trust: str = "WORLD",
    ) -> dict[str, Any]:
        """Ears tool: summarize active signal topics and trust provenance."""
        topic_list = [str(t) for t in topics]
        self.states["ears"].record(ok=True)
        return {
            "ok": True,
            "organ": "ears",
            "tool": "listen_signals",
            "heard": len(topic_list),
            "topics": topic_list[:6],
            "peer_count": int(peer_count),
            "trust": str(trust),
        }

    def prepare_action(
        self,
        *,
        label: str | None = None,
        verb: str = "label",
        allowed_labels: tuple[str, ...] = (),
        forbidden_verbs: tuple[str, ...] = ("delete",),
    ) -> dict[str, Any]:
        """Hands tool: validate proposed action against Genome invariants."""
        v = str(verb)
        if v in forbidden_verbs:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "prepare_action", "safe": False, "reason": f"forbidden_verb:{v}"}
        if v == "label" and allowed_labels and label not in allowed_labels:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "prepare_action", "safe": False, "reason": f"disallowed_label:{label}"}
        self.states["hands"].record(ok=True)
        return {"ok": True, "organ": "hands", "tool": "prepare_action", "safe": True, "verb": v, "label": label}

    def route_step(
        self,
        *,
        current_zone: str = "hub",
        target_zone: str = "hub",
        neighbors: tuple[str, ...] | list[str] = (),
    ) -> dict[str, Any]:
        """Legs tool: plan a valid topological step toward target_zone."""
        if current_zone == target_zone:
            self.states["legs"].record(ok=True)
            return {"ok": True, "organ": "legs", "tool": "route_step", "next_zone": target_zone, "arrived": True}
        if target_zone in neighbors:
            self.states["legs"].record(ok=True)
            return {"ok": True, "organ": "legs", "tool": "route_step", "next_zone": target_zone, "arrived": False}
        self.states["legs"].record(ok=False)
        return {"ok": False, "organ": "legs", "tool": "route_step", "next_zone": None, "arrived": False}

    def compose_verdict(self, *, label: str, title: str = "", summary: str = "") -> dict[str, Any]:
        """Tongue tool: compose clear, calm verdict phrasing."""
        clean_title = title.strip()[:80] or "spark"
        phrase = summary.strip() or f"Classified '{clean_title}' gently as {label}."
        self.states["tongue"].record(ok=True)
        return {"ok": True, "organ": "tongue", "tool": "compose_verdict", "label": label, "summary": phrase[:160]}

    def list_workspace_files(
        self,
        *,
        root_dir: str = ".",
        sub_path: str = ".",
        extensions: tuple[str, ...] | None = None,
        limit: int = 80,
    ) -> dict[str, Any]:
        """Eyes research tool: safely list non-secret files within root_dir."""
        root, target, err = _resolve_safe_path(root_dir, sub_path)
        if err or root is None or target is None or not target.exists():
            self.states["eyes"].record(ok=False)
            return {"ok": False, "organ": "eyes", "tool": "list_workspace_files", "reason": err or "not_found", "files": []}

        files: list[str] = []
        cap = max(1, min(500, int(limit)))
        truncated = False
        if target.is_file():
            rel = target.relative_to(root).as_posix()
            files.append(rel)
        else:
            for cur_root, dirs, names in os.walk(target, followlinks=False):
                dirs[:] = sorted(d for d in dirs if d not in _IGNORED_DIRS and not d.startswith("."))
                for fname in sorted(names):
                    fpath = Path(cur_root) / fname
                    if fpath.is_symlink():
                        try:
                            fpath.resolve().relative_to(root)
                        except Exception:
                            continue
                    try:
                        rel_p = fpath.relative_to(root)
                    except ValueError:
                        continue
                    if _is_secret_rel_path(rel_p):
                        continue
                    if extensions and fpath.suffix.lower() not in extensions:
                        continue
                    files.append(rel_p.as_posix())
                    if len(files) >= cap:
                        truncated = True
                        break
                if truncated:
                    break
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "list_workspace_files",
            "files": files,
            "truncated": truncated,
        }

    def search_code(
        self,
        *,
        root_dir: str = ".",
        query: str = "",
        max_results: int = 20,
        extensions: tuple[str, ...] = (".py", ".md", ".js", ".html", ".css", ".toml", ".service", ".txt", ".json"),
    ) -> dict[str, Any]:
        """Eyes research tool: bounded case-insensitive text search across confined safe files."""
        cleaned_q = str(query).strip()
        if not cleaned_q:
            self.states["eyes"].record(ok=False)
            return {"ok": False, "organ": "eyes", "tool": "search_code", "reason": "empty_query", "matches": []}

        listed = self.list_workspace_files(root_dir=root_dir, extensions=extensions, limit=400)
        if not listed.get("ok"):
            return {"ok": False, "organ": "eyes", "tool": "search_code", "reason": listed.get("reason"), "matches": []}

        root = Path(root_dir).resolve()
        needle = cleaned_q.lower()
        cap = max(1, min(100, int(max_results)))
        matches: list[dict[str, Any]] = []
        for rel in listed["files"]:
            fpath = root / rel
            try:
                if fpath.stat().st_size > 262_144:
                    continue
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for idx, line in enumerate(text.splitlines(), start=1):
                if needle in line.lower():
                    matches.append({"path": rel, "line": idx, "text": line.strip()[:160]})
                    if len(matches) >= cap:
                        break
            if len(matches) >= cap:
                break
        # Note: list_workspace_files already recorded an eyes call; record search_code separately
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "search_code",
            "query": cleaned_q,
            "matches": matches,
        }

    def read_excerpt(
        self,
        *,
        root_dir: str = ".",
        rel_path: str,
        start_line: int = 1,
        max_lines: int = 60,
        max_bytes: int = 4096,
    ) -> dict[str, Any]:
        """Eyes research tool: read bounded safe file excerpt inside root_dir."""
        root, target, err = _resolve_safe_path(root_dir, rel_path)
        if err or root is None or target is None or not target.exists() or not target.is_file():
            self.states["eyes"].record(ok=False)
            return {
                "ok": False,
                "organ": "eyes",
                "tool": "read_excerpt",
                "reason": err or "not_found",
                "content": "",
            }
        s_line = max(1, int(start_line))
        n_lines = max(1, min(160, int(max_lines)))
        b_cap = max(64, min(16384, int(max_bytes)))
        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            self.states["eyes"].record(ok=False)
            return {"ok": False, "organ": "eyes", "tool": "read_excerpt", "reason": str(exc), "content": ""}

        sliced = lines[s_line - 1 : s_line - 1 + n_lines]
        joined = "\n".join(sliced)
        encoded = joined.encode("utf-8")[:b_cap]
        content = encoded.decode("utf-8", errors="ignore")
        self.states["eyes"].record(ok=True)
        return {
            "ok": True,
            "organ": "eyes",
            "tool": "read_excerpt",
            "path": target.relative_to(root).as_posix(),
            "start_line": s_line,
            "end_line": s_line + max(0, len(sliced) - 1),
            "content": content,
        }

    def compose_research_brief(
        self,
        *,
        question: str,
        summary: str,
        findings: list[dict[str, str]] | tuple[dict[str, str], ...] = (),
        gaps: list[str] | tuple[str, ...] = (),
        confidence: float = 0.7,
        model_used: str = "deterministic",
    ) -> dict[str, Any]:
        """Tongue tool: structure grounded research findings with path:line citations."""
        clean_findings = [
            {
                "claim": str(item.get("claim", ""))[:260],
                "citation": str(item.get("citation", ""))[:160],
            }
            for item in findings[:6]
            if isinstance(item, dict) and item.get("claim")
        ]
        clean_gaps = [str(g)[:200] for g in gaps[:5]]
        conf = round(max(0.0, min(1.0, float(confidence))), 3)
        self.states["tongue"].record(ok=True)
        return {
            "ok": True,
            "organ": "tongue",
            "tool": "compose_research_brief",
            "question": str(question)[:300],
            "summary": str(summary)[:500],
            "findings": clean_findings,
            "gaps": clean_gaps,
            "confidence": conf,
            "model_used": str(model_used),
        }

    # ------------------------------------------------------------ Sandboxed Coding & Verification Tools
    def apply_edit(
        self,
        *,
        rel_path: str,
        target: str,
        replacement: str,
        workspace_dir: str = ".",
    ) -> dict[str, Any]:
        """Hands coding tool: apply an exact single replacement inside confined workspace_dir."""
        root, target_path, err = _resolve_safe_path(workspace_dir, rel_path)
        if err or root is None or target_path is None or not target_path.exists() or not target_path.is_file():
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "apply_edit", "reason": err or "not_found"}
        if not target:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "apply_edit", "reason": "empty_target"}
        try:
            original = target_path.read_text(encoding="utf-8")
        except OSError as exc:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "apply_edit", "reason": str(exc)}
        if target not in original:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "apply_edit", "reason": "target_not_found"}

        updated = original.replace(target, replacement, 1)
        target_path.write_text(updated, encoding="utf-8")
        rel = target_path.relative_to(root).as_posix()
        self.states["hands"].record(ok=True)
        return {
            "ok": True,
            "organ": "hands",
            "tool": "apply_edit",
            "rel_path": rel,
            "backup": {
                "action": "edit",
                "rel_path": rel,
                "previous_content": original,
                "existed": True,
            },
        }

    def create_file(
        self,
        *,
        rel_path: str,
        content: str,
        workspace_dir: str = ".",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Hands coding tool: safely create a file inside confined workspace_dir."""
        root, target_path, err = _resolve_safe_path(workspace_dir, rel_path)
        if err or root is None or target_path is None:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "create_file", "reason": err or "invalid_path"}
        existed = target_path.exists()
        if existed and not overwrite:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "create_file", "reason": "file_exists"}
        prev = target_path.read_text(encoding="utf-8") if existed and target_path.is_file() else None
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(str(content), encoding="utf-8")
        rel = target_path.relative_to(root).as_posix()
        self.states["hands"].record(ok=True)
        return {
            "ok": True,
            "organ": "hands",
            "tool": "create_file",
            "rel_path": rel,
            "backup": {
                "action": "create",
                "rel_path": rel,
                "previous_content": prev,
                "existed": existed,
            },
        }

    def rollback_edit(self, *, backup_record: dict[str, Any], workspace_dir: str = ".") -> dict[str, Any]:
        """Hands coding tool: cleanly restore or remove a file using its backup record."""
        rel_path = str((backup_record or {}).get("rel_path", "")).strip()
        if not rel_path:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "rollback_edit", "reason": "missing_rel_path"}
        root, target_path, err = _resolve_safe_path(workspace_dir, rel_path)
        if err or root is None or target_path is None:
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "rollback_edit", "reason": err or "invalid_path"}
        existed = bool(backup_record.get("existed"))
        prev = backup_record.get("previous_content")
        if existed and prev is not None:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(str(prev), encoding="utf-8")
        else:
            target_path.unlink(missing_ok=True)
        rel = target_path.relative_to(root).as_posix()
        self.states["hands"].record(ok=True)
        return {"ok": True, "organ": "hands", "tool": "rollback_edit", "rel_path": rel, "restored": True}

    def run_checks(
        self,
        *,
        cmd_kind: str = "py_compile",
        target_path: str = ".",
        workspace_dir: str = ".",
    ) -> dict[str, Any]:
        """Hands verification tool: execute allowlisted shell=False checks (py_compile or pytest)."""
        kind = str(cmd_kind).strip().lower()
        if kind not in ("py_compile", "pytest"):
            self.states["hands"].record(ok=False)
            return {
                "ok": False,
                "organ": "hands",
                "tool": "run_checks",
                "cmd_kind": kind,
                "passed": False,
                "reason": f"disallowed_check_kind:{kind}",
            }
        root, resolved, err = _resolve_safe_path(workspace_dir, target_path)
        if err or root is None or resolved is None or not resolved.exists():
            self.states["hands"].record(ok=False)
            return {
                "ok": False,
                "organ": "hands",
                "tool": "run_checks",
                "cmd_kind": kind,
                "passed": False,
                "reason": err or "target_not_found",
            }

        if kind == "py_compile":
            if resolved.is_file():
                targets = [str(resolved)]
            else:
                listed = self.list_workspace_files(root_dir=str(root), sub_path=target_path, extensions=(".py",), limit=60)
                targets = [str(root / rel) for rel in listed.get("files", [])]
            if not targets:
                self.states["hands"].record(ok=True)
                return {"ok": True, "organ": "hands", "tool": "run_checks", "cmd_kind": kind, "passed": True, "returncode": 0, "output": "no python targets"}
            cmd = [sys.executable, "-m", "py_compile", *targets]
        else:
            cmd = [sys.executable, "-m", "pytest", "-q", str(resolved)]

        env = {**os.environ, "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
        try:
            proc = subprocess.run(cmd, cwd=str(root), shell=False, capture_output=True, text=True, timeout=20, env=env)
            passed = proc.returncode == 0
            out = (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip()[-1200:]
            self.states["hands"].record(ok=passed)
            return {
                "ok": True,
                "organ": "hands",
                "tool": "run_checks",
                "cmd_kind": kind,
                "passed": passed,
                "returncode": proc.returncode,
                "output": out,
            }
        except subprocess.TimeoutExpired:
            self.states["hands"].record(ok=False)
            return {
                "ok": False,
                "organ": "hands",
                "tool": "run_checks",
                "cmd_kind": kind,
                "passed": False,
                "returncode": -1,
                "reason": "check_timeout",
            }

    def delegate_swarm(self, *, goal: str = "", mode: str = "full") -> dict[str, Any]:
        """Hands orchestration tool: execute an SDLC ExecutionGraph via SwarmCoordinator."""
        from .orchestration import SwarmCoordinator

        coord = SwarmCoordinator()
        res = coord.run_loop(goal=str(goal or "verify bigBangEnv"), mode=str(mode or "full"))
        ok = bool(res.get("ok"))
        self.states["hands"].record(ok=ok)
        return {
            "ok": ok,
            "organ": "hands",
            "tool": "delegate_swarm",
            "swarm": res,
        }

    def run_crew(
        self,
        *,
        goal: str = "",
        preset: str = "engineering",
        process: str = "sequential",
    ) -> dict[str, Any]:
        """Hands orchestration tool: run a role-based AgenticCrew."""
        from .crew import build_default_crew

        crew = build_default_crew(
            goal=str(goal or "verify bigBangEnv"),
            preset=str(preset or "engineering"),
            process=str(process or "sequential"),
        )
        res = crew.kickoff(goal=str(goal or "verify bigBangEnv"))
        ok = bool(res.get("ok"))
        self.states["hands"].record(ok=ok)
        return {
            "ok": ok,
            "organ": "hands",
            "tool": "run_crew",
            "crew_run": res,
        }

    def run_workflow(
        self,
        *,
        name: str = "feature-delivery",
        goal: str = "",
        workflows_dir: str = ".bigbang/workflows",
    ) -> dict[str, Any]:
        """Hands orchestration tool: execute a declarative `.bigbang/workflows/*.json` pipeline."""
        from pathlib import Path
        from .workflows import WorkflowRunner, load_workflow

        target = Path(workflows_dir) / f"{name}.json"
        if not target.is_file():
            self.states["hands"].record(ok=False)
            return {"ok": False, "organ": "hands", "tool": "run_workflow", "reason": f"workflow not found: {target}"}
        spec = load_workflow(target)
        res = WorkflowRunner().run(spec, goal=str(goal or spec.description))
        ok = bool(res.get("ok"))
        self.states["hands"].record(ok=ok)
        return {
            "ok": ok,
            "organ": "hands",
            "tool": "run_workflow",
            "workflow_run": res,
        }

    def run_tool(self, organ_name: str, tool_name: str, **kwargs: Any) -> dict[str, Any]:
        dispatch = {
            ("eyes", "inspect_issue"): self.inspect_issue,
            ("eyes", "scan_environment"): self.scan_environment,
            ("eyes", "list_workspace_files"): self.list_workspace_files,
            ("eyes", "search_code"): self.search_code,
            ("eyes", "read_excerpt"): self.read_excerpt,
            ("ears", "listen_signals"): self.listen_signals,
            ("hands", "prepare_action"): self.prepare_action,
            ("hands", "apply_edit"): self.apply_edit,
            ("hands", "create_file"): self.create_file,
            ("hands", "rollback_edit"): self.rollback_edit,
            ("hands", "run_checks"): self.run_checks,
            ("hands", "delegate_swarm"): self.delegate_swarm,
            ("hands", "run_crew"): self.run_crew,
            ("hands", "run_workflow"): self.run_workflow,
            ("legs", "route_step"): self.route_step,
            ("tongue", "compose_verdict"): self.compose_verdict,
            ("tongue", "compose_research_brief"): self.compose_research_brief,
        }
        fn = dispatch.get((organ_name, tool_name))
        if fn is None:
            if organ_name in self.states:
                self.states[organ_name].record(ok=False)
            return {"ok": False, "organ": organ_name, "tool": tool_name, "reason": "unknown_tool"}
        return fn(**kwargs)


__all__ = ["DEFAULT_TOOL_COSTS", "ORGAN_ORDER", "ToolOrganRegistry", "ToolOrganState"]
