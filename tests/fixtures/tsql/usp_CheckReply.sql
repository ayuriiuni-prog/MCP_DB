USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_CheckReply]    Script Date: 18.12.2018 16:32:29 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
--2017.08.25 YA - добавил проверку артикула
--YA 2017.08.28 - определяются уже подгруженные ответы
--2017.09.05 YA - в сообщение на проверку артикула добавлен артикул из базы

-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date, ,>
-- Description:	<Description, ,>
-- =============================================
ALTER PROCEDURE [dbo].[usp_CheckReply] 
--CREATE PROCEDURE [dbo].[usp_CheckReply] 
	@p_NGalavn int,
	@p_Supplier int,  --22.02.2017 YA
	@p_FormatType int,
	@p_RowNum int,
  @p_Pesult varchar(500) OUT
AS
BEGIN
  DECLARE @ResultVar varchar(500)
	
  DECLARE @dPriceUp dec(12,2) = 0.03
	
  DECLARE @sTmpPriceCol varchar(2)
  DECLARE @sTmpQuantityCol varchar(2)
  DECLARE @sTmpPriceInReplayCol varchar(2)
  DECLARE @sTmpQuantityInReplayCoL varchar(2)
  DECLARE @sTmpDetalNumCol varchar(2)
  
  DECLARE @sTmpPrice nvarchar(10)
  DECLARE @sTmpQuantity nvarchar(10)
  DECLARE @sTmpPriceInReplay nvarchar(10)
  DECLARE @sTmpQuantityInReplay nvarchar(10)
  DECLARE @sTmpDetalNumInReplay nvarchar(50)
  DECLARE @sRSum nvarchar(10) = '0'
  
  DECLARE @dPrice dec(12,2)
  DECLARE @dRPrice dec(12,2)
  DECLARE @dReplyPrice dec(12,2)
  DECLARE @dCCurs dec(12,3)
  DECLARE @iQuant int
  DECLARE @iRQuant int
  DECLARE @iReplyQuant int
  DECLARE @iQuantPrint int
  DECLARE @iQuantNoPrint int
  DECLARE @sDetalNum nvarchar(50)
  DECLARE @sDetalNum2 nvarchar(50)
  DECLARE @iIsLoaded int            --YA 2017.08.28

  DECLARE @dCostPrice dec(12,2)
  DECLARE @dRSum dec(12,2) = 0
  

  SET @ResultVar =''
  SET @p_Pesult = ''
  
  SET @sTmpDetalNumCol = 'D'
  IF @p_FormatType = 1 --Standart
  BEGIN
    SET @sTmpPriceCol = 'E'
    SET @sTmpQuantityCol = 'F'
    SET @sTmpPriceInReplayCol = 'G'
    SET @sTmpQuantityInReplayCol = 'H'
  END
  ELSE IF @p_FormatType = 2 --Standart3  
  BEGIN
    SET @sTmpPriceCol = 'F'
    SET @sTmpQuantityCol = 'E'
    SET @sTmpPriceInReplayCol = 'I'
    SET @sTmpQuantityInReplayCol = 'H'
  END 
  ELSE IF @p_FormatType = 3 --Standart4  
  BEGIN
    SET @sTmpPriceCol = 'F'
    SET @sTmpQuantityCol = 'E'
    SET @sTmpPriceInReplayCol = 'F'
    SET @sTmpQuantityInReplayCol = 'G'
  END 
  
--  SET @sTmpPrice = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpPriceCol, @p_RowNum)  
  EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpPriceCol, @p_RowNum, @sTmpPrice OUT
  SET @sTmpPrice = ISNULL(@sTmpPrice, '')
--  SET @sTmpQuantity = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpQuantityCol, @p_RowNum)
  EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpQuantityCol, @p_RowNum, @sTmpQuantity OUT
  SET @sTmpQuantity = ISNULL(@sTmpQuantity, '')
--  SET @sTmpPriceInReplay = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpPriceInReplayCol, @p_RowNum)
  EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpPriceInReplayCol, @p_RowNum, @sTmpPriceInReplay OUT
  SET @sTmpPriceInReplay = ISNULL(@sTmpPriceInReplay, '')
--  SET @sTmpQuantityInReplay = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpQuantityInReplayCol, @p_RowNum)
  EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpQuantityInReplayCol, @p_RowNum, @sTmpQuantityInReplay OUT
  SET @sTmpQuantityInReplay = ISNULL(@sTmpQuantityInReplay, '')
--  SET @sTmpDetalNumInReplay = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,@sTmpDetalNumCol, @p_RowNum)
  EXEC [dbo].[usp_GetFromTmpTblForXLSValue] @sTmpDetalNumCol, @p_RowNum, @sTmpDetalNumInReplay OUT
  SET @sTmpDetalNumInReplay = ISNULL(@sTmpDetalNumInReplay, '')
  IF @p_FormatType = 2 --Standart3
  BEGIN  
--    SET @sRSum = [dbo].[ufn_ReadTextFromExcelCellA1](@p_App,'J', @p_RowNum)    
    EXEC [dbo].[usp_GetFromTmpTblForXLSValue] 'J', @p_RowNum, @sRSum
    SET @sRSum = ISNULL(@sRSum, '')
  END
  IF @p_FormatType = 3  --Standart4
    IF @sTmpQuantityInReplay = ''
      SET @sTmpQuantityInReplay = '0'
  

  IF (@sTmpPrice = '')
    OR (@sTmpQuantity = '')
    OR (@sTmpPriceInReplay = '')
    OR (@sTmpQuantityInReplay = '')
  BEGIN
    SET @ResultVar ='Не заполнены поля '
    SET @p_Pesult = @ResultVar
    RETURN 1
  END  

  IF ([dbo].[ufn_IsNumeric](@sTmpPrice) = 0)
    OR ([dbo].[ufn_IsNumeric](@sTmpQuantity) = 0)
    OR ([dbo].[ufn_IsNumeric](@sTmpPriceInReplay) = 0)
    OR ([dbo].[ufn_IsNumeric](@sTmpQuantityInReplay) = 0)
    OR ([dbo].[ufn_IsNumeric](@sRSum) = 0)
  BEGIN
    SET @ResultVar ='Ошибка в заполнении числовых полей '
    SET @p_Pesult =  @ResultVar
    RETURN 2
  END  

  SELECT
    @iQuant = [Кол-во],
    @iQuantPrint = [Кол-во в счетах распечатанных],
    @iQuantNoPrint = [Кол-во в счетах нераспечатанных],
    @dPrice = ROUND([ЦенаПрайса]*(1-[Скидка]/100.0)*[КПрайса]*100.0,0)/100.0,
    --@dPrice = ROUND(dbo.fn_zakupka([Заказы].[ЦенаПрайса], [Заказы].[Скидка], [Заказы].[КПрайса],
    --     [Заказы].[КПоставщика], [Заказы].[ККурса], [Заказы].[КДобавочный], [Заказы].[Залог],[ROE].[kurs]),2)
    @dCCurs = [ККурса],
    @sDetalNum = [НомерДетали],
    @sDetalNum2 = [НомерДетали2],
    @iIsLoaded = CASE WHEN [ДатаОтветаПоставщика] IS NULL --YA 2017.08.28
        THEN 0
        ELSE 1
      END    
    FROM dbo.Заказы with(nolock) 
      --INNER JOIN [MAIN].[dbo].[Currencies] cur with(nolock) 
      --  ON [cur].[№ГБД]=[Заказы].[ВалютаПрайса]
      --LEFT JOIN [main].[dbo].[RatesOfExchange_log] [ROE] with(nolock) 
      --  ON ([ROE].[RatesOfExchangeUpdateId]=[Заказы].[ratesofExchange_Update_Id] 
      --    AND [ROE].[currency_id]=2 AND [ROE].[currency2_id]=[cur].[currency_id])
    WHERE ([NГлавный] = @p_NGalavn)
  IF @@ROWCOUNT = 0
  BEGIN
    SET @ResultVar ='Нет такого заказа '
    SET @p_Pesult =  @ResultVar
    RETURN 3
  END      
  
  IF @iIsLoaded  = 1                          --YA 2017.08.28
  BEGIN
    SET @ResultVar ='Ответ уже подгружен '
    SET @p_Pesult =  @ResultVar
    RETURN 4
  END      
  
  SET @dRPrice = CAST(REPLACE(@sTmpPrice,',','.') as dec(12,2))
  SET @iRQuant = CAST(ROUND(CAST(REPLACE(@sTmpQuantity,',','.') as dec),0) as int)    
  SET @dPrice = CAST(@dPrice as dec(12,2))

  SET @iReplyQuant = CAST(ROUND(CAST(REPLACE(@sTmpQuantityInReplay,',','.') as dec),0) as int)    
  IF @p_FormatType = 3  --Standart4
  BEGIN
    SET @iReplyQuant = @iRQuant - @iReplyQuant
    IF @iReplyQuant < 0
      SET @iReplyQuant = 0
  END  

  IF @p_FormatType = 2 --Standart3
  BEGIN
    SET @dReplyPrice = CAST(REPLACE(@sTmpPriceInReplay,',','.') as dec(12,2))
    SET @dRSum = CAST(REPLACE(@sRSum,',','.') as dec(12,2))
  END  
  ELSE IF @p_FormatType = 1 --Standart
  BEGIN
    IF @iReplyQuant <> 0
      SET @dReplyPrice = ROUND(CAST(REPLACE(@sTmpPriceInReplay,',','.') as dec(12,2))/@iReplyQuant,2)
    ELSE   
      SET @dReplyPrice = 0
    IF @iRQuant <> 0
      SET @dRPrice =  ROUND(@dRPrice/@iRQuant,2)
    ELSE  
      SET @dRPrice = 0
  END
  ELSE IF @p_FormatType = 3  --Standart4
  BEGIN
    IF @iReplyQuant = 0
      SET @dReplyPrice = 0
    ELSE
    BEGIN  
      SET @dReplyPrice = CAST(REPLACE(@sTmpPriceInReplay,',','.') as dec(12,2))
      SET @dRPrice = @dPrice    --21.02.2017 YA
    END  
  END  
      
--  SET @iRQuant = CAST(ROUND(CAST(REPLACE(@sTmpQuantity,',','.') as dec),0) as int)    

  IF (@iReplyQuant = 0)
    AND ((@dReplyPrice <> 0) OR (@dRSum <> 0))
  BEGIN
    SET @ResultVar ='Не указано количество в ответе. '
    SET @p_Pesult =  @ResultVar
    RETURN 5
  END  
  
  IF (@iReplyQuant <> 0)
    AND (@dReplyPrice = 0)
  BEGIN
    SET @ResultVar ='Не указана цена в ответе. '
    SET @p_Pesult =  @ResultVar
    RETURN 6
  END  

  DECLARE @sTmpDetalNumInReplayCA nvarchar(50)
  SET @sTmpDetalNumInReplayCA = [dbo].[ufn_ClearArticul](@sTmpDetalNumInReplay) 
  IF (@iReplyQuant <> 0)
    AND (@dReplyPrice <> 0)
  BEGIN  
    IF (@sTmpDetalNumInReplay <> @sDetalNum)
       AND 
       (@sTmpDetalNumInReplay <> @sDetalNum2)
       AND
       ('0'+@sTmpDetalNumInReplay <> @sDetalNum)
       AND 
       ('0'+@sTmpDetalNumInReplay <> @sDetalNum2)
       AND       
       (@sTmpDetalNumInReplayCA <> @sDetalNum)
       AND
       (@sTmpDetalNumInReplayCA <> @sDetalNum2)
       AND
       (@sTmpDetalNumInReplayCA <> [dbo].[ufn_ClearArticul](@sDetalNum)
       AND 
       (SUBSTRING(@sTmpDetalNumInReplayCA, 2, LEN(@sTmpDetalNumInReplayCA)-1 ) <> @sDetalNum2)
       )
       
    BEGIN
      SET @ResultVar =@ResultVar + 'Не совпадает артикул ('+@sDetalNum+ '). '
    END    
    
    IF @iReplyQuant > @iRQuant
    BEGIN
      SET @ResultVar =@ResultVar + 'Не совпадает количество. '
  --    RETURN @ResultVar
    END  

    IF @iQuant <> @iRQuant
    BEGIN
      SET @ResultVar = @ResultVar + 'Не совпадает количество в заказе. '
  --    RETURN @ResultVar
    END
--    SET @dRPrice = CAST(REPLACE(@sTmpPrice,',','.') as dec)
    
    IF @dPrice = @dRPrice
    BEGIN
      IF @dRPrice <> 0
      BEGIN   
        IF (@dReplyPrice*100.0 - @dRPrice*@dCCurs*100.0)/@dRPrice > @dPriceUp*100
          SET @ResultVar = @ResultVar + ' Превышение цены в ответе более '+CAST(@dPriceUp*100 as varchar) + '%. '
        --ELSE
        --  IF (@dPrice > @dReplyPrice +0.05) AND (@p_Supplier<>316) --22.02.2017 YA
        --    SET @ResultVar = @ResultVar + ' Цена в ответе '+CAST(@dReplyPrice as varchar) + ' меньше цены в заказе '+CAST(@dPrice as varchar) + '. '   --21.02.2017 YA
      END  
    END    
    ELSE
      SET @ResultVar = @ResultVar + ' ' + CAST(CAST(@dRPrice as dec(12,2))as varchar) + 'Не совпадает с ценой в заказе ' +CAST(@dPrice as varchar) +'. '
      
  --     AND ([кол-во] - ([Кол-во в счетах распечатанных] + [Кол-во в счетах нераспечатанных]) >=  @p_Quantity)
    IF @iReplyQuant >(@iQuant - (@iQuantPrint + @iQuantNoPrint))
    BEGIN
      SET @ResultVar = @ResultVar + 'Лишнее количество ответе. '
      SET @p_Pesult =  @ResultVar
      RETURN 7
    END       
  END
  SET @p_Pesult =  @ResultVar
	RETURN 0
END


