USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_votkaz_v2]    Script Date: 04.12.2018 11:00:34 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
/*
* 2018.11.22 YA - добавил обработку исключений транзакции
*/

/*
DECLARE @er varchar(255)
EXEC usp_votkaz 3021006,1,'',1,0, @er OUTPUT
PRINT @er
*/

ALTER PROCEDURE [dbo].[usp_votkaz_v2]
--ALTER      PROCEDURE [dbo].[usp_votkaz_v2]

@NZakaza INT,
@КолвоВОтказ INT,
@Prichina varchar(255),
@kolvo int,
@only_this_counts int,
@er varchar(255) OUTPUT
AS
BEGIN
DECLARE @i int
DECLARE @k int
DECLARE @sProcName varchar(50) = 'usp_votkaz_v2'
DECLARE @TranCounter INT;

SET @er = ''
SET @TranCounter = @@TRANCOUNT;

BEGIN TRANSACTION @sProcName

BEGIN TRY

  IF @КолвоВОтказ<=0 OR @КолвоВОтказ > @kolvo OR (@only_this_counts=1 AND @КолвоВОтказ <> @kolvo)
  BEGIN
     SET @er = 'ОШИБКА ОТКАЗА: 0'
     print @er
     ROLLBACK TRANSACTION @sProcName
     RETURN -1
--     GOTO er
  END
--print '--1-'
  INSERT INTO Заказы ( ТипЗаказа, ПричинаОтказа, [№], ДатаВнесения, Клиент, [№Клиента], Деталь, [Каталог-прайс], НомерДетали, ЦенаПрайса, Залог, Скидка, НашаЦена, [Кол-во], КлиентХочетЭтуФирму, 
  ПримечаниеНам, ПримечаниеПоставщику, ПримечаниеКлиенту, Ф_оптимизирован, Ф_автоввод, [Кол-во пришедших и распечатанных], [Кол-во пришедших и нераспечатанных], Ф_ОтправленПоставщику, Ф_Приостановлен, 
  ВесРаспечатанный, ВесНераспечатанный, [Кол-во в счетах распечатанных], [Кол-во в счетах нераспечатанных], СчетРаспечатанный, СчетНераспечатанный, ЦенаДоставкиВДоллЗаКГ, OrderSite_id, ВалютаКлиента, 
  ВалютаПрайса, ВалютаДоставки, СтоимостьДоставкиЗаКГ, КПрайса, КПоставщика, НомерДетали2, Клиент_для_расчета, [№ЗаказаПоставщику], ДатаЗаказаПоставщику, analog, [количество в ответе], 
  [общее количество в ответе], [№ОтветаПоставщика], ДатаОтветаПоставщика, reference, only_this_counts, user_koeff, withoutSubst, ГруппаСкидки, history, ratesofExchange_Update_Id, ДатаОтказа,[user_id],user_nzakaza,user_cost,subclient_comment,cost_koeff_for_view,ККурса,КДобавочный)
  SELECT 2, @Prichina AS Выражение2, Заказы.[№], Заказы.ДатаВнесения, Заказы.Клиент, Заказы.[№Клиента], Заказы.Деталь, Заказы.[Каталог-прайс], Заказы.НомерДетали, Заказы.ЦенаПрайса, Заказы.Залог, 
  Заказы.Скидка, Заказы.НашаЦена, @КолвоВОтказ AS Выражение3, Заказы.КлиентХочетЭтуФирму, Заказы.ПримечаниеНам, Заказы.ПримечаниеПоставщику, 
  LEFT(CASE WHEN CHARINDEX('[Нач. заказ', ISNULL([ПримечаниеКлиенту],''))=0 THEN '[Нач. заказ ' + CAST([Кол-во] as varchar) + ' шт] ' + ISNULL([ПримечаниеКлиенту],'')
  ELSE [ПримечаниеКлиенту] END, 200) AS ПримечаниеКлиенту
  , Заказы.Ф_оптимизирован, Заказы.Ф_автоввод, 0 AS Выражение4, 0 AS Выражение5, Заказы.Ф_ОтправленПоставщику, Заказы.Ф_Приостановлен, 0 AS Выражение6, 0 AS Выражение7, 0 AS Выражение8, 0 AS Выражение9, 
  0 AS Выражение13, 0 AS Выражение14, Заказы.ЦенаДоставкиВДоллЗаКГ, Заказы.OrderSite_id, Заказы.ВалютаКлиента, Заказы.ВалютаПрайса, Заказы.ВалютаДоставки, Заказы.СтоимостьДоставкиЗаКГ, Заказы.КПрайса, 
  Заказы.КПоставщика, Заказы.НомерДетали2, Заказы.Клиент_для_расчета, Заказы.[№ЗаказаПоставщику], Заказы.ДатаЗаказаПоставщику, Заказы.analog, Заказы.[количество в ответе], Заказы.[общее количество в ответе], 
  Заказы.[№ОтветаПоставщика], Заказы.ДатаОтветаПоставщика, Заказы.reference, Заказы.only_this_counts, Заказы.user_koeff, Заказы.withoutSubst, Заказы.ГруппаСкидки, Заказы.history, 
  Заказы.ratesofExchange_Update_Id, getdate(),[user_id],user_nzakaza,user_cost,subclient_comment,cost_koeff_for_view,ККурса,КДобавочный 
  FROM Заказы
  WHERE Заказы.NГлавный = @NZakaza
  AND (([Заказы].[Кол-во]-([Заказы].[Кол-во пришедших и распечатанных]+[Заказы].[Кол-во пришедших и нераспечатанных]))>@КолвоВОтказ
   OR  (([Заказы].[Кол-во пришедших и распечатанных]+[Заказы].[Кол-во пришедших и нераспечатанных])>0 and ([Заказы].[Кол-во]-([Заказы].[Кол-во пришедших и распечатанных]+[Заказы].[Кол-во пришедших и нераспечатанных]))=@КолвоВОтказ)
      )
  AND Заказы.ТипЗаказа=1
  AND [Заказы].[Кол-во] = @kolvo
  SET @i = @@ROWCOUNT
--print '--1- OK'

  IF @@ERROR <> 0 
  BEGIN
    SET @er = 'ОШИБКА ОТКАЗА: 1'
    print @er
    ROLLBACK TRANSACTION @sProcName
    RETURN -1
--     GOTO er
  END
--print '--2-'
  UPDATE Заказы  WITH(ROWLOCK) SET 
  Заказы.[Кол-во] = 
  CASE WHEN [Кол-во]=@КолвоВОтказ AND (Заказы.[Кол-во пришедших и распечатанных]=0) AND (Заказы.[Кол-во пришедших и нераспечатанных]=0) THEN [Кол-во]
       ELSE Заказы.[Кол-во]-@КолвоВОтказ
  END,
  Заказы.ПримечаниеКлиенту = 
  LEFT(CASE WHEN CHARINDEX('[Нач. заказ', ISNULL([ПримечаниеКлиенту],''))=0 THEN '[Нач. заказ ' + CAST([Кол-во] as varchar) + ' шт] ' + ISNULL([ПримечаниеКлиенту],'')
  ELSE [ПримечаниеКлиенту] END, 200)
  ,типЗаказа =
  CASE WHEN [Кол-во]=@КолвоВОтказ AND (Заказы.[Кол-во пришедших и распечатанных]=0) AND (Заказы.[Кол-во пришедших и нераспечатанных]=0) THEN 2
       ELSE 1
  END
  ,ДатаОтказа =
  CASE WHEN [Кол-во]=@КолвоВОтказ AND (Заказы.[Кол-во пришедших и распечатанных]=0) AND (Заказы.[Кол-во пришедших и нераспечатанных]=0) THEN getdate()
       ELSE ДатаОтказа
  END
  ,ПричинаОтказа=
  CASE WHEN [Кол-во]=@КолвоВОтказ AND (Заказы.[Кол-во пришедших и распечатанных]=0) AND (Заказы.[Кол-во пришедших и нераспечатанных]=0) THEN @Prichina
       ELSE ПричинаОтказа
  END
  WHERE Заказы.NГлавный=@NZakaza AND Заказы.ТипЗаказа=1 AND [Заказы].[Кол-во] = @kolvo
  AND ([Заказы].[Кол-во]-([Заказы].[Кол-во пришедших и распечатанных]+[Заказы].[Кол-во пришедших и нераспечатанных]))>=@КолвоВОтказ

  SET @k = @@ROWCOUNT
--print '--2- OK'

  IF @k = 0 
  BEGIN
    SET @er = 'ОШИБКА ОТКАЗА: 2'
    print @er
    ROLLBACK TRANSACTION @sProcName
    RETURN -1
--     GOTO er
  END
  IF @TranCounter <  @@TRANCOUNT
  BEGIN
--    print 'Commit'
    COMMIT TRANSACTION @sProcName
--    print 'Commit OK'
  END
  SET @er = 'OK'
--    GOTO ex
END TRY
BEGIN CATCH
  DECLARE @ierror int
    , @smessage varchar(4000)
    , @ixstate int
    , @sProcName1 varchar(100)
    , @iErrorLine int
    , @TranCounter1 int;
  SET @TranCounter1 = @@TRANCOUNT
  SELECT @ierror = ISNULL(ERROR_NUMBER(),0)
    , @smessage = ISNULL(ERROR_MESSAGE(),'')
    , @ixstate = XACT_STATE()
    , @iErrorLine = ISNULL(ERROR_LINE(),0)
    , @sProcName1 = ISNULL(ERROR_PROCEDURE(), '');
--er:
  SET @er = 'ОШИБКА ОТКАЗА: 3'
  print @er +'.'+ CAST(@ixstate as varchar) + ',' + CAST(@TranCounter as varchar) + ',' +CAST(@TranCounter1 as varchar)
  IF @ixstate = -1
  BEGIN
   Print 'ROLLBACK -1'
   ROLLBACK;
   Print 'ROLLBACK -1 OK'
  END
  IF @ixstate = 1 AND @TranCounter1 = 0
  BEGIN
    Print 'ROLLBACK 1'
    ROLLBACK
    Print 'ROLLBACK 1 OK'
  END
  IF  @ixstate = 1 AND (@TranCounter < @TranCounter1)
  BEGIN
    ROLLBACK TRANSACTION @sProcName
    Print 'ROLLBACK OK'
  END   
  RETURN -1
END CATCH
RETURN 0
--ex: 
END;
