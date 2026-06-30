from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from mcp.server.fastmcp import FastMCP

from mcp_db.config import LoggingConfig
from mcp_db.logging_config import setup_logging
from mcp_db.tool_call_logging import _prepare_arguments, install_debug_tool_call_logging


@pytest.mark.asyncio
async def test_debug_tool_call_logs_arguments(tmp_path: Path) -> None:
    log_file = tmp_path / "mcp.log"
    setup_logging(
        verbose=True,
        logging_config=LoggingConfig(file=str(log_file), console=False, rotate_count=3),
    )

    mcp = FastMCP("test")
    install_debug_tool_call_logging(mcp)

    @mcp.tool()
    def echo(query: str, limit: int = 10) -> str:
        return json.dumps({"query": query, "limit": limit})

    result = await mcp.call_tool("echo", {"query": "orders", "limit": 5})
    for handler in logging.getLogger().handlers:
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert '"event": "mcp_tool_call"' in content
    assert '"tool": "echo"' in content
    assert '"query": "orders"' in content
    assert '"event": "mcp_tool_call_done"' in content
    assert result is not None


@pytest.mark.asyncio
async def test_info_level_does_not_log_tool_arguments(tmp_path: Path) -> None:
    log_file = tmp_path / "mcp-info.log"
    setup_logging(
        logging_config=LoggingConfig(
            file=str(log_file),
            console=False,
            rotate_count=3,
            level="info",
        ),
    )

    mcp = FastMCP("test")
    install_debug_tool_call_logging(mcp)

    @mcp.tool()
    def hidden(value: str) -> str:
        return value

    await mcp.call_tool("hidden", {"value": "secret"})
    for handler in logging.getLogger().handlers:
        handler.flush()

    content = log_file.read_text(encoding="utf-8")
    assert "mcp_tool_call" not in content
    assert "secret" not in content


def test_prepare_arguments_truncates_long_sql() -> None:
    long_sql = "SELECT " + "x" * 40_000
    prepared = _prepare_arguments({"sql": long_sql})
    assert isinstance(prepared["sql"], str)
    assert "chars total" in prepared["sql"]
    assert len(prepared["sql"]) < 40_000
