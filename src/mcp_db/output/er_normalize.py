from __future__ import annotations

from collections.abc import Callable, Iterable

from mcp_db.analyzer.names import canonical_key, merge_case_variant
from mcp_db.store.models import ColumnDef, TableRelationship


def merge_case_insensitive_name(existing: str, new: str) -> str:
    """Pick one spelling for the same case-insensitive identifier."""
    return merge_case_variant(existing, new, case_sensitive=False)


def register_qualified_name(names: dict[str, str], qualified: str) -> None:
    """Map canonical_key -> preferred qualified name."""
    key = canonical_key(qualified)
    if key in names:
        names[key] = merge_case_insensitive_name(names[key], qualified)
    else:
        names[key] = qualified


def build_qualified_name_map(
    names: Iterable[str],
    columns_by_table: dict[str, list[ColumnDef]] | None = None,
) -> dict[str, str]:
    """canonical_key -> catalog-style qualified name."""
    result: dict[str, str] = {}
    for name in names:
        register_qualified_name(result, name)
    for name in (columns_by_table or {}):
        register_qualified_name(result, name)
    return result


def normalize_qualified(
    qualified: str,
    name_map: dict[str, str],
    *,
    case_sensitive: bool = False,
) -> str:
    if case_sensitive:
        return qualified
    return name_map.get(canonical_key(qualified), qualified)


def normalize_relationships(
    relationships: list[TableRelationship],
    name_map: dict[str, str],
    *,
    case_sensitive: bool = False,
) -> list[TableRelationship]:
    if case_sensitive:
        return relationships
    normalized: list[TableRelationship] = []
    for rel in relationships:
        normalized.append(
            TableRelationship(
                left_qualified=normalize_qualified(rel.left_qualified, name_map),
                right_qualified=normalize_qualified(rel.right_qualified, name_map),
                join_type=rel.join_type,
                condition_text=rel.condition_text,
                source_qualified=rel.source_qualified,
                occurrence_index=rel.occurrence_index,
                confidence=rel.confidence,
            )
        )
    return normalized


def dedupe_qualified_names(
    names: Iterable[str],
    name_map: dict[str, str],
    *,
    case_sensitive: bool = False,
) -> list[str]:
    if case_sensitive:
        return sorted(set(names))
    unique: dict[str, str] = {}
    for name in names:
        key = canonical_key(name)
        preferred = normalize_qualified(name, name_map, case_sensitive=False)
        if key in unique:
            unique[key] = merge_case_insensitive_name(unique[key], preferred)
        else:
            unique[key] = preferred
    return sorted(unique.values())


def merge_column_names(names: Iterable[str]) -> set[str]:
    """Deduplicate column identifiers case-insensitively."""
    merged: dict[str, str] = {}
    for name in names:
        fold = name.casefold()
        if fold in merged:
            merged[fold] = merge_case_insensitive_name(merged[fold], name)
        else:
            merged[fold] = name
    return set(merged.values())


def make_qualified_resolver(
    name_map: dict[str, str],
    *,
    case_sensitive: bool = False,
) -> Callable[[str], str]:
    def resolve(name: str) -> str:
        return normalize_qualified(name, name_map, case_sensitive=case_sensitive)

    return resolve
