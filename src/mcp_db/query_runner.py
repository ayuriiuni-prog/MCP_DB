from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

import pyodbc
import psycopg
import sqlglot
import sqlglot.expressions as exp
import structlog

from mcp_db.config import AppConfig, QueryExecutionConfig, SourceConfig
from mcp_db.odbc_utils import build_sql_server_connection_string

logger = structlog.get_logger(__name__)

_FORBIDDEN_PATTERN = re.compile(
    r"\b(GO|EXEC(?:UTE)?|xp_|sp_executesql|OPENROWSET|OPENDATASOURCE|BULK\s+INSERT)\b",
    re.IGNORECASE,
)
_GLOBAL_TEMP_PATTERN = re.compile(r"##[\w\u0400-\u04FF]+", re.IGNORECASE)

_PERMANENT_DDL_TYPES = (exp.Alter, exp.TruncateTable, exp.Command)


class QueryValidationError(ValueError):
    pass


class QueryExecutionDisabledError(RuntimeError):
    pass


def resolve_source(config: AppConfig, source_name: str) -> SourceConfig:
    for source in config.sources:
        if source.name == source_name:
            return source
    raise ValueError(f"Source not found: {source_name}")


def validate_query_execution_config(config: AppConfig) -> list[str]:
    warnings: list[str] = []
    if config.query_execution.enabled and not config.server.api_key:
        warnings.append(
            "query_execution.enabled is true but server.api_key is empty; "
            "enable API key authentication before allowing live queries"
        )
    return warnings


def _dialect(engine: str) -> str:
    return "tsql" if engine == "mssql" else "postgres"


def _parse_statements(sql: str, *, engine: str) -> list[exp.Expression]:
    trimmed = sql.strip()
    if not trimmed:
        raise QueryValidationError("Empty query")
    if _FORBIDDEN_PATTERN.search(trimmed):
        raise QueryValidationError("Query contains forbidden keywords")
    if _GLOBAL_TEMP_PATTERN.search(trimmed):
        raise QueryValidationError("Global temp tables (##name) are not allowed")

    dialect = _dialect(engine)
    try:
        statements = sqlglot.parse(trimmed, read=dialect)
    except Exception as exc:  # noqa: BLE001
        raise QueryValidationError(f"SQL parse error: {exc}") from exc

    if not statements:
        raise QueryValidationError("Could not parse SQL")
    return statements


def _statement_sql(statement: exp.Expression, *, engine: str) -> str:
    return statement.sql(dialect=_dialect(engine))


def _is_mssql_local_temp_name(name: str) -> bool:
    return name.startswith("#") and not name.startswith("##")


def _create_is_session_temp(statement: exp.Create, *, engine: str) -> bool:
    rendered = statement.sql(dialect=_dialect(engine)).upper()
    if engine == "mssql":
        return "#" in rendered.split("TABLE", 1)[-1].split("(", 1)[0]
    return " TEMPORARY " in f" {rendered} " or " TEMP " in f" {rendered} "


def _drop_is_session_temp(
    statement: exp.Drop,
    *,
    engine: str,
    session_temps: set[str],
) -> bool:
    target = statement.this
    if isinstance(target, exp.Table):
        name = target.name
        if engine == "mssql":
            return _is_mssql_local_temp_name(name)
        return name.casefold() in session_temps
    rendered = statement.sql(dialect=_dialect(engine)).upper()
    if engine == "postgresql":
        return "TEMP" in rendered
    return "#" in rendered


def _table_is_session_temp(table: exp.Table, *, engine: str, session_temps: set[str]) -> bool:
    name = table.name
    if engine == "mssql":
        if _is_mssql_local_temp_name(name):
            return True
        if bool(table.args.get("temporary")):
            return name.casefold() in session_temps
        return name.casefold() in session_temps
    if bool(table.args.get("temporary")):
        return True
    return name.casefold() in session_temps


def _dml_target_names(statement: exp.Expression) -> list[str]:
    if isinstance(statement, (exp.Insert, exp.Update, exp.Delete)):
        table = statement.this
        if isinstance(table, exp.Table):
            return [table.name]
    if isinstance(statement, exp.Select):
        into = statement.args.get("into")
        if into is not None:
            into_sql = into.sql()
            match = re.search(r"#([\w\u0400-\u04FF]+)", into_sql, re.IGNORECASE)
            if match:
                return [f"#{match.group(1)}"]
            name = into_sql.replace("INTO", "").strip().split()[0]
            return [name.strip("#")]
    return []


def _register_session_temps(
    statement: exp.Expression,
    *,
    engine: str,
    session_temps: set[str],
) -> None:
    if isinstance(statement, exp.Create) and _create_is_session_temp(statement, engine=engine):
        if isinstance(statement.this, exp.Schema) and isinstance(statement.this.this, exp.Table):
            session_temps.add(statement.this.this.name.casefold())
        return
    for name in _dml_target_names(statement):
        if engine == "mssql" and _is_mssql_local_temp_name(name):
            session_temps.add(name.casefold())
        elif engine == "postgresql":
            session_temps.add(name.casefold())


def _dml_only_session_temps(
    statement: exp.Expression,
    *,
    engine: str,
    session_temps: set[str],
) -> bool:
    if isinstance(statement, (exp.Insert, exp.Update, exp.Delete)):
        table = statement.this
        if isinstance(table, exp.Table):
            return _table_is_session_temp(table, engine=engine, session_temps=session_temps)
    targets = _dml_target_names(statement)
    if not targets:
        return False
    for name in targets:
        if engine == "mssql":
            if not _is_mssql_local_temp_name(name) and name.casefold() not in session_temps:
                return False
        elif name.casefold() not in session_temps:
            return False
    return True


def _validate_statement(
    statement: exp.Expression,
    *,
    engine: str,
    read_only: bool,
    session_temps: set[str],
) -> None:
    if isinstance(statement, _PERMANENT_DDL_TYPES):
        raise QueryValidationError("DDL statements are not allowed")

    if isinstance(statement, exp.Create):
        if not _create_is_session_temp(statement, engine=engine):
            raise QueryValidationError("Only session temp tables may be created")
        _register_session_temps(statement, engine=engine, session_temps=session_temps)
        return

    if isinstance(statement, exp.Drop):
        if not _drop_is_session_temp(statement, engine=engine, session_temps=session_temps):
            raise QueryValidationError("Only session temp tables may be dropped")
        return

    if read_only:
        if _is_select_like(statement):
            _register_session_temps(statement, engine=engine, session_temps=session_temps)
            return
        if isinstance(statement, (exp.Insert, exp.Update, exp.Delete)):
            if _dml_only_session_temps(statement, engine=engine, session_temps=session_temps):
                _register_session_temps(statement, engine=engine, session_temps=session_temps)
                return
            raise QueryValidationError(
                "When read_only=true, DML is allowed only against session temp tables"
            )
        raise QueryValidationError(
            "When read_only=true, only SELECT and session temp table operations are allowed"
        )

    if isinstance(statement, (exp.Insert, exp.Update, exp.Delete)) or _is_select_like(statement):
        _register_session_temps(statement, engine=engine, session_temps=session_temps)
        return

    raise QueryValidationError("Unsupported statement type")


def prepare_query_batch(
    sql: str,
    *,
    engine: str,
    read_only: bool,
    allow_multiple_statements: bool,
    max_statements: int,
) -> list[str]:
    statements = _parse_statements(sql, engine=engine)
    if len(statements) > 1 and not allow_multiple_statements:
        raise QueryValidationError("Multiple SQL statements are disabled in configuration")
    if len(statements) > max_statements:
        raise QueryValidationError(f"At most {max_statements} statements are allowed per request")

    session_temps: set[str] = set()
    batch: list[str] = []
    for statement in statements:
        _validate_statement(
            statement,
            engine=engine,
            read_only=read_only,
            session_temps=session_temps,
        )
        batch.append(_statement_sql(statement, engine=engine))
    return batch


def validate_query(
    sql: str,
    *,
    engine: str,
    read_only: bool,
    allow_multiple_statements: bool = True,
    max_statements: int = 20,
) -> None:
    prepare_query_batch(
        sql,
        engine=engine,
        read_only=read_only,
        allow_multiple_statements=allow_multiple_statements,
        max_statements=max_statements,
    )


def _is_select_like(expression: exp.Expression) -> bool:
    if isinstance(expression, exp.Select):
        return True
    if isinstance(expression, exp.Union):
        return _is_select_like(expression.left) and _is_select_like(expression.right)
    if isinstance(expression, exp.Subquery):
        return _is_select_like(expression.this)
    if isinstance(expression, exp.With):
        return _is_select_like(expression.this)
    return False


def _serialize_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, memoryview):
        return bytes(value).hex()
    return str(value)


def _rows_to_dicts(columns: list[str], rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    return [{col: _serialize_value(val) for col, val in zip(columns, row, strict=True)} for row in rows]


def _empty_result(source: SourceConfig, *, statements_executed: int) -> dict[str, Any]:
    return {
        "source": source.name,
        "database": source.database,
        "engine": source.engine,
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "statements_executed": statements_executed,
    }


def _read_last_result_set(
    cursor: Any,
    *,
    source: SourceConfig,
    max_rows: int,
    statements_executed: int,
) -> dict[str, Any]:
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    truncated = False

    while True:
        if cursor.description:
            columns = [col[0] for col in cursor.description]
            fetched = cursor.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            rows = _rows_to_dicts(columns, fetched[:max_rows])
        if not cursor.nextset():
            break

    return {
        "source": source.name,
        "database": source.database,
        "engine": source.engine,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "statements_executed": statements_executed,
    }


def execute_query(
    source: SourceConfig,
    sql: str,
    *,
    options: QueryExecutionConfig,
    max_rows: int | None = None,
) -> dict[str, Any]:
    if not options.enabled:
        raise QueryExecutionDisabledError("Query execution is disabled in configuration")

    row_limit = max_rows if max_rows is not None else options.max_rows
    if row_limit < 1:
        raise QueryValidationError("max_rows must be at least 1")
    if row_limit > options.max_rows:
        row_limit = options.max_rows

    batch = prepare_query_batch(
        sql,
        engine=source.engine,
        read_only=options.read_only,
        allow_multiple_statements=options.allow_multiple_statements,
        max_statements=options.max_statements,
    )

    logger.info(
        "execute_query",
        source=source.name,
        database=source.database,
        engine=source.engine,
        read_only=options.read_only,
        max_rows=row_limit,
        statements=len(batch),
        sql_length=len(sql),
    )

    if source.engine == "mssql":
        return _execute_mssql(source, batch, max_rows=row_limit, timeout_sec=options.timeout_sec)
    if source.engine == "postgresql":
        return _execute_postgresql(source, batch, max_rows=row_limit, timeout_sec=options.timeout_sec)
    raise ValueError(f"Unsupported engine: {source.engine}")


def _execute_mssql(
    source: SourceConfig,
    statements: list[str],
    *,
    max_rows: int,
    timeout_sec: int,
) -> dict[str, Any]:
    conn_str = build_sql_server_connection_string(
        driver=source.driver,
        host=source.host,
        port=source.port,
        database=source.database,
        username=source.username,
        password=source.password,
        trust_server_certificate=source.options.trust_server_certificate,
    )
    conn = pyodbc.connect(conn_str, timeout=timeout_sec)
    conn.timeout = timeout_sec
    try:
        cursor = conn.cursor()
        for index, statement_sql in enumerate(statements):
            cursor.execute(statement_sql)
            is_last = index == len(statements) - 1
            if is_last:
                return _read_last_result_set(
                    cursor,
                    source=source,
                    max_rows=max_rows,
                    statements_executed=len(statements),
                )
            while cursor.nextset():
                pass
        return _empty_result(source, statements_executed=len(statements))
    finally:
        conn.close()


def _execute_postgresql(
    source: SourceConfig,
    statements: list[str],
    *,
    max_rows: int,
    timeout_sec: int,
) -> dict[str, Any]:
    conn = psycopg.connect(
        host=source.host,
        port=source.port,
        dbname=source.database,
        user=source.username,
        password=source.password,
        connect_timeout=timeout_sec,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SET statement_timeout = %s", (timeout_sec * 1000,))
            for index, statement_sql in enumerate(statements):
                cursor.execute(statement_sql)
                is_last = index == len(statements) - 1
                if is_last:
                    if cursor.description is None:
                        return _empty_result(source, statements_executed=len(statements))
                    columns = [desc.name for desc in cursor.description]
                    fetched = cursor.fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    rows = _rows_to_dicts(columns, fetched[:max_rows])
                    return {
                        "source": source.name,
                        "database": source.database,
                        "engine": source.engine,
                        "columns": columns,
                        "rows": rows,
                        "row_count": len(rows),
                        "truncated": truncated,
                        "statements_executed": len(statements),
                    }
        return _empty_result(source, statements_executed=len(statements))
    finally:
        conn.close()
