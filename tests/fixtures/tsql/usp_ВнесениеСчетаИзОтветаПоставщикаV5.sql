USE [GBD_SQL]
GO
/****** Object:  StoredProcedure [dbo].[usp_ВнесениеСчетаИзОтветаПоставщикаV5]    Script Date: 26.04.2021 13:26:12 ******/
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO

/*
declare @errr as varchar(255)
set @errr=''
exec [dbo].[usp_ВнесениеСчетаИзОтветаПоставщикаV4] @errr output
select @errr

*/
/*
2018.12.18 YA - сделан цикл по переменной
2019.02.28 YA - обрезал до 29 НомерОтветаПоставщика
2020.03.18 YA - вместо простановки отказов добавление в очередь отказов
2020.04.20 YA - измененоколичество попыток добавленияв очередь 10000 и время ожидания 1с
2020.04.22 YA - добавлены в отказы с количеством в ответе  = 0 и тольлно этим количеством
2020.08.26 YA - добавлена простановка полных отказов
2021.04.26 YA - добавлен вызов процедуры создания этикеток
*/
--CREATE PROCEDURE [dbo].[usp_ВнесениеСчетаИзОтветаПоставщикаV5]
ALTER PROCEDURE [dbo].[usp_ВнесениеСчетаИзОтветаПоставщикаV5]
@result varchar(255) OUTPUT
AS
BEGIN
DECLARE 
  @ER int,
  @v_err nvarchar(255) = '',
  @err_usp varchar(1000),
  @iTopRec int = 10,
  @iNumRec int,
  @iTryCount int,
  @iTryCount1 int,
  @iMaxTryCount int = 10000,
  @i int,
  @iAllRec int,
  @iOk0 int,
  @iOk1 int,
  @iTranCount int,
  @iWaitTime varchar(10) = '00:00:01',
  @sProcName varchar(50) = 'usp_ВнесениеСчетаИзОтветаПоставщикаV5';
DECLARE
  @tTmp TABLE (otv_uid int)
DECLARE cur_votkaz CURSOR    
          FOR 
	          SELECT [NГлавный],[кол-во], [КолвоВОтказ], [only_this_counts]
	            FROM [tmp_ОтветПоставщика_для_отказов]

 SET @result=''
--print '1' --------------удаляем из таблицы с ответами строки по которым нет такого NГлавный (уже в отказе)

delete from tmp_ОтветПоставщика
where reference in (
select o.reference from tmp_ОтветПоставщика o
LEFT JOIN заказы z with(nolock) ON z.NГлавный = o.reference and z.ТипЗаказа =1
where z.NГлавный is null 
 )
 or tmp_ОтветПоставщика.[кол-во в ответе] is null
 or tmp_ОтветПоставщика.[цена в ответе] is null

--print '2' ------------- удаляем из таблицы с ответами дублированные строки и оставляем только первую подгруженную
--запрос удаляет только 1 строку по каждому номеру, надо переписать на exists uid>uid
SET @ER = 0
delete from tmp_ОтветПоставщика
where uid in 
(
 	SELECT MAX(t.[uid])
	FROM GBD_SQL.dbo.tmp_ОтветПоставщика t INNER JOIN GBD_SQL.dbo.заказы z with(nolock) ON z.[NГлавный] = t.[reference]
	GROUP BY z.[NГлавный]
	HAVING COUNT(*)>1
);

SELECT @iAllRec = COUNT(*) 
  FROM GBD_SQl.dbo.tmp_ОтветПоставщика t
    WHERE t.isProcessed = 0
 
INSERT INTO @tTmp
(
    otv_uid
)
  SELECT TOP (10) t.[uid] FROM GBD_SQl.dbo.tmp_ОтветПоставщика t
    WHERE t.isProcessed = 0
    ORDER BY t.[uid]

SET @iNumRec = @@ROWCOUNT    
SET @i = ((@iAllRec / 10)+2) *2

WHILE (@i > 0) AND (@iNumRec > 0)
BEGIN 
  SET @iTryCount = @iMaxTryCount
  SET @iOk0 = 0
  SET @iOk1 = 1
  WHILE @iTryCount > 0
  BEGIN
    SET @iTranCount = @@TRANCOUNT
    BEGIN TRANSACTION @sProcName
    BEGIN TRY
--2018.11.21 YA    BEGIN TRAN OutOfProc 

--      print '3' ------------- 

      ------------было перенесено из access когда не было транзакций
      --попробуем закомментировать
      /*
      UPDATE Заказы
      SET Заказы.[количество в ответе] = -1
      from Заказы 
        INNER JOIN tmp_ОтветПоставщика 
    
          ON Заказы.[NГлавный] = tmp_ОтветПоставщика.reference
      WHERE ТипЗаказа = 1

      SELECT @ER = @@ERROR
      IF @ER<>0
       BEGIN
         SET @v_err ='Ошибка 1'
         GOTO FATALERROR
       END
      */
      /*
      print '4' ------------- запрос не нужен, так как мы отсекаем по цене=0 на момент подгрузки ответа

      Update заказы
      SET заказы.[количество в ответе] = tmp_ОтветПоставщика.[кол-во в ответе],  --+
          заказы.[Общее количество в ответе] = tmp_ОтветПоставщика.[кол-во в ответе], --+
          заказы.ДатаОтветаПоставщика = tmp_ОтветПоставщика.ДатаОтветаПоставщика, --+
          заказы.[№ОтветаПоставщика] = tmp_ОтветПоставщика.НомерОтветаПоставщика, --+
          заказы.ДатаПланируемогоПрихода = (Case when(tmp_ОтветПоставщика.[кол-во в ответе] > 0) then tmp_ОтветПоставщика.ДатаОжидаемогоПрихода else Null end)
          FROM заказы INNER JOIN tmp_ОтветПоставщика ON tmp_ОтветПоставщика.reference = Заказы.[NГлавный]
          WHERE ТипЗаказа = 1
          AND Not (tmp_ОтветПоставщика.[кол-во в ответе] Is Null)
          And Not tmp_ОтветПоставщика.[цена в ответе] Is Null
          And tmp_ОтветПоставщика.[цена в ответе] = 0

      SELECT @ER = @@ERROR
      IF @ER<>0
       BEGIN
         SET @v_err ='Ошибка 2'
         GOTO FATALERROR
       END
       */
      --EXEC usp_ВнесениеСчетаИзОтветаПоставщика
--      print '5' ------------- проставляем всю информацию по заказам из ответа для позиций по которым не внесен счет или внесен не на всё количество
      UPDATE Заказы
       SET 
        [Кол-во в счетах нераспечатанных] = CASE WHEN t.[цена в ответе] <> 0 
          THEN [Кол-во в счетах нераспечатанных] + t.[кол-во в ответе]
          ELSE [Кол-во в счетах нераспечатанных]
        END, 
        СчетНераспечатанный = CASE WHEN t.[цена в ответе] <> 0 
          THEN [СчетНераспечатанный] + t.[цена в ответе]
          ELSE СчетНераспечатанный
        END, 
        [количество в ответе] = t.[кол-во в ответе], --*
        [Общее количество в ответе] = t.[кол-во в ответе], --*
        [ДатаОтветаПоставщика] = t.[ДатаОтветаПоставщика], --*
        [№ОтветаПоставщика] = SUBSTRING(t.НомерОтветаПоставщика,1,19), --*
        [ДатаПланируемогоПрихода] = CASE WHEN t.[цена в ответе] <> 0 
          THEN t.[ДатаОжидаемогоПрихода]
          ELSE [ДатаПланируемогоПрихода]
        END,  --*
        [ДатаПоследнегоВнесенияСчета] = CASE WHEN t.[цена в ответе] <> 0 
          THEN  getdate()
          ELSE [ДатаПоследнегоВнесенияСчета]
        END
        ,[типЗаказа] =
          CASE WHEN ((t.[кол-во в ответе] = 0) OR ((z.[Кол-во] <> t.[кол-во в ответе]) AND [only_this_counts] = 1))
                  AND (([Кол-во пришедших и распечатанных] + [Кол-во пришедших и нераспечатанных])=0) 
               THEN 2
               ELSE 1
          END
        , [ПримечаниеКлиенту] = 
          CASE WHEN ((t.[кол-во в ответе] = 0) OR ((z.[Кол-во] <> t.[кол-во в ответе]) AND [only_this_counts] = 1))
                  AND (([Кол-во пришедших и распечатанных] + [Кол-во пришедших и нераспечатанных])=0) 
            THEN  LEFT(
                  CASE WHEN CHARINDEX('[Нач. заказ', ISNULL(z.[ПримечаниеКлиенту],''))=0 
                    THEN '[Нач. заказ ' + CAST(z.[Кол-во] as varchar) + ' шт] ' + ISNULL(z.[ПримечаниеКлиенту],'')
                    ELSE z.[ПримечаниеКлиенту] 
                  END
                  , 200)
             ELSE z.[ПримечаниеКлиенту] 
          END
        ,[ДатаОтказа] =
          CASE WHEN ((t.[кол-во в ответе] = 0) OR ((z.[Кол-во] <> t.[кол-во в ответе]) AND [only_this_counts] = 1))
                  AND (([Кол-во пришедших и распечатанных] + [Кол-во пришедших и нераспечатанных])=0) 
            THEN getdate()
            ELSE ДатаОтказа
          END
        ,[ПричинаОтказа] =
          CASE WHEN ((t.[кол-во в ответе] = 0) OR ((z.[Кол-во] <> t.[кол-во в ответе]) AND ([only_this_counts] = 1)))
                  AND (([Кол-во пришедших и распечатанных] + [Кол-во пришедших и нераспечатанных])=0) 
            THEN 'Отказ поставщика.' + 
              CASE WHEN (z.[Кол-во] <> t.[кол-во в ответе]) AND ([only_this_counts] = 1)
                THEN ' Только это количество.'
                ELSE ''
              END
            ELSE [ПричинаОтказа]
          END
      FROM [Заказы] z
        INNER JOIN tmp_ОтветПоставщика t  ON t.reference = z.[NГлавный]
        INNER JOIN @tTmp tt ON t.[uid] = tt.otv_uid
      WHERE 
        z.ТипЗаказа = 1
        AND (
        (t.[цена в ответе] >0
        and t.[кол-во в ответе] >0
        and (z.[кол-во] - (z.[Кол-во в счетах распечатанных] + z.[Кол-во в счетах нераспечатанных]) >0))
        OR
        (t.[кол-во в ответе] IS NOT Null
          And t.[цена в ответе] IS NOT Null
          And t.[цена в ответе] = 0)
        )
/*    --2018.11.21 YA
      SELECT @ER = @@ERROR
      IF @ER<>0
       BEGIN
         SET @v_err ='Ошибка 3'
         GOTO FATALERROR
       END
*/
      /*
      print '6' ------------- заглушка, скорее всего вызываем для отработки тригера на таблице Заказы по вносимым ответам,
      -- для простановки статусов по позициям в заказе для которых не было ответа на основании вносимого счета по № заказа поставщику
      -- попробую закомментировать, посмотрим ка кбез неё

      update GBD_SQL.dbo.заказы
      set ДатаПланируемогоПрихода=ДатаПланируемогоПрихода
      where NГлавный in (select tmp_ОтветПоставщика.reference from tmp_ОтветПоставщика)

      SELECT @ER = @@ERROR
      IF @ER<>0
       BEGIN
         SET @v_err ='Ошибка 5'
         GOTO FATALERROR
       END
      */
        DECLARE @RC int
          DECLARE @nglavn int
          DECLARE @КолвоВОтказ int
          DECLARE @only_this_counts int
          DECLARE @kolvo int
          DECLARE @v_err_usp varchar(255)
      SET @RC=0
          TRUNCATE TABLE tmp_ОтветПоставщика_для_отказов
--      print '7' ------------- 

      INSERT INTO tmp_ОтветПоставщика_для_отказов
	      SELECT z.[NГлавный],
		         z.[кол-во],
		        (z.[кол-во]-t.[кол-во в ответе]) as КолвоВОтказ,
		         z.only_this_counts
	      FROM GBD_SQl.dbo.tmp_ОтветПоставщика t 
          INNER JOIN GBD_SQL.dbo.заказы z with(nolock)
            ON z.[NГлавный] = t.[reference]
          INNER JOIN @tTmp tt ON t.[uid] = tt.otv_uid     --2018.11.21 YA
	      WHERE --[количество в ответе] > -1 and 
          z.ТипЗаказа = 1 AND
          (
			    (t.[кол-во в ответе] >= 0 
          AND z.only_this_counts = 0 
          AND (z.[кол-во]-t.[кол-во в ответе]) > 0)
          OR                                              --2020.04.22 YA
          (t.[кол-во в ответе] = 0                        --2020.04.22 YA
           AND z.only_this_counts = 1 )                   --2020.04.22 YA
          )
	        AND z.[NГлавный] NOT IN
	        (	SELECT z.[NГлавный]
		          FROM GBD_SQl.dbo.tmp_ОтветПоставщика t INNER JOIN GBD_SQL.dbo.заказы z with(nolock) ON z.[NГлавный] = t.[reference]
		          WHERE --[количество в ответе] > -1 and
		            (z.[кол-во]-t.[кол-во в ответе]) > 0
		            AND (z.[Кол-во пришедших и нераспечатанных] + z.[Кол-во пришедших и распечатанных]) > 0
		            AND z.[кол-во]-(z.[Кол-во пришедших и нераспечатанных]+z.[Кол-во пришедших и распечатанных]) 
                    < (z.[кол-во]-t.[кол-во в ответе])
	        )
--      print 'Курсор cur_votkaz'
      IF @@ROWCOUNT > 0
      BEGIN

        --BEGIN TRAN
 
        OPEN cur_votkaz

        FETCH NEXT FROM cur_votkaz
          INTO @nglavn, @kolvo, @КолвоВОтказ, @only_this_counts
        WHILE ((@@FETCH_STATUS = 0) AND (@RC = 0))
        BEGIN
		      SET @RC = 0 
		      SET @v_err_usp=''
		      SET @iTryCount1 = @iMaxTryCount       --2018.11.21 YA
          SET @iOk1 = 0
          WHILE @iTryCount1 > 0                 --2018.11.21 YA
          BEGIN
--    	      exec usp_votkaz_v2 @nglavn, @КолвоВОтказ,'Отказ поставщика',@kolvo,@only_this_counts,@v_err_usp OUTPUT  ---2020.03.18 YA
            -- 2020.03.18 YA
            INSERT INTO [dbo].[orderdrop]
              (
                   [UserName]
        --           ,[Manager]
                   ,[NГлавный]
                   ,[OtkazQuantity]
                   ,[ZakazQauntity]
                   ,[only_this_count]
                   ,[OtkazReasonTypesID]
        --           ,[OtkazQueue_Status]                 '!!!!!!!!!!!!!!!!!!!
        --           ,[Status_Comment]                 '!!!!!!!!!!!!!!!!!!!
                   )
             VALUES
                   (
                   'Ответы'
        --           , ' & Me.[Mansger] & '
                   , @nglavn
                   , @КолвоВОтказ
                   , @kolvo
                   , @only_this_counts
                   , 3
        --           , 2                              '!!!!!!!!!!!!!!!!!!!!!
        --           , 'Test'                         '!!!!!!!!!!!!!!!!!!!!!
                   );
            SET @v_err_usp = 'OK'
            -- ^ 2020.03.18 YA

		        IF @v_err_usp <> 'OK' 
		        BEGIN
			        SET @v_err = @v_err_usp 
			        SET @ER = 5
			        SET @iTryCount1 -= 1            --2018.11.21 YA
              WAITFOR DELAY @iWaitTime;       --2018.11.21 YA
			        print @nglavn
			        print @v_err_usp
--2018.11.21 YA			          CLOSE cur_votkaz
--2018.11.21 YA			          DEALLOCATE cur_votkaz
			
--2018.11.21 YA			          GOTO FATALERROR
		        END
            ELSE
            BEGIN
              SET @iTryCount1 = 0             --2018.11.21 YA
              SET @iOk1 = 1                   --2018.11.22 YA
              SET @ER = 0                     --2018.11.22 YA
            END
          END --WHILE
          IF  @iOk1 = 0     --отказ не внесён - всё прерываем
          BEGIN
            PRINT 'Ошибка при отказах.'
            BREAK;
          END
          IF @RC = 0
          BEGIN 
            FETCH NEXT FROM cur_votkaz
              INTO  @nglavn, @kolvo, @КолвоВОтказ, @only_this_counts
          END
        END --WHILE
    
    --FATALERROR2:
        BEGIN TRY
          CLOSE cur_votkaz
        END TRY
        BEGIN CATCH
        END CATCH
--        DEALLOCATE cur_votkaz
      END
-- создание этикеток
-- 2021-04-26 YA
      IF @iOk1 = 1
      BEGIN
        DECLARE tmpCur CURSOR FAST_FORWARD FOR
          SELECT t.reference FROM [GBD_SQL].dbo.[tmp_ОтветПоставщика] t 
             INNER JOIN @tTmp tt ON t.[uid] = tt.otv_uid
        DECLARE 
          @iNGL int

        OPEN tmpCur
        FETCH NEXT FROM tmpCur INTO @iNGL
        WHILE @@FETCH_STATUS=0
        BEGIN
          EXEC [GBD_SQL].[dbo].[USP_create_labels_codes] @err_usp output, @iNGL
          IF @err_usp <> 'OK'
          BEGIN
            IF @v_err = ''
              SET @v_err ='Ошибка 7. Не созданы этикетки'
            ELSE
              SET @v_err = @v_err + ' Ошибка 7. Не созданы этикетки'
            PRINT 'Не созданы этикетки, прерываем.'
            SET @iOk1 = 0 
            BREAK
          END
          FETCH NEXT FROM tmpCur INTO @iNGL
        END 

        CLOSE tmpCur
        DEALLOCATE tmpCur
      END

      IF @iOk1 = 1
      BEGIN
        IF @iTranCount <  @@TRANCOUNT
          COMMIT TRANSACTION @sProcName     --2018.11.21 YA
        SET @iTryCount = 0
        SET @iOk0 = 1
        SET @ER = 0
      END
      ELSE
      BEGIN
        PRINT 'Откат основного цикла.'
        IF @iTranCount <  @@TRANCOUNT
          ROLLBACK TRANSACTION @sProcName
      END
--      print 44
    END TRY
    BEGIN CATCH                           --2018.11.21 YA
      PRINT 'Прерывание основоноо цикла ' + LTRIM(STR(@iTryCount))
      DECLARE @s_err varchar(1000)
      SET @s_err = 'Error: '+ CAST(ERROR_NUMBER() AS varchar)+'. Proc: '
      +ISNULL(ERROR_PROCEDURE(),'')
      + 'Line: ' + CAST(ISNULL(ERROR_LINE(),0) AS varchar)
      +'.'+ISNULL(ERROR_MESSAGE(),'')
      print @s_err   
      IF @v_err = ''
        SET @v_err = @s_err
      ELSE
        SET @v_err = @v_err + '. ' + @s_err
      IF @iTranCount < @@TRANCOUNT
        ROLLBACK TRANSACTION @sProcName
      SET @iTryCount -= 1; 
      BEGIN TRY
        CLOSE cur_votkaz
      END TRY
      BEGIN CATCH
      END CATCH
      WAITFOR DELAY @iWaitTime;
    END CATCH;
    IF @iOk1 = 0        --отказ не внесён - всё прерываем
    BEGIN
     PRINT 'отказ не внесён - всё прерываем'
     SET @ER = 4
     BREAK;
    END
  END; --WHILE
  
  IF @iOk0 = 0 
  BEGIN
    IF @v_err = ''
      SET @v_err ='Ошибка 6'
    ELSE
      SET @v_err = @v_err + ' Ошибка 6'
    PRINT 'Не записались ответы, прерываем.'
    BREAK;
  END

--  DELETE FROM tmp_ОтветПоставщика 
  UPDATE tmp_ОтветПоставщика
    SET tmp_ОтветПоставщика.isProcessed = 1
    FROM tmp_ОтветПоставщика o
--    INNER JOIN [dbo].[Заказы] z WITH(NOLOCK) ON z.[NГлавный] = o.[reference] 
--      AND (z.[ДатаОтветаПоставщика] IS NOT NULL) AND (z.[№ОтветаПоставщика] IS NOT NULL)
    WHERE o.[uid] IN (SELECT otv_uid FROM @tTmp)     --2018.11.21 YA

  DELETE FROM @tTmp                                 --2018.11.21 YA

  INSERT INTO @tTmp                                   --2018.11.21 YA
  (
      otv_uid
  )
    SELECT TOP (10) t.[uid] FROM GBD_SQl.dbo.tmp_ОтветПоставщика t
      WHERE t.isProcessed = 0
      ORDER BY t.[uid]

  SET @iNumRec = @@ROWCOUNT    
  SET @i -= 1

END --WHILE

--EXEC dbo.usp_УдалениеИзTMPОтветыОтПоставщика -- УДАЛЯЕМ ТОЛЬКО ЕСЛИ ОТКАЗЫ ПРОШЛИ (должны остаться только z.[кол-во]=t.[кол-во в ответе])
--select * from tmp_ОтветПоставщика

DELETE FROM tmp_ОтветПоставщика 
WHERE exists (select * from заказы with(nolock) where  --[количество в ответе] > -1 and 
														Заказы.[NГлавный] = tmp_ОтветПоставщика.reference)
    --and  not ( tmp_ОтветПоставщика.[кол-во в ответе] is null)
	AND reference NOT IN -----Если отказ не прошел и если был приход на склад не удаляем эту позицию
	(	SELECT z.[NГлавный]
		FROM GBD_SQl.dbo.tmp_ОтветПоставщика t WITH(NOLOCK) INNER JOIN GBD_SQL.dbo.заказы z WITH(NOLOCK) ON z.[NГлавный] = t.[reference]
		WHERE --[количество в ответе] > -1 and
		(z.[кол-во]-t.[кол-во в ответе])>0
		and (z.[Кол-во пришедших и нераспечатанных]+z.[Кол-во пришедших и распечатанных])>0
		and z.[кол-во]-(z.[Кол-во пришедших и нераспечатанных]+z.[Кол-во пришедших и распечатанных])<(z.[кол-во]-t.[кол-во в ответе])
	)
  AND tmp_ОтветПоставщика.isProcessed = 1

------------
/*--2018.11.22 YA
SELECT @ER = @@ERROR
IF @ER<>0
 BEGIN
   SET @v_err ='Ошибка 4'
   GOTO FATALERROR
 END
*/
  IF @iOk0 = 1 
  BEGIN
    PRINT 'usp_CheckReplyLoad'
    EXEC [dbo].[usp_CheckReplyLoad] @err_usp OUTPUT
    IF @err_usp <> 'OK'
     BEGIN
       SET @v_err ='Ошибка 5'
       GOTO FATALERROR
     END
  END
FATALERROR:
DEALLOCATE cur_votkaz

IF @ER<>0
 BEGIN
--   ROLLBACK TRANSACTION OutOfProc
	SET @result=@v_err
 END
 ELSE
 BEGIN
--   COMMIT TRANSACTION OutOfProc
	SET @result='OK'
 END

SELECT @result
END

