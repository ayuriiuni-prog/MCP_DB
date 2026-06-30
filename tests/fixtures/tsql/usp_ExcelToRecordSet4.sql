USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_ExcelToRecordSet3]    Script Date: 04.12.2018 10:42:24 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
/*
* 2018.11.27 YA - убрал запись и проверку 'mark' в AX25
*               - добавил запись в таблицу имени файла
*/
-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date,,>
-- Description:	<Description,,>
-- =============================================
CREATE PROCEDURE [dbo].[usp_ExcelToRecordSet4]
--ALTER PROCEDURE [dbo].[usp_ExcelToRecordSet4]
  @err_usp varchar(255) OUTPUT,
  @p_Vstatus varchar(255)OUTPUT,
  @p_FileName nvarchar(500),
  @p_VnuNomer int,
  @p_DatePrihoda datetime,
  @p_App int,
  @p_Test int = 0
AS
BEGIN
--	SET NOCOUNT ON;
  DECLARE @hFSO int
--  DECLARE @hApp int
  DECLARE @iOleResult int
  DECLARE @iErrPoint int
  DECLARE @error_description varchar(1000) 
  DECLARE @src varchar(255)
  DECLARE @sProcName varchar(255)
  DECLARE @iRes int
  DECLARE @iOutputFileFormat int = 56

  
  DECLARE @sOKSaveAsName nvarchar(500)
  DECLARE @sSaveAsName nvarchar(500)
  DECLARE @sTmpSaveAsName nvarchar(500)
  DECLARE @sTmpName nvarchar(500)
  DECLARE @sDirectory nvarchar(500)
  DECLARE @sFolder nvarchar(500)
  DECLARE @sUnprocessedFolder nvarchar(500)
  DECLARE @sFileNameWithErrors nvarchar(500)
  
  DECLARE @sSuplier nvarchar(500)
  DECLARE @iSupplier int    --22.02.2017 YA
  DECLARE @hWorkbooks int
  
  DECLARE @iRow int
  DECLARE @iBgRow int = 5
  DECLARE @iRef int
  DECLARE @iVotvete int
  DECLARE @iVnesenie int
  DECLARE @sVstatus varchar(255)
  DECLARE @iErrorStatus int
  DECLARE @sErrorCol varchar(3) = 'Q'
  DECLARE @iAddedRows int = 0
  
  DECLARE @iIsProduser int
  DECLARE @iFormatType int
  
  DECLARE @tTmp table (
--	  [uid] [int] IDENTITY(1,1) NOT NULL,
	  [reference] [int] NULL,
	  [производитель] [nvarchar](50) NULL,
	  [деталь] [nvarchar](50) NULL,
	  [цена] [real] NULL,
	  [кол-во] [int] NULL,
	  [цена в ответе] [real] NULL,
	  [валюта в ответе] [int] NULL,
	  [кол-во в ответе] [int] NULL,
	  [примечание] [nvarchar](50) NULL,
	  [поставщик] [int] NULL,
	  [НомерОтветаПоставщика] [nvarchar](50) NULL,
	  [ДатаОтветаПоставщика] [datetime] NULL,
	  [ДатаОжидаемогоПрихода] [datetime] NULL,
	  [ВнутренийНомерВнесения] [int] NULL,
	  [Test] [bit] NULL,
	  [примечаниеклиенту] [nvarchar](255) NULL
  )
  
  
  DECLARE @sTmp varchar(500)
  DECLARE @iTmp int
  
  SET @err_usp = 'OK'
  SET @sVstatus = ''
  SET @iErrorStatus = 0
BEGIN TRY  
  EXEC @iOleResult = main.dbo.sp_OACreate 'Scripting.FileSystemObject', @hFSO out
  IF @iOleResult <> 0
  BEGIN
    SET @iErrorStatus = 1
    SET @iErrPoint = 1
    GOTO Error_F
  END

  EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'GetFileName', @sOKSaveAsName Out, @p_FileName
  IF @iOleResult <> 0
  BEGIN
    SET @iErrorStatus = 1
    SET @iErrPoint = 2
    GOTO Error_F
  END
  
  SET @sTmpSaveAsName = @sOKSaveAsName
  
  IF CHARINDEX('_#',@sOKSaveAsName,1) > 0
    SET @sTmpName = LEFT(@sOKSaveAsName, CHARINDEX('_#',@sOKSaveAsName,1) -1)
  ELSE
    SET @sTmpName = LEFT(@sOKSaveAsName, CHARINDEX('.x',@sOKSaveAsName,1) -1)
  IF LEFT(@sTmpName,2) = 'N_'
    SET @sTmpName = RIGHT(@sTmpName,LEN(@sTmpName) - 2)
  --PRINT @sSaveAsName
  --PRINT @sTmpName
  
--!!!!!!!!!!!!!!!!!!!  
  SELECT 
    @sFolder =  [Группы Поставщиков2].[папка],
    @sSuplier = [поставщик],
    @iSupplier = [Счетчик]    --22.02.2017 YA
    FROM
      [dbo].[vw_Поставщики] [поставщики] 
      INNER JOIN [Группы Поставщиков2] 
        ON [поставщики].[Группа] = [Группы Поставщиков2].[ID] 
      WHERE [ИмяФайла] = @sTmpName
  
  SET @iIsProduser = @@ROWCOUNT
--  BEGIN
--!!!!!!!!!!!!!  

--    PRINT @sFolder
    IF @p_Test = 1
      SET @sFolder = 'C:\TEST\STOCKS' ---!!!!!!!!!!!!!!!!!---
--    SET @sDirectory = @sFolder + '\' + @sSuplier

    IF [dbo].[ufn_FileExists](@p_FileName) = 0
    BEGIN
      SET @iErrorStatus = 1
      SET @err_usp = 'Error: '
      SET @p_Vstatus = 'Файл ' + @p_FileName + ' не найден,'
      GOTO Done
    END
--1------------------------------------
    IF @iIsProduser > 0
    BEGIN
      EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'BuildPath', @sDirectory Out, @sFolder, @sSuplier
      IF @iOleResult <> 0
      BEGIN
        SET @iErrorStatus = 1
        SET @iErrPoint = 4
        GOTO Error_F
      END
  --    PRINT @sDirectory
      EXEC @iRes = dbo.usp_ForceDirectory @err_usp out,@sDirectory 
      IF @iRes <> 0
      BEGIN
        SET @iErrorStatus = 1
        SET @iErrPoint = 3
        GOTO Error_F
      END
  --    SET @sSaveAsName = @sDirectory + '\внесен_' + @sSaveAsName
      SET @sTmp = 'внесен_' + @sOKSaveAsName
      EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'BuildPath', @sSaveAsName Out, @sDirectory, @sTmp

/*--------------------!!!!!!!!!!!!!!!!!!!!!!!
      IF @iOleResult <> 0
      BEGIN
        SET @iErrorStatus = 1
        SET @iErrPoint = 5
        GOTO Error_F
      END
*/
--      SET @sSaveAsName = @sOKSaveAsName
    END
--1^-----------------------------------
    SET @sUnprocessedFolder = dbo.UFN_GETVARIABLEVALUE('ErrorSupplyerReplyFolder')
    IF @sUnprocessedFolder <> ''
    BEGIN
      EXEC @iRes = dbo.usp_ForceDirectory @err_usp OUT,@sUnprocessedFolder 
      IF @iRes <> 0
      BEGIN
        SET @iErrorStatus = 1
        SET @iErrPoint = 31
        GOTO Error_F
      END
      IF RIGHT(RTRIM(@sUnprocessedFolder), 1) <>'\'
        SET @sUnprocessedFolder = @sUnprocessedFolder + '\'
      SET @sFileNameWithErrors = @sUnprocessedFolder + @sTmpSaveAsName 
    END
    ELSE
    BEGIN
      SET @sVstatus = 'Не задана переменная для папки необработанных ответов поставщиков - ErrorSupplyerReplyFolder'
      SET @iErrorStatus = 1
      GOTO Done
    END  

--Начинаем проверки   

 
    EXEC @iOleResult = master.dbo.sp_OAMethod @p_App,'WorkBooks.Open',@hWorkbooks OUT , @p_FileName
    IF @iOleResult <> 0
    BEGIN
      SET @iErrorStatus = 1
      SET @iErrPoint = 6
      GOTO Error_L
    END  
 
    --SELECT 
    --  @sFolder =  [поставщики].[папка],
    --  @sSuplier = [поставщик]
    --  FROM
    --    [dbo].[vw_Поставщики] [поставщики] 
    --    INNER JOIN [Группы Поставщиков2] 
    --      ON [поставщики].[Группа] = [Группы Поставщиков2].[ID] 
    --  WHERE [ИмяФайла] = @sTmpName
--2-----------------------------------  
    IF @iIsProduser = 0
    BEGIN
      SET @err_usp = 'Error: '
      SET @sVstatus = 'Нет поставщика  кому выведен заказ с именем ' +@sTmpName 
      SET @iErrorStatus = 1
      EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
        @App = @p_App,
        @sCol = @sErrorCol,
        @iRow = 1,
        @StringVal =  @sVstatus
      IF @iOleResult <> 0
      BEGIN
        SET @iErrPoint = 30
        GOTO Error_L
      END  
--      SET @sSaveAsName = @sFileNameWithErrors
      GOTO SaveF
    END
--2^-----------------------
/*    
    IF [dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'AX', 25) = 'mark'
    BEGIN
      SET @sVstatus = 'уже вносился.'
      SET @iErrorStatus = 1
      EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
        @App = @p_App,
        @sCol = @sErrorCol,
        @iRow = 1,
        @StringVal =  @sVstatus
      IF @iOleResult <> 0
      BEGIN
        SET @iErrPoint = 31
        GOTO Error_L
      END  
--      SET @sSaveAsName = @sFileNameWithErrors
      GOTO SaveF
    END
*/    
--    SET @iFormatType = [dbo].[ufn_CheckFormatOrders](@p_App)      YA 2018.11.30
    EXEC [dbo].[usp_CheckFormatOrders] @iFormatType OUT
    IF (@iFormatType = 1) OR (@iFormatType = 2)
    BEGIN
      EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'J',2 , @sTmp OUT
--      IF ISNULL([dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'J',2), '') = ''
      IF ISNULL(@sTmp, '') = ''
      BEGIN
        SET @sVstatus = 'Нет номера ответа.'
        SET @iErrorStatus = 1
        EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
          @App = @p_App,
          @sCol = @sErrorCol,
          @iRow = 2,
          @StringVal =  @sVstatus
        IF @iOleResult <> 0
        BEGIN
          SET @iErrPoint = 32
          GOTO Error_L
        END
        GOTO SaveF
      END
      
      IF (@p_DatePrihoda IS NULL)
      BEGIN
        SET @sVstatus = 'Не указана или не распознана дата ответа.'
        SET @iErrorStatus = 1
        EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
          @App = @p_App,
          @sCol = @sErrorCol,
          @iRow = 3,
          @StringVal =  @sVstatus
        IF @iOleResult <> 0
        BEGIN
          SET @iErrPoint = 33
          GOTO Error_L
        END  
        GOTO SaveF
      END
    END
        
      
    DECLARE @sTmpPriceCol varchar(2)
    DECLARE @sTmpQuantityCol varchar(2)
    DECLARE @sTmpPriceInReplayCol varchar(2)
    DECLARE @sTmpQuantityInReplayCoL varchar(2)
    DECLARE @sPrimclientuCol varchar(2)
    DECLARE @sPrimCol varchar(2)
    
---    SET @iFormatType = [dbo].[ufn_CheckFormatOrders](@p_App)
    IF @iFormatType > 0
    BEGIN
      DECLARE @sTmpSupplyer nvarchar(10)
      DECLARE @iTmpSupplyer int
      DECLARE @sTmpReplyNum nvarchar(50)
      DECLARE @dTmpReplyDate datetime
      
      IF @iFormatType = 1 --Standart
      BEGIN
        SET @sTmpPriceCol = 'E'
        SET @sTmpQuantityCol = 'F'
        SET @sTmpPriceInReplayCol = 'G'
        SET @sTmpQuantityInReplayCol = 'H'
        SET @sPrimclientuCol = 'J'
        SET @sPrimCol = 'K'
--        SET @sTmpReplyNum = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'J2', -1)
        EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'J2', -1, @sTmpReplyNum OUT
        SET @sTmpReplyNum = ISNULL(@sTmpReplyNum, '')
      END
      ELSE IF @iFormatType = 2 --Standart3  
      BEGIN
        SET @sTmpPriceCol = 'G'
        SET @sTmpQuantityCol = 'E'
        SET @sTmpPriceInReplayCol = 'J'
        SET @sTmpQuantityInReplayCol = 'H'
        SET @sPrimclientuCol = 'L'
        SET @sPrimCol = 'M'
--        SET @sTmpReplyNum = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'J2', -1)
        EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'J2', -1, @sTmpReplyNum OUT
        SET @sTmpReplyNum = ISNULL(@sTmpReplyNum, '')
      END
      ELSE IF @iFormatType = 3 --Standart4  
      BEGIN
        SET @sTmpPriceCol = 'F'
        SET @sTmpQuantityCol = 'E'
        SET @sTmpPriceInReplayCol = 'F'
        SET @sTmpQuantityInReplayCol = 'G'
        SET @sPrimclientuCol = 'J'
        SET @sPrimCol = 'K'
--        SET @sTmpReplyNum = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'E2', -1)
        EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'H2', -1, @sTmpReplyNum OUT
        SET @sTmpReplyNum = ISNULL(@sTmpReplyNum, '')
      END

      SET @iVnesenie = 0  
      SET @iRow = @iBgRow
--      SET @sTmp = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'B',@iRow) 
      EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'B', @iRow, @sTmp OUT
      SET @sTmp = ISNULL(@sTmp, '')
      IF LTRIM(RTRIM(@sTmp)) <> ''
        SET @iRef = CAST(@sTmp as dec)
      ELSE
        SET @iRef = 0

--      SET @sTmpSupplyer = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'C3', -1)
      EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'C3', -1, @sTmpSupplyer OUT
      SET @sTmpSupplyer = ISNULL(@sTmpSupplyer, '')
      SET @dTmpReplyDate = GETDATE() 
--3-!-----------

      IF @iIsProduser = 0
      BEGIN
        IF @sTmpSupplyer <> ''
        BEGIN
          BEGIN TRY
            SET @iTmpSupplyer = INT(CAST(REPLACE(@sTmpsupplyer,',','.') as dec))
          END TRY
          BEGIN CATCH
            SET @iTmpSupplyer = 0
          END CATCH
          IF @iTmpSupplyer <> 0
          BEGIN
            SELECT 
              @sFolder =  [Группы Поставщиков2].[папка],
              @sSuplier = [поставщик],
              @iSupplier = [Счетчик]    --22.02.2017 YA
              FROM
                [dbo].[vw_Поставщики] [поставщики] 
                INNER JOIN [Группы Поставщиков2] 
                  ON [поставщики].[Группа] = [Группы Поставщиков2].[ID] 
                WHERE [Счетчик] = @iTmpSupplyer
            SET @iIsProduser = @@ROWCOUNT
          END
        END
        IF @sTmpSupplyer = '' OR @iTmpSupplyer = 0 OR @iIsProduser = 0
        BEGIN
          SET @err_usp = 'Error: '
          SET @sVstatus = 'Нет поставщика  кому выведен заказ с именем ' +@sTmpName 
          SET @iErrorStatus = 1
          EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
            @App = @p_App,
            @sCol = @sErrorCol,
            @iRow = 1,
            @StringVal =  @sVstatus
          IF @iOleResult <> 0
          BEGIN
            SET @iErrPoint = 30
            GOTO Error_L
          END  
    --      SET @sSaveAsName = @sFileNameWithErrors
          GOTO SaveF
        END
      END

      IF @iIsProduser > 0
      BEGIN
        EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'BuildPath', @sDirectory Out, @sFolder, @sSuplier
        IF @iOleResult <> 0
        BEGIN
          SET @iErrorStatus = 1
          SET @iErrPoint = 4
          GOTO Error_F
        END
    --    PRINT @sDirectory
        EXEC @iRes = dbo.usp_ForceDirectory @err_usp out,@sDirectory 
        IF @iRes <> 0
        BEGIN
          SET @iErrorStatus = 1
          SET @iErrPoint = 3
          GOTO Error_F
        END
    --    SET @sSaveAsName = @sDirectory + '\внесен_' + @sSaveAsName
        SET @sTmp = 'внесен_' + @sOKSaveAsName
        EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'BuildPath', @sSaveAsName Out, @sDirectory, @sTmp
      END
--3^------------

      WHILE @iRef > 0  
      BEGIN
--        SET @sVstatus = [dbo].[ufn_CheckReply](@p_App, @iRef,@iSupplier, @iFormatType,@iRow)
        EXEC [dbo].[usp_CheckReply] @iRef, @iSupplier, @iFormatType, @iRow, @sVstatus OUT   --YA 2018.11.30
        IF @sVstatus = ''   
        BEGIN
          DECLARE @sTmpManufacturer nvarchar(50)
          DECLARE @sTmpproduct nvarchar(50)
          DECLARE @sTmpPrice nvarchar(10)
          DECLARE @sTmpQuantity nvarchar(10)
          DECLARE @sTmpPriceInReplay nvarchar(10)
          DECLARE @sTmpQuantityInReplay nvarchar(10)
          DECLARE @sTmpcomment nvarchar(50)
          DECLARE @sTmpCommentToClient nvarchar(255)

--          SET @sTmpPrice = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpPriceCol, @iRow)  
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpPriceCol, @iRow, @sTmpPrice OUT
          SET @sTmpPrice = ISNULL(@sTmpPrice, '')
--          SET @sTmpQuantity = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpQuantityCol, @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpQuantityCol, @iRow, @sTmpQuantity OUT
          SET @sTmpQuantity = ISNULL(@sTmpQuantity, '')
--          SET @sTmpManufacturer = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'C', @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'C', @iRow, @sTmpManufacturer OUT
          SET @sTmpManufacturer = ISNULL(@sTmpManufacturer, '')
--          SET @sTmpproduct = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'D', @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'D', @iRow, @sTmpproduct OUT
          SET @sTmpproduct = ISNULL(@sTmpproduct, '')
--          SET @sTmpPriceInReplay = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpPriceInReplayCol, @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpPriceInReplayCol, @iRow, @sTmpPriceInReplay OUT
          SET @sTmpPriceInReplay = ISNULL(@sTmpPriceInReplay, '')
--          SET @sTmpQuantityInReplay = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpQuantityInReplayCol, @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpQuantityInReplayCol, @iRow, @sTmpQuantityInReplay OUT
          SET @sTmpQuantityInReplay = ISNULL(@sTmpQuantityInReplay, '')
--          SET @sTmpcomment = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sPrimCol, @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sPrimCol, @iRow, @sTmpcomment OUT
          SET @sTmpcomment = ISNULL(@sTmpcomment, '')
--          SET @sTmpCommentToClient = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sPrimclientuCol, @iRow)
          EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sPrimclientuCol, @iRow, @sTmpCommentToClient OUT
          SET @sTmpCommentToClient = ISNULL(@sTmpCommentToClient, '')
          
--usp_Добавление в tmp_ОтветПоставщика
          DECLARE @dTmpQuantityInReplay dec(12,2)
          DECLARE @dTmpPriceInReplay dec(12,2)
          
          IF @sTmpQuantityInReplay <> ''
            SET @dTmpQuantityInReplay = CAST(REPLACE(@sTmpQuantityInReplay,',','.') as dec(10,2))
          ELSE
            SET @dTmpQuantityInReplay = 0
			            
          SET @dTmpPriceInReplay = CAST(REPLACE(@sTmpPriceInReplay,',','.') as dec(10,2))
  
         
          DECLARE @iDateImc int
          DECLARE @sPeriod varchar(50)
          DECLARE @iDelivDays int
          DECLARE @dtDtaZakaza datetime
          
          DECLARE @dtTmp datetime
          DECLARE @dTmpSum dec(12,2)
                  
          
          SELECT  
            @iDateImc = date_inc,
            @sPeriod = period,
            @dtDtaZakaza = [ДатаЗаказаПоставщику]
            FROM  [dbo].[Заказы] WITH (NOLOCK)
            WHERE NГлавный = @iRef
          
          SET @iDelivDays = dbo.ufn_GetPeriodFromStr(@sPeriod)
          SET @iDelivDays += ISNULL(@iDateImc,0)
          --print @sPeriod + ', ' + CAST(@iDelivDays as varchar) + ', '+ CAST(@iDateImc as varchar) 
          --print @dTmpReplyDate 
          --print ISNULL(@dtDtaZakaza, GETDATE())    
          --print dbo.ufn_DateAddWorkday(ISNULL(@dtDtaZakaza, GETDATE()),@iDelivDays)  
          
          IF @iFormatType = 3--Standart4 
          BEGIN
            SET @dTmpQuantityInReplay = CAST(REPLACE(@sTmpQuantity,',','.') as dec)
              - @dTmpQuantityInReplay   
            IF @dTmpQuantityInReplay  < 0
              SET @dTmpQuantityInReplay = 0
            SET @dTmpPriceInReplay = @dTmpPriceInReplay * CAST(@dTmpQuantityInReplay as int)
            
            SET @dtTmp = dbo.ufn_DateAddWorkday(ISNULL(@dtDtaZakaza, GETDATE()),@iDelivDays)
          END  
          ELSE
          BEGIN
            SET @dtTmp = ISNULL(@p_DatePrihoda,@dTmpReplyDate)  
          END  
          
          INSERT INTO @tTmp
           ([reference]
           ,[производитель]
           ,[деталь]
           ,[цена]
           ,[кол-во]
           ,[цена в ответе]
           ,[валюта в ответе]
           ,[кол-во в ответе]
           ,[примечание]
           ,[поставщик]
           ,[НомерОтветаПоставщика]
           ,[ДатаОтветаПоставщика]
           ,[ДатаОжидаемогоПрихода]
           ,[ВнутренийНомерВнесения]
           ,[Test]
           ,[примечаниеклиенту])
          VALUES
           (
           @iRef --@p_reference 
           ,@sTmpManufacturer --@p_manufacturer
           ,@sTmpproduct --@p_product
           ,CAST(REPLACE(@sTmpPrice,',','.') as dec(10,2))
           ,CAST(REPLACE(@sTmpQuantity,',','.') as dec)
           ,@dTmpPriceInReplay --AY
           ,0
           ,@dTmpQuantityInReplay
           ,@sTmpcomment --@p_comment
           ,CAST(REPLACE(@sTmpsupplyer,',','.') as dec)
           ,@sTmpReplyNum --@p_ReplyNum
           ,@dTmpReplyDate --@p_ReplyDate
           ,@dtTmp --ISNULL(@p_DatePrihoda,@dTmpReplyDate)   --@p_willRecieveDate
           ,@p_VnuNomer --@p_vnunumber
           ,0 --@p_Test
           ,@sTmpCommentToClient --@p_CommentToClient
           )

          IF @@ROWCOUNT = 0
            SET @sVstatus = @sVstatus + 'Невозможно добавить запись.'
          ELSE 
            SET @iAddedRows +=1  

          --EXEC @iVnesenie = [dbo].[usp_Добавление в tmp_ОтветПоставщика] 
          --  @p_reference = @iRef,
          --  @p_manufacturer = @sTmpManufacturer,
          --  @p_product = @sTmpproduct,
          --  @p_price  = @sTmpPrice,
          --  @p_quantity = @sTmpQuantity,
          --  @p_PriceInReply = @sTmpPriceInReplay,
          ----	[валюта в ответе] int NULL,
          --  @p_quantityInReplay = @sTmpQuantityInReplay,
          --  @p_comment = @sTmpcomment,
          --  @p_supplyer = @sTmpsupplyer,
          --  @p_ReplyNum = @sTmpReplyNum,
          --  @p_ReplyDate = @dTmpReplyDate,
          --  @p_willRecieveDate =  @p_DatePrihoda ,
          --  @p_vnunumber = @p_VnuNomer,
          --  @p_CommentToClient = @sTmpCommentToClient
          
        END  
        
        IF @sVstatus <> '' 
        BEGIN
          IF @sVstatus <> 'Ответ уже подгружен'
           SET @iErrorStatus = 1
          EXEC @iOleResult = dbo.usp_WriteErrorToExcelCellA1
            @App = @p_App,
            @sCol = @sErrorCol,
            @iRow = @iRow,
            @StringVal =  @sVstatus
          IF @iOleResult <> 0
          BEGIN
            SET @iErrPoint = 33
            GOTO Error_L
          END  
        END  
      
--        IF @iVnesenie <= 0
--        BEGIN
--          SET @iErrorStatus = 1       
--          SET @err_usp = 'Error: '
--          SET @p_Vstatus = 'не добавлено в таблицу'
--          BREAK
----          GOTO Error 
--        END  
        SET @iRow = @iRow +1  
--        SET @iRef = CAST([dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'B',@iRow) as int)
--        SET @sTmp = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App, 'B',@iRow) 
        EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'B', @iRow, @sTmp OUT
        SET @sTmp = ISNULL(@sTmp, '')
        IF LTRIM(RTRIM(@sTmp)) <> ''
          SET @iRef = CAST(@sTmp as int)
        ELSE
          SET @iRef = 0
      END --WHILE
/*      
      IF @iErrorStatus = 0
      BEGIN
        EXEC @iOleResult = [dbo].usp_WriteToExcelCellA1
          @App = @p_App,
          @sCol = 'AX',
          @iRow = 25,
          @StringVal = ''-- 'mark'--!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
        IF @iOleResult <> 0
        BEGIN
          SET @iErrPoint = 7
          GOTO Error_L
        END
      END
*/      
SaveF:
      IF @iErrorStatus = 0
      BEGIN
        DECLARE @iRTmp int
        INSERT INTO [dbo].[tmp_ОтветПоставщика]
           ([reference]
           ,[производитель]
           ,[деталь]
           ,[цена]
           ,[кол-во]
           ,[цена в ответе]
           ,[валюта в ответе]
           ,[кол-во в ответе]
           ,[примечание]
           ,[поставщик]
           ,[НомерОтветаПоставщика]
           ,[ДатаОтветаПоставщика]
           ,[ДатаОжидаемогоПрихода]
           ,[ВнутренийНомерВнесения]
           ,[Test]
           ,[примечаниеклиенту]
           ,OtvetFileName)
          SELECT   
              [reference]
             ,[производитель]
             ,[деталь]
             ,[цена]
             ,[кол-во]
             ,[цена в ответе]
             ,[валюта в ответе]
             ,[кол-во в ответе]
             ,[примечание]
             ,[поставщик]
             ,[НомерОтветаПоставщика]
             ,[ДатаОтветаПоставщика]
             ,[ДатаОжидаемогоПрихода]
             ,[ВнутренийНомерВнесения]
             ,[Test]
             ,[примечаниеклиенту]
             ,@sOKSaveAsName
           FROM @tTmp
        SET @iRTmp = @@ROWCOUNT   
        IF @iRTmp <> @iAddedrows
        BEGIN
          SET @iErrorStatus = 2
          IF @iRTmp > 0
            SET @p_Vstatus = 'Ошибка добавления в систему. ' + @p_FileName
        END     
      END

      IF @iErrorStatus <> 0
      BEGIN
        SET @sSaveAsName = @sFileNameWithErrors
        IF @iErrorStatus =2
        BEGIN
          EXEC [dbo].[usp_ОткатВнесенияОтвета] @p_VnuNomer   
          SET @iErrorStatus = 1       
        END
      END  

      IF dbo.ufn_FileExists(@sSaveAsName) >0
      BEGIN
        EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'DeleteFile', NULL, @sSaveAsName 
        IF @iOleResult <> 0
        BEGIN
          SET @iErrPoint = 8
          GOTO Error_F
        END
      END  
      
      EXEC @iOleResult = sp_OASetProperty @p_App,'ActiveWorkbook.CheckCompatibility', 0
      EXEC @iOleResult = sp_OASetProperty @p_App, 'DisplayAlerts', 0
      EXEC @iOleResult = sp_OASetProperty @p_App, 'EnableEvents', 0
      --IF @iRes <> 0
      --BEGIN
      --  SET @iErrPoint = 100
      --  GOTO Error
      --END  

--      EXEC @iOleResult = sp_OAMethod @hWorkbooks, N'SaveAs', NULL, @sSaveAsName, @iOutputFileFormat
      EXEC @iOleResult = sp_OAMethod @hWorkbooks, N'Save', NULL--, @sSaveAsName, @iOutputFileFormat
      IF @iOleResult <> 0
      BEGIN
        SET @iErrPoint = 9
        GOTO Error_L
      END  
      EXEC master.dbo.sp_OADestroy @hWorkbooks
      EXEC @iOleResult = sp_OASetProperty @p_App, 'DisplayAlerts', 1
      EXEC @iOleResult = sp_OASetProperty @p_App, 'EnableEvents', 1
      EXEC @iOleResult = master.dbo.sp_OAMethod @p_App,'Quit'
      IF @iOleResult <> 0
      BEGIN
        SET @iErrPoint = 10
        GOTO Error_L
      END  
      IF dbo.ufn_FileExists(@p_FileName) >0
      BEGIN
        SET @iTmp = 0
        EXEC @iRes = dbo.usp_CopyFile @p_FileName,@sSaveAsName 
--        EXEC @iRes =  dbo.usp_MoveFile @p_FileName,@sSaveAsName 
        IF @iRes <> 0
        BEGIN
          SET @p_Vstatus = 'Невозможно скопировать файл ' + @p_FileName
          SET @iErrorStatus = 1
        END
        ELSE
        BEGIN
          EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'DeleteFile', NULL, @p_FileName 
          --Иногда, почему-то с первого раза не удаляет       
          WHILE (dbo.ufn_FileExists(@p_FileName) >0) AND (@iTmp <= 5)
          BEGIN
            WAITFOR DELAY '00:00:01'
            EXEC @iOleResult = main.dbo.sp_OAMethod @hFSO, 'DeleteFile', NULL, @p_FileName 
            --IF @iOleResult <> 0
            --BEGIN
            --  SET @p_Vstatus = 'Невозможно удалить файл ' + @p_FileName
            --  SET @iErrorStatus = 1
            --  SET @iErrPoint = 11
            --  GOTO Error_F
            --END
            SET @iTmp +=1
          END --WHLE
          IF @iOleResult <> 0
          BEGIN
            SET @p_Vstatus = 'Невозможно удалить файл ' + @p_FileName
            SET @iErrorStatus = 1
            SET @iErrPoint = 11
            GOTO Error_F
          END
        END  
      END  
       
--      SET @p_Vstatus = 'Загружен'

    END  
    ELSE
    BEGIN
--      SET @err_usp = 'Error: '
      SET @iErrorStatus = 1
      SET @p_Vstatus = 'не удовлетворяет формату'
      GOTO Done
    END
--  END
  
--!!!!!!!!!!!  
  --ELSE
  --BEGIN
  --  SET @err_usp = 'Error: '
  --  SET @sVstatus = 'нет поставщика  кому выведен заказ с именем ' +@sTmpName 
  --  GOTO Done
  --END
--!!!!!!!!  
  
  GOTO Done
  
Error_F:
  SELECT @sProcName = object_name(@@procid)--FROM master.sys.objects;
  EXEC master.dbo.sp_OAGetErrorInfo @hFSO, @src out, 
      @error_description out 
  --    SELECT @iErrPoint as Point, @src as Source, @error_description as description 
    SET @err_usp = 'Error: ' + CAST(ISNULL(@iErrPoint, 0) AS varchar)
      + ' Proc ' + ISNULL(@sProcName, '') 
      + '. ' + ISNULL(@src, '') + '. ' + ISNULL(@error_description,'')
   GOTO Done
   
Error_L:
  SELECT @sProcName = object_name(@@procid)--FROM master.sys.objects;
  EXEC master.dbo.sp_OAGetErrorInfo @p_App, @src out, 
      @error_description out 
  --    SELECT @iErrPoint as Point, @src as Source, @error_description as description 
    SET @err_usp = 'Error: ' + CAST(ISNULL(@iErrPoint, 0) AS varchar)
      + ' Proc ' + ISNULL(@sProcName, '') 
      + '. ' + ISNULL(@src, '') + '. ' + ISNULL(@error_description,'')
  GOTO Done   

--Error:
--  EXEC [dbo].[usp_ОткатВнесенияОтвета] @p_VnuNomer
       
Done:
  IF @iErrorStatus <> 0 
  BEGIN
    IF @err_usp ='OK'    
      SET @err_usp = 'Error: '
    IF @p_Vstatus = ''
      IF @iErrPoint = 5
        SET @p_Vstatus = 'Был загружен раньше.'
      ELSE 
        SET @p_Vstatus = 'Не загружен.'
    ELSE
      IF @iErrPoint = 5
        SET @p_Vstatus = 'Был загружен раньше.' + @p_Vstatus
      ELSE 
        SET @p_Vstatus = 'Не загружен.' + @p_Vstatus  
  END  
  ELSE
    SET @p_Vstatus = 'Загружен'
     
  IF  ISNULL(@hFSO,-1) > 0     
    EXEC master.dbo.sp_OADestroy @hFSO
  IF ISNULL(@hWorkbooks,-1) >0
  BEGIN   
    EXEC master.dbo.sp_OADestroy @hWorkbooks
    EXEC @iOleResult = master.dbo.sp_OAMethod @p_App,'Quit'
    IF @iOleResult <> 0
    BEGIN
      SET @iErrPoint = 12
      SELECT @sProcName = object_name(@@procid)--FROM master.sys.objects;
      EXEC master.dbo.sp_OAGetErrorInfo @p_App, @src out, 
          @error_description out 
      --    SELECT @iErrPoint as Point, @src as Source, @error_description as description 
        SET @err_usp = 'Error: ' + CAST(ISNULL(@iErrPoint, 0) AS varchar)
          + ' Proc ' + ISNULL(@sProcName, '') 
          + '. ' + ISNULL(@src, '') + '. ' + ISNULL(@error_description,'')
    END
    
  END  
END TRY
BEGIN CATCH
  SET @err_usp = 'Error: '+ CAST(ERROR_NUMBER() AS varchar)+'. Proc: '
      +ISNULL(ERROR_PROCEDURE(),'')
      + 'Line: ' + CAST(ISNULL(ERROR_LINE(),0) AS varchar)
      +'.'+ISNULL(ERROR_MESSAGE(),'')
  print @err_usp   
  IF @hWorkbooks >0
  BEGIN
    EXEC @iOleResult = master.dbo.sp_OAMethod @p_App,'Quit'
    EXEC master.dbo.sp_OADestroy @hWorkbooks    
  END  
  RETURN ERROR_NUMBER()
END CATCH  
END
