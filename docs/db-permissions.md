# Права пользователя БД для MCP-сервера

MCP-сервер подключается к корпоративным базам под учётной записью, указанной в `sources[].username` / `password`. Ниже — минимальные и рекомендуемые права для **индексации метаданных** и для **выполнения запросов** (`execute_query`).

По умолчанию `query_execution.enabled: false` — live-запросы отключены. Включайте только при необходимости и обязательно задайте `server.api_key`.

---

## Microsoft SQL Server

### Индексация метаданных (`refresh`)

| Право | Зачем |
|-------|--------|
| `CONNECT` к целевой базе | Подключение ODBC |
| `VIEW DEFINITION` на базу | Тексты процедур, функций, триггеров (`sys.sql_modules`) |
| Чтение каталога | `sys.objects`, `sys.schemas`, `sys.columns`, `sys.types`, `sys.indexes`, `sys.foreign_keys` (доступно роли `public` для большинства представлений) |

**Рекомендуемая роль для индексации:**

```sql
USE [GBD_SQL];
CREATE USER [mcp_metadata] FOR LOGIN [mcp_metadata];
ALTER ROLE db_datareader ADD MEMBER [mcp_metadata];
GRANT VIEW DEFINITION TO [mcp_metadata];
```

`db_datareader` даёт `SELECT` на все пользовательские таблицы и представления (для колонок и FK). `VIEW DEFINITION` — тексты модулей.

Достаточно **только индексации без чтения данных таблиц**: можно выдать `VIEW DEFINITION` + явные `SELECT` на `sys.*` (обычно хватает членства в `public`), но для колонок таблиц проще `db_datareader`.

### Выполнение запросов (`execute_query`, `read_only: true`)

| Право | Зачем |
|-------|--------|
| Всё из блока индексации | Подключение к той же базе |
| `SELECT` на нужные схемы/таблицы | Чтение результата запроса |

**Рекомендация:** отдельный login только для чтения:

```sql
USE [GBD_SQL];
CREATE USER [mcp_readonly] FOR LOGIN [mcp_readonly];
ALTER ROLE db_datareader ADD MEMBER [mcp_readonly];
-- при необходимости ограничить схему:
-- DENY SELECT ON SCHEMA::dbo TO [mcp_readonly];
-- GRANT SELECT ON SCHEMA::warehouse TO [mcp_readonly];
```

Не выдавайте: `db_datawriter`, `db_ddladmin`, `db_owner`, `CONTROL SERVER`, право на `EXECUTE` процедур (если не нужно намеренно).

### Если `read_only: false` (не рекомендуется на проде)

Потребуются явные `INSERT` / `UPDATE` / `DELETE` на целевых объектах. DDL (`CREATE`, `ALTER`, `DROP`) сервер **всё равно блокирует** на уровне валидации.

---

## PostgreSQL

### Индексация метаданных (`refresh`)

| Право | Зачем |
|-------|--------|
| `CONNECT` на базу | Подключение `psycopg` |
| `USAGE` на схемы с объектами | Доступ к `pg_class`, объектам в `warehouse`, `public` и т.д. |
| `SELECT` на пользовательские таблицы | Колонки (`pg_attribute` + таблицы) |
| Чтение `pg_proc` / `pg_get_functiondef` | Тела функций и процедур |

**Рекомендуемый пользователь:**

```sql
CREATE USER mcp_metadata WITH PASSWORD '...';
GRANT CONNECT ON DATABASE site TO mcp_metadata;

GRANT USAGE ON SCHEMA public, warehouse, templates TO mcp_metadata;
GRANT SELECT ON ALL TABLES IN SCHEMA public, warehouse, templates TO mcp_metadata;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public, warehouse, templates TO mcp_metadata;
ALTER DEFAULT PRIVILEGES IN SCHEMA public, warehouse, templates
  GRANT SELECT ON TABLES TO mcp_metadata;

-- определения функций: владелец видит всё; иначе нужны права на функции:
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public, warehouse, templates TO mcp_metadata;
```

Для **только метаданных** без чтения строк таблиц: `USAGE` на схемы + `SELECT` на системные каталоги обычно достаточно для списка объектов; для колонок нужен `SELECT` на таблицы или роль с доступом к `information_schema` / `pg_catalog` (у всех ролей есть чтение большинства каталогов). Тексты функций через `pg_get_functiondef` доступны суперпользователю, владельцу функции или при `EXECUTE` + политике организации.

Практичный вариант на dev: роль **`pg_read_all_data`** (PG 14+) + `CONNECT`:

```sql
GRANT pg_read_all_data TO mcp_metadata;
GRANT CONNECT ON DATABASE site TO mcp_metadata;
```

### Выполнение запросов (`execute_query`, `read_only: true`)

| Право | Зачем |
|-------|--------|
| `CONNECT` на базу | Подключение |
| `USAGE` на схемы | Обращение к объектам в `FROM` |
| `SELECT` на таблицы/представления | Результат `SELECT` |

```sql
CREATE USER mcp_readonly WITH PASSWORD '...';
GRANT CONNECT ON DATABASE site TO mcp_readonly;
GRANT USAGE ON SCHEMA warehouse TO mcp_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA warehouse TO mcp_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA warehouse GRANT SELECT ON TABLES TO mcp_readonly;
```

Либо одна роль **`pg_read_all_data`** (только чтение всех таблиц в кластере на этой БД).

Не выдавайте: `CREATE`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `SUPERUSER`, `BYPASSRLS` (если не требуется обход RLS).

### Row Level Security (RLS)

Если на таблицах включён RLS, пользователь видит только строки по политикам. Для полного обзора метаданных иногда нужен владелец таблицы или `BYPASSRLS` — согласуйте с администратором БД.

---

## Сводка

| Задача | MS SQL | PostgreSQL |
|--------|--------|------------|
| Только индексация | `db_datareader` + `VIEW DEFINITION` | `CONNECT`, `USAGE` на схемы, `SELECT` на таблицы (или `pg_read_all_data`) |
| Индексация + `execute_query` (read-only) | `db_datareader` (или `SELECT` на нужные схемы) | `CONNECT`, `USAGE`, `SELECT` на нужные схемы |
| Запись данных | Не включать `read_only: false` без отдельного согласования | Явные `INSERT`/`UPDATE`/`DELETE` на объекты |

**Безопасность:**

1. Отдельные учётные записи на чтение; не использовать `sa` / `postgres` superuser.
2. `query_execution.enabled: true` только вместе с `server.api_key`.
3. Ограничить `max_rows` и `timeout_sec` в `config.yaml`.
4. На проде держать `read_only: true`.
