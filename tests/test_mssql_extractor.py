from __future__ import annotations

from mcp_db.extractors.mssql import _TYPE_MAP


def test_mssql_type_map_handles_padded_type_codes() -> None:
    assert _TYPE_MAP.get("U") == "TABLE"
    assert _TYPE_MAP.get("U ".strip()) == "TABLE"
    assert _TYPE_MAP.get("P ".strip()) == "PROCEDURE"
