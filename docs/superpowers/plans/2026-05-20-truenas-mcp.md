# truenas-mcp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the curated TrueNAS MCP tool surface defined in `docs/superpowers/specs/2026-05-20-truenas-mcp-design.md` — read tools always exposed, write tools gated by `TRUENAS_ALLOW_WRITE=1`.

**Architecture:** FastMCP 3.2+ server with a single long-lived JSON-RPC 2.0 WebSocket TrueNAS client held in a lifespan. Conditional write-tool registration. Each domain (storage, sharing, system) exposes a `register(mcp, *, allow_write)` function. Tool inputs are Pydantic models; errors raised at the boundary as `ToolError`.

**Tech Stack:** Python 3.13, uv, FastMCP 3.2+ (`fastmcp`), `websockets` 14+, Pydantic 2, structlog, pytest + pytest-asyncio.

---

## Starting state (already in place)

These are committed and tested — do not redo them:

- `pyproject.toml` with deps, scripts, ruff/mypy/pytest config.
- `src/truenas_mcp/__init__.py`, `config.py` (Settings with env prefix `TRUENAS_`), `errors.py` (full exception hierarchy + `from_jsonrpc_error`), `query.py` (`QueryFilter`, `QueryOptions`, `build_query_params`).
- `src/truenas_mcp/client.py` — `TrueNASClient` class with method signatures only (all bodies `raise NotImplementedError`).
- `src/truenas_mcp/server.py` — `lifespan`, `build_server`, `run_stdio`, `run_http` already wired.
- `src/truenas_mcp/domains/{storage,sharing,system}.py` and `resources.py` — empty `register()` stubs.
- `tests/unit/test_query.py` (5 passing tests).
- CLAUDE.md + design spec committed.

Every task below operates on this foundation.

---

## Conventions used in this plan

- Each test goes under `tests/unit/` unless marked integration.
- Every tool function takes a single Pydantic input model + `ctx: Context` and returns a plain dict / list.
- Every domain module imports `from fastmcp import FastMCP, Context` and `from fastmcp.exceptions import ToolError`.
- Every commit uses conventional commit style (no Co-Authored-By per global git config).
- Run all tests with `uv run pytest -q`. Type-check with `uv run mypy src`. Lint with `uv run ruff check . && uv run ruff format .`.

---

## Task 1: Fake WebSocket JSON-RPC fixture

**Files:**
- Create: `tests/unit/fake_ws.py`
- Create: `tests/unit/conftest.py`

This fixture is the foundation for all client tests. It must speak JSON-RPC 2.0 over WS and let each test register canned method responses.

- [ ] **Step 1: Write the fake server module**

```python
# tests/unit/fake_ws.py
from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import websockets
from websockets.asyncio.server import ServerConnection, serve

Handler = Callable[[Any], Awaitable[Any] | Any]


class FakeTrueNAS:
    def __init__(self) -> None:
        self.handlers: dict[str, Handler] = {}
        self.calls: list[tuple[str, Any]] = []
        self._server: websockets.Server | None = None
        self.host = "127.0.0.1"
        self.port = 0

    def on(self, method: str, handler: Handler) -> None:
        self.handlers[method] = handler

    def respond(self, method: str, result: Any) -> None:
        self.on(method, lambda _params: result)

    def error(self, method: str, code: int, message: str) -> None:
        async def _raise(_params: Any) -> Any:
            raise _RpcError(code, message)
        self.on(method, _raise)

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}/websocket"

    async def _handle(self, ws: ServerConnection) -> None:
        async for raw in ws:
            req = json.loads(raw)
            method = req["method"]
            params = req.get("params")
            self.calls.append((method, params))
            handler = self.handlers.get(method)
            try:
                if handler is None:
                    raise _RpcError(-32601, f"Method not found: {method}")
                result = handler(params)
                if asyncio.iscoroutine(result):
                    result = await result
                resp = {"jsonrpc": "2.0", "id": req["id"], "result": result}
            except _RpcError as e:
                resp = {
                    "jsonrpc": "2.0",
                    "id": req["id"],
                    "error": {"code": e.code, "message": e.message},
                }
            await ws.send(json.dumps(resp))


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message


@asynccontextmanager
async def fake_truenas() -> Any:
    fake = FakeTrueNAS()
    async with serve(fake._handle, fake.host, 0) as server:
        fake._server = server
        fake.port = server.sockets[0].getsockname()[1]
        yield fake
```

- [ ] **Step 2: Write the conftest fixture**

```python
# tests/unit/conftest.py
from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from .fake_ws import FakeTrueNAS, fake_truenas


@pytest.fixture
async def fake_nas() -> AsyncIterator[FakeTrueNAS]:
    async with fake_truenas() as f:
        # Default: a no-op auth handler so client.connect() succeeds in tests
        # that don't override it.
        f.respond("auth.login_with_api_key", True)
        yield f
```

- [ ] **Step 3: Smoke-test the fixture**

```python
# tests/unit/test_fake_ws.py
import json

import pytest
import websockets


@pytest.mark.asyncio
async def test_fake_responds_to_auth(fake_nas) -> None:
    async with websockets.connect(fake_nas.url) as ws:
        await ws.send(json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "method": "auth.login_with_api_key",
            "params": ["root", "key"],
        }))
        resp = json.loads(await ws.recv())
    assert resp == {"jsonrpc": "2.0", "id": 1, "result": True}
    assert fake_nas.calls == [("auth.login_with_api_key", ["root", "key"])]


@pytest.mark.asyncio
async def test_fake_returns_error_for_unknown_method(fake_nas) -> None:
    async with websockets.connect(fake_nas.url) as ws:
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope"}))
        resp = json.loads(await ws.recv())
    assert resp["error"]["code"] == -32601
```

- [ ] **Step 4: Run and commit**

```bash
uv run pytest tests/unit/test_fake_ws.py -q
git add tests/unit/fake_ws.py tests/unit/conftest.py tests/unit/test_fake_ws.py
git commit -m "test: add fake JSON-RPC 2.0 WebSocket fixture"
```

---

## Task 2: TrueNASClient.connect + close + auth

**Files:**
- Modify: `src/truenas_mcp/client.py`
- Create: `tests/unit/test_client_connect.py`

- [ ] **Step 1: Write tests first**

```python
# tests/unit/test_client_connect.py
import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import AuthError


@pytest.mark.asyncio
async def test_connect_authenticates_with_api_key(fake_nas) -> None:
    fake_nas.respond("auth.login_with_api_key", True)
    client = TrueNASClient(fake_nas.url, api_key="secret", username="admin",
                           verify_tls=False)
    await client.connect()
    try:
        assert fake_nas.calls == [("auth.login_with_api_key", ["admin", "secret"])]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_connect_raises_auth_error_on_failure(fake_nas) -> None:
    fake_nas.error("auth.login_with_api_key", -32001, "bad key")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    with pytest.raises(AuthError):
        await client.connect()


@pytest.mark.asyncio
async def test_close_is_idempotent(fake_nas) -> None:
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    await client.close()
    await client.close()
```

- [ ] **Step 2: Implement connect/close**

Replace the body of `src/truenas_mcp/client.py` with:

```python
from __future__ import annotations

import asyncio
import itertools
import json
import ssl
from typing import Any

import structlog
import websockets
from websockets.asyncio.client import ClientConnection, connect

from .errors import AuthError, TransportError, from_jsonrpc_error

log = structlog.get_logger(__name__)


class TrueNASClient:
    def __init__(
        self,
        url: str,
        api_key: str,
        *,
        username: str = "root",
        verify_tls: bool = True,
    ) -> None:
        self.url = url
        self._api_key = api_key
        self.username = username
        self.verify_tls = verify_tls
        self._ws: ClientConnection | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._id_seq = itertools.count(1)
        self._closing = False

    async def connect(self) -> None:
        ssl_ctx: ssl.SSLContext | bool | None = None
        if self.url.startswith("wss://"):
            ssl_ctx = ssl.create_default_context()
            if not self.verify_tls:
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl.CERT_NONE
                log.warning("tls_verification_disabled", url=self.url)
        self._ws = await connect(self.url, ssl=ssl_ctx)
        self._reader_task = asyncio.create_task(self._reader())
        try:
            await self.call("auth.login_with_api_key",
                            [self.username, self._api_key])
        except Exception:
            await self.close()
            raise

    async def close(self) -> None:
        self._closing = True
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
            self._reader_task = None
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(TransportError("connection closed"))
        self._pending.clear()

    async def _reader(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    log.warning("invalid_json_frame", raw=raw[:200])
                    continue
                rid = msg.get("id")
                fut = self._pending.pop(rid, None)
                if fut is None or fut.done():
                    continue
                if "error" in msg:
                    err = msg["error"]
                    fut.set_exception(
                        from_jsonrpc_error(err.get("code", 0),
                                           err.get("message", ""),
                                           err.get("data")))
                else:
                    fut.set_result(msg.get("result"))
        except websockets.ConnectionClosed:
            pass
        except Exception as exc:
            log.exception("reader_error", exc=str(exc))

    async def call(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> Any:
        if self._ws is None:
            raise TransportError("not connected")
        rid = next(self._id_seq)
        fut: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
        self._pending[rid] = fut
        payload = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            payload["params"] = params
        await self._ws.send(json.dumps(payload))
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(rid, None)
            raise TransportError(f"timeout calling {method}") from exc

    async def call_job(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        job_timeout: float = 300.0,
    ) -> Any:
        raise NotImplementedError  # Task 5

    async def query(
        self,
        method: str,
        filters: list[Any] | None = None,
        options: dict[str, Any] | None = None,
    ) -> Any:
        return await self.call(method, [filters or [], options or {}])
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_client_connect.py -q
uv run mypy src
git add src/truenas_mcp/client.py tests/unit/test_client_connect.py
git commit -m "feat(client): WebSocket connect, close, and API-key auth"
```

---

## Task 3: TrueNASClient.call routing + concurrent calls

**Files:**
- Modify: `src/truenas_mcp/client.py` (already covers the happy path from Task 2)
- Create: `tests/unit/test_client_call.py`

The call method is already implemented; this task adds tests that exercise it under concurrency and unknown-method errors. If a test reveals a bug, fix it.

- [ ] **Step 1: Write tests**

```python
# tests/unit/test_client_call.py
import asyncio

import pytest

from truenas_mcp.client import TrueNASClient


@pytest.mark.asyncio
async def test_call_returns_result(fake_nas) -> None:
    fake_nas.respond("system.info", {"version": "25.10.2"})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        result = await client.call("system.info")
        assert result == {"version": "25.10.2"}
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_concurrent_calls_route_by_id(fake_nas) -> None:
    fake_nas.respond("a", "ra")
    fake_nas.respond("b", "rb")
    fake_nas.respond("c", "rc")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        results = await asyncio.gather(
            client.call("a"), client.call("b"), client.call("c")
        )
        assert results == ["ra", "rb", "rc"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_query_passes_filters_and_options(fake_nas) -> None:
    captured: list = []

    def handler(params):
        captured.append(params)
        return []

    fake_nas.on("pool.query", handler)
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        await client.query("pool.query", filters=[["name", "=", "tank"]],
                           options={"limit": 5})
    finally:
        await client.close()
    assert captured == [[[["name", "=", "tank"]], {"limit": 5}]]
```

- [ ] **Step 2: Run and commit**

```bash
uv run pytest tests/unit/test_client_call.py -q
git add tests/unit/test_client_call.py
git commit -m "test(client): concurrent call routing and query DSL passthrough"
```

---

## Task 4: TrueNASClient error mapping

**Files:**
- Create: `tests/unit/test_client_errors.py`

The mapping already lives in `errors.from_jsonrpc_error`. Verify the client raises the right subclasses end-to-end.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_client_errors.py
import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import AuthError, TrueNASError, ValidationError


@pytest.mark.asyncio
async def test_auth_error_is_raised(fake_nas) -> None:
    fake_nas.error("system.info", -32001, "no")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(AuthError):
            await client.call("system.info")
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_validation_error_is_raised(fake_nas) -> None:
    fake_nas.error("pool.create", -32002, "bad")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(ValidationError):
            await client.call("pool.create", [])
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_unknown_code_falls_back_to_truenaserror(fake_nas) -> None:
    fake_nas.error("nope", -32601, "missing")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(TrueNASError) as exc:
            await client.call("nope")
        assert exc.value.code == -32601
    finally:
        await client.close()
```

- [ ] **Step 2: Run and commit**

```bash
uv run pytest tests/unit/test_client_errors.py -q
git add tests/unit/test_client_errors.py
git commit -m "test(client): error mapping for auth, validation, unknown codes"
```

---

## Task 5: TrueNASClient.call_job (job detection + polling)

**Files:**
- Modify: `src/truenas_mcp/client.py`
- Create: `tests/unit/test_client_jobs.py`

TrueNAS job-returning methods reply with an `int` job id. We then poll `core.job_wait(job_id, timeout)` which blocks server-side and returns the final job dict `{state, result, error, ...}`.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_client_jobs.py
import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import JobError


@pytest.mark.asyncio
async def test_call_job_returns_result_on_success(fake_nas) -> None:
    fake_nas.respond("pool.dataset.delete", 42)
    fake_nas.respond("core.job_wait", {"state": "SUCCESS", "result": "deleted"})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        out = await client.call_job("pool.dataset.delete", ["tank/foo"])
        assert out == "deleted"
        methods = [m for m, _ in fake_nas.calls]
        assert methods[-2:] == ["pool.dataset.delete", "core.job_wait"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_call_job_raises_on_failure(fake_nas) -> None:
    fake_nas.respond("svc.do", 7)
    fake_nas.respond("core.job_wait",
                     {"state": "FAILED", "error": "disk busy",
                      "exc_info": {"type": "RuntimeError"}})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(JobError) as exc:
            await client.call_job("svc.do")
        assert "disk busy" in str(exc.value)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_call_job_when_method_returns_non_job(fake_nas) -> None:
    fake_nas.respond("svc.do", {"already": "done"})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        out = await client.call_job("svc.do")
        assert out == {"already": "done"}
    finally:
        await client.close()
```

- [ ] **Step 2: Implement call_job**

Replace the body of `call_job` in `client.py`:

```python
    async def call_job(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        job_timeout: float = 300.0,
    ) -> Any:
        first = await self.call(method, params)
        if not isinstance(first, int):
            return first
        result = await self.call(
            "core.job_wait", [first, job_timeout],
            timeout=job_timeout + 10,
        )
        state = result.get("state") if isinstance(result, dict) else None
        if state != "SUCCESS":
            err = (result or {}).get("error") or (result or {}).get("exc_info") or result
            from .errors import JobError
            raise JobError(f"job {method} ended in state {state}: {err}",
                           data=result)
        return result.get("result")
```

Also move `from .errors import JobError` to the top-level imports for cleanliness:

```python
from .errors import AuthError, JobError, TransportError, from_jsonrpc_error
```

(remove the local import in `call_job`).

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_client_jobs.py -q
uv run mypy src
git add src/truenas_mcp/client.py tests/unit/test_client_jobs.py
git commit -m "feat(client): job detection and core.job_wait polling"
```

---

## Task 6: Reconnect with backoff

**Files:**
- Modify: `src/truenas_mcp/client.py`
- Create: `tests/unit/test_client_reconnect.py`

When the WebSocket drops unexpectedly, the next `call()` should transparently reconnect and re-authenticate, then retry the call **once**.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_client_reconnect.py
import pytest

from truenas_mcp.client import TrueNASClient


@pytest.mark.asyncio
async def test_reconnects_after_unexpected_close(fake_nas) -> None:
    fake_nas.respond("system.info", {"v": 1})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        # First call succeeds
        assert await client.call("system.info") == {"v": 1}
        # Force the underlying socket closed; reader will notice.
        assert client._ws is not None
        await client._ws.close()
        # Next call should transparently reconnect.
        assert await client.call("system.info") == {"v": 1}
    finally:
        await client.close()
```

- [ ] **Step 2: Implement reconnect**

Add a private `_reconnect` method and a guarded retry inside `call`:

```python
    async def _reconnect(self) -> None:
        # Cancel existing reader, drop old socket, re-run connect logic.
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except Exception:
                pass
            self._reader_task = None
        self._ws = None
        delay = 1.0
        last: Exception | None = None
        for _ in range(5):
            try:
                ssl_ctx: ssl.SSLContext | bool | None = None
                if self.url.startswith("wss://"):
                    ssl_ctx = ssl.create_default_context()
                    if not self.verify_tls:
                        ssl_ctx.check_hostname = False
                        ssl_ctx.verify_mode = ssl.CERT_NONE
                self._ws = await connect(self.url, ssl=ssl_ctx)
                self._reader_task = asyncio.create_task(self._reader())
                await self.call("auth.login_with_api_key",
                                [self.username, self._api_key],
                                _allow_retry=False)
                return
            except Exception as exc:
                last = exc
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)
        raise TransportError(f"reconnect failed: {last}") from last
```

Update `call()` signature and add the retry guard:

```python
    async def call(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
        _allow_retry: bool = True,
    ) -> Any:
        if self._ws is None or self._ws.state.name != "OPEN":
            if not _allow_retry or self._closing:
                raise TransportError("not connected")
            await self._reconnect()
        rid = next(self._id_seq)
        fut: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
        self._pending[rid] = fut
        payload = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            payload["params"] = params
        try:
            assert self._ws is not None
            await self._ws.send(json.dumps(payload))
            return await asyncio.wait_for(fut, timeout=timeout)
        except (websockets.ConnectionClosed, TransportError) as exc:
            self._pending.pop(rid, None)
            if not _allow_retry or self._closing:
                raise TransportError(f"call failed: {exc}") from exc
            await self._reconnect()
            return await self.call(method, params, timeout=timeout,
                                   _allow_retry=False)
        except asyncio.TimeoutError as exc:
            self._pending.pop(rid, None)
            raise TransportError(f"timeout calling {method}") from exc
```

(`ssl` and `connect` are already imported at the top of the file from Task 2.)

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_client_reconnect.py -q
uv run mypy src
git add src/truenas_mcp/client.py tests/unit/test_client_reconnect.py
git commit -m "feat(client): transparent reconnect with exponential backoff"
```

---

## Task 7: Tool boundary helper

**Files:**
- Create: `src/truenas_mcp/_tool.py`
- Create: `tests/unit/test_tool_helper.py`

Single helper that every tool uses to (a) pull the client from context, (b) convert internal `TrueNASError` subclasses to `ToolError` with sanitized messages.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_tool_helper.py
import pytest
from fastmcp.exceptions import ToolError

from truenas_mcp._tool import call_tool, get_client
from truenas_mcp.errors import AuthError, NotFoundError, TrueNASError


class FakeCtx:
    def __init__(self, client) -> None:
        self.lifespan_context = {"client": client}


class FakeClient:
    def __init__(self, behaviour) -> None:
        self.behaviour = behaviour

    async def call(self, method, params=None, **_):
        return self.behaviour(method, params)


def test_get_client_returns_lifespan_client() -> None:
    c = object()
    assert get_client(FakeCtx(c)) is c


@pytest.mark.asyncio
async def test_call_tool_passes_through_success() -> None:
    client = FakeClient(lambda m, p: {"ok": True})
    out = await call_tool(FakeCtx(client), "x", [])
    assert out == {"ok": True}


@pytest.mark.asyncio
async def test_call_tool_maps_auth_error() -> None:
    def raise_auth(_m, _p):
        raise AuthError("denied", code=-32001)
    client = FakeClient(raise_auth)
    with pytest.raises(ToolError) as exc:
        await call_tool(FakeCtx(client), "x", [])
    assert "auth" in str(exc.value).lower()


@pytest.mark.asyncio
async def test_call_tool_maps_generic_truenaserror() -> None:
    def raise_g(_m, _p):
        raise TrueNASError("kaboom")
    client = FakeClient(raise_g)
    with pytest.raises(ToolError):
        await call_tool(FakeCtx(client), "x", [])
```

- [ ] **Step 2: Implement the helper**

```python
# src/truenas_mcp/_tool.py
from __future__ import annotations

from typing import Any, Protocol

from fastmcp.exceptions import ToolError

from .errors import AuthError, JobError, NotFoundError, TrueNASError, ValidationError


class _CtxLike(Protocol):
    lifespan_context: dict[str, Any]


class _ClientLike(Protocol):
    async def call(self, method: str,
                   params: list[Any] | dict[str, Any] | None = ...,
                   **kwargs: Any) -> Any: ...

    async def call_job(self, method: str,
                       params: list[Any] | dict[str, Any] | None = ...,
                       **kwargs: Any) -> Any: ...

    async def query(self, method: str,
                    filters: list[Any] | None = ...,
                    options: dict[str, Any] | None = ...) -> Any: ...


def get_client(ctx: _CtxLike) -> _ClientLike:
    return ctx.lifespan_context["client"]


def _to_tool_error(exc: TrueNASError) -> ToolError:
    if isinstance(exc, AuthError):
        return ToolError(f"TrueNAS auth failed: {exc}")
    if isinstance(exc, ValidationError):
        return ToolError(f"TrueNAS rejected the request: {exc}")
    if isinstance(exc, NotFoundError):
        return ToolError(f"Not found: {exc}")
    if isinstance(exc, JobError):
        return ToolError(f"TrueNAS job failed: {exc}")
    return ToolError(f"TrueNAS error: {exc}")


async def call_tool(
    ctx: _CtxLike,
    method: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.call(method, params)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc


async def call_job_tool(
    ctx: _CtxLike,
    method: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.call_job(method, params)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc


async def query_tool(
    ctx: _CtxLike,
    method: str,
    filters: list[Any] | None = None,
    options: dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.query(method, filters, options)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_tool_helper.py -q
uv run mypy src
git add src/truenas_mcp/_tool.py tests/unit/test_tool_helper.py
git commit -m "feat(tools): shared boundary helper mapping TrueNASError to ToolError"
```

---

## Task 8: System domain — simple read tools

**Files:**
- Modify: `src/truenas_mcp/domains/system.py`
- Create: `tests/unit/test_domain_system.py`

Three single-call read tools: `get_system_info`, `get_network_config`, `get_update_status`. None take inputs; none use the query DSL.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_domain_system.py
from __future__ import annotations

from typing import Any

import pytest
from fastmcp import FastMCP

from truenas_mcp.domains import system


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.responses: dict[str, Any] = {}

    async def call(self, method: str, params: Any = None, **_: Any) -> Any:
        self.calls.append((method, params))
        return self.responses[method]

    async def query(self, method: str, filters=None, options=None) -> Any:
        self.calls.append((method, [filters, options]))
        return self.responses[method]


@pytest.fixture
def mcp_and_client() -> tuple[FastMCP, FakeClient]:
    client = FakeClient()
    mcp = FastMCP("test")

    async def fake_lifespan(_app):
        yield {"client": client}

    mcp = FastMCP("test", lifespan=fake_lifespan)
    return mcp, client


async def _invoke(mcp: FastMCP, client: FakeClient, name: str, args: dict) -> Any:
    # Use FastMCP's in-process Client to drive tools without a transport.
    from fastmcp import Client
    async with Client(mcp) as c:
        result = await c.call_tool(name, args)
        return result.data


@pytest.mark.asyncio
async def test_get_system_info(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["system.info"] = {"version": "25.10.2"}
    out = await _invoke(mcp, client, "get_system_info", {})
    assert out == {"version": "25.10.2"}
    assert ("system.info", None) in client.calls


@pytest.mark.asyncio
async def test_get_network_config(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["network.configuration.config"] = {"hostname": "nas"}
    out = await _invoke(mcp, client, "get_network_config", {})
    assert out == {"hostname": "nas"}


@pytest.mark.asyncio
async def test_get_update_status(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["update.status"] = {"status": "REBOOT_REQUIRED"}
    out = await _invoke(mcp, client, "get_update_status", {})
    assert out == {"status": "REBOOT_REQUIRED"}
```

- [ ] **Step 2: Implement**

```python
# src/truenas_mcp/domains/system.py
from __future__ import annotations

from fastmcp import Context, FastMCP

from .._tool import call_tool, query_tool
from ..query import QueryFilter, QueryOptions


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    @mcp.tool
    async def get_system_info(ctx: Context) -> dict:
        """Return TrueNAS version, hostname, uptime, hardware summary."""
        return await call_tool(ctx, "system.info")

    @mcp.tool
    async def get_network_config(ctx: Context) -> dict:
        """Return the global network configuration."""
        return await call_tool(ctx, "network.configuration.config")

    @mcp.tool
    async def get_update_status(ctx: Context) -> dict:
        """Return the current update status."""
        return await call_tool(ctx, "update.status")


def _register_write(mcp: FastMCP) -> None:
    pass
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_system.py -q
uv run mypy src
git add src/truenas_mcp/domains/system.py tests/unit/test_domain_system.py
git commit -m "feat(system): get_system_info, get_network_config, get_update_status"
```

---

## Task 9: System domain — query-based read tools

**Files:**
- Modify: `src/truenas_mcp/domains/system.py`
- Modify: `tests/unit/test_domain_system.py`

Add `list_services`, `list_users`, `list_certificates` — each accepts optional `filters` + `options` and calls the underlying `*.query` method.

- [ ] **Step 1: Create the shared query-input model**

```python
# src/truenas_mcp/_inputs.py
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .query import QueryFilter, QueryOptions


class QueryInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    filters: list[QueryFilter] = Field(default_factory=list)
    options: QueryOptions = Field(default_factory=QueryOptions)
```

- [ ] **Step 2: Tests (append to `tests/unit/test_domain_system.py`)**

The tools serialise filters/options via `to_truenas()` before handing them to the client, so the fake records raw `[[field, op, value], ...]` lists and `{...}` option dicts.

```python
@pytest.mark.asyncio
async def test_list_services_passes_filters_and_options(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["service.query"] = [{"service": "ssh", "state": "RUNNING"}]
    out = await _invoke(mcp, client, "list_services", {
        "filters": [{"field": "service", "op": "=", "value": "ssh"}],
        "options": {"limit": 10},
    })
    assert out == [{"service": "ssh", "state": "RUNNING"}]
    method, params = client.calls[-1]
    assert method == "service.query"
    filters, options = params
    assert filters == [["service", "=", "ssh"]]
    assert options == {"limit": 10}


@pytest.mark.asyncio
async def test_list_users_defaults(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["user.query"] = [{"username": "root"}]
    out = await _invoke(mcp, client, "list_users", {})
    assert out == [{"username": "root"}]
    method, params = client.calls[-1]
    assert method == "user.query"
    assert params == [[], {}]


@pytest.mark.asyncio
async def test_list_certificates(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["certificate.query"] = []
    out = await _invoke(mcp, client, "list_certificates", {})
    assert out == []
```

- [ ] **Step 3: Append the three tools inside `_register_read` in `system.py`**

```python
    from .._inputs import QueryInput

    async def _q(ctx: Context, method: str, input: QueryInput) -> list[dict]:
        return await query_tool(
            ctx, method,
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )

    @mcp.tool
    async def list_services(input: QueryInput, ctx: Context) -> list[dict]:
        """List services (use filters to narrow, e.g. service = 'ssh')."""
        return await _q(ctx, "service.query", input)

    @mcp.tool
    async def list_users(input: QueryInput, ctx: Context) -> list[dict]:
        """List local users."""
        return await _q(ctx, "user.query", input)

    @mcp.tool
    async def list_certificates(input: QueryInput, ctx: Context) -> list[dict]:
        """List certificates."""
        return await _q(ctx, "certificate.query", input)
```

- [ ] **Step 4: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_system.py -q
uv run mypy src
git add src/truenas_mcp/_inputs.py src/truenas_mcp/domains/system.py \
        tests/unit/test_domain_system.py
git commit -m "feat(system): list_services, list_users, list_certificates"
```

---

## Task 10: Storage domain — read tools

**Files:**
- Modify: `src/truenas_mcp/domains/storage.py`
- Create: `tests/unit/test_domain_storage.py`

Tools: `list_pools`, `get_pool`, `list_datasets`, `get_dataset`, `list_snapshots`, `list_replication_tasks`, `list_disks`.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_domain_storage.py
from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP

from truenas_mcp.domains import storage


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.responses: dict[str, Any] = {}

    async def call(self, method: str, params: Any = None, **_: Any) -> Any:
        self.calls.append((method, params))
        return self.responses[method]

    async def query(self, method, filters=None, options=None):
        self.calls.append((method, [filters, options]))
        return self.responses[method]


@pytest.fixture
def mcp_and_client() -> tuple[FastMCP, FakeClient]:
    client = FakeClient()

    async def fake_lifespan(_app):
        yield {"client": client}

    mcp = FastMCP("test", lifespan=fake_lifespan)
    return mcp, client


async def _invoke(mcp: FastMCP, name: str, args: dict) -> Any:
    async with Client(mcp) as c:
        result = await c.call_tool(name, args)
        return result.data


@pytest.mark.asyncio
async def test_list_pools(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.query"] = [{"name": "tank"}]
    assert await _invoke(mcp, "list_pools", {}) == [{"name": "tank"}]


@pytest.mark.asyncio
async def test_get_pool_by_id(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.get_instance"] = {"name": "tank"}
    out = await _invoke(mcp, "get_pool", {"id_or_name": 1})
    assert out == {"name": "tank"}
    assert client.calls[-1] == ("pool.get_instance", [1])


@pytest.mark.asyncio
async def test_get_pool_by_name_uses_filter_lookup(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.query"] = [{"id": 1, "name": "tank"}]
    out = await _invoke(mcp, "get_pool", {"id_or_name": "tank"})
    assert out == {"id": 1, "name": "tank"}
    method, params = client.calls[-1]
    assert method == "pool.query"
    assert params == [[["name", "=", "tank"]], {"limit": 1}]


@pytest.mark.asyncio
async def test_list_datasets_optional_pool_filter(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.dataset.query"] = []
    await _invoke(mcp, "list_datasets", {"pool": "tank"})
    method, params = client.calls[-1]
    filters, _ = params
    assert filters == [["pool", "=", "tank"]]


@pytest.mark.asyncio
async def test_get_dataset(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.dataset.get_instance"] = {"id": "tank/foo"}
    out = await _invoke(mcp, "get_dataset", {"path": "tank/foo"})
    assert out == {"id": "tank/foo"}
    assert client.calls[-1] == ("pool.dataset.get_instance", ["tank/foo"])


@pytest.mark.asyncio
async def test_list_snapshots(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.snapshot.query"] = []
    await _invoke(mcp, "list_snapshots", {"dataset": "tank/foo"})
    method, params = client.calls[-1]
    filters, _ = params
    assert filters == [["dataset", "=", "tank/foo"]]


@pytest.mark.asyncio
async def test_list_replication_tasks(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["replication.query"] = []
    await _invoke(mcp, "list_replication_tasks", {})
    assert client.calls[-1][0] == "replication.query"


@pytest.mark.asyncio
async def test_list_disks(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["disk.query"] = []
    await _invoke(mcp, "list_disks", {})
    assert client.calls[-1][0] == "disk.query"
```

- [ ] **Step 2: Implement**

```python
# src/truenas_mcp/domains/storage.py
from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP
from pydantic import BaseModel, ConfigDict, Field

from .._inputs import QueryInput
from .._tool import call_tool, query_tool


class GetPoolInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id_or_name: int | str


class GetDatasetInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str = Field(description="Dataset path, e.g. 'tank/foo'.")


class ListDatasetsInput(QueryInput):
    pool: str | None = Field(default=None,
                             description="Optional pool to scope the listing.")


class ListSnapshotsInput(QueryInput):
    dataset: str | None = Field(default=None,
                                description="Optional dataset path to scope.")


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    async def _query(ctx: Context, method: str,
                     filters: list[Any], opts: dict[str, Any]) -> Any:
        return await query_tool(ctx, method, filters, opts)

    @mcp.tool
    async def list_pools(input: QueryInput, ctx: Context) -> list[dict]:
        """List ZFS pools."""
        return await _query(ctx, "pool.query",
                            [f.to_truenas() for f in input.filters],
                            input.options.to_truenas())

    @mcp.tool
    async def get_pool(input: GetPoolInput, ctx: Context) -> dict:
        """Get a pool by id (int) or name (str)."""
        if isinstance(input.id_or_name, int):
            return await call_tool(ctx, "pool.get_instance", [input.id_or_name])
        results = await query_tool(
            ctx, "pool.query",
            [["name", "=", input.id_or_name]], {"limit": 1},
        )
        if not results:
            from fastmcp.exceptions import ToolError
            raise ToolError(f"Pool '{input.id_or_name}' not found")
        return results[0]

    @mcp.tool
    async def list_datasets(input: ListDatasetsInput, ctx: Context) -> list[dict]:
        """List datasets, optionally scoped to a pool."""
        filters = [f.to_truenas() for f in input.filters]
        if input.pool:
            filters.append(["pool", "=", input.pool])
        return await _query(ctx, "pool.dataset.query", filters,
                            input.options.to_truenas())

    @mcp.tool
    async def get_dataset(input: GetDatasetInput, ctx: Context) -> dict:
        """Get a dataset by path."""
        return await call_tool(ctx, "pool.dataset.get_instance", [input.path])

    @mcp.tool
    async def list_snapshots(input: ListSnapshotsInput, ctx: Context) -> list[dict]:
        """List snapshots, optionally scoped to a dataset."""
        filters = [f.to_truenas() for f in input.filters]
        if input.dataset:
            filters.append(["dataset", "=", input.dataset])
        return await _query(ctx, "pool.snapshot.query", filters,
                            input.options.to_truenas())

    @mcp.tool
    async def list_replication_tasks(input: QueryInput, ctx: Context) -> list[dict]:
        """List replication tasks."""
        return await _query(ctx, "replication.query",
                            [f.to_truenas() for f in input.filters],
                            input.options.to_truenas())

    @mcp.tool
    async def list_disks(input: QueryInput, ctx: Context) -> list[dict]:
        """List physical disks."""
        return await _query(ctx, "disk.query",
                            [f.to_truenas() for f in input.filters],
                            input.options.to_truenas())


def _register_write(mcp: FastMCP) -> None:
    pass
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_storage.py -q
uv run mypy src
git add src/truenas_mcp/domains/storage.py tests/unit/test_domain_storage.py
git commit -m "feat(storage): list/get tools for pools, datasets, snapshots, disks, replication"
```

---

## Task 11: Sharing domain — read tools

**Files:**
- Modify: `src/truenas_mcp/domains/sharing.py`
- Create: `tests/unit/test_domain_sharing.py`

Tools: `list_nfs_shares`, `list_smb_shares`, `list_iscsi_targets`, `list_nvmet_subsystems`. All accept a `QueryInput`.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_domain_sharing.py
from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP

from truenas_mcp.domains import sharing


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.responses: dict[str, Any] = {}

    async def call(self, method, params=None, **_):
        self.calls.append((method, params)); return self.responses[method]

    async def query(self, method, filters=None, options=None):
        self.calls.append((method, [filters, options])); return self.responses[method]


@pytest.fixture
def mcp_and_client():
    client = FakeClient()

    async def lifespan(_app):
        yield {"client": client}

    mcp = FastMCP("test", lifespan=lifespan)
    return mcp, client


async def _invoke(mcp, name, args):
    async with Client(mcp) as c:
        return (await c.call_tool(name, args)).data


@pytest.mark.parametrize("tool,method", [
    ("list_nfs_shares",      "sharing.nfs.query"),
    ("list_smb_shares",      "sharing.smb.query"),
    ("list_iscsi_targets",   "iscsi.target.query"),
    ("list_nvmet_subsystems","nvmet.subsys.query"),
])
@pytest.mark.asyncio
async def test_listing_tool_calls_correct_method(mcp_and_client, tool, method) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=False)
    client.responses[method] = []
    out = await _invoke(mcp, tool, {})
    assert out == []
    assert client.calls[-1][0] == method
```

- [ ] **Step 2: Implement**

```python
# src/truenas_mcp/domains/sharing.py
from __future__ import annotations

from fastmcp import Context, FastMCP

from .._inputs import QueryInput
from .._tool import query_tool


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    async def _q(ctx: Context, method: str, input: QueryInput) -> list[dict]:
        return await query_tool(
            ctx, method,
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )

    @mcp.tool
    async def list_nfs_shares(input: QueryInput, ctx: Context) -> list[dict]:
        """List NFS shares."""
        return await _q(ctx, "sharing.nfs.query", input)

    @mcp.tool
    async def list_smb_shares(input: QueryInput, ctx: Context) -> list[dict]:
        """List SMB shares."""
        return await _q(ctx, "sharing.smb.query", input)

    @mcp.tool
    async def list_iscsi_targets(input: QueryInput, ctx: Context) -> list[dict]:
        """List iSCSI targets."""
        return await _q(ctx, "iscsi.target.query", input)

    @mcp.tool
    async def list_nvmet_subsystems(input: QueryInput, ctx: Context) -> list[dict]:
        """List NVMe-oF subsystems."""
        return await _q(ctx, "nvmet.subsys.query", input)


def _register_write(mcp: FastMCP) -> None:
    pass
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_sharing.py -q
uv run mypy src
git add src/truenas_mcp/domains/sharing.py tests/unit/test_domain_sharing.py
git commit -m "feat(sharing): list tools for NFS, SMB, iSCSI, NVMe-oF"
```

---

## Task 12: Resources

**Files:**
- Modify: `src/truenas_mcp/resources.py`
- Create: `tests/unit/test_resources.py`

Three MCP resources: `truenas://system/info`, `truenas://pools`, `truenas://datasets/{pool}`.

- [ ] **Step 1: Tests**

```python
# tests/unit/test_resources.py
from __future__ import annotations

import json
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from truenas_mcp import resources as res


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.responses: dict[str, Any] = {}

    async def call(self, method, params=None, **_):
        self.calls.append((method, params)); return self.responses[method]

    async def query(self, method, filters=None, options=None):
        self.calls.append((method, [filters, options])); return self.responses[method]


@pytest.fixture
def mcp_and_client():
    client = FakeClient()

    async def lifespan(_app):
        yield {"client": client}

    mcp = FastMCP("test", lifespan=lifespan)
    res.register(mcp)
    return mcp, client


@pytest.mark.asyncio
async def test_system_info_resource(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    client.responses["system.info"] = {"version": "25.10.2"}
    async with Client(mcp) as c:
        out = await c.read_resource("truenas://system/info")
    assert json.loads(out[0].text) == {"version": "25.10.2"}


@pytest.mark.asyncio
async def test_pools_resource(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    client.responses["pool.query"] = [{"name": "tank"}]
    async with Client(mcp) as c:
        out = await c.read_resource("truenas://pools")
    assert json.loads(out[0].text) == [{"name": "tank"}]


@pytest.mark.asyncio
async def test_datasets_resource_template(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    client.responses["pool.dataset.query"] = [{"id": "tank/foo"}]
    async with Client(mcp) as c:
        out = await c.read_resource("truenas://datasets/tank")
    assert json.loads(out[0].text) == [{"id": "tank/foo"}]
    method, params = client.calls[-1]
    assert method == "pool.dataset.query"
    filters, _ = params
    assert filters == [["pool", "=", "tank"]]
```

- [ ] **Step 2: Implement**

```python
# src/truenas_mcp/resources.py
from __future__ import annotations

import json

from fastmcp import Context, FastMCP

from ._tool import call_tool, query_tool


def register(mcp: FastMCP) -> None:

    @mcp.resource("truenas://system/info")
    async def system_info(ctx: Context) -> str:
        info = await call_tool(ctx, "system.info")
        return json.dumps(info, default=str)

    @mcp.resource("truenas://pools")
    async def pools(ctx: Context) -> str:
        out = await query_tool(ctx, "pool.query", [], {})
        return json.dumps(out, default=str)

    @mcp.resource("truenas://datasets/{pool}")
    async def datasets(pool: str, ctx: Context) -> str:
        out = await query_tool(ctx, "pool.dataset.query",
                               [["pool", "=", pool]], {})
        return json.dumps(out, default=str)
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_resources.py -q
uv run mypy src
git add src/truenas_mcp/resources.py tests/unit/test_resources.py
git commit -m "feat(resources): truenas://system/info, pools, datasets/{pool}"
```

---

## Task 13: Storage domain — write tools

**Files:**
- Modify: `src/truenas_mcp/domains/storage.py`
- Modify: `tests/unit/test_domain_storage.py`

Tools (gated by `allow_write=True`): `create_dataset`, `delete_dataset`, `create_snapshot`, `delete_snapshot`, `run_replication`. The two job-returning calls (`delete_dataset`, `run_replication`) use `call_job_tool`; others use `call_tool`.

- [ ] **Step 1: Tests**

Append to `tests/unit/test_domain_storage.py`:

```python
@pytest.mark.asyncio
async def test_write_tools_absent_when_allow_write_false(mcp_and_client) -> None:
    mcp, _ = mcp_and_client
    storage.register(mcp, allow_write=False)
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert "create_dataset" not in names
    assert "delete_dataset" not in names


@pytest.mark.asyncio
async def test_create_dataset_sync(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)
    client.responses["pool.dataset.create"] = {"id": "tank/foo"}
    out = await _invoke(mcp, "create_dataset",
                        {"pool": "tank", "name": "foo"})
    assert out == {"id": "tank/foo"}
    method, params = client.calls[-1]
    assert method == "pool.dataset.create"
    assert params == [{"name": "tank/foo"}]


@pytest.mark.asyncio
async def test_create_dataset_passes_quota(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)
    client.responses["pool.dataset.create"] = {}
    await _invoke(mcp, "create_dataset",
                  {"pool": "tank", "name": "foo", "quota_bytes": 1024})
    _, params = client.calls[-1]
    assert params == [{"name": "tank/foo", "quota": 1024}]


@pytest.mark.asyncio
async def test_delete_dataset_is_job(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)

    async def fake_call_job(method, params=None, **_):
        client.calls.append(("JOB:" + method, params))
        return None
    client.call_job = fake_call_job  # type: ignore[attr-defined]

    await _invoke(mcp, "delete_dataset",
                  {"path": "tank/foo", "recursive": True})
    method, params = client.calls[-1]
    assert method == "JOB:pool.dataset.delete"
    assert params == ["tank/foo", {"recursive": True}]


@pytest.mark.asyncio
async def test_create_snapshot(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)
    client.responses["pool.snapshot.create"] = {"id": "tank/foo@snap1"}
    await _invoke(mcp, "create_snapshot",
                  {"dataset": "tank/foo", "name": "snap1"})
    _, params = client.calls[-1]
    assert params == [{"dataset": "tank/foo", "name": "snap1"}]


@pytest.mark.asyncio
async def test_delete_snapshot(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)
    client.responses["pool.snapshot.delete"] = True
    await _invoke(mcp, "delete_snapshot", {"id": "tank/foo@snap1"})
    method, params = client.calls[-1]
    assert method == "pool.snapshot.delete"
    assert params == ["tank/foo@snap1"]


@pytest.mark.asyncio
async def test_run_replication_is_job(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=True)

    async def fake_call_job(method, params=None, **_):
        client.calls.append(("JOB:" + method, params))
        return {"ok": True}
    client.call_job = fake_call_job  # type: ignore[attr-defined]

    await _invoke(mcp, "run_replication", {"id": 3})
    method, params = client.calls[-1]
    assert method == "JOB:replication.run"
    assert params == [3]
```

- [ ] **Step 2: Implement**

Add input models near the top of `storage.py` (after existing models):

```python
class CreateDatasetInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    pool: str
    name: str = Field(description="Dataset name under the pool, e.g. 'foo' "
                                   "or 'foo/bar'.")
    quota_bytes: int | None = Field(default=None, ge=0)
    refquota_bytes: int | None = Field(default=None, ge=0)


class DeleteDatasetInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str
    recursive: bool = False
    force: bool = False


class CreateSnapshotInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    dataset: str
    name: str
    recursive: bool = False


class DeleteSnapshotInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str = Field(description="Full snapshot id, e.g. 'tank/foo@snap1'.")


class RunReplicationInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: int = Field(description="Replication task id.")
```

Add this import near the top:

```python
from .._tool import call_job_tool
```

Replace the body of `_register_write` with:

```python
def _register_write(mcp: FastMCP) -> None:

    @mcp.tool
    async def create_dataset(input: CreateDatasetInput, ctx: Context) -> dict:
        """Create a dataset. Destructive: does not check for existing data."""
        payload: dict[str, Any] = {"name": f"{input.pool}/{input.name}"}
        if input.quota_bytes is not None:
            payload["quota"] = input.quota_bytes
        if input.refquota_bytes is not None:
            payload["refquota"] = input.refquota_bytes
        return await call_tool(ctx, "pool.dataset.create", [payload])

    @mcp.tool
    async def delete_dataset(input: DeleteDatasetInput, ctx: Context) -> Any:
        """Delete a dataset. Destructive. Runs as a TrueNAS job."""
        opts: dict[str, Any] = {}
        if input.recursive:
            opts["recursive"] = True
        if input.force:
            opts["force"] = True
        params: list[Any] = [input.path]
        if opts:
            params.append(opts)
        return await call_job_tool(ctx, "pool.dataset.delete", params)

    @mcp.tool
    async def create_snapshot(input: CreateSnapshotInput, ctx: Context) -> dict:
        """Create a ZFS snapshot."""
        payload: dict[str, Any] = {"dataset": input.dataset, "name": input.name}
        if input.recursive:
            payload["recursive"] = True
        return await call_tool(ctx, "pool.snapshot.create", [payload])

    @mcp.tool
    async def delete_snapshot(input: DeleteSnapshotInput, ctx: Context) -> Any:
        """Delete a ZFS snapshot by id (e.g. 'tank/foo@snap1')."""
        return await call_tool(ctx, "pool.snapshot.delete", [input.id])

    @mcp.tool
    async def run_replication(input: RunReplicationInput, ctx: Context) -> Any:
        """Run a replication task by id. Runs as a TrueNAS job."""
        return await call_job_tool(ctx, "replication.run", [input.id])
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_storage.py -q
uv run mypy src
git add src/truenas_mcp/domains/storage.py tests/unit/test_domain_storage.py
git commit -m "feat(storage): write tools — create/delete dataset & snapshot, run_replication"
```

---

## Task 14: Sharing domain — write tools

**Files:**
- Modify: `src/truenas_mcp/domains/sharing.py`
- Modify: `tests/unit/test_domain_sharing.py`

Tools: `create_nfs_share`, `delete_nfs_share`, `create_smb_share`, `delete_smb_share`. All synchronous TrueNAS calls (no jobs).

- [ ] **Step 1: Tests**

Append to `tests/unit/test_domain_sharing.py`:

```python
@pytest.mark.asyncio
async def test_share_writes_hidden_when_allow_write_false(mcp_and_client) -> None:
    mcp, _ = mcp_and_client
    sharing.register(mcp, allow_write=False)
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert "create_nfs_share" not in names
    assert "delete_smb_share" not in names


@pytest.mark.asyncio
async def test_create_nfs_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.nfs.create"] = {"id": 1}
    await _invoke(mcp, "create_nfs_share",
                  {"path": "/mnt/tank/foo", "comment": "exports",
                   "hosts": ["10.0.0.0/24"]})
    method, params = client.calls[-1]
    assert method == "sharing.nfs.create"
    assert params == [{"path": "/mnt/tank/foo", "comment": "exports",
                       "hosts": ["10.0.0.0/24"]}]


@pytest.mark.asyncio
async def test_delete_nfs_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.nfs.delete"] = True
    await _invoke(mcp, "delete_nfs_share", {"id": 1})
    assert client.calls[-1] == ("sharing.nfs.delete", [1])


@pytest.mark.asyncio
async def test_create_smb_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.smb.create"] = {"id": 1}
    await _invoke(mcp, "create_smb_share",
                  {"path": "/mnt/tank/foo", "name": "foo"})
    _, params = client.calls[-1]
    assert params == [{"path": "/mnt/tank/foo", "name": "foo"}]


@pytest.mark.asyncio
async def test_delete_smb_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.smb.delete"] = True
    await _invoke(mcp, "delete_smb_share", {"id": 5})
    assert client.calls[-1] == ("sharing.smb.delete", [5])
```

- [ ] **Step 2: Implement**

Add to `src/truenas_mcp/domains/sharing.py` (after the existing imports add `from typing import Any`, then add the input models and replace `_register_write`):

```python
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .._tool import call_tool


class CreateNfsShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str
    comment: str | None = None
    hosts: list[str] = Field(default_factory=list)
    networks: list[str] = Field(default_factory=list)
    enabled: bool = True


class DeleteShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: int


class CreateSmbShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str
    name: str
    comment: str | None = None
    enabled: bool = True
    purpose: str | None = None
```

Replace `_register_write`:

```python
def _register_write(mcp: FastMCP) -> None:

    def _strip(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if v not in (None, [], "")}

    @mcp.tool
    async def create_nfs_share(input: CreateNfsShareInput, ctx: Context) -> dict:
        """Create an NFS share."""
        return await call_tool(ctx, "sharing.nfs.create",
                               [_strip(input.model_dump())])

    @mcp.tool
    async def delete_nfs_share(input: DeleteShareInput, ctx: Context) -> Any:
        """Delete an NFS share by id."""
        return await call_tool(ctx, "sharing.nfs.delete", [input.id])

    @mcp.tool
    async def create_smb_share(input: CreateSmbShareInput, ctx: Context) -> dict:
        """Create an SMB share."""
        return await call_tool(ctx, "sharing.smb.create",
                               [_strip(input.model_dump())])

    @mcp.tool
    async def delete_smb_share(input: DeleteShareInput, ctx: Context) -> Any:
        """Delete an SMB share by id."""
        return await call_tool(ctx, "sharing.smb.delete", [input.id])
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_sharing.py -q
uv run mypy src
git add src/truenas_mcp/domains/sharing.py tests/unit/test_domain_sharing.py
git commit -m "feat(sharing): write tools — create/delete NFS and SMB shares"
```

---

## Task 15: System domain — service control write tools

**Files:**
- Modify: `src/truenas_mcp/domains/system.py`
- Modify: `tests/unit/test_domain_system.py`

Tools: `start_service`, `stop_service`, `restart_service`. All return jobs.

- [ ] **Step 1: Tests**

Append to `tests/unit/test_domain_system.py`:

```python
@pytest.mark.asyncio
async def test_service_controls_hidden_when_allow_write_false(mcp_and_client) -> None:
    mcp, _ = mcp_and_client
    system.register(mcp, allow_write=False)
    from fastmcp import Client
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    for n in ("start_service", "stop_service", "restart_service"):
        assert n not in names


@pytest.mark.parametrize("tool,method", [
    ("start_service", "service.start"),
    ("stop_service", "service.stop"),
    ("restart_service", "service.restart"),
])
@pytest.mark.asyncio
async def test_service_control_runs_as_job(mcp_and_client, tool, method) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=True)

    async def fake_call_job(m, p=None, **_):
        client.calls.append(("JOB:" + m, p))
        return True
    client.call_job = fake_call_job  # type: ignore[attr-defined]

    from fastmcp import Client
    async with Client(mcp) as c:
        await c.call_tool(tool, {"service": "ssh"})
    assert client.calls[-1] == ("JOB:" + method, ["ssh"])
```

- [ ] **Step 2: Implement**

Add to `src/truenas_mcp/domains/system.py`:

```python
from pydantic import BaseModel, ConfigDict


class ServiceInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    service: str
```

Add the call-job import:

```python
from .._tool import call_tool, call_job_tool, query_tool
```

Replace `_register_write`:

```python
def _register_write(mcp: FastMCP) -> None:

    @mcp.tool
    async def start_service(input: ServiceInput, ctx: Context) -> bool:
        """Start a TrueNAS service (e.g. 'ssh', 'smb'). Runs as a job."""
        return await call_job_tool(ctx, "service.start", [input.service])

    @mcp.tool
    async def stop_service(input: ServiceInput, ctx: Context) -> bool:
        """Stop a TrueNAS service. Runs as a job."""
        return await call_job_tool(ctx, "service.stop", [input.service])

    @mcp.tool
    async def restart_service(input: ServiceInput, ctx: Context) -> bool:
        """Restart a TrueNAS service. Runs as a job."""
        return await call_job_tool(ctx, "service.restart", [input.service])
```

- [ ] **Step 3: Run, type-check, commit**

```bash
uv run pytest tests/unit/test_domain_system.py -q
uv run mypy src
git add src/truenas_mcp/domains/system.py tests/unit/test_domain_system.py
git commit -m "feat(system): write tools — start/stop/restart service"
```

---

## Task 16: Live integration smoke test

**Files:**
- Create: `tests/integration/test_live_smoke.py`

This is the only test that touches a real TrueNAS. It is skipped unless `TRUENAS_INTEGRATION=1` is set.

- [ ] **Step 1: Write the smoke test**

```python
# tests/integration/test_live_smoke.py
from __future__ import annotations

import os

import pytest

from truenas_mcp.client import TrueNASClient

pytestmark = pytest.mark.integration

INTEGRATION = os.environ.get("TRUENAS_INTEGRATION") == "1"


@pytest.fixture
async def live_client():
    if not INTEGRATION:
        pytest.skip("set TRUENAS_INTEGRATION=1 and TRUENAS_URL/TRUENAS_API_KEY "
                    "to run live integration tests")
    client = TrueNASClient(
        url=os.environ["TRUENAS_URL"],
        api_key=os.environ["TRUENAS_API_KEY"],
        username=os.environ.get("TRUENAS_USERNAME", "root"),
        verify_tls=os.environ.get("TRUENAS_VERIFY_TLS", "1") != "0",
    )
    await client.connect()
    try:
        yield client
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_system_info_returns_version(live_client) -> None:
    info = await live_client.call("system.info")
    assert "version" in info


@pytest.mark.asyncio
async def test_pool_query_returns_list(live_client) -> None:
    pools = await live_client.query("pool.query", [], {"limit": 5})
    assert isinstance(pools, list)


@pytest.mark.asyncio
async def test_service_query_includes_known_services(live_client) -> None:
    services = await live_client.query("service.query", [], {})
    names = {s["service"] for s in services}
    assert names & {"ssh", "smb", "nfs"}, names
```

- [ ] **Step 2: Run locally (optional) and commit**

```bash
# Local-only sanity check; skip if you don't have a TrueNAS to test against.
# export TRUENAS_INTEGRATION=1
# export TRUENAS_URL=wss://nas.example.com/websocket
# export TRUENAS_API_KEY=...
# uv run pytest tests/integration -q

# Default CI run skips it:
uv run pytest -q

git add tests/integration/test_live_smoke.py
git commit -m "test(integration): live smoke for system.info, pool.query, service.query"
```

---

## Task 17: README deployment recipes

**Files:**
- Modify: `README.md`

Add three sections: Claude Desktop, Claude Code, and HTTP-behind-Traefik.

- [ ] **Step 1: Edit README**

Replace the README quickstart with the version below:

```markdown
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
| `TRUENAS_URL` | `wss://nas.example.com/websocket` |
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
        "TRUENAS_URL": "wss://nas.example.com/websocket",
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
        "TRUENAS_URL": "wss://nas.example.com/websocket",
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
      TRUENAS_URL: wss://nas.example.com/websocket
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
uv run pytest                            # unit tests
TRUENAS_INTEGRATION=1 uv run pytest -m integration   # live smoke
uv run ruff check . && uv run ruff format .
uv run mypy src
```

## License

MIT
```

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: README deployment recipes for stdio, Claude Desktop/Code, Traefik HTTP"
```

---

## Task 18: Full suite + release-ready check

**Files:** none

- [ ] **Step 1: Run the full pipeline**

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest -q --cov=src --cov-report=term-missing
```

Expected:
- ruff: clean
- mypy: 0 errors in `src`
- pytest: every test under `tests/unit/` passes; integration tests are skipped
- coverage: ≥ 80% on `client`, `query`, `errors`, `_tool`, and `domains/*`

- [ ] **Step 2: Tag a v0.1.0 candidate (optional)**

```bash
git tag -a v0.1.0 -m "v0.1.0 — initial read tool surface + gated writes"
```

(Do not push the tag without confirmation.)

---

## Self-review checklist (post-implementation)

- [ ] Every tool in the spec table appears in a domain module.
- [ ] Every write tool is inside `_register_write` and gated by `allow_write=True`.
- [ ] `TrueNASClient` does not log the API key.
- [ ] `Settings.api_key` is `SecretStr` everywhere (verified by mypy on `get_secret_value()`).
- [ ] No `print()` calls; all logging via `structlog` to stderr.
- [ ] `pyproject.toml` console scripts both work via `uv run`.
- [ ] README matches CLAUDE.md env table.

---

## Out of scope (deferred, not in this plan)

- VMs / virt instances / apps / catalog / docker
- TrueNAS event subscriptions
- 2FA, full auth surface, session expiry handling beyond reconnect
- Progress reporting via `ctx.report_progress` (post-v0.1)
- Caching read tools (post-v0.1)
