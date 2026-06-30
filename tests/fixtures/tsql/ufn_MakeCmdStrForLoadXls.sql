-- ================================================
-- Template generated from Template Explorer using:
-- Create Scalar Function (New Menu).SQL
--
-- Use the Specify Values for Template Parameters 
-- command (Ctrl-Shift-M) to fill in the parameter 
-- values below.
--
-- This block of comments will not be included in
-- the definition of the function.
-- ================================================
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	
-- =============================================
--CREATE FUNCTION [dbo].[ufn_MakeCmdStrForLoadXls] 
ALTER FUNCTION [dbo].[ufn_MakeCmdStrForLoadXls] 
(
	@p_TableName nvarchar(250),
	@p_FieldsNum int,
	@p_FileName nvarchar(500)
)
RETURNS nvarchar(1000)
AS
BEGIN
	DECLARE @Result nvarchar(1000)
  DECLARE @sTmp nvarchar(1000)
  DECLARE @i int
  DECLARE @sProp nvarchar(1000)
  DECLARE @sCmdSel nvarchar(1000)
  DECLARE @sCmd1 nvarchar(1000)
  DECLARE @sCmd2 nvarchar(1000)
  DECLARE @sCmd nvarchar(1000)
  DECLARE @sCmdDS nvarchar(1000)
  DECLARE @sCmdE nvarchar(1000)
  DECLARE @sFieldName nvarchar(200)

  SET @sTmp = ''
  SET @i = 1
  WHILE @i <= @p_FieldsNum   
  BEGIN
    SET @sFieldName = N'F' + CAST(@i AS nvarchar)
    IF @i <> 1
      SET @sTmp = @sTmp + ','
    SET @sTmp += @sFieldName 
    SET @i += 1
  END
  SET @sCmd1 = N'INSERT INTO ' + @p_TableName + '(' + @sTmp + ')' + ' SELECT ' + @sTmp
  SET @sCmdSel = ' FROM OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=' 
--  SET @sCmdSel = ' OPENROWSET(''Microsoft.ACE.OLEDB.12.0'',''Excel 12.0;Database=' 
  SET @sCmd2 = ';HDR=NO;IMEX=1;'',''SELECT *' --+ @sTmp 
  SET @sCmd = @sCmd1 + @sCmdSel + @p_FileName + @sCmd2
  SET @sCmdDS = ' FROM [$A0:CV]'')'
  SET @Result = @sCmd + @sCmdDS

	RETURN @Result
END
GO
/*
print [dbo].[ufn_MakeCmdStrForLoadXls] ('#Tbl1', 20, 'C:\Test\aaa.xls')

*/
