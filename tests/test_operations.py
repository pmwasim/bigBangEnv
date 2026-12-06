"""Tests for Phase 3 Safe Operations, Human Approval Queue (Trust.OWNER), Rollback & Postmortems."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bigbang.cli import main as cli_main
from bigbang.observatory import ObservatoryBackend
from bigbang.operations import (
    ALLOWED_ACTION_KINDS,
    OperationsQueue,
    ops_health_check,
    ops_journal_tail,
    validate_op_target,
    validate_unit_name,
)
from bigbang.signal import Trust


def test_allowlist_and_regex_injection_rejection() -> None:
    assert validate_unit_name("bigbang-observatory.service") == "bigbang-observatory.service"
    assert validate_unit_name("ollama") == "ollama"
    assert len(ALLOWED_ACTION_KINDS) == 6
    assert "worktree_commit" in ALLOWED_ACTION_KINDS

    for bad_unit in ("ssh.service", "bigbang-world.service;rm -rf /", "$(id)", "nginx", "../bad"):
        with pytest.raises(ValueError):
            validate_unit_name(bad_unit)
        with pytest.raises(ValueError):
            ops_journal_tail(unit=bad_unit)

    q = OperationsQueue()
    for bad_kind in ("shell_exec", "rm_rf", "bash", "arbitrary"):
        with pytest.raises(ValueError):
            q.propose("Bad op", bad_kind, "hub", "should fail")
    for bad_target in ("../etc/passwd", "hub;ls", "target && whoami", "ssh.service"):
        kind = "restart_service" if bad_target == "ssh.service" else "cleanup_issues"
        with pytest.raises(ValueError):
            validate_op_target(kind, bad_target)


def test_propose_trust_owner_gate_and_post_check_pass() -> None:
    q = OperationsQueue()
    prop = q.propose(
        "Clean stale world ripples",
        "cleanup_issues",
        "alpha-sector",
        "Keep zone orderly",
        trust=Trust.WORLD,
    )
    assert prop.status == "pending_approval"

    # Untrusted / non-owner roles cannot approve
    for low_trust in (Trust.WORLD, Trust.USER, Trust.OPERATOR):
        with pytest.raises(PermissionError):
            q.approve(prop.op_id, owner_trust=low_trust)
    assert q.proposals[prop.op_id].status == "pending_approval"

    # Trust.OWNER executes & verifies post-op health cleanly
    executed = []
    res = q.approve(
        prop.op_id,
        executor=lambda p: executed.append(p.op_id) or {"ok": True},
        health_checker=lambda p: {"healthy": True},
        owner_trust=Trust.OWNER,
    )
    assert res["ok"] is True
    assert res["status"] == "executed"
    assert executed == [prop.op_id]
    assert q.postmortems == []


def test_approve_failure_triggers_auto_rollback_and_postmortem() -> None:
    q = OperationsQueue()
    prop = q.propose(
        "Restart observatory cleanly",
        "restart_service",
        "bigbang-observatory.service",
        "Refresh worker",
        trust=Trust.WORLD,
    )
    rolled_back_calls = []

    res = q.approve(
        prop.op_id,
        executor=lambda p: {"ok": True},
        health_checker=lambda p: {"healthy": False, "reason": "service_unresponsive"},
        rollback_fn=lambda p, pre: rolled_back_calls.append((p.op_id, pre)) or {"ok": True},
        owner_trust=Trust.OWNER,
    )
    assert res["ok"] is False
    assert res["status"] == "rolled_back"
    assert len(rolled_back_calls) == 1
    assert len(q.postmortems) == 1
    pm = q.postmortems[0]
    assert pm["op_id"] == prop.op_id
    assert pm["rollback_ok"] is True
    assert "service_unresponsive" in pm["cause"]


def test_reject_and_diagnostics_and_cli_ops(tmp_path: Path, capsys) -> None:
    diag = ops_health_check()
    assert diag["ok"] is True and "host" in diag and "services" in diag
    tail = ops_journal_tail(unit="bigbang-observatory.service", lines=10)
    assert tail["unit"] == "bigbang-observatory.service"

    q = OperationsQueue()
    p = q.propose("Vacuum logs", "vacuum_logs", "bigbang-world.service", "Disk cleanup")
    rej = q.reject(p.op_id, reason="not needed")
    assert rej["status"] == "rejected"

    state_file = tmp_path / "ops_state.json"
    assert cli_main(["ops", "diagnose"]) == 0
    assert "host" in json.loads(capsys.readouterr().out)

    assert cli_main([
        "ops", "propose", "--state", str(state_file),
        "--title", "Recover weather", "--kind", "world_choreograph_recovery", "--target", "hub",
    ]) == 0
    proposed = json.loads(capsys.readouterr().out)
    op_id = proposed["op_id"]

    assert cli_main(["ops", "list", "--state", str(state_file)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed["queue"]["pending"] == 1

    assert cli_main(["ops", "reject", "--state", str(state_file), "--op-id", op_id, "--reason", "cli test"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "rejected"


def test_observatory_ops_pulses_and_universe_queue() -> None:
    backend = ObservatoryBackend(demo=True)

    d_res = backend.pulse(kind="ops_diagnose", zone="hub")
    assert d_res["ok"] is True and d_res["ops_diagnostic"]["ok"] is True

    p_res = backend.pulse(kind="ops_propose", zone="alpha-sector", spark="Recover storm harmony")
    assert p_res["ok"] is True
    op_id = p_res["ops_proposal"]["op_id"]
    assert p_res["ops_queue"]["pending"] == 1

    a_res = backend.pulse(kind="ops_approve", zone="alpha-sector", op_id=op_id)
    assert a_res["ok"] is True
    assert a_res["ops_result"]["status"] == "executed"
    assert a_res["ops_queue"]["executed"] == 1

    p2 = backend.pulse(kind="ops_propose", zone="beta-sector", spark="Cleanup stale entries")
    r_res = backend.pulse(kind="ops_reject", zone="beta-sector", op_id=p2["ops_proposal"]["op_id"], spark="deferred")
    assert r_res["ops_result"]["status"] == "rejected"

    uni = backend.get_universe()
    assert uni["world"]["ops_queue"]["executed"] == 1
    assert uni["world"]["ops_queue"]["rejected"] == 1
    assert uni["world"]["ops_diagnostic"]["ok"] is True
