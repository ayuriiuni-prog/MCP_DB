from __future__ import annotations

from pathlib import Path

import pytest

from mcp_db.analyzer.parser import analyze_sql
from mcp_db.text_encoding import read_sql_file

FIXTURE = Path(__file__).parent / "fixtures" / "tsql" / "usp_TmpTable2Excel.sql"


@pytest.fixture
def tmp_table_sql() -> str:
    if not FIXTURE.exists():
        pytest.skip("fixture not available")
    return read_sql_file(FIXTURE, "auto")


def test_failed_fragment_recorded(tmp_table_sql: str) -> None:
    result = analyze_sql(
        tmp_table_sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo"
    )
    assert result.errors
    assert result.failed_fragments
    frag = result.failed_fragments[0]
    assert frag.preview
    assert frag.error.startswith("sqlglot")
    assert frag.regex_tables
    assert frag.fallback_added


def test_failed_fragment_format_for_logging(tmp_table_sql: str) -> None:
    from mcp_db.indexer.refresh import _format_failed_fragments

    result = analyze_sql(
        tmp_table_sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo"
    )
    formatted = _format_failed_fragments(result.failed_fragments)
    assert formatted
    item = formatted[0]
    assert "preview" in item
    assert "error" in item
    assert "regex_tables" in item
    assert "fallback_added" in item
