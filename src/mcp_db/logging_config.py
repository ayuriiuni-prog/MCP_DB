from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

import structlog

from mcp_db.config import LoggingConfig

_CONFIGURED = False


def _resolve_level(verbose: bool, level_name: str) -> int:
    if verbose:
        return logging.DEBUG
    normalized = level_name.strip().lower()
    return {
        "debug": logging.DEBUG,
        "info": logging.INFO,
        "warning": logging.WARNING,
        "error": logging.ERROR,
        "critical": logging.CRITICAL,
    }.get(normalized, logging.INFO)


def setup_logging(
    *,
    verbose: bool = False,
    logging_config: LoggingConfig | None = None,
    console: bool | None = None,
) -> None:
    global _CONFIGURED

    cfg = logging_config or LoggingConfig()
    use_console = cfg.console if console is None else console
    level = _resolve_level(verbose, cfg.level)

    shared_pre_chain: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared_pre_chain,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    root = logging.getLogger()
    if _CONFIGURED:
        root.handlers.clear()
    root.setLevel(level)

    handlers: list[logging.Handler] = []

    if cfg.file:
        log_path = Path(cfg.file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=cfg.max_bytes,
            backupCount=cfg.rotate_count,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                foreign_pre_chain=shared_pre_chain,
                processors=[
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.processors.JSONRenderer(),
                ],
            )
        )
        handlers.append(file_handler)

    if use_console:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setLevel(level)
        console_handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                foreign_pre_chain=shared_pre_chain,
                processors=[
                    structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                    structlog.dev.ConsoleRenderer(),
                ],
            )
        )
        handlers.append(console_handler)

    if not handlers:
        handlers.append(logging.NullHandler())

    for handler in handlers:
        root.addHandler(handler)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access", "mcp"):
        logging.getLogger(logger_name).setLevel(level)

    _CONFIGURED = True
