from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from mcp_db.store.backends.base import DatabaseBackend


class SQLiteBackend(DatabaseBackend):
    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def _cursor(self) -> sqlite3.Cursor:
        if not self._conn:
            raise RuntimeError("Database not connected")
        return self._conn.cursor()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        self._cursor().execute(sql, params)
        if self._conn:
            self._conn.commit()

    def executemany(self, sql: str, params_seq: list[tuple[Any, ...]]) -> None:
        self._cursor().executemany(sql, params_seq)
        if self._conn:
            self._conn.commit()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        rows = self._cursor().execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        row = self._cursor().execute(sql, params).fetchone()
        return dict(row) if row else None

    def init_schema(self, schema_sql: str) -> None:
        if not self._conn:
            raise RuntimeError("Database not connected")
        self._conn.executescript(schema_sql)
        self._conn.commit()

    def begin(self) -> None:
        if self._conn:
            self._conn.execute("BEGIN")

    def commit(self) -> None:
        if self._conn:
            self._conn.commit()

    def rollback(self) -> None:
        if self._conn:
            self._conn.rollback()
