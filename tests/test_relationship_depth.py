from __future__ import annotations

import pytest

from mcp_db.config import load_config
from mcp_db.output.mermaid import generate_mermaid
from mcp_db.store import create_repository
from mcp_db.store.models import TableRelationship
from mcp_db.store.repository import MetadataRepository


@pytest.fixture
def repo(tmp_path) -> MetadataRepository:
    cfg_path = tmp_path / "config.yaml"
    db_path = tmp_path / "meta.db"
    cfg_path.write_text(
        f"""
metadata_store:
  driver: sqlite
  sqlite_path: {db_path.as_posix()}
sources: []
""",
        encoding="utf-8",
    )
    config = load_config(cfg_path)
    repository = create_repository(config)
    yield repository
    repository.close()


def _seed_graph(repo: MetadataRepository) -> None:
    sid = repo.upsert_source("gbd_prod", "mssql", "localhost", case_sensitive=False)
    proc_id = repo.upsert_object(
        sid, "GBD_SQL", "dbo", "usp_test", "PROCEDURE", "CREATE PROC p AS SELECT 1", "h"
    )
    for name in ("Заказы", "Клиенты", "Позиции", "Склад"):
        repo.upsert_object(sid, "GBD_SQL", "dbo", name, "TABLE", None, None)

    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="GBD_SQL.dbo.usp_test",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Позиции",
            join_type="INNER",
            condition_text="Заказы.NГлавный = Позиции.NЗаказа",
            source_qualified="GBD_SQL.dbo.usp_test",
            occurrence_index=2,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Позиции",
            right_qualified="GBD_SQL.dbo.Склад",
            join_type="LEFT",
            condition_text="Позиции.NСклад = Склад.NСклад",
            source_qualified="GBD_SQL.dbo.usp_test",
            occurrence_index=3,
        ),
    ]
    repo.replace_relationships_for_source(proc_id, rels)


def _rel_pairs(rels: list[TableRelationship]) -> set[tuple[str, str]]:
    return {
        (rel.left_qualified, rel.right_qualified)
        for rel in rels
    }


def test_depth_default_single_table_neighbors(repo: MetadataRepository) -> None:
    _seed_graph(repo)
    rels = repo.get_relationships_for_tables(["GBD_SQL.dbo.Заказы"])
    pairs = _rel_pairs(rels)
    assert ("GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Клиенты") in pairs
    assert ("GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Позиции") in pairs
    assert all("Склад" not in left and "Склад" not in right for left, right in pairs)


def test_depth_default_list_internal_only(repo: MetadataRepository) -> None:
    _seed_graph(repo)
    rels = repo.get_relationships_for_tables(
        ["GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Клиенты", "GBD_SQL.dbo.Позиции"]
    )
    pairs = _rel_pairs(rels)
    assert ("GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Клиенты") in pairs
    assert ("GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Позиции") in pairs
    assert all("Склад" not in left and "Склад" not in right for left, right in pairs)


def test_depth_zero_explicit_list_internal_only(repo: MetadataRepository) -> None:
    _seed_graph(repo)
    rels = repo.get_relationships_for_tables(
        ["GBD_SQL.dbo.Заказы", "GBD_SQL.dbo.Склад"], depth=0
    )
    assert rels == []


def test_depth_two_expands_second_hop(repo: MetadataRepository) -> None:
    _seed_graph(repo)
    rels = repo.get_relationships_for_tables(["GBD_SQL.dbo.Заказы"], depth=2)
    tables = {name for pair in _rel_pairs(rels) for name in pair}
    assert "GBD_SQL.dbo.Склад" in tables


def test_generate_mermaid_basic() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.Заказы",
            right_qualified="GBD_SQL.dbo.Клиенты",
            join_type="INNER",
            condition_text="Заказы.Клиент = Клиенты.NКлиента",
            source_qualified="test",
            occurrence_index=1,
        )
    ]
    diagram = generate_mermaid(["GBD_SQL.dbo.Заказы"], rels)
    assert "erDiagram" in diagram
    assert "Клиент = NКлиента" in diagram
    assert "Заказы" in diagram
    assert "Клиенты" in diagram
