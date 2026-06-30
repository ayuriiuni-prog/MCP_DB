# Deployment

## Server (LAN)

1. Copy `config/config.example.yaml` to `config/config.yaml`.
2. Copy `.env.example` to `.env` in the project root and fill in secrets.
3. Install: `pip install -e .`
4. Index: `python -m mcp_db refresh --verbose`
5. Serve: `python -m mcp_db serve`

Server listens on `http://0.0.0.0:8765` by default.

## Docker (Linux)

```bash
docker compose -f docker/docker-compose.yml up -d
docker compose exec mcp-db python -m mcp_db refresh
```

## Windows

Requires ODBC Driver 17 or 18 for SQL Server for MS SQL sources.

## Metadata store

- Development: SQLite (`./data/metadata.db`)
- Production LAN: PostgreSQL (recommended)
