from __future__ import annotations

from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings


class StaticTokenVerifier:
    """Simple bearer token check for LAN deployments."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def verify_token(self, token: str) -> AccessToken | None:
        if not self._api_key:
            return AccessToken(token=token, client_id="anonymous", scopes=[])
        if token == self._api_key:
            return AccessToken(token=token, client_id="mcp-db-client", scopes=["mcp"])
        return None


def build_auth_settings(host: str, port: int) -> AuthSettings:
    """Minimal OAuth metadata for static bearer-token auth (MCP SDK requirement)."""
    display_host = host if host not in ("0.0.0.0", "::") else "127.0.0.1"
    base = f"http://{display_host}:{port}"
    return AuthSettings(
        issuer_url=base,
        resource_server_url=f"{base}/mcp",
    )
