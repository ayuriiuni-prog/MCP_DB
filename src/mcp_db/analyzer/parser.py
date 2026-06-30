from __future__ import annotations

import re
from collections import defaultdict

import sqlglot
import sqlglot.expressions as exp
from sql_metadata import Parser as SqlMetadataParser

from mcp_db.analyzer.preprocessor import AnalysisResult, ParseFailure, fragment_preview, preprocess_tsql
from mcp_db.analyzer.tsql_dml import (
    extract_exec_calls_regex,
    extract_table_refs_regex,
    extract_trigger_target_table,
    is_module_definition,
    strip_tsql_comments,
    _DML_HEAD_RE,
)
from mcp_db.analyzer.names import (
    is_temp_table,
    merge_case_variant,
    normalize_qualified,
    _should_skip_object,
)
from mcp_db.analyzer.tsql_joins import extract_joins_regex
from mcp_db.analyzer.join_conditions import is_spurious_self_relationship, is_valid_join_condition
from mcp_db.store.models import ObjectUsage, TableRelationship

_ACTION_MAP = {
    exp.Select: "SELECT",
    exp.Insert: "INSERT",
    exp.Update: "UPDATE",
    exp.Delete: "DELETE",
    exp.Merge: "MERGE",
}

_FRAGMENT_PREVIEW_LEN = 400


def analyze_sql(
    sql: str,
    *,
    dialect: str = "tsql",
    default_database: str = "",
    default_schema: str = "dbo",
    case_sensitive: bool = False,
) -> AnalysisResult:
    if dialect == "postgres":
        from mcp_db.analyzer.pglast_analyzer import analyze_postgres_sql

        return _dedupe_result(
            analyze_postgres_sql(
                sql,
                default_database=default_database,
                default_schema=default_schema,
                case_sensitive=case_sensitive,
            ),
            case_sensitive=case_sensitive,
        )

    result = AnalysisResult()
    is_module = dialect == "tsql" and is_module_definition(sql)
    module_regex_usages: list[tuple[str, str, int]] = []
    trigger_refs: list[tuple[str, str, int]] = []

    if is_module:
        trigger_table = extract_trigger_target_table(sql)
        if trigger_table:
            qualified = normalize_qualified(
                trigger_table,
                default_database,
                default_schema,
                case_sensitive=case_sensitive,
            )
            trigger_refs.append((qualified, "REFERENCES", 1))

        from mcp_db.analyzer.tsql_refs import extract_table_refs_deduped

        module_regex_usages = extract_table_refs_deduped(
            sql,
            default_database,
            default_schema,
            case_sensitive=case_sensitive,
        )

        for idx, target in enumerate(extract_exec_calls_regex(sql), start=1):
            result.exec_calls.append(
                (
                    normalize_qualified(
                        target, default_database, default_schema, case_sensitive=case_sensitive
                    ),
                    idx,
                )
            )

    statements = preprocess_tsql(sql) if dialect == "tsql" else [sql]

    for statement in statements:
        _analyze_statement(
            statement,
            dialect=dialect,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
            collect_table_usages=not is_module or not module_regex_usages,
        )

    if is_module:
        if module_regex_usages:
            result.table_usages = trigger_refs + module_regex_usages
        elif trigger_refs:
            result.table_usages = trigger_refs + result.table_usages
    elif dialect == "tsql" and not result.table_usages and not result.joins:
        _regex_fallback_all(
            sql, default_database, default_schema, result, case_sensitive=case_sensitive
        )

    if dialect == "tsql":
        _finalize_tsql_joins(
            sql,
            result,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
        )

    return _dedupe_result(result, case_sensitive=case_sensitive)


def _finalize_tsql_joins(
    sql: str,
    result: AnalysisResult,
    *,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> None:
    _supplement_joins_from_regex(
        sql,
        default_database=default_database,
        default_schema=default_schema,
        case_sensitive=case_sensitive,
        result=result,
        join_counter=len(result.joins),
    )


def analysis_to_usages(
    result: AnalysisResult,
    consumer_qualified: str,
    default_database: str,
    default_schema: str,
    *,
    case_sensitive: bool = False,
) -> list[ObjectUsage]:
    usages: list[ObjectUsage] = []
    for qualified, action, occurrence in result.table_usages:
        usages.append(
            ObjectUsage(
                consumer_qualified=consumer_qualified,
                target_qualified=normalize_qualified(
                    qualified,
                    default_database,
                    default_schema,
                    case_sensitive=case_sensitive,
                ),
                action_type=action,
                occurrence_index=occurrence,
            )
        )
    for target, occurrence in result.exec_calls:
        usages.append(
            ObjectUsage(
                consumer_qualified=consumer_qualified,
                target_qualified=normalize_qualified(
                    target, default_database, default_schema, case_sensitive=case_sensitive
                ),
                action_type="EXEC",
                occurrence_index=occurrence,
            )
        )
    return usages


def analysis_to_relationships(
    result: AnalysisResult,
    source_qualified: str,
    default_database: str,
    default_schema: str,
    *,
    case_sensitive: bool = False,
) -> list[TableRelationship]:
    rels: list[TableRelationship] = []
    for left, right, join_type, condition, occurrence in result.joins:
        if _is_pseudo_table(left) or _is_pseudo_table(right):
            continue
        if not is_valid_join_condition(condition):
            continue
        left_n = normalize_qualified(
            left, default_database, default_schema, case_sensitive=case_sensitive
        )
        right_n = normalize_qualified(
            right, default_database, default_schema, case_sensitive=case_sensitive
        )
        if not case_sensitive and left_n.casefold() == right_n.casefold():
            unified = merge_case_variant(left_n, right_n, case_sensitive=False)
            left_n = right_n = unified
        candidate = TableRelationship(
            left_qualified=left_n,
            right_qualified=right_n,
            join_type=join_type,
            condition_text=condition,
            source_qualified=source_qualified,
            occurrence_index=occurrence,
        )
        if is_spurious_self_relationship(candidate, case_sensitive=case_sensitive):
            continue
        rels.append(candidate)
    return rels


def _is_pseudo_table(qualified: str) -> bool:
    obj = qualified.split(".")[-1]
    if is_temp_table(obj):
        return False
    return _should_skip_object(obj)


def _supplement_joins_from_regex(
    sql: str,
    *,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
    result: AnalysisResult,
    join_counter: int,
) -> None:
    existing = {
        (
            a.casefold() if not case_sensitive else a,
            b.casefold() if not case_sensitive else b,
            j.upper(),
            (c or "").casefold() if not case_sensitive else (c or ""),
        )
        for a, b, j, c, _ in result.joins
    }
    for left, right, join_type, condition in extract_joins_regex(
        sql,
        default_database,
        default_schema,
        case_sensitive=case_sensitive,
    ):
        key = (
            left.casefold() if not case_sensitive else left,
            right.casefold() if not case_sensitive else right,
            join_type.upper(),
            (condition or "").casefold() if not case_sensitive else (condition or ""),
        )
        if key in existing:
            continue
        join_counter += 1
        result.joins.append((left, right, join_type, condition, join_counter))
        existing.add(key)


def _analyze_statement(
    sql: str,
    *,
    dialect: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
    result: AnalysisResult,
    collect_table_usages: bool = True,
) -> None:
    if len(sql.strip()) < 15:
        return
    stripped = strip_tsql_comments(sql).strip()
    if not _DML_HEAD_RE.match(stripped) and not stripped.upper().startswith("EXEC"):
        return
    try:
        expressions = sqlglot.parse(sql, read=dialect)
    except Exception as exc:  # noqa: BLE001
        error = f"sqlglot parse error: {exc}"
        result.errors.append(error)
        _record_failure_and_fallback(
            sql, error, dialect, default_database, default_schema, result, case_sensitive
        )
        return

    if not expressions or all(e is None for e in expressions):
        error = "sqlglot parse error: empty AST"
        result.errors.append(error)
        _record_failure_and_fallback(
            sql, error, dialect, default_database, default_schema, result, case_sensitive
        )
        return

    action_counters: dict[tuple[str, str], int] = defaultdict(int)
    join_counter = 0

    for expression in expressions:
        if expression is None:
            continue

        alias_map = _build_alias_map(expression, default_database, default_schema)

        for table in expression.find_all(exp.Table):
            table_name = _table_name(table, default_database, default_schema)
            if not table_name:
                continue
            action = _find_action(table)
            if collect_table_usages:
                action_counters[(table_name, action)] += 1
                result.table_usages.append(
                    (table_name, action, action_counters[(table_name, action)])
                )

        for join in expression.find_all(exp.Join):
            join_counter += 1
            right = join.this
            right_name = None
            if isinstance(right, exp.Table):
                right_name = _table_name(right, default_database, default_schema)
            elif isinstance(right, exp.Alias) and isinstance(right.this, exp.Table):
                right_name = _table_name(right.this, default_database, default_schema)

            if not right_name or _is_pseudo_table(right_name):
                continue

            left_name, paired_right = _tables_from_join_condition(
                join, alias_map, right_name
            )
            if left_name and paired_right and not _is_pseudo_table(left_name):
                join_type = (join.side or join.kind or "INNER").upper()
                if join_type == "LEFT":
                    join_type = "LEFT"
                elif join_type not in ("INNER", "LEFT", "RIGHT", "FULL", "CROSS"):
                    join_type = (join.kind or "INNER").upper()
                condition = join.args.get("on")
                cond_text = condition.sql(dialect=dialect) if condition else None
                if is_valid_join_condition(cond_text):
                    result.joins.append(
                        (left_name, paired_right, join_type, cond_text, join_counter)
                    )

        _supplement_joins_from_regex(
            sql,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
            join_counter=join_counter,
        )

        sql_text = expression.sql(dialect=dialect)
        for match in re.finditer(r"\b(?:EXEC|EXECUTE)\s+([^\s;]+)", sql_text, re.IGNORECASE):
            target = normalize_qualified(
                match.group(1), default_database, default_schema, case_sensitive=case_sensitive
            )
            result.exec_calls.append((target, len(result.exec_calls) + 1))


def _build_alias_map(
    expression: exp.Expression,
    default_database: str,
    default_schema: str,
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for table in expression.find_all(exp.Table):
        qualified = _table_name(table, default_database, default_schema)
        if not qualified:
            continue
        alias = table.alias_or_name
        if table.alias:
            mapping[table.alias.lower()] = qualified
        if alias:
            mapping[str(alias).lower()] = qualified
        mapping[qualified.split(".")[-1].lower()] = qualified
    return mapping


def _tables_from_join_condition(
    join: exp.Join,
    alias_map: dict[str, str],
    right_name: str,
) -> tuple[str | None, str | None]:
    condition = join.args.get("on")
    tables_in_on: list[str] = []
    seen: set[str] = set()
    if condition:
        for col in condition.find_all(exp.Column):
            alias = (col.table or "").lower()
            if alias and alias in alias_map:
                qualified = alias_map[alias]
                if qualified not in seen and not _is_pseudo_table(qualified):
                    seen.add(qualified)
                    tables_in_on.append(qualified)
    if right_name not in seen:
        tables_in_on.append(right_name)
    if len(tables_in_on) >= 2:
        return tables_in_on[0], tables_in_on[1]
    if len(tables_in_on) == 1:
        return tables_in_on[0], right_name
    return None, None


def _record_failure_and_fallback(
    sql: str,
    error: str,
    dialect: str,
    default_database: str,
    default_schema: str,
    result: AnalysisResult,
    case_sensitive: bool,
) -> None:
    regex_tables = sorted(
        {
            normalize_qualified(q, default_database, default_schema, case_sensitive=case_sensitive)
            for q, _ in extract_table_refs_regex(
                sql, default_database, default_schema, case_sensitive=case_sensitive
            )
        }
    )
    regex_execs = [
        normalize_qualified(t, default_database, default_schema, case_sensitive=case_sensitive)
        for t in extract_exec_calls_regex(sql)
    ]
    before = (
        len(result.table_usages),
        len(result.exec_calls),
        len(result.joins),
    )
    _fallback_metadata(sql, default_database, default_schema, result, case_sensitive)
    after = (
        len(result.table_usages),
        len(result.exec_calls),
        len(result.joins),
    )
    result.failed_fragments.append(
        ParseFailure(
            preview=fragment_preview(sql),
            error=error,
            regex_tables=regex_tables,
            regex_execs=regex_execs,
            fallback_added=after != before,
        )
    )


def _fallback_metadata(
    sql: str,
    default_database: str,
    default_schema: str,
    result: AnalysisResult,
    case_sensitive: bool,
) -> None:
    _regex_fallback_all(sql, default_database, default_schema, result, case_sensitive)
    if result.table_usages:
        return
    try:
        tables = SqlMetadataParser(sql).tables
    except Exception as exc:  # noqa: BLE001
        meta_error = f"sql-metadata error: {exc}"
        result.errors.append(meta_error)
        if not any(f.preview == fragment_preview(sql) for f in result.failed_fragments):
            result.failed_fragments.append(
                ParseFailure(
                    preview=fragment_preview(sql),
                    error=meta_error,
                    regex_tables=sorted(
                        {
                            normalize_qualified(
                                q,
                                default_database,
                                default_schema,
                                case_sensitive=case_sensitive,
                            )
                            for q, _ in extract_table_refs_regex(
                                sql,
                                default_database,
                                default_schema,
                                case_sensitive=case_sensitive,
                            )
                        }
                    ),
                    regex_execs=[
                        normalize_qualified(
                            t, default_database, default_schema, case_sensitive=case_sensitive
                        )
                        for t in extract_exec_calls_regex(sql)
                    ],
                    fallback_added=False,
                )
            )
        return
    for idx, table in enumerate(tables, start=1):
        qualified = normalize_qualified(
            table, default_database, default_schema, case_sensitive=case_sensitive
        )
        result.table_usages.append((qualified, "SELECT", idx))


def _regex_fallback_all(
    sql: str,
    default_database: str,
    default_schema: str,
    result: AnalysisResult,
    case_sensitive: bool,
) -> None:
    counters: dict[tuple[str, str], int] = defaultdict(int)
    for qualified, action in extract_table_refs_regex(
        sql, default_database, default_schema, case_sensitive=case_sensitive
    ):
        q = normalize_qualified(qualified, default_database, default_schema, case_sensitive=case_sensitive)
        counters[(q, action)] += 1
        result.table_usages.append((q, action, counters[(q, action)]))
    base_exec = len(result.exec_calls)
    for idx, target in enumerate(extract_exec_calls_regex(sql), start=1):
        result.exec_calls.append(
            (
                normalize_qualified(
                    target, default_database, default_schema, case_sensitive=case_sensitive
                ),
                base_exec + idx,
            )
        )
    _supplement_joins_from_regex(
        sql,
        default_database=default_database,
        default_schema=default_schema,
        case_sensitive=case_sensitive,
        result=result,
        join_counter=len(result.joins),
    )


def _dedupe_result(result: AnalysisResult, *, case_sensitive: bool = False) -> AnalysisResult:
    seen_usage: dict[tuple[str, str, int], tuple[str, str, int]] = {}
    for qualified, action, occurrence in result.table_usages:
        key = (
            qualified if case_sensitive else qualified.casefold(),
            action,
            occurrence,
        )
        if key in seen_usage:
            existing = seen_usage[key]
            merged = (
                merge_case_variant(existing[0], qualified, case_sensitive=case_sensitive),
                action,
                occurrence,
            )
            seen_usage[key] = merged
        else:
            seen_usage[key] = (qualified, action, occurrence)
    result.table_usages = list(seen_usage.values())

    seen_join: dict[tuple[str, str, str, str], tuple[str, str, str, str | None, int]] = {}
    joins: list[tuple[str, str, str, str | None, int]] = []
    for left, right, join_type, condition, occurrence in result.joins:
        cond_key = (condition or "").casefold() if not case_sensitive else (condition or "")
        key = (
            left.casefold() if not case_sensitive else left,
            right.casefold() if not case_sensitive else right,
            join_type.upper(),
            cond_key,
        )
        if key in seen_join:
            existing = seen_join[key]
            merged = (
                merge_case_variant(existing[0], left, case_sensitive=case_sensitive),
                merge_case_variant(existing[1], right, case_sensitive=case_sensitive),
                join_type,
                condition,
                min(existing[4], occurrence),
            )
            seen_join[key] = merged
        else:
            seen_join[key] = (left, right, join_type, condition, occurrence)
    result.joins = list(seen_join.values())

    seen_exec: set[tuple[str, int]] = set()
    execs: list[tuple[str, int]] = []
    for item in result.exec_calls:
        if item not in seen_exec:
            seen_exec.add(item)
            execs.append(item)
    result.exec_calls = execs
    return result


def _find_action(node: exp.Expression) -> str:
    parent = node.parent
    while parent is not None:
        for cls, action in _ACTION_MAP.items():
            if isinstance(parent, cls):
                return action
        parent = parent.parent
    return "SELECT"


def _table_name(
    node: exp.Table,
    default_database: str,
    default_schema: str,
) -> str | None:
    table = node.name
    if not table:
        return None
    catalog = node.catalog or default_database
    db = node.db or default_schema
    if catalog and db:
        return f"{catalog}.{db}.{table}"
    if db:
        return f"{db}.{table}"
    return table


