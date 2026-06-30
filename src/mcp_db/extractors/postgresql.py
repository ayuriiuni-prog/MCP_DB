from __future__ import annotations

import psycopg

from mcp_db.config import SourceConfig
from mcp_db.extractors.base import ExtractedObject
from mcp_db.store.models import ColumnDef

_OBJECTS_QUERY = """
SELECT
    n.nspname AS schema_name,
    c.relname AS object_name,
    CASE c.relkind
        WHEN 'r' THEN 'TABLE'
        WHEN 'v' THEN 'VIEW'
        WHEN 'm' THEN 'VIEW'
        WHEN 'f' THEN 'TABLE'
        WHEN 'p' THEN 'TABLE'
        ELSE c.relkind::text
    END AS object_type,
    pg_get_viewdef(c.oid, true) AS view_definition
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'v', 'm', 'f', 'p')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY object_type, schema_name, object_name
"""

_ROUTINES_QUERY_PG11 = """
SELECT
    n.nspname AS schema_name,
    p.proname AS object_name,
    CASE WHEN p.prokind = 'p' THEN 'PROCEDURE' ELSE 'FUNCTION' END AS object_type,
    p.oid AS routine_oid,
    pg_get_function_identity_arguments(p.oid) AS identity_args
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND p.prokind IN ('f', 'p')
ORDER BY object_type, schema_name, object_name, identity_args
"""

_ROUTINES_QUERY_PG9 = """
SELECT
    n.nspname AS schema_name,
    p.proname AS object_name,
    'FUNCTION' AS object_type,
    p.oid AS routine_oid,
    pg_catalog.pg_get_function_identity_arguments(p.oid) AS identity_args
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND NOT p.proisagg
  AND NOT p.proiswindow
ORDER BY object_type, schema_name, object_name, identity_args
"""

_COLUMNS_QUERY = """
SELECT
    a.attname AS column_name,
    pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
    NOT a.attnotnull AS is_nullable,
    EXISTS (
        SELECT 1 FROM pg_constraint con
        WHERE con.conrelid = a.attrelid
          AND a.attnum = ANY(con.conkey)
          AND con.contype = 'p'
    ) AS is_pk,
    a.attnum AS ordinal
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relname = %s
  AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY a.attnum
"""


def _merge_extracted_objects(
    catalog_objects: list[ExtractedObject],
    routines: list[ExtractedObject],
) -> list[ExtractedObject]:
    """Routines from pg_proc take precedence over mis-typed pg_class rows."""
    by_key = {
        (obj.schema_name, obj.object_name, obj.object_type): obj for obj in catalog_objects
    }
    for routine in routines:
        by_key[(routine.schema_name, routine.object_name, routine.object_type)] = routine
    return sorted(
        by_key.values(),
        key=lambda obj: (obj.object_type, obj.schema_name, obj.object_name),
    )


def _routine_object_name(proname: str, identity_args: str | None) -> str:
    if identity_args:
        return f"{proname}({identity_args})"
    return proname


def _routine_definition_score(definition: str | None) -> tuple[int, int]:
    body = (definition or "").lower()
    return (body.count(" join "), len(body))


class PostgreSQLExtractor:
    def __init__(self, source: SourceConfig) -> None:
        self.source = source
        self._conn: psycopg.Connection | None = None

    def connect(self) -> None:
        self._conn = psycopg.connect(
            host=self.source.host,
            port=self.source.port,
            dbname=self.source.database,
            user=self.source.username,
            password=self.source.password,
            connect_timeout=30,
        )

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def extract_objects(self) -> list[ExtractedObject]:
        assert self._conn
        catalog_objects: list[ExtractedObject] = []
        routines: list[ExtractedObject] = []
        with self._conn.cursor() as cur:
            cur.execute(_OBJECTS_QUERY)
            for schema_name, object_name, object_type, view_def in cur.fetchall():
                definition = view_def
                columns: list[ColumnDef] = []
                if object_type == "TABLE":
                    columns = self._fetch_columns(schema_name, object_name)
                catalog_objects.append(
                    ExtractedObject(
                        database_name=self.source.database,
                        schema_name=schema_name,
                        object_name=object_name,
                        object_type=object_type,
                        definition=definition,
                        columns=columns,
                        foreign_keys=[],
                    )
                )

            routines_query = (
                _ROUTINES_QUERY_PG11
                if self._server_version_num(cur) >= 110000
                else _ROUTINES_QUERY_PG9
            )
            routines_by_key: dict[tuple[str, str, str], ExtractedObject] = {}
            cur.execute(routines_query)
            for schema_name, object_name, object_type, routine_oid, identity_args in cur.fetchall():
                definition = self._fetch_routine_def_by_oid(cur, routine_oid)
                qualified_name = _routine_object_name(object_name, identity_args)
                routine = ExtractedObject(
                    database_name=self.source.database,
                    schema_name=schema_name,
                    object_name=qualified_name,
                    object_type=object_type,
                    definition=definition,
                    columns=[],
                    foreign_keys=[],
                )
                key = (schema_name, qualified_name, object_type)
                prev = routines_by_key.get(key)
                if prev is None or _routine_definition_score(definition) > _routine_definition_score(
                    prev.definition
                ):
                    routines_by_key[key] = routine
            routines = list(routines_by_key.values())
        return _merge_extracted_objects(catalog_objects, routines)

    @staticmethod
    def _server_version_num(cur: psycopg.Cursor) -> int:
        cur.execute("SELECT current_setting('server_version_num')::int")
        row = cur.fetchone()
        return int(row[0]) if row else 0

    @staticmethod
    def _fetch_routine_def_by_oid(cur: psycopg.Cursor, routine_oid: int) -> str | None:
        try:
            cur.execute("SELECT pg_get_functiondef(%s)", (routine_oid,))
            row = cur.fetchone()
            return row[0] if row else None
        except psycopg.Error:
            cur.connection.rollback()
            return None

    def _fetch_columns(self, schema_name: str, object_name: str) -> list[ColumnDef]:
        assert self._conn
        with self._conn.cursor() as cur:
            cur.execute(_COLUMNS_QUERY, (schema_name, object_name))
            return [
                ColumnDef(
                    column_name=row[0],
                    data_type=row[1],
                    is_nullable=bool(row[2]),
                    is_pk=bool(row[3]),
                    ordinal=row[4],
                )
                for row in cur.fetchall()
            ]
