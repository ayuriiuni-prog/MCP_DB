from __future__ import annotations

from pathlib import Path

import pytest

from mcp_db.analyzer.parser import analyze_sql, analysis_to_relationships
from mcp_db.config import load_config
from mcp_db.store import create_repository

SQL2ER_DIR = Path(__file__).resolve().parents[2] / "SQL2ER"


@pytest.fixture
def q1_sql() -> str:
    path = SQL2ER_DIR / "Q1.sql"
    if not path.exists():
        pytest.skip("SQL2ER examples not available")
    return path.read_text(encoding="utf-8")


def test_preprocess_and_parse_q1_tables(q1_sql: str) -> None:
    result = analyze_sql(q1_sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo")
    tables = {t[0] for t in result.table_usages}
    assert "GBD_SQL.dbo.Приход" in tables
    assert "GBD_SQL.dbo.Клиенты" in tables
    assert "GBD_SQL.dbo.Документы" in tables
    assert len(result.joins) >= 5


def test_q1_relationships(q1_sql: str) -> None:
    result = analyze_sql(q1_sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo")
    rels = analysis_to_relationships(
        result,
        source_qualified="query/Q1",
        default_database="GBD_SQL",
        default_schema="dbo",
    )
    pairs = {(r.left_qualified, r.right_qualified) for r in rels}
    assert ("GBD_SQL.dbo.Приход", "GBD_SQL.dbo.Клиенты") in pairs or (
        "GBD_SQL.dbo.Клиенты",
        "GBD_SQL.dbo.Приход",
    ) in pairs


def test_repository_sqlite(tmp_path) -> None:
    cfg_path = tmp_path / "config.yaml"
    db_path = tmp_path / "meta.db"
    cfg_path.write_text(
        f"""
metadata_store:
  driver: sqlite
  sqlite_path: {db_path.as_posix()}
sources: []
""",
        encoding="utf-8",
    )
    config = load_config(cfg_path)
    repo = create_repository(config)
    try:
        sid = repo.upsert_source("test", "mssql", "localhost")
        oid = repo.upsert_object(
            sid, "GBD_SQL", "dbo", "Приход", "TABLE", None, None
        )
        assert oid > 0
        found = repo.find_object_by_qualified("test/GBD_SQL.dbo.Приход")
        assert found is not None
        assert found.object_name == "Приход"
    finally:
        repo.close()
