from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from mcp_db.analyzer.join_conditions import (
    edge_label_for_relationship,
    filter_relationships,
    is_valid_column_name,
    lookup_table_columns,
    parse_equality_columns,
    resolve_column_name,
)
from mcp_db.analyzer.names import is_temp_table_qualified
from mcp_db.output.er_annotations import ColumnRole, build_column_roles, role_for
from mcp_db.output.er_format import format_plantuml_column_line
from mcp_db.output.er_normalize import (
    build_qualified_name_map,
    dedupe_qualified_names,
    merge_column_names,
    normalize_relationships,
)
from mcp_db.store.models import ColumnDef, ForeignKey, TableRelationship
_JOIN_CARDINALITY = {
    "INNER": "}o--||",
    "LEFT": "||--o{",
    "RIGHT": "}o--||",
    "FULL": "}o--o{",
    "CROSS": "}o--o{",
    "WHERE": "}o--o{",
    "UNKNOWN": "}o--o{",
}


def generate_plantuml(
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
    """Render PlantUML ER diagram.

    Entity bodies show PKs and join-key columns by default.
    ``all_columns``: show every catalog column in entities.
    Edge labels use catalog column names when ``columns_by_table`` is provided.
    """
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

    lines = [
        f"@startuml {title}",
        "skinparam linetype ortho",
        "skinparam entity {",
        "  BackgroundColor #FEFECE",
        "  BorderColor #333333",
        "}",
        "",
    ]

    alias_map = {name: _alias(name, idx) for idx, name in enumerate(sorted(entities))}
    for name, alias in alias_map.items():
        cols = lookup_table_columns(name, columns_by_table)
        entity_lines = _entity_body_lines(
            name,
            cols,
            join_keys.get(name, set()),
            show_all=show_all,
            catalog_columns=cols,
            column_roles=column_roles,
        )
        lines.extend(_render_entity(alias, label_for(name), entity_lines))
        lines.append("")
    edge_groups: dict[tuple[str, str, str], list[TableRelationship]] = {}
    for rel in valid_relationships:
        key = (rel.left_qualified, rel.right_qualified, rel.join_type)
        edge_groups.setdefault(key, []).append(rel)

    for (left, right, join_type), rels in edge_groups.items():
        if left not in alias_map or right not in alias_map:
            continue
        arrow = _JOIN_CARDINALITY.get(join_type.upper(), "}o--o{")
        label = edge_label_for_relationship(rels[0], columns_by_table)
        label = _escape(label)
        if show_edge_sources and merge_duplicate_edges and len(rels) > 1:
            sources = ", ".join(
                sorted({r.source_qualified or "" for r in rels if r.source_qualified})
            )
            if sources:
                label += f"\\n({sources})"
        if label:
            lines.append(f"{alias_map[left]} {arrow} {alias_map[right]} : {label}")
        else:
            lines.append(f"{alias_map[left]} {arrow} {alias_map[right]}")

    lines.extend(["", "@enduml"])
    return "\n".join(lines)


def _render_entity(alias: str, label: str, entity_lines: list[str]) -> list[str]:
    """PlantUML requires entity fields on separate lines after ``{``."""
    body = entity_lines if entity_lines else ["  --"]
    return [
        f'entity "{_escape(label)}" as {alias} {{',
        *body,
        "}",
    ]


def _entity_label_resolver(seed_tables: list[str]) -> Callable[[str], str]:
    seed_locations = [_parse_qualified(name) for name in seed_tables]
    seed_databases = {loc.database for loc in seed_locations if loc.database}
    multi_database_seeds = len(seed_databases) > 1

    if multi_database_seeds:
        return lambda name: _format_qualified_label(_parse_qualified(name))

    if not seed_locations:
        return lambda name: _parse_qualified(name).object_name

    ref = seed_locations[0]

    def label_for(name: str) -> str:
        loc = _parse_qualified(name)
        if loc.database != ref.database or loc.schema != ref.schema:
            return _format_qualified_label(loc)
        return loc.object_name

    return label_for


class _QualifiedLocation:
    __slots__ = ("database", "schema", "object_name")

    def __init__(self, database: str, schema: str, object_name: str) -> None:
        self.database = database
        self.schema = schema
        self.object_name = object_name


def _parse_qualified(qualified: str) -> _QualifiedLocation:
    parts = [part.strip() for part in qualified.split(".") if part.strip()]
    if len(parts) >= 3:
        return _QualifiedLocation(parts[0], parts[1], parts[2])
    if len(parts) == 2:
        return _QualifiedLocation("", parts[0], parts[1])
    if len(parts) == 1:
        return _QualifiedLocation("", "dbo", parts[0])
    return _QualifiedLocation("", "dbo", qualified)


def _format_qualified_label(loc: _QualifiedLocation) -> str:
    if loc.database:
        return f"{loc.database}.{loc.schema}.{loc.object_name}"
    if loc.schema and loc.schema.lower() != "dbo":
        return f"{loc.schema}.{loc.object_name}"
    return loc.object_name


def _join_key_columns(
    relationships: list[TableRelationship],
    columns_by_table: dict[str, list[ColumnDef]] | None = None,
) -> dict[str, set[str]]:
    columns_by_table = columns_by_table or {}
    keys: dict[str, set[str]] = defaultdict(set)
    for rel in relationships:
        left_meta = lookup_table_columns(rel.left_qualified, columns_by_table)
        right_meta = lookup_table_columns(rel.right_qualified, columns_by_table)
        left_cols, right_cols = parse_equality_columns(rel.condition_text)
        for col in left_cols:
            if is_valid_column_name(col):
                keys[rel.left_qualified].update(
                    merge_column_names(
                        [resolve_column_name(col, left_meta, case_sensitive=False)]
                    )
                )
        for col in right_cols:
            if is_valid_column_name(col):
                keys[rel.right_qualified].update(
                    merge_column_names(
                        [resolve_column_name(col, right_meta, case_sensitive=False)]
                    )
                )
    merged: dict[str, set[str]] = {}
    for table, cols in keys.items():
        merged[table] = merge_column_names(cols)
    return merged


def entity_column_entries(
    qualified: str,
    columns: list[ColumnDef],
    join_keys: set[str],
    *,
    show_all: bool,
    catalog_columns: list[ColumnDef] | None = None,
    column_roles: dict[str, dict[str, ColumnRole]] | None = None,
) -> list[tuple[str, str | None, ColumnRole]]:
    catalog = catalog_columns if catalog_columns is not None else columns
    roles_map = column_roles or {}
    resolved_keys = merge_column_names(
        resolve_column_name(name, catalog, case_sensitive=False) for name in join_keys
    )

    def entry(name: str, dtype: str | None) -> tuple[str, str | None, ColumnRole]:
        return (
            name,
            dtype,
            role_for(roles_map, qualified, name, catalog_columns=catalog),
        )

    if show_all and columns:
        specs: list[tuple[str, str | None, ColumnRole]] = []
        pk_cols = [c for c in columns if c.is_pk]
        fk_cols = [
            c
            for c in columns
            if not c.is_pk
            and role_for(roles_map, qualified, c.column_name, catalog_columns=catalog).fk_targets
        ]
        plain_cols = [c for c in columns if c not in pk_cols and c not in fk_cols]
        for col in pk_cols:
            specs.append(entry(col.column_name, col.data_type))
        for col in fk_cols:
            specs.append(entry(col.column_name, col.data_type))
        for col in plain_cols:
            specs.append(entry(col.column_name, col.data_type))
        return specs

    if not columns:
        return [entry(name, None) for name in sorted(resolved_keys)]

    pk_names = {c.column_name for c in columns if c.is_pk}
    selected: list[ColumnDef] = []
    seen: set[str] = set()
    for col in columns:
        if col.is_pk:
            selected.append(col)
            seen.add(col.column_name.casefold())
    for col in columns:
        if col.column_name.casefold() in {k.casefold() for k in resolved_keys}:
            if col.column_name.casefold() not in seen:
                selected.append(col)
                seen.add(col.column_name.casefold())
    for name in sorted(resolved_keys):
        if not is_valid_column_name(name):
            continue
        if name.casefold() not in seen:
            selected.append(ColumnDef(name, None, True, name in pk_names, None))
    return [entry(c.column_name, c.data_type) for c in selected]


def _entity_body_lines(
    qualified: str,
    columns: list[ColumnDef],
    join_keys: set[str],
    *,
    show_all: bool,
    catalog_columns: list[ColumnDef] | None = None,
    column_roles: dict[str, dict] | None = None,
) -> list[str]:
    entries = entity_column_entries(
        qualified,
        columns,
        join_keys,
        show_all=show_all,
        catalog_columns=catalog_columns,
        column_roles=column_roles,
    )
    if not entries:
        return []
    lines = [
        format_plantuml_column_line(name, dtype, role) for name, dtype, role in entries
    ]
    pk_line_count = sum(1 for _, _, role in entries if role.is_pk)
    if len(lines) > 1 and pk_line_count and pk_line_count < len(lines):
        lines.insert(pk_line_count, "  --")
    return lines


def _alias(qualified: str, index: int) -> str:
    short = qualified.split(".")[-1]
    safe = "".join(ch if ch.isalnum() else "_" for ch in short)
    if not safe:
        safe = f"t{index}"
    return f"{safe}_{index}"


def _escape(text: str) -> str:
    return text.replace('"', "'")
