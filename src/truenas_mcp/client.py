from __future__ import annotations

import asyncio
import itertools
import json
import ssl
from typing import Any

import structlog
import websockets
from websockets.asyncio.client import ClientConnection, connect

from .errors import JobError, TransportError, from_jsonrpc_error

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

    async def _reconnect(self) -> None:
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
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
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
            raise JobError(f"job {method} ended in state {state}: {err}",
                           data=result)
        return result.get("result")

    async def query(
        self,
        method: str,
        filters: list[Any] | None = None,
        options: dict[str, Any] | None = None,
    ) -> Any:
        return await self.call(method, [filters or [], options or {}])
