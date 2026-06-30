from __future__ import annotations

import re
from dataclasses import dataclass, field

_NOLOCK_RE = re.compile(r"\bwith\s*\(\s*nolock\s*\)", re.IGNORECASE)
_GO_RE = re.compile(r"^\s*go\s*$", re.IGNORECASE | re.MULTILINE)
_STRING_SQL_RE = re.compile(
    r"(?:N?'(?:''|[^'])*')",
    re.IGNORECASE,
)

_MIN_FRAGMENT_LEN = 20


def preprocess_tsql(sql: str) -> list[str]:
    """Normalize T-SQL and split into analyzable statements."""
    from mcp_db.analyzer.tsql_dml import (
        extract_dml_fragments,
        is_module_definition,
        strip_tsql_comments,
    )

    cleaned = _NOLOCK_RE.sub("", sql)
    chunks = [part.strip() for part in _GO_RE.split(cleaned) if part.strip()]
    statements: list[str] = []

    for chunk in chunks:
        if is_module_definition(chunk):
            # Do not pass CREATE TRIGGER/PROC/FUNCTION wholesale to sqlglot.
            statements.extend(extract_dml_fragments(chunk))
        else:
            statements.append(chunk)

        # Dynamic SQL in string literals (multi-statement only)
        for match in _STRING_SQL_RE.finditer(chunk):
            literal = match.group(0)
            inner = literal[1:] if literal[0] in "nN" else literal
            inner = inner.strip("N'").strip("'").replace("''", "'")
            if _looks_like_sql(inner) and len(inner) >= _MIN_FRAGMENT_LEN:
                if is_module_definition(inner):
                    statements.extend(extract_dml_fragments(inner))
                else:
                    statements.append(inner)

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for stmt in statements:
        key = strip_tsql_comments(stmt).strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(stmt)
    return unique


def _looks_like_sql(text: str) -> bool:
    upper = text.upper()
    if any(skip in upper for skip in ("MICROSOFT.ACE", "OPENROWSET", "SP_CONFIGURE", "OLEDB")):
        return False
    if not any(kw in upper for kw in (" FROM ", "INSERT INTO", "UPDATE ", "DELETE FROM", "MERGE INTO")):
        return False
    return any(
        kw in upper
        for kw in ("SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "JOIN", "EXEC")
    )


_FRAGMENT_PREVIEW_LEN = 400


def fragment_preview(sql: str, max_len: int = _FRAGMENT_PREVIEW_LEN) -> str:
    one_line = " ".join(sql.split())
    if len(one_line) <= max_len:
        return one_line
    return one_line[: max_len - 3] + "..."


@dataclass
class ParseFailure:
    """Fragment sqlglot could not parse; regex hints help judge impact on dependencies."""
    preview: str
    error: str
    regex_tables: list[str] = field(default_factory=list)
    regex_execs: list[str] = field(default_factory=list)
    fallback_added: bool = False


@dataclass
class AnalysisResult:
    table_usages: list[tuple[str, str, int]] = field(default_factory=list)
    exec_calls: list[tuple[str, int]] = field(default_factory=list)
    joins: list[tuple[str, str, str, str | None, int]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    failed_fragments: list[ParseFailure] = field(default_factory=list)
