# Техническое задание: MCP-сервер метаданных корпоративных БД

**Проект:** `mcp_db`  
**Версия ТЗ:** 1.1  
**Дата:** 2026-06-22  
**Python:** 3.11  
**Платформы:** Windows (нативно), Linux Ubuntu (Docker)

---

## 1. Назначение и цели

### 1.1. Назначение

Разработать MCP-сервер (Model Context Protocol) для IDE Cursor, который предоставляет AI-агенту структурированную информацию о корпоративных базах данных в локальной сети:

- схема таблиц (колонки, типы, PK, явные FK);
- **неявные связи** между таблицами, извлечённые из `JOIN` и `WHERE` в SQL-коде объектов БД;
- **зависимости** объектов: какие процедуры/функции/триггеры/view используют таблицы и друг друга;
- для таблиц — **тип действия** (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `TRUNCATE` и т.д.);
- учёт **множественного использования** одного объекта внутри одного потребителя (процедура, функция, триггер, view);
- связи между таблицами **разных баз данных и схем**;
- экспорт графа связей в **PlantUML** с настраиваемой глубиной обхода.

### 1.2. Ключевая особенность предметной области

Корпоративные БД построены **практически без внешних ключей**. Логика целостности и связей реализована в:

- хранимых процедурах;
- пользовательских функциях;
- триггерах;
- представлениях (VIEW).

Поэтому основной источник информации о связях — **статический анализ SQL-текста** определений объектов, дополненный системными каталогами (явные FK, где они есть).

### 1.3. Принятые решения по уточняющим вопросам

| Вопрос | Решение |
|--------|---------|
| Анализировать VIEW? | **Да** — наравне с процедурами, функциями и триггерами |
| Режим ответа MCP | **Кэш метаданных** (основной) + **опциональный live-запрос** к источнику для деталей объекта (см. §5.5) |
| Модель развёртывания | **Центральный сетевой сервер** в LAN; несколько клиентов (Cursor, другие агенты) подключаются **параллельно** по HTTP |

Рекомендация по режиму запросов: MCP-инструменты по умолчанию читают **локальную БД метаданных** (быстро, предсказуемо, не нагружает production). Live-доступ включается флагом `live=true` только для `describe_object` — получение актуального определения и списка колонок без полного re-index.

**Модель развёртывания:** один экземпляр `mcp_db` на выделенной машине в локальной сети (Windows или Linux/Docker). К нему подключаются несколько рабочих станций с Cursor и другие MCP-совместимые агенты. Транспорт — **HTTP** (Streamable HTTP, с fallback на SSE), а не stdio.

---

## 2. Область применения и ограничения

### 2.1. Поддерживаемые СУБД-источники

| СУБД | Версии | Драйвер |
|------|--------|---------|
| Microsoft SQL Server | 2008 R2, 2016 | `pyodbc` |
| PostgreSQL | 9.x, 14.x | `psycopg` (v3, пакет `psycopg[binary]`) |

Источники физически на **разных серверах**; список задаётся в конфигурации.

### 2.2. БД хранения метаданных (metadata store)

| СУБД | Роль |
|------|------|
| **SQLite** | Локальная разработка, одиночный инстанс |
| **PostgreSQL** | **Рекомендуется для сетевого сервера** (параллельные чтения + refresh) |
| **MS SQL Server** | Опционально (интеграция в корпоративную инфраструктуру) |

При сетевом развёртывании с несколькими клиентами **не рекомендуется SQLite** как metadata store: ограничения на конкурентную запись во время `refresh`. Для production-LAN — PostgreSQL или MS SQL.

Абстракция доступа к metadata store через единый слой репозитория; SQL-схема совместима между диалектами (с адаптерами типов).

### 2.3. Ограничения (явно задокументировать)

- **Динамический SQL** (`EXEC`, `sp_executesql`, конкатенация строк): извлекается только при статически разбираемых строковых литералах; остальное помечается `unresolved` с предупреждением в логе.
- **Зашифрованные объекты** (SQL Server `WITH ENCRYPTION`): определение недоступно — объект индексируется без тела.
- **Точность связей из WHERE**: эвристика для равенств вида `a.col = b.col`; сложные выражения сохраняются как текст условия без разбора колонок.
- **Парсинг T-SQL / PLpgSQL**: не 100% покрытие диалектных конструкций; неразобранные фрагменты логируются, индексация продолжается.

---

## 3. Функциональные требования

### 3.1. Индексация (команда `refresh`)

CLI-команда:

```bash
python -m mcp_db refresh [--source NAME] [--full] [--verbose]
```

| Параметр | Описание |
|----------|----------|
| `--source` | Обновить только указанный источник из конфига |
| `--full` | Полная переиндексация (очистка + загрузка); без флага — инкрементальная по хешу определения |
| `--verbose` | Подробный лог |

**Этапы индексации для каждого источника:**

1. Подключение к источнику.
2. Извлечение каталога: сервер, БД, схемы, таблицы, view, процедуры, функции, триггеры.
3. Извлечение колонок, PK, явных FK, индексов (базовый уровень).
4. Извлечение текста определений (`sys.sql_modules` / `pg_get_viewdef` / `pg_get_functiondef` и аналоги).
5. **SQL-анализ** каждого определения:
   - ссылки на таблицы/view с типом действия и порядковым номером вхождения;
   - вызовы процедур/функций с порядковым номером;
   - связи JOIN (тип, таблицы, условие ON);
   - связи из WHERE (таблицы, текст условия, эвристика колонок).
6. Нормализация имён (`database.schema.object`, учёт алиасов, default schema).
7. Сохранение в metadata store; фиксация `indexed_at`, `definition_hash`, `parse_errors`.

**Периодичность:** по расписанию (cron / Task Scheduler) или вручную; MCP-инструмент `refresh_metadata` дублирует CLI (опционально, см. §5).

### 3.2. Хранимые сущности метаданных

```mermaid
erDiagram
    source_server ||--o{ source_database : contains
    source_database ||--o{ db_object : contains
    db_object ||--o{ column_def : has
    db_object ||--o{ foreign_key : declares
    db_object ||--o{ object_usage : consumes
    db_object ||--o{ object_usage : "target of"
    db_object ||--o{ table_relationship : "source of"
    table_relationship }o--|| db_object : left_table
    table_relationship }o--|| db_object : right_table
    db_object ||--o{ table_relationship : discovered_in
```

**Типы объектов (`object_type`):** `TABLE`, `VIEW`, `PROCEDURE`, `FUNCTION`, `TRIGGER`, `SYNONYM` (если есть).

**Типы действий (`action_type`):** `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`, `EXEC` (вызов процедуры/функции), `REFERENCES` (для FK).

**Типы связей (`join_type`):** `INNER`, `LEFT`, `RIGHT`, `FULL`, `CROSS`, `WHERE` (связь выведена из WHERE без JOIN).

### 3.3. MCP-инструменты (Tools)

| Tool | Назначение | Ключевые параметры |
|------|------------|-------------------|
| `list_sources` | Список настроенных источников и время последней индексации | — |
| `search_objects` | Поиск объектов по имени/маске | `query`, `object_types[]`, `source?` |
| `describe_object` | Структура объекта: колонки, PK, FK, краткое определение | `qualified_name`, `live?` |
| `get_object_usages` | Кто использует объект / что использует объект | `qualified_name`, `direction`: `incoming` \| `outgoing` \| `both` |
| `get_table_relationships` | Граф связей таблиц | `tables[]`, `depth` (0–N), `format`: `json` \| `plantuml` \| `mermaid` |
| `get_dependencies_tree` | Дерево зависимостей объектов (не только таблицы) | `qualified_name`, `depth`, `format` |
| `refresh_metadata` | Запуск индексации | `source?`, `full?` |

**Формат qualified_name:** `server/database.schema.object` или `database.schema.object` (если сервер один).

### 3.4. PlantUML-экспорт

Инструмент `get_table_relationships` при `format=plantuml` возвращает текст `.puml`:

- entity-блоки для таблиц в пределах `depth`;
- связи с подписью условия (`ON` / `WHERE`);
- обозначение типа JOIN (кардинальность по эвристике: INNER → `}o--||`, LEFT → `||--o{`);
- `legend` с источниками связей (имя процедуры/view, где обнаружена);
- поддержка кириллических имён и имён в квадратных скобках (как в корпоративных БД).

Пример целевого вида — см. [SQL2ER/Q1-er.puml](../../SQL2ER/Q1-er.puml).

Параметры PlantUML:

| Параметр | По умолчанию | Описание |
|----------|--------------|----------|
| `depth` | 1 для одной таблицы, 0 для списка | 0 — только связи между таблицами из списка; N>0 — расширение на N шагов |
| `all_columns` | false | Показывать все колонки в entity (иначе PK + поля JOIN) |
| `merge_duplicate_edges` | true | Одна линия на пару (left, right, join_type) при нескольких источниках |

### 3.5. Учёт множественных вхождений

В таблице `object_usage` поле `occurrence_index` (1, 2, 3…) — порядковый номер использования **внутри одного потребителя**.

Пример: процедура дважды делает `SELECT` из `dbo.Orders` и один раз `UPDATE` — три записи:

| consumer | target | action | occurrence_index |
|----------|--------|--------|------------------|
| dbo.ProcA | dbo.Orders | SELECT | 1 |
| dbo.ProcA | dbo.Orders | SELECT | 2 |
| dbo.ProcA | dbo.Orders | UPDATE | 1 |

---

## 4. Нефункциональные требования

| Требование | Значение |
|------------|----------|
| Язык | Python 3.11 |
| Запуск MCP | **HTTP-сервер** (Streamable HTTP — основной; SSE — совместимость); stdio — только для локальной отладки |
| Параллельные клиенты | Да; stateless HTTP-сессии MCP, чтение metadata store без блокировок |
| Конфигурация | YAML-файл + переменные окружения для секретов |
| Логирование | `structlog` / `logging`, уровни INFO/WARNING/ERROR |
| Кодировка | UTF-8 (кириллица в именах объектов) |
| Windows | Нативный запуск, ODBC Driver 17/18 for SQL Server |
| Linux | Docker-образ на Ubuntu 22.04, ODBC Driver 18, `unixODBC` |
| Тесты | pytest; unit-тесты парсера на реальных фрагментах из SQL2ER |
| Документация | README, deployment, настройка Cursor |

---

## 5. Архитектура

### 5.1. Компоненты

```mermaid
flowchart TB
    subgraph clients [Клиенты в LAN]
        Cursor1[Cursor workstation 1]
        Cursor2[Cursor workstation 2]
        AgentN[Другой MCP-агент]
    end

    subgraph host [Сервер mcp_db в локальной сети]
        HTTP[HTTP Transport uvicorn]
        MCP[MCP Tools Layer]
        CLI[CLI refresh]
        Indexer[Indexer]
        Analyzer[SQL Analyzer]
        PlantUML[PlantUML Generator]
        Repo[Metadata Repository]
    end

    subgraph metadata_store [Metadata Store]
        PG_Meta[(PostgreSQL recommended)]
        MSSQL_Meta[(MS SQL opt)]
        SQLite[(SQLite dev only)]
    end

    subgraph sources [Corporate DB Sources]
        MSSQL2008[MS SQL 2008 R2]
        MSSQL2016[MS SQL 2016]
        PG9[PostgreSQL 9]
        PG14[PostgreSQL 14]
    end

    Cursor1 <-->|"HTTP Streamable MCP"| HTTP
    Cursor2 <-->|"HTTP Streamable MCP"| HTTP
    AgentN <-->|"HTTP Streamable MCP"| HTTP
    HTTP --> MCP
    MCP --> Repo
    MCP --> PlantUML
    CLI --> Indexer
    MCP --> Indexer
    Indexer --> Analyzer
    Indexer --> sources
    Analyzer --> Repo
    Repo --> metadata_store
```

### 5.2. Сетевой транспорт MCP и роль FastAPI

**stdio не подходит** для общего сервера: один процесс = один клиент, Cursor запускает процесс локально.

Для LAN-сервера с параллельными клиентами:

| Транспорт | Назначение |
|-----------|------------|
| **Streamable HTTP** | Основной (актуальная спецификация MCP, несколько клиентов) |
| **SSE** | Fallback для клиентов без Streamable HTTP |
| **stdio** | Только локальная отладка разработчика |

**Нужен ли FastAPI (веб-фреймворк)?**

**Нет, как обязательная зависимость.** MCP Python SDK (`FastMCP`) поднимает HTTP-транспорт через **uvicorn + Starlette** — этого достаточно для MCP-протокола.

```
python -m mcp_db serve --transport streamable-http --host 0.0.0.0 --port 8765
```

**FastAPI опционален** и имеет смысл только если нужны дополнительные HTTP-эндпоинты вне MCP:

- `GET /health` — health-check для Docker/K8s;
- `GET /metrics` — Prometheus;
- `POST /admin/refresh` — запуск индексации по webhook (дублирует CLI/cron).

Рекомендация: **Этап 1** — только MCP HTTP (uvicorn); **при необходимости** — тонкая обёртка FastAPI с mount MCP-приложения.

### 5.3. Параллельный доступ и конкурентность

| Аспект | Требование |
|--------|------------|
| Чтение (MCP tools) | Параллельно, без ограничений; только SELECT к metadata store |
| `refresh` | **Single-flight**: одновременно только один refresh (глобальная блокировка); второй запрос — `409 Conflict` или ожидание в очереди (настраивается) |
| Чтение во время refresh | Разрешено; клиенты видят данные до завершения транзакции refresh (read-committed) |
| Индексатор | Запускается по cron / CLI на том же сервере, не на клиентах |
| Metadata store | PostgreSQL (рекомендуется) — connection pool, `READ COMMITTED` |

### 5.4. Безопасность в LAN

| Мера | Описание |
|------|----------|
| API key | Заголовок `Authorization: Bearer <token>`; токен в конфиге/env |
| Bind address | `0.0.0.0` в Docker; в конфиге whitelist не обязателен (доверенная LAN) |
| TLS | Опционально (reverse proxy nginx с HTTPS); для чистой LAN — по политике ИБ |
| Секреты БД | Только на сервере; клиенты Cursor **не** получают пароли к корпоративным БД |

### 5.5. Структура проекта

```
MCP_DB/
├── pyproject.toml
├── README.md
├── config/
│   └── config.example.yaml
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml
├── docs/
│   ├── TZ.md                    # этот документ
│   ├── deployment.md
│   └── cursor-setup.md
├── src/
│   └── mcp_db/
│       ├── __init__.py
│       ├── __main__.py          # entry: serve | refresh
│       ├── config.py
│       ├── cli.py
│       ├── server.py            # FastMCP / MCP SDK
│       ├── store/
│       │   ├── schema.sql
│       │   ├── models.py
│       │   ├── repository.py
│       │   └── backends/
│       │       ├── sqlite.py
│       │       ├── postgresql.py
│       │       └── mssql.py
│       ├── extractors/
│       │   ├── base.py
│       │   ├── mssql.py         # 2008 R2 + 2016 адаптер
│       │   └── postgresql.py    # 9 + 14
│       ├── analyzer/
│       │   ├── preprocessor.py  # T-SQL: NOLOCK, GO, brackets
│       │   ├── parser.py        # sqlglot + fallback
│       │   ├── relationships.py
│       │   └── dependencies.py
│       ├── indexer/
│       │   └── refresh.py
│       └── output/
│           └── plantuml.py
└── tests/
    ├── analyzer/
    │   └── test_gbd_sql.py      # кейсы из SQL2ER
    └── ...
```

### 5.6. SQL-анализатор

**Стратегия (гибридная):**

1. **Препроцессор T-SQL:** удаление `WITH (NOLOCK)`, разбиение по `GO`, извлечение строковых литералов с SQL для dynamic SQL (best-effort).
2. **Основной парсер:** [`sqlglot`](https://github.com/tobymao/sqlglot) с диалектами `tsql` и `postgres`.
3. **Fallback:** [`sql-metadata`](https://pypi.org/project/sql-metadata/) для фрагментов, которые sqlglot не разобрал.
4. **Дополнение из каталогов СУБД:**
   - MS SQL: `sys.foreign_keys`, `sys.sql_expression_dependencies` (где доступно);
   - PostgreSQL: `pg_constraint`, `pg_depend`.

**Извлечение связей JOIN:**

- таблицы из `FROM` / `JOIN`;
- тип JOIN;
- текст `ON`;
- разрешение алиасов → полные имена таблиц.

**Извлечение из WHERE:**

- равенства `alias.col = alias.col` → связь между таблицами;
- прочие предикаты — сохраняются как `condition_text`.

### 5.7. Режим кэш vs live

| Операция | Источник данных |
|----------|-----------------|
| `search_objects`, `get_table_relationships`, `get_object_usages`, `get_dependencies_tree` | Только metadata store |
| `describe_object` (`live=false`) | Metadata store |
| `describe_object` (`live=true`) | Прямой запрос к источнику: актуальные колонки + `definition`; **не** пересчитывает весь граф |

### 5.8. Конфигурация (`config.yaml`)

```yaml
server:
  host: 0.0.0.0
  port: 8765
  transport: streamable-http   # streamable-http | sse | stdio
  api_key: ${MCP_DB_API_KEY}   # Bearer token для клиентов
  cors_origins: []             # при необходимости для web-клиентов

metadata_store:
  driver: postgresql          # sqlite | postgresql | mssql
  host: meta-pg.corp.local
  port: 5432
  database: mcp_metadata
  username: ${META_USER}
  password: ${META_PASSWORD}
  # sqlite_path: ./data/metadata.db  # только dev

sources:
  - name: gbd_prod
    engine: mssql
    host: sql01.corp.local
    port: 1433
    database: GBD_SQL
    username: ${GBD_USER}
    password: ${GBD_PASSWORD}
    driver: "ODBC Driver 18 for SQL Server"
    options:
      trust_server_certificate: true
      default_schema: dbo

  - name: erp_pg
    engine: postgresql
    host: pg02.corp.local
    port: 5432
    database: erp
    username: ${ERP_USER}
    password: ${ERP_PASSWORD}
    options:
      default_schema: public

indexer:
  batch_size: 100
  parse_timeout_sec: 30
  include_schemas: []     # пусто = все
  exclude_schemas: [sys, INFORMATION_SCHEMA, pg_catalog]
```

Секреты — через переменные окружения (`${VAR}`) или `.env` (не коммитить).

---

## 6. Схема metadata store (основные таблицы)

```sql
-- Источники
CREATE TABLE source_server (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    engine      TEXT NOT NULL,          -- mssql | postgresql
    host        TEXT,
    indexed_at  TIMESTAMP
);

CREATE TABLE db_object (
    id              INTEGER PRIMARY KEY,
    server_id       INTEGER NOT NULL,
    database_name   TEXT NOT NULL,
    schema_name     TEXT NOT NULL,
    object_name     TEXT NOT NULL,
    object_type     TEXT NOT NULL,
    definition      TEXT,
    definition_hash TEXT,
    indexed_at      TIMESTAMP,
    UNIQUE (server_id, database_name, schema_name, object_name, object_type)
);

CREATE TABLE column_def (
    id          INTEGER PRIMARY KEY,
    object_id   INTEGER NOT NULL,
    column_name TEXT NOT NULL,
    data_type   TEXT,
    is_nullable BOOLEAN,
    is_pk       BOOLEAN DEFAULT FALSE,
    ordinal     INTEGER
);

CREATE TABLE foreign_key (
    id              INTEGER PRIMARY KEY,
    object_id       INTEGER NOT NULL,   -- таблица-владелец FK
    constraint_name TEXT,
    column_name     TEXT NOT NULL,
    ref_object_id   INTEGER,
    ref_column_name TEXT
);

CREATE TABLE object_usage (
    id                INTEGER PRIMARY KEY,
    consumer_id       INTEGER NOT NULL,  -- view/proc/func/trigger
    target_id         INTEGER,           -- NULL если не разрешён
    target_qualified  TEXT NOT NULL,       -- database.schema.object
    action_type       TEXT NOT NULL,
    occurrence_index  INTEGER NOT NULL,
    statement_snippet TEXT,
    UNIQUE (consumer_id, target_qualified, action_type, occurrence_index)
);

CREATE TABLE table_relationship (
    id                INTEGER PRIMARY KEY,
    left_object_id    INTEGER,
    right_object_id   INTEGER,
    left_qualified    TEXT NOT NULL,
    right_qualified   TEXT NOT NULL,
    join_type         TEXT,              -- INNER|LEFT|...|WHERE
    condition_text    TEXT,
    source_object_id  INTEGER,           -- где найдено
    occurrence_index  INTEGER DEFAULT 1,
    confidence        TEXT DEFAULT 'inferred'  -- fk|inferred|catalog
);
```

Индексы на `target_qualified`, `left_qualified`, `right_qualified`, `consumer_id`.

---

## 7. Извлечение метаданных из источников

### 7.1. MS SQL Server (2008 R2 / 2016)

| Объект | Источник |
|--------|----------|
| Таблицы, колонки | `sys.tables`, `sys.columns`, `sys.types` |
| PK | `sys.indexes`, `sys.index_columns` |
| FK | `sys.foreign_keys`, `sys.foreign_key_columns` |
| View, SP, Function | `sys.views`, `sys.procedures`, `sys.objects` + `sys.sql_modules` |
| Triggers | `sys.triggers` + `sys.sql_modules` |
| Зависимости (доп.) | `sys.sql_expression_dependencies` (2008+) |

**2008 R2:** без `sys.dm_sql_referenced_entities` как обязательного; парсинг — основной путь.

### 7.2. PostgreSQL (9 / 14)

| Объект | Источник |
|--------|----------|
| Таблицы, колонки | `information_schema.columns` + `pg_class` |
| PK, FK | `pg_constraint` |
| View | `pg_views`, `pg_get_viewdef` |
| Functions / Procedures | `pg_proc`, `pg_get_functiondef` |
| Triggers | `pg_trigger`, `pg_get_triggerdef` |
| Зависимости (доп.) | `pg_depend` |

---

## 8. Развёртывание

### 8.1. Сервер в локальной сети (основной сценарий)

На выделенной машине (Linux Docker или Windows Server):

```bash
# Индексация (cron ежедночно или по событию)
python -m mcp_db refresh --verbose

# Сетевой MCP-сервер (слушает LAN)
python -m mcp_db serve --host 0.0.0.0 --port 8765
```

Docker (Linux):

```bash
docker compose -f docker/docker-compose.yml up -d
# refresh — по cron на хосте или в контейнере
docker compose exec mcp-db python -m mcp_db refresh
# сервер уже слушает порт 8765
```

Порт `8765` (настраивается) должен быть доступен клиентам в LAN (firewall).

### 8.2. Windows (сервер)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy config\config.example.yaml config\config.yaml
python -m mcp_db refresh --verbose
python -m mcp_db serve
```

Требуется **ODBC Driver 17 or 18 for SQL Server**.

### 8.3. Настройка Cursor (клиент в LAN)

Клиенты подключаются к **удалённому** MCP по URL. Файл `.cursor/mcp.json` на каждой рабочей станции:

```json
{
  "mcpServers": {
    "corp-db-metadata": {
      "url": "http://mcp-db-server.corp.local:8765/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_API_KEY"
      }
    }
  }
}
```

> Точный path (`/mcp`, `/sse`) зависит от транспорта MCP SDK; фиксируется в [cursor-setup.md](./cursor-setup.md) при реализации.

**Альтернатива для SSE-транспорта:**

```json
{
  "mcpServers": {
    "corp-db-metadata": {
      "url": "http://mcp-db-server.corp.local:8765/sse",
      "headers": {
        "Authorization": "Bearer YOUR_API_KEY"
      }
    }
  }
}
```

Секреты корпоративных БД (`GBD_USER`, `GBD_PASSWORD`) задаются **только на сервере** — не в конфиге клиентов Cursor.

### 8.4. Локальная отладка (stdio, один разработчик)

```json
{
  "mcpServers": {
    "corp-db-metadata-dev": {
      "command": "python",
      "args": ["-m", "mcp_db", "serve", "--transport", "stdio"],
      "env": { "MCP_DB_CONFIG": "C:\\path\\to\\config.yaml" }
    }
  }
}
```

Подробнее: [cursor-setup.md](./cursor-setup.md), [deployment.md](./deployment.md).

---

## 9. План реализации (этапы)

### Этап 0. Каркас проекта (1–2 дня)

- [ ] `pyproject.toml`: зависимости (`mcp`, `uvicorn`, `pyodbc`, `psycopg[binary]`, `sqlglot`, `sql-metadata`, `pyyaml`, `click`)
- [ ] Структура пакета, CLI (`serve`, `refresh`), загрузка конфига
- [ ] MCP-сервер: HTTP transport (streamable-http), tool `list_sources`, API key middleware
- [ ] `.gitignore`, `config.example.yaml`

### Этап 1. Metadata store (2–3 дня)

- [ ] SQL-схема, миграции/инициализация
- [ ] Репозиторий + backend SQLite
- [ ] Backends PostgreSQL и MS SQL для metadata store
- [ ] Unit-тесты CRUD

### Этап 2. Экстракторы источников (3–4 дня)

- [ ] Базовый интерфейс `MetadataExtractor`
- [ ] MS SQL extractor (2008 R2 / 2016 совместимость)
- [ ] PostgreSQL extractor (9 / 14)
- [ ] Извлечение объектов, колонок, FK, определений
- [ ] Интеграционные тесты (testcontainers или mock)

### Этап 3. SQL-анализатор (5–7 дней) — критический путь

- [ ] T-SQL препроцессор (NOLOCK, brackets, GO)
- [ ] Парсер на sqlglot: таблицы, действия, JOIN, WHERE
- [ ] Извлечение вызовов `EXEC` / `CALL`
- [ ] `occurrence_index` для повторных вхождений
- [ ] Тесты на [Q1.sql](../../SQL2ER/Q1.sql), [Q2.sql](../../SQL2ER/Q2.sql) — ожидаемый граф как в [Q1-er.puml](../../SQL2ER/Q1-er.puml)

### Этап 4. Индексатор (2–3 дня)

- [ ] Pipeline `refresh`: extract → analyze → persist
- [ ] Инкрементальное обновление по `definition_hash`
- [ ] Логирование ошибок парсинга
- [ ] CLI `refresh` с флагами

### Этап 5. MCP Tools + PlantUML (3–4 дня)

- [ ] Все tools из §3.3
- [ ] Обход графа по `depth` (BFS)
- [ ] Генератор PlantUML
- [ ] `refresh_metadata` tool

### Этап 6. Docker + документация (2 дня)

- [ ] Dockerfile, docker-compose
- [ ] [deployment.md](./deployment.md): Windows, Linux, ODBC
- [ ] [cursor-setup.md](./cursor-setup.md)
- [ ] README с обзором и quick start

### Этап 7. Стабилизация (2–3 дня)

- [ ] Нагрузочный прогон на реальной БД
- [ ] Обработка edge cases (динамический SQL, синонимы)
- [ ] Финальная ревизия документации

**Оценка суммарно:** 20–28 рабочих дней (1 разработчик).

```mermaid
gantt
    title План реализации mcp_db
    dateFormat YYYY-MM-DD
    section Foundation
    Etap0_Karkas           :e0, 2026-06-23, 2d
    Etap1_Store            :e1, after e0, 3d
    section Core
    Etap2_Extractors       :e2, after e1, 4d
    Etap3_Analyzer         :e3, after e2, 7d
    Etap4_Indexer          :e4, after e3, 3d
    section Delivery
    Etap5_MCP_PlantUML     :e5, after e4, 4d
    Etap6_Docker_Docs      :e6, after e5, 2d
    Etap7_Stabilization    :e7, after e6, 3d
```

---

## 10. Зависимости Python

```
mcp>=1.0
uvicorn>=0.30
pyodbc>=5.0
psycopg[binary]>=3.1
sqlglot>=25.0
sql-metadata>=2.0
pyyaml>=6.0
click>=8.0
structlog>=24.0
python-dotenv>=1.0
```

Опционально: `fastapi` — только если добавляются `/health`, `/metrics` вне MCP.

Dev: `pytest`, `pytest-asyncio`, `ruff`, `mypy` (опционально).

---

## 11. Критерии приёмки

1. `python -m mcp_db refresh` успешно индексирует минимум один MS SQL и один PostgreSQL источник из конфига.
2. В metadata store есть связи таблиц без явных FK, извлечённые из процедур/view (проверка на GBD_SQL-подобных запросах).
3. `get_object_usages` возвращает множественные вхождения с разными `occurrence_index`.
4. `get_table_relationships` с `depth=2` и `format=plantuml` выдаёт валидный PlantUML, открываемый в PlantUML/Web.
5. Metadata store переключается SQLite → PostgreSQL → MS SQL через конфиг без изменения кода MCP.
6. Несколько клиентов Cursor в LAN одновременно подключаются к одному серверу по HTTP и получают ответы на MCP tools.
7. Документация покрывает развёртывание сервера (Windows, Docker/Linux), настройку клиентов Cursor по URL.
8. VIEW анализируются наравне с процедурами, функциями и триггерами.
9. `refresh` и параллельные чтения не приводят к порче данных (single-flight refresh, PostgreSQL metadata store).

---

## 12. Риски и митигация

| Риск | Вероятность | Митигация |
|------|-------------|-----------|
| Неполный парсинг T-SQL | Высокая | sqlglot + fallback; лог `parse_errors`; ручные тест-кейсы |
| Динамический SQL | Высокая | Извлечение литералов; пометка `unresolved` |
| Большой объём объектов | Средняя | Инкрементальный refresh, batch, индексы в store |
| Различия 2008 R2 vs 2016 | Средняя | Feature detection при подключении |
| Конкуренция refresh + read | Средняя | Single-flight lock; PostgreSQL вместо SQLite |
| Несовместимость транспорта Cursor | Средняя | Поддержка streamable-http + SSE; документировать точный URL |
| Кириллица в именах | Низкая | UTF-8 везде; тесты на SQL2ER |

---

## Приложение A. Пример вызова из Cursor

> «Покажи связи таблицы GBD_SQL.dbo.Приход с глубиной 2 в PlantUML»

Агент вызывает:

```json
{
  "tool": "get_table_relationships",
  "arguments": {
    "tables": ["GBD_SQL.dbo.Приход"],
    "depth": 2,
    "format": "plantuml"
  }
}
```

---

## Приложение B. Связанные материалы в репозитории

- Примеры SQL: [SQL2ER/Q1.sql](../../SQL2ER/Q1.sql), [SQL2ER/Q2.sql](../../SQL2ER/Q2.sql)
- Эталон PlantUML: [SQL2ER/Q1-er.puml](../../SQL2ER/Q1-er.puml)
