from __future__ import annotations

import re
from collections import defaultdict

from mcp_db.analyzer.names import is_temp_table, normalize_qualified, _should_skip_object
from mcp_db.analyzer.tsql_dml import strip_tsql_comments

# Unicode letters (incl. Cyrillic) and digits for unquoted identifiers.
_IDENT_CHAR = r"[\w\u0400-\u04FF]"
_IDENT = rf"(?:\[([^\]]+)\]|({_IDENT_CHAR}+))"

_KEYWORD_AFTER_TABLE = re.compile(
    r"^\s*(?:AS\s+\w+|WITH\s*\(|WHERE\b|ON\b|INNER\b|LEFT\b|RIGHT\b|FULL\b|CROSS\b|"
    r"OUTER\b|JOIN\b|GROUP\b|ORDER\b|HAVING\b|UNION\b|EXCEPT\b|INTERSECT\b|"
    r"FOR\b|OPTION\b|,|;|\)|$)",
    re.IGNORECASE,
)

# Table name at the start of a parenthesized join group: (T INNER JOIN ...) or (T WITH (...))
_TABLE_AFTER_LEADING = re.compile(
    r"^\s*(?:AS\s|WITH\s*\(|INNER\b|LEFT\b|RIGHT\b|FULL\b|CROSS\b|JOIN\b|,|\)|$)",
    re.IGNORECASE,
)


def extract_table_refs(
    sql: str,
    default_database: str,
    default_schema: str = "dbo",
    *,
    case_sensitive: bool = False,
) -> list[tuple[str, str]]:
    """Extract (qualified_table, action_type) from T-SQL using a dependency-focused lexer."""
    cleaned = strip_tsql_comments(sql)
    refs: list[tuple[str, str]] = []

    refs.extend(_scan_keyword_refs(cleaned, "FROM", "SELECT", default_database, default_schema, case_sensitive))
    refs.extend(_scan_join_refs(cleaned, default_database, default_schema, case_sensitive))
    refs.extend(_scan_keyword_refs(cleaned, r"INSERT\s+INTO", "INSERT", default_database, default_schema, case_sensitive))
    refs.extend(_scan_update_refs(cleaned, default_database, default_schema, case_sensitive))
    refs.extend(_scan_keyword_refs(cleaned, r"DELETE\s+FROM", "DELETE", default_database, default_schema, case_sensitive))
    refs.extend(_scan_keyword_refs(cleaned, r"MERGE\s+INTO", "MERGE", default_database, default_schema, case_sensitive))

    return refs


def extract_table_refs_deduped(
    sql: str,
    default_database: str,
    default_schema: str = "dbo",
    *,
    case_sensitive: bool = False,
) -> list[tuple[str, str, int]]:
    counters: dict[tuple[str, str], int] = defaultdict(int)
    result: list[tuple[str, str, int]] = []
    for qualified, action in extract_table_refs(
        sql, default_database, default_schema, case_sensitive=case_sensitive
    ):
        key = (qualified, action)
        counters[key] += 1
        result.append((qualified, action, counters[key]))
    return result


def _scan_keyword_refs(
    sql: str,
    keyword: str,
    action: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str]]:
    pattern = re.compile(rf"\b{keyword}\b", re.IGNORECASE)
    refs: list[tuple[str, str]] = []
    for match in pattern.finditer(sql):
        pos = match.end()
        refs.extend(
            _extract_sources_after(
                sql, pos, action, default_database, default_schema, case_sensitive
            )
        )
    return refs


def _scan_join_refs(
    sql: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str]]:
    pattern = re.compile(r"\bJOIN\b", re.IGNORECASE)
    refs: list[tuple[str, str]] = []
    for match in pattern.finditer(sql):
        pos = match.end()
        refs.extend(
            _extract_sources_after(
                sql, pos, "SELECT", default_database, default_schema, case_sensitive
            )
        )
    return refs


def _extract_sources_after(
    sql: str,
    start: int,
    action: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str]]:
    """Read table sources after FROM/JOIN, including parenthesized join groups."""
    refs: list[tuple[str, str]] = []
    pos = start
    while pos < len(sql):
        pos = _skip_ws(sql, pos)
        if pos >= len(sql) or sql[pos] == ")":
            break
        if sql[pos] == "(":
            close = _find_matching_paren(sql, pos)
            if close < 0:
                break
            refs.extend(
                _extract_paren_sources(
                    sql,
                    pos + 1,
                    close,
                    action,
                    default_database,
                    default_schema,
                    case_sensitive,
                )
            )
            pos = close + 1
            continue
        if _KEYWORD_AFTER_TABLE.match(sql[pos:]):
            break
        parts, new_pos = _read_single_qualified(sql, pos)
        if not parts:
            break
        qualified = _parts_to_qualified(parts, default_database, default_schema, case_sensitive)
        if qualified:
            refs.append((qualified, action))
        pos = new_pos
        pos = _skip_ws(sql, pos)
        if pos < len(sql) and sql[pos] == ",":
            pos += 1
            continue
        break
    return refs


def _extract_paren_sources(
    sql: str,
    start: int,
    end: int,
    action: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str]]:
    """Tables inside (T INNER JOIN ...) — leading table plus nested FROM/JOIN."""
    refs: list[tuple[str, str]] = []
    pos = _skip_ws(sql, start)
    if pos < end and sql[pos] == "(":
        close = _find_matching_paren(sql, pos)
        if 0 < close <= end:
            refs.extend(
                _extract_paren_sources(
                    sql,
                    pos + 1,
                    close,
                    action,
                    default_database,
                    default_schema,
                    case_sensitive,
                )
            )
    elif pos < end:
        parts, new_pos = _read_single_qualified(sql, pos)
        if parts and new_pos <= end and _TABLE_AFTER_LEADING.match(sql[new_pos:end]):
            qualified = _parts_to_qualified(
                parts, default_database, default_schema, case_sensitive
            )
            if qualified:
                refs.append((qualified, action))
    refs.extend(
        extract_table_refs(
            sql[start:end],
            default_database,
            default_schema,
            case_sensitive=case_sensitive,
        )
    )
    return refs


def _find_matching_paren(sql: str, open_pos: int) -> int:
    if open_pos >= len(sql) or sql[open_pos] != "(":
        return -1
    depth = 0
    for i in range(open_pos, len(sql)):
        if sql[i] == "(":
            depth += 1
        elif sql[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _scan_update_refs(
    sql: str,
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> list[tuple[str, str]]:
    pattern = re.compile(r"\bUPDATE\b", re.IGNORECASE)
    refs: list[tuple[str, str]] = []
    for match in pattern.finditer(sql):
        pos = match.end()
        # UPDATE alias FROM table — skip alias-only target when FROM follows.
        chunk = sql[pos : pos + 200]
        if re.match(r"\s+\w+\s+FROM\b", chunk, re.IGNORECASE):
            from_match = re.search(r"\bFROM\b", chunk, re.IGNORECASE)
            if from_match:
                pos = pos + from_match.end()
        names = _read_qualified_names_at(sql, pos)
        for parts in names[:1]:
            qualified = _parts_to_qualified(parts, default_database, default_schema, case_sensitive)
            if qualified:
                refs.append((qualified, "UPDATE"))
    return refs


def _read_qualified_names_at(sql: str, start: int) -> list[list[str]]:
    """Read one or more qualified names (comma-separated) after FROM/JOIN/etc."""
    pos = start
    names: list[list[str]] = []

    while pos < len(sql):
        pos = _skip_ws(sql, pos)
        if pos >= len(sql):
            break

        if sql[pos] == ",":
            pos += 1
            continue

        if sql[pos] == "(":
            break

        if _KEYWORD_AFTER_TABLE.match(sql[pos:]):
            break

        parts, pos = _read_single_qualified(sql, pos)
        if parts:
            names.append(parts)
        else:
            break

        pos = _skip_ws(sql, pos)
        if pos < len(sql) and sql[pos] == ",":
            pos += 1
            continue
        break

    return names


def _read_single_qualified(sql: str, pos: int) -> tuple[list[str], int]:
    parts: list[str] = []

    while pos < len(sql):
        pos = _skip_ws(sql, pos)
        if pos >= len(sql):
            break

        if parts and sql[pos] == ".":
            pos += 1
            continue

        if sql[pos] == "(":
            break

        ident, pos = _read_identifier(sql, pos)
        if not ident:
            break
        parts.append(ident)

        pos = _skip_ws(sql, pos)
        if pos < len(sql) and sql[pos] == ".":
            continue
        break

    if parts and not _should_skip_object(parts[-1]):
        return parts, pos
    return [], pos


def _read_identifier(sql: str, pos: int) -> tuple[str | None, int]:
    if sql[pos] == "[":
        end = sql.find("]", pos + 1)
        if end == -1:
            return None, pos
        return sql[pos + 1 : end], end + 1

    if sql[pos] == "#":
        match = re.match(r"#[\w\u0400-\u04FF]+", sql[pos:])
        if match:
            return match.group(0), pos + match.end()
        return None, pos

    match = re.match(_IDENT_CHAR + r"+", sql[pos:])
    if match:
        return match.group(0), pos + match.end()
    return None, pos


def _skip_ws(sql: str, pos: int) -> int:
    while pos < len(sql) and sql[pos].isspace():
        pos += 1
    return pos


def _parts_to_qualified(
    parts: list[str],
    default_database: str,
    default_schema: str,
    case_sensitive: bool,
) -> str | None:
    if not parts:
        return None
    if _should_skip_object(parts[-1]) and not is_temp_table(parts[-1]):
        return None
    if len(parts) > 3:
        parts = parts[:3]
    raw = ".".join(parts)
    qualified = normalize_qualified(
        raw,
        default_database,
        default_schema,
        case_sensitive=case_sensitive,
    )
    if _should_skip_object(qualified.split(".")[-1]):
        return None
    if qualified.endswith(".(") or ".(" in qualified:
        return None
    return qualified
