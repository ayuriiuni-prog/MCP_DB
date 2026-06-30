USE [GBD_SQL]
GO
/*
DELETE dbo.BrakInDetails_t
  WHERE dbo.BrakInDetails_t.Act_Positions_uid IN
  (28,29)
*/
/*
TRUNCATE TABLE dbo.BrakInDetails_t
*/
INSERT 
--TOP (5)
INTO 
--[dbo].[BrakInDetails_t]
[dbo].[BrakInDetails]
           ([Act_Positions_uid]
           ,[Brak_Tipes_ID])
  OUTPUT INSERTED.[Act_Positions_uid]
    SELECT ap.[uid], ap.brak 
      FROM 
--      [dbo].[Act_Positions_t] ap
      [dbo].[Act_Positions] ap
      LEFT OUTER JOIN 
--      [dbo].[BrakInDetails_t] 
      [dbo].[BrakInDetails] 
      bd ON bd.Act_Positions_uid = ap.[uid]
        WHERE bd.Act_Positions_uid IS NULL;   

UPDATE 
--dbo.Act_Positions_t
dbo.Act_Positions
SET
   dbo.Act_Positions_t.brak = NULL
OUTPUT DELETED.[uid]
WHERE EXISTS
  (SELECT 1 FROM 
--  dbo.BrakInDetails_t 
  dbo.BrakInDetails 
  bid  WHERE bid.Act_Positions_uid = 
--  dbo.Act_Positions_t.[uid]
  dbo.Act_Positions.[uid]
  );

/*
--UPDATE dbo.Act_Positions_t
UPDATE dbo.Act_Positions
SET
--   dbo.Act_Positions_t.brak = tb.brak
   dbo.Act_Positions.brak = tb.brak
OUTPUT DELETED.[uid]
FROM __tmp_brak tb
  INNER JOIN 
--  dbo.Act_Positions_t 
  dbo.Act_Positions 
  ap ON ap.[uid] = tb.[uid]
*/
/*
DROP TABLE __tmp_brak;
SELECT ap.uid, ap.brak
  INTO __tmp_brak
--FROM dbo.Act_Positions_t ap;
FROM dbo.Act_Positions ap;
*/
GO

