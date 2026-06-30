from __future__ import annotations

from mcp_db.extractors.base import ExtractedObject
from mcp_db.extractors.postgresql import _merge_extracted_objects


def _obj(schema: str, name: str, object_type: str, definition: str | None = None) -> ExtractedObject:
    return ExtractedObject(
        database_name="site",
        schema_name=schema,
        object_name=name,
        object_type=object_type,
        definition=definition,
        columns=[],
        foreign_keys=[],
    )


def test_merge_extracted_objects_prefers_richer_routine() -> None:
    catalog = [_obj("warehouse", "add_order_to_report", "TABLE")]
    routines = [
        _obj("warehouse", "add_order_to_report", "FUNCTION", "CREATE FUNCTION ... short body"),
        _obj(
            "warehouse",
            "add_order_to_report",
            "FUNCTION",
            "CREATE FUNCTION ... inner join warehouse.orders o join warehouse.orders_list ol",
        ),
    ]
    merged = _merge_extracted_objects(catalog, routines)
    by_name = {(o.object_name, o.object_type): o for o in merged}
    chosen = by_name[("add_order_to_report", "FUNCTION")]
    assert "inner join" in (chosen.definition or "").lower()
