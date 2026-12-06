"""Lightweight zero-dependency OpenTelemetry-style Span Tracer for AgentCell, Tools, and Brains."""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class SpanRecord:
    """Single bounded execution span with timing, parent link, status, and attributes."""

    span_id: str
    trace_id: str
    parent_id: str | None
    name: str
    kind: str
    started_at: float
    duration_ms: float = 0.0
    status: str = "ok"
    error: str | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "span_id": self.span_id,
            "trace_id": self.trace_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "kind": self.kind,
            "started_at": self.started_at,
            "duration_ms": round(float(self.duration_ms), 2),
            "status": self.status,
            "error": self.error,
            "attrs": dict(self.attrs),
        }


class SpanRecorder:
    """Thread-safe bounded ring buffer recording parent/child spans across the sanctuary."""

    def __init__(self, *, max_spans: int = 120) -> None:
        self._lock = threading.RLock()
        self.max_spans = max(10, int(max_spans))
        self._spans: list[SpanRecord] = []

    def record_span(
        self,
        name: str,
        *,
        kind: str = "cell",
        duration_ms: float = 0.0,
        status: str = "ok",
        parent_id: str | None = None,
        trace_id: str | None = None,
        error: str | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> SpanRecord:
        rec = SpanRecord(
            span_id=uuid.uuid4().hex[:12],
            trace_id=trace_id or uuid.uuid4().hex[:16],
            parent_id=parent_id,
            name=str(name),
            kind=str(kind),
            started_at=round(time.time(), 3),
            duration_ms=max(0.0, float(duration_ms)),
            status=str(status),
            error=error[:200] if error else None,
            attrs=dict(attrs or {}),
        )
        with self._lock:
            self._spans.append(rec)
            if len(self._spans) > self.max_spans:
                del self._spans[: len(self._spans) - self.max_spans]
        return rec

    @contextmanager
    def start_span(
        self,
        name: str,
        *,
        kind: str = "cell",
        parent_id: str | None = None,
        trace_id: str | None = None,
        attrs: dict[str, Any] | None = None,
    ) -> Iterator[SpanRecord]:
        """Context manager timing an execution step and recording exceptions cleanly."""
        tid = trace_id or uuid.uuid4().hex[:16]
        sid = uuid.uuid4().hex[:12]
        rec = SpanRecord(
            span_id=sid,
            trace_id=tid,
            parent_id=parent_id,
            name=str(name),
            kind=str(kind),
            started_at=round(time.time(), 3),
            attrs=dict(attrs or {}),
        )
        t0 = time.perf_counter()
        try:
            yield rec
        except Exception as exc:
            rec.status = "error"
            rec.error = f"{type(exc).__name__}: {exc}"[:200]
            raise
        finally:
            rec.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            with self._lock:
                self._spans.append(rec)
                if len(self._spans) > self.max_spans:
                    del self._spans[: len(self._spans) - self.max_spans]

    def recent(self, *, kind: str | None = None, limit: int = 15) -> list[dict[str, Any]]:
        lim = max(1, min(100, int(limit)))
        with self._lock:
            items = [s for s in self._spans if not kind or s.kind == kind]
            return [s.to_dict() for s in items[-lim:]]

    def summary(self, *, limit: int = 15) -> dict[str, Any]:
        with self._lock:
            total = len(self._spans)
            by_kind: dict[str, int] = {}
            errors = 0
            dur_sum = 0.0
            for s in self._spans:
                by_kind[s.kind] = by_kind.get(s.kind, 0) + 1
                dur_sum += float(s.duration_ms)
                if s.status != "ok":
                    errors += 1
            recent = [s.to_dict() for s in self._spans[-max(1, min(50, int(limit))):]]
        return {
            "total_spans": total,
            "errors": errors,
            "avg_ms": round(dur_sum / max(1, total), 2) if total else 0.0,
            "by_kind": by_kind,
            "recent": list(reversed(recent)),
        }


__all__ = ["SpanRecord", "SpanRecorder"]
