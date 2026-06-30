from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ObjectType = Literal["TABLE", "VIEW", "PROCEDURE", "FUNCTION", "TRIGGER", "SYNONYM"]
ActionType = Literal["SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "TRUNCATE", "EXEC", "REFERENCES"]
JoinType = Literal["INNER", "LEFT", "RIGHT", "FULL", "CROSS", "WHERE", "UNKNOWN"]
Confidence = Literal["fk", "inferred", "catalog"]


@dataclass
class SourceServer:
    id: int
    name: str
    engine: str
    host: str | None
    indexed_at: str | None
    collation: str | None = None
    case_sensitive: bool = False


@dataclass
class DbObject:
    id: int
    server_id: int
    database_name: str
    schema_name: str
    object_name: str
    object_type: str
    definition: str | None = None
    definition_hash: str | None = None
    indexed_at: str | None = None
    server_name: str | None = None

    @property
    def qualified_name(self) -> str:
        if self.server_name:
            return f"{self.server_name}/{self.database_name}.{self.schema_name}.{self.object_name}"
        return f"{self.database_name}.{self.schema_name}.{self.object_name}"


@dataclass
class ColumnDef:
    column_name: str
    data_type: str | None
    is_nullable: bool
    is_pk: bool
    ordinal: int | None


@dataclass
class ForeignKey:
    constraint_name: str | None
    column_name: str
    ref_column_name: str | None = None
    ref_qualified: str | None = None
    ref_object_id: int | None = None


@dataclass
class ObjectUsage:
    consumer_qualified: str
    target_qualified: str
    action_type: str
    occurrence_index: int
    statement_snippet: str | None = None


@dataclass
class TableRelationship:
    left_qualified: str
    right_qualified: str
    join_type: str
    condition_text: str | None
    source_qualified: str | None
    occurrence_index: int = 1
    confidence: str = "inferred"
