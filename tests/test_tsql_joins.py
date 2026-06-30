from __future__ import annotations

from mcp_db.analyzer.parser import analyze_sql, analysis_to_relationships
from mcp_db.analyzer.tsql_dml import extract_dml_fragments
from mcp_db.analyzer.tsql_joins import extract_joins_regex


def test_regex_join_extraction() -> None:
    sql = (
        "FROM Заказы z INNER JOIN orderdrop od ON z.NГлавный = od.NГлавный "
        "WHERE z.Клиент = 1"
    )
    joins = extract_joins_regex(sql, "GBD_SQL", "dbo")
    assert any(
        left.endswith(".Заказы") and right.endswith(".orderdrop")
        for left, right, _j, _c in joins
    )


def test_regex_join_skips_inserted_deleted() -> None:
    sql = (
        "FROM inserted i LEFT JOIN deleted d ON i.Счетчик = d.Счетчик "
        "INNER JOIN GBD_SQL.dbo.Заказы z ON z.NГлавный = i.NГлавный"
    )
    joins = extract_joins_regex(sql, "GBD_SQL", "dbo")
    tables = {left.split(".")[-1] for left, right, _, _ in joins} | {
        right.split(".")[-1] for left, right, _, _ in joins
    }
    assert "inserted" not in tables
    assert "deleted" not in tables
    assert "Заказы" in tables


def test_glued_trigger_fragments_split() -> None:
    sql = """
    CREATE TRIGGER tr_test ON dbo.Заказы AFTER INSERT AS
    BEGIN
    insert into log (id) select 1 from inserted
    INSERT INTO GBD_SQL.dbo.Заказы_log (NГлавный) SELECT i.NГлавный FROM inserted i
    END
    """
    frags = extract_dml_fragments(sql)
    assert len(frags) >= 2


def test_join_dedupe_case() -> None:
    sql = "FROM заказы z INNER JOIN dbo.Клиенты c ON z.Клиент = c.NКлиента"
    analysis = analyze_sql(sql, default_database="GBD_SQL", default_schema="dbo")
    rels = analysis_to_relationships(analysis, "test", "GBD_SQL", "dbo")
    zakazy_rels = [r for r in rels if "заказы" in r.left_qualified.casefold()]
    assert len(zakazy_rels) >= 1
    for r in zakazy_rels:
        assert r.left_qualified.casefold().endswith(".заказы")
