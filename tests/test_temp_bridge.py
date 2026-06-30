from __future__ import annotations

from mcp_db.analyzer.temp_bridge import bridge_temp_table_relationships
from mcp_db.analyzer.tsql_joins import extract_joins_regex
from mcp_db.store.models import TableRelationship


def test_extract_joins_regex_parses_hash_temp_table() -> None:
    sql = (
        "SELECT * FROM GBD_SQL.dbo.ДеталиДляДокументов "
        "INNER JOIN #tmp_Приход ON #tmp_Приход.code=ДеталиДляДокументов.code"
    )
    joins = extract_joins_regex(sql, "GBD_SQL", "dbo")
    assert len(joins) == 1
    left, right, _jt, _cond = joins[0]
    assert left.endswith("#tmp_Приход") or right.endswith("#tmp_Приход")
    assert "ДеталиДляДокументов" in left or "ДеталиДляДокументов" in right


def test_bridge_temp_table_links_permanent_tables_by_shared_column() -> None:
    rels = [
        TableRelationship(
            left_qualified="GBD_SQL.dbo.ДеталиДляДокументов",
            right_qualified="GBD_SQL.dbo.#tmp_Приход",
            join_type="INNER",
            condition_text="ДеталиДляДокументов.code=#tmp_Приход.code",
            source_qualified="GBD_SQL.dbo.USP_ОбработкаДанныхСоСклада",
            occurrence_index=1,
        ),
        TableRelationship(
            left_qualified="GBD_SQL.dbo.ДеталиДляДокументовВУпаковке",
            right_qualified="GBD_SQL.dbo.#tmp_Приход",
            join_type="INNER",
            condition_text="#tmp_Приход.code=ДеталиДляДокументовВУпаковке.code",
            source_qualified="GBD_SQL.dbo.USP_ОбработкаДанныхСоСклада",
            occurrence_index=2,
        ),
    ]
    seed_keys = {
        "gbd_sql.dbo.деталидлядокументов",
        "gbd_sql.dbo.деталидлядокументоввупаковке",
    }
    bridged = bridge_temp_table_relationships(rels, seed_keys=seed_keys)
    assert len(bridged) == 1
    assert bridged[0].condition_text == "code = code"
    assert "ДеталиДляДокументов" in bridged[0].left_qualified
    assert "ДеталиДляДокументовВУпаковке" in bridged[0].right_qualified
