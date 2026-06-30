from __future__ import annotations

from typing import Any

import psycopg
from psycopg.rows import dict_row

from mcp_db.store.backends.base import DatabaseBackend


class PostgreSQLBackend(DatabaseBackend):
    def __init__(
        self,
        host: str,
        port: int,
        database: str,
        username: str,
        password: str,
        connection_string: str = "",
    ) -> None:
        self._conninfo = connection_string or (
            f"host={host} port={port} dbname={database} user={username} password={password}"
        )
        self._conn: psycopg.Connection | None = None

    def connect(self) -> None:
        self._conn = psycopg.connect(self._conninfo, row_factory=dict_row)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        assert self._conn
        with self._conn.cursor() as cur:
            cur.execute(sql.replace("INTEGER PRIMARY KEY", "SERIAL PRIMARY KEY"), params)
        self._conn.commit()

    def executemany(self, sql: str, params_seq: list[tuple[Any, ...]]) -> None:
        assert self._conn
        with self._conn.cursor() as cur:
            cur.executemany(sql, params_seq)
        self._conn.commit()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        assert self._conn
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        assert self._conn
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return dict(row) if row else None

    def init_schema(self, schema_sql: str) -> None:
        assert self._conn
        adapted = (
            schema_sql.replace("INTEGER PRIMARY KEY", "SERIAL PRIMARY KEY")
            .replace("INTEGER DEFAULT", "INTEGER DEFAULT")
        )
        with self._conn.cursor() as cur:
            cur.execute(adapted)
        self._conn.commit()

    def begin(self) -> None:
        assert self._conn
        self._conn.execute("BEGIN")

    def commit(self) -> None:
        if self._conn:
            self._conn.commit()

    def rollback(self) -> None:
        if self._conn:
            self._conn.rollback()
