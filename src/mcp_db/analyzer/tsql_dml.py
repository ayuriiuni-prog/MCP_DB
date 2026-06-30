from __future__ import annotations

import re

# Comment stripping
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"--[^\n\r]*")

# Module headers
_CREATE_MODULE_RE = re.compile(
    r"^\s*CREATE\s+(?:OR\s+ALTER\s+)?(?:PROC(?:EDURE)?|FUNCTION|TRIGGER|VIEW)\b",
    re.IGNORECASE | re.DOTALL,
)
_TRIGGER_ON_RE = re.compile(
    r"\bON\s+(?:\[?(\w+)\]?\.)?\[?([^\]\s]+)\]?",
    re.IGNORECASE,
)

# DML statement starters (word boundary)
_DML_HEAD_RE = re.compile(
    r"^\s*(SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO|EXEC(?:UTE)?)\b",
    re.IGNORECASE,
)

# Table reference patterns (fallback regex extraction)
_FROM_JOIN_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+"
    r"(?:\[?(\w+)\]?\.)?(?:\[?(\w+)\]?\.)?\[?([^\]\s,]+)\]?",
    re.IGNORECASE,
)
_INSERT_INTO_RE = re.compile(
    r"\bINSERT\s+INTO\s+(?:\[?(\w+)\]?\.)?(?:\[?(\w+)\]?\.)?\[?([^\]\s(]+)\]?",
    re.IGNORECASE,
)
_UPDATE_TARGET_RE = re.compile(
    r"\bUPDATE\s+(?:\[?(\w+)\]?\.)?(?:\[?(\w+)\]?\.)?\[?([^\]\s]+)\]?",
    re.IGNORECASE,
)
_DELETE_FROM_RE = re.compile(
    r"\bDELETE\s+FROM\s+(?:\[?(\w+)\]?\.)?(?:\[?(\w+)\]?\.)?\[?([^\]\s]+)\]?",
    re.IGNORECASE,
)
# EXEC dbo.proc | EXEC @r = dbo.proc | EXEC SKLSRV.DB.dbo.proc
_EXEC_RE = re.compile(
    r"\bEXEC(?:UTE)?\s+"
    r"(?:@\w+\s*=\s*)?"
    r"(?:\[?(\w+)\]?\.)?"
    r"(?:\[?(\w+)\]?\.)?"
    r"(?:\[?(\w+)\]?\.)?"
    r"\[?([^\]\s@(]+)\]?",
    re.IGNORECASE,
)

_MIN_DML_FRAGMENT = 20

_INNER_DML_START_RE = re.compile(
    r"\b(INSERT\s+INTO|UPDATE\b|DELETE\s+FROM|MERGE\s+INTO|SELECT\b)\b",
    re.IGNORECASE,
)
_DML_STOP_RE = re.compile(
    r"\b(?:SET\s+@|IF\b|WHILE\b|END\b|GOTO\b|RETURN\b|DECLARE\b|ROLLBACK\b|COMMIT\b|"
    r"TRUNCATE\s+TABLE|DROP\s+TABLE|EXEC(?:UTE)?\b|FETCH\b|CLOSE\b|OPEN\b|RAISERROR\b|"
    r"THROW\b|WAITFOR\b|CURSOR\b)\b",
    re.IGNORECASE,
)


def strip_tsql_comments(sql: str) -> str:
    without_block = _BLOCK_COMMENT_RE.sub(" ", sql)
    return _LINE_COMMENT_RE.sub(" ", without_block)


def is_module_definition(sql: str) -> bool:
    return bool(_CREATE_MODULE_RE.match(strip_tsql_comments(sql)))


def extract_trigger_target_table(sql: str) -> str | None:
    """Return schema.table from CREATE TRIGGER ... ON [schema].[table]."""
    cleaned = strip_tsql_comments(sql)
    trigger_match = re.search(
        r"\bCREATE\s+(?:OR\s+ALTER\s+)?TRIGGER\b.+?\bON\s+(.+?)(?:\bFOR\b|\bAFTER\b|\bINSTEAD\s+OF\b|\bAS\b)",
        cleaned,
        re.IGNORECASE | re.DOTALL,
    )
    if not trigger_match:
        return None
    on_target = trigger_match.group(1).strip()
    parts = re.findall(r"\[?([^\].\s\[]+)\]?", on_target)
    if len(parts) >= 2:
        return f"{parts[-2]}.{parts[-1]}"
    if len(parts) == 1:
        return f"dbo.{parts[0]}"
    return None


def split_tsql_statements(sql: str) -> list[str]:
    """Split on semicolons outside of string literals."""
    cleaned = strip_tsql_comments(sql)
    statements: list[str] = []
    current: list[str] = []
    in_string = False
    quote_char = ""

    i = 0
    while i < len(cleaned):
        ch = cleaned[i]
        if in_string:
            current.append(ch)
            if ch == quote_char and (i + 1 >= len(cleaned) or cleaned[i + 1] != quote_char):
                in_string = False
                quote_char = ""
            elif ch == quote_char and i + 1 < len(cleaned) and cleaned[i + 1] == quote_char:
                current.append(cleaned[i + 1])
                i += 1
            i += 1
            continue

        if ch in ("'", '"'):
            in_string = True
            quote_char = ch
            current.append(ch)
            i += 1
            continue

        if ch == ";":
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
            i += 1
            continue

        current.append(ch)
        i += 1

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def extract_dml_fragments(sql: str) -> list[str]:
    """Extract analyzable DML fragments from procedures, functions, triggers, views."""
    fragments: list[str] = []
    for stmt in split_tsql_statements(sql):
        if _DML_HEAD_RE.match(stmt):
            fragments.append(stmt)
            continue
        if is_module_definition(stmt):
            fragments.extend(_extract_inner_dml_fragments(stmt))
    return _dedupe_fragments(fragments)


def _extract_inner_dml_fragments(module_sql: str) -> list[str]:
    body = _module_body_after_as(module_sql)
    if not body:
        return []
    fragments: list[str] = []
    for segment in _split_glued_dml(body):
        for match in _INNER_DML_START_RE.finditer(segment):
            frag = _slice_dml_fragment(segment, match.start())
            if len(frag) >= _MIN_DML_FRAGMENT and _DML_HEAD_RE.match(frag):
                fragments.append(frag)
    return fragments


def _split_glued_dml(body: str) -> list[str]:
    """Split trigger/procedure batches glued without semicolons."""
    pattern = re.compile(
        r"(?=\b(?:INSERT\s+INTO|SELECT|UPDATE|DELETE\s+FROM|MERGE\s+INTO)\b)",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(body))
    if len(matches) <= 1:
        return [body]
    segments: list[str] = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        segment = body[start:end].strip()
        if segment:
            segments.append(segment)
    return segments


def _module_body_after_as(module_sql: str) -> str:
    cleaned = strip_tsql_comments(module_sql)
    view_match = re.search(
        r"\bCREATE\s+(?:OR\s+ALTER\s+)?VIEW\b[\s\S]+?\bAS\b",
        cleaned,
        re.IGNORECASE,
    )
    if view_match:
        return cleaned[view_match.end() :].strip()

    proc_match = re.search(
        r"\bCREATE\s+(?:OR\s+ALTER\s+)?(?:PROC(?:EDURE)?|FUNCTION)\b[\s\S]+?\bAS\b",
        cleaned,
        re.IGNORECASE,
    )
    if proc_match:
        return cleaned[proc_match.end() :].strip()

    trigger_match = re.search(
        r"\bCREATE\s+(?:OR\s+ALTER\s+)?TRIGGER\b[\s\S]+?\bAS\b",
        cleaned,
        re.IGNORECASE,
    )
    if trigger_match:
        return cleaned[trigger_match.end() :].strip()

    return cleaned


def _slice_dml_fragment(body: str, start: int) -> str:
    i = start
    n = len(body)
    paren = 0
    in_string = False
    quote_char = ""

    while i < n:
        ch = body[i]
        if in_string:
            if ch == quote_char:
                if i + 1 < n and body[i + 1] == quote_char:
                    i += 2
                    continue
                in_string = False
                quote_char = ""
            i += 1
            continue

        if ch in ("'", '"'):
            in_string = True
            quote_char = ch
            i += 1
            continue

        if ch == "(":
            paren += 1
        elif ch == ")":
            paren = max(0, paren - 1)
        elif paren == 0 and i > start:
            stop = _DML_STOP_RE.match(body, i)
            if stop and stop.start() == i:
                break

        i += 1

    return body[start:i].strip()


def _dedupe_fragments(fragments: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for frag in fragments:
        key = strip_tsql_comments(frag).strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(frag)
    return unique


def extract_table_refs_regex(
    sql: str,
    default_database: str,
    default_schema: str,
    *,
    case_sensitive: bool = False,
) -> list[tuple[str, str]]:
    """Extract table references via the T-SQL dependency lexer."""
    from mcp_db.analyzer.tsql_refs import extract_table_refs

    return extract_table_refs(
        sql,
        default_database,
        default_schema,
        case_sensitive=case_sensitive,
    )


def extract_exec_calls_regex(sql: str) -> list[str]:
    cleaned = strip_tsql_comments(sql)
    targets: list[str] = []
    seen: set[str] = set()
    for match in _EXEC_RE.finditer(cleaned):
        parts = [g.strip("[]") for g in match.groups() if g]
        if not parts:
            continue
        name = parts[-1]
        if name.startswith("@") or name.lower() in ("sp_configure", "reconfigure"):
            continue
        if len(parts) == 1:
            target = name
        elif len(parts) == 2:
            target = f"{parts[0]}.{parts[1]}"
        elif len(parts) == 3:
            target = f"{parts[0]}.{parts[1]}.{parts[2]}"
        else:
            target = ".".join(parts)
        key = target.lower()
        if key not in seen:
            seen.add(key)
            targets.append(target)
    return targets
