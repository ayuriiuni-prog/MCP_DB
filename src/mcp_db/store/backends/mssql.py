from __future__ import annotations

from typing import Any

import pyodbc

from mcp_db.store.backends.base import DatabaseBackend


class MSSQLBackend(DatabaseBackend):
    def __init__(self, connection_string: str) -> None:
        self._connection_string = connection_string
        self._conn: pyodbc.Connection | None = None

    def connect(self) -> None:
        self._conn = pyodbc.connect(self._connection_string, autocommit=False)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def _rows_to_dicts(self, cursor: pyodbc.Cursor) -> list[dict[str, Any]]:
        columns = [col[0] for col in cursor.description or []]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        assert self._conn
        cur = self._conn.cursor()
        cur.execute(sql.replace("IF NOT EXISTS", ""), params)
        self._conn.commit()

    def executemany(self, sql: str, params_seq: list[tuple[Any, ...]]) -> None:
        assert self._conn
        cur = self._conn.cursor()
        cur.executemany(sql, params_seq)
        self._conn.commit()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        assert self._conn
        cur = self._conn.cursor()
        cur.execute(sql, params)
        return self._rows_to_dicts(cur)

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self.fetchall(sql, params)
        return rows[0] if rows else None

    def init_schema(self, schema_sql: str) -> None:
        assert self._conn
        for statement in schema_sql.split(";"):
            stmt = statement.strip()
            if stmt:
                self._conn.cursor().execute(stmt)
        self._conn.commit()

    def begin(self) -> None:
        pass

    def commit(self) -> None:
        if self._conn:
            self._conn.commit()

    def rollback(self) -> None:
        if self._conn:
            self._conn.rollback()
