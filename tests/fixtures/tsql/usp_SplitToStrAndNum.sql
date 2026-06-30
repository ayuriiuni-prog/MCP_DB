SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- =============================================
-- Author:		YA
-- Create date: 
-- Description:	
-- =============================================
CREATE PROCEDURE [dbo].[usp_SplitToStrAndNum] 
	@p_Input varchar(10),  
	@p_Str varchar(10) OUT,
  @p_Num varchar(10) OUT

AS
BEGIN
	SET NOCOUNT ON;
  DECLARE
    @sC nvarchar(2) = '',
--    @iPos int,
    @iLen int,
  	@sTmp varchar(10) = '',
    @iTmp int,
	  @sStr varchar(10) = '',
    @sNum varchar(10)  = ''
    
  SET @sTmp = @p_Input
  SET @iLen = LEN(@sTmp)
  SET @iTmp = 1 
--    SET @sC = SUBSTRING(@sColName,@iTmp,1)
  WHILE @iTmp <= @iLen 
  BEGIN
    SET @sC = SUBSTRING(@sTmp,@iTmp,1)
    IF @sC NOT IN ('0','1','2','3','4','5','6','7','8','9')
    BEGIN
      SET @sStr = @sStr + @sC
    END
    ELSE
      BREAK
    SET @iTmp += 1
  END
  IF @iTmp <= @iLen
    SET @sNum = SUBSTRING(@sTmp,@iTmp, @iLen - @iTmp +1)
 SET @p_Str = @sStr
 SET @p_Num = @sNum
END
/*
DECLARE @si varchar(10) = 'AS123',
  @s varchar(10), @n varchar(10)
EXEC [dbo].[usp_SplitToStrAndNum] @si, @s OUT, @n OUT
print @s + ' - ' + @n
*/
GO
