SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	Возвращает значение  из #TmpTblForXLS заданоого поля и номера строки
-- =============================================
--CREATE PROCEDURE dbo.usp_GetFromTmpTblForXLSValue 
ALTER PROCEDURE dbo.usp_GetFromTmpTblForXLSValue 
	@p_ColName varchar(10),
  @p_RowNum int,
  @p_Value nvarchar(500) OUT
AS
BEGIN
	DECLARE 
    @iResult int,
  	@sColName varchar(10),
    @iRowNum int,
  	@sRowNum varchar(10),
    @sValue nvarchar(500),
    @sCmd nvarchar(500)

  DECLARE @tTmp TABLE (sValue nvarchar(500))

  SET	@sColName = LTRIM(RTRIM(@p_ColName))
  SET @iResult = 0
  IF @p_RowNum > 0
    SET @iRowNum = @p_RowNum
  ELSE
  BEGIN
    EXEC [dbo].[usp_SplitToStrAndNum] @sColName, @sColName OUT, @sRowNum OUT
    SET @iRowNum = CAST(@sRowNum AS int)
  END 

  SET @sCmd = 'SELECT [' + @sColName + '] FROM #TmpTblForXLS WHERE ID = ' + STR(@iRowNum)

  INSERT INTO @tTmp
    EXEC (@sCmd)

  SELECT @sValue = sValue FROM @tTmp

  SET @p_Value = @sValue

	RETURN @iResult

END
GO

