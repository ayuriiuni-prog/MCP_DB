--Для создания тела функции чтения даных
DECLARE  
  @iMax int = 500,
  @i int,
  @sTmp varchar(50),
  @s varchar(10) 

DECLARE @tTmp TABLE (S varchar(50)) 

SET @i = 1
WHILE @i<= @iMax
BEGIN
  SET @s = [dbo].[ufn_xlsColName] (@i)
  SET @sTmp = 'WHEN ''' + @s + ''' THEN ['+@s  +']'
  INSERT INTO @tTmp (S) VALUES (@sTmp)
  SET @i += 1
END

SELECT * FROM @tTmp
