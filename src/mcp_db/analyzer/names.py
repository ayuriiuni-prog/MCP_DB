from __future__ import annotations

import re

# Well-known T-SQL schema names (first segment of a 2-part name is schema, not database).
_KNOWN_SCHEMAS = frozenset(
    {
        "dbo",
        "sys",
        "guest",
        "public",
        "information_schema",
        "db_owner",
        "db_accessadmin",
        "db_securityadmin",
        "db_ddladmin",
        "db_backupoperator",
        "db_datareader",
        "db_datawriter",
        "db_denydatareader",
        "db_denydatawriter",
    }
)

_SKIP_OBJECT_NAMES = frozenset(
    {
        "inserted",
        "deleted",
        "ap",
        "sysobjects",
        "syscolumns",
        "sys",
        "openrowset",
        "opendatasource",
        "openquery",
        "openxml",
        "sp_configure",
        "reconfigure",
        "object_id",
        "newid",
        "getdate",
        "suser_sname",
        "isnull",
        "substring",
        "upper",
        "lower",
        "cast",
        "convert",
        "datepart",
        "format",
        "count",
        "sum",
        "max",
        "min",
        "case",
        "exists",
        "select",
        "from",
        "where",
        "and",
        "or",
        "not",
        "null",
        "with",
        "nolock",
    }
)


def is_case_insensitive_collation(collation: str | None) -> bool:
    """Return True when SQL Server treats unquoted identifiers as case-insensitive."""
    if not collation:
        return True
    upper = collation.upper()
    if "_CS_" in upper:
        return False
    if "_CI_" in upper:
        return True
    if "_BIN" in upper:
        return False
  # Cyrillic_General_CI_AS and most Windows collations default to CI.
    return True


def comparison_style_is_case_sensitive(comparison_style: int | None) -> bool:
    """DATABASEPROPERTYEX ComparisonStyle: 0 = CI, 1 = CS."""
    if comparison_style is None:
        return False
    return int(comparison_style) == 1


def is_temp_table(name: str) -> bool:
    """Local/session temp tables (#...) used as join bridges in procedures."""
    return name.startswith("#")


def is_temp_table_qualified(qualified: str) -> bool:
    return is_temp_table(qualified.split(".")[-1])


def normalize_qualified(
    name: str,
    default_database: str,
    default_schema: str = "dbo",
    *,
    case_sensitive: bool = False,
) -> str:
    """Normalize db.schema.object; treat 2-part names as schema.object within default_database."""
    cleaned = name.strip().strip("[]").strip()
    if not cleaned or cleaned.startswith("@") or cleaned == "(":
        return cleaned

    parts = [_clean_part(p) for p in _split_qualified(cleaned) if _clean_part(p)]
    if not parts:
        return cleaned

    obj = parts[-1]
    if is_temp_table(obj):
        return f"{default_database}.{default_schema}.{obj}"
    if _should_skip_object(obj):
        return cleaned

    if len(parts) == 1:
        qualified = f"{default_database}.{default_schema}.{parts[0]}"
    elif len(parts) == 2:
        first, second = parts
        if _looks_like_database(first, default_database):
            qualified = f"{first}.{default_schema}.{second}"
        else:
            qualified = f"{default_database}.{first}.{second}"
    else:
        qualified = ".".join(parts[:3])

    return qualified if case_sensitive else qualified


def canonical_key(qualified: str) -> str:
    """Stable lookup key for case-insensitive identifier matching."""
    return qualified.casefold()


def resolve_canonical_qualified(
    qualified: str,
    *,
    database_name: str,
    schema_name: str,
    object_name: str,
) -> str:
    """Return catalog-qualified name using authoritative object_name casing."""
    return f"{database_name}.{schema_name}.{object_name}"


def _clean_part(part: str) -> str:
    return part.strip().strip("[]").strip()


def _split_qualified(name: str) -> list[str]:
    if "." not in name:
        return [name]
    return name.split(".")


def _looks_like_database(segment: str, default_database: str) -> bool:
    seg = segment.casefold()
    if seg == default_database.casefold():
        return True
    if seg in _KNOWN_SCHEMAS:
        return False
    # 3-part refs use database as first segment; schemas are usually short fixed names.
    return seg not in _KNOWN_SCHEMAS and len(segment) > 3 and segment.isascii()


def _should_skip_object(name: str) -> bool:
    lower = name.casefold()
    if lower in _SKIP_OBJECT_NAMES:
        return True
    if is_temp_table(name):
        return False
    if lower.startswith("@") or lower.startswith("$"):
        return True
    if ":" in name:
        return True
    if lower in {"(", ")"}:
        return True
    return False


def parse_qualified_name(
    qualified: str,
    *,
    default_database: str = "",
    default_schema: str = "dbo",
) -> tuple[str | None, str | None, str | None, str | None]:
    """Return (server_name, database, schema, object_name) for lookup."""
    cleaned = qualified.strip()
    if not cleaned:
        return None, None, None, None

    server_name: str | None = None
    rest = cleaned
    if "/" in cleaned:
        server_name, rest = cleaned.split("/", 1)

    segments = [_clean_part(p) for p in _split_qualified(rest) if _clean_part(p)]
    if not segments:
        return server_name, None, None, None

    if len(segments) == 1:
        db = default_database or None
        return server_name, db, default_schema, segments[0]
    if len(segments) == 2:
        first, second = segments
        if default_database and _looks_like_database(first, default_database):
            return server_name, first, default_schema, second
        db = default_database or None
        return server_name, db, first, second
    return server_name, segments[0], segments[1], segments[2]


def merge_case_variant(existing: str, new: str, *, case_sensitive: bool) -> str:
    """Pick the better-cased qualified name when deduplicating usages."""
    if case_sensitive:
        return existing
    if existing == new:
        return existing
    # Prefer names with uppercase Cyrillic/Latin (catalog-style) over all-lower sqlglot output.
    if existing.casefold() == new.casefold():
        if _has_uppercase_letters(existing) and not _has_uppercase_letters(new):
            return existing
        if _has_uppercase_letters(new) and not _has_uppercase_letters(existing):
            return new
    return existing


def _has_uppercase_letters(text: str) -> bool:
    return any(ch.isupper() for ch in text)
