from __future__ import annotations

import pytest

from mcp_db.config import IndexerConfig
from mcp_db.indexer.filters import is_object_excluded, should_index_object


@pytest.mark.parametrize(
    ("schema", "name", "patterns", "expected"),
    [
        ("dbo", "xxx_USP_Test", ["xxx_*"], True),
        ("dbo", "usp_SendOtkazy", ["xxx_*"], False),
        ("dbo", "XXX_Foo", ["xxx_*"], True),
        ("dbo", "tmp_data", ["dbo.tmp_*"], True),
        ("dbo", "tmp_data", ["tmp_*"], True),
        ("other", "tmp_data", ["dbo.tmp_*"], False),
        ("dbo", "MyTable", [], False),
    ],
)
def test_is_object_excluded(
    schema: str, name: str, patterns: list[str], expected: bool
) -> None:
    assert is_object_excluded(schema, name, patterns) is expected


def test_should_index_object_respects_schemas() -> None:
    indexer = IndexerConfig(
        include_schemas=["dbo"],
        exclude_schemas=["sys"],
        exclude_object_patterns=["xxx_*"],
    )
    assert should_index_object("dbo", "Orders", indexer) is True
    assert should_index_object("sys", "objects", indexer) is False
    assert should_index_object("other", "Orders", indexer) is False
    assert should_index_object("dbo", "xxx_Legacy", indexer) is False
