from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from mcp_db.analyzer.join_conditions import lookup_table_columns, resolve_column_name
from mcp_db.store.models import ColumnDef, ForeignKey


@dataclass
class ColumnRole:
    is_pk: bool = False
    fk_targets: list[str] = field(default_factory=list)


def build_column_roles(
    columns_by_table: dict[str, list[ColumnDef]],
    label_for: Callable[[str], str],
    foreign_keys_by_table: dict[str, list[ForeignKey]] | None = None,
) -> dict[str, dict[str, ColumnRole]]:
    """PK from catalog; FK only from declared database foreign keys."""
    roles: dict[str, dict[str, ColumnRole]] = defaultdict(dict)
    foreign_keys_by_table = foreign_keys_by_table or {}

    for qualified, columns in columns_by_table.items():
        for col in columns:
            if col.is_pk:
                role = roles[qualified].setdefault(col.column_name, ColumnRole())
                role.is_pk = True

    for qualified, foreign_keys in foreign_keys_by_table.items():
        columns = lookup_table_columns(qualified, columns_by_table)
        for fk in foreign_keys:
            if not fk.ref_qualified or not fk.ref_column_name:
                continue
            column_name = resolve_column_name(
                fk.column_name, columns, case_sensitive=False
            )
            if _catalog_is_pk(column_name, columns):
                continue
            column_name = _role_column_key(roles, qualified, column_name)
            target = f"{label_for(fk.ref_qualified)}.{fk.ref_column_name}"
            _add_fk(roles, qualified, column_name, target)

    return dict(roles)


def role_for(
    roles: dict[str, dict[str, ColumnRole]],
    table_qualified: str,
    column_name: str,
    *,
    catalog_columns: list[ColumnDef],
) -> ColumnRole:
    table_roles = roles.get(table_qualified, {})
    if column_name in table_roles:
        return table_roles[column_name]
    for name, role in table_roles.items():
        if name.casefold() == column_name.casefold():
            return role
    is_pk = _catalog_is_pk(column_name, catalog_columns)
    return ColumnRole(is_pk=is_pk)


def _catalog_is_pk(column_name: str, columns: list[ColumnDef]) -> bool:
    fold = column_name.casefold()
    for col in columns:
        if col.column_name.casefold() == fold:
            return col.is_pk
    return False


def _add_fk(
    roles: dict[str, dict[str, ColumnRole]],
    table_qualified: str,
    column_name: str,
    target: str,
) -> None:
    column_name = _role_column_key(roles, table_qualified, column_name)
    role = roles[table_qualified].setdefault(column_name, ColumnRole())
    if target not in role.fk_targets:
        role.fk_targets.append(target)
    role.fk_targets.sort()


def _role_column_key(
    roles: dict[str, dict[str, ColumnRole]],
    table_qualified: str,
    column_name: str,
) -> str:
    table_roles = roles.get(table_qualified, {})
    fold = column_name.casefold()
    for name in table_roles:
        if name.casefold() == fold:
            return name
    return column_name
