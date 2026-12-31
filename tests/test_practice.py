"""Practice trial (ADR-0043): read-only, answers hidden, scored against baselines."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest

from bigbang import practice
from bigbang.body import FastSpineReflex


@pytest.fixture(autouse=True)
def _window(monkeypatch):
    # The synthetic issues below live in late 2026; give the current trial a window that holds them.
    monkeypatch.setitem(practice.TRIAL, "created_from", "2026-09-01T00:00:00Z")
    monkeypatch.setitem(practice.TRIAL, "created_to", "2026-12-31T23:59:59Z")


def _item(number, title, body, labels, created):
    return {"number": number, "title": title, "body": body, "created_at": created,
            "labels": [{"name": n} for n in labels]}


def fake_search(items):
    calls = []

    def fetch(url, headers):
        calls.append(url)
        assert url.startswith("https://api.github.com/search/issues?")
        q = parse_qs(urlparse(url).query)
        window = q["q"][0].split("created:")[1]
        since, until = window.split("..") if ".." in window else (window.lstrip(">="), "9999")
        page = int(q["page"][0])
        chosen = sorted((i for i in items if since <= i["created_at"] <= until), key=lambda i: i["created_at"])
        return {"items": chosen[(page - 1) * 100: page * 100]}

    fetch.calls = calls
    return fetch


def test_answer_needs_exactly_one_mapped_label():
    m = practice.TRIAL["label_map"]
    assert practice.answer_for(["Bug", "Regression"], m) == "bug"
    assert practice.answer_for(["Enhancement"], m) == "feature"
    assert practice.answer_for(["Bug", "Docs"], m) is None
    assert practice.answer_for(["Needs Triage"], m) is None


def test_fetch_is_read_only_oldest_first_and_skips_unsorted():
    items = [
        _item(3, "BUG: c", "", ["Bug"], "2026-09-03T00:00:00Z"),
        _item(1, "ENH: a", "", ["Enhancement"], "2026-09-01T00:00:00Z"),
        _item(2, "x", "", ["Needs Triage"], "2026-09-02T00:00:00Z"),
        {**_item(4, "pr", "", ["Bug"], "2026-09-04T00:00:00Z"), "pull_request": {}},
    ]
    fetch = fake_search(items)
    got = practice.fetch_sorted_issues("pandas-dev/pandas", "2026-09-01T00:00:00Z", fetch=fetch)
    assert [(i["id"], i["answer"]) for i in got] == [(1, "feature"), (3, "bug")]
    assert all("is%3Aclosed" in u and "sort=created" in u and "order=asc" in u for u in fetch.calls)


def test_static_tags_match_the_body():
    assert practice.STATIC_TAGS == FastSpineReflex.TAGS
    assert practice.STATIC_SPAM == FastSpineReflex.SPAM


def test_answers_stay_outside_the_bodys_senses(tmp_path):
    items = [_item(n, f"Read thing {n}", f"body {n}", ["Bug"], f"2026-09-{n:02d}T00:00:00Z")
             for n in range(1, 6)]
    out = practice.practice_wake(tmp_path, fetch=fake_search(items), ticks=40, at="2026-12-24T12:00:00Z")
    sensed = list((tmp_path / "senses" / "issues").glob("*.json"))
    assert len(sensed) == 5
    for f in sensed:
        assert set(json.loads(f.read_text())) == {"id", "title", "body"}
    row = out["practice_wake"]
    assert row["fetched"] == 5 and row["n"] == 5
    assert row["brain"] + row["learned"] + row["instinct"] == row["n"]
    # practice has its own journal: the real home is untouched
    assert (tmp_path / "life.json").exists()


def test_a_trial_learns_repeating_work_and_is_judged(tmp_path, monkeypatch):
    monkeypatch.setitem(practice.TRIAL, "scored_wakes", 8)
    monkeypatch.setitem(practice.TRIAL, "min_scored_wakes", 4)
    monkeypatch.setitem(practice.TRIAL, "window", 2)
    monkeypatch.setitem(practice.TRIAL, "min_learned_issues", 3)
    monkeypatch.setitem(practice.TRIAL, "per_wake", 6)
    kinds = [("Crash when saving", "Bug", "it crashes"), ("Add support for", "Enhancement", "please add"),
             ("Typo in documentation", "Docs", "fix the readme")]
    items, n = [], 0
    for day in range(1, 29):
        for t, lab, b in kinds * 2:
            n += 1
            items.append(_item(n, f"{t} item{n}", f"{b} case {n}", [lab], f"2026-09-{day:02d}T{n % 24:02d}:00:00Z"))
    fetch = fake_search(items)
    verdict = None
    for w in range(8):
        out = practice.practice_wake(tmp_path, fetch=fetch, ticks=60, at=f"2026-12-{10 + w}T00:00:00Z")
        verdict = out["summary"]["verdict"]
    assert verdict is not None and verdict["result"] in ("pass", "fail")
    assert set(verdict["checks"]) == {"learned_share", "learned_right", "not_worse", "beats_baselines"}
    card = json.loads((tmp_path / "practice" / "scorecard.json").read_text())
    assert sum(w["learned"] for w in card["wakes"]) > 0, card["wakes"]
    # a finished trial does not wake again
    assert practice.practice_wake(tmp_path, fetch=fetch)["skipped"] == "trial over"


def test_long_bodies_are_credited_to_the_brain_and_baselines_see_all_of_it(tmp_path):
    tail = "x" * 3000 + " it crashes with a traceback"
    items = [_item(n, f"Thing number {n} odd", f"{tail} {n}", ["Bug"], f"2026-09-{n:02d}T00:00:00Z")
             for n in range(1, 4)]
    row = practice.practice_wake(tmp_path, fetch=fake_search(items), ticks=40)["practice_wake"]
    assert row["n"] == 3 and row["brain"] == 3 and row["learned"] == 0
    assert row["rule_correct"] == 3  # the keyword sits past character 2,000


def test_an_issue_asked_in_one_wake_and_sorted_later_counts_as_brain(tmp_path):
    items = [_item(1, "Some odd title", "body", ["Bug"], "2026-09-01T00:00:00Z")]
    key = practice._key("Some odd title", "body")
    (tmp_path / "practice").mkdir()
    (tmp_path / "practice" / "scorecard.json").write_text(json.dumps(
        {"trial": practice.TRIAL["name"], "wakes": [], "asked_pending": [key]}))

    class Silent:
        name = "rule"
        cost = 5.0

        def classify(self, title, body, labels):
            return practice.RuleBrain().classify(title, body, labels)

    out = practice.practice_wake(tmp_path, fetch=fake_search(items), ticks=40, brain=Silent())
    assert out["practice_wake"]["brain"] == 1


def test_a_long_stretch_of_unsorted_issues_does_not_stall_the_search(tmp_path):
    items = [_item(n, f"t{n}", "", ["Needs Triage"], f"2026-09-01T{n // 60:02d}:{n % 60:02d}:00Z")
             for n in range(1, 351)]
    items += [_item(1000 + n, f"Real bug {n}", "", ["Bug"], f"2026-09-02T00:{n:02d}:00Z") for n in range(3)]
    fetch = fake_search(items)
    first = practice.practice_wake(tmp_path, fetch=fetch, ticks=20)["practice_wake"]
    second = practice.practice_wake(tmp_path, fetch=fetch, ticks=20)["practice_wake"]
    assert first["fetched"] == 0 and second["fetched"] == 3


def test_trial_two_keeps_trial_ones_pass_mark_and_an_older_pool():
    one, two = practice.TRIALS["practice-1"], practice.TRIALS["practice-2"]
    for k in ("scored_wakes", "min_scored_wakes", "window", "min_learned_share", "min_learned_accuracy",
              "min_learned_issues", "max_accuracy_drop", "majority_label", "per_wake", "label_map", "repo"):
        assert one[k] == two[k], k
    # its pool ends before trial 1's began, so nothing trial 1 scored can come back
    # (read from the source: the autouse fixture widens the live dict for the synthetic issues)
    import inspect
    src = inspect.getsource(practice)
    assert '"created_from": "2025-01-01T00:00:00Z",\n    "created_to": "2026-08-31T23:59:59Z"' in src
    assert "2026-08-31T23:59:59Z" < one["created_from"]
    assert one["created_from"] == "2026-09-01T00:00:00Z" and one["deadline"] == "2027-01-14T00:00:00Z"


def test_the_pool_has_an_end_date():
    items = [_item(1, "In window", "", ["Bug"], "2026-10-01T00:00:00Z"),
             _item(2, "Too late", "", ["Bug"], "2027-02-01T00:00:00Z")]
    fetch = fake_search(items)
    got = practice.fetch_sorted_issues("pandas-dev/pandas", "2026-09-01T00:00:00Z", fetch=fetch,
                                       until="2026-12-31T23:59:59Z")
    assert [i["id"] for i in got] == [1]
    assert "2026-12-31T23%3A59%3A59Z" in fetch.calls[0] or "2026-12-31T23:59:59Z" in fetch.calls[0]


def test_only_the_issues_a_learned_reflex_sorted_count_as_learned():
    before = {"compiled_hits": 3, "compiled_log": [4, 9, 11]}
    after = {"compiled_hits": 5, "compiled_log": [4, 9, 11, 20, 23]}
    # the two new hits are issues 20 and 23, not the older issue 11 with the same title
    assert practice._fired(before, after) == {"20", "23"}
    assert practice._fired(after, after) == set()
    assert practice._fired({}, {}) == set()


def test_more_hits_than_the_record_holds_are_reported_not_hidden():
    before = {"compiled_hits": 0, "compiled_log": []}
    after = {"compiled_hits": 5, "compiled_log": [7, 8, 9]}
    assert practice._fired(before, after) == {"7", "8", "9"}
    assert practice._unattributed(before, after) == 2
    assert practice._unattributed(before, {"compiled_hits": 3, "compiled_log": [7, 8, 9]}) == 0


def test_practice_brain_never_gets_the_claude_key():
    seen = {}

    def factory(home, env):
        seen.update(env)
        return object()

    practice.make_practice_brain("/tmp/x", {"ANTHROPIC_API_KEY": "k", "CLOUDFLARE_API_TOKEN": "t"}, factory)
    assert "ANTHROPIC_API_KEY" not in seen and seen["CLOUDFLARE_API_TOKEN"] == "t"
