# T-SQL fixtures for parser tests (GBD_SQL)

Place procedure / function / trigger definitions here as `.sql` files.

**Folder:** `tests/fixtures/tsql/`

## File encoding

Scripts from SSMS are often saved as **UTF-16 LE** (with BOM). Legacy files may be **Windows-1251 (cp1251)**.

The project auto-detects: UTF-16 → UTF-8 → cp1251. **File names may contain Cyrillic** — this is supported.

## Naming

| Object type | Recommended prefix | Example |
|-------------|-------------------|---------|
| Stored procedure | `usp_` | `usp_МояПроцедура.sql` |
| User function | `ufn_` | `ufn_xlsColName.sql` |
| Trigger | `trg_` | `trg_Возвраты_log.sql` |
| Helper / batch script | any name | `Загрузка из XLS.sql` |

All `*.sql` files in this folder are checked for readable encoding; `usp_`/`ufn_`/`trg_` files are also checked as modules.

## Run tests

```powershell
pytest tests/test_tsql_fixtures.py -v
```
