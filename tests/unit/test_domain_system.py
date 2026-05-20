from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastmcp import Client, FastMCP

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

    @asynccontextmanager
    async def fake_lifespan(_app):
        yield {"client": client}

    mcp = FastMCP("test", lifespan=fake_lifespan)
    return mcp, client


async def _invoke(mcp: FastMCP, client: FakeClient, name: str, args: dict) -> Any:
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
