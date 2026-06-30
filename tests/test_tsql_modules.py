from mcp_db.analyzer.parser import analyze_sql

TRIGGER_SAMPLE = """
CREATE TRIGGER [dbo].[tr_Возвраты_log] ON [dbo].[Возвраты]
FOR INSERT,UPDATE,DELETE
AS
BEGIN
    SET NOCOUNT ON
    INSERT INTO Возвраты_log ([uid],[log_user],[vozvrat_num])
    SELECT i.[uid], SUSER_SNAME(), i.[vozvrat_num]
    FROM inserted i
    LEFT JOIN deleted d ON i.[uid]=d.[uid]
    WHERE d.[uid] IS NULL
END
"""

TRIGGER_IF_UPDATE = """
CREATE TRIGGER [dbo].[tr_Act_Positions_ins_upd]
   ON  [dbo].[Act_Positions]
   AFTER  INSERT,UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF UPDATE([article]) AND NOT UPDATE([article2])
    BEGIN
        UPDATE ap
        SET ap.[article2] = ins.[article]
        FROM [dbo].[Act_Positions] ap
        INNER JOIN inserted ins ON ap.id = ins.id
    END
END
"""


def test_trigger_extracts_target_and_insert():
    result = analyze_sql(
        TRIGGER_SAMPLE,
        dialect="tsql",
        default_database="GBD_SQL",
        default_schema="dbo",
    )
    tables = {t[0] for t in result.table_usages}
    actions = {(t[0], t[1]) for t in result.table_usages}
    assert "GBD_SQL.dbo.Возвраты" in tables
    assert ("GBD_SQL.dbo.Возвраты_log", "INSERT") in actions


def test_trigger_if_update_parses_without_fatal_errors():
    result = analyze_sql(
        TRIGGER_IF_UPDATE,
        dialect="tsql",
        default_database="GBD_SQL",
        default_schema="dbo",
    )
    tables = {t[0] for t in result.table_usages}
    assert "GBD_SQL.dbo.Act_Positions" in tables
    # Should not produce single-word fragment errors
    assert not any("Expected table name" in e for e in result.errors)
