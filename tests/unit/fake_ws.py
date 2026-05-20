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
