-- ================================================
-- Template generated from Template Explorer using:
-- Create Procedure (New Menu).SQL
--
-- Use the Specify Values for Template Parameters 
-- command (Ctrl-Shift-M) to fill in the parameter 
-- values below.
--
-- This block of comments will not be included in
-- the definition of the procedure.
-- ================================================
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	Добавляет заданное количество полей во временную таблицу
-- =============================================
CREATE PROCEDURE dbo.usp_AlterTmpTableForImport 
	@p_TableName nvarchar(255) = 0, 
	@p_FieldNumber int = 0
AS
BEGIN
	SET NOCOUNT ON;
	DECLARE @iRes int
  DECLARE @sCmd nvarchar(1000)
  DECLARE @sTmp nvarchar(1000)
  DECLARE @sCmd1 nvarchar(500) = N'ALTER TABLE '
  DECLARE @i int
  DECLARE @iFiedsCount int
  DECLARE @sFieldName nvarchar(200)
  DECLARE @sFieldType nvarchar(100) = N'nvarchar(255)'
  
  SET @iFiedsCount = @p_FieldNumber
  
  SET @sTmp = ''
  SET @i = 1
  WHILE @i <= @iFiedsCount   
  BEGIN
    SET @sFieldName = N'F' + CAST(@i AS nvarchar)
    IF @i <> 1
      SET @sTmp = @sTmp + ','
    SET @sTmp += '[' + @sFieldName +'] ' + @sFieldType
    SET @i += 1
  END

  SET @sCmd1 = @sCmd1 + LTRIM(RTRIM(@p_TableName))+' ADD '

  SET @sCmd = @sCmd1 + @sTmp
  EXEC @iRes = sp_executesql  @sCmd
END
GO
