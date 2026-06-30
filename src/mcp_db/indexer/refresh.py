from __future__ import annotations

import hashlib
import threading

import structlog

from mcp_db.analyzer.parser import analysis_to_relationships, analysis_to_usages, analyze_sql
from mcp_db.analyzer.preprocessor import ParseFailure
from mcp_db.config import AppConfig, SourceConfig
from mcp_db.extractors.base import MetadataExtractor
from mcp_db.extractors.factory import get_extractor
from mcp_db.indexer.filters import should_index_object
from mcp_db.store.repository import MetadataRepository

logger = structlog.get_logger(__name__)

_refresh_lock = threading.Lock()
_refresh_running = False


def _hash_definition(defn: str | None) -> str | None:
    if defn is None:
        return None
    return hashlib.sha256(defn.encode("utf-8")).hexdigest()


def _get_extractor(source: SourceConfig) -> MetadataExtractor:
    return get_extractor(source)


def run_refresh(
    config: AppConfig,
    repo: MetadataRepository,
    *,
    source_name: str | None = None,
    full: bool = False,
) -> dict[str, str | int]:
    global _refresh_running

    if not _refresh_lock.acquire(blocking=False):
        return {"status": "conflict", "message": "Refresh already in progress"}

    try:
        _refresh_running = True
        sources = config.sources
        if source_name:
            sources = [s for s in sources if s.name == source_name]
            if not sources:
                return {"status": "error", "message": f"Source not found: {source_name}"}

        stats: dict[str, object] = {"sources": 0, "objects": 0, "errors": 0, "errors_detail": []}
        for source in sources:
            stats["sources"] += 1
            logger.info(
                "index_source_started",
                source=source.name,
                database=source.database,
                engine=source.engine,
            )
            try:
                count = _index_source(config, repo, source, full=full)
                stats["objects"] += count
                logger.info(
                    "index_source_completed",
                    source=source.name,
                    database=source.database,
                    objects=count,
                )
            except Exception as exc:  # noqa: BLE001
                stats["errors"] += 1
                errors_detail = stats["errors_detail"]
                assert isinstance(errors_detail, list)
                errors_detail.append(
                    {
                        "source": source.name,
                        "database": source.database,
                        "engine": source.engine,
                        "error": str(exc),
                    }
                )
                logger.exception(
                    "index_source_failed",
                    source=source.name,
                    database=source.database,
                    engine=source.engine,
                    error=str(exc),
                )
        return {"status": "ok", **stats}
    finally:
        _refresh_running = False
        _refresh_lock.release()


def is_refresh_running() -> bool:
    return _refresh_running


def _format_failed_fragment(frag: ParseFailure) -> dict[str, object]:
    return {
        "error": frag.error,
        "preview": frag.preview,
        "regex_tables": frag.regex_tables or None,
        "regex_execs": frag.regex_execs or None,
        "fallback_added": frag.fallback_added,
    }


def _format_failed_fragments(fragments: list[ParseFailure]) -> list[dict[str, object]] | None:
    if not fragments:
        return None
    return [_format_failed_fragment(f) for f in fragments]


def _resolve_case_sensitive(
    source: SourceConfig, extractor: MetadataExtractor
) -> tuple[str | None, bool]:
    override = source.options.case_sensitive.lower()
    if override == "true":
        return None, True
    if override == "false":
        return None, False
    if source.engine == "mssql" and hasattr(extractor, "fetch_collation_info"):
        return extractor.fetch_collation_info()  # type: ignore[attr-defined]
    return None, False


def _index_source(
    config: AppConfig,
    repo: MetadataRepository,
    source: SourceConfig,
    *,
    full: bool,
) -> int:
    extractor = _get_extractor(source)
    server_id = repo.upsert_source(source.name, source.engine, source.host)
    if full:
        repo.clear_source_data(server_id)

    extractor.connect()
    try:
        collation, case_sensitive = _resolve_case_sensitive(source, extractor)
        server_id = repo.upsert_source(
            source.name,
            source.engine,
            source.host,
            collation=collation,
            case_sensitive=case_sensitive,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("collation_detection_failed", source=source.name, error=str(exc))
        collation, case_sensitive = None, source.options.case_sensitive.lower() == "true"

    dialect = "tsql" if source.engine == "mssql" else "postgres"
    default_schema = source.options.default_schema
    count = 0
    skipped = 0
    pending_foreign_keys: list[tuple[int, list, str, str]] = []

    try:
        for obj in extractor.extract_objects():
            if not should_index_object(obj.schema_name, obj.object_name, config.indexer):
                skipped += 1
                continue

            definition_hash = _hash_definition(obj.definition)
            object_id = repo.upsert_object(
                server_id=server_id,
                database_name=obj.database_name,
                schema_name=obj.schema_name,
                object_name=obj.object_name,
                object_type=obj.object_type,
                definition=obj.definition,
                definition_hash=definition_hash,
            )
            repo.replace_columns(object_id, obj.columns)
            pending_foreign_keys.append(
                (object_id, obj.foreign_keys, obj.database_name, obj.schema_name)
            )

            if obj.definition:
                object_schema = (
                    obj.schema_name if dialect == "postgres" else default_schema
                )
                analysis = analyze_sql(
                    obj.definition,
                    dialect=dialect,
                    default_database=obj.database_name,
                    default_schema=object_schema,
                    case_sensitive=case_sensitive,
                )
                consumer_q = f"{source.name}/{obj.database_name}.{obj.schema_name}.{obj.object_name}"
                usages = analysis_to_usages(
                    analysis,
                    consumer_q,
                    obj.database_name,
                    object_schema,
                    case_sensitive=case_sensitive,
                )
                rels = analysis_to_relationships(
                    analysis,
                    consumer_q,
                    obj.database_name,
                    object_schema,
                    case_sensitive=case_sensitive,
                )
                repo.replace_usages(object_id, usages)
                repo.replace_relationships_for_source(object_id, rels)
                if analysis.errors:
                    has_extracted = bool(
                        analysis.table_usages or analysis.joins or analysis.exec_calls
                    )
                    if has_extracted:
                        logger.debug(
                            "parse_partial",
                            source=source.name,
                            database=obj.database_name,
                            object=consumer_q,
                            error_count=len(analysis.errors),
                            failed_fragments=_format_failed_fragments(analysis.failed_fragments),
                        )
                    else:
                        logger.warning(
                            "parse_errors",
                            source=source.name,
                            database=obj.database_name,
                            object=consumer_q,
                            errors=analysis.errors[:5],
                            failed_fragments=_format_failed_fragments(analysis.failed_fragments),
                        )
                elif analysis.failed_fragments:
                    for frag in analysis.failed_fragments:
                        logger.debug(
                            "parse_fragment_failed",
                            source=source.name,
                            database=obj.database_name,
                            object=consumer_q,
                            **_format_failed_fragment(frag),
                        )
            count += 1
    finally:
        extractor.close()

    for object_id, foreign_keys, database_name, schema_name in pending_foreign_keys:
        repo.replace_foreign_keys(
            object_id,
            foreign_keys,
            server_id=server_id,
            default_database=database_name,
            default_schema=schema_name,
        )

    repo.replace_catalog_relationships(server_id)
    if skipped:
        logger.info(
            "index_objects_skipped",
            source=source.name,
            skipped=skipped,
            patterns=config.indexer.exclude_object_patterns or None,
        )
    repo.set_source_indexed_at(server_id)
    return count
