SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	Добавляет заданное количество полей во временную таблицу
--              @p_ColNameType 
--              = 0 - имена полей в формате 'A,B,...'
--              = 1 - имена полей в формате 'F1,F2,...'
-- =============================================
--CREATE PROCEDURE dbo.usp_AlterTmpTableForXLS 
ALTER PROCEDURE dbo.usp_AlterTmpTableForXLS 
	@p_TableName nvarchar(255), 
	@p_FieldNumber int = 0,
  @p_ColNameType int = 0
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @iRes int
  DECLARE @sCmd nvarchar(MAX)
  DECLARE @sTmp nvarchar(MAX)
  DECLARE @sCmd1 nvarchar(500) = N'ALTER TABLE ['
  DECLARE @i int
  DECLARE @iFiedsCount int
  DECLARE @sFieldName nvarchar(200)
  DECLARE @sFieldType nvarchar(100) = N'nvarchar(255)'
  
  SET @iFiedsCount = @p_FieldNumber
  
  SET @sTmp = ''
  SET @i = 1
  WHILE @i <= @iFiedsCount   
  BEGIN
    IF @p_ColNameType = 0
    BEGIN
      SET @sFieldName = CAST([dbo].[ufn_xlsColName](@i) AS nvarchar)
    END
    ELSE 
      SET @sFieldName = N'F' + CAST(@i AS nvarchar)
    IF @i <> 1
      SET @sTmp = @sTmp + ','
    SET @sTmp += '[' + @sFieldName +'] ' + @sFieldType
    SET @i += 1
  END

  SET @sCmd1 = @sCmd1 + LTRIM(RTRIM(@p_TableName))+ '] ADD '

  SET @sCmd = @sCmd1 + @sTmp
  EXEC @iRes = sp_executesql  @sCmd
END
/*
EXEC dbo.usp_AlterTmpTableForXLS '#Table1', 5, 1
*/
GO
