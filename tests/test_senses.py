import json

import pytest

from bigbang.cli import main
from bigbang.living_brain import DreamingBrain, import_dream_answers, pending_dreams
from bigbang.life import wake
from bigbang.senses import deposit, github_issues, sense_github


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
    assert sense_github(tmp_path, "o/r", fetch=fake) == {"repo": "o/r", "open_issues": 2, "new": 2}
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
