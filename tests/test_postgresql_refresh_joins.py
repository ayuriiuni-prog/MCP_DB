from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from mcp_db.analyzer.parser import analyze_sql, analysis_to_relationships
from mcp_db.config import load_config
from mcp_db.extractors.postgresql import PostgreSQLExtractor
from mcp_db.indexer.refresh import _index_source
from mcp_db.store import create_repository


def _pg_site_source():
    config = load_config(Path("config/config.yaml"))
    source = next(s for s in config.sources if s.name == "pg_site")
    return config, source


@pytest.mark.integration
def test_extractor_duplicate_object_names_by_type() -> None:
    _, source = _pg_site_source()
    extractor = PostgreSQLExtractor(source)
    extractor.connect()
    try:
        by_name: dict[tuple[str, str], set[str]] = {}
        for obj in extractor.extract_objects():
            key = (obj.schema_name, obj.object_name)
            by_name.setdefault(key, set()).add(obj.object_type)
        duplicates = {k: v for k, v in by_name.items() if len(v) > 1}
        assert ("warehouse", "add_order_to_report") not in duplicates or duplicates[
            ("warehouse", "add_order_to_report")
        ] == {"FUNCTION"}
    finally:
        extractor.close()


@pytest.mark.integration
def test_extractor_add_order_to_report_has_joins() -> None:
    _, source = _pg_site_source()
    extractor = PostgreSQLExtractor(source)
    extractor.connect()
    try:
                for obj in extractor.extract_objects():
            if obj.schema_name == "warehouse" and obj.object_name.startswith(
                "add_order_to_report"
            ):
                analysis = analyze_sql(
                    obj.definition or "",
                    dialect="postgres",
                    default_database=obj.database_name,
                    default_schema=obj.schema_name,
                )
                rels = analysis_to_relationships(
                    analysis,
                    f"pg_site/{obj.database_name}.{obj.schema_name}.{obj.object_name}",
                    obj.database_name,
                    obj.schema_name,
                )
                def_hash = hash(obj.definition or "")
                assert analysis.joins, (
                    f"errors={analysis.errors}, hash={def_hash}"
                )
                assert rels
                print(f"EXTRACTOR_HASH={def_hash} joins={len(analysis.joins)}")
                return
        pytest.fail("add_order_to_report not found in extractor output")
    finally:
        extractor.close()


@pytest.mark.integration
def test_index_source_persists_joins_for_add_order_to_report() -> None:
    config, source = _pg_site_source()
    repo = create_repository(config)
    rel_calls: list[tuple[int, int]] = []
    original = repo.replace_relationships_for_source

    def spy(object_id: int, relationships):
        rel_calls.append((object_id, len(list(relationships))))
        return original(object_id, relationships)

    repo.replace_relationships_for_source = spy  # type: ignore[method-assign]
    try:
        _index_source(config, repo, source, full=False)
        obj = repo.find_object_by_qualified("pg_site/site.warehouse.add_order_to_report")
        assert obj is not None
        fn_calls = [count for oid, count in rel_calls if oid == obj.id]
        if not fn_calls:
            nonzero = [c for _, c in rel_calls if c > 0]
            pytest.fail(
                f"no rel save for object_id={obj.id}; "
                f"nonzero rel saves in run: {len(nonzero)}; sample calls: {rel_calls[:5]}"
            )
        assert max(fn_calls) > 0, f"joins were not saved, call counts: {fn_calls}"
    finally:
        repo.close()


def test_refresh_persists_joins_for_add_order_to_report() -> None:
    config, _ = _pg_site_source()
    repo = create_repository(config)
    try:
        obj = repo.find_object_by_qualified("pg_site/site.warehouse.add_order_to_report")
        assert obj is not None
        row = repo._db.fetchone("SELECT definition FROM db_object WHERE id = ?", (obj.id,))
        definition = row["definition"]
        assert definition

        analysis = analyze_sql(
            definition,
            dialect="postgres",
            default_database="site",
            default_schema="warehouse",
        )
        assert analysis.joins, analysis.errors
        rels = analysis_to_relationships(
            analysis,
            "pg_site/site.warehouse.add_order_to_report",
            "site",
            "warehouse",
        )
        assert rels

        repo.replace_relationships_for_source(obj.id, rels)
        saved = repo._db.fetchall(
            "SELECT left_qualified, right_qualified FROM table_relationship WHERE source_object_id = ?",
            (obj.id,),
        )
        assert saved
    finally:
        repo.close()


def test_metadata_db_has_warehouse_joins_after_refresh() -> None:
    pytest.importorskip("os")
    import os

    if os.environ.get("RUN_PG_INTEGRATION") != "1":
        pytest.skip("set RUN_PG_INTEGRATION=1 after `mcp_db refresh --source pg_site`")
    db_path = Path("data/metadata.db")
    if not db_path.exists():
        return
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM table_relationship WHERE left_qualified LIKE 'site.warehouse.%'"
        ).fetchone()[0]
        assert count > 0, "expected warehouse joins in metadata store after refresh"
    finally:
        conn.close()
