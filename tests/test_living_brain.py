"""The living brain ladder: free brains first, a capped paid brain that sleeps, and dreams."""

import json

import pytest

from bigbang.brains import BrainBudgetExhausted, BrainUnavailable, ClaudeBrain, Thought
from bigbang.cli import main
from bigbang.living_brain import (
    DreamingBrain,
    MonthlySleep,
    answer_dream,
    make_living_brain,
    pending_dreams,
)

LABELS = ("bug", "feature", "question", "docs", "spam", "needs-human")


@pytest.fixture(autouse=True)
def _no_local_model(monkeypatch):
    """Keep the ladder independent of whether this machine has the CPU model downloaded."""

    def _absent(*a, **k):
        raise BrainUnavailable("no local model in tests")

    monkeypatch.setattr("bigbang.living_brain.LocalBrain", _absent)


class _Fixed:
    def __init__(self, label="bug", name="fixed"):
        self.label, self.name, self.calls = label, name, 0

    def classify(self, title, body, labels):
        self.calls += 1
        return Thought(self.label, "fixed answer", 1.0)


class _Down:
    name = "down"

    def __init__(self, exc=BrainUnavailable("offline")):
        self.exc, self.calls = exc, 0

    def classify(self, title, body, labels):
        self.calls += 1
        raise self.exc


def test_unsettled_question_becomes_a_dream_and_its_answer_is_remembered(tmp_path):
    brain = DreamingBrain(_Fixed("needs-human"), tmp_path)
    t = brain.classify("Strange flicker in the dashboard", "sometimes", LABELS)
    assert t.label == "needs-human"
    pending = pending_dreams(tmp_path)
    assert len(pending) == 1 and pending[0]["title"] == "Strange flicker in the dashboard"
    # the same question again does not dream twice
    brain.classify("Strange flicker in the dashboard", "sometimes", LABELS)
    assert len(pending_dreams(tmp_path)) == 1

    answer_dream(tmp_path, pending[0]["key"], "bug", "a rendering defect")
    assert pending_dreams(tmp_path) == []
    inner = _Fixed("needs-human")
    woken = DreamingBrain(inner, tmp_path)  # a later wake
    t2 = woken.classify("Strange flicker in the dashboard", "sometimes", LABELS)
    assert t2.label == "bug" and inner.calls == 0


def test_dream_answer_must_be_an_allowed_label(tmp_path):
    DreamingBrain(_Fixed("needs-human"), tmp_path).classify("x", "y", LABELS)
    key = pending_dreams(tmp_path)[0]["key"]
    with pytest.raises(ValueError):
        answer_dream(tmp_path, key, "delete-the-repo")


def test_paid_brain_sleeps_for_the_month_after_its_cap(tmp_path):
    inner = _Down(BrainBudgetExhausted("billing limit reached"))
    sleeper = MonthlySleep(inner, tmp_path / "sleep.json", month=lambda: "2026-12")
    with pytest.raises(BrainBudgetExhausted):
        sleeper.classify("a", "b", LABELS)
    with pytest.raises(BrainBudgetExhausted):
        sleeper.classify("a", "b", LABELS)
    assert inner.calls == 1  # it stopped asking
    # a new month wakes it again
    fresh = MonthlySleep(_Fixed("docs"), tmp_path / "sleep.json", month=lambda: "2027-01")
    assert fresh.classify("a", "b", LABELS).label == "docs"


class _BillingError(Exception):
    status_code = 402
    type = "billing_error"


class _FakeMessages:
    def __init__(self, exc=None):
        self.exc, self.kwargs = exc, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if self.exc:
            raise self.exc
        raise AssertionError("not used")


class _FakeClient:
    def __init__(self, exc=None):
        self.messages = _FakeMessages(exc)


def test_haiku_uses_a_plain_low_effort_request_and_billing_errors_mean_budget_spent():
    client = _FakeClient(_BillingError("spend limit"))
    brain = ClaudeBrain("claude-haiku-5-5", effort="low", max_tokens=1024, client=client)
    with pytest.raises(BrainBudgetExhausted):
        brain.classify("t", "b", LABELS)
    kw = client.messages.kwargs
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["output_config"] == {"effort": "low"}
    assert "fallbacks" not in kw and "betas" not in kw


def test_ladder_prefers_free_workers_ai_and_falls_back_to_rules(tmp_path):
    made = {}

    def remote_factory(url, **kw):
        made.update(url=url, **kw)
        return _Fixed("feature", name="remote:workers-ai")

    env = {"CLOUDFLARE_ACCOUNT_ID": "acct123", "CLOUDFLARE_API_TOKEN": "tok"}
    brain = make_living_brain(tmp_path, env, remote_factory=remote_factory)
    assert brain.classify("Please add dark mode", "", LABELS).label == "feature"
    assert made["url"] == "https://api.cloudflare.com/client/v4/accounts/acct123/ai"
    assert made["api_key"] == "tok"

    # no secrets at all: only reflex rules (and dreams)
    bare = make_living_brain(tmp_path / "bare", {})
    assert bare.classify("App crashes", "traceback", LABELS).label == "bug"


def test_spent_claude_budget_falls_through_to_rules_without_failing(tmp_path):
    client = _FakeClient(_BillingError("spend limit"))
    brain = make_living_brain(tmp_path, {}, claude_client=client, month=lambda: "2026-12")
    t = brain.classify("Typo in README", "docs", LABELS)
    assert t.label == "docs"  # the rules answered
    assert json.loads((tmp_path / "budget" / "claude-sleep.json").read_text()) == {"asleep_month": "2026-12"}


def test_cli_dreams_list_and_answer(tmp_path, capsys):
    DreamingBrain(_Fixed("needs-human"), tmp_path).classify("Odd thing", "hmm", LABELS)
    assert main(["dreams", "list", "--home", str(tmp_path)]) == 0
    key = json.loads(capsys.readouterr().out)["pending"][0]["key"]
    assert main(["dreams", "answer", "--home", str(tmp_path), "--key", key, "--label", "question"]) == 0
    capsys.readouterr()
    assert pending_dreams(tmp_path) == []
