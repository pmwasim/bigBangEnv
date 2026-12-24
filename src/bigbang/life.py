"""Life across wakes: the heartbeat that gives a Body continuity between sessions.

A True Agent (the Level 6 Body) must live longer than one process. Its host may be a
short-lived machine (a GitHub run, a Claude cloud session) that is reclaimed after a few
minutes. So the Body lives in *wakes*: each wake restores the organism from its home
directory, lets it live a burst of ticks, saves it and goes back to sleep. Between wakes
the home directory is the organism's Matter; any host that holds it can wake it.

Home directory layout::

    organism/          the Runner state directory (snapshot, ledger, trace, HALT)
    senses/issues/     issue files the organism will perceive on its next wake
    commands.txt       owner commands (OWNER trust; protect it)
    life.json          the life journal: identity, birth and one record per wake
    HALT               kill switch for the whole life: no wake runs while it exists

The journal is measured, not narrated: each wake records brain calls, reflex hits,
energy and issues handled, so "wakes up leaner" can be checked across days.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .runtime import Runner, StateDir

JOURNAL = "life.json"
MAX_WAKES_KEPT = 500


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _paths(home: Path) -> dict[str, Path]:
    return {
        "state": home / "organism",
        "issues": home / "senses" / "issues",
        "commands": home / "commands.txt",
        "journal": home / JOURNAL,
        "halt": home / "HALT",
    }


# Journals written before counting 2 measured each new generation's first wake as if the
# Body's counters had restarted. They do not: a generation is the same Body (same soul)
# after rebirth, and its counters carry on. Those journals are repaired when read.
COUNTING = 2


def read_journal(home: str | Path) -> dict[str, Any]:
    f = Path(home) / JOURNAL
    if not f.exists():
        return {"identity": None, "born_at": None, "wakes": [], "counting": COUNTING}
    return _repair(json.loads(f.read_text(encoding="utf-8")))


def _same_body(prev: dict[str, Any] | None, now: dict[str, Any]) -> bool:
    """True when two wakes' vitals come from one living Body, whatever its generation.

    Rebirth (a new generation) keeps the Body's memory and its counters; only a new
    birth, with a new soul, starts them from zero.
    """
    if not prev or prev.get("identity") != now.get("identity"):
        return False
    a, b = prev.get("soul_id"), now.get("soul_id")
    return a == b if (a and b) else prev.get("generation") == now.get("generation")


def _this_wake(prev_v: dict[str, Any] | None, vitals: dict[str, Any]) -> dict[str, Any]:
    """What one wake did: the growth of the Body's counters since the wake before."""
    same = _same_body(prev_v, vitals)

    def delta(key: str) -> float:
        now = vitals.get(key, 0) or 0
        before = (prev_v.get(key, 0) or 0) if same else 0
        return round(now - before, 4) if now >= before else now

    handled = delta("issues_labelled") + delta("issues_closed")
    brain_calls = delta("brain_calls")
    return {
        "issues_handled": handled,
        "issues_read": delta("issues_seen"),
        "issues_sorted": delta("issues_labelled"),
        "brain_calls": brain_calls,
        "reflex_hits": delta("reflex_hits"),
        "work_energy": delta("work_energy"),
        "brain_calls_per_issue": round(brain_calls / handled, 4) if handled else None,
        "energy_per_issue": round(delta("work_energy") / handled, 4) if handled else None,
    }


def _repair(journal: dict[str, Any]) -> dict[str, Any]:
    """Recount an older journal's wakes from their vitals (see COUNTING)."""
    if journal.get("counting") == COUNTING:
        return journal
    prev_v = None
    for w in journal.get("wakes", []):
        if "vitals" not in w:
            continue
        w["this_wake"] = _this_wake(prev_v, w["vitals"])
        prev_v = w["vitals"]
    lived = [w for w in journal.get("wakes", []) if "vitals" in w]
    wakes = journal.get("wakes", [])
    untrimmed = not wakes or wakes[0].get("wake") == 1
    # Old totals hold the double count, so rebuild them while every wake is still kept. A
    # journal already trimmed keeps its totals: the wakes they came from are gone.
    if untrimmed or "totals" not in journal:
        journal["totals"] = _totals_from(lived)
    # The baseline is the first working day, which rebirths never changed; keep it.
    if not journal.get("baseline"):
        journal["baseline"] = leaner_by_day(lived)["first_working_day"]
    journal["counting"] = COUNTING
    return journal


def _vitals(rep: dict[str, Any]) -> dict[str, Any]:
    cortex = rep.get("cortex") or {}
    lifecycle = rep.get("lifecycle") or {}
    soul = rep.get("soul") or {}
    return {
        "tick": int(rep.get("tick", 0)),
        "identity": rep.get("identity"),
        "soul_id": soul.get("soul_id"),
        "generation": lifecycle.get("generation"),
        "stage": lifecycle.get("stage"),
        "age_ticks": lifecycle.get("age_ticks"),
        "operating_mode": rep.get("operating_mode"),
        "brain_calls": int(cortex.get("thoughts", 0)),
        "brain_outages": int(cortex.get("outages", 0)),
        "reflex_hits": int(rep.get("reflex_hits", 0)) + int(rep.get("compiled_reflex_hits", 0)),
        "issues_seen": int(rep.get("issues_seen", 0)),
        "issues_labelled": int(rep.get("issues_labelled", 0)),
        "issues_closed": int(rep.get("issues_closed", 0)),
        "work_energy": float(rep.get("work_energy", 0.0)),
        "homeostasis": rep.get("homeostasis") or {},
        "halted": bool(rep.get("halted", False)),
    }


def wake(
    home: str | Path,
    *,
    ticks: int = 60,
    role: str = "general",
    brain: Any = None,
    at: str | None = None,
    host: str = "unknown",
) -> dict[str, Any]:
    """Wake the organism living in ``home``, let it live ``ticks`` ticks, save it, and journal the wake.

    The first wake is the organism's birth. Later wakes resume the same organism.
    ``at`` and ``host`` are only written to the journal; the kernel never sees wall-clock time.
    """
    if ticks < 1:
        raise ValueError("a wake needs at least one tick")
    home = Path(home)
    p = _paths(home)
    p["issues"].mkdir(parents=True, exist_ok=True)
    journal = read_journal(home)
    when = at or _utc_now()

    if p["halt"].exists():
        record = {"wake": len(journal["wakes"]) + 1, "at": when, "host": host, "skipped": "HALT",
                  "reason": p["halt"].read_text(encoding="utf-8").strip() or "HALT file"}
        journal["wakes"].append(record)
        _write_journal(home, journal)
        return record

    resume = (p["state"] / "snapshot.json").exists()
    runner = Runner(
        p["state"],
        config=None if resume else {"organism": "body", "role": role},
        issues_dir=p["issues"],
        commands_file=p["commands"] if p["commands"].exists() else None,
        resume=resume,
        brain=brain,
    )
    tick_before = int(runner.kernel.tick)
    rep = runner.run(ticks)
    vitals = _vitals(rep)

    prev = next((w for w in reversed(journal["wakes"]) if "vitals" in w), None)
    this_wake = _this_wake(prev["vitals"] if prev else None, vitals)
    record = {
        "wake": len(journal["wakes"]) + 1,
        "at": when,
        "host": host,
        "born": not resume,
        "ticks": int(runner.kernel.tick) - tick_before,
        "vitals": vitals,
        "this_wake": this_wake,
    }
    totals = journal.get("totals") or _totals_from(
        [w for w in journal["wakes"] if "vitals" in w])
    journal["totals"] = {
        "issues_read": totals["issues_read"] + int(this_wake["issues_read"]),
        "issues_sorted": totals["issues_sorted"] + int(this_wake["issues_sorted"]),
        "issues_handled": totals["issues_handled"] + int(this_wake["issues_handled"]),
    }
    journal["counting"] = COUNTING
    if not resume:
        journal["identity"] = vitals["identity"]
        journal["soul_id"] = vitals["soul_id"]
        journal["born_at"] = when
    journal["wakes"].append(record)
    _write_journal(home, journal)
    return record


def _write_journal(home: Path, journal: dict[str, Any]) -> None:
    # Fix the first working day before old wakes are trimmed, so "leaner" keeps its baseline.
    first = leaner_by_day([w for w in journal["wakes"] if "vitals" in w],
                          baseline=journal.get("baseline"))["first_working_day"]
    if first is not None:
        journal["baseline"] = first
    journal["wakes"] = journal["wakes"][-MAX_WAKES_KEPT:]
    StateDir(home).write_json(JOURNAL, journal)


def summary(home: str | Path) -> dict[str, Any]:
    """A short reading of the life so far: how long it has lived and whether it is getting leaner."""
    journal = read_journal(home)
    lived = [w for w in journal["wakes"] if "vitals" in w]
    per_issue = [w["this_wake"]["brain_calls_per_issue"] for w in lived
                 if w["this_wake"].get("brain_calls_per_issue") is not None]
    last = lived[-1]["vitals"] if lived else {}
    # Lifetime totals live in the journal header, so trimming old wakes never shrinks them.
    totals = journal.get("totals") or _totals_from(lived)
    return {
        "identity": journal.get("identity"),
        "soul_id": journal.get("soul_id"),
        "born_at": journal.get("born_at"),
        "wakes": len(journal["wakes"]),
        "wakes_lived": len(lived),
        "age_ticks": last.get("age_ticks"),
        "generation": last.get("generation"),
        "stage": last.get("stage"),
        "operating_mode": last.get("operating_mode"),
        "issues_handled": totals["issues_handled"],
        # What really happened, for the life page: issues it read from GitHub, and how many it
        # sorted (labelled) in its own notes. It never writes to GitHub.
        "issues_read": totals["issues_read"],
        "issues_sorted": totals["issues_sorted"],
        "brain_calls_per_issue_first": per_issue[0] if per_issue else None,
        "brain_calls_per_issue_last": per_issue[-1] if per_issue else None,
        **leaner_by_day(lived, baseline=journal.get("baseline")),
    }


def _totals_from(lived: list[dict[str, Any]]) -> dict[str, int]:
    """Lifetime totals rebuilt from the wakes still kept (for journals written before totals existed)."""
    return {
        "issues_read": _lifetime(lived, "issues_seen"),
        "issues_sorted": _lifetime(lived, "issues_labelled"),
        "issues_handled": int(sum(w["this_wake"].get("issues_handled", 0) for w in lived)),
    }


def _lifetime(lived: list[dict[str, Any]], key: str) -> int:
    """Sum a per-Body counter over a whole life (a counter restarts only with a newly born Body)."""
    total, prev = 0, None
    for w in lived:
        v = w["vitals"]
        now = int(v.get(key, 0) or 0)
        before = int(prev.get(key, 0) or 0) if _same_body(prev, v) else 0
        total += now - before if now >= before else now
        prev = v
    return total


def leaner_by_day(lived: list[dict[str, Any]], *, baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    """Group wakes by UTC day and answer the True Agent's question: does it wake leaner?

    A day's cost is brain calls and work energy per issue handled that day. The
    Body is *leaner* when the latest day with work costs less per issue than the
    first one did (fewer brain calls, or equal calls and less energy); ``None``
    until there are two days with work to compare. ``baseline`` is the first
    working day as kept in the journal header, so trimming old wakes never
    moves the point of comparison.
    """
    days: dict[str, dict[str, float]] = {}
    prev_v: dict[str, Any] | None = None
    for w in lived:
        day = str(w.get("at") or "")[:10] or "unknown"
        acc = days.setdefault(day, {"wakes": 0, "issues": 0, "sorted": 0, "brain_calls": 0, "work_energy": 0.0})
        tw = w["this_wake"]
        acc["wakes"] += 1
        acc["issues"] += tw.get("issues_handled", 0)
        if "issues_sorted" in tw:
            acc["sorted"] += tw["issues_sorted"]
        else:  # a wake recorded before this count existed: take it from the vitals' labels
            v = w.get("vitals") or {}
            acc["sorted"] += _lifetime([{"vitals": prev_v}, {"vitals": v}], "issues_labelled") - _lifetime(
                [{"vitals": prev_v}], "issues_labelled") if prev_v else int(v.get("issues_labelled", 0) or 0)
        prev_v = w.get("vitals")
        acc["brain_calls"] += tw.get("brain_calls", 0)
        acc["work_energy"] = round(acc["work_energy"] + tw.get("work_energy", 0.0), 4)
    rows = []
    for day in sorted(days):
        acc = days[day]
        n = acc["issues"]
        rows.append({
            "day": day,
            "wakes": acc["wakes"],
            "issues": n,
            "issues_sorted": acc["sorted"],
            "brain_calls_per_issue": round(acc["brain_calls"] / n, 4) if n else None,
            "energy_per_issue": round(acc["work_energy"] / n, 4) if n else None,
        })
    worked = [r for r in rows if r["issues"]]
    if baseline and baseline.get("issues") and (not worked or baseline["day"] < worked[0]["day"]):
        worked = [baseline] + worked
    leaner = None
    if len(worked) >= 2:
        first, last = worked[0], worked[-1]
        key_first = (first["brain_calls_per_issue"], first["energy_per_issue"])
        key_last = (last["brain_calls_per_issue"], last["energy_per_issue"])
        leaner = key_last < key_first
    return {"days": rows[-14:], "leaner": leaner, "first_working_day": worked[0] if worked else None}


__all__ = ["JOURNAL", "leaner_by_day", "read_journal", "summary", "wake"]
