USE [GBD_SQL]
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	Получает количество колонок в XSLS через ODBC
-- =============================================
--CREATE PROCEDURE dbo.usp_GetXSLColumns 
ALTER PROCEDURE dbo.usp_GetXSLColumns 
	@p_FileName nvarchar(500),
  @p_NColumns int OUT
/*CREATE FUNCTION dbo.ufn_GetXSLColumns (
	@p_FileName nvarchar(500)
  )
RETURNS int*/
AS
BEGIN
DECLARE
  @Result int  
, @sCmdSel nvarchar(250)
, @sCmd2 nvarchar(250)
, @sCmd nvarchar(max)
, @sCmdDS nvarchar(250)
, @sCmdE nvarchar(250),
  @iTmp int

  DECLARE @tTmp TABLE  (ID int)

  SET @sCmdSel = 'SELECT TOP (1) * INTO #Tbl FROM OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=' 
  SET @sCmd2 = ';HDR=NO;IMEX=1;'',''SELECT '
  SET @sCmd = @sCmdSel + @p_FileName + @sCmd2
  SET @sCmdDS = '* FROM [$A1:GA0]'');'

  SET @sCmdE = '  
SELECT COUNT(*) as NumCols
FROM tempdb.INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_NAME = OBJECT_NAME(OBJECT_ID(N''tempdb..#Tbl'',''U''),DB_ID(N''tempdb''));'
BEGIN TRY
  SET @sCmd = @sCmd + @sCmdDS + @sCmdE
  INSERT INTO @tTmp 
--    exec sp_ExecuteSQL @sCmd
    EXEC (@sCmd)
  SELECT  @p_NColumns = ID FROM @tTmp
  SET @iTmp = 0
END TRY
BEGIN CATCh
  SET @iTmp = 1
END CATCH
  RETURN @iTmp 
END

/*
DECLARE 
  @iTmp int,
  @s nvarchar(300) =
--'D:\test\ZakazAR DISTRIBUTION_#01198_20181127_0900.xls'
--'D:\test\ZakazAVTOPAZL_#01900_20181127_1601.xls'
'D:\test\ZakazREANT-AUTO СРОЧ_#02431_20181127_1502.xls'

EXEC usp_GetXSLColumns @s,  @iTmp OUT
print @iTmp

*/
GO
