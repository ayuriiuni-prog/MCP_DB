from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from mcp_db.config import SourceConfig
from mcp_db.store.models import ColumnDef, DbObject, ForeignKey


@dataclass
class ExtractedObject:
    database_name: str
    schema_name: str
    object_name: str
    object_type: str
    definition: str | None
    columns: list[ColumnDef]
    foreign_keys: list[ForeignKey]


class MetadataExtractor(Protocol):
    source: SourceConfig

    def connect(self) -> None: ...

    def close(self) -> None: ...

    def extract_objects(self) -> list[ExtractedObject]: ...
