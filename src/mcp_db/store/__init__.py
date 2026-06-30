from __future__ import annotations

from importlib import resources

from mcp_db.config import AppConfig, MetadataStoreConfig
from mcp_db.odbc_utils import build_sql_server_connection_string
from mcp_db.store.backends.base import DatabaseBackend
from mcp_db.store.backends.mssql import MSSQLBackend
from mcp_db.store.backends.postgresql import PostgreSQLBackend
from mcp_db.store.backends.sqlite import SQLiteBackend
from mcp_db.store.migrate import apply_migrations
from mcp_db.store.repository import MetadataRepository


def create_backend(cfg: MetadataStoreConfig) -> DatabaseBackend:
    if cfg.driver == "sqlite":
        return SQLiteBackend(cfg.sqlite_path)
    if cfg.driver == "postgresql":
        return PostgreSQLBackend(
            host=cfg.host,
            port=cfg.port or 5432,
            database=cfg.database,
            username=cfg.username,
            password=cfg.password,
            connection_string=cfg.connection_string,
        )
    if cfg.driver == "mssql":
        conn = cfg.connection_string or build_sql_server_connection_string(
            driver="auto",
            host=cfg.host,
            port=cfg.port or 1433,
            database=cfg.database,
            username=cfg.username,
            password=cfg.password,
            trust_server_certificate=True,
        )
        return MSSQLBackend(conn)
    raise ValueError(f"Unsupported metadata store driver: {cfg.driver}")


def create_repository(config: AppConfig) -> MetadataRepository:
    backend = create_backend(config.metadata_store)
    backend.connect()
    schema = resources.files("mcp_db.store").joinpath("schema.sql").read_text(encoding="utf-8")
    backend.init_schema(schema)
    apply_migrations(backend)
    return MetadataRepository(backend)


__all__ = ["create_repository", "create_backend", "MetadataRepository"]
