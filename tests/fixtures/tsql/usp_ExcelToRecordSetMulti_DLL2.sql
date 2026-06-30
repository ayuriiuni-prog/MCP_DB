USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_ExcelToRecordSetMulti_DLL]    Script Date: 29.11.2018 15:54:06 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
-- 2018.12.07 YA - добавлена обработка "ломаного" файла XLS

-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date,,>
-- Description:	<Description,,>
-- =============================================
--CREATE PROCEDURE [dbo].[usp_ExcelToRecordSetMulti_DLL2]
ALTER PROCEDURE [dbo].[usp_ExcelToRecordSetMulti_DLL2]
  @err_usp varchar(1000) OUTPUT,
  @p_Report varchar(MAX) OUTPUT
AS
BEGIN
	SET NOCOUNT ON;

  --DECLARE @err_usp varchar(255)
  --DECLARE @p_Report varchar(255)

  DECLARE @tOrdersList table
  (
	  [id] [int]  NOT NULL,
	  [FileName] [nvarchar](250) NULL,
	  [datezakaza] [nvarchar](50) NULL,
	  [nomerzakaza] [nvarchar](50) NULL,
	  [fileNameFull] [nvarchar](250) NULL,
	  [датаПрихода] [datetime] NULL,
	  [InSchet] [int] NULL,
	  [InOtkaz] [int] NULL,
	  [status] [nvarchar](50) NULL
  )	

    DECLARE @iRes int
    DECLARE @iErrPoint int

  DECLARE @i int
  DECLARE @iRowCount int
  DECLARE @iMaxColumns int = 200
  DECLARE @sFileName nvarchar(250)
  DECLARE @sFileNameKurz nvarchar(250)
  DECLARE @iID int
  DECLARE @dDateprihoda datetime
  DECLARE @sVstatus varchar(50)
  DECLARE @hApplication int
  DECLARE @iRecAffect int
  DECLARE @iCount int
  DECLARE @iNulPositions int
  DECLARE @iPositions int
  DECLARE @sUnprocFolder nvarchar(250)

  DECLARE @sNL varchar(2) = CHAR(13)+CHAR(10)

  DECLARE @iTmp int

  DECLARE 
    @sCmd nvarchar(MAX),
    @sTblName nvarchar(250),
    @sDropTblSQL nvarchar(250),
    @sTmpSQL nvarchar(250),
    @iColumns int

  SELECT @iTmp = COUNT(*) 
    FROM [dbo].[tmp_ОтветПоставщика] WITH (NOLOCK)
    INNER JOIN [dbo].[Заказы] WITH (NOLOCK)
    ON [dbo].[tmp_ОтветПоставщика].[reference] = [dbo].[Заказы].[NГлавный]

  IF @iTmp <> 0
  BEGIN
    SET @err_usp = 'ERROR: Во временной таблице есть не обработанные ответы '
    PRINT @err_usp
    RETURN
  END   
BEGIN TRY
  INSERT INTO @tOrdersList
    SELECT * FROM dbo.СписокЗагружаемыхОтветов WITH (NOLOCK)
  SET @iRowCount = @@ROWCOUNT  
  IF @iRowCount > 0
  BEGIN
    EXEC @iRes = master.dbo.sp_OACreate 'Excel.Application', @hApplication OUT--,4
    IF @iRes <> 0
    BEGIN
      SET @iErrPoint = 1
      GOTO Error
    END  
  END
  ELSE
    RETURN 0
    
  EXEC @iRes = sp_OASetProperty @hApplication, 'Visible', 0
    

  SET @sUnprocFolder = dbo.UFN_GETVARIABLEVALUE('ErrorSupplyerReplyFolder')
  IF @sUnprocFolder <> ''
  BEGIN
    EXEC dbo.usp_ForceDirectory @err_usp OUT, @sUnprocFolder
    IF RIGHT(RTRIM(@sUnprocFolder), 1) <>'\'
      SET @sUnprocFolder = @sUnprocFolder + '\'
  END
  ELSE
    PRINT 'Не задана переменная для папки необработанных ответов поставщиков - ErrorSupplyerReplyFolder'
  
  SET @sTblName = '#TmpTblForXLS'-- + LTRIM(STR(@@SPID))
--  PRINT @sTblName
  SET @sDropTblSQL = 'IF OBJECT_ID (''tempdb..' + @sTblName + ''') IS NOT NULL DROP TABLE ' + @sTblName

  SET @i = 1
  SET @iCount = 0
  WHILE @i <= @iRowCount
  BEGIN
    SET @sVstatus = ''   
    SELECT 
      @iID = [id],
      @sFileName = [fileNameFull],
      @dDateprihoda = [датаПрихода] 
      ,@sFileNameKurz = [FileName]
      FROM @tOrdersList
      WHERE [id] = @i
    --IF (NOT @dDateprihoda IS NULL)
    --BEGIN

    -- Загружаем файл во временную таблицу
    EXEC (@sDropTblSQL)
    CREATE TABLE #TmpTblForXLS	
      (
	    [ID] int IDENTITY(1,1) PRIMARY KEY
	    )
    SET @iColumns = 0
    EXEC dbo.usp_GetXSLColumns @sFileName, @iColumns OUT
    IF ISNULL(@iColumns, 0) >0
    BEGIN
      IF @iColumns > @iMaxColumns
        SET  @iColumns = @iMaxColumns
      EXEC dbo.usp_AlterTmpTableForXLS @sTblName, @iColumns, 0  
      SET @sCmd = [dbo].[ufn_MakeCmdStrForLoadXLStoTable](@sTblName, @iColumns, @sFileName, 0)
    --  PRINT @sCmd
      EXEC (@sCmd)
      ---^
      EXEC @iRecAffect = [dbo].[usp_ExcelToRecordSet3] 
        @err_usp OUT,
        @sVstatus OUT,
        @sFileName,
        @iID,
        @dDateprihoda,
        @hApplication
  --      ,1              --для теста каталог C:\TEST  
    END
    ELSE 
      SET @sVstatus = 'Неизвестный формат'
    PRINT @sFileNameKurz +' ' + @sVstatus + CHAR(13) + CHAR(10)
    IF @sVstatus = 'Загружен'
     SET @iCount = @iCount +1
    --END
    --ELSE
    --  SET @sVstatus = 'Не указана ИЛ дата прихода'

    IF @sVstatus <> 'Загружен'
    BEGIN
      SET @err_usp = @err_usp +'.' + @sVstatus
      IF [dbo].[ufn_FileExists](@sFileName) = 1
      BEGIN
        EXEC @iRes = dbo.usp_CopyFile @sFileName, @sUnprocFolder
        IF @iRes <> 0
          SET @err_usp = @err_usp +'.'+ 'Error: невозможно скопировать файл ' + @sFileName
        EXEC @iRes = [dbo].[usp_DeleteFile_FSO] @sFileName
        IF @iRes <> 0
          SET @err_usp = @err_usp +'.'+ 'Error: невозможно удвлить файл ' + @sFileName
      END  
    END    
    EXEC (@sDropTblSQL)
    EXEC [dbo].[usp__файл ответа загружен] @iID,@sVstatus   
    SET @i = @i + 1
  END -- WHILE

  --PRINT @sVstatus
  SELECT @iPositions = COUNT(*)
    FROM [dbo].[tmp_ОтветПоставщика] WITH (NOLOCK)
    WHERE [кол-во в ответе]>0

  SELECT @iNulPositions = COUNT(*)
    FROM [dbo].[tmp_ОтветПоставщика] WITH (NOLOCK)
    WHERE [кол-во в ответе]=0
    
    
  SET @p_Report = 'Обработано файлов: ' + CAST(@iCount AS varchar) + @sNL +
      'Внесено позиций с количеством ' + CAST(@iPositions AS varchar) + @sNL +
      'Внесено позиций с нулем ' + CAST(@iNulPositions AS varchar)

  Error:
  EXEC @iRes = sp_OASetProperty @hApplication, 'Visible', 1
  IF @hApplication <> 0
        EXEC master.dbo.sp_OADestroy @hApplication
END TRY
BEGIN CATCH
  SET @err_usp = 'Error: '+ CAST(ERROR_NUMBER() AS varchar)+'. ' + @sFileNameKurz +' . Proc: '
      +ISNULL(ERROR_PROCEDURE(),'')+'.'+ISNULL(ERROR_MESSAGE(),'')
  print @err_usp   
    EXEC @iRes = master.dbo.sp_OAMethod @hApplication,'Quit'
  IF @hApplication <> 0
        EXEC master.dbo.sp_OADestroy @hApplication
--    EXEC master.dbo.sp_OADestroy @hWorkbooks    
  RETURN ERROR_NUMBER()
END CATCH  
END
