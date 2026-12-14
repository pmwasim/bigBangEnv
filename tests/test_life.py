"""Life across wakes: one organism, many short-lived hosts."""

import json

from bigbang import life
from bigbang.cli import main


def _issue(home, n, title, body):
    d = home / "senses" / "issues"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{n:04d}.json").write_text(json.dumps({"id": n, "title": title, "body": body}))


def test_first_wake_is_birth_and_later_wakes_resume_the_same_organism(tmp_path):
    home = tmp_path / "home"
    _issue(home, 1, "App crashes on start", "traceback error")
    first = life.wake(home, ticks=30, role="sentinel", at="2026-12-13T00:00:00Z", host="test")
    assert first["born"] is True
    assert first["this_wake"]["issues_handled"] == 1

    _issue(home, 2, "Please add dark mode", "feature request")
    second = life.wake(home, ticks=30, at="2026-12-13T06:00:00Z", host="another-host")
    assert second["born"] is False
    assert second["vitals"]["identity"] == first["vitals"]["identity"]
    assert second["vitals"]["soul_id"] == first["vitals"]["soul_id"]
    assert second["vitals"]["age_ticks"] > first["vitals"]["age_ticks"]
    assert second["vitals"]["tick"] == 60
    assert second["this_wake"]["issues_handled"] == 1  # only the new issue, not a recount

    s = life.summary(home)
    assert s["wakes_lived"] == 2
    assert s["issues_handled"] == 2
    assert s["issues_read"] == 2  # what the page shows: read from GitHub
    assert s["issues_sorted"] == 2  # and sorted in its own notes only
    assert s["born_at"] == "2026-12-13T00:00:00Z"


def test_lifetime_counts_survive_a_rebirth():
    v = lambda ident, gen, seen: {"vitals": {"identity": ident, "generation": gen, "issues_seen": seen}}
    lived = [v("a", 1, 3), v("a", 1, 5), v("b", 1, 2), v("b", 1, 2)]
    assert life._lifetime(lived, "issues_seen") == 7  # 3 + 2 more, then a new Body counts 2 again


def test_lifetime_totals_survive_trimming_old_wakes(tmp_path, monkeypatch):
    monkeypatch.setattr(life, "MAX_WAKES_KEPT", 2)
    home = tmp_path / "home"
    for n, at in enumerate(("2026-12-13T00:00:00Z", "2026-12-13T06:00:00Z", "2026-12-13T12:00:00Z"), start=1):
        _issue(home, n, f"Crash number {n}", "traceback error")
        life.wake(home, ticks=30, at=at, host="test")
    s = life.summary(home)
    assert s["wakes"] == 2  # only two wakes are kept ...
    assert s["issues_read"] == 3 and s["issues_sorted"] == 3  # ... but the life's totals remain
    assert s["days"][-1]["issues_sorted"] == 2  # the day row counts labels only, from kept wakes


def test_wakes_are_deterministic_across_homes(tmp_path):
    reports = []
    for name in ("a", "b"):
        home = tmp_path / name
        _issue(home, 1, "Error in parser", "exception raised")
        life.wake(home, ticks=20, at="t0")
        reports.append(life.wake(home, ticks=20, at="t1")["vitals"])
    assert reports[0] == reports[1]


def test_old_wakes_count_only_labels_as_sorted():
    old = lambda at, lab, clo: {"at": at, "vitals": {"identity": "a", "generation": 1, "issues_labelled": lab,
                                                     "issues_closed": clo},
                                "this_wake": {"issues_handled": 2, "brain_calls": 0, "work_energy": 0.0}}
    days = life.leaner_by_day([old("2026-12-13T00:00Z", 1, 1), old("2026-12-13T06:00Z", 2, 2)])["days"]
    assert days[0]["issues"] == 4 and days[0]["issues_sorted"] == 2  # closings are not sorting


def test_halt_file_stops_every_wake(tmp_path):
    home = tmp_path / "home"
    life.wake(home, ticks=5, at="t0")
    (home / "HALT").write_text("owner said stop")
    rec = life.wake(home, ticks=5, at="t1")
    assert rec["skipped"] == "HALT"
    assert rec["reason"] == "owner said stop"
    assert life.summary(home)["wakes_lived"] == 1


def test_cli_life_wake_and_status(tmp_path, capsys):
    home = tmp_path / "home"
    assert main(["life", "wake", "--home", str(home), "--ticks", "10", "--host", "ci"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["born"] is True and out["host"] == "ci"
    assert main(["life", "status", "--home", str(home)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["wakes_lived"] == 1


def _wake_record(at, issues, calls, energy):
    return {"at": at, "vitals": {}, "this_wake": {"issues_handled": issues, "brain_calls": calls,
                                                  "work_energy": energy}}


def test_leaner_by_day_compares_the_first_and_latest_working_days():
    lived = [
        _wake_record("2026-12-13T00:17:00Z", 10, 8, 100.0),
        _wake_record("2026-12-13T06:17:00Z", 10, 6, 90.0),   # day 1: 14 calls / 20 issues
        _wake_record("2026-12-14T00:17:00Z", 0, 0, 0.0),     # quiet wake, still counted
        _wake_record("2026-12-14T06:17:00Z", 20, 4, 150.0),  # day 2: 4 calls / 20 issues
    ]
    out = life.leaner_by_day(lived)
    assert [d["day"] for d in out["days"]] == ["2026-12-13", "2026-12-14"]
    assert out["days"][0]["brain_calls_per_issue"] == 0.7
    assert out["days"][1]["wakes"] == 2 and out["days"][1]["brain_calls_per_issue"] == 0.2
    assert out["leaner"] is True


def test_leaner_is_unknown_until_two_days_of_work():
    out = life.leaner_by_day([_wake_record("2026-12-13T00:17:00Z", 3, 3, 9.0)])
    assert out["leaner"] is None
    assert life.leaner_by_day([])["days"] == []


def test_the_first_working_day_survives_journal_trimming():
    first_day = {"day": "2026-12-13", "wakes": 4, "issues": 20, "brain_calls_per_issue": 0.7,
                 "energy_per_issue": 9.5}
    later = [_wake_record("2027-04-20T00:17:00Z", 10, 9, 100.0)]  # costs more than day one
    assert life.leaner_by_day(later)["leaner"] is None             # without the baseline: no comparison
    out = life.leaner_by_day(later, baseline=first_day)
    assert out["first_working_day"]["day"] == "2026-12-13"
    assert out["leaner"] is False
