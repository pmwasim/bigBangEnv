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
    assert s["born_at"] == "2026-12-13T00:00:00Z"


def test_wakes_are_deterministic_across_homes(tmp_path):
    reports = []
    for name in ("a", "b"):
        home = tmp_path / name
        _issue(home, 1, "Error in parser", "exception raised")
        life.wake(home, ticks=20, at="t0")
        reports.append(life.wake(home, ticks=20, at="t1")["vitals"])
    assert reports[0] == reports[1]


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
