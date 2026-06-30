from __future__ import annotations

import pyodbc
import structlog

from mcp_db.analyzer.names import (
    comparison_style_is_case_sensitive,
    is_case_insensitive_collation,
)
from mcp_db.config import SourceConfig
from mcp_db.extractors.base import ExtractedObject, MetadataExtractor
from mcp_db.odbc_utils import build_sql_server_connection_string, resolve_sql_server_driver
from mcp_db.store.models import ColumnDef, ForeignKey
from mcp_db.text_encoding import ensure_text

logger = structlog.get_logger(__name__)

_OBJECT_QUERY = """
SELECT
    s.name AS schema_name,
    o.name AS object_name,
    o.type AS type_code,
    m.definition
FROM sys.objects o
JOIN sys.schemas s ON s.schema_id = o.schema_id
LEFT JOIN sys.sql_modules m ON m.object_id = o.object_id
WHERE o.type IN ('U', 'V', 'P', 'FN', 'IF', 'TF', 'TR')
  AND o.is_ms_shipped = 0
ORDER BY o.type, s.name, o.name
"""

_TYPE_MAP = {
    "U": "TABLE",
    "V": "VIEW",
    "P": "PROCEDURE",
    "FN": "FUNCTION",
    "IF": "FUNCTION",
    "TF": "FUNCTION",
    "TR": "TRIGGER",
}

_COLUMNS_QUERY = """
SELECT
    c.name AS column_name,
    t.name AS data_type,
    c.is_nullable,
    CASE WHEN pk.column_id IS NOT NULL THEN 1 ELSE 0 END AS is_pk,
    c.column_id AS ordinal
FROM sys.columns c
JOIN sys.types t ON c.user_type_id = t.user_type_id
JOIN sys.objects o ON o.object_id = c.object_id
JOIN sys.schemas s ON s.schema_id = o.schema_id
LEFT JOIN (
    SELECT ic.object_id, ic.column_id
    FROM sys.index_columns ic
    JOIN sys.indexes i ON i.object_id = ic.object_id AND i.index_id = ic.index_id
    WHERE i.is_primary_key = 1
) pk ON pk.object_id = c.object_id AND pk.column_id = c.column_id
WHERE s.name = ? AND o.name = ? AND o.type = ?
ORDER BY c.column_id
"""


_FOREIGN_KEYS_QUERY = """
SELECT
    cp.name AS column_name,
    rs.name AS ref_schema_name,
    rt.name AS ref_table_name,
    cr.name AS ref_column_name,
    fk.name AS constraint_name
FROM sys.foreign_keys fk
JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
JOIN sys.tables pt ON pt.object_id = fk.parent_object_id
JOIN sys.schemas ps ON ps.schema_id = pt.schema_id
JOIN sys.columns cp ON cp.object_id = pt.object_id AND cp.column_id = fkc.parent_column_id
JOIN sys.tables rt ON rt.object_id = fk.referenced_object_id
JOIN sys.schemas rs ON rs.schema_id = rt.schema_id
JOIN sys.columns cr ON cr.object_id = rt.object_id AND cr.column_id = fkc.referenced_column_id
WHERE ps.name = ? AND pt.name = ?
ORDER BY fk.name, fkc.constraint_column_id
"""


_COLLATION_QUERY = """
SELECT
    d.collation_name,
    CAST(DATABASEPROPERTYEX(DB_NAME(), 'ComparisonStyle') AS int) AS comparison_style
FROM sys.databases AS d
WHERE d.name = DB_NAME()
"""


class MSSQLExtractor:
    def __init__(self, source: SourceConfig) -> None:
        self.source = source
        self._conn: pyodbc.Connection | None = None

    def _connection_string(self) -> str:
        driver = resolve_sql_server_driver(self.source.driver)
        logger.info("mssql_odbc_driver", source=self.source.name, driver=driver)
        return build_sql_server_connection_string(
            driver=self.source.driver,
            host=self.source.host,
            port=self.source.port,
            database=self.source.database,
            username=self.source.username,
            password=self.source.password,
            trust_server_certificate=self.source.options.trust_server_certificate,
        )

    def connect(self) -> None:
        self._conn = pyodbc.connect(self._connection_string(), timeout=30)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def fetch_collation_info(self) -> tuple[str | None, bool]:
        """Return (collation_name, case_sensitive) for the connected database."""
        assert self._conn
        cursor = self._conn.cursor()
        cursor.execute(_COLLATION_QUERY)
        row = cursor.fetchone()
        if not row:
            return None, False
        collation = row[0] if row[0] else None
        comparison_style = row[1] if len(row) > 1 else None
        if comparison_style_is_case_sensitive(comparison_style):
            return collation, True
        if is_case_insensitive_collation(collation):
            return collation, False
        return collation, True

    def extract_objects(self) -> list[ExtractedObject]:
        assert self._conn
        cursor = self._conn.cursor()
        cursor.execute(_OBJECT_QUERY)
        rows = cursor.fetchall()
        results: list[ExtractedObject] = []
        for row in rows:
            schema_name, object_name, type_code_raw, definition = row
            type_code = (type_code_raw or "").strip()
            object_type = _TYPE_MAP.get(type_code, type_code)
            definition = ensure_text(definition, self.source.options.text_encoding)
            columns: list[ColumnDef] = []
            foreign_keys: list[ForeignKey] = []
            if object_type == "TABLE":
                columns = self._fetch_columns(schema_name, object_name, type_code)
                foreign_keys = self._fetch_foreign_keys(schema_name, object_name)
            results.append(
                ExtractedObject(
                    database_name=self.source.database,
                    schema_name=schema_name,
                    object_name=object_name,
                    object_type=object_type,
                    definition=definition,
                    columns=columns,
                    foreign_keys=foreign_keys,
                )
            )
        return results

    def _fetch_columns(self, schema_name: str, object_name: str, type_code: str) -> list[ColumnDef]:
        assert self._conn
        cursor = self._conn.cursor()
        cursor.execute(_COLUMNS_QUERY, (schema_name, object_name, type_code))
        return [
            ColumnDef(
                column_name=row.column_name,
                data_type=row.data_type,
                is_nullable=bool(row.is_nullable),
                is_pk=bool(row.is_pk),
                ordinal=row.ordinal,
            )
            for row in cursor.fetchall()
        ]

    def _fetch_foreign_keys(self, schema_name: str, object_name: str) -> list[ForeignKey]:
        assert self._conn
        cursor = self._conn.cursor()
        cursor.execute(_FOREIGN_KEYS_QUERY, (schema_name, object_name))
        database = self.source.database
        return [
            ForeignKey(
                constraint_name=row.constraint_name,
                column_name=row.column_name,
                ref_qualified=(
                    f"{database}.{row.ref_schema_name}.{row.ref_table_name}"
                ),
                ref_column_name=row.ref_column_name,
            )
            for row in cursor.fetchall()
        ]
