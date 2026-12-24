"""A rebirth is the same Body: its work is counted once, not again in every generation."""

import json

from bigbang.life import COUNTING, read_journal, summary, wake


def _v(gen, labelled, calls, energy, soul="soul:a"):
    return {"identity": "body-general", "soul_id": soul, "generation": gen, "issues_seen": labelled,
            "issues_labelled": labelled, "issues_closed": 0, "brain_calls": calls, "reflex_hits": 0,
            "work_energy": energy}


def _old_journal(tmp_path, vitals):
    wakes = []
    for i, (day, v) in enumerate(vitals, 1):
        # the old count: a new generation's first wake counted the Body's whole history again
        wakes.append({"wake": i, "at": f"{day}T00:00:00Z", "vitals": v,
                      "this_wake": {"issues_handled": v["issues_labelled"], "issues_sorted": v["issues_labelled"],
                                    "brain_calls": v["brain_calls"], "work_energy": v["work_energy"],
                                    "brain_calls_per_issue": 1.0, "energy_per_issue": 4.638}})
    journal = {"identity": "body-general", "soul_id": "soul:a", "wakes": wakes,
               "totals": {"issues_read": 6, "issues_sorted": 6, "issues_handled": 6}}
    (tmp_path / "life.json").write_text(json.dumps(journal), encoding="utf-8")


def test_an_old_journal_is_recounted_so_rebirths_do_not_repeat_work(tmp_path):
    _old_journal(tmp_path, [
        ("2026-12-13", _v(1, 2, 2, 9.276)),
        ("2026-12-16", _v(2, 2, 2, 9.276)),  # reborn; nothing new happened
        ("2026-12-18", _v(3, 2, 2, 9.276)),
    ])
    journal = read_journal(tmp_path)
    assert journal["counting"] == COUNTING
    assert [w["this_wake"]["issues_sorted"] for w in journal["wakes"]] == [2, 0, 0]
    assert journal["totals"] == {"issues_read": 2, "issues_sorted": 2, "issues_handled": 2}
    s = summary(tmp_path)
    assert s["issues_sorted"] == 2 and s["leaner"] is None  # one working day: nothing to compare yet


def test_a_trimmed_journal_keeps_its_totals_and_baseline(tmp_path):
    _old_journal(tmp_path, [("2026-12-13", _v(1, 2, 2, 9.276)), ("2026-12-16", _v(2, 2, 2, 9.276))])
    j = json.loads((tmp_path / "life.json").read_text(encoding="utf-8"))
    for w in j["wakes"]:
        w["wake"] += 600  # older wakes were trimmed away
    j["baseline"] = {"day": "2026-11-01", "issues": 9, "brain_calls_per_issue": 1.0, "energy_per_issue": 5.0}
    (tmp_path / "life.json").write_text(json.dumps(j), encoding="utf-8")
    repaired = read_journal(tmp_path)
    assert repaired["totals"]["issues_sorted"] == 6 and repaired["baseline"]["day"] == "2026-11-01"


def test_a_new_soul_starts_its_count_from_zero(tmp_path):
    _old_journal(tmp_path, [
        ("2026-12-13", _v(1, 2, 2, 9.0)),
        ("2026-12-14", _v(1, 1, 1, 4.0, soul="soul:b")),  # a new birth: counters restart
    ])
    journal = read_journal(tmp_path)
    assert [w["this_wake"]["issues_sorted"] for w in journal["wakes"]] == [2, 1]


def test_live_wakes_keep_the_new_count(tmp_path):
    wake(tmp_path, ticks=5, at="2026-12-24T00:00:00Z")
    wake(tmp_path, ticks=5, at="2026-12-24T06:00:00Z")
    journal = json.loads((tmp_path / "life.json").read_text(encoding="utf-8"))
    assert journal["counting"] == COUNTING and len(journal["wakes"]) == 2
