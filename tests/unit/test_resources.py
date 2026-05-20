from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from truenas_mcp import resources as res


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.responses: dict[str, Any] = {}

    async def call(self, method, params=None, **_):
        self.calls.append((method, params))
        return self.responses[method]

    async def query(self, method, filters=None, options=None):
        self.calls.append((method, [filters, options]))
        return self.responses[method]


@pytest.fixture
def mcp_and_client():
    client = FakeClient()

    @asynccontextmanager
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
