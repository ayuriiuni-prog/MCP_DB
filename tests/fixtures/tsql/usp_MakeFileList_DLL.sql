USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_MakeFileList_DLL]    Script Date: 07.12.2018 13:38:58 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- 2018.04.24 YA - добавил фильтр по XLS
-- 2018.11.07 YA - добавил обработу ошибки при чтении из файла

-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date,,>
-- Description:	<Description,,>
-- =============================================
ALTER PROCEDURE [dbo].[usp_MakeFileList_DLL]
  @err_usp varchar(200) OUTPUT,
  @p_Path nvarchar (1000)
AS
BEGIN
	SET NOCOUNT ON;
DECLARE @tFileList TABLE (
  ID int IDENTITY(1,1),
	FileName nvarchar (1000))
DECLARE @tTmp table
  (subdir nvarchar(1000)
   ,depth int
   ,isfile bit)	
   
DECLARE @iFileCount int   
DECLARE @i int
DECLARE @sCurFileName varchar(1000)
DECLARE @sFullFileName varchar(1000)

DECLARE @hApplication int
DECLARE @hWorkbooks int 


DECLARE @sDateZak varchar(20)
DECLARE @sNomerZak varchar(12)
DECLARE @sDate varchar(20)
DECLARE @dDate datetime

DECLARE @iRes int
DECLARE @iErrPoint int
DECLARE @error_description varchar(1000) 
DECLARE @src varchar(255)
DECLARE @iResult int
DECLARE @sProcName varchar(255)

  
INSERT INTO @tTmp (subdir,depth,isfile)
  EXEC [master].sys.xp_dirtree @p_Path, 1, 1 
  
INSERT INTO @tFileList ([FileName])
  SELECT subdir   
  FROM @tTmp 
  WHERE isfile = 1
    AND ((subdir LIKE '%.xls') OR (subdir LIKE '%.xlsx'))    --2018.04.24 YA

SET @iFileCount = @@ROWCOUNT
SET @i= 1
BEGIN TRY
IF @iFileCount > 0
BEGIN
  EXEC @iRes = [master].[dbo].sp_OACreate 'Excel.Application', @hApplication OUT,4
  IF @iRes <> 0
  BEGIN
    SET @iErrPoint = 1
    GOTO Error
  END  
  EXEC @iRes = [master].[dbo].sp_OASetProperty @hApplication, 'DisplayAlerts', 0 

  WHILE @i <= @iFileCount
  BEGIN
    SELECT @sCurFileName = [FileName]
      FROM @tFileList
      WHERE [ID] = @i
    
    EXEC [dbo].[usp_GetNumDateZakFromFileName] 
        @err_usp OUT, @sNomerZak OUT,@sDateZak OUT, @sCurFileName  
    IF @sNomerZak <> ''
    BEGIN
      SET @sFullFileName = @p_Path +@sCurFileName    
      EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'WorkBooks.Open',@hWorkbooks OUT , @sFullFileName
      IF @iRes <> 0
      BEGIN
        SET @iErrPoint = 2
        GOTO Error
      END  
      BEGIN TRY
        SET @sDate = [dbo].[ufn_ReadTextFromExcelCellA1] (@hApplication,'K', 2) 
        SET DATEFORMAT dmy
        IF ISDATE(@sDate) = 1
          SET @dDate = CAST(@sDate as DATE)
        ELSE 
          SET @dDate = NULL
      END TRY
      BEGIN CATCH
        SET @dDate = NULL
      END CATCH
      
      EXEC @iRes = [dbo].[usp__Добавление Файла в список загружаемых ответов]      
      	@p_FileName = @sCurFileName,
	      @p_fileNameFull = @sFullFileName,
	      @p_datezakaza = @sDateZak,
	      @p_nomerzakaza = @sNomerZak,
	      @p_датаПрихода = @dDate

      EXEC @iRes = sp_OASetProperty @hApplication, 'DisplayAlerts', 0
      EXEC @iRes = sp_OASetProperty @hApplication, 'EnableEvents', 0

--      PRINT @sCurFileName +', ' + '''' + @sNomerZak + '''' +',' +'''' + @sDateZak + '''' 
      EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'Application.activeworkbook.Close',NULL, 'False'
      IF @iRes <> 0
      BEGIN
        SET @iErrPoint = 6
        GOTO Error
      END  
      EXEC @iRes = sp_OASetProperty @hApplication, 'DisplayAlerts', 1
      EXEC @iRes = sp_OASetProperty @hApplication, 'EnableEvents', 1
    END
    
    SET @i = @i + 1  
  END --WHILE
  EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'Quit'
  IF @iRes <> 0
  BEGIN
    SET @iErrPoint = 7
    GOTO Error
  END  

  EXEC @iRes=master.dbo.sp_OADestroy @hApplication
END --IF

GOTO Done

Error:
--SELECT * FROM @tFileList
    EXEC master.dbo.sp_OAGetErrorInfo @hApplication, @src out, 
        @error_description out 
--    SELECT @iErrPoint as Point, @src as Source, @error_description as description 
    SET @err_usp = 'Error: ' + CAST(ISNULL(@iErrPoint, 0) AS varchar)
      + ' Proc ' + ISNULL(@sProcName, '') 
      + '. ' + ISNULL(@src, '') + '. ' + ISNULL(@error_description,'')
  
  IF @iErrPoint < 7 
    EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'Quit'

Done:
  IF @hApplication <> 0
    EXEC @iRes=master.dbo.sp_OADestroy @hApplication
END TRY
BEGIN CATCH
  SET @err_usp = 'Error: '+ CAST(ERROR_NUMBER() AS varchar)+'. Proc: '
      +ISNULL(ERROR_PROCEDURE(),'')+'.'+ISNULL(ERROR_MESSAGE(),'')
  print @err_usp   
  IF @hWorkbooks >0
  BEGIN
    EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'Quit'
    EXEC master.dbo.sp_OADestroy @hWorkbooks    
    EXEC @iRes=master.dbo.sp_OADestroy @hApplication
  END  
  RETURN ERROR_NUMBER()
END CATCH  

--PRINT @iFileCount
END

