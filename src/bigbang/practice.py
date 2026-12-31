"""Practice: a school where a separate Body learns on someone else's real, already-sorted work.

The Body's own repository gives it almost nothing to do, so its learning cannot be
seen there. Practice lends it a stream of real issues from a busy public project
that its maintainers have already sorted, and keeps those maintainers' labels
hidden from it as an answer key. After each practice wake the Body's labels are
marked against that key and against two simple baselines that never learn.

Rules this module keeps (ADR-0043, docs/experiments/practice-trial.md):

* Read only. It sends GET requests to GitHub's public search API and nothing else.
  It never posts, reacts, labels or opens anything on the other project.
* The other project's issue text is untrusted data. It reaches the Body only through
  the same sense folder as any stranger's words (WORLD trust); the answer key lives
  outside that folder, where no cell can read it.
* The practice Body lives in its own home with its own journal, so the real life
  count on the life page never includes practice work.
* The trial's pass and fail rules are fixed in ``TRIAL`` below and in the trial
  document, and are written down before the first practice wake.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterable

from . import life
from .brains import RuleBrain, Thought
from .senses import API, MAX_BODY, MAX_TITLE, Fetch, _check_repo, _headers, _http_json, deposit

# The pre-registered trials. Changing any value of a trial after its first practice wake
# breaks it; a new trial needs a new name, a new ADR and a fresh practice home.
TRIALS: dict[str, dict[str, Any]] = {}
TRIALS["practice-1"] = {
    "name": "practice-1",
    "repo": "pandas-dev/pandas",
    "created_from": "2026-09-01T00:00:00Z",
    "per_wake": 20,
    # The project's own labels, mapped onto the Body's six. An issue whose labels map to
    # no label or to more than one is not shown to the Body.
    "label_map": {"bug": "bug", "enhancement": "feature", "docs": "docs", "usage question": "question"},
    "scored_wakes": 28,
    "deadline": "2027-01-14T00:00:00Z",
    "min_scored_wakes": 16,
    "window": 7,
    "min_learned_share": 0.10,
    "min_learned_accuracy": 0.70,
    "min_learned_issues": 20,
    "max_accuracy_drop": 0.05,
    "majority_label": "bug",
}
# Trial 2 (ADR-0044, docs/experiments/practice-trial-2.md): the same pass mark, scored-wake count,
# minimum and window as trial 1, counted from its own start, on an older pool that holds enough
# sorted issues. Its pool ends before trial 1's began, so no issue trial 1 scored can return.
TRIALS["practice-2"] = {
    **TRIALS["practice-1"],
    "name": "practice-2",
    "created_from": "2025-01-01T00:00:00Z",
    "created_to": "2026-08-31T23:59:59Z",
    "deadline": "2027-01-21T00:00:00Z",
}
CURRENT = "practice-2"
TRIAL: dict[str, Any] = TRIALS[CURRENT]

LABELS = ("bug", "feature", "question", "docs", "spam", "needs-human")
STATIC_TAGS = {"[bug]": "bug", "[feature]": "feature", "[docs]": "docs", "[question]": "question"}
STATIC_SPAM = ("free money", "click here", "buy now", "casino")
MAX_SEARCH_PAGES = 3


def _key(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n\x00\n{body}".encode("utf-8")).hexdigest()[:24]


def _static(title: str, body: str) -> str | None:
    """The Body's innate reflexes (perception.reflex TAGS and SPAM): instinct, not learning."""
    lowered = title.lower().strip()
    for tag, label in STATIC_TAGS.items():
        if lowered.startswith(tag):
            return label
    text = f"{lowered}\n{body.lower()}"
    return "spam" if any(p in text for p in STATIC_SPAM) else None


def answer_for(labels: Iterable[str], label_map: dict[str, str]) -> str | None:
    """The maintainers' answer, or None when their labels do not name exactly one of ours."""
    mapped = {label_map[name.strip().lower()] for name in labels if name.strip().lower() in label_map}
    return mapped.pop() if len(mapped) == 1 else None


def fetch_sorted_issues(repo: str, since: str, token: str | None = None, *, fetch: Fetch | None = None,
                        skip: Iterable[int] = (), want: int = 20,
                        label_map: dict[str, str] | None = None,
                        progress: dict[str, str] | None = None,
                        until: str | None = None) -> list[dict[str, Any]]:
    """Closed, maintainer-sorted issues of ``repo`` created at or after ``since``, oldest first.

    Read-only: one GET per search page. Returns at most ``want`` issues not in ``skip``,
    each with its hidden ``answer``. Text is cut to the same lengths as the open-issue sense.
    ``progress["last_created"]`` is set to the creation time of the last issue looked at, sorted
    or not, so a stretch of unsorted issues cannot hold the search in one place.
    """
    _check_repo(repo)
    fetch = fetch or _http_json
    label_map = label_map or TRIAL["label_map"]
    seen = set(skip)
    found: list[dict[str, Any]] = []
    window = f"created:{since}..{until}" if until else f"created:>={since}"
    query = f"repo:{repo} is:issue is:closed {window}"
    for page in range(1, MAX_SEARCH_PAGES + 1):
        url = (f"{API}/search/issues?q={urllib.parse.quote(query)}&sort=created&order=asc"
               f"&per_page=100&page={page}")
        data = fetch(url, _headers(token))
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list) or not items:
            break
        for item in items:
            if not isinstance(item, dict) or "pull_request" in item:
                continue
            number, title = item.get("number"), item.get("title")
            if not isinstance(number, int) or isinstance(number, bool) or not isinstance(title, str):
                continue
            if progress is not None and isinstance(item.get("created_at"), str):
                progress["last_created"] = max(progress.get("last_created", ""), item["created_at"])
            if number in seen:
                continue
            names = [lb.get("name", "") for lb in item.get("labels") or [] if isinstance(lb, dict)]
            answer = answer_for([n for n in names if isinstance(n, str)], label_map)
            if answer is None:
                continue
            body = item.get("body")
            seen.add(number)
            found.append({"id": number, "title": title[:MAX_TITLE],
                          "body": (body if isinstance(body, str) else "")[:MAX_BODY],
                          "answer": answer, "created_at": str(item.get("created_at", ""))})
            if len(found) >= want:
                return found
        if len(items) < 100:
            break
    return found


class WatchedBrain:
    """Passes every question to the real brain and remembers which issues reached it.

    An issue the Body sorted without asking its brain was sorted by a reflex.
    """

    def __init__(self, inner: Any):
        self.inner = inner
        self.asked: set[str] = set()
        self.name = getattr(inner, "name", "watched")

    def classify(self, title: str, body: str, labels: tuple[str, ...]) -> Thought:
        self.asked.add(_key(title, body))
        return self.inner.classify(title, body, labels)

    def __getattr__(self, item: str) -> Any:
        return getattr(self.inner, item)


def _paths(home: Path) -> dict[str, Path]:
    return {"school": home / "practice", "answers": home / "practice" / "answers.json",
            "card": home / "practice" / "scorecard.json"}


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def _reflex_memory(home: Path) -> dict[str, Any]:
    """The learned-reflex cell's memory, as the Body's saved state holds it (empty before birth)."""
    snap = _read(life._paths(home)["state"] / "snapshot.json", {})
    cell = ((snap.get("cells") or {}).get("perception.reflex") or {}) if isinstance(snap, dict) else {}
    memory = cell.get("memory") if isinstance(cell, dict) else None
    return memory if isinstance(memory, dict) else {}


def _fired(before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    """The issues that a learned reflex itself sorted between two saved states."""
    n = int(after.get("compiled_hits", 0)) - int(before.get("compiled_hits", 0))
    log = after.get("compiled_log") or []
    if n <= 0 or not isinstance(log, list):
        return set()
    return {str(i) for i in log[-n:]}


def _unattributed(before: dict[str, Any], after: dict[str, Any]) -> int:
    """Learned sorts in a wake that the reflex's short record no longer holds (expected: 0)."""
    n = int(after.get("compiled_hits", 0)) - int(before.get("compiled_hits", 0))
    log = after.get("compiled_log") or []
    return max(0, n - (len(log) if isinstance(log, list) else 0))


def _ledger_labels(home: Path) -> dict[str, list[str]]:
    ledger = _read(life._paths(home)["state"] / "ledger.json", {"issues": {}})
    out: dict[str, list[str]] = {}
    for iid, rec in (ledger.get("issues") or {}).items():
        if isinstance(rec, dict):
            out[str(iid)] = [str(x) for x in rec.get("labels") or []]
    return out


def practice_wake(home: str | Path, *, brain: Any = None, token: str | None = None,
                  fetch: Fetch | None = None, ticks: int = 120, at: str | None = None,
                  host: str = "unknown", rule: Any = None) -> dict[str, Any]:
    """One practice wake: fetch sorted issues, let the practice Body sort them, mark its work."""
    home = Path(home)
    p = _paths(home)
    answers: dict[str, dict[str, Any]] = _read(p["answers"], {})
    card: dict[str, Any] = _read(p["card"], {"trial": TRIAL["name"], "wakes": []})
    if card.get("trial") != TRIAL["name"]:
        raise ValueError("this practice home belongs to another trial")
    if card.get("verdict"):
        return {"skipped": "trial over", "verdict": card["verdict"]}

    since = card.get("cursor") or TRIAL["created_from"]
    progress: dict[str, str] = {}
    try:
        fresh = fetch_sorted_issues(TRIAL["repo"], since, token, fetch=fetch,
                                    skip=(int(k) for k in answers), want=TRIAL["per_wake"],
                                    progress=progress, until=TRIAL.get("created_to"))
        if progress.get("last_created", "") > since:
            card["cursor"] = progress["last_created"]
        fetch_error = None
    except (OSError, ValueError) as exc:
        fresh, fetch_error = [], type(exc).__name__
    for issue in fresh:
        answers[str(issue["id"])] = {"answer": issue["answer"], "key": _key(issue["title"], issue["body"]),
                                     "title": issue["title"], "body": issue["body"]}
    # Only id, title and body reach the Body; the answer stays outside its senses.
    deposit(home, [{"id": i["id"], "title": i["title"], "body": i["body"]} for i in fresh])
    _write(p["answers"], answers)

    watched = WatchedBrain(brain if brain is not None else RuleBrain())
    reflex_before = _reflex_memory(home)
    record = life.wake(home, ticks=ticks, brain=watched, at=at, host=host)
    # The issues a learned reflex sorted in this wake, by issue: only these can be "learned".
    reflex_after = _reflex_memory(home)
    fired = _fired(reflex_before, reflex_after)
    unattributed = _unattributed(reflex_before, reflex_after)

    labels = _ledger_labels(home)
    scored = set(card.get("scored", []))
    # An issue can reach the brain in one wake and be sorted in a later one: remember who was asked.
    asked = watched.asked | set(card.get("asked_pending", []))
    rule = rule or RuleBrain()
    row = {"wake": len(card["wakes"]) + 1, "at": record.get("at"), "fetched": len(fresh),
           "n": 0, "correct": 0, "brain": 0, "brain_correct": 0, "learned": 0, "learned_correct": 0,
           "instinct": 0, "other": 0, "rule_correct": 0, "majority_correct": 0, "brain_calls": 0}
    if fetch_error:
        row["fetch_error"] = fetch_error
    if unattributed:
        # More learned sorts than the record holds: shown on the row rather than counted silently.
        row["learned_unattributed"] = unattributed
    for iid in sorted(answers, key=int):
        if iid in scored or not labels.get(iid):
            continue
        a = answers[iid]
        given = labels[iid][0]
        right = given == a["answer"]
        if a["key"] in asked:
            path = "brain"
        elif _static(a["title"], a["body"]) is not None:
            path = "instinct"
        elif iid in fired:
            path = "learned"
        else:
            # Sorted with no brain and no learned reflex: a quick keyword hint, or a hold when
            # the Body was short of energy. Neither is learning.
            path = "other"
        row["n"] += 1
        row["correct"] += int(right)
        row[path] += 1
        if path in ("brain", "learned"):
            row[f"{path}_correct"] += int(right)
        row["rule_correct"] += int(rule.classify(a["title"], a["body"], LABELS).label == a["answer"])
        row["majority_correct"] += int(TRIAL["majority_label"] == a["answer"])
        scored.add(iid)
    row["brain_calls"] = len(watched.asked)
    card["scored"] = sorted(scored, key=int)
    card["asked_pending"] = sorted({answers[i]["key"] for i in answers if i not in scored} & asked)
    if record.get("skipped") is None:
        card["wakes"].append(row)
    card["verdict"] = judge(card["wakes"], now=record.get("at"))
    if card["verdict"] is None:
        card.pop("verdict")
    _write(p["card"], card)
    return {"practice_wake": row, "summary": scorecard_summary(card), "life": {
        "wake": record.get("wake"), "skipped": record.get("skipped")}}


def _rate(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def _window(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tot = {k: sum(r.get(k, 0) for r in rows) for k in
           ("n", "correct", "learned", "learned_correct", "rule_correct", "majority_correct", "brain_calls")}
    return {"wakes": len(rows), "issues": tot["n"], "accuracy": _rate(tot["correct"], tot["n"]),
            "learned_share": _rate(tot["learned"], tot["n"]),
            "learned_accuracy": _rate(tot["learned_correct"], tot["learned"]),
            "rule_accuracy": _rate(tot["rule_correct"], tot["n"]),
            "majority_accuracy": _rate(tot["majority_correct"], tot["n"]),
            "brain_calls_per_issue": _rate(tot["brain_calls"], tot["n"])}


def judge(wakes: list[dict[str, Any]], *, now: str | None = None) -> dict[str, Any] | None:
    """The pre-registered verdict, or None while the trial is still running."""
    t = TRIAL
    scored = [w for w in wakes if w.get("n")]
    over = len(scored) >= t["scored_wakes"] or (now is not None and now >= t["deadline"])
    if not over:
        return None
    if len(scored) < t["min_scored_wakes"]:
        return {"result": "fail", "why": [f"only {len(scored)} scored practice wakes by the deadline"]}
    early, late = _window(scored[: t["window"]]), _window(scored[-t["window"]:])
    whole = _window(scored)
    learned_n = sum(w.get("learned", 0) for w in scored)
    checks = {
        "learned_share": (late["learned_share"] or 0) >= t["min_learned_share"],
        "learned_right": learned_n >= t["min_learned_issues"]
                         and (whole["learned_accuracy"] or 0) >= t["min_learned_accuracy"],
        "not_worse": (late["accuracy"] or 0) >= (early["accuracy"] or 0) - t["max_accuracy_drop"],
        "beats_baselines": (late["accuracy"] or 0) >= (late["rule_accuracy"] or 0)
                           and (late["accuracy"] or 0) >= (late["majority_accuracy"] or 0),
    }
    return {"result": "pass" if all(checks.values()) else "fail", "checks": checks,
            "early": early, "late": late, "whole": whole, "learned_issues": learned_n}


def scorecard_summary(card: dict[str, Any]) -> dict[str, Any]:
    scored = [w for w in card.get("wakes", []) if w.get("n")]
    return {"trial": card.get("trial"), "repo": TRIAL["repo"], "practice_wakes": len(card.get("wakes", [])),
            "scored_wakes": len(scored), "of": TRIAL["scored_wakes"], "deadline": TRIAL["deadline"],
            "so_far": _window(scored), "latest": _window(scored[-TRIAL["window"]:]),
            "verdict": card.get("verdict")}


def status(home: str | Path) -> dict[str, Any]:
    return scorecard_summary(_read(_paths(Path(home))["card"], {"trial": TRIAL["name"], "wakes": []}))


def practice_env(env: dict[str, str] | None = None) -> dict[str, str]:
    """The practice Body's brain may use free tools only: never the capped Claude key."""
    env = dict(os.environ if env is None else env)
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(name, None)
    return env


def make_practice_brain(home: str | Path, env: dict[str, str] | None = None,
                        factory: Callable[..., Any] | None = None) -> Any:
    from .living_brain import make_living_brain

    return (factory or make_living_brain)(home, practice_env(env))
