"""Persistent Long-Term Episodic & Postmortem Memory backed by stdlib SQLite + FTS5."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


def _tokenize_query(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9_]{2,32}", str(text or ""))
    seen: set[str] = set()
    out: list[str] = []
    for w in words:
        lw = w.lower()
        if lw not in seen:
            seen.add(lw)
            out.append(lw)
        if len(out) >= 10:
            break
    return out


class LongTermMemory:
    """Thread-safe, restart-persistent memory store for research, plans, code, and postmortems."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._has_fts5 = False
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            if self.db_path != ":memory:":
                cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    zone TEXT NOT NULL DEFAULT 'hub',
                    outcome TEXT NOT NULL DEFAULT 'ok',
                    tags TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL
                )
                """
            )
            try:
                cur.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts
                    USING fts5(title, summary, tags, content='episodes', content_rowid='id')
                    """
                )
                cur.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
                        INSERT INTO episodes_fts(rowid, title, summary, tags)
                        VALUES (new.id, new.title, new.summary, new.tags);
                    END;
                    """
                )
                cur.execute(
                    """
                    CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
                        INSERT INTO episodes_fts(episodes_fts, rowid, title, summary, tags)
                        VALUES('delete', old.id, old.title, old.summary, old.tags);
                    END;
                    """
                )
                self._has_fts5 = True
            except sqlite3.OperationalError:
                self._has_fts5 = False
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def record(
        self,
        kind: str,
        title: str,
        summary: str,
        *,
        zone: str = "hub",
        outcome: str = "ok",
        tags: tuple[str, ...] | list[str] = (),
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist a new episode into long-term memory and return its stored summary."""
        cleaned_kind = str(kind or "note").strip()[:40]
        cleaned_title = str(title or "Untitled episode").strip()[:280]
        cleaned_summary = str(summary or "").strip()[:1200]
        cleaned_zone = str(zone or "hub").strip()[:64]
        cleaned_outcome = str(outcome or "ok").strip()[:48]
        cleaned_tags = " ".join(str(t).strip() for t in tags if str(t).strip())[:300]
        raw_payload = json.dumps(payload or {}, default=str)
        now = round(time.time(), 3)
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                """
                INSERT INTO episodes(kind, title, summary, zone, outcome, tags, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cleaned_kind, cleaned_title, cleaned_summary, cleaned_zone, cleaned_outcome, cleaned_tags, raw_payload, now),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid or 0)
        return {
            "id": row_id,
            "kind": cleaned_kind,
            "title": cleaned_title,
            "summary": cleaned_summary,
            "zone": cleaned_zone,
            "outcome": cleaned_outcome,
            "tags": cleaned_tags.split() if cleaned_tags else [],
            "payload": payload or {},
            "created_at": now,
        }

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            payload = json.loads(row["payload_json"])
        except Exception:
            payload = {}
        tags_raw = str(row["tags"] or "").strip()
        return {
            "id": int(row["id"]),
            "kind": str(row["kind"]),
            "title": str(row["title"]),
            "summary": str(row["summary"]),
            "zone": str(row["zone"]),
            "outcome": str(row["outcome"]),
            "tags": tags_raw.split() if tags_raw else [],
            "payload": payload if isinstance(payload, dict) else {},
            "created_at": float(row["created_at"]),
        }

    def recent(self, kind: str | None = None, *, limit: int = 8) -> list[dict[str, Any]]:
        """Return newest episodes, optionally filtered by kind."""
        lim = max(1, min(100, int(limit)))
        with self._lock:
            cur = self._conn.cursor()
            if kind:
                rows = cur.execute(
                    "SELECT * FROM episodes WHERE kind = ? ORDER BY id DESC LIMIT ?",
                    (str(kind), lim),
                ).fetchall()
            else:
                rows = cur.execute(
                    "SELECT * FROM episodes ORDER BY id DESC LIMIT ?",
                    (lim,),
                ).fetchall()
        return [self._row_to_dict(r) for r in reversed(rows)]

    def search(self, query: str, *, kind: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        """Search episodes using FTS5 (with LIKE fallback), returning newest-first relevant hits."""
        tokens = _tokenize_query(query)
        lim = max(1, min(50, int(limit)))
        if not tokens:
            return list(reversed(self.recent(kind=kind, limit=lim)))

        with self._lock:
            cur = self._conn.cursor()
            if self._has_fts5:
                fts_expr = " OR ".join(f'"{t}"' for t in tokens)
                if kind:
                    sql = """
                        SELECT e.* FROM episodes_fts f
                        JOIN episodes e ON e.id = f.rowid
                        WHERE episodes_fts MATCH ? AND e.kind = ?
                        ORDER BY bm25(episodes_fts), e.id DESC
                        LIMIT ?
                    """
                    rows = cur.execute(sql, (fts_expr, str(kind), lim)).fetchall()
                else:
                    sql = """
                        SELECT e.* FROM episodes_fts f
                        JOIN episodes e ON e.id = f.rowid
                        WHERE episodes_fts MATCH ?
                        ORDER BY bm25(episodes_fts), e.id DESC
                        LIMIT ?
                    """
                    rows = cur.execute(sql, (fts_expr, lim)).fetchall()
                if rows:
                    return [self._row_to_dict(r) for r in rows]

            like_clauses = " OR ".join("(LOWER(title) LIKE ? OR LOWER(summary) LIKE ? OR LOWER(tags) LIKE ?)" for _ in tokens)
            params: list[Any] = []
            for t in tokens:
                pat = f"%{t}%"
                params.extend([pat, pat, pat])
            if kind:
                sql = f"SELECT * FROM episodes WHERE kind = ? AND ({like_clauses}) ORDER BY id DESC LIMIT ?"
                rows = cur.execute(sql, [str(kind), *params, lim]).fetchall()
            else:
                sql = f"SELECT * FROM episodes WHERE ({like_clauses}) ORDER BY id DESC LIMIT ?"
                rows = cur.execute(sql, [*params, lim]).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        """Return total stored episode count and breakdown by kind."""
        with self._lock:
            cur = self._conn.cursor()
            rows = cur.execute("SELECT kind, COUNT(*) AS cnt FROM episodes GROUP BY kind ORDER BY kind").fetchall()
            by_kind = {str(r["kind"]): int(r["cnt"]) for r in rows}
            total = sum(by_kind.values())
        return {
            "total_count": total,
            "by_kind": by_kind,
            "fts5": self._has_fts5,
            "db_path": self.db_path,
        }


__all__ = ["LongTermMemory"]
