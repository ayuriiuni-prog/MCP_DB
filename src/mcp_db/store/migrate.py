from __future__ import annotations

from mcp_db.store.backends.base import DatabaseBackend

_MIGRATIONS: list[tuple[str, str]] = [
    ("source_server", "collation", "TEXT"),
    ("source_server", "case_sensitive", "INTEGER DEFAULT 0"),
]


def apply_migrations(backend: DatabaseBackend) -> None:
    for table, column, typedef in _MIGRATIONS:
        if not _column_exists(backend, table, column):
            backend.execute(f"ALTER TABLE {table} ADD COLUMN {column} {typedef}")


def _column_exists(backend: DatabaseBackend, table: str, column: str) -> bool:
    rows = backend.fetchall(f"PRAGMA table_info({table})")
    if rows:
        return any(row.get("name") == column for row in rows)
    # PostgreSQL / MSSQL metadata store: try information_schema (best-effort).
    try:
        rows = backend.fetchall(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_name = ? AND column_name = ?
            LIMIT 1
            """,
            (table, column),
        )
        return bool(rows)
    except Exception:  # noqa: BLE001
        return False
