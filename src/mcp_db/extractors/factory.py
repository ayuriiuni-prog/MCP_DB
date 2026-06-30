from __future__ import annotations

from mcp_db.config import SourceConfig
from mcp_db.extractors.base import MetadataExtractor
from mcp_db.extractors.mssql import MSSQLExtractor
from mcp_db.extractors.postgresql import PostgreSQLExtractor


def get_extractor(source: SourceConfig) -> MetadataExtractor:
    if source.engine == "mssql":
        return MSSQLExtractor(source)
    if source.engine == "postgresql":
        return PostgreSQLExtractor(source)
    raise ValueError(f"Unsupported engine: {source.engine}")
