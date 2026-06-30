USE [GBD_SQL]
GO
/****** Object:  UserDefinedFunction [dbo].[ufn_xlsColName]    Script Date: 29.11.2018 11:26:19 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date, ,>
-- Description:	<Description, ,>
-- =============================================

--CREATE FUNCTION [dbo].[ufn_xlsColName]
ALTER FUNCTION [dbo].[ufn_xlsColName]
(
    @p_Num int
)
RETURNS varchar(10)
AS
BEGIN
  DECLARE
    @iOsnova int = 26,
    @iA int,
    @iTmp int,
    @iR int,
    @sResult varchar(10) = ''
  
  SET @iA = ASCII('A')

  SET @iTmp = (@p_Num -1) / @iOsnova 
  SET @iR = (@p_Num -1) % @iOsnova
  --PRINT @iTmp
  --PRINT @iR
  SET @sResult = CHAR(@iA + @iR) + @sResult  
  WHILE @iTmp > 0
  BEGIN
    SET @iR = @iTmp % @iOsnova -1
    SET @iTmp = @iTmp / @iOsnova
  --PRINT @iTmp
  --PRINT @iR
    IF @iR >= 0
      SET @sResult = CHAR(@iA + @iR) + @sResult  
  END
  RETURN @sResult
END
/*
PRINT [dbo].[ufn_xlsColName](261)
PRINT [dbo].[ufn_xlsColName_0](261)
*/
GO