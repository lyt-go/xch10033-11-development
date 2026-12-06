"""Durable document storage for the fact-approval / disclosure workflow.

The workflow keeps its own tables in the same SQLite database as the generic
module store.  Every aggregate is stored as one JSON document so a workflow
transition can reload and update it inside ``BEGIN IMMEDIATE``.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterator

from app.store import store as core_store

CST = timezone(timedelta(hours=8))


def now_iso() -> str:
    """Return a timezone-aware local timestamp used by workflow records."""
    return datetime.now(CST).isoformat(timespec="seconds")


class DisclosureStore:
    """Small SQLite document store plus an append-only workflow event log."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else core_store.path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @contextmanager
    def read_conn(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.read_conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS dw_records (
                    kind TEXT NOT NULL,
                    id TEXT NOT NULL,
                    data TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (kind, id)
                );

                CREATE TABLE IF NOT EXISTS dw_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT UNIQUE NOT NULL,
                    feedback_number TEXT,
                    entity_type TEXT,
                    entity_id TEXT,
                    actor_id TEXT,
                    action TEXT NOT NULL,
                    message TEXT NOT NULL,
                    data TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_dw_events_feedback
                    ON dw_events(feedback_number, id);
                """
            )
            conn.commit()

    @staticmethod
    def _decode(row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        return json.loads(row["data"])

    def get(self, kind: str, record_id: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute(
                "SELECT data FROM dw_records WHERE kind = ? AND id = ?",
                (kind, record_id),
            ).fetchone()
            return self._decode(row)

    def list(self, kind: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            rows = conn.execute(
                "SELECT data FROM dw_records WHERE kind = ? ORDER BY rowid",
                (kind,),
            ).fetchall()
            return [json.loads(row["data"]) for row in rows]

    @staticmethod
    def get_in_tx(conn: sqlite3.Connection, kind: str, record_id: str) -> dict[str, Any] | None:
        row = conn.execute(
            "SELECT data FROM dw_records WHERE kind = ? AND id = ?",
            (kind, record_id),
        ).fetchone()
        return DisclosureStore._decode(row)

    @staticmethod
    def list_in_tx(conn: sqlite3.Connection, kind: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            "SELECT data FROM dw_records WHERE kind = ? ORDER BY rowid",
            (kind,),
        ).fetchall()
        return [json.loads(row["data"]) for row in rows]

    def upsert(
        self,
        conn: sqlite3.Connection,
        kind: str,
        record_id: str,
        data: dict[str, Any],
    ) -> None:
        conn.execute(
            """
            INSERT INTO dw_records (kind, id, data, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(kind, id) DO UPDATE SET
                data = excluded.data,
                updated_at = excluded.updated_at
            """,
            (kind, record_id, json.dumps(data, ensure_ascii=False), now_iso()),
        )

    def clear(self, conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM dw_records")
        conn.execute("DELETE FROM dw_events")

    def insert_event(self, conn: sqlite3.Connection, event: dict[str, Any]) -> None:
        conn.execute(
            """
            INSERT INTO dw_events (
                event_id, feedback_number, entity_type, entity_id, actor_id,
                action, message, data, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event["id"],
                event.get("feedback_number"),
                event.get("entity_type"),
                event.get("entity_id"),
                event.get("actor_id"),
                event["action"],
                event["message"],
                json.dumps(event.get("data", {}), ensure_ascii=False),
                event["created_at"],
            ),
        )

    def list_events(self, feedback_number: str | None = None) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            query = "SELECT * FROM dw_events"
            params: tuple[Any, ...] = ()
            if feedback_number:
                query += " WHERE feedback_number = ?"
                params = (feedback_number,)
            query += " ORDER BY id"
            rows = conn.execute(query, params).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                item["data"] = json.loads(item["data"])
                result.append(item)
            return result
