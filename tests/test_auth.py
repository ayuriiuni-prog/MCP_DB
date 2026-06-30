from __future__ import annotations

from mcp_db.auth import build_auth_settings
from mcp_db.config import AppConfig, ServerConfig
from mcp_db.server import create_mcp_server


def test_build_auth_settings_for_wildcard_host() -> None:
    settings = build_auth_settings("0.0.0.0", 8765)
    assert str(settings.issuer_url) == "http://127.0.0.1:8765/"
    assert str(settings.resource_server_url) == "http://127.0.0.1:8765/mcp"


def test_create_mcp_server_with_api_key() -> None:
    config = AppConfig(server=ServerConfig(api_key="test-secret", host="127.0.0.1", port=9999))
    mcp = create_mcp_server(config)
    assert mcp is not None


def test_create_mcp_server_without_api_key() -> None:
    config = AppConfig(server=ServerConfig(api_key="", host="127.0.0.1", port=9999))
    mcp = create_mcp_server(config)
    assert mcp is not None
