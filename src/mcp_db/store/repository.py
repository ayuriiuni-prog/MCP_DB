from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from mcp_db.analyzer.join_conditions import filter_relationships
from mcp_db.analyzer.names import canonical_key, is_temp_table, merge_case_variant, normalize_qualified, parse_qualified_name, resolve_canonical_qualified
from mcp_db.store.backends.base import DatabaseBackend
from mcp_db.store.models import ColumnDef, DbObject, ForeignKey, ObjectUsage, SourceServer, TableRelationship


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MetadataRepository:
    def __init__(self, backend: DatabaseBackend) -> None:
        self._db = backend

    def close(self) -> None:
        self._db.close()

    def list_sources(self) -> list[SourceServer]:
        rows = self._db.fetchall(
            """
            SELECT id, name, engine, host, indexed_at, collation, case_sensitive
            FROM source_server ORDER BY name
            """
        )
        return [self._row_to_source(row) for row in rows]

    def get_source(self, source_id: int) -> SourceServer | None:
        row = self._db.fetchone(
            """
            SELECT id, name, engine, host, indexed_at, collation, case_sensitive
            FROM source_server WHERE id = ?
            """,
            (source_id,),
        )
        return self._row_to_source(row) if row else None

    def get_source_by_name(self, name: str) -> SourceServer | None:
        row = self._db.fetchone(
            """
            SELECT id, name, engine, host, indexed_at, collation, case_sensitive
            FROM source_server WHERE name = ?
            """,
            (name,),
        )
        return self._row_to_source(row) if row else None

    def upsert_source(
        self,
        name: str,
        engine: str,
        host: str,
        *,
        collation: str | None = None,
        case_sensitive: bool | None = None,
    ) -> int:
        existing = self._db.fetchone("SELECT id FROM source_server WHERE name = ?", (name,))
        if existing:
            if collation is not None or case_sensitive is not None:
                self._db.execute(
                    """
                    UPDATE source_server
                    SET engine = ?, host = ?,
                        collation = COALESCE(?, collation),
                        case_sensitive = COALESCE(?, case_sensitive)
                    WHERE id = ?
                    """,
                    (
                        engine,
                        host,
                        collation,
                        int(case_sensitive) if case_sensitive is not None else None,
                        existing["id"],
                    ),
                )
            else:
                self._db.execute(
                    "UPDATE source_server SET engine = ?, host = ? WHERE id = ?",
                    (engine, host, existing["id"]),
                )
            return int(existing["id"])
        self._db.execute(
            """
            INSERT INTO source_server (name, engine, host, collation, case_sensitive)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, engine, host, collation, int(case_sensitive or 0)),
        )
        row = self._db.fetchone("SELECT id FROM source_server WHERE name = ?", (name,))
        assert row
        return int(row["id"])

    def set_source_indexed_at(self, source_id: int) -> None:
        self._db.execute(
            "UPDATE source_server SET indexed_at = ? WHERE id = ?",
            (_utc_now(), source_id),
        )

    def upsert_object(
        self,
        server_id: int,
        database_name: str,
        schema_name: str,
        object_name: str,
        object_type: str,
        definition: str | None,
        definition_hash: str | None,
    ) -> int:
        source = self.get_source(server_id)
        if source.engine == "mssql":
            stale = self._db.fetchall(
                """
                SELECT id FROM db_object
                WHERE server_id = ? AND database_name = ? AND schema_name = ?
                  AND object_name = ? AND object_type != ?
                """,
                (server_id, database_name, schema_name, object_name, object_type),
            )
            for row in stale:
                self._delete_object_cascade(int(row["id"]))

        existing = self._db.fetchone(
            """
            SELECT id FROM db_object
            WHERE server_id = ? AND database_name = ? AND schema_name = ?
              AND object_name = ? AND object_type = ?
            """,
            (server_id, database_name, schema_name, object_name, object_type),
        )
        now = _utc_now()
        if existing:
            self._db.execute(
                """
                UPDATE db_object
                SET definition = ?, definition_hash = ?, indexed_at = ?
                WHERE id = ?
                """,
                (definition, definition_hash, now, existing["id"]),
            )
            return int(existing["id"])
        self._db.execute(
            """
            INSERT INTO db_object
            (server_id, database_name, schema_name, object_name, object_type,
             definition, definition_hash, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                server_id,
                database_name,
                schema_name,
                object_name,
                object_type,
                definition,
                definition_hash,
                now,
            ),
        )
        row = self._db.fetchone(
            """
            SELECT id FROM db_object
            WHERE server_id = ? AND database_name = ? AND schema_name = ?
              AND object_name = ? AND object_type = ?
            """,
            (server_id, database_name, schema_name, object_name, object_type),
        )
        assert row
        return int(row["id"])

    def replace_columns(self, object_id: int, columns: Iterable[ColumnDef]) -> None:
        self._db.execute("DELETE FROM column_def WHERE object_id = ?", (object_id,))
        for col in columns:
            self._db.execute(
                """
                INSERT INTO column_def
                (object_id, column_name, data_type, is_nullable, is_pk, ordinal)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    object_id,
                    col.column_name,
                    col.data_type,
                    int(col.is_nullable),
                    int(col.is_pk),
                    col.ordinal,
                ),
            )

    def replace_foreign_keys(
        self,
        object_id: int,
        foreign_keys: Iterable[ForeignKey],
        *,
        server_id: int,
        default_database: str,
        default_schema: str,
    ) -> None:
        self._db.execute("DELETE FROM foreign_key WHERE object_id = ?", (object_id,))
        for fk in foreign_keys:
            ref_object_id: int | None = None
            if fk.ref_qualified:
                ref_obj = self.find_object_by_qualified(
                    fk.ref_qualified,
                    server_id=server_id,
                    case_sensitive=False,
                    default_database=default_database,
                    default_schema=default_schema,
                )
                if ref_obj:
                    ref_object_id = ref_obj.id
            self._db.execute(
                """
                INSERT INTO foreign_key
                (object_id, constraint_name, column_name, ref_object_id, ref_column_name)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    object_id,
                    fk.constraint_name,
                    fk.column_name,
                    ref_object_id,
                    fk.ref_column_name,
                ),
            )

    def get_object_foreign_keys(self, object_id: int) -> list[ForeignKey]:
        rows = self._db.fetchall(
            """
            SELECT fk.constraint_name, fk.column_name, fk.ref_column_name,
                   ro.database_name, ro.schema_name, ro.object_name
            FROM foreign_key fk
            LEFT JOIN db_object ro ON ro.id = fk.ref_object_id
            WHERE fk.object_id = ?
            ORDER BY fk.constraint_name, fk.column_name
            """,
            (object_id,),
        )
        result: list[ForeignKey] = []
        for row in rows:
            ref_qualified = None
            if row["database_name"]:
                ref_qualified = (
                    f"{row['database_name']}.{row['schema_name']}.{row['object_name']}"
                )
            result.append(
                ForeignKey(
                    constraint_name=row["constraint_name"],
                    column_name=row["column_name"],
                    ref_qualified=ref_qualified,
                    ref_column_name=row["ref_column_name"],
                )
            )
        return result

    def get_foreign_keys_for_qualified(
        self, qualified_names: list[str]
    ) -> dict[str, list[ForeignKey]]:
        result: dict[str, list[ForeignKey]] = {}
        for name in qualified_names:
            obj = self.find_object_by_qualified(name, case_sensitive=False)
            if obj is None:
                continue
            canonical = f"{obj.database_name}.{obj.schema_name}.{obj.object_name}"
            if canonical_key(canonical) in {canonical_key(k) for k in result}:
                continue
            result[canonical] = self.get_object_foreign_keys(obj.id)
        return result

    def replace_catalog_relationships(self, server_id: int) -> None:
        self._db.execute(
            """
            DELETE FROM table_relationship
            WHERE confidence = 'fk'
              AND left_qualified IN (
                SELECT o.database_name || '.' || o.schema_name || '.' || o.object_name
                FROM db_object o
                WHERE o.server_id = ?
              )
            """,
            (server_id,),
        )
        rows = self._db.fetchall(
            """
            SELECT
                o.database_name || '.' || o.schema_name || '.' || o.object_name AS parent_qualified,
                ro.database_name || '.' || ro.schema_name || '.' || ro.object_name AS ref_qualified,
                fk.column_name,
                fk.ref_column_name
            FROM foreign_key fk
            JOIN db_object o ON o.id = fk.object_id
            JOIN db_object ro ON ro.id = fk.ref_object_id
            WHERE o.server_id = ? AND fk.ref_object_id IS NOT NULL
            ORDER BY parent_qualified, fk.column_name
            """,
            (server_id,),
        )
        for row in rows:
            condition = f"{row['column_name']} = {row['ref_column_name']}"
            self._db.execute(
                """
                INSERT INTO table_relationship
                (left_qualified, right_qualified, join_type, condition_text,
                 source_object_id, occurrence_index, confidence)
                VALUES (?, ?, ?, ?, NULL, 1, 'fk')
                """,
                (
                    row["parent_qualified"],
                    row["ref_qualified"],
                    "INNER",
                    condition,
                ),
            )

    def replace_usages(self, consumer_id: int, usages: Iterable[ObjectUsage]) -> None:
        consumer = self._db.fetchone(
            "SELECT server_id, database_name, schema_name FROM db_object WHERE id = ?",
            (consumer_id,),
        )
        source = self.get_source(int(consumer["server_id"])) if consumer else None
        case_sensitive = bool(source.case_sensitive) if source else False
        default_database = consumer["database_name"] if consumer else ""
        default_schema = consumer["schema_name"] if consumer else "dbo"

        self._db.execute("DELETE FROM object_usage WHERE consumer_id = ?", (consumer_id,))
        used_keys: set[tuple[str, str, int]] = set()
        for usage in usages:
            occurrence = usage.occurrence_index
            target_qualified = normalize_qualified(
                usage.target_qualified,
                default_database,
                default_schema,
                case_sensitive=case_sensitive,
            )
            target_obj = self.find_object_by_qualified(
                target_qualified,
                server_id=source.id if source else None,
                case_sensitive=case_sensitive,
                default_database=default_database,
                default_schema=default_schema,
            )
            if target_obj:
                target_qualified = resolve_canonical_qualified(
                    target_qualified,
                    database_name=target_obj.database_name,
                    schema_name=target_obj.schema_name,
                    object_name=target_obj.object_name,
                )
            target_id = target_obj.id if target_obj else None

            key = (target_qualified, usage.action_type, occurrence)
            while key in used_keys:
                occurrence += 1
                key = (target_qualified, usage.action_type, occurrence)
            used_keys.add(key)
            self._db.execute(
                """
                INSERT INTO object_usage
                (consumer_id, target_id, target_qualified, action_type, occurrence_index, statement_snippet)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    consumer_id,
                    target_id,
                    target_qualified,
                    usage.action_type,
                    occurrence,
                    usage.statement_snippet,
                ),
            )

    def replace_relationships_for_source(
        self, source_object_id: int, relationships: Iterable[TableRelationship]
    ) -> None:
        source_obj = self._db.fetchone(
            "SELECT server_id, database_name, schema_name FROM db_object WHERE id = ?",
            (source_object_id,),
        )
        source = self.get_source(int(source_obj["server_id"])) if source_obj else None
        case_sensitive = bool(source.case_sensitive) if source else False
        default_database = source_obj["database_name"] if source_obj else ""
        default_schema = source_obj["schema_name"] if source_obj else "dbo"

        self._db.execute(
            "DELETE FROM table_relationship WHERE source_object_id = ?",
            (source_object_id,),
        )
        for rel in relationships:
            left_obj = self.find_object_by_qualified(
                rel.left_qualified,
                server_id=source.id if source else None,
                case_sensitive=case_sensitive,
                default_database=default_database,
                default_schema=default_schema,
            )
            right_obj = self.find_object_by_qualified(
                rel.right_qualified,
                server_id=source.id if source else None,
                case_sensitive=case_sensitive,
                default_database=default_database,
                default_schema=default_schema,
            )
            left_qualified = rel.left_qualified
            right_qualified = rel.right_qualified
            if left_obj:
                left_qualified = resolve_canonical_qualified(
                    rel.left_qualified,
                    database_name=left_obj.database_name,
                    schema_name=left_obj.schema_name,
                    object_name=left_obj.object_name,
                )
            if right_obj:
                right_qualified = resolve_canonical_qualified(
                    rel.right_qualified,
                    database_name=right_obj.database_name,
                    schema_name=right_obj.schema_name,
                    object_name=right_obj.object_name,
                )
            self._db.execute(
                """
                INSERT INTO table_relationship
                (left_object_id, right_object_id, left_qualified, right_qualified,
                 join_type, condition_text, source_object_id, occurrence_index, confidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    left_obj.id if left_obj else None,
                    right_obj.id if right_obj else None,
                    left_qualified,
                    right_qualified,
                    rel.join_type,
                    rel.condition_text,
                    source_object_id,
                    rel.occurrence_index,
                    rel.confidence,
                ),
            )

    def find_object_by_qualified(
        self,
        qualified: str,
        *,
        server_id: int | None = None,
        case_sensitive: bool = False,
        default_database: str = "",
        default_schema: str = "dbo",
    ) -> DbObject | None:
        server_name, db, schema, name = parse_qualified_name(
            qualified,
            default_database=default_database,
            default_schema=default_schema,
        )
        if not name:
            return None

        sql = """
            SELECT o.*, s.name AS server_name
            FROM db_object o
            JOIN source_server s ON s.id = o.server_id
            WHERE 1=1
        """
        params: list[Any] = []
        if server_name:
            sql += " AND s.name = ?"
            params.append(server_name)
        if server_id is not None:
            sql += " AND o.server_id = ?"
            params.append(server_id)

        if case_sensitive:
            if db:
                sql += " AND o.database_name = ?"
                params.append(db)
            if schema:
                sql += " AND o.schema_name = ?"
                params.append(schema)
            sql += " AND o.object_name = ?"
            params.append(name)
            row = self._db.fetchone(sql + " LIMIT 1", tuple(params))
            return self._row_to_object(row) if row else None

        rows = self._db.fetchall(sql, tuple(params))
        db_fold = canonical_key(db) if db else None
        schema_fold = canonical_key(schema) if schema else None
        name_fold = canonical_key(name)
        matches: list[dict[str, Any]] = []
        for row in rows:
            if canonical_key(row["object_name"]) != name_fold:
                continue
            if schema_fold is not None and canonical_key(row["schema_name"]) != schema_fold:
                continue
            if db_fold is not None and canonical_key(row["database_name"]) != db_fold:
                continue
            matches.append(row)
        if not matches:
            return None
        preferred = ("TABLE", "VIEW", "PROCEDURE", "FUNCTION", "TRIGGER")
        matches.sort(
            key=lambda row: (
                preferred.index(row["object_type"])
                if row["object_type"] in preferred
                else len(preferred),
                row["object_type"],
            )
        )
        return self._row_to_object(matches[0])

    def search_objects(
        self,
        query: str,
        object_types: list[str] | None = None,
        source_name: str | None = None,
        limit: int = 50,
    ) -> list[DbObject]:
        pattern = f"%{query}%"
        sql = """
            SELECT o.*, s.name AS server_name
            FROM db_object o
            JOIN source_server s ON s.id = o.server_id
            WHERE (
                o.object_name LIKE ? OR o.schema_name LIKE ?
                OR o.database_name LIKE ? OR (s.name || '.' || o.database_name || '.' || o.schema_name || '.' || o.object_name) LIKE ?
            )
        """
        params: list[Any] = [pattern, pattern, pattern, pattern]
        if object_types:
            placeholders = ",".join("?" for _ in object_types)
            sql += f" AND o.object_type IN ({placeholders})"
            params.extend(object_types)
        if source_name:
            sql += " AND s.name = ?"
            params.append(source_name)
        sql += " ORDER BY o.object_name LIMIT ?"
        params.append(limit)
        return [self._row_to_object(row) for row in self._db.fetchall(sql, tuple(params))]

    def get_object_columns(self, object_id: int) -> list[ColumnDef]:
        rows = self._db.fetchall(
            """
            SELECT column_name, data_type, is_nullable, is_pk, ordinal
            FROM column_def WHERE object_id = ? ORDER BY ordinal, column_name
            """,
            (object_id,),
        )
        return [
            ColumnDef(
                column_name=row["column_name"],
                data_type=row["data_type"],
                is_nullable=bool(row["is_nullable"]),
                is_pk=bool(row["is_pk"]),
                ordinal=row["ordinal"],
            )
            for row in rows
        ]

    def get_columns_for_qualified(
        self, qualified_names: list[str]
    ) -> dict[str, list[ColumnDef]]:
        result: dict[str, list[ColumnDef]] = {}
        for name in qualified_names:
            obj = self.find_object_by_qualified(name, case_sensitive=False)
            if obj is None:
                continue
            canonical = f"{obj.database_name}.{obj.schema_name}.{obj.object_name}"
            if canonical_key(canonical) in {canonical_key(k) for k in result}:
                continue
            result[canonical] = self.get_object_columns(obj.id)
        return result

    def _canonicalize_qualified(self, qualified: str) -> str:
        obj = self.find_object_by_qualified(qualified, case_sensitive=False)
        if obj is None:
            return qualified
        return f"{obj.database_name}.{obj.schema_name}.{obj.object_name}"

    def _canonicalize_relationship(self, rel: TableRelationship) -> TableRelationship:
        return TableRelationship(
            left_qualified=self._canonicalize_qualified(rel.left_qualified),
            right_qualified=self._canonicalize_qualified(rel.right_qualified),
            join_type=rel.join_type,
            condition_text=rel.condition_text,
            source_qualified=rel.source_qualified,
            occurrence_index=rel.occurrence_index,
            confidence=rel.confidence,
        )

    def get_usages(
        self, qualified: str, direction: str = "both"
    ) -> dict[str, list[ObjectUsage]]:
        obj = self.find_object_by_qualified(qualified, case_sensitive=False)
        if obj is None:
            obj = self.find_object_by_qualified(qualified, case_sensitive=True)
        source = self.get_source(obj.server_id) if obj else None
        case_sensitive = bool(source.case_sensitive) if source else False
        canonical = obj.qualified_name.split("/", 1)[-1] if obj else qualified

        incoming: list[ObjectUsage] = []
        outgoing: list[ObjectUsage] = []

        if direction in ("incoming", "both"):
            if obj and not case_sensitive:
                rows = self._db.fetchall(
                    """
                    SELECT c.database_name || '.' || c.schema_name || '.' || c.object_name AS consumer_qualified,
                           u.target_qualified, u.action_type, u.occurrence_index, u.statement_snippet
                    FROM object_usage u
                    JOIN db_object c ON c.id = u.consumer_id
                    WHERE u.target_id = ?
                    ORDER BY consumer_qualified, u.occurrence_index
                    """,
                    (obj.id,),
                )
                incoming = [ObjectUsage(**row) for row in rows]
            elif case_sensitive and obj:
                rows = self._db.fetchall(
                    """
                    SELECT c.database_name || '.' || c.schema_name || '.' || c.object_name AS consumer_qualified,
                           u.target_qualified, u.action_type, u.occurrence_index, u.statement_snippet
                    FROM object_usage u
                    JOIN db_object c ON c.id = u.consumer_id
                    WHERE u.target_id = ?
                    ORDER BY consumer_qualified, u.occurrence_index
                    """,
                    (obj.id,),
                )
                incoming = [ObjectUsage(**row) for row in rows]
            elif not obj:
                rows = self._db.fetchall(
                    """
                    SELECT c.database_name || '.' || c.schema_name || '.' || c.object_name AS consumer_qualified,
                           u.target_qualified, u.action_type, u.occurrence_index, u.statement_snippet
                    FROM object_usage u
                    JOIN db_object c ON c.id = u.consumer_id
                    ORDER BY consumer_qualified, u.occurrence_index
                    """,
                )
                qualified_fold = canonical_key(qualified)
                for row in rows:
                    if canonical_key(row["target_qualified"]) == qualified_fold:
                        incoming.append(ObjectUsage(**row))

        if direction in ("outgoing", "both") and obj:
            rows = self._db.fetchall(
                """
                SELECT
                    ? AS consumer_qualified,
                    u.target_qualified, u.action_type, u.occurrence_index, u.statement_snippet
                FROM object_usage u
                WHERE u.consumer_id = ?
                ORDER BY u.occurrence_index
                """,
                (qualified, obj.id),
            )
            outgoing = [ObjectUsage(**row) for row in rows]

        return {"incoming": incoming, "outgoing": outgoing}

    def get_relationships_for_tables(
        self, table_qualifieds: list[str], depth: int | None = None
    ) -> list[TableRelationship]:
        if not table_qualifieds:
            return []
        if depth is None:
            depth = 1 if len(table_qualifieds) == 1 else 0

        resolved_seeds: list[str] = []
        for table in table_qualifieds:
            obj = self.find_object_by_qualified(table, case_sensitive=False)
            if obj:
                resolved_seeds.append(
                    f"{obj.database_name}.{obj.schema_name}.{obj.object_name}"
                )
            else:
                resolved_seeds.append(table)

        seed_keys = {canonical_key(t) for t in resolved_seeds}
        all_rels = self._load_all_relationships()
        from mcp_db.analyzer.temp_bridge import bridge_temp_table_relationships

        bridged = bridge_temp_table_relationships(all_rels, seed_keys=seed_keys)
        all_rels = self._dedupe_relationships([*all_rels, *bridged])
        if depth == 0:
            rels = self._relationships_within_set(resolved_seeds, seed_keys, all_rels)
        else:
            rels = self._relationships_with_expansion(
                resolved_seeds, seed_keys, depth, all_rels
            )
        return filter_relationships(
            [self._canonicalize_relationship(rel) for rel in rels]
        )

    def _load_all_relationships(self) -> list[TableRelationship]:
        rows = self._db.fetchall(
            """
            SELECT tr.left_qualified, tr.right_qualified, tr.join_type, tr.condition_text,
                   tr.occurrence_index, tr.confidence,
                   COALESCE(
                       src.database_name || '.' || src.schema_name || '.' || src.object_name,
                       ''
                   ) AS source_qualified
            FROM table_relationship tr
            LEFT JOIN db_object src ON src.id = tr.source_object_id
            """
        )
        return [self._row_to_relationship(row) for row in rows]

    @staticmethod
    def _row_to_relationship(row: dict[str, Any]) -> TableRelationship:
        return TableRelationship(
            left_qualified=row["left_qualified"],
            right_qualified=row["right_qualified"],
            join_type=row["join_type"] or "UNKNOWN",
            condition_text=row["condition_text"],
            source_qualified=row["source_qualified"] or None,
            occurrence_index=row["occurrence_index"] or 1,
            confidence=row["confidence"] or "inferred",
        )

    def _fetch_relationships_for_table(
        self, table: str, all_rels: list[TableRelationship]
    ) -> list[TableRelationship]:
        table_fold = canonical_key(table)
        return [
            rel
            for rel in all_rels
            if canonical_key(rel.left_qualified) == table_fold
            or canonical_key(rel.right_qualified) == table_fold
        ]

    @staticmethod
    def _relationship_key(rel: TableRelationship) -> tuple[str, str, str, str, int]:
        left = canonical_key(rel.left_qualified)
        right = canonical_key(rel.right_qualified)
        ordered = (left, right) if left <= right else (right, left)
        return (
            ordered[0],
            ordered[1],
            (rel.join_type or "UNKNOWN").upper(),
            rel.condition_text or "",
            rel.occurrence_index or 1,
        )

    def _dedupe_relationships(
        self, rels: Iterable[TableRelationship]
    ) -> list[TableRelationship]:
        seen: dict[tuple[str, str, str, str, int], TableRelationship] = {}
        for rel in rels:
            key = self._relationship_key(rel)
            if key in seen:
                existing = seen[key]
                seen[key] = TableRelationship(
                    left_qualified=merge_case_variant(
                        existing.left_qualified,
                        rel.left_qualified,
                        case_sensitive=False,
                    ),
                    right_qualified=merge_case_variant(
                        existing.right_qualified,
                        rel.right_qualified,
                        case_sensitive=False,
                    ),
                    join_type=existing.join_type,
                    condition_text=existing.condition_text,
                    source_qualified=existing.source_qualified,
                    occurrence_index=existing.occurrence_index,
                    confidence=existing.confidence,
                )
                continue
            seen[key] = rel
        return list(seen.values())

    def _relationships_within_set(
        self,
        seeds: list[str],
        seed_keys: set[str],
        all_rels: list[TableRelationship],
    ) -> list[TableRelationship]:
        collected: list[TableRelationship] = []
        for table in seeds:
            for rel in self._fetch_relationships_for_table(table, all_rels):
                if canonical_key(rel.left_qualified) in seed_keys and canonical_key(
                    rel.right_qualified
                ) in seed_keys:
                    collected.append(rel)
        return self._dedupe_relationships(collected)

    def _relationships_with_expansion(
        self,
        seeds: list[str],
        seed_keys: set[str],
        depth: int,
        all_rels: list[TableRelationship],
    ) -> list[TableRelationship]:
        visited = set(seed_keys)
        frontier = list(seeds)
        collected: list[TableRelationship] = []

        for _ in range(depth):
            if not frontier:
                break
            next_frontier: list[str] = []
            for table in frontier:
                for rel in self._fetch_relationships_for_table(table, all_rels):
                    collected.append(rel)
                    for neighbor in (rel.left_qualified, rel.right_qualified):
                        neighbor_key = canonical_key(neighbor)
                        if neighbor_key not in visited:
                            visited.add(neighbor_key)
                            canonical_neighbor = self._canonicalize_qualified(neighbor)
                            next_frontier.append(canonical_neighbor)
            frontier = next_frontier

        return self._dedupe_relationships(collected)

    def clear_source_data(self, server_id: int) -> None:
        self._db.execute(
            """
            DELETE FROM table_relationship
            WHERE confidence = 'fk'
              AND left_qualified IN (
                SELECT o.database_name || '.' || o.schema_name || '.' || o.object_name
                FROM db_object o
                WHERE o.server_id = ?
              )
            """,
            (server_id,),
        )
        object_ids = self._db.fetchall(
            "SELECT id FROM db_object WHERE server_id = ?", (server_id,)
        )
        for row in object_ids:
            self._delete_object_cascade(int(row["id"]))

    def _delete_object_cascade(self, object_id: int) -> None:
        self._db.execute("DELETE FROM object_usage WHERE consumer_id = ?", (object_id,))
        self._db.execute(
            "DELETE FROM object_usage WHERE target_id = ?", (object_id,)
        )
        self._db.execute(
            "DELETE FROM table_relationship WHERE source_object_id = ?", (object_id,)
        )
        self._db.execute(
            "DELETE FROM table_relationship WHERE left_object_id = ?", (object_id,)
        )
        self._db.execute(
            "DELETE FROM table_relationship WHERE right_object_id = ?", (object_id,)
        )
        self._db.execute(
            "DELETE FROM foreign_key WHERE object_id = ? OR ref_object_id = ?",
            (object_id, object_id),
        )
        self._db.execute("DELETE FROM column_def WHERE object_id = ?", (object_id,))
        self._db.execute("DELETE FROM db_object WHERE id = ?", (object_id,))

    @staticmethod
    def _row_to_source(row: dict[str, Any] | None) -> SourceServer | None:
        if not row:
            return None
        return SourceServer(
            id=row["id"],
            name=row["name"],
            engine=row["engine"],
            host=row.get("host"),
            indexed_at=row.get("indexed_at"),
            collation=row.get("collation"),
            case_sensitive=bool(row.get("case_sensitive")),
        )

    @staticmethod
    def _row_to_object(row: dict[str, Any] | None) -> DbObject | None:
        if not row:
            return None
        return DbObject(
            id=row["id"],
            server_id=row["server_id"],
            database_name=row["database_name"],
            schema_name=row["schema_name"],
            object_name=row["object_name"],
            object_type=row["object_type"],
            definition=row.get("definition"),
            definition_hash=row.get("definition_hash"),
            indexed_at=row.get("indexed_at"),
            server_name=row.get("server_name"),
        )
