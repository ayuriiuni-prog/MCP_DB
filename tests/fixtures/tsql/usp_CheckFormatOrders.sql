USE [GBD_SQL]
GO
/****** Object:  UserDefinedFunction [dbo].[ufn_CheckFormatOrders]    Script Date: 30.11.2018 11:19:41 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date, ,>
-- Description:	Проверяет форматы и возвращает тип 
--             формта файла заказа.
--             Возвращает -1 если формат не определкн,
--                        -2 если ошибка при работес файлом или дркгая 
-- =============================================
--ALTER PROCEDURE [dbo].[usp_CheckFormatOrders]
CREATE PROCEDURE [dbo].[usp_CheckFormatOrders]
  @p_Result int OUT
AS
BEGIN
	DECLARE @ResultVar int
	DECLARE @i1 int
	DECLARE @i2 int
	DECLARE @iRowCount int
	DECLARE @sRange nvarchar(50)
	DECLARE @sValue nvarchar(500)
	DECLARE @sTmp nvarchar(500)
	DECLARE @iFormatsCount int
	DECLARE @iFormatsType int
	DECLARE @iTmp int
	
	DECLARE @tFormats table
    (
    [ID] int IDENTITY(1,1),
--	  [uid] int NOT NULL,
--	  [Type] int NOT NULL,
	  [Range] nvarchar(50) NULL,
	  [Value] nvarchar(50) NULL
    )
	DECLARE @tFormatsTypes table
    (
    [ID] int IDENTITY(1,1),
	  [FormatType] int NOT NULL
    )

  INSERT INTO @tFormatsTypes
    (
    [FormatType]
    )
    SELECT
      [FormatTypeID]
      FROM [dbo].[OrdersFormatTypes]
  SET @iFormatsCount = @@ROWCOUNT 
  
  SET @i1 = 1
  SET @iRowCount = 1
	WHILE @i1 <= @iFormatsCount
	BEGIN
	  SELECT 
	    @iFormatsType = [FormatType]	    
	    FROM @tFormatsTypes
	    WHERE [ID] = @i1
	    
    INSERT INTO @tFormats
      (
--      [uid] ,
	    [Range],
	    [Value]
      )
    SELECT  
--      [uid] ,
	    [Range],
	    UPPER([Value])
      FROM dbo.OrdersFormats
      WHERE [Type] = @iFormatsType
    SET @iTmp = @@ROWCOUNT 
    SET @i2 = @iRowCount
    SET @iRowCount = @iRowCount + @iTmp
    SET @ResultVar = 0
	  WHILE @i2 <= @iRowCount
	  BEGIN
	    SELECT 
	      @sRange = [Range],
	      @sValue = [Value]
	      FROM @tFormats
	      WHERE [ID] = @i2
      EXEC usp_GetFromTmpTblForXLSValue  @sRange,-1, @sTmp OUT
--	    IF UPPER(ISNULL([dbo].[ufn_ReadTextFromExcelCellA1](@p_App, @sRange,-1), '')) = @sValue  
	    IF UPPER(ISNULL(@sTmp, '')) = @sValue  
	      SET @ResultVar = @iFormatsType
	    ELSE
	    BEGIN
	      SET @ResultVar = -1
	      BREAK
	    END  
	    SET @i2 = @i2 +1
	  END
	  DELETE FROM @tFormats
	  IF @ResultVar > 0
	   BREAK 
    SET @i1 = @i1 +1
	END
  SET @p_Result = @ResultVar
	RETURN @ResultVar
END

