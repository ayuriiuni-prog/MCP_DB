from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from pglast import ast, parse_plpgsql, parse_sql
from pglast.enums import nodes as pg_nodes
from pglast.parser import ParseError, split as pg_split
from pglast.stream import RawStream, maybe_double_quote_name
from pglast.visitors import Skip, Visitor

from mcp_db.analyzer.join_conditions import is_valid_join_condition
from mcp_db.analyzer.names import is_temp_table, normalize_qualified, _should_skip_object
from mcp_db.analyzer.preprocessor import AnalysisResult, ParseFailure, fragment_preview

_JOIN_TYPE_MAP = {
    pg_nodes.JoinType.JOIN_INNER: "INNER",
    pg_nodes.JoinType.JOIN_LEFT: "LEFT",
    pg_nodes.JoinType.JOIN_FULL: "FULL",
    pg_nodes.JoinType.JOIN_RIGHT: "RIGHT",
}

_PG_FROM_JOIN_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:(\w+)\.)?(\w+)",
    re.IGNORECASE,
)
_PG_INSERT_RE = re.compile(r"\bINSERT\s+INTO\s+(?:(\w+)\.)?(\w+)", re.IGNORECASE)
_PG_UPDATE_RE = re.compile(r"\bUPDATE\s+(?:(\w+)\.)?(\w+)", re.IGNORECASE)
_PG_DELETE_RE = re.compile(r"\bDELETE\s+FROM\s+(?:(\w+)\.)?(\w+)", re.IGNORECASE)
_PG_CALL_RE = re.compile(r"\b(?:CALL|PERFORM)\s+((?:\w+\.)*\w+)", re.IGNORECASE)


def _join_condition_text(node: Any) -> str:
    return RawStream()(node).strip()


def analyze_postgres_sql(
    sql: str,
    *,
    default_database: str = "",
    default_schema: str = "public",
    case_sensitive: bool = False,
) -> AnalysisResult:
    result = AnalysisResult()
    fragments, module_usages, module_execs = _extract_postgres_fragments(sql)

    for qualified, action, occurrence in module_usages:
        result.table_usages.append(
            (
                normalize_qualified(
                    qualified,
                    default_database,
                    default_schema,
                    case_sensitive=case_sensitive,
                ),
                action,
                occurrence,
            )
        )

    for target, occurrence in module_execs:
        result.exec_calls.append(
            (
                normalize_qualified(
                    target,
                    default_database,
                    default_schema,
                    case_sensitive=case_sensitive,
                ),
                occurrence,
            )
        )

    for fragment in fragments:
        _analyze_pg_fragment(
            fragment,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
        )

    if not result.table_usages and not result.joins and not result.exec_calls:
        _regex_fallback_postgres(
            sql,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
        )

    return result


def _extract_postgres_fragments(
    sql: str,
) -> tuple[list[str], list[tuple[str, str, int]], list[tuple[str, int]]]:
    fragments: list[str] = []
    module_usages, module_execs = _extract_trigger_metadata(sql)

    try:
        plpgsql_tree = parse_plpgsql(sql)
    except ParseError:
        plpgsql_tree = []

    if plpgsql_tree:
        queries = _collect_plpgsql_queries(plpgsql_tree)
        if queries:
            return queries, module_usages, module_execs

    try:
        for statement in pg_split(sql):
            stmt = statement.strip()
            if stmt:
                fragments.append(stmt)
    except ParseError:
        stripped = sql.strip()
        if stripped:
            fragments.append(stripped)

    if not fragments and sql.strip():
        fragments.append(sql.strip())

    return fragments, module_usages, module_execs


def _collect_plpgsql_queries(node: Any) -> list[str]:
    queries: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if "PLpgSQL_expr" in value:
                expr = value["PLpgSQL_expr"]
                query = expr.get("query")
                if isinstance(query, str) and query.strip():
                    queries.append(query.strip())
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(node)
    return queries


def _extract_trigger_metadata(
    sql: str,
) -> tuple[list[tuple[str, str, int]], list[tuple[str, int]]]:
    usages: list[tuple[str, str, int]] = []
    execs: list[tuple[str, int]] = []
    try:
        statements = parse_sql(sql)
    except ParseError:
        return usages, execs

    for raw in statements:
        stmt = raw.stmt
        if not isinstance(stmt, ast.CreateTrigStmt):
            continue
        relation = stmt.relation
        if isinstance(relation, ast.RangeVar):
            qualified = _format_range_var(relation, "", "public")
            if qualified:
                usages.append((qualified, "REFERENCES", 1))
        if stmt.funcname:
            target = ".".join(maybe_double_quote_name(part.sval) for part in stmt.funcname)
            execs.append((target, 1))
    return usages, execs


def _analyze_pg_fragment(
    sql: str,
    *,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
    result: AnalysisResult,
) -> None:
    if len(sql.strip()) < 10:
        return
    try:
        statements = parse_sql(sql)
    except ParseError as exc:
        error = f"pglast parse error: {exc}"
        result.errors.append(error)
        _record_pg_failure(
            sql,
            error,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
        )
        return

    if not statements:
        error = "pglast parse error: empty AST"
        result.errors.append(error)
        _record_pg_failure(
            sql,
            error,
            default_database=default_database,
            default_schema=default_schema,
            case_sensitive=case_sensitive,
            result=result,
        )
        return

    action_counters: dict[tuple[str, str], int] = defaultdict(int)
    join_counter = len(result.joins)

    for raw in statements:
        extractor = _PostgresExtractor(
            default_database=default_database,
            default_schema=default_schema,
        )
        extractor(raw.stmt)
        func_extractor = _FuncCallExtractor()
        func_extractor(raw.stmt)
        for qualified, action in extractor.usages:
            q = normalize_qualified(
                qualified,
                default_database,
                default_schema,
                case_sensitive=case_sensitive,
            )
            if _is_pseudo_table(q):
                continue
            action_counters[(q, action)] += 1
            result.table_usages.append((q, action, action_counters[(q, action)]))

        for target in func_extractor.func_calls:
            q = normalize_qualified(
                target,
                default_database,
                default_schema,
                case_sensitive=case_sensitive,
            )
            result.exec_calls.append((q, len(result.exec_calls) + 1))

        for left, right, join_type, condition in extractor.joins:
            join_counter += 1
            left_n = normalize_qualified(
                left, default_database, default_schema, case_sensitive=case_sensitive
            )
            right_n = normalize_qualified(
                right, default_database, default_schema, case_sensitive=case_sensitive
            )
            if _is_pseudo_table(left_n) or _is_pseudo_table(right_n):
                continue
            if not is_valid_join_condition(condition):
                continue
            result.joins.append((left_n, right_n, join_type, condition, join_counter))


class _FuncCallExtractor(Visitor):
    def __init__(self) -> None:
        super().__init__()
        self.func_calls: list[str] = []

    def visit_FuncCall(self, ancestors, node: ast.FuncCall) -> None:
        if node.funcname:
            name = ".".join(maybe_double_quote_name(part.sval) for part in node.funcname)
            if name and not _should_skip_object(name.split(".")[-1]):
                self.func_calls.append(name)

    def visit_CallStmt(self, ancestors, node: ast.CallStmt) -> Skip | None:
        if node.funccall:
            self.visit_FuncCall(ancestors, node.funccall)
        return Skip


class _PostgresExtractor(Visitor):
    def __init__(self, *, default_database: str, default_schema: str) -> None:
        super().__init__()
        self.default_database = default_database
        self.default_schema = default_schema
        self.cte_names: set[str] = set()
        self.usages: list[tuple[str, str]] = []
        self.joins: list[tuple[str, str, str, str | None]] = []
        self._skip_with_clause: ast.WithClause | None = None

    def __call__(self, node):  # type: ignore[no-untyped-def]
        super().__call__(node)
        return self

    def visit_InsertStmt(self, ancestors, node: ast.InsertStmt) -> Skip | None:
        if node.relation:
            self._add_range_var(node.relation, "INSERT")
        self._process_with_clause(node.withClause)
        return Skip

    def visit_UpdateStmt(self, ancestors, node: ast.UpdateStmt) -> Skip | None:
        if node.relation:
            self._add_range_var(node.relation, "UPDATE")
        self._process_with_clause(node.withClause)
        self._collect_select_from_clause(node.fromClause)
        return Skip

    def visit_DeleteStmt(self, ancestors, node: ast.DeleteStmt) -> Skip | None:
        if node.relation:
            self._add_range_var(node.relation, "DELETE")
        self._process_with_clause(node.withClause)
        self._collect_select_from_clause(node.usingClause)
        return Skip

    def visit_SelectStmt(self, ancestors, node: ast.SelectStmt) -> Skip | None:
        if node.withClause and node.withClause is not self._skip_with_clause:
            with_clause = node.withClause
            if with_clause.recursive:
                self.cte_names.update(
                    maybe_double_quote_name(cte.ctename) for cte in with_clause.ctes
                )
                inner = _PostgresExtractor(
                    default_database=self.default_database,
                    default_schema=self.default_schema,
                )
                inner.cte_names = self.cte_names.copy()
                inner(with_clause)
                self._merge_extractor(inner)
            else:
                for cte in with_clause.ctes:
                    cte_name = maybe_double_quote_name(cte.ctename)
                    inner = _PostgresExtractor(
                        default_database=self.default_database,
                        default_schema=self.default_schema,
                    )
                    inner.cte_names = self.cte_names.copy()
                    inner(cte)
                    self._merge_extractor(inner)
                    self.cte_names.add(cte_name)

            inner = _PostgresExtractor(
                default_database=self.default_database,
                default_schema=self.default_schema,
            )
            inner.cte_names = self.cte_names.copy()
            inner._skip_with_clause = with_clause
            inner(node)
            self._merge_extractor(inner)
            return Skip

        self._collect_select_from_clause(node.fromClause)
        return Skip

    def visit_JoinExpr(self, ancestors, node: ast.JoinExpr) -> None:
        left = _table_from_join_side(node.larg, self.default_database, self.default_schema)
        right = _table_from_join_side(node.rarg, self.default_database, self.default_schema)
        if not left or not right:
            return
        join_type = _JOIN_TYPE_MAP.get(node.jointype, "INNER")
        condition = None
        if node.quals is not None:
            condition = _join_condition_text(node.quals)
        self.joins.append((left, right, join_type, condition))

    def visit_RangeVar(self, ancestors, node: ast.RangeVar) -> None:
        try:
            parent = ancestors[0]
        except (IndexError, TypeError):
            parent = None
        if isinstance(parent, (ast.InsertStmt, ast.UpdateStmt, ast.DeleteStmt, ast.CreateTrigStmt)):
            return
        qualified = _format_range_var(node, self.default_database, self.default_schema)
        if qualified and qualified not in self.cte_names:
            self.usages.append((qualified, "SELECT"))

    def _process_with_clause(self, with_clause: ast.WithClause | None) -> None:
        if not with_clause:
            return
        for cte in with_clause.ctes:
            cte_name = maybe_double_quote_name(cte.ctename)
            self.cte_names.add(cte_name)
            inner = _PostgresExtractor(
                default_database=self.default_database,
                default_schema=self.default_schema,
            )
            inner.cte_names = self.cte_names.copy()
            inner(cte)
            self._merge_extractor(inner)

    def _collect_select_from_clause(self, from_clause: tuple[Any, ...] | None) -> None:
        if not from_clause:
            return
        for item in from_clause:
            if isinstance(item, ast.JoinExpr):
                self(item)
            elif isinstance(item, ast.RangeVar):
                qualified = _format_range_var(item, self.default_database, self.default_schema)
                if qualified and qualified not in self.cte_names:
                    self.usages.append((qualified, "SELECT"))
            elif isinstance(item, ast.RangeSubselect) and item.subquery is not None:
                self(item.subquery)

    def _add_range_var(self, node: ast.RangeVar, action: str) -> None:
        qualified = _format_range_var(node, self.default_database, self.default_schema)
        if qualified:
            self.usages.append((qualified, action))

    def _merge_extractor(self, other: _PostgresExtractor) -> None:
        self.usages.extend(other.usages)
        self.joins.extend(other.joins)


def _table_from_join_side(
    node: Any,
    default_database: str,
    default_schema: str,
) -> str | None:
    if isinstance(node, ast.RangeVar):
        return _format_range_var(node, default_database, default_schema)
    if isinstance(node, ast.JoinExpr):
        return _table_from_join_side(node.rarg, default_database, default_schema)
    return None


def _format_range_var(
    node: ast.RangeVar,
    default_database: str,
    default_schema: str,
) -> str | None:
    if not node.relname:
        return None
    table = maybe_double_quote_name(node.relname)
    schema = maybe_double_quote_name(node.schemaname) if node.schemaname else default_schema
    catalog = maybe_double_quote_name(node.catalogname) if node.catalogname else default_database
    if catalog and schema:
        return f"{catalog}.{schema}.{table}"
    if schema:
        return f"{schema}.{table}"
    return table


def _is_pseudo_table(qualified: str) -> bool:
    obj = qualified.split(".")[-1]
    if is_temp_table(obj):
        return False
    if obj in ("pg_catalog", "information_schema"):
        return True
    return _should_skip_object(obj)


def _record_pg_failure(
    sql: str,
    error: str,
    *,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
    result: AnalysisResult,
) -> None:
    before = (
        len(result.table_usages),
        len(result.exec_calls),
        len(result.joins),
    )
    _regex_fallback_postgres(
        sql,
        default_database=default_database,
        default_schema=default_schema,
        case_sensitive=case_sensitive,
        result=result,
    )
    after = (
        len(result.table_usages),
        len(result.exec_calls),
        len(result.joins),
    )
    result.failed_fragments.append(
        ParseFailure(
            preview=fragment_preview(sql),
            error=error,
            regex_tables=sorted({q for q, _, _ in result.table_usages}),
            regex_execs=[t for t, _ in result.exec_calls],
            fallback_added=after != before,
        )
    )


def _regex_fallback_postgres(
    sql: str,
    *,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
    result: AnalysisResult,
) -> None:
    counters: dict[tuple[str, str], int] = defaultdict(int)

    def add(schema: str | None, table: str, action: str) -> None:
        if not table or _should_skip_object(table):
            return
        raw = f"{schema}.{table}" if schema else table
        q = normalize_qualified(
            raw, default_database, default_schema, case_sensitive=case_sensitive
        )
        if _is_pseudo_table(q):
            return
        counters[(q, action)] += 1
        result.table_usages.append((q, action, counters[(q, action)]))

    for schema, table in _PG_INSERT_RE.findall(sql):
        add(schema or None, table, "INSERT")
    for schema, table in _PG_UPDATE_RE.findall(sql):
        add(schema or None, table, "UPDATE")
    for schema, table in _PG_DELETE_RE.findall(sql):
        add(schema or None, table, "DELETE")
    for schema, table in _PG_FROM_JOIN_RE.findall(sql):
        add(schema or None, table, "SELECT")

    base_exec = len(result.exec_calls)
    for idx, target in enumerate(_PG_CALL_RE.findall(sql), start=1):
        q = normalize_qualified(
            target, default_database, default_schema, case_sensitive=case_sensitive
        )
        result.exec_calls.append((q, base_exec + idx))
