from __future__ import annotations

import click

from mcp_db.config import load_config
from mcp_db.indexer.refresh import run_refresh
from mcp_db.logging_config import setup_logging
from mcp_db.server import run_server
from mcp_db.store import create_repository


@click.group()
def main() -> None:
    """MCP server for corporate database metadata."""


@main.command()
@click.option("--config", "config_path", default=None, help="Path to config YAML")
@click.option("--host", default=None, help="Override server host")
@click.option("--port", default=None, type=int, help="Override server port")
@click.option(
    "--transport",
    type=click.Choice(["stdio", "sse", "streamable-http"]),
    default=None,
)
@click.option("--console", is_flag=True, help="Also log to console (stderr)")
@click.option("--verbose", is_flag=True, help="Debug log level")
def serve(
    config_path: str | None,
    host: str | None,
    port: int | None,
    transport: str | None,
    console: bool,
    verbose: bool,
) -> None:
    """Start MCP server."""
    config = load_config(config_path)
    setup_logging(verbose=verbose, logging_config=config.logging, console=console or None)
    if host:
        config.server.host = host
    if port:
        config.server.port = port
    if transport:
        config.server.transport = transport
    run_server(config)


@main.command()
@click.option("--config", "config_path", default=None, help="Path to config YAML")
@click.option("--source", default=None, help="Index only this source name")
@click.option("--full", is_flag=True, help="Full re-index")
@click.option("--verbose", is_flag=True, help="Verbose logging")
@click.option("--console", is_flag=True, help="Also log to console (stderr)")
def refresh(
    config_path: str | None,
    source: str | None,
    full: bool,
    verbose: bool,
    console: bool,
) -> None:
    """Index metadata from configured sources into metadata store."""
    config = load_config(config_path)
    setup_logging(verbose=verbose, logging_config=config.logging, console=console or None)
    repo = create_repository(config)
    try:
        result = run_refresh(config, repo, source_name=source, full=full)
        click.echo(result)
        if result.get("status") == "conflict":
            raise SystemExit(409)
        if result.get("status") == "error":
            raise SystemExit(1)
    finally:
        repo.close()


if __name__ == "__main__":
    main()
