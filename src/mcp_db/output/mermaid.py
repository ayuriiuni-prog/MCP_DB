from __future__ import annotations

from collections.abc import Callable

from mcp_db.analyzer.join_conditions import (
    edge_label_for_relationship,
    filter_relationships,
    lookup_table_columns,
)
from mcp_db.analyzer.names import is_temp_table_qualified
from mcp_db.output.er_annotations import build_column_roles
from mcp_db.output.er_format import format_mermaid_column_line
from mcp_db.output.er_normalize import (
    build_qualified_name_map,
    dedupe_qualified_names,
    normalize_relationships,
)
from mcp_db.output.plantuml import (
    _entity_label_resolver,
    _escape,
    _join_key_columns,
    entity_column_entries,
)
from mcp_db.store.models import ColumnDef, ForeignKey, TableRelationship

_MERMAID_CARDINALITY = {
    "INNER": "}o--||",
    "LEFT": "}o--||",
    "RIGHT": "||--o{",
    "FULL": "}o--o{",
    "CROSS": "}o--o{",
    "WHERE": "}o--o{",
    "UNKNOWN": "}o--o{",
}


def generate_mermaid(
    tables: list[str],
    relationships: list[TableRelationship],
    *,
    title: str = "table_relationships",
    columns_by_table: dict[str, list[ColumnDef]] | None = None,
    all_columns: bool = False,
    merge_duplicate_edges: bool = True,
    show_edge_sources: bool = False,
    foreign_keys_by_table: dict[str, list[ForeignKey]] | None = None,
) -> str:
    """Render Mermaid erDiagram (entity-relationship)."""
    show_all = all_columns
    columns_by_table = columns_by_table or {}

    name_map = build_qualified_name_map(
        [
            *tables,
            *(rel.left_qualified for rel in relationships),
            *(rel.right_qualified for rel in relationships),
        ],
        columns_by_table,
    )
    relationships = normalize_relationships(relationships, name_map)
    tables = dedupe_qualified_names(tables, name_map)
    entities = dedupe_qualified_names(
        [
            *tables,
            *(rel.left_qualified for rel in relationships),
            *(rel.right_qualified for rel in relationships),
        ],
        name_map,
    )
    entities = [name for name in entities if not is_temp_table_qualified(name)]

    valid_relationships = filter_relationships(relationships)
    join_keys = _join_key_columns(valid_relationships, columns_by_table)
    label_for = _entity_label_resolver(tables)
    column_roles = build_column_roles(
        columns_by_table, label_for, foreign_keys_by_table
    )
    entity_id = _mermaid_entity_ids(entities, label_for)

    lines = [f"%% {title}", "erDiagram"]

    for name in entities:
        cols = lookup_table_columns(name, columns_by_table)
        entries = entity_column_entries(
            name,
            cols,
            join_keys.get(name, set()),
            show_all=show_all,
            catalog_columns=cols,
            column_roles=column_roles,
        )
        if entries:
            lines.append(f"    {_mermaid_ref(entity_id[name])} {{")
            for col_name, dtype, role in entries:
                lines.append(f"        {format_mermaid_column_line(col_name, dtype, role)}")
            lines.append("    }")

    edge_groups: dict[tuple[str, str, str], list[TableRelationship]] = {}
    for rel in valid_relationships:
        key = (rel.left_qualified, rel.right_qualified, rel.join_type)
        edge_groups.setdefault(key, []).append(rel)

    for (left, right, join_type), rels in edge_groups.items():
        if left not in entity_id or right not in entity_id:
            continue
        arrow = _MERMAID_CARDINALITY.get(join_type.upper(), "}o--o{")
        label = edge_label_for_relationship(rels[0], columns_by_table)
        if show_edge_sources and merge_duplicate_edges and len(rels) > 1:
            sources = ", ".join(
                sorted({r.source_qualified or "" for r in rels if r.source_qualified})
            )
            if sources:
                label = f"{label} ({sources})" if label else sources
        left_ref = _mermaid_ref(entity_id[left])
        right_ref = _mermaid_ref(entity_id[right])
        if label:
            lines.append(f'    {left_ref} {arrow} {right_ref} : "{_escape(label)}"')
        else:
            lines.append(f"    {left_ref} {arrow} {right_ref}")

    return "\n".join(lines)


def _mermaid_entity_ids(
    entities: list[str], label_for: Callable[[str], str]
) -> dict[str, str]:
    ids: dict[str, str] = {}
    used: set[str] = set()
    for name in entities:
        base = _sanitize_mermaid_id(label_for(name))
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used.add(candidate)
        ids[name] = candidate
    return ids


def _sanitize_mermaid_id(label: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in label)
    cleaned = cleaned.strip("_") or "entity"
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def _mermaid_ref(entity_id: str) -> str:
    if entity_id.isidentifier():
        return entity_id
    return f'"{entity_id}"'
