from __future__ import annotations

import re
from collections import defaultdict

from mcp_db.analyzer.join_conditions import is_valid_column_name, is_valid_join_condition
from mcp_db.analyzer.names import is_temp_table, merge_case_variant, normalize_qualified, _should_skip_object
from mcp_db.analyzer.tsql_dml import strip_tsql_comments
from mcp_db.analyzer.tsql_refs import (
    _extract_sources_after,
    _skip_ws,
)

_ON_STOP = re.compile(
    r"\b(?:INNER|LEFT|RIGHT|FULL|CROSS)?\s*JOIN\b|\bWHERE\b|\bGROUP\b|\bORDER\b|"
    r"\bHAVING\b|\bUNION\b|\bEXCEPT\b|\bINTERSECT\b|\bSET\b|\bINSERT\b|\bUPDATE\b|"
    r"\bDELETE\b|\bMERGE\b|\bEND\b|\bGOTO\b|\bRETURN\b|\bOPEN\b|\bFETCH\b|\bCLOSE\b|"
    r"\bWHILE\b|\bDROP\s+TABLE\b|\bDECLARE\b|\bCURSOR\b",
    re.IGNORECASE,
)

_WHERE_STOP = re.compile(
    r"\b(?:GROUP|ORDER|HAVING|UNION|EXCEPT|INTERSECT|SET|INSERT|UPDATE|DELETE|MERGE|"
    r"END|GOTO|RETURN|OPEN|FETCH|CLOSE|WHILE|DROP|DECLARE|CURSOR)\b",
    re.IGNORECASE,
)


def extract_joins_regex(
    sql: str,
    default_database: str,
    default_schema: str = "dbo",
    *,
    case_sensitive: bool = False,
) -> list[tuple[str, str, str, str | None]]:
    """Extract (left_table, right_table, join_type, condition) from JOIN/WHERE heuristics."""
    cleaned = strip_tsql_comments(sql)
    alias_map = _build_alias_map_from_sql(
        cleaned, default_database, default_schema, case_sensitive=case_sensitive
    )
    joins: list[tuple[str, str, str, str | None]] = []
    joins.extend(
        _scan_join_on_clauses(
            cleaned, alias_map, default_database, default_schema, case_sensitive
        )
    )
    joins.extend(
        _scan_where_equijoins(
            cleaned, alias_map, default_database, default_schema, case_sensitive
        )
    )
    return _dedupe_joins(joins, case_sensitive=case_sensitive)


def _scan_join_on_clauses(
    sql: str,
    alias_map: dict[str, str],
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str, str, str | None]]:
    pattern = re.compile(
        r"\b(?P<kind>INNER|LEFT|RIGHT|FULL|CROSS)?\s*JOIN\b",
        re.IGNORECASE,
    )
    results: list[tuple[str, str, str, str | None]] = []
    for match in pattern.finditer(sql):
        join_type = (match.group("kind") or "INNER").upper()
        pos = match.end()
        right_tables = _extract_sources_after(
            sql, pos, "SELECT", default_database, default_schema, case_sensitive
        )
        if not right_tables:
            continue
        right_q, _ = right_tables[0]
        if _skip_table_qualified(right_q):
            continue
        on_pos = _find_on_after_table(sql, pos)
        if on_pos is None:
            continue
        condition = _read_on_condition(sql, on_pos)
        if not is_valid_join_condition(condition):
            continue
        left_q, paired_right = _tables_from_condition(condition, alias_map, right_q)
        if not left_q or not paired_right or _skip_table_qualified(left_q):
            continue
        results.append((left_q, paired_right, join_type, condition))
    return results


def _find_on_after_table(sql: str, join_pos: int) -> int | None:
    pos = join_pos
    depth = 0
    in_string = False
    quote = ""
    while pos < len(sql):
        ch = sql[pos]
        if in_string:
            if ch == quote and (pos + 1 >= len(sql) or sql[pos + 1] != quote):
                in_string = False
            elif ch == quote and pos + 1 < len(sql) and sql[pos + 1] == quote:
                pos += 1
            pos += 1
            continue
        if ch in ("'", '"'):
            in_string = True
            quote = ch
            pos += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0:
            on_match = re.match(r"\s+ON\b", sql[pos:], re.IGNORECASE)
            if on_match:
                return pos + on_match.end()
            stop = _ON_STOP.match(sql[pos:])
            if stop and stop.start() == 0 and not sql[pos:].upper().startswith("ON"):
                break
        pos += 1
    return None


def _read_on_condition(sql: str, start: int) -> str | None:
    pos = start
    depth = 0
    in_string = False
    quote = ""
    begin = start
    while pos < len(sql):
        ch = sql[pos]
        if in_string:
            if ch == quote and (pos + 1 >= len(sql) or sql[pos + 1] != quote):
                in_string = False
            elif ch == quote and pos + 1 < len(sql) and sql[pos + 1] == quote:
                pos += 1
            pos += 1
            continue
        if ch in ("'", '"'):
            in_string = True
            quote = ch
            pos += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0:
            stop = _ON_STOP.match(sql[pos:])
            if stop and stop.start() == 0:
                break
        pos += 1
    text = sql[begin:pos].strip()
    return text or None


def _scan_where_equijoins(
    sql: str,
    alias_map: dict[str, str],
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str, str, str | None]]:
    results: list[tuple[str, str, str, str | None]] = []
    for match in re.finditer(r"\bWHERE\b", sql, re.IGNORECASE):
        condition = _read_where_condition(sql, match.end())
        if not condition:
            continue
        for part in re.split(r"\bAND\b", condition, flags=re.IGNORECASE):
            part = part.strip().strip("()")
            if "=" not in part:
                continue
            lhs, _, rhs = part.partition("=")
            left_alias, left_col = _parse_column_ref(lhs)
            right_alias, right_col = _parse_column_ref(rhs)
            if not is_valid_column_name(left_col) or not is_valid_column_name(right_col):
                continue
            left_q = _resolve_alias(left_alias, left_col, alias_map)
            right_q = _resolve_alias(right_alias, right_col, alias_map)
            if not left_q or not right_q or left_q == right_q:
                continue
            if _skip_table_qualified(left_q) or _skip_table_qualified(right_q):
                continue
            left_q = normalize_qualified(
                left_q, default_database, default_schema, case_sensitive=case_sensitive
            )
            right_q = normalize_qualified(
                right_q, default_database, default_schema, case_sensitive=case_sensitive
            )
            cond = part.strip()
            if not is_valid_join_condition(cond):
                continue
            results.append((left_q, right_q, "WHERE", cond))
    return results


def _read_where_condition(sql: str, start: int) -> str | None:
    pos = start
    depth = 0
    in_string = False
    quote = ""
    begin = start
    while pos < len(sql):
        ch = sql[pos]
        if in_string:
            if ch == quote and (pos + 1 >= len(sql) or sql[pos + 1] != quote):
                in_string = False
            elif ch == quote and pos + 1 < len(sql) and sql[pos + 1] == quote:
                pos += 1
            pos += 1
            continue
        if ch in ("'", '"'):
            in_string = True
            quote = ch
            pos += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if depth == 0:
            stop = _WHERE_STOP.match(sql[pos:])
            if stop and stop.start() == 0:
                break
        pos += 1
    text = sql[begin:pos].strip()
    return text or None


def _build_alias_map_from_sql(
    sql: str,
    default_database: str,
    default_schema: str,
    *,
    case_sensitive: bool,
) -> dict[str, str]:
    from mcp_db.analyzer.tsql_refs import extract_table_refs

    alias_map: dict[str, str] = {}
    for qualified, _ in extract_table_refs(
        sql, default_database, default_schema, case_sensitive=case_sensitive
    ):
        if _skip_table_qualified(qualified):
            continue
        alias_map[qualified.split(".")[-1].casefold()] = qualified

    alias_re = re.compile(
        r"\b(?:FROM|JOIN)\s+"
        r"(?:\(\s*)*"
        r"(?:(?:\[?#?[\w\u0400-\u04FF]+\]?\.){0,2})"
        r"#?(?:\[([^\]]+)\]|([\w\u0400-\u04FF][\w\u0400-\u04FF\-]*))"
        r"(?:\s+WITH\s*\(\s*NOLOCK\s*\))?"
        r"\s+(?!INNER|LEFT|RIGHT|FULL|CROSS|JOIN|ON\b)"
        r"(?:AS\s+)?"
        r"(?:\[([^\]]+)\]|([\w\u0400-\u04FF][\w\u0400-\u04FF\-]*))",
        re.IGNORECASE,
    )
    for match in alias_re.finditer(sql):
        table = match.group(1) or match.group(2)
        alias = match.group(3) or match.group(4)
        if not table or not alias:
            continue
        qualified = normalize_qualified(
            table, default_database, default_schema, case_sensitive=case_sensitive
        )
        if _skip_table_qualified(qualified):
            continue
        obj_name = qualified.split(".")[-1]
        alias_map[table.casefold()] = qualified
        alias_map[obj_name.casefold()] = qualified
        alias_map[alias.casefold()] = qualified
        if is_temp_table(obj_name):
            bare = obj_name[1:]
            alias_map[bare.casefold()] = qualified
            alias_map[f"#{bare}".casefold()] = qualified
    return alias_map


def _tables_from_condition(
    condition: str | None,
    alias_map: dict[str, str],
    right_name: str,
) -> tuple[str | None, str | None]:
    if not condition:
        return None, None
    tables: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"\bAND\b", condition, flags=re.IGNORECASE):
        for side in part.split("="):
            alias, _col = _parse_column_ref(side)
            if not alias:
                continue
            qualified = alias_map.get(alias.casefold())
            if qualified and qualified not in seen:
                seen.add(qualified)
                tables.append(qualified)
    if right_name not in seen:
        tables.append(right_name)
    if len(tables) >= 2:
        return tables[0], tables[1]
    if len(tables) == 1:
        return tables[0], right_name
    return None, None


def _parse_column_ref(fragment: str) -> tuple[str | None, str | None]:
    fragment = fragment.strip()
    match = re.match(
        r"(?:\[?(#?[\w\u0400-\u04FF][\w\u0400-\u04FF\-]*)\]?\.)?"
        r"(?:\[([^\]]+)\]|([\w\u0400-\u04FF][\w\u0400-\u04FF\-]*))",
        fragment,
        re.IGNORECASE,
    )
    if not match:
        return None, None
    alias = match.group(1)
    col = match.group(2) or match.group(3)
    return alias, col


def _resolve_alias(
    alias: str | None,
    column: str,
    alias_map: dict[str, str],
) -> str | None:
    if alias:
        return alias_map.get(alias.casefold())
    if column:
        return alias_map.get(column.casefold())
    return None


def _skip_table_qualified(qualified: str) -> bool:
    obj = qualified.split(".")[-1]
    if is_temp_table(obj):
        return False
    return _should_skip_object(obj)


def _dedupe_joins(
    joins: list[tuple[str, str, str, str | None]],
    *,
    case_sensitive: bool,
) -> list[tuple[str, str, str, str | None]]:
    seen: dict[tuple[str, str, str, str | None], tuple[str, str, str, str | None]] = {}
    for left, right, join_type, condition in joins:
        cond_key = (condition or "").casefold()
        key = (
            left.casefold() if not case_sensitive else left,
            right.casefold() if not case_sensitive else right,
            join_type.upper(),
            cond_key if not case_sensitive else (condition or ""),
        )
        if key in seen:
            existing = seen[key]
            merged = (
                merge_case_variant(existing[0], left, case_sensitive=case_sensitive),
                merge_case_variant(existing[1], right, case_sensitive=case_sensitive),
                join_type,
                condition,
            )
            seen[key] = merged
        else:
            seen[key] = (left, right, join_type, condition)
    return list(seen.values())
