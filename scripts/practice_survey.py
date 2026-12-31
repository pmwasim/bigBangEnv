"""Survey for a practice trial: count the supply, and check that the learner can pass at all.

Read-only (GET on GitHub's search API). It never writes to the surveyed project.

1. Supply: for each month of a window, how many closed issues carry exactly one mapped label.
2. Feasibility, on a *calibration* window that is not the trial's own pool: replay that stream
   through the real practice machinery (the real Body and its real reflex learning) with an
   oracle brain that always gives the maintainers' answer. That is the best any brain could do,
   so if this run cannot reach the pass mark, no real run can.
   ``--variant lead-word`` repeats the replay with a one-word title signature, to size a fix.

Usage: python3 scripts/practice_survey.py --repo pandas-dev/pandas \
         --supply 2025-01:2026-08 --calibrate 2024-01:2024-12
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
import tempfile
import time
import urllib.parse
from typing import Any

from bigbang import practice
from bigbang.body import FastSpineReflex
from bigbang.brains import Thought
from bigbang.senses import API, MAX_BODY, MAX_TITLE, _headers, _http_json


def months(span: str) -> list[tuple[str, str]]:
    start, end = span.split(":")
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        last = calendar.monthrange(y, m)[1]
        out.append((f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last:02d}"))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fetch_month(repo: str, first: str, last: str, token: str | None, pause: float,
                truncated: list[str] | None = None) -> list[dict[str, Any]]:
    """Every closed issue of one month. GitHub search stops at 1,000 results, so a month that
    fills all ten pages is named in ``truncated`` instead of being counted as whole."""
    items: list[dict[str, Any]] = []
    query = f"repo:{repo} is:issue is:closed created:{first}..{last}"
    for page in range(1, 11):
        url = (f"{API}/search/issues?q={urllib.parse.quote(query)}&sort=created&order=asc"
               f"&per_page=100&page={page}")
        data = _http_json(url, _headers(token))
        time.sleep(pause)
        batch = data.get("items") if isinstance(data, dict) else None
        if not batch:
            break
        items.extend(i for i in batch if isinstance(i, dict) and "pull_request" not in i)
        if len(batch) < 100:
            break
    else:
        if truncated is not None:
            truncated.append(first[:7])
    return items


def sorted_items(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in raw:
        names = [lb.get("name", "") for lb in item.get("labels") or [] if isinstance(lb, dict)]
        answer = practice.answer_for([n for n in names if isinstance(n, str)], practice.TRIAL["label_map"])
        if answer is None or not isinstance(item.get("title"), str):
            continue
        body = item.get("body") if isinstance(item.get("body"), str) else ""
        out.append({"number": item["number"], "title": item["title"][:MAX_TITLE], "body": body[:MAX_BODY],
                    "created_at": item.get("created_at", ""), "labels": item.get("labels") or []})
    return sorted(out, key=lambda i: (i["created_at"], i["number"]))


class Oracle:
    """Always the maintainers' answer. Costs about what one Workers AI question costs the Body
    (1,000 to 2,000 tokens at 0.5 energy per 1,000), so the Body's energy runs as in a real wake."""

    name = "oracle"
    cost = 1.0

    def __init__(self, answers: dict[str, str]):
        self.answers = answers

    def classify(self, title: str, body: str, labels: tuple[str, ...]) -> Thought:
        return Thought(self.answers.get(practice._key(title, body), "needs-human"), "oracle", self.cost)


def replay(stream: list[dict[str, Any]], *, variant: str = "two-words") -> dict[str, Any]:
    """Run the real practice loop over ``stream`` with an oracle brain and judge it by the trial's rules."""
    answers = {practice._key(i["title"], i["body"]): practice.answer_for(
        [lb.get("name", "") for lb in i["labels"]], practice.TRIAL["label_map"]) for i in stream}
    by_created = {i["number"]: i for i in stream}
    since0 = stream[0]["created_at"] if stream else "1970-01-01T00:00:00Z"

    def fetch(url: str, headers: dict) -> dict:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        window = q["q"][0].split("created:")[1]
        since, until = window.split("..") if ".." in window else (window.lstrip(">="), "9999")
        page = int(q["page"][0])
        chosen = [i for i in stream if since <= i["created_at"] <= until]
        return {"items": chosen[(page - 1) * 100: page * 100]}

    saved = dict(practice.TRIAL)
    saved_sig = FastSpineReflex.extract_signature
    practice.TRIAL.update(created_from=since0, created_to="9999-12-31T00:00:00Z",
                          deadline="9999-01-01T00:00:00Z")
    if variant == "lead-word":
        def one_word(title: str) -> str:
            words = [w.strip(".,!?:;()[]{}\"'") for w in title.lower().split()]
            words = [w for w in words if len(w) >= 3][:1]
            return words[0] if words else ""
        FastSpineReflex.extract_signature = staticmethod(one_word)
    try:
        with tempfile.TemporaryDirectory() as home:
            for w in range(practice.TRIAL["scored_wakes"]):
                out = practice.practice_wake(home, brain=Oracle(answers), fetch=fetch, ticks=120,
                                             at=f"2026-01-01T00:{w:02d}:00Z")
                if out.get("skipped"):
                    break
            card = json.load(open(os.path.join(home, "practice", "scorecard.json")))
    finally:
        practice.TRIAL.clear()
        practice.TRIAL.update(saved)
        FastSpineReflex.extract_signature = saved_sig
    verdict = practice.judge(card["wakes"], now="9999-01-01T00:00:00Z")
    return {"variant": variant, "issues_used": sum(w["n"] for w in card["wakes"]),
            "stream_size": len(by_created), "learned_per_wake": [w["learned"] for w in card["wakes"]],
            "other_per_wake": [w.get("other", 0) for w in card["wakes"]],
            "verdict": verdict}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=practice.TRIAL["repo"])
    ap.add_argument("--supply", required=True, help="YYYY-MM:YYYY-MM, the candidate trial pool")
    ap.add_argument("--calibrate", required=True, help="YYYY-MM:YYYY-MM, a window outside the pool")
    ap.add_argument("--pause", type=float, default=2.2, help="seconds between search calls")
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")

    supply = {}
    truncated: list[str] = []
    for first, last in months(args.supply):
        supply[first[:7]] = len(sorted_items(fetch_month(args.repo, first, last, token, args.pause, truncated)))
    calib: list[dict[str, Any]] = []
    for first, last in months(args.calibrate):
        calib.extend(sorted_items(fetch_month(args.repo, first, last, token, args.pause, truncated)))
    calib.sort(key=lambda i: (i["created_at"], i["number"]))

    need = practice.TRIAL["scored_wakes"] * practice.TRIAL["per_wake"]
    report = {"repo": args.repo, "need_issues": need,
              "supply": {"window": args.supply, "sorted_issues": sum(supply.values()), "by_month": supply},
              # months where search hit its 1,000-result cap: their counts are a lower bound
              "truncated_months": truncated,
              "calibration": {"window": args.calibrate, "sorted_issues": len(calib),
                              "current_learner": replay(calib),
                              "lead_word_learner": replay(calib, variant="lead-word")}}
    text = json.dumps(report, indent=1, sort_keys=True)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("### Practice survey\n```json\n" + text + "\n```\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
