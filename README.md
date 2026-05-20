# truenas-mcp

MCP server for managing TrueNAS SCALE 25.10.x.

Exposes a curated subset of the TrueNAS JSON-RPC 2.0 API as MCP tools and resources. Scope: Storage (pools, datasets, snapshots, replication), Sharing (NFS, SMB, iSCSI, NVMe-oF), System (info, network, services, users, certs, updates).

## Status

Skeleton. Implementation tracked in `docs/superpowers/specs/2026-05-20-truenas-mcp-design.md`.

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- A TrueNAS SCALE 25.10.x host with an API key

## Quickstart

```bash
uv sync

export TRUENAS_URL=wss://nas.example.com/websocket
export TRUENAS_API_KEY=...   # create one in the TrueNAS UI

uv run truenas-mcp                 # stdio (Claude Desktop / Code)
uv run truenas-mcp-http            # streamable-http on :8000
```

## Environment

See [CLAUDE.md](CLAUDE.md) for the full env reference. Minimum: `TRUENAS_URL`, `TRUENAS_API_KEY`. Set `TRUENAS_ALLOW_WRITE=1` to expose mutating tools.

## Security note

The HTTP transport has no built-in authentication. Always front it with a reverse proxy that enforces auth (e.g. Traefik ForwardAuth) before exposing it beyond localhost.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format .
uv run mypy src
```

## License

MIT
