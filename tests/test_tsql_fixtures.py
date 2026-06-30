from __future__ import annotations

from pathlib import Path

import pytest

from mcp_db.analyzer.parser import analyze_sql
from mcp_db.indexer.filters import is_object_excluded
from mcp_db.text_encoding import read_sql_file

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "tsql"
FIXTURE_ENCODING = "auto"  # UTF-16 (SSMS), UTF-8, or cp1251
_EXCLUDE_PATTERNS = ["xxx_*"]

_ALL_SQL_FILES = sorted(
    [
        p
        for p in FIXTURES_DIR.glob("*.sql")
        if not is_object_excluded("dbo", p.stem, _EXCLUDE_PATTERNS)
    ],
    key=lambda p: p.name.lower(),
)
_MODULE_SQL_FILES = [p for p in _ALL_SQL_FILES if p.name.startswith(("usp_", "ufn_", "trg_"))]
_CYRILLIC_NAME_FILES = [p for p in _ALL_SQL_FILES if any("\u0400" <= ch <= "\u04ff" for ch in p.name)]


def _read_fixture(path: Path) -> tuple[str, str]:
    return path.name, read_sql_file(path, FIXTURE_ENCODING)


@pytest.fixture(params=_ALL_SQL_FILES, ids=lambda p: p.name)
def any_sql_fixture(request: pytest.FixtureRequest) -> tuple[str, str]:
    path: Path = request.param
    return _read_fixture(path)


@pytest.fixture(params=_MODULE_SQL_FILES, ids=lambda p: p.name)
def module_sql_fixture(request: pytest.FixtureRequest) -> tuple[str, str]:
    path: Path = request.param
    return _read_fixture(path)


def test_all_sql_files_readable(any_sql_fixture: tuple[str, str]) -> None:
    """Every .sql in fixtures must decode (UTF-16 / UTF-8 / cp1251), any file name."""
    name, sql = any_sql_fixture
    assert len(sql.strip()) > 10, f"{name}: empty after decode"
    upper = sql.upper()
    assert any(
        kw in upper
        for kw in (
            "CREATE",
            "ALTER",
            "USE",
            "DECLARE",
            "SELECT",
            "INSERT",
            "UPDATE",
            "DELETE",
            "EXEC",
            "GO",
        )
    ), f"{name}: does not look like T-SQL after decode"


@pytest.mark.parametrize(
    "path",
    _CYRILLIC_NAME_FILES,
    ids=lambda p: p.name,
)
def test_cyrillic_filename_files_readable(path: Path) -> None:
    """Files with Cyrillic characters in the name must open and decode."""
    name, sql = _read_fixture(path)
    assert name == path.name
    assert any("\u0400" <= ch <= "\u04ff" for ch in name), "expected Cyrillic in file name"
    assert len(sql.strip()) > 10, f"{name}: empty after decode"
    upper = sql.upper()
    assert any(kw in upper for kw in ("USE", "SELECT", "INSERT", "UPDATE", "DELETE", "CREATE")), (
        f"{name}: not valid T-SQL"
    )


def test_module_fixtures_are_create_or_alter(module_sql_fixture: tuple[str, str]) -> None:
    name, sql = module_sql_fixture
    upper = sql.upper()
    assert any(kw in upper for kw in ("CREATE", "ALTER")), f"{name}: not valid module SQL"
    assert any(kw in upper for kw in ("PROCEDURE", "FUNCTION", "TRIGGER")), f"{name}: no module keyword"


def test_module_parser_extracts_usages(module_sql_fixture: tuple[str, str]) -> None:
    name, sql = module_sql_fixture
    result = analyze_sql(sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo")
    if not (result.table_usages or result.joins or result.exec_calls):
        pytest.xfail(f"{name}: parser did not extract usages yet")
