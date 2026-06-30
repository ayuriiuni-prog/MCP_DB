from __future__ import annotations

import pytest

from mcp_db.config import AppConfig, QueryExecutionConfig, ServerConfig
from mcp_db.query_runner import (
    QueryExecutionDisabledError,
    QueryValidationError,
    execute_query,
    prepare_query_batch,
    validate_query,
    validate_query_execution_config,
)


def test_validate_select_mssql() -> None:
    validate_query("SELECT id FROM dbo.orders", engine="mssql", read_only=True)


def test_validate_select_postgres() -> None:
    validate_query(
        "SELECT o.id FROM warehouse.orders o JOIN warehouse.reports r ON r.id = o.reports_id",
        engine="postgresql",
        read_only=True,
    )


def test_reject_insert_when_read_only() -> None:
    with pytest.raises(QueryValidationError, match="session temp"):
        validate_query("INSERT INTO dbo.t VALUES (1)", engine="mssql", read_only=True)


def test_reject_exec() -> None:
    with pytest.raises(QueryValidationError, match="forbidden"):
        validate_query("EXEC sp_help", engine="mssql", read_only=True)


def test_allow_multiple_statements() -> None:
    batch = prepare_query_batch(
        "SELECT 1; SELECT 2",
        engine="postgresql",
        read_only=True,
        allow_multiple_statements=True,
        max_statements=20,
    )
    assert len(batch) == 2


def test_reject_multiple_when_disabled() -> None:
    with pytest.raises(QueryValidationError, match="disabled"):
        prepare_query_batch(
            "SELECT 1; SELECT 2",
            engine="postgresql",
            read_only=True,
            allow_multiple_statements=False,
            max_statements=20,
        )


def test_mssql_temp_table_batch_read_only() -> None:
    sql = """
    CREATE TABLE #tmp (id int);
    INSERT INTO #tmp SELECT 1;
    SELECT * FROM #tmp;
    """
    batch = prepare_query_batch(
        sql,
        engine="mssql",
        read_only=True,
        allow_multiple_statements=True,
        max_statements=20,
    )
    assert len(batch) == 3


def test_postgres_temp_table_batch_read_only() -> None:
    sql = """
    CREATE TEMP TABLE tmp (id int);
    INSERT INTO tmp SELECT 1;
    SELECT * FROM tmp;
    """
    batch = prepare_query_batch(
        sql,
        engine="postgresql",
        read_only=True,
        allow_multiple_statements=True,
        max_statements=20,
    )
    assert len(batch) == 3


def test_reject_global_temp_table() -> None:
    with pytest.raises(QueryValidationError, match="Global temp"):
        validate_query("SELECT * FROM ##shared", engine="mssql", read_only=True)


def test_reject_permanent_create() -> None:
    with pytest.raises(QueryValidationError, match="session temp"):
        validate_query("CREATE TABLE dbo.t (id int)", engine="mssql", read_only=True)


def test_reject_ddl_even_when_not_read_only() -> None:
    with pytest.raises(QueryValidationError, match="session temp"):
        validate_query("DROP TABLE dbo.t", engine="mssql", read_only=False)


def test_execute_query_disabled() -> None:
    from mcp_db.config import SourceConfig

    source = SourceConfig(
        name="x",
        engine="postgresql",
        host="h",
        port=5432,
        database="d",
    )
    with pytest.raises(QueryExecutionDisabledError):
        execute_query(
            source,
            "SELECT 1",
            options=QueryExecutionConfig(enabled=False),
        )


def test_config_warning_without_api_key() -> None:
    config = AppConfig(
        server=ServerConfig(api_key=""),
        query_execution=QueryExecutionConfig(enabled=True),
    )
    warnings = validate_query_execution_config(config)
    assert warnings
    assert "api_key" in warnings[0]


def test_allow_trailing_semicolon() -> None:
    validate_query("SELECT 1;", engine="postgresql", read_only=True)
