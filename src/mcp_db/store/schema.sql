-- Metadata store schema (SQLite / PostgreSQL / MS SQL compatible types)

CREATE TABLE IF NOT EXISTS source_server (
    id              INTEGER PRIMARY KEY,
    name            TEXT NOT NULL UNIQUE,
    engine          TEXT NOT NULL,
    host            TEXT,
    indexed_at      TEXT,
    collation       TEXT,
    case_sensitive  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS db_object (
    id              INTEGER PRIMARY KEY,
    server_id       INTEGER NOT NULL REFERENCES source_server(id),
    database_name   TEXT NOT NULL,
    schema_name     TEXT NOT NULL,
    object_name     TEXT NOT NULL,
    object_type     TEXT NOT NULL,
    definition      TEXT,
    definition_hash TEXT,
    indexed_at      TEXT,
    UNIQUE (server_id, database_name, schema_name, object_name, object_type)
);

CREATE TABLE IF NOT EXISTS column_def (
    id          INTEGER PRIMARY KEY,
    object_id   INTEGER NOT NULL REFERENCES db_object(id) ON DELETE CASCADE,
    column_name TEXT NOT NULL,
    data_type   TEXT,
    is_nullable INTEGER DEFAULT 1,
    is_pk       INTEGER DEFAULT 0,
    ordinal     INTEGER
);

CREATE TABLE IF NOT EXISTS foreign_key (
    id              INTEGER PRIMARY KEY,
    object_id       INTEGER NOT NULL REFERENCES db_object(id) ON DELETE CASCADE,
    constraint_name TEXT,
    column_name     TEXT NOT NULL,
    ref_object_id   INTEGER REFERENCES db_object(id),
    ref_column_name TEXT
);

CREATE TABLE IF NOT EXISTS object_usage (
    id                INTEGER PRIMARY KEY,
    consumer_id       INTEGER NOT NULL REFERENCES db_object(id) ON DELETE CASCADE,
    target_id         INTEGER REFERENCES db_object(id),
    target_qualified  TEXT NOT NULL,
    action_type       TEXT NOT NULL,
    occurrence_index  INTEGER NOT NULL,
    statement_snippet TEXT,
    UNIQUE (consumer_id, target_qualified, action_type, occurrence_index)
);

CREATE TABLE IF NOT EXISTS table_relationship (
    id                INTEGER PRIMARY KEY,
    left_object_id    INTEGER REFERENCES db_object(id),
    right_object_id   INTEGER REFERENCES db_object(id),
    left_qualified    TEXT NOT NULL,
    right_qualified   TEXT NOT NULL,
    join_type         TEXT,
    condition_text    TEXT,
    source_object_id  INTEGER REFERENCES db_object(id),
    occurrence_index  INTEGER DEFAULT 1,
    confidence        TEXT DEFAULT 'inferred'
);

CREATE INDEX IF NOT EXISTS idx_db_object_name ON db_object(object_name);
CREATE INDEX IF NOT EXISTS idx_db_object_type ON db_object(object_type);
CREATE INDEX IF NOT EXISTS idx_object_usage_target ON object_usage(target_qualified);
CREATE INDEX IF NOT EXISTS idx_object_usage_consumer ON object_usage(consumer_id);
CREATE INDEX IF NOT EXISTS idx_rel_left ON table_relationship(left_qualified);
CREATE INDEX IF NOT EXISTS idx_rel_right ON table_relationship(right_qualified);
