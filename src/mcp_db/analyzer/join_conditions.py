from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from mcp_db.analyzer.names import canonical_key

if TYPE_CHECKING:
    from mcp_db.store.models import ColumnDef, TableRelationship
_NAME_BODY = r"[\w\u0400-\u04FF][\w\u0400-\u04FF\-]*"
_IDENT = rf"(?:\[([^\]]+)\]|({_NAME_BODY}))"
_COL_REF = re.compile(
    rf"(?:\[?(#?{_NAME_BODY})\]?\.)?{_IDENT}",
    re.IGNORECASE,
)

_NUMERIC_LITERAL = re.compile(r"^-?\d+(\.\d+)?$")
_IDENTIFIER = re.compile(
    rf"^(?:\[([^\]]+)\]|({_NAME_BODY}))$",
    re.IGNORECASE,
)

_SQL_KEYWORDS = frozenset(
    {
        "open",
        "fetch",
        "drop",
        "while",
        "into",
        "from",
        "select",
        "insert",
        "update",
        "delete",
        "create",
        "table",
        "is",
        "not",
        "null",
        "and",
        "or",
        "inner",
        "join",
        "outer",
        "on",
        "where",
        "group",
        "order",
        "by",
        "as",
        "with",
        "nolock",
        "begin",
        "end",
        "goto",
        "return",
        "case",
        "when",
        "then",
        "else",
        "in",
        "exists",
        "like",
        "top",
        "set",
        "declare",
        "cursor",
        "next",
        "status",
        "execute",
        "exec",
        "print",
        "if",
        "object_id",
        "tempdb",
        "convert",
        "cast",
        "object",
        "use",
    }
)

_INVALID_CONDITION_RE = re.compile(
    r"(?:@@\w+|OBJECT_ID|tempdb|'\)|'\s*,|DROP\s+TABLE|FETCH\s+NEXT|OPEN\s+\w+|"
    r"WHILE\s*\(|IS\s+NOT\s+NULL|;\s*DROP|CURSOR\b)",
    re.IGNORECASE,
)


def is_valid_column_name(name: str | None) -> bool:
    """Reject numeric literals, parameters, SQL fragments, and keywords."""
    if not name:
        return False
    token = name.strip()
    if not token or len(token) > 128:
        return False
    if token.startswith("[") and token.endswith("]"):
        token = token[1:-1].strip()
    if not token:
        return False
    if re.search(r"\s", token):
        return False
    if token[0] in "@#[" or token[0].isdigit() or any(
        ch in token for ch in "()'\",;`\n\r"
    ):
        return False
    if _NUMERIC_LITERAL.fullmatch(token):
        return False
    if token.casefold() in _SQL_KEYWORDS:
        return False
    if not _IDENTIFIER.fullmatch(token):
        return False
    if re.search(r"\b(drop|fetch|open|while|insert|select|create|table)\b", token, re.I):
        return False
    return True


def is_valid_join_condition(condition: str | None) -> bool:
    if not condition or not condition.strip():
        return False
    if "\n" in condition or "\r" in condition:
        return False
    if _INVALID_CONDITION_RE.search(condition):
        return False
    left_cols, right_cols = parse_equality_columns(condition)
    if left_cols and right_cols:
        return True
    return False


def is_spurious_self_relationship(
    rel: TableRelationship,
    *,
    case_sensitive: bool = False,
) -> bool:
    """Drop inferred self-edges (alias/WHERE noise); keep catalog FK self-references."""
    if canonical_key(rel.left_qualified) != canonical_key(rel.right_qualified):
        return False
    if (rel.confidence or "inferred") == "fk":
        return False
    left_cols, right_cols = parse_equality_columns(rel.condition_text)
    if not left_cols or not right_cols:
        return True
    return all(
        (left == right if case_sensitive else left.casefold() == right.casefold())
        for left, right in zip(left_cols, right_cols)
    )


def filter_relationships(
    relationships: list[TableRelationship],
    *,
    case_sensitive: bool = False,
) -> list[TableRelationship]:
    return [
        rel
        for rel in relationships
        if is_valid_join_condition(rel.condition_text)
        and not is_spurious_self_relationship(rel, case_sensitive=case_sensitive)
    ]


def resolve_column_name(
    parsed_name: str,
    columns: list[Any],
    *,
    case_sensitive: bool = False,
) -> str:
    """Map a name from SQL text to the catalog column name (case-insensitive)."""
    if not columns:
        return parsed_name
    if case_sensitive:
        for col in columns:
            if col.column_name == parsed_name:
                return col.column_name
        return parsed_name
    fold = parsed_name.casefold()
    for col in columns:
        if col.column_name.casefold() == fold:
            return col.column_name
    return parsed_name


def lookup_table_columns(
    qualified: str,
    columns_by_table: dict[str, list[Any]],
) -> list[Any]:
    if qualified in columns_by_table:
        return columns_by_table[qualified]
    target = canonical_key(qualified)
    for name, cols in columns_by_table.items():
        if canonical_key(name) == target:
            return cols
    return []


def edge_label_from_condition(
    condition: str | None,
    *,
    left_columns: list[Any] | None = None,
    right_columns: list[Any] | None = None,
    case_sensitive: bool = False,
) -> str:
    """Edge label using catalog column names when column metadata is available."""
    if not is_valid_join_condition(condition):
        return ""
    left_cols, right_cols = parse_equality_columns(condition)
    left_meta = left_columns or []
    right_meta = right_columns or []
    pairs: list[str] = []
    for left, right in zip(left_cols, right_cols):
        left_name = resolve_column_name(left, left_meta, case_sensitive=case_sensitive)
        right_name = resolve_column_name(right, right_meta, case_sensitive=case_sensitive)
        pairs.append(f"{left_name} = {right_name}")
    return "\\n".join(pairs)


def edge_label_for_relationship(
    rel: TableRelationship,
    columns_by_table: dict[str, list[Any]],
    *,
    case_sensitive: bool = False,
) -> str:
    left_cols = lookup_table_columns(rel.left_qualified, columns_by_table)
    right_cols = lookup_table_columns(rel.right_qualified, columns_by_table)
    return edge_label_from_condition(
        rel.condition_text,
        left_columns=left_cols,
        right_columns=right_cols,
        case_sensitive=case_sensitive,
    )


def column_name_from_ref(fragment: str) -> str | None:
    fragment = fragment.strip().strip("()")
    if not fragment or "@@" in fragment or "@" in fragment:
        return None
    if "." in fragment:
        tail = fragment.rsplit(".", 1)[-1].strip()
        if tail.startswith("[") and tail.endswith("]"):
            tail = tail[1:-1]
        return tail if is_valid_column_name(tail) else None
    match = _COL_REF.search(fragment)
    if not match:
        return None
    token = match.group(2) or match.group(3)
    return token if is_valid_column_name(token) else None


def strip_table_qualifiers(text: str) -> str:
    """Remove table/alias prefixes; keep only valid column identifiers."""
    tokens: list[str] = []

    def repl(match: re.Match[str]) -> str:
        token = match.group(1) or match.group(2) or ""
        if is_valid_column_name(token):
            tokens.append(token)
        return token

    cleaned = re.sub(
        r"(?:\[?[\w\u0400-\u04FF]+\]?\.)+"
        r"(?:\[([^\]]+)\]|([\w\u0400-\u04FF][\w\u0400-\u04FF\-]*))",
        repl,
        text,
    )
    if tokens:
        return " ".join(tokens)
    bare = re.findall(
        rf"(?:\[([^\]]+)\]|({_NAME_BODY}))",
        cleaned,
        flags=re.IGNORECASE,
    )
    valid = [g[0] or g[1] for g in bare if is_valid_column_name(g[0] or g[1])]
    return " ".join(valid)


def parse_equality_columns(condition: str | None) -> tuple[list[str], list[str]]:
    """Split ON/WHERE equalities into left/right column names (no table prefixes)."""
    if not condition:
        return [], []
    left_cols: list[str] = []
    right_cols: list[str] = []
    for chunk in re.split(r"\bAND\b", condition, flags=re.IGNORECASE):
        chunk = chunk.strip().strip("()")
        if "=" not in chunk:
            continue
        if re.search(r"[<>!]=?|<>", chunk):
            continue
        lhs, _, rhs = chunk.partition("=")
        left = column_name_from_ref(lhs)
        right = column_name_from_ref(rhs)
        if left and right:
            left_cols.append(left)
            right_cols.append(right)
    return left_cols, right_cols
