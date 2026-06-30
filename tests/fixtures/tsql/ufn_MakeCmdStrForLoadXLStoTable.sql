SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
--2018.12.10 YA - ввел ограничение 10000 записей

-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	
-- =============================================
--CREATE FUNCTION [dbo].[ufn_MakeCmdStrForLoadXLStoTable] 
ALTER FUNCTION [dbo].[ufn_MakeCmdStrForLoadXLStoTable] 
(
	@p_TableName nvarchar(250),
	@p_FieldsNum int,
	@p_FileName nvarchar(500),
  @p_ColNameType int
)
RETURNS nvarchar(MAX)
AS
BEGIN
	DECLARE @Result nvarchar(MAX)
  DECLARE @sTmp1 nvarchar(MAX)
  DECLARE @sTmp2 nvarchar(MAX)
  DECLARE @i int
--  DECLARE @sProp nvarchar(1000)
  DECLARE @sCmdSel nvarchar(100)
  DECLARE @sCmd1 nvarchar(MAX)
  DECLARE @sCmd2 nvarchar(100)
  DECLARE @sCmd nvarchar(MAX)
  DECLARE @sCmdDS nvarchar(100)
--  DECLARE @sCmdE nvarchar(100)
  DECLARE @sFieldName nvarchar(200)

  SET @sTmp1 = ''
  SET @i = 1
  WHILE @i <= @p_FieldsNum   
  BEGIN
    IF @p_ColNameType = 0
    BEGIN
      SET @sFieldName = '[' + CAST([dbo].[ufn_xlsColName](@i) AS nvarchar) +']'
    END
    ELSE 
      SET @sFieldName = '[' + N'F' + CAST(@i AS nvarchar) +']'
    IF @i <> 1
      SET @sTmp1 = @sTmp1 + ','
    SET @sTmp1 += @sFieldName 
    SET @i += 1
  END

  SET @sTmp2 = ''
  SET @i = 1
  WHILE @i <= @p_FieldsNum   
  BEGIN
    SET @sFieldName = '[' + N'F' + CAST(@i AS nvarchar) +']'
    IF @i <> 1
      SET @sTmp2 = @sTmp2 + ','
    SET @sTmp2 += @sFieldName 
    SET @i += 1
  END

  SET @sCmd1 = N'INSERT INTO [' + @p_TableName + '] (' + @sTmp1 + ')' + ' SELECT TOP (10000) ' + @sTmp2
  SET @sCmdSel = ' FROM OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=' 
--  SET @sCmdSel = ' OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=' 
  SET @sCmd2 = ';HDR=NO;IMEX=1;'',''SELECT *' --+ @sTmp 
  SET @sCmd = @sCmd1 + @sCmdSel + @p_FileName + @sCmd2
  SET @sCmdDS = ' FROM [$A0:HZ]'')'
  SET @Result = @sCmd + @sCmdDS

	RETURN @Result
END
GO
/*
print [dbo].[ufn_MakeCmdStrForLoadXLStoTable] ('#Tbl1', 20, 'C:\Test\aaa.xls', 0)

*/
