# truenas-mcp

MCP server for managing TrueNAS SCALE 25.10.x.

Exposes a curated subset of the TrueNAS JSON-RPC 2.0 API as MCP tools and resources. Scope: Storage (pools, datasets, snapshots, replication), Sharing (NFS, SMB, iSCSI, NVMe-oF), System (info, network, services, users, certs, updates).

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- A TrueNAS SCALE 25.10.x host with an API key

## Install

```bash
uv sync
```

## Configure

Required env vars:

| Var | Example |
|-----|---------|
| `TRUENAS_URL` | `wss://nas.example.com/api/current` |
| `TRUENAS_API_KEY` | `1-XXXXXXXXXXXXXX...` |
| `TRUENAS_USERNAME` | `root` (default) |
| `TRUENAS_ALLOW_WRITE` | `1` to expose mutating tools |
| `TRUENAS_VERIFY_TLS` | `0` for self-signed (warns at startup) |

## Run — stdio (Claude Desktop, Claude Code)

```bash
uv run truenas-mcp
```

### Claude Desktop config

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "truenas": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/truenas-mcp", "run", "truenas-mcp"],
      "env": {
        "TRUENAS_URL": "wss://nas.example.com/api/current",
        "TRUENAS_API_KEY": "1-..."
      }
    }
  }
}
```

### Claude Code

Add to your project's `.mcp.json` (or run `claude mcp add`):

```json
{
  "mcpServers": {
    "truenas": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "truenas-mcp"],
      "env": {
        "TRUENAS_URL": "wss://nas.example.com/api/current",
        "TRUENAS_API_KEY": "1-..."
      }
    }
  }
}
```

## Run — HTTP (remote agents)

```bash
uv run truenas-mcp-http   # streamable-http on :8000
```

The HTTP transport has **no built-in authentication**. Always front it with a reverse proxy that enforces auth before exposing it beyond localhost.

### Traefik recipe (ForwardAuth + TLS)

```yaml
# docker-compose.yml fragment
services:
  truenas-mcp:
    image: ghcr.io/astral-sh/uv:python3.13-bookworm
    working_dir: /app
    volumes:
      - ./:/app
    command: ["uv", "run", "truenas-mcp-http"]
    environment:
      TRUENAS_URL: wss://nas.example.com/api/current
      TRUENAS_API_KEY: ${TRUENAS_API_KEY}
      TRUENAS_MCP_HOST: 0.0.0.0
      TRUENAS_MCP_PORT: "8000"
    labels:
      - traefik.enable=true
      - traefik.http.routers.truenas-mcp.rule=Host(`mcp.example.com`)
      - traefik.http.routers.truenas-mcp.tls=true
      - traefik.http.routers.truenas-mcp.middlewares=mcp-auth
      - traefik.http.middlewares.mcp-auth.forwardauth.address=http://oauth-proxy:4180/oauth2/auth
      - traefik.http.services.truenas-mcp.loadbalancer.server.port=8000
```

## Development

```bash
uv run pytest                                        # unit tests
TRUENAS_INTEGRATION=1 uv run pytest -m integration   # live smoke
uv run ruff check . && uv run ruff format .
uv run mypy src
```

## License

MIT
