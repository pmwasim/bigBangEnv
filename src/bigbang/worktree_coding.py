"""Isolated Git Worktree Coding & Diff Approval Workflow (Phase 5)."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .coding import run_plan_and_code

_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{2,80}$")
MAX_DIFF_CHARS = 6000


def _run_git(args: list[str], *, cwd: str | Path, timeout: float = 20.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _git_root(repo_dir: str | Path) -> Path:
    proc = _run_git(["rev-parse", "--show-toplevel"], cwd=repo_dir, timeout=10.0)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise ValueError(f"{repo_dir!r} is not inside a git repository: {(proc.stderr or '').strip()}")
    return Path(proc.stdout.strip()).resolve()


def _validate_branch_name(branch: str) -> str:
    cleaned = str(branch or "").strip()
    if not cleaned or ".." in cleaned or cleaned.startswith("-") or not _SAFE_BRANCH_RE.fullmatch(cleaned):
        raise ValueError(f"Unsafe branch name {branch!r}")
    if cleaned in ("main", "master"):
        raise ValueError("Worktree coding must never target main or master directly.")
    return cleaned


def run_worktree_code(
    goal: str,
    *,
    repo_dir: str | Path = ".",
    branch_prefix: str = "bigbang/wt",
    brain: Any = None,
    memory: Any = None,
    target_file: str | None = None,
    patch_spec: dict[str, Any] | None = None,
    keep_worktree: bool = True,
) -> dict[str, Any]:
    """Run Research -> Plan -> Edit -> Verify inside an isolated git worktree branch."""
    repo_root = _git_root(repo_dir)
    slug = re.sub(r"[^a-z0-9]+", "-", str(goal).lower()).strip("-")[:28] or "task"
    stamp = int(time.time() * 1000) % 1_000_000
    branch = _validate_branch_name(f"{branch_prefix.rstrip('/')}/{slug}-{stamp}")

    wt_parent = Path(tempfile.mkdtemp(prefix="bigbang-wt-"))
    wt_dir = wt_parent / "worktree"

    add_proc = _run_git(["worktree", "add", "-b", branch, str(wt_dir), "HEAD"], cwd=repo_root)
    if add_proc.returncode != 0:
        shutil.rmtree(wt_parent, ignore_errors=True)
        raise RuntimeError(f"git worktree add failed: {(add_proc.stderr or add_proc.stdout).strip()}")

    try:
        code_res = run_plan_and_code(
            goal,
            workspace_dir=wt_dir,
            brain=brain,
            apply=True,
            verify=True,
            rollback_on_fail=True,
            target_file=target_file,
            patch_spec=patch_spec,
        )
        status_proc = _run_git(["status", "--short"], cwd=wt_dir)
        changed_files = [
            ln[3:].strip()
            for ln in status_proc.stdout.splitlines()
            if len(ln) >= 4
        ]
        diff_tracked = _run_git(["diff"], cwd=wt_dir).stdout
        # Include untracked new files summary if any
        diff_text = diff_tracked
        if not diff_text.strip() and changed_files:
            snippets = []
            for rel in changed_files[:4]:
                fpath = (wt_dir / rel).resolve()
                if fpath.is_relative_to(wt_dir) and fpath.is_file():
                    body = fpath.read_text(encoding="utf-8", errors="replace")[:1400]
                    snippets.append(f"+++ b/{rel}\n{body}")
            diff_text = "\n".join(snippets)
        if len(diff_text) > MAX_DIFF_CHARS:
            diff_text = diff_text[:MAX_DIFF_CHARS] + "\n... [truncated]"

        report = {
            "goal": str(goal).strip(),
            "repo_dir": str(repo_root),
            "worktree_dir": str(wt_dir),
            "worktree_parent": str(wt_parent),
            "branch": branch,
            "changed_files": changed_files,
            "git_diff": diff_text,
            **code_res,
        }
        if memory is not None:
            try:
                memory.record(
                    "code",
                    f"[worktree] {goal}",
                    f"Worktree {branch}: {len(changed_files)} file(s), passed={code_res['verification']['passed']}",
                    outcome="passed" if code_res["verification"]["passed"] else "failed",
                    tags=["worktree", branch],
                    payload=report,
                )
            except Exception:
                pass
        if not keep_worktree:
            cleanup_worktree(repo_root, wt_dir, branch=branch, delete_branch=True)
            report["cleaned_up"] = True
        else:
            report["cleaned_up"] = False
        return report
    except Exception:
        cleanup_worktree(repo_root, wt_dir, branch=branch, delete_branch=True)
        raise


def commit_worktree_change(
    repo_dir: str | Path,
    worktree_dir: str | Path,
    branch: str,
    *,
    message: str,
) -> dict[str, Any]:
    """Commit staged changes on the isolated worktree branch (never pushes or touches main)."""
    safe_branch = _validate_branch_name(branch)
    repo_root = _git_root(repo_dir)
    wt_path = Path(worktree_dir).resolve()
    if not wt_path.is_dir():
        raise FileNotFoundError(f"Worktree directory missing: {wt_path}")

    cur_branch = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=wt_path).stdout.strip()
    if cur_branch != safe_branch:
        raise ValueError(f"Worktree branch mismatch: expected {safe_branch!r}, got {cur_branch!r}")

    add_res = _run_git(["add", "-A"], cwd=wt_path)
    if add_res.returncode != 0:
        raise RuntimeError(f"git add failed: {add_res.stderr.strip()}")

    clean_msg = str(message or f"bigbang: {safe_branch}").strip()[:200]
    cm_res = _run_git(
        [
            "-c", "user.name=bigBangEnv Organism",
            "-c", "user.email=organism@bigbang.local",
            "commit", "-m", clean_msg,
        ],
        cwd=wt_path,
    )
    if cm_res.returncode != 0:
        raise RuntimeError(f"git commit failed: {(cm_res.stderr or cm_res.stdout).strip()}")

    sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=wt_path).stdout.strip()
    cleanup_worktree(repo_root, wt_path, branch=safe_branch, delete_branch=False)
    return {"ok": True, "branch": safe_branch, "commit": sha, "message": clean_msg}


def cleanup_worktree(
    repo_dir: str | Path,
    worktree_dir: str | Path,
    *,
    branch: str | None = None,
    delete_branch: bool = False,
) -> dict[str, Any]:
    """Safely remove temporary git worktree directory and optionally delete its feature branch."""
    repo_root = _git_root(repo_dir)
    wt_path = Path(worktree_dir).resolve()
    _run_git(["worktree", "remove", "--force", str(wt_path)], cwd=repo_root)
    parent = wt_path.parent
    if parent.name.startswith("bigbang-wt-") and parent.exists():
        shutil.rmtree(parent, ignore_errors=True)
    _run_git(["worktree", "prune"], cwd=repo_root)

    branch_deleted = False
    if delete_branch and branch:
        safe_branch = _validate_branch_name(branch)
        del_res = _run_git(["branch", "-D", safe_branch], cwd=repo_root)
        branch_deleted = del_res.returncode == 0
    return {"ok": True, "worktree_removed": not wt_path.exists(), "branch_deleted": branch_deleted}


__all__ = [
    "cleanup_worktree",
    "commit_worktree_change",
    "run_worktree_code",
]
