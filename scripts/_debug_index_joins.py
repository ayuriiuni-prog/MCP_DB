"""Debug join persistence during partial _index_source simulation."""
from __future__ import annotations

import hashlib
from pathlib import Path

from mcp_db.analyzer.parser import analysis_to_relationships, analysis_to_usages, analyze_sql
from mcp_db.config import load_config
from mcp_db.extractors.postgresql import PostgreSQLExtractor
from mcp_db.indexer.filters import should_index_object
from mcp_db.indexer.refresh import _hash_definition, _index_source, _resolve_case_sensitive
from mcp_db.store import create_repository


def simulate_until_target() -> None:
    config = load_config(Path("config/config.yaml"))
    source = next(s for s in config.sources if s.name == "pg_site")
    repo = create_repository(config)
    ext = PostgreSQLExtractor(source)
    ext.connect()
    collation, case_sensitive = _resolve_case_sensitive(source, ext)
    server_id = repo.upsert_source(
        source.name, source.engine, source.host, collation=collation, case_sensitive=case_sensitive
    )
    dialect = "postgres"
    default_schema = source.options.default_schema
    n = 0
    for obj in ext.extract_objects():
        if not should_index_object(obj.schema_name, obj.object_name, config.indexer):
            continue
        n += 1
        definition_hash = _hash_definition(obj.definition)
        object_id = repo.upsert_object(
            server_id=server_id,
            database_name=obj.database_name,
            schema_name=obj.schema_name,
            object_name=obj.object_name,
            object_type=obj.object_type,
            definition=obj.definition,
            definition_hash=definition_hash,
        )
        repo.replace_columns(object_id, obj.columns)
        if obj.definition:
            object_schema = obj.schema_name if dialect == "postgres" else default_schema
            analysis = analyze_sql(
                obj.definition,
                dialect=dialect,
                default_database=obj.database_name,
                default_schema=object_schema,
                case_sensitive=case_sensitive,
            )
            consumer_q = f"{source.name}/{obj.database_name}.{obj.schema_name}.{obj.object_name}"
            usages = analysis_to_usages(
                analysis, consumer_q, obj.database_name, object_schema, case_sensitive=case_sensitive
            )
            rels = analysis_to_relationships(
                analysis, consumer_q, obj.database_name, object_schema, case_sensitive=case_sensitive
            )
            repo.replace_usages(object_id, usages)
            repo.replace_relationships_for_source(object_id, rels)
            if obj.schema_name == "warehouse" and obj.object_name.startswith("add_order_to_report"):
                saved = repo._db.fetchone(
                    "SELECT COUNT(*) AS c FROM table_relationship WHERE source_object_id = ?",
                    (object_id,),
                )["c"]
                print(
                    f"TARGET at #{n}: joins={len(analysis.joins)} rels={len(rels)} saved={saved} id={object_id}"
                )
                break
    ext.close()
    repo.close()


def spy_full_index() -> None:
    config = load_config(Path("config/config.yaml"))
    source = next(s for s in config.sources if s.name == "pg_site")
    repo = create_repository(config)
    events: list[tuple[str, int, int, int]] = []
    orig = repo.replace_relationships_for_source

    def spy(object_id: int, relationships):
        rels = list(relationships)
        row = repo._db.fetchone(
            "SELECT object_name, schema_name FROM db_object WHERE id = ?", (object_id,)
        )
        name = row["object_name"] if row else str(object_id)
        if row and row["schema_name"] == "warehouse" and "add_order_to_report" in name:
            events.append((name, object_id, len(rels), len(rels)))
        result = orig(object_id, rels)
        if events and events[-1][1] == object_id:
            saved = repo._db.fetchone(
                "SELECT COUNT(*) AS c FROM table_relationship WHERE source_object_id = ?",
                (object_id,),
            )["c"]
            events[-1] = (name, object_id, len(rels), saved)
        return result

    repo.replace_relationships_for_source = spy  # type: ignore[method-assign]
    try:
        _index_source(config, repo, source, full=False)
        for ev in events:
            print(f"FULL INDEX: name={ev[0]!r} id={ev[1]} rels_in={ev[2]} saved_after={ev[3]}")
    finally:
        repo.close()


if __name__ == "__main__":
    print("=== simulate_until_target ===")
    simulate_until_target()
    print("=== spy_full_index ===")
    spy_full_index()
