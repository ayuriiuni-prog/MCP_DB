from mcp_db.analyzer.parser import analyze_sql
from mcp_db.analyzer.tsql_dml import extract_exec_calls_regex


def test_exec_with_return_variable():
    sql = """
    EXEC @iRes = dbo.usp_MakeOtkazFileForClient @err_usp OUT, @sFullOutFileName
    EXEC @iRes = [dbo].[usp_SendMailccCDO] @err_usp = @sMalErr OUTPUT
    """
    calls = extract_exec_calls_regex(sql)
    assert "dbo.usp_MakeOtkazFileForClient" in calls or "usp_MakeOtkazFileForClient" in calls
    assert any("usp_SendMailccCDO" in c for c in calls)


def test_cross_server_exec():
    sql = "exec SKLSRV.SKLAD_SQL.[dbo].[usp_CreateTriggerPrihod]"
    calls = extract_exec_calls_regex(sql)
    assert any("usp_CreateTriggerPrihod" in c for c in calls)


def test_openrowset_string_not_parsed_as_sql():
    sql = """
    CREATE PROCEDURE dbo.p AS
    BEGIN
      DECLARE @sCmd nvarchar(max) = 'OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=C:\\a.xls'',''SELECT F1 FROM [Sheet1$]'')'
      SELECT * FROM dbo.Orders
    END
    """
    result = analyze_sql(sql, dialect="tsql", default_database="GBD_SQL", default_schema="dbo")
    tables = {t[0] for t in result.table_usages}
    assert any("Orders" in t for t in tables)
