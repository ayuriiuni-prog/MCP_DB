from __future__ import annotations

from mcp_db.output.er_annotations import ColumnRole
from mcp_db.store.models import ColumnDef


def format_plantuml_column_line(
    name: str,
    data_type: str | None,
    role: ColumnRole,
) -> str:
    safe_name = name.replace('"', "'")
    dtype = (data_type or "").replace('"', "'")
    prefix = "* " if role.is_pk else "  "
    stereotype = _plantuml_stereotype(role)
    if dtype and stereotype:
        return f"{prefix}{safe_name} : {dtype} {stereotype}"
    if dtype:
        return f"{prefix}{safe_name} : {dtype}"
    if stereotype:
        return f"{prefix}{safe_name} {stereotype}"
    return f"{prefix}{safe_name}"


def format_mermaid_column_line(
    name: str,
    data_type: str | None,
    role: ColumnRole,
) -> str:
    safe_name = name.replace('"', "'")
    dtype = (data_type or "string").strip() or "string"
    flags: list[str] = []
    if role.is_pk:
        flags.append("PK")
    if role.fk_targets:
        flags.append("FK")
    flag_suffix = f" {' '.join(flags)}" if flags else ""
    return f"{dtype} {safe_name}{flag_suffix}".strip()


def _plantuml_stereotype(role: ColumnRole) -> str:
    if role.is_pk and role.fk_targets:
        return "<<PK,FK>>"
    if role.is_pk:
        return "<<PK>>"
    if role.fk_targets:
        return "<<FK>>"
    return ""
