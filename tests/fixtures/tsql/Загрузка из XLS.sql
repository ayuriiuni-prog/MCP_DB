USE [GBD_SQL]
--DECLARE @sFile varchar(250) = 'D:\working\YuAlenichev\00\ZakazGALF_#00100_20170316_1600.xls'
--DECLARE @sFile varchar(250) = 'C:\Test\Import\Big_200.xls'
--DECLARE @sFile varchar(250) = 'C:\Test\Import\BigD_4991.xls'
--DECLARE @sFile varchar(250) = 'C:\Test\Import\Big_5000.xls'
--DECLARE @sFile varchar(250) = 'C:\Test\Import\0\Big1.xlsx'
--DECLARE @sFile varchar(250) = 'C:\work\Urry\NEXT.xlsx'
--DECLARE @sFile varchar(250) = 'C:\TEST\PRICE.xlsx'

--Zakazﬂﬂﬂ_ƒŒ–Œ¬— »…_#00964_20170202_1603.xls
DECLARE @sFile varchar(250) = 
--'C:\work\Urry\NEXT.xlsx'
--'D:\test\ZakazAR DISTRIBUTION_#01198_20181127_0900.xls'
--'D:\test\ZakazAVTOPAZL_#01900_20181127_1601.xls'
'D:\test\ZakazREANT-AUTO —–Œ◊_#02431_20181127_1502.xls'
--'D:\test\Zakaz¿¬“ŒƒŒÃ_#00063_20181127_1430.csv'

--DECLARE @sProp nvarchar(250)
--DECLARE @sCmdSel nvarchar(250)
--DECLARE @sCmd2 nvarchar(250)
--DECLARE @sCmd nvarchar(max)
--DECLARE @sCmdDS nvarchar(250)
DECLARE 
  @sCmd nvarchar(1000),
  @sTblName nvarchar(250),
  @sDropTblSQL nvarchar(250),
  @sTmpSQL nvarchar(250),
  @iColumns int,
  @sValue nvarchar(500),
  @sColname varchar(10),
  @iRow int

--DECLARE  @tTbl1 TABLE(ID  int)

SET @sTblName = '#TmpTblForXLS'-- + LTRIM(STR(@@SPID))
PRINT @sTblName
SET @sDropTblSQL = 'IF OBJECT_ID (''tempdb..' + @sTblName + ''') IS NOT NULL DROP TABLE ' + @sTblName

EXEC (@sDropTblSQL)


  CREATE TABLE #TmpTblForXLS	
    (
	  [ID] int IDENTITY(1,1) PRIMARY KEY
	  )
 
  EXEC dbo.usp_GetXSLColumns @sFile, @iColumns OUT

  EXEC dbo.usp_AlterTmpTableForXLS @sTblName, @iColumns, 0  

 
  SET @sCmd = [dbo].[ufn_MakeCmdStrForLoadXLStoTable](@sTblName, @iColumns, @sFile, 0)
--  PRINT @sCmd
  EXEC (@sCmd)

  SELECT TOP (100) * FROM #TmpTblForXLS

  SET @sColname = 'D6'
  SET @iRow = -1
  
  EXEC usp_GetFromTmpTblForXLSValue @sColname, @iRow, @sValue OUT
      
  PRINT @sValue

  EXEC (@sDropTblSQL)

--EXEC sp_describe_first_result_set @sCmd 

