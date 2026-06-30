# Cursor MCP setup

## Remote server (recommended)

On each developer machine, add to `.cursor/mcp.json` or Cursor Settings → MCP:

```json
{
  "mcpServers": {
    "corp-db-metadata": {
      "url": "http://mcp-db-server.corp.local:8765/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_API_KEY"
      }
    }
  }
}
```

If Streamable HTTP is unavailable, try SSE:

```json
{
  "mcpServers": {
    "corp-db-metadata": {
      "url": "http://mcp-db-server.corp.local:8765/sse"
    }
  }
}
```

## Local development (stdio)

```json
{
  "mcpServers": {
    "corp-db-metadata-dev": {
      "command": "C:\\Work\\Python\\Cursor\\MCP_DB\\.venv311\\Scripts\\python.exe",
      "args": ["-m", "mcp_db", "serve", "--transport", "stdio"],
      "env": {
        "MCP_DB_CONFIG": "C:\\Work\\Python\\Cursor\\MCP_DB\\config\\config.yaml"
      }
    }
  }
}
```

## Health check

`GET http://mcp-db-server:8765/health`

## Notes

- Corporate DB passwords stay on the MCP server only.
- Run `refresh` on the server before expecting relationship data.
- API key is set via `MCP_DB_API_KEY` or `server.api_key` in config.
