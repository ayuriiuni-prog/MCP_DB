from __future__ import annotations

import logging
import time
from typing import Any

import structlog
from mcp.server.fastmcp import FastMCP

logger = structlog.get_logger(__name__)

_LOG_VALUE_MAX_LEN = 32_768


def _debug_enabled() -> bool:
    return logging.getLogger().isEnabledFor(logging.DEBUG)


def _prepare_log_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if len(value) <= _LOG_VALUE_MAX_LEN:
            return value
        return f"{value[:_LOG_VALUE_MAX_LEN]}... ({len(value)} chars total)"
    if isinstance(value, dict):
        return {str(k): _prepare_log_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_prepare_log_value(item) for item in value]
    return str(value)


def _prepare_arguments(arguments: dict[str, Any] | None) -> dict[str, Any]:
    if not arguments:
        return {}
    return {str(k): _prepare_log_value(v) for k, v in arguments.items()}


def install_debug_tool_call_logging(mcp: FastMCP) -> None:
    """Log MCP tool name and arguments when the server log level is DEBUG."""

    original_call_tool = mcp.call_tool

    async def call_tool_with_logging(
        name: str,
        arguments: dict[str, Any],
    ) -> Any:
        if _debug_enabled():
            logger.debug(
                "mcp_tool_call",
                tool=name,
                arguments=_prepare_arguments(arguments),
            )
        started = time.perf_counter()
        try:
            return await original_call_tool(name, arguments)
        finally:
            if _debug_enabled():
                elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.debug(
                    "mcp_tool_call_done",
                    tool=name,
                    duration_ms=elapsed_ms,
                )

    mcp.call_tool = call_tool_with_logging  # type: ignore[method-assign]
