"""Safe Operations: allowlisted read-only diagnostics, Trust.OWNER approval queue, health checks, rollback & postmortems."""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .apps.sensors import collect_host_snapshot
from .signal import Trust

_UNIT_RE = re.compile(r"^(bigbang-[a-z0-9-]+|ollama)(\.service)?$")
_TARGET_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,80}$")

ALLOWED_ACTION_KINDS: tuple[str, ...] = (
    "cleanup_issues",
    "restart_service",
    "vacuum_logs",
    "adjust_container_mem",
    "world_choreograph_recovery",
    "worktree_commit",
)

DEFAULT_DIAG_SERVICES: tuple[str, ...] = (
    "bigbang-world.service",
    "bigbang-observatory.service",
    "ollama.service",
)


def validate_unit_name(unit: str) -> str:
    cleaned = str(unit).strip()
    if not _UNIT_RE.fullmatch(cleaned):
        raise ValueError(f"Service unit {unit!r} does not match strict allowlist.")
    return cleaned


def validate_op_target(action_kind: str, target: str) -> str:
    cleaned_kind = str(action_kind).strip()
    if cleaned_kind not in ALLOWED_ACTION_KINDS:
        raise ValueError(f"Action kind {action_kind!r} is not allowlisted.")
    cleaned_target = str(target).strip()
    if not cleaned_target or ".." in cleaned_target or not _TARGET_RE.fullmatch(cleaned_target):
        raise ValueError(f"Operation target {target!r} failed safety validation.")
    if cleaned_kind == "restart_service":
        validate_unit_name(cleaned_target)
    return cleaned_target


def ops_health_check(
    *,
    services: tuple[str, ...] = DEFAULT_DIAG_SERVICES,
    path: str | Path = "/",
) -> dict[str, Any]:
    """Read-only eyes diagnostic inspecting host metrics and allowlisted systemd services."""
    snap = collect_host_snapshot(path)
    svc_status: dict[str, str] = {}
    systemd_available = True
    for raw_unit in services:
        unit = validate_unit_name(raw_unit)
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", unit],
                shell=False,
                capture_output=True,
                text=True,
                timeout=3,
            )
            svc_status[unit] = (proc.stdout or proc.stderr).strip() or ("active" if proc.returncode == 0 else "inactive")
        except FileNotFoundError:
            systemd_available = False
            svc_status[unit] = "unavailable (non-systemd)"
        except subprocess.TimeoutExpired:
            svc_status[unit] = "timeout"

    disk_pct = float(snap.get("disk_used_pct", 0.0))
    disk_ok = disk_pct < 99.5
    load_ok = float(snap.get("load_ratio", 0.0)) < 4.0
    return {
        "ok": True,
        "healthy": bool(disk_ok and load_ok),
        "disk_warning": disk_pct >= 90.0,
        "host": snap.get("host"),
        "cpu_count": snap.get("cpu_count"),
        "load_1m": snap.get("load_1m"),
        "load_ratio": snap.get("load_ratio"),
        "disk_used_pct": snap.get("disk_used_pct"),
        "mem_used_pct": snap.get("mem_used_pct"),
        "uptime_s": snap.get("uptime_s"),
        "systemd_available": systemd_available,
        "services": svc_status,
        "checked_at": round(time.time(), 3),
    }


def ops_journal_tail(unit: str = "bigbang-observatory.service", *, lines: int = 20) -> dict[str, Any]:
    """Read-only eyes diagnostic tailing bounded logs from an allowlisted unit."""
    safe_unit = validate_unit_name(unit)
    n_lines = max(1, min(100, int(lines)))
    try:
        proc = subprocess.run(
            ["journalctl", "-u", safe_unit, "-n", str(n_lines), "--no-pager"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=4,
        )
        out_lines = [ln for ln in proc.stdout.splitlines() if ln.strip()][-n_lines:]
        return {
            "ok": proc.returncode == 0,
            "unit": safe_unit,
            "systemd_available": True,
            "lines": out_lines,
        }
    except FileNotFoundError:
        return {
            "ok": True,
            "unit": safe_unit,
            "systemd_available": False,
            "lines": [],
            "note": "journalctl unavailable on host",
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "unit": safe_unit,
            "systemd_available": True,
            "lines": [],
            "note": "journalctl timeout",
        }


@dataclass
class OpsProposal:
    """Owner-gated operational change proposal."""

    op_id: str
    title: str
    action_kind: str
    target: str
    rationale: str
    risk: float = 0.35
    trust: int = int(Trust.WORLD)
    status: str = "pending_approval"
    created_at: float = field(default_factory=lambda: round(time.time(), 3))
    decided_at: float | None = None
    outcome: dict[str, Any] | None = None
    post_check: dict[str, Any] | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_id": self.op_id,
            "title": self.title,
            "action_kind": self.action_kind,
            "target": self.target,
            "rationale": self.rationale,
            "risk": round(float(self.risk), 3),
            "trust": Trust(self.trust).name if self.trust in tuple(t.value for t in Trust) else str(self.trust),
            "status": self.status,
            "created_at": self.created_at,
            "decided_at": self.decided_at,
            "outcome": self.outcome,
            "post_check": self.post_check,
            "payload": dict(self.payload),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OpsProposal:
        raw_trust = data.get("trust", "WORLD")
        if isinstance(raw_trust, str) and raw_trust in Trust.__members__:
            trust_val = int(Trust[raw_trust])
        else:
            trust_val = int(raw_trust)
        return cls(
            op_id=str(data["op_id"]),
            title=str(data["title"]),
            action_kind=str(data["action_kind"]),
            target=str(data["target"]),
            rationale=str(data.get("rationale", "")),
            risk=float(data.get("risk", 0.35)),
            trust=trust_val,
            status=str(data.get("status", "pending_approval")),
            created_at=float(data.get("created_at", 0.0)),
            decided_at=float(data["decided_at"]) if data.get("decided_at") is not None else None,
            outcome=data.get("outcome"),
            post_check=data.get("post_check"),
            payload=dict(data.get("payload") or {}),
        )


class OperationsQueue:
    """Thread-safe approval queue enforcing Trust.OWNER gate, post-checks, auto-rollback & postmortems."""

    def __init__(self, *, state_path: str | Path | None = None) -> None:
        self._lock = threading.RLock()
        self.state_path = Path(state_path) if state_path else None
        self.proposals: dict[str, OpsProposal] = {}
        self.order: list[str] = []
        self.postmortems: list[dict[str, Any]] = []
        self._seq = 0
        if self.state_path and self.state_path.exists():
            self._load()

    def _load(self) -> None:
        assert self.state_path is not None
        data = json.loads(self.state_path.read_text(encoding="utf-8"))
        self._seq = int(data.get("seq", 0))
        self.postmortems = list(data.get("postmortems", []))[-32:]
        for item in data.get("proposals", []):
            p = OpsProposal.from_dict(item)
            self.proposals[p.op_id] = p
            self.order.append(p.op_id)

    def _save(self) -> None:
        if not self.state_path:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "seq": self._seq,
            "proposals": [self.proposals[oid].to_dict() for oid in self.order if oid in self.proposals],
            "postmortems": list(self.postmortems[-32:]),
        }
        self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def propose(
        self,
        title: str,
        action_kind: str,
        target: str,
        rationale: str,
        *,
        risk: float = 0.35,
        trust: Trust = Trust.WORLD,
        payload: dict[str, Any] | None = None,
    ) -> OpsProposal:
        """Queue an allowlisted operational proposal; never executes without explicit Trust.OWNER approval."""
        safe_target = validate_op_target(action_kind, target)
        with self._lock:
            self._seq += 1
            op_id = f"op-{self._seq}"
            prop = OpsProposal(
                op_id=op_id,
                title=str(title).strip()[:160] or f"{action_kind} on {safe_target}",
                action_kind=str(action_kind).strip(),
                target=safe_target,
                rationale=str(rationale).strip()[:280],
                risk=max(0.0, min(1.0, float(risk))),
                trust=int(trust),
                status="pending_approval",
                payload=dict(payload or {}),
            )
            self.proposals[op_id] = prop
            self.order.append(op_id)
            self._save()
            return prop

    def approve(
        self,
        op_id: str,
        *,
        executor: Callable[[OpsProposal], Any] | None = None,
        health_checker: Callable[[OpsProposal], bool | dict[str, Any]] | None = None,
        rollback_fn: Callable[[OpsProposal, Any], Any] | None = None,
        owner_trust: Trust = Trust.OWNER,
    ) -> dict[str, Any]:
        """Approve & execute an operation only with Trust.OWNER, verifying health and auto-rolling back on failure."""
        if int(owner_trust) < int(Trust.OWNER):
            raise PermissionError("Trust.OWNER authority is required to approve operations.")

        with self._lock:
            if op_id not in self.proposals:
                raise KeyError(f"Unknown operation id {op_id!r}.")
            prop = self.proposals[op_id]
            if prop.status != "pending_approval":
                raise ValueError(f"Operation {op_id} is already {prop.status}.")

            pre_state = collect_host_snapshot("/")
            exec_ok = True
            exec_result: Any = {"note": "no-op verified"}
            exec_error: str | None = None

            if executor is not None:
                try:
                    exec_result = executor(prop)
                    if isinstance(exec_result, dict) and exec_result.get("ok") is False:
                        exec_ok = False
                        exec_error = str(exec_result.get("error") or exec_result.get("reason") or "executor_failed")
                except Exception as exc:  # noqa: BLE001
                    exec_ok = False
                    exec_error = f"{type(exc).__name__}: {exc}"

            post_ok = False
            post_detail: dict[str, Any] = {}
            if exec_ok:
                if health_checker is not None:
                    raw_chk = health_checker(prop)
                    if isinstance(raw_chk, dict):
                        post_ok = bool(raw_chk.get("healthy", raw_chk.get("passed", raw_chk.get("ok", False))))
                        post_detail = dict(raw_chk)
                    else:
                        post_ok = bool(raw_chk)
                        post_detail = {"healthy": post_ok}
                else:
                    diag = ops_health_check()
                    post_ok = bool(diag.get("healthy", True))
                    post_detail = diag

            prop.decided_at = round(time.time(), 3)
            prop.outcome = exec_result if isinstance(exec_result, dict) else {"result": str(exec_result)}
            prop.post_check = post_detail

            if not exec_ok or not post_ok:
                cause = exec_error or str(post_detail.get("reason") or "post_op_health_check_failed")
                rollback_ok = True
                if rollback_fn is not None:
                    try:
                        rb_out = rollback_fn(prop, pre_state)
                        if isinstance(rb_out, dict) and rb_out.get("ok") is False:
                            rollback_ok = False
                    except Exception:  # noqa: BLE001
                        rollback_ok = False
                prop.status = "rolled_back"
                pm = {
                    "id": f"pm-{len(self.postmortems) + 1}-{op_id}",
                    "op_id": op_id,
                    "action_kind": prop.action_kind,
                    "target": prop.target,
                    "cause": cause,
                    "rollback_ok": rollback_ok,
                    "lessons": f"Auto-rolled back `{prop.action_kind}` on `{prop.target}` after failure: {cause}.",
                    "timestamp": prop.decided_at,
                }
                self.postmortems.append(pm)
                if len(self.postmortems) > 32:
                    del self.postmortems[:-32]
                self._save()
                return {
                    "ok": False,
                    "status": "rolled_back",
                    "proposal": prop.to_dict(),
                    "postmortem": pm,
                    "pre_state": pre_state,
                    "post_check": post_detail,
                }

            prop.status = "executed"
            self._save()
            return {
                "ok": True,
                "status": "executed",
                "proposal": prop.to_dict(),
                "pre_state": pre_state,
                "post_check": post_detail,
            }

    def reject(self, op_id: str, reason: str = "") -> dict[str, Any]:
        """Reject a pending proposal without executing."""
        with self._lock:
            if op_id not in self.proposals:
                raise KeyError(f"Unknown operation id {op_id!r}.")
            prop = self.proposals[op_id]
            if prop.status != "pending_approval":
                raise ValueError(f"Operation {op_id} is already {prop.status}.")
            prop.status = "rejected"
            prop.decided_at = round(time.time(), 3)
            prop.outcome = {"rejected_reason": str(reason).strip()[:200] or "declined by owner"}
            self._save()
            return {"ok": True, "status": "rejected", "proposal": prop.to_dict()}

    def summary(self) -> dict[str, Any]:
        with self._lock:
            items = [self.proposals[oid].to_dict() for oid in reversed(self.order) if oid in self.proposals]
            counts = {"pending": 0, "executed": 0, "rolled_back": 0, "rejected": 0}
            for item in items:
                st = item["status"]
                if st == "pending_approval":
                    counts["pending"] += 1
                elif st in counts:
                    counts[st] += 1
            return {
                **counts,
                "total": len(items),
                "items": items[:20],
            }


__all__ = [
    "ALLOWED_ACTION_KINDS",
    "DEFAULT_DIAG_SERVICES",
    "OpsProposal",
    "OperationsQueue",
    "ops_health_check",
    "ops_journal_tail",
    "validate_op_target",
    "validate_unit_name",
]
