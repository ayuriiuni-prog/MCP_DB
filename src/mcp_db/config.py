from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv

TransportType = Literal["stdio", "sse", "streamable-http"]
StoreDriver = Literal["sqlite", "postgresql", "mssql"]
EngineType = Literal["mssql", "postgresql"]


_ENV_PATTERN = re.compile(r"\$\{([^}]+)\}")


def _expand_env(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        return os.environ.get(match.group(1), "")

    return _ENV_PATTERN.sub(repl, value)


def _expand_value(value: Any) -> Any:
    if isinstance(value, str):
        return _expand_env(value)
    if isinstance(value, dict):
        return {k: _expand_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_value(item) for item in value]
    return value


@dataclass
class LoggingConfig:
    file: str = "./data/mcp_db.log"
    console: bool = False
    rotate_count: int = 10
    max_bytes: int = 10 * 1024 * 1024
    level: str = "info"


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8765
    transport: TransportType = "streamable-http"
    api_key: str = ""
    stateless_http: bool = True


@dataclass
class MetadataStoreConfig:
    driver: StoreDriver = "sqlite"
    sqlite_path: str = "./data/metadata.db"
    host: str = ""
    port: int = 0
    database: str = ""
    username: str = ""
    password: str = ""
    connection_string: str = ""


@dataclass
class SourceOptions:
    trust_server_certificate: bool = False
    default_schema: str = "dbo"
    text_encoding: str = "auto"  # auto | cp1251 | utf-8 | utf-16-le
    case_sensitive: str = "auto"  # auto | true | false — identifier comparison for this source


@dataclass
class SourceConfig:
    name: str
    engine: EngineType
    host: str
    port: int
    database: str
    username: str = ""
    password: str = ""
    driver: str = "auto"
    options: SourceOptions = field(default_factory=SourceOptions)


@dataclass
class IndexerConfig:
    batch_size: int = 100
    parse_timeout_sec: int = 30
    include_schemas: list[str] = field(default_factory=list)
    exclude_schemas: list[str] = field(default_factory=lambda: ["sys", "INFORMATION_SCHEMA", "pg_catalog"])
    exclude_object_patterns: list[str] = field(default_factory=list)  # glob: xxx_*, dbo.tmp_*


@dataclass
class QueryExecutionConfig:
    enabled: bool = False
    read_only: bool = True
    max_rows: int = 1000
    timeout_sec: int = 30
    allow_multiple_statements: bool = True
    max_statements: int = 20


@dataclass
class AppConfig:
    server: ServerConfig = field(default_factory=ServerConfig)
    metadata_store: MetadataStoreConfig = field(default_factory=MetadataStoreConfig)
    sources: list[SourceConfig] = field(default_factory=list)
    indexer: IndexerConfig = field(default_factory=IndexerConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    query_execution: QueryExecutionConfig = field(default_factory=QueryExecutionConfig)


def _parse_server(data: dict[str, Any]) -> ServerConfig:
    return ServerConfig(
        host=data.get("host", "0.0.0.0"),
        port=int(data.get("port", 8765)),
        transport=data.get("transport", "streamable-http"),
        api_key=data.get("api_key", ""),
        stateless_http=bool(data.get("stateless_http", True)),
    )


def _parse_metadata_store(data: dict[str, Any]) -> MetadataStoreConfig:
    return MetadataStoreConfig(
        driver=data.get("driver", "sqlite"),
        sqlite_path=data.get("sqlite_path", "./data/metadata.db"),
        host=data.get("host", ""),
        port=int(data.get("port", 0) or 0),
        database=data.get("database", ""),
        username=data.get("username", ""),
        password=data.get("password", ""),
        connection_string=data.get("connection_string", ""),
    )


def _parse_source(data: dict[str, Any]) -> SourceConfig:
    opts = data.get("options") or {}
    return SourceConfig(
        name=data["name"],
        engine=data["engine"],
        host=data["host"],
        port=int(data.get("port", 1433 if data["engine"] == "mssql" else 5432)),
        database=data["database"],
        username=data.get("username", ""),
        password=data.get("password", ""),
        driver=data.get("driver", "auto"),
        options=SourceOptions(
            trust_server_certificate=bool(opts.get("trust_server_certificate", False)),
            default_schema=opts.get("default_schema", "dbo" if data["engine"] == "mssql" else "public"),
            text_encoding=opts.get("text_encoding", "auto"),
            case_sensitive=str(opts.get("case_sensitive", "auto")).lower(),
        ),
    )


def _parse_logging(data: dict[str, Any]) -> LoggingConfig:
    return LoggingConfig(
        file=str(data.get("file", "./data/mcp_db.log")),
        console=bool(data.get("console", False)),
        rotate_count=int(data.get("rotate_count", 10)),
        max_bytes=int(data.get("max_bytes", 10 * 1024 * 1024)),
        level=str(data.get("level", "info")),
    )


def _parse_query_execution(data: dict[str, Any]) -> QueryExecutionConfig:
    return QueryExecutionConfig(
        enabled=bool(data.get("enabled", False)),
        read_only=bool(data.get("read_only", True)),
        max_rows=int(data.get("max_rows", 1000)),
        timeout_sec=int(data.get("timeout_sec", 30)),
        allow_multiple_statements=bool(data.get("allow_multiple_statements", True)),
        max_statements=int(data.get("max_statements", 20)),
    )


def _parse_indexer(data: dict[str, Any]) -> IndexerConfig:
    return IndexerConfig(
        batch_size=int(data.get("batch_size", 100)),
        parse_timeout_sec=int(data.get("parse_timeout_sec", 30)),
        include_schemas=list(data.get("include_schemas") or []),
        exclude_schemas=list(data.get("exclude_schemas") or ["sys", "INFORMATION_SCHEMA", "pg_catalog"]),
        exclude_object_patterns=list(data.get("exclude_object_patterns") or []),
    )


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> AppConfig:
    load_dotenv(PROJECT_ROOT / ".env")
    config_path = Path(path or os.environ.get("MCP_DB_CONFIG", "config/config.yaml"))
    if not config_path.exists():
        example = config_path.parent / "config.example.yaml"
        if example.exists():
            config_path = example
        else:
            return AppConfig()

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    raw = _expand_value(raw)

    return AppConfig(
        server=_parse_server(raw.get("server") or {}),
        metadata_store=_parse_metadata_store(raw.get("metadata_store") or {}),
        sources=[_parse_source(s) for s in raw.get("sources") or []],
        indexer=_parse_indexer(raw.get("indexer") or {}),
        logging=_parse_logging(raw.get("logging") or {}),
        query_execution=_parse_query_execution(raw.get("query_execution") or {}),
    )
