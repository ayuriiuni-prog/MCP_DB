from __future__ import annotations

import fnmatch

from mcp_db.config import IndexerConfig


def is_object_excluded(schema_name: str, object_name: str, patterns: list[str]) -> bool:
    if not patterns:
        return False
    name_lower = object_name.lower()
    schema_lower = schema_name.lower()
    for pattern in patterns:
        pat = pattern.lower()
        if fnmatch.fnmatch(name_lower, pat):
            return True
        if fnmatch.fnmatch(f"{schema_lower}.{name_lower}", pat):
            return True
    return False


def should_index_object(schema_name: str, object_name: str, indexer: IndexerConfig) -> bool:
    if indexer.include_schemas and schema_name not in indexer.include_schemas:
        return False
    if schema_name in indexer.exclude_schemas:
        return False
    if is_object_excluded(schema_name, object_name, indexer.exclude_object_patterns):
        return False
    return True
