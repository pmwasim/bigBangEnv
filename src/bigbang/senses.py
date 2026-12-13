"""Senses: how a living Body feels the real world between wakes.

A sense reads something outside the organism and drops it into the
home's sense folder as plain files. The Host then feeds those files to
the kernel at WORLD trust, exactly like any other stranger's words: a
sense never raises trust and never acts. It only lets the world in.

The first sense is sight of a GitHub repository's open issues. It uses
the public REST API with an optional read-only token, writes one file per
issue it has not seen before (``senses/issues/<number>.json``), and never
writes back to GitHub. Acting on the world stays a separate, later step.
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

Fetch = Callable[[str, dict], object]


def _http_json(url: str, headers: dict) -> object:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - fixed https host
        return json.loads(resp.read().decode("utf-8"))


def github_issues(repo: str, token: str | None = None, *, fetch: Fetch | None = None,
                  max_pages: int = MAX_PAGES) -> list[dict]:
    """Open issues of ``owner/name``, oldest first, pull requests left out."""
    if repo.count("/") != 1 or not all(repo.split("/")):
        raise ValueError(f"repo must look like owner/name, got {repo!r}")
    fetch = fetch or _http_json
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "bigbang-senses"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    found: list[dict] = []
    for page in range(1, max_pages + 1):
        url = (f"{API}/repos/{repo}/issues?state=open&sort=created&direction=asc"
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


def sense_github(home: str | os.PathLike, repo: str, token: str | None = None, *,
                 fetch: Fetch | None = None) -> dict:
    """Look at the repository once and leave what is new in the home."""
    issues = github_issues(repo, token, fetch=fetch)
    return {"repo": repo, "open_issues": len(issues), "new": deposit(home, issues)}
