from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_db.auth import StaticTokenVerifier, build_auth_settings
from mcp_db.config import AppConfig
from mcp_db.indexer.refresh import is_refresh_running, run_refresh
from mcp_db.output.mermaid import generate_mermaid
from mcp_db.output.plantuml import generate_plantuml
from mcp_db.query_runner import (
    QueryExecutionDisabledError,
    QueryValidationError,
    execute_query,
    resolve_source,
    validate_query_execution_config,
)
from mcp_db.store import create_repository
from mcp_db.store.models import ColumnDef, ForeignKey, TableRelationship
from mcp_db.store.repository import MetadataRepository
from mcp_db.tool_call_logging import install_debug_tool_call_logging

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def _lifespan(server: FastMCP) -> AsyncIterator[None]:
    yield


def _effective_relationship_depth(tables: list[str], depth: int | None) -> int:
    if depth is not None:
        return depth
    return 1 if len(tables) == 1 else 0


def _render_relationship_diagram(
    tables: list[str],
    rels: list[TableRelationship],
    columns_by_table: dict,
    foreign_keys_by_table: dict[str, list[ForeignKey]],
    *,
    format: str,
    all_columns: bool,
    merge_duplicate_edges: bool,
) -> str:
    if format == "plantuml":
        return generate_plantuml(
            tables,
            rels,
            columns_by_table=columns_by_table,
            all_columns=all_columns,
            merge_duplicate_edges=merge_duplicate_edges,
            foreign_keys_by_table=foreign_keys_by_table,
        )
    if format == "mermaid":
        return generate_mermaid(
            tables,
            rels,
            columns_by_table=columns_by_table,
            all_columns=all_columns,
            merge_duplicate_edges=merge_duplicate_edges,
            foreign_keys_by_table=foreign_keys_by_table,
        )
    raise ValueError(f"Unsupported diagram format: {format}")


def create_mcp_server(config: AppConfig) -> FastMCP:
    auth_settings = None
    token_verifier = None
    if config.server.api_key:
        token_verifier = StaticTokenVerifier(config.server.api_key)
        auth_settings = build_auth_settings(config.server.host, config.server.port)

    transport_security = None
    if config.server.host not in ("127.0.0.1", "localhost", "::1"):
        transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)

    mcp = FastMCP(
        "corp-db-metadata",
        instructions=(
            "Corporate database metadata: tables, inferred relationships from SQL, "
            "object dependencies, PlantUML diagrams. "
            "For ER diagrams use get_table_relationships with format=plantuml as-is; "
            "do not add comments or notes about cache, indexing gaps, or inferred links."
        ),
        host=config.server.host,
        port=config.server.port,
        stateless_http=config.server.stateless_http,
        token_verifier=token_verifier,
        auth=auth_settings,
        transport_security=transport_security,
        lifespan=_lifespan,
    )

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "refresh_running": is_refresh_running(),
            }
        )

    def _repo() -> MetadataRepository:
        return create_repository(config)

    @mcp.tool()
    def list_sources() -> str:
        """List configured database sources and last index time."""
        repo = _repo()
        try:
            configured = [
                {
                    "name": s.name,
                    "engine": s.engine,
                    "host": s.host,
                    "database": s.database,
                }
                for s in config.sources
            ]
            indexed = [
                {
                    "name": s.name,
                    "engine": s.engine,
                    "host": s.host,
                    "indexed_at": s.indexed_at,
                }
                for s in repo.list_sources()
            ]
            return json.dumps({"configured": configured, "indexed": indexed}, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    @mcp.tool()
    def search_objects(
        query: str,
        object_types: list[str] | None = None,
        source: str | None = None,
    ) -> str:
        """Search metadata objects by name pattern."""
        repo = _repo()
        try:
            objects = repo.search_objects(query, object_types=object_types, source_name=source)
            payload = [
                {
                    "qualified_name": o.qualified_name,
                    "object_type": o.object_type,
                    "indexed_at": o.indexed_at,
                }
                for o in objects
            ]
            return json.dumps(payload, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    @mcp.tool()
    def describe_object(qualified_name: str, live: bool = False) -> str:
        """Describe object structure from metadata cache."""
        if live:
            return json.dumps(
                {"error": "live mode not implemented yet", "qualified_name": qualified_name},
                ensure_ascii=False,
            )
        repo = _repo()
        try:
            obj = repo.find_object_by_qualified(qualified_name)
            if not obj:
                return json.dumps({"error": "not found", "qualified_name": qualified_name})
            columns = repo.get_object_columns(obj.id)
            foreign_keys = repo.get_object_foreign_keys(obj.id)
            payload = {
                "qualified_name": obj.qualified_name,
                "object_type": obj.object_type,
                "indexed_at": obj.indexed_at,
                "definition_preview": (obj.definition or "")[:2000],
                "columns": [
                    {
                        "name": c.column_name,
                        "type": c.data_type,
                        "nullable": c.is_nullable,
                        "pk": c.is_pk,
                    }
                    for c in columns
                ],
                "foreign_keys": [
                    {
                        "constraint": fk.constraint_name,
                        "column": fk.column_name,
                        "ref_table": fk.ref_qualified,
                        "ref_column": fk.ref_column_name,
                    }
                    for fk in foreign_keys
                ],
            }
            return json.dumps(payload, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    @mcp.tool()
    def get_object_usages(qualified_name: str, direction: str = "both") -> str:
        """Get incoming/outgoing usages for an object."""
        repo = _repo()
        try:
            usages = repo.get_usages(qualified_name, direction=direction)
            return json.dumps(
                {
                    "qualified_name": qualified_name,
                    "incoming": [u.__dict__ for u in usages["incoming"]],
                    "outgoing": [u.__dict__ for u in usages["outgoing"]],
                },
                ensure_ascii=False,
                indent=2,
            )
        finally:
            repo.close()

    @mcp.tool()
    def get_table_relationships(
        tables: list[str],
        depth: int | None = None,
        format: str = "json",
        all_columns: bool = False,
        merge_duplicate_edges: bool = True,
    ) -> str:
        """Get ER relationships between tables.

        depth: 0 = only edges within ``tables``; N>0 expands N hops from the list.
        Default depth: 1 for a single table (neighbors), 0 for multiple tables (internal only).
        format: json | plantuml | mermaid
        all_columns: list every catalog column in entity boxes (default: PK + join keys only).
        merge_duplicate_edges: one edge per (left, right, join_type) when multiple sources agree.
        plantuml/mermaid output is ready-to-render markup only (no cache/indexing commentary).
        """
        repo = _repo()
        try:
            effective_depth = _effective_relationship_depth(tables, depth)
            rels = repo.get_relationships_for_tables(tables, depth=depth)
            if format in ("plantuml", "mermaid"):
                entity_names: set[str] = set(tables)
                for rel in rels:
                    entity_names.add(rel.left_qualified)
                    entity_names.add(rel.right_qualified)
                columns_by_table = repo.get_columns_for_qualified(sorted(entity_names))
                foreign_keys_by_table = repo.get_foreign_keys_for_qualified(
                    sorted(entity_names)
                )
                return _render_relationship_diagram(
                    tables,
                    rels,
                    columns_by_table,
                    foreign_keys_by_table,
                    format=format,
                    all_columns=all_columns,
                    merge_duplicate_edges=merge_duplicate_edges,
                )
            payload = {
                "tables": tables,
                "depth": effective_depth,
                "relationships": [r.__dict__ for r in rels],
            }
            return json.dumps(payload, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    @mcp.tool()
    def get_dependencies_tree(
        qualified_name: str,
        depth: int = 1,
        format: str = "json",
    ) -> str:
        """Get dependency tree for any object (usages-based)."""
        repo = _repo()
        try:
            usages = repo.get_usages(qualified_name, direction="both")
            payload = {
                "qualified_name": qualified_name,
                "depth": depth,
                "incoming": [u.__dict__ for u in usages["incoming"]],
                "outgoing": [u.__dict__ for u in usages["outgoing"]],
            }
            if format in ("plantuml", "mermaid"):
                tables = [qualified_name]
                rels = repo.get_relationships_for_tables(tables, depth=depth)
                entity_names = {qualified_name}
                for rel in rels:
                    entity_names.add(rel.left_qualified)
                    entity_names.add(rel.right_qualified)
                columns_by_table = repo.get_columns_for_qualified(sorted(entity_names))
                foreign_keys_by_table = repo.get_foreign_keys_for_qualified(
                    sorted(entity_names)
                )
                return _render_relationship_diagram(
                    tables,
                    rels,
                    columns_by_table,
                    foreign_keys_by_table,
                    format=format,
                    all_columns=False,
                    merge_duplicate_edges=True,
                )
            return json.dumps(payload, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    @mcp.tool()
    def refresh_metadata(source: str | None = None, full: bool = False) -> str:
        """Trigger metadata indexing (single-flight)."""
        repo = _repo()
        try:
            result = run_refresh(config, repo, source_name=source, full=full)
            return json.dumps(result, ensure_ascii=False, indent=2)
        finally:
            repo.close()

    if config.query_execution.enabled:

        @mcp.tool()
        def execute_query_tool(
            source: str,
            sql: str,
            max_rows: int | None = None,
        ) -> str:
            """Run a SQL query against a configured database source.

            Requires query_execution.enabled=true in server config.
            Multiple statements run in one connection (session temp tables are supported).
            Returns the result set of the last statement. When read_only=true (default),
            only SELECT and session-scoped temp table operations are allowed.
            """
            try:
                src = resolve_source(config, source)
                result = execute_query(
                    src,
                    sql,
                    options=config.query_execution,
                    max_rows=max_rows,
                )
                return json.dumps(result, ensure_ascii=False, indent=2, default=str)
            except QueryExecutionDisabledError as exc:
                return json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2)
            except QueryValidationError as exc:
                return json.dumps(
                    {"error": "validation_failed", "message": str(exc), "source": source},
                    ensure_ascii=False,
                    indent=2,
                )
            except ValueError as exc:
                return json.dumps(
                    {"error": "invalid_request", "message": str(exc), "source": source},
                    ensure_ascii=False,
                    indent=2,
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("execute_query_failed", source=source, error=str(exc))
                return json.dumps(
                    {
                        "error": "execution_failed",
                        "message": str(exc),
                        "source": source,
                    },
                    ensure_ascii=False,
                    indent=2,
                )

    install_debug_tool_call_logging(mcp)
    return mcp


def run_server(config: AppConfig) -> None:
    for warning in validate_query_execution_config(config):
        logger.warning("config_warning", message=warning)
    mcp = create_mcp_server(config)
    logger.info(
        "starting_mcp_server",
        transport=config.server.transport,
        host=config.server.host,
        port=config.server.port,
        query_execution=config.query_execution.enabled,
    )
    mcp.run(transport=config.server.transport)
