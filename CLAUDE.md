# truenas-mcp

MCP server for managing TrueNAS SCALE 25.10.x. Exposes a curated subset of the TrueNAS JSON-RPC 2.0 API as MCP tools and resources.

## Stack

- Python 3.13, uv-managed (no pip / no venv activation — use `uv run`)
- FastMCP 3.2+ (`/prefecthq/fastmcp`)
- `websockets` for the TrueNAS WS client
- `pydantic` v2 + `pydantic-settings` for inputs and env config
- `structlog` for stderr-only logs (stdout reserved for stdio transport)
- `pytest`, `pytest-asyncio`, `respx`/custom fake-ws for tests
- `ruff` (format + lint), `mypy --strict`

## Scope (v1)

In-scope TrueNAS domains:

- Storage: pools, datasets, snapshots, replication, disks
- Sharing: NFS, SMB, iSCSI, NVMe-oF
- System: system info, network, services, users, certs, updates, api_keys

Out of scope (deferred): VMs, virt instances, apps/catalog/docker, event subscriptions, 2FA, multi-host federation.

## Layout

```
src/truenas_mcp/
  server.py        # FastMCP instance, lifespan, run_stdio / run_http entry points
  config.py        # Settings (pydantic-settings)
  client.py        # TrueNASClient: WS, auth, call(), call_job(), reconnect
  errors.py        # AuthError, ValidationError, TrueNASError -> ToolError boundary
  query.py         # QueryFilter / QueryOptions Pydantic models for *.query
  domains/
    storage.py     # pool / dataset / snapshot / replication / disk tools
    sharing.py     # nfs / smb / iscsi / nvmet tools
    system.py      # info / network / service / user / cert / update tools
  resources.py     # truenas://system/info, truenas://pools, truenas://datasets/{pool}
tests/
  unit/  integration/
docs/
  superpowers/specs/   # design docs (source of truth for architecture)
truenas-v25.10.2-docs/ # vendored TrueNAS API reference (read-only)
```

## Tool registration

- Tool inputs: a single Pydantic model parameter per tool. FastMCP autogenerates the JSON schema.
- Tools are `async` and pull the shared client from `ctx.lifespan_context["client"]`.
- Mutating tools register **conditionally** at startup, only when `TRUENAS_ALLOW_WRITE=1`. When disabled they do not appear in the manifest at all — agents cannot see or call them.
- Errors: raise `fastmcp.exceptions.ToolError` at the tool boundary. Map TrueNAS JSON-RPC error codes inside `client.py`.

## Transports

- `truenas-mcp` → stdio (default — Claude Desktop / Code / agents over local IPC).
- `truenas-mcp-http` → `streamable-http` on `0.0.0.0:8000` (modern MCP HTTP). SSE available via `TRUENAS_MCP_TRANSPORT=sse`.
- The HTTP entry has **no built-in auth**. Always behind Traefik / ForwardAuth in production. Do not expose raw beyond localhost.

## Env config

| Var | Required | Default | Purpose |
|-----|----------|---------|---------|
| `TRUENAS_URL` | yes | — | e.g. `wss://nas.example.com/api/current` (25.10 JSON-RPC endpoint — **not** `/websocket`, which routes to the legacy DDP protocol) |
| `TRUENAS_API_KEY` | yes | — | TrueNAS API key (created via UI or `api_key.create`) |
| `TRUENAS_USERNAME` | no | `root` | Account used for `auth.login_with_api_key` |
| `TRUENAS_ALLOW_WRITE` | no | `0` | Set to `1` to register mutating tools |
| `TRUENAS_VERIFY_TLS` | no | `1` | Set to `0` for self-signed certs (logs a warning) |
| `TRUENAS_MCP_TRANSPORT` | no | `streamable-http` | `streamable-http` or `sse` (HTTP entry only) |
| `TRUENAS_MCP_HOST` | no | `0.0.0.0` | HTTP bind host |
| `TRUENAS_MCP_PORT` | no | `8000` | HTTP bind port |
| `LOG_LEVEL` | no | `INFO` | structlog level |

## Run

```bash
uv sync
uv run truenas-mcp                 # stdio
uv run truenas-mcp-http            # streamable-http on :8000
uv run pytest                      # tests
uv run ruff check . && uv run ruff format .
uv run mypy src
```

## TrueNAS API reference

Local docs at `truenas-v25.10.2-docs/`. Index entry: `index.html`. Key references:

- `jsonrpc.html` — transport (JSON-RPC 2.0 over WebSocket at `/websocket`)
- `query_methods.html` — shared `*.query` DSL (filters + options)
- `jobs.html` — async ops (`core.job_wait`)
- `api_events.html` — event subscriptions (not used in v1)
- `api_methods.html` — full method index

Do not scan the entire vendored docs tree. Read only the specific method page when designing or modifying a tool.

## Conventions

- All filesystem changes via uv-managed deps. No global pip.
- No comments in code unless explicitly justified (per global rules).
- Immutable Pydantic models (`model_config = ConfigDict(frozen=True)`) for inputs.
- One tool = one TrueNAS operation. Do not bundle unrelated calls into a single tool.
- Stdout is **only** for the MCP stdio transport. All logging goes to stderr via `structlog`. Never `print()`.
- Tests must not hit a real TrueNAS by default. Integration tests gated by `TRUENAS_INTEGRATION=1`.

## Design docs

Architecture spec: `docs/superpowers/specs/2026-05-20-truenas-mcp-design.md`. Update this file when scope or layout changes.
