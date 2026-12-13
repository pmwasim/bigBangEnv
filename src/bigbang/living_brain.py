"""The living brain: the thinking ladder a Body uses between wakes, and its dreams.

Order, cheapest first (the Metabolic Efficiency drive):

1. **Dream answers** - questions a deeper thinker answered between wakes (free; stored matter).
2. **Cloudflare Workers AI** - free daily allowance, when ``CLOUDFLARE_ACCOUNT_ID`` and
   ``CLOUDFLARE_API_TOKEN`` are set.
3. **Local model** - the free CPU model, when its file is present on this host.
4. **Claude (Console)** - capped paid brain, when ``ANTHROPIC_API_KEY`` is set. Cheapest model
   (Haiku), a per-month call cap, and once the account reports its spend limit the brain sleeps
   until the next month instead of asking again.
5. **Reflex rules** - always there; never fails.

Every answer from a paid or remote brain is cached, so the same question is paid for once.
A question nothing could settle (the rules say ``needs-human``) becomes a **dream**: it is
written to ``dreams/pending.jsonl`` and a deeper thinker (a Claude session, or the owner)
answers it with ``bigbang dreams answer``. The next wake reads the answer as a memory.
Dream text is untrusted WORLD input: it is only ever classified, never obeyed.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Mapping

from .brains import (
    MAX_BODY_CHARS,
    BrainBudgetExhausted,
    BrainUnavailable,
    BudgetGuard,
    CachedBrain,
    CascadeBrain,
    ClaudeBrain,
    LocalBrain,
    RemoteBrain,
    RuleBrain,
    Thought,
)

NEEDS_HUMAN = "needs-human"
DEFAULT_WORKERS_AI_MODEL = "@cf/zai-org/glm-4.7-flash"
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
DEFAULT_CLAUDE_MAX_CALLS_PER_MONTH = 300


def dream_key(title: str, body: str, labels: tuple[str, ...]) -> str:
    blob = json.dumps([title, body[:MAX_BODY_CHARS], sorted(labels)], ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


class DreamingBrain:
    """Wraps a brain ladder with dream memory (answers first) and dream writing (unsettled questions)."""

    name = "dreaming"

    def __init__(self, inner: Any, home: str | Path, *, max_pending: int = 200):
        self.inner = inner
        self.dir = Path(home) / "dreams"
        self.answers_path = self.dir / "answers.jsonl"
        self.pending_path = self.dir / "pending.jsonl"
        self.max_pending = max_pending
        self.answers = {r["key"]: r for r in _read_jsonl(self.answers_path)}
        self.recalled = 0
        self.dreamt = 0

    def _dream(self, key: str, title: str, body: str, labels: tuple[str, ...], why: str) -> None:
        pending = _read_jsonl(self.pending_path)
        if any(r["key"] == key for r in pending) or len(pending) >= self.max_pending:
            return
        pending.append({"key": key, "title": title[:300], "body": body[:MAX_BODY_CHARS],
                        "labels": list(labels), "why": why[:200]})
        _write_jsonl(self.pending_path, pending)
        self.dreamt += 1

    def classify(self, title: str, body: str, labels: tuple[str, ...]) -> Thought:
        key = dream_key(title, body, labels)
        remembered = self.answers.get(key)
        if remembered and remembered.get("label") in labels:
            self.recalled += 1
            return Thought(remembered["label"], str(remembered.get("summary", ""))[:200], 0.5)
        try:
            thought = self.inner.classify(title, body, labels)
        except BrainUnavailable as exc:
            self._dream(key, title, body, labels, f"unavailable: {exc}")
            raise
        if thought.label == NEEDS_HUMAN:
            self._dream(key, title, body, labels, "no brain could settle it")
        return thought


def pending_dreams(home: str | Path) -> list[dict[str, Any]]:
    return _read_jsonl(Path(home) / "dreams" / "pending.jsonl")


def answer_dream(home: str | Path, key: str, label: str, summary: str = "") -> dict[str, Any]:
    """Record a deeper thinker's answer to one pending dream; the next wake remembers it."""
    d = Path(home) / "dreams"
    pending = _read_jsonl(d / "pending.jsonl")
    match = next((r for r in pending if r["key"] == key), None)
    if match is None:
        raise KeyError(f"no pending dream {key!r}")
    if label not in match["labels"]:
        raise ValueError(f"label {label!r} is not one of {match['labels']}")
    entry = {"key": key, "label": label, "summary": summary[:200]}
    answers = [r for r in _read_jsonl(d / "answers.jsonl") if r["key"] != key] + [entry]
    _write_jsonl(d / "answers.jsonl", answers)
    _write_jsonl(d / "pending.jsonl", [r for r in pending if r["key"] != key])
    return entry


def import_dream_answers(home: str | Path, source: str | Path) -> dict[str, int]:
    """Apply a file of answers (one JSON object per line) to the dreams still pending.

    Lines for dreams that are not pending, or that name a label the dream does not
    allow, are skipped; an answer can only settle a question the Body really asked.
    """
    imported = skipped = 0
    path = Path(source)
    lines = path.read_text().splitlines() if path.exists() else []
    for line in lines:
        try:
            row = json.loads(line)
            answer_dream(home, str(row["key"]), str(row["label"]), str(row.get("summary", "")))
            imported += 1
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
            skipped += 1
    return {"imported": imported, "skipped": skipped}


class MonthlySleep:
    """A paid brain that goes to sleep for the rest of the month once its budget is reported spent."""

    def __init__(self, inner: Any, state_file: str | Path, *, month: Callable[[], str] | None = None):
        self.inner = inner
        self.state_file = Path(state_file)
        self.month = month or (lambda: time.strftime("%Y-%m", time.gmtime()))
        self.name = f"monthly:{getattr(inner, 'name', 'brain')}"

    def classify(self, title: str, body: str, labels: tuple[str, ...]) -> Thought:
        now = self.month()
        state = json.loads(self.state_file.read_text()) if self.state_file.exists() else {}
        if state.get("asleep_month") == now:
            raise BrainBudgetExhausted(f"asleep until next month ({now} budget spent)")
        try:
            return self.inner.classify(title, body, labels)
        except BrainBudgetExhausted:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps({"asleep_month": now}))
            raise


def make_living_brain(
    home: str | Path,
    env: Mapping[str, str] | None = None,
    *,
    claude_client: Any = None,
    remote_factory: Callable[..., Any] | None = None,
    month: Callable[[], str] | None = None,
) -> DreamingBrain:
    """Build the ladder from what this host has. Secrets come only from the environment."""
    env = os.environ if env is None else env
    home = Path(home)
    cache = home / "answers.jsonl"
    month_fn = month or (lambda: time.strftime("%Y-%m", time.gmtime()))
    ladder: list[Any] = []

    account, token = env.get("CLOUDFLARE_ACCOUNT_ID", "").strip(), env.get("CLOUDFLARE_API_TOKEN", "").strip()
    if account and token:
        make_remote = remote_factory or RemoteBrain
        workers = make_remote(
            f"https://api.cloudflare.com/client/v4/accounts/{account}/ai",
            model=env.get("BIGBANG_WORKERS_AI_MODEL", DEFAULT_WORKERS_AI_MODEL),
            timeout=30.0,
            api_key=token,
            classify_max_tokens=int(env.get("BIGBANG_WORKERS_AI_MAX_TOKENS", 1024)),
        )
        ladder.append(CachedBrain(workers, cache))

    try:
        ladder.append(CachedBrain(LocalBrain(), cache))
    except BrainUnavailable:
        pass  # no local model on this host

    if env.get("ANTHROPIC_API_KEY", "").strip() or claude_client is not None:
        try:
            claude = ClaudeBrain(
                env.get("BIGBANG_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
                effort="low", max_tokens=1024, client=claude_client,
            )
        except Exception:  # noqa: BLE001 - no SDK installed: the ladder just gets shorter
            claude = None
        if claude is not None:
            max_calls = int(env.get("BIGBANG_CLAUDE_MAX_CALLS", DEFAULT_CLAUDE_MAX_CALLS_PER_MONTH))
            guarded = BudgetGuard(claude, home / "budget" / f"claude-{month_fn()}.json", max_calls=max_calls)
            ladder.append(CachedBrain(MonthlySleep(guarded, home / "budget" / "claude-sleep.json", month=month_fn),
                                      cache))

    ladder.append(RuleBrain())
    return DreamingBrain(CascadeBrain(ladder), home)


PROBE_TITLE = "App crashes with a traceback when I click save"
PROBE_BODY = "Steps: open a file, edit it, click save. Traceback: KeyError 'name'."
PROBE_LABELS = ("bug", "feature", "question", "docs", "spam", NEEDS_HUMAN)


def _safe_error(exc: BaseException) -> str:
    """Name what went wrong without echoing anything that could carry a key or an account id."""
    if isinstance(exc, BrainBudgetExhausted):
        return "spend limit reached"
    root = exc.__cause__ or exc  # brains wrap the provider's error; its type and status say the most
    status = getattr(root, "status_code", None) or getattr(getattr(root, "response", None), "status_code", None)
    text = str(exc).lower()
    if status is None:
        for code in ("401", "403", "404", "429", "500", "502", "503"):
            if code in text:
                status = code
                break
    if "budget exhausted" in text:
        return "monthly call cap reached"
    if root is exc and isinstance(exc, BrainUnavailable) and not status:
        # Raised by our own code (not wrapping a provider error): its wording is ours and safe.
        return str(exc)[:120]
    return f"{type(root).__name__}" + (f" (HTTP {status})" if status else "")


def check_brains(
    home: str | Path,
    env: Mapping[str, str] | None = None,
    *,
    claude_client: Any = None,
    remote_factory: Callable[..., Any] | None = None,
    month: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Ask every configured brain one small question, bypassing the answer cache.

    Reports which answered and, for those that did not, a short safe reason. The
    paid brain goes through its monthly cap and spend-limit sleep like any call,
    so a check costs at most one cheapest-model request.
    """
    env = os.environ if env is None else env
    month_fn = month or (lambda: time.strftime("%Y-%m", time.gmtime()))
    living = make_living_brain(home, env, claude_client=claude_client, remote_factory=remote_factory, month=month)
    rungs = []
    for rung in living.inner.brains:
        target = rung.inner if isinstance(rung, CachedBrain) and rung.inner is not None else rung
        if isinstance(target, RuleBrain):
            continue
        name = getattr(target, "name", "brain")
        try:
            thought = target.classify(PROBE_TITLE, PROBE_BODY, PROBE_LABELS)
            rungs.append({"brain": name, "answered": True, "label": thought.label})
        except Exception as exc:  # noqa: BLE001 - a check reports, it never raises
            rungs.append({"brain": name, "answered": False, "reason": _safe_error(exc)})
    configured = {
        "cloudflare": bool(env.get("CLOUDFLARE_ACCOUNT_ID", "").strip() and env.get("CLOUDFLARE_API_TOKEN", "").strip()),
        "claude": bool(env.get("ANTHROPIC_API_KEY", "").strip()) or claude_client is not None,
    }
    present = {"cloudflare": any(r["brain"].startswith("remote:") for r in rungs),
               "claude": any("claude" in r["brain"] for r in rungs)}
    for which, on in configured.items():
        if on and not present[which]:
            rungs.append({"brain": which, "answered": False, "reason": "configured but not available on this host"})
    ledger = Path(home) / "budget" / f"claude-{month_fn()}.json"
    calls = json.loads(ledger.read_text()).get("calls", 0) if ledger.exists() else 0
    sleep_file = Path(home) / "budget" / "claude-sleep.json"
    asleep = sleep_file.exists() and json.loads(sleep_file.read_text()).get("asleep_month") == month_fn()
    return {
        "configured": configured,
        "brains": rungs,
        "claude_cap": {
            "calls_this_month": calls,
            "max_calls_per_month": int(env.get("BIGBANG_CLAUDE_MAX_CALLS", DEFAULT_CLAUDE_MAX_CALLS_PER_MONTH)),
            "asleep_for_the_month": asleep,
        },
        "rules_always_answer": True,
    }


__all__ = [
    "DreamingBrain",
    "check_brains",
    "MonthlySleep",
    "answer_dream",
    "dream_key",
    "make_living_brain",
    "pending_dreams",
]
