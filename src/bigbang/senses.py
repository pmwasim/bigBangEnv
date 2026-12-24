"""Senses: how a living Body feels the real world between wakes.

A sense reads something outside the organism and drops it into the
home's sense folder as plain files. The Host then feeds those files to
the kernel at WORLD trust, exactly like any other stranger's words: a
sense never raises trust and never acts. It only lets the world in.

The first sense is sight of a GitHub repository's open issues. It uses
the public REST API with an optional read-only token, writes one file per
issue it has not seen before (``senses/issues/<number>.json``), and never
writes back to GitHub. Acting on the world stays a separate, later step.

The second sense is pain: a workflow that is failing now in the same repository
becomes a symptom the Body notices, under an id far above any issue number. A
failure that a later run fixed, or one on a branch that is gone, has healed.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Callable, Iterable

API = "https://api.github.com"
MAX_TITLE = 300
MAX_BODY = 8000
MAX_PAGES = 5
PER_PAGE = 100
RUNS_PER_LOOK = 100
# Symptoms (failed runs) live above every plausible issue number and below 2**31.
SYMPTOM_BASE = 1_500_000_000
SYMPTOM_SPAN = 600_000_000

Fetch = Callable[[str, dict], object]


def _http_json(url: str, headers: dict) -> object:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https host
        return json.loads(resp.read().decode("utf-8"))


def _check_repo(repo: str) -> None:
    if repo.count("/") != 1 or not all(repo.split("/")):
        raise ValueError(f"repo must look like owner/name, got {repo!r}")


def _headers(token: str | None) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "bigbang-senses"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def github_issues(repo: str, token: str | None = None, *, fetch: Fetch | None = None,
                  max_pages: int = MAX_PAGES) -> list[dict]:
    """Open issues of ``owner/name`` (newest pages read first), sorted by number."""
    _check_repo(repo)
    fetch = fetch or _http_json
    headers = _headers(token)
    found: list[dict] = []
    for page in range(1, max_pages + 1):
        # Newest first: new issues are always seen even when the backlog is longer
        # than MAX_PAGES; older ones already in the home stay there.
        url = (f"{API}/repos/{repo}/issues?state=open&sort=created&direction=desc"
               f"&per_page={PER_PAGE}&page={page}")
        items = fetch(url, headers)
        if not isinstance(items, list) or not items:
            break
        for item in items:
            if not isinstance(item, dict) or "pull_request" in item:
                continue
            number = item.get("number")
            title = item.get("title")
            if not isinstance(number, int) or isinstance(number, bool) or not isinstance(title, str):
                continue
            body = item.get("body")
            found.append({"id": number, "title": title[:MAX_TITLE],
                          "body": (body if isinstance(body, str) else "")[:MAX_BODY]})
        if len(items) < PER_PAGE:
            break
    found.sort(key=lambda issue: issue["id"])
    return found


def deposit(home: str | os.PathLike, issues: Iterable[dict]) -> int:
    """Write issues the home has not seen yet. Returns how many were new."""
    folder = Path(home) / "senses" / "issues"
    folder.mkdir(parents=True, exist_ok=True)
    new = 0
    for issue in sorted(issues, key=lambda i: i["id"]):
        path = folder / f"{issue['id']:07d}.json"
        if path.exists():
            continue
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(issue, sort_keys=True))
        tmp.replace(path)
        new += 1
    return new


def _pages(fetch: Fetch, url: str, headers: dict, key: str | None) -> list:
    """Read up to MAX_PAGES pages of a list endpoint (``key`` names the list in an object answer)."""
    items: list = []
    for page in range(1, MAX_PAGES + 1):
        data = fetch(f"{url}&page={page}", headers)
        chunk = data.get(key, []) if (key and isinstance(data, dict)) else data
        if not isinstance(chunk, list) or not chunk:
            break
        items.extend(chunk)
        if len(chunk) < 100:
            break
    return items


def github_failed_runs(repo: str, token: str | None = None, *, fetch: Fetch | None = None,
                       limit: int = RUNS_PER_LOOK) -> list[dict]:
    """Workflows that are failing *now*, as symptoms: ``{id, title, body}`` with a high id.

    Pain heals. Only the newest finished run of each workflow on each branch counts: a
    failure followed by a success is healed, and so is a failure on a branch that no
    longer exists (a lost limb). Runs come newest first from the API.
    """
    _check_repo(repo)
    fetch = fetch or _http_json
    headers = _headers(token)
    # The hourly heartbeat fills the run list fast, so look back several pages: a workflow
    # that last ran days ago and failed is still failing.
    runs = _pages(fetch, f"{API}/repos/{repo}/actions/runs?status=completed&per_page={limit}",
                  headers, "workflow_runs")
    try:
        listed = _pages(fetch, f"{API}/repos/{repo}/branches?per_page=100", headers, None)
    except OSError:
        listed = []
    # A repository always has a branch; an empty answer means the look failed, not "none left".
    living = {str(b.get("name")) for b in listed if isinstance(b, dict)} or None
    newest: set[tuple[str, str]] = set()
    found: list[dict] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        run_id = run.get("id")
        if not isinstance(run_id, int) or isinstance(run_id, bool):
            continue
        name = str(run.get("name") or "workflow")
        branch = str(run.get("head_branch") or "?")
        key = (str(run.get("workflow_id") or name), branch)
        if run.get("conclusion") not in ("success", "failure"):
            continue  # cancelled, skipped or timed out runs neither hurt nor heal
        if key in newest:
            continue  # an older run of a workflow whose newest run was already judged
        newest.add(key)
        if run.get("conclusion") != "failure" or (living is not None and branch not in living):
            continue
        sha = str(run.get("head_sha") or "")[:7]
        commit = run.get("head_commit") if isinstance(run.get("head_commit"), dict) else {}
        message = str(commit.get("message") or "").splitlines()[0:1]
        found.append({
            "id": SYMPTOM_BASE + run_id % SYMPTOM_SPAN,
            "title": f"Build failed: {name} on {branch}"[:MAX_TITLE],
            "body": (f"Workflow run {run.get('run_number')} of {name} failed at commit {sha}. "
                     f"Commit: {message[0] if message else ''}")[:MAX_BODY],
        })
    found.sort(key=lambda symptom: symptom["id"])
    return found


def sense_github(home: str | os.PathLike, repo: str, token: str | None = None, *,
                 fetch: Fetch | None = None, runs: bool = True) -> dict:
    """Look at the repository once and leave what is new in the home."""
    issues = github_issues(repo, token, fetch=fetch)
    seen = {"repo": repo, "open_issues": len(issues), "new": deposit(home, issues)}
    if runs:
        try:
            symptoms = github_failed_runs(repo, token, fetch=fetch)
        except OSError as exc:  # a numb sense is not fatal; the issues were already seen
            seen["failed_runs_error"] = str(exc)[:200]
        else:
            seen["failed_runs"] = len(symptoms)
            seen["new"] += deposit(home, symptoms)
    return seen
