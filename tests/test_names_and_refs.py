from __future__ import annotations

import pytest

from mcp_db.analyzer.names import (
    is_case_insensitive_collation,
    normalize_qualified,
    parse_qualified_name,
)
from mcp_db.analyzer.tsql_refs import extract_table_refs
from mcp_db.config import load_config
from mcp_db.store import create_repository
from mcp_db.store.models import ObjectUsage


@pytest.mark.parametrize(
    ("collation", "expected"),
    [
        ("Cyrillic_General_CI_AS", True),
        ("SQL_Latin1_General_CP1_CS_AS", False),
        ("Latin1_General_BIN", False),
        (None, True),
    ],
)
def test_collation_case_sensitivity(collation: str | None, expected: bool) -> None:
    assert is_case_insensitive_collation(collation) is expected


def test_normalize_two_part_schema_object() -> None:
    assert (
        normalize_qualified("dbo.Заказы", "GBD_SQL", "dbo")
        == "GBD_SQL.dbo.Заказы"
    )


def test_normalize_three_part_name() -> None:
    assert (
        normalize_qualified("GBD_SQL.dbo.Заказы", "GBD_SQL", "dbo")
        == "GBD_SQL.dbo.Заказы"
    )


def test_tsql_refs_from_dbo_table() -> None:
    sql = "SELECT 1 FROM dbo.Заказы WITH (NOLOCK)"
    refs = extract_table_refs(sql, "GBD_SQL", "dbo")
    assert ("GBD_SQL.dbo.Заказы", "SELECT") in refs


def test_tsql_refs_view_definition() -> None:
    sql = """
CREATE VIEW dbo.vw_max_data_input
AS
SELECT MAX(ДатаВнесения) AS dv, клиент AS клиент2
FROM dbo.Заказы WITH (nolock)
GROUP BY клиент
"""
    refs = extract_table_refs(sql, "GBD_SQL", "dbo")
    assert ("GBD_SQL.dbo.Заказы", "SELECT") in refs


def test_tsql_refs_preserves_catalog_case() -> None:
    sql = "SELECT * FROM Заказы z JOIN Клиенты c ON z.[№Клиента] = c.[NКлиента]"
    refs = dict(extract_table_refs(sql, "GBD_SQL", "dbo"))
    assert refs["GBD_SQL.dbo.Заказы"] == "SELECT"
    assert refs["GBD_SQL.dbo.Клиенты"] == "SELECT"


def test_normalize_exec_procedure_name() -> None:
    assert (
        normalize_qualified("sp_ExecuteSQL", "GBD_SQL", "dbo")
        == "GBD_SQL.dbo.sp_ExecuteSQL"
    )


def test_parse_one_part_qualified_name() -> None:
    assert parse_qualified_name("sp_ExecuteSQL", default_database="GBD_SQL") == (
        None,
        "GBD_SQL",
        "dbo",
        "sp_ExecuteSQL",
    )


def test_tsql_refs_skip_excel_range() -> None:
    sql = "SELECT * FROM OPENROWSET(...) AS [$A1:GA0]"
    refs = extract_table_refs(sql, "GBD_SQL", "dbo")
    assert not any("$" in q for q, _ in refs)


def test_tsql_refs_paren_join_three_part() -> None:
    sql = (
        "INNER JOIN ([dbo].[Заказы] AS Заказы "
        "INNER JOIN [GBD_SQL].[dbo].[Валюты] AS [Валюты] ON 1=1)"
    )
    refs = dict(extract_table_refs(sql, "GBD_SQL", "dbo"))
    assert refs["GBD_SQL.dbo.Заказы"] == "SELECT"
    assert refs["GBD_SQL.dbo.Валюты"] == "SELECT"


def test_tsql_refs_paren_from_one_part() -> None:
    sql = (
        "FROM ((Заказы WITH (NOLOCK) INNER JOIN [Каталоги-Прайсы] WITH (NOLOCK) ON 1=1) "
        "INNER JOIN Поставщики WITH (NOLOCK) ON 1=1)"
    )
    refs = dict(extract_table_refs(sql, "GBD_SQL", "dbo"))
    assert refs["GBD_SQL.dbo.Заказы"] == "SELECT"
    assert refs["GBD_SQL.dbo.Каталоги-Прайсы"] == "SELECT"
    assert refs["GBD_SQL.dbo.Поставщики"] == "SELECT"


def test_tsql_refs_nested_paren_joins_from_procedure() -> None:
    sql = """
    FROM tmpПоставщикиСЗаказами
    INNER JOIN (([dbo].[Поставщики] AS [Поставщики]
    INNER JOIN ([GBD_SQL].[dbo].[Каталоги-Прайсы] AS [Каталоги-Прайсы]
    INNER JOIN ([dbo].[Заказы] AS Заказы
    INNER JOIN [GBD_SQL].[dbo].[Валюты] AS [Валюты]
      ON Заказы.ВалютаПрайса = Валюты.Счетчик)
      ON [Каталоги-Прайсы].Подстановка = Заказы.[Каталог-прайс])
      ON Поставщики.Счетчик = [Каталоги-Прайсы].Поставщик))
    """
    refs = {q for q, _ in extract_table_refs(sql, "GBD_SQL", "dbo")}
    assert "GBD_SQL.dbo.Заказы" in refs
    assert "GBD_SQL.dbo.Поставщики" in refs
    assert "GBD_SQL.dbo.Каталоги-Прайсы" in refs
    assert "GBD_SQL.dbo.Валюты" in refs
    assert "GBD_SQL.dbo.tmpПоставщикиСЗаказами" in refs


def test_repository_unqualified_exec_target(tmp_path) -> None:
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
    repo = create_repository(config)
    try:
        sid = repo.upsert_source("gbd_prod", "mssql", "localhost", case_sensitive=False)
        proc_id = repo.upsert_object(
            sid, "GBD_SQL", "dbo", "ufn_GetXSLColumns", "FUNCTION", "CREATE FUNCTION...", "h"
        )
        repo.replace_usages(
            proc_id,
            [
                ObjectUsage(
                    consumer_qualified="gbd_prod/GBD_SQL.dbo.ufn_GetXSLColumns",
                    target_qualified="sp_ExecuteSQL",
                    action_type="EXEC",
                    occurrence_index=1,
                )
            ],
        )
    finally:
        repo.close()


def test_repository_case_insensitive_incoming(tmp_path) -> None:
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
    repo = create_repository(config)
    try:
        sid = repo.upsert_source("gbd_prod", "mssql", "localhost", case_sensitive=False)
        table_id = repo.upsert_object(sid, "GBD_SQL", "dbo", "Заказы", "TABLE", None, None)
        proc_id = repo.upsert_object(
            sid, "GBD_SQL", "dbo", "USP_GETЗаказы", "PROCEDURE", "CREATE PROC p AS SELECT 1", "h"
        )
        repo.replace_usages(
            proc_id,
            [
                ObjectUsage(
                    consumer_qualified="gbd_prod/GBD_SQL.dbo.USP_GETЗаказы",
                    target_qualified="GBD_SQL.dbo.заказы",
                    action_type="SELECT",
                    occurrence_index=1,
                )
            ],
        )
        incoming = repo.get_usages("GBD_SQL.dbo.Заказы", direction="incoming")["incoming"]
        consumers = {u.consumer_qualified for u in incoming}
        assert "GBD_SQL.dbo.USP_GETЗаказы" in consumers
        assert table_id > 0
    finally:
        repo.close()
