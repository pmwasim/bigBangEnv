import json

import pytest

from bigbang.cli import main
from bigbang.living_brain import DreamingBrain, import_dream_answers, pending_dreams
from bigbang.life import wake
from bigbang.senses import SYMPTOM_BASE, deposit, github_failed_runs, github_issues, sense_github


def _page(numbers, *, prs=()):
    items = [{"number": n, "title": f"Issue {n}", "body": "b" * 9000} for n in numbers]
    items += [{"number": n, "title": f"PR {n}", "pull_request": {}} for n in prs]
    return items


class _FakeGitHub:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        page = int(url.rsplit("page=", 1)[1])
        return self.pages[page - 1] if page <= len(self.pages) else []


def test_github_sight_skips_pull_requests_and_trims_bodies():
    fake = _FakeGitHub([_page([3, 1], prs=[2])])
    issues = github_issues("owner/repo", "t0ken", fetch=fake)
    assert [i["id"] for i in issues] == [1, 3]
    assert len(issues[0]["body"]) == 8000
    url, headers = fake.calls[0]
    assert url.startswith("https://api.github.com/repos/owner/repo/issues?state=open")
    assert headers["Authorization"] == "Bearer t0ken"


def test_github_sight_reads_every_full_page():
    fake = _FakeGitHub([_page(range(1, 101)), _page([101])])
    assert len(github_issues("o/r", fetch=fake)) == 101
    assert len(fake.calls) == 2


def test_bad_repo_name_is_refused():
    with pytest.raises(ValueError):
        github_issues("not-a-repo", fetch=_FakeGitHub([]))


def test_deposit_only_writes_what_is_new(tmp_path):
    issues = [{"id": 7, "title": "a", "body": ""}, {"id": 2, "title": "b", "body": ""}]
    assert deposit(tmp_path, issues) == 2
    assert deposit(tmp_path, issues + [{"id": 9, "title": "c", "body": ""}]) == 1
    names = sorted(p.name for p in (tmp_path / "senses" / "issues").iterdir())
    assert names == ["0000002.json", "0000007.json", "0000009.json"]


def test_sensed_issues_reach_the_body_on_its_next_wake(tmp_path):
    fake = _FakeGitHub([[{"number": 1, "title": "Crash on start", "body": "Traceback: boom"},
                         {"number": 2, "title": "Add dark mode", "body": "please"}]])
    assert sense_github(tmp_path, "o/r", fetch=fake) == {"repo": "o/r", "open_issues": 2, "new": 2,
                                                    "failed_runs": 0}
    record = wake(tmp_path, ticks=40, at="2026-12-13T00:00:00Z")
    assert record["this_wake"]["issues_handled"] == 2


def test_senses_cli_reports_a_failed_look(tmp_path, monkeypatch, capsys):
    import bigbang.senses as senses

    def _offline(url, headers):
        raise OSError("network unreachable")

    monkeypatch.setattr(senses, "_http_json", _offline)
    assert main(["senses", "github", "--home", str(tmp_path), "--repo", "o/r"]) == 1
    assert "could not look" in capsys.readouterr().err


def test_dream_answers_import_from_a_file(tmp_path, monkeypatch):
    class _Unsure:
        name = "unsure"

        def classify(self, title, body, labels):
            from bigbang.brains import Thought
            return Thought("needs-human", "unsure", 1.0)

    DreamingBrain(_Unsure(), tmp_path).classify("Odd thing", "hmm", ("bug", "docs", "needs-human"))
    key = pending_dreams(tmp_path)[0]["key"]
    answers = tmp_path / "answers-in.jsonl"
    answers.write_text("\n".join([
        json.dumps({"key": key, "label": "docs", "summary": "a docs gap"}),
        json.dumps({"key": "unknown", "label": "bug"}),
        "not json",
        json.dumps({"key": key, "label": "bug"}),  # already answered: no longer pending
    ]))
    assert import_dream_answers(tmp_path, answers) == {"imported": 1, "skipped": 3}
    assert pending_dreams(tmp_path) == []
    assert main(["dreams", "import", "--home", str(tmp_path), "--file", str(answers)]) == 0


def test_failed_builds_are_felt_as_symptoms(tmp_path):
    runs = {"workflow_runs": [
        {"id": 49113893807, "name": "ci", "workflow_id": 1, "head_branch": "main", "head_sha": "abcdef123",
         "run_number": 77, "conclusion": "failure", "head_commit": {"message": "Break things\n\nlong body"}},
        {"id": "not-a-number"},
    ]}

    def fetch(url, headers):
        if "/actions/runs" in url:
            assert "status=completed" in url
            return runs
        return []

    symptoms = github_failed_runs("o/r", fetch=fetch)
    assert len(symptoms) == 1
    s = symptoms[0]
    assert SYMPTOM_BASE <= s["id"] < 2**31
    assert s["title"] == "Build failed: ci on main"
    assert "abcdef1" in s["body"] and "Break things" in s["body"] and "long body" not in s["body"]
    seen = sense_github(tmp_path, "o/r", fetch=fetch)
    assert seen["failed_runs"] == 1 and seen["new"] == 1
    assert sense_github(tmp_path, "o/r", fetch=fetch)["new"] == 0  # felt once


def test_pain_heals_when_a_later_run_passes_or_the_branch_is_gone():
    def run(i, wf, branch, conclusion):
        return {"id": i, "name": f"wf{wf}", "workflow_id": wf, "head_branch": branch,
                "head_sha": "abc1234", "run_number": i, "conclusion": conclusion}

    runs = {"workflow_runs": [  # newest first, as the API returns them
        run(9, 1, "main", "success"),       # main's ci fixed ...
        run(8, 1, "main", "failure"),       # ... so this older failure has healed
        run(7, 2, "main", "failure"),       # wf2 on main is failing now: real pain
        run(6, 1, "old-branch", "failure"), # its branch was deleted: healed
        run(5, 1, "dev", "cancelled"),      # neither hurts nor heals ...
        run(4, 1, "dev", "failure"),        # ... so dev's real failure still hurts
    ]}

    def fetch(url, headers):
        if "/actions/runs" in url:
            return runs
        if "/branches" in url:
            return [{"name": "main"}, {"name": "dev"}]
        return []

    symptoms = github_failed_runs("o/r", fetch=fetch)
    assert sorted(s["title"] for s in symptoms) == ["Build failed: wf1 on dev", "Build failed: wf2 on main"]


def test_pain_looks_back_past_a_full_page_of_heartbeat_runs():
    beats = [{"id": 1000 + i, "name": "heartbeat", "workflow_id": 9, "head_branch": "main",
              "conclusion": "success"} for i in range(100)]
    ci = {"id": 5, "name": "ci", "workflow_id": 1, "head_branch": "main", "conclusion": "failure",
          "head_sha": "abc1234", "run_number": 5}
    branch_pages = {1: [{"name": f"b{i}"} for i in range(99)] + [{"name": "main"}], 2: [{"name": "late"}]}

    def fetch(url, headers):
        page = int(url.rsplit("page=", 1)[1])
        if "/actions/runs" in url:
            return {"workflow_runs": beats if page == 1 else [ci] if page == 2 else []}
        if "/branches" in url:
            return branch_pages.get(page, [])
        return []

    assert [s["title"] for s in github_failed_runs("o/r", fetch=fetch)] == ["Build failed: ci on main"]


def test_a_numb_build_sense_does_not_blind_the_body(tmp_path):
    def fetch(url, headers):
        if "/actions/runs" in url:
            raise OSError("403 forbidden")
        return [{"number": 4, "title": "Real issue", "body": ""}]

    seen = sense_github(tmp_path, "o/r", fetch=fetch)
    assert seen["new"] == 1 and "failed_runs_error" in seen


def test_newest_issues_are_read_first():
    calls = []

    def fetch(url, headers):
        calls.append(url)
        return []

    github_issues("o/r", fetch=fetch)
    assert "direction=desc" in calls[0]
