# truenas-mcp — Architecture Design

Status: approved (2026-05-20)
Author: Nicolas Gras
Target: TrueNAS SCALE 25.10.x

## 1. Goal

Build a Python MCP server that exposes a curated subset of the TrueNAS SCALE JSON-RPC 2.0 API as MCP tools and resources, suitable for local agent use (Claude Desktop / Code) and remote agent use behind a reverse proxy.

Non-goals: replicate the full ~800-method TrueNAS surface, manage VMs / apps / containers, expose event subscriptions, replace the TrueNAS UI.

## 2. Constraints and decisions

- Domains in scope: **Storage**, **Sharing**, **System** only.
- Auth: **API key only**, via `auth.login_with_api_key`.
- Mutations: **read-only by default**; write tools registered only when `TRUENAS_ALLOW_WRITE=1`.
- Transports: **stdio** and **streamable-http** (SSE optional).
- Stack: Python 3.13, FastMCP 3.2+, uv, websockets, pydantic v2.
- Stdout reserved for stdio MCP frames; all logging on stderr.

## 3. External surface (TrueNAS)

Confirmed from `truenas-v25.10.2-docs/`:

- Transport: JSON-RPC 2.0 over WebSocket at `/websocket`. No HTTP API for persistent calls.
- Auth: client connects → calls `auth.login_with_api_key(username, api_key)` → session established for the WS lifetime. Disconnection drops the session; reconnect must re-auth.
- Query DSL: every `*.query` accepts `(filters: list[[field, op, value]], options: {limit, offset, order_by, count, get, extra})`. Operators: `=, !=, >, <, >=, <=, ~, in, nin, rin`.
- Jobs: methods that return long-running work return an integer job id. Poll via `core.job_wait(job_id, timeout)`. Job result: `{state: RUNNING|SUCCESS|FAILED|ABORTED, progress, exc_info}`.
- Errors: `{jsonrpc, error: {code, message, data}, id}`. Codes: standard JSON-RPC plus domain range `-32000..-32099` (e.g. `-32001` auth, `-32002` validation).
- Method counts (scoped domains): storage ~35, sharing ~30, system ~40.

Gotchas: WS reconnect is client-responsibility; some methods (`pool.expand`, replication runs, dataset operations) are job-only; API key privileges must include all required scopes.

## 4. MCP surface (v1)

Curated, not 1:1 with TrueNAS methods. ~17 read tools + ~12 write tools + 3 resources.

### Tools — always exposed (read-only)

| Tool | TrueNAS method(s) | Notes |
|------|-------------------|-------|
| `list_pools` | `pool.query` | Accepts QueryFilter/QueryOptions |
| `get_pool` | `pool.get_instance` | By id or name |
| `list_datasets` | `pool.dataset.query` | Optional pool filter |
| `get_dataset` | `pool.dataset.get_instance` | By path |
| `list_snapshots` | `pool.snapshot.query` | Optional dataset filter |
| `list_replication_tasks` | `replication.query` | |
| `list_disks` | `disk.query` | |
| `list_nfs_shares` | `sharing.nfs.query` | |
| `list_smb_shares` | `sharing.smb.query` | |
| `list_iscsi_targets` | `iscsi.target.query` | |
| `list_nvmet_subsystems` | `nvmet.subsys.query` | |
| `get_system_info` | `system.info` | |
| `get_network_config` | `network.configuration.config` | |
| `list_services` | `service.query` | |
| `list_users` | `user.query` | |
| `list_certificates` | `certificate.query` | |
| `get_update_status` | `update.status` | |

### Tools — gated by `TRUENAS_ALLOW_WRITE=1`

| Tool | TrueNAS method(s) | Job? |
|------|-------------------|------|
| `create_dataset` | `pool.dataset.create` | sync |
| `delete_dataset` | `pool.dataset.delete` | job |
| `create_snapshot` | `pool.snapshot.create` | sync |
| `delete_snapshot` | `pool.snapshot.delete` | sync |
| `run_replication` | `replication.run` | job |
| `create_nfs_share` | `sharing.nfs.create` | sync |
| `delete_nfs_share` | `sharing.nfs.delete` | sync |
| `create_smb_share` | `sharing.smb.create` | sync |
| `delete_smb_share` | `sharing.smb.delete` | sync |
| `start_service` | `service.start` | job |
| `stop_service` | `service.stop` | job |
| `restart_service` | `service.restart` | job |

### Resources

- `truenas://system/info` — `system.info` snapshot
- `truenas://pools` — pool list
- `truenas://datasets/{pool}` — dataset tree for a pool

Rationale: stable, parameter-free or single-param read data that an MCP client can fetch and cache cheaply.

## 5. Internal architecture

### 5.1 Module layout

```
src/truenas_mcp/
  __init__.py
  server.py     # FastMCP instance, lifespan, run_stdio, run_http
  config.py     # Settings (pydantic-settings)
  client.py     # TrueNASClient
  errors.py     # Exception hierarchy + ToolError mapping helper
  query.py      # QueryFilter, QueryOptions
  domains/
    __init__.py
    storage.py
    sharing.py
    system.py
  resources.py
```

Each `domains/*.py` exposes a `register(mcp, *, allow_write: bool)` function that the server module calls during startup. This keeps the conditional write-tool registration localized.

### 5.2 TrueNASClient

```python
class TrueNASClient:
    def __init__(self, url: str, api_key: str, *, username: str = "root",
                 verify_tls: bool = True): ...

    async def connect(self) -> None: ...
    async def close(self) -> None: ...

    async def call(self, method: str, params: list | dict | None = None,
                   *, timeout: float = 30.0) -> Any: ...
    async def call_job(self, method: str, params: list | dict | None = None,
                       *, job_timeout: float = 300.0) -> Any: ...
    async def query(self, method: str, filters: list, options: dict) -> Any: ...
```

Behaviours:
- Single shared WebSocket. Background task receives frames and routes them to per-call `Future`s keyed by JSON-RPC id.
- On connect: WS upgrade → `auth.login_with_api_key(username, api_key)` → store session marker.
- On `call`: emit JSON-RPC request, await matching response, raise mapped exception on error.
- On `call_job`: invoke method, if response is an int job id then poll `core.job_wait` until terminal state or `job_timeout`.
- Reconnect: on unexpected close, attempt exponential backoff (1s, 2s, 4s, max 30s). In-flight calls get a single retry after successful reconnect, otherwise fail.
- TLS verification on by default; disabling logs a warning at startup.

### 5.3 Lifespan

```python
@asynccontextmanager
async def lifespan(app: FastMCP):
    settings = Settings()
    client = TrueNASClient(settings.url, settings.api_key,
                           username=settings.username,
                           verify_tls=settings.verify_tls)
    await client.connect()
    try:
        yield {"client": client, "settings": settings}
    finally:
        await client.close()
```

Tools access via `ctx.lifespan_context["client"]`.

### 5.4 Conditional write registration

```python
def register(mcp: FastMCP, *, allow_write: bool) -> None:
    @mcp.tool
    async def list_pools(input: ListPoolsInput, ctx: Context) -> list[dict]: ...

    if not allow_write:
        return

    @mcp.tool
    async def create_dataset(input: CreateDatasetInput, ctx: Context) -> dict: ...
```

Write tools never enter the manifest when `TRUENAS_ALLOW_WRITE=0`. This is stricter than a runtime guard because the agent cannot see them.

### 5.5 Query DSL

```python
class QueryFilter(BaseModel):
    model_config = ConfigDict(frozen=True)
    field: str
    op: Literal["=", "!=", ">", "<", ">=", "<=", "~", "in", "nin", "rin"]
    value: Any

class QueryOptions(BaseModel):
    model_config = ConfigDict(frozen=True)
    limit: int | None = Field(default=None, ge=1, le=1000)
    offset: int = 0
    order_by: list[str] | None = None
    count: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)
```

The client serializes these into the `[filters, options]` shape TrueNAS expects.

### 5.6 Errors

```
TrueNASError                # base
├── AuthError               # -32001
├── ValidationError         # -32002
├── NotFoundError           # mapped from message patterns
├── JobError                # job state FAILED/ABORTED
└── TransportError          # WS-level failures
```

Tools wrap calls in a helper that converts these to `fastmcp.exceptions.ToolError` with a clean, agent-friendly message. Full traceback stays in stderr logs.

### 5.7 Server entry points

```python
# server.py
from fastmcp import FastMCP
from .config import Settings
from .domains import storage, sharing, system
from . import resources as res

def build_server() -> FastMCP:
    settings = Settings()
    mcp = FastMCP("truenas", lifespan=lifespan)
    storage.register(mcp, allow_write=settings.allow_write)
    sharing.register(mcp, allow_write=settings.allow_write)
    system.register(mcp, allow_write=settings.allow_write)
    res.register(mcp)
    return mcp

def run_stdio() -> None:
    build_server().run(transport="stdio")

def run_http() -> None:
    s = Settings()
    build_server().run(transport=s.mcp_transport, host=s.mcp_host, port=s.mcp_port)
```

`pyproject.toml` exposes both as console scripts.

## 6. Data flow

```
agent --(MCP tool call)--> FastMCP server
                              |
                              v
                       tool function
                              |
              ctx.lifespan_context["client"]
                              |
                              v
                       TrueNASClient
                              |
                JSON-RPC 2.0 over WebSocket
                              |
                              v
                         TrueNAS SCALE
```

## 7. Testing

- Unit tests (`tests/unit/`): mock `TrueNASClient.call` / `call_job`; verify tool inputs marshal correctly, query DSL serializes, error mapping is correct, conditional write registration honours the flag.
- Fake-WS integration tests (`tests/unit/test_client_fake_ws.py`): spin up a local `websockets` server that speaks JSON-RPC 2.0 to validate `TrueNASClient` end-to-end without a real NAS.
- Live integration tests (`tests/integration/`): gated by `TRUENAS_INTEGRATION=1`, require real credentials in env. Hit a real TrueNAS instance; only assert read paths by default; mutating tests skipped unless `TRUENAS_INTEGRATION_WRITE=1`.
- Coverage target: 80% on the `client`, `query`, `errors`, and `domains/*` modules.

## 8. Security

- API key only in env, never in code or logs. `Settings.api_key` is a `SecretStr`.
- Write tools off by default.
- HTTP transport documented as requiring an external auth layer (Traefik ForwardAuth, OAuth proxy, etc.). README + CLAUDE.md make this explicit.
- TLS verification on by default; opt-out logs a startup warning.
- Tool input validation via Pydantic; values forwarded to TrueNAS unescaped (TrueNAS itself does the final validation).

## 9. Open questions

None blocking v1. Deferred items:

- Streaming/progress: TrueNAS jobs report progress; FastMCP supports `ctx.report_progress`. Wire this in for long-running tools (`run_replication`, `delete_dataset`).
- Caching read tools for repeated agent queries within a session.
- Subscribing to TrueNAS events vs. polling — only relevant if we add tail-style tools.

## 10. Implementation order (preview, expanded in the plan)

1. uv project skeleton + CI placeholder.
2. `config.py`, `errors.py`, `query.py`.
3. `client.py` with fake-WS tests.
4. `server.py` skeleton with empty `register()` calls + lifespan.
5. `domains/system.py` read tools (smallest surface, fastest feedback).
6. `domains/storage.py` then `domains/sharing.py` read tools.
7. `resources.py`.
8. Write tools (gated).
9. Live integration smoke tests.
10. README with deployment recipes (Claude Desktop, Claude Code, Traefik-fronted HTTP).
