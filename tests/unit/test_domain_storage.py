from __future__ import annotations

from contextlib import asynccontextmanager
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

    @asynccontextmanager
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
    assert await _invoke(mcp, "list_pools", {"input": {}}) == [{"name": "tank"}]


@pytest.mark.asyncio
async def test_get_pool_by_id(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.get_instance"] = {"name": "tank"}
    out = await _invoke(mcp, "get_pool", {"input": {"id_or_name": 1}})
    assert out == {"name": "tank"}
    assert client.calls[-1] == ("pool.get_instance", [1])


@pytest.mark.asyncio
async def test_get_pool_by_name_uses_filter_lookup(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.query"] = [{"id": 1, "name": "tank"}]
    out = await _invoke(mcp, "get_pool", {"input": {"id_or_name": "tank"}})
    assert out == {"id": 1, "name": "tank"}
    method, params = client.calls[-1]
    assert method == "pool.query"
    assert params == [[["name", "=", "tank"]], {"limit": 1}]


@pytest.mark.asyncio
async def test_list_datasets_optional_pool_filter(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.dataset.query"] = []
    await _invoke(mcp, "list_datasets", {"input": {"pool": "tank"}})
    method, params = client.calls[-1]
    filters, _ = params
    assert filters == [["pool", "=", "tank"]]


@pytest.mark.asyncio
async def test_get_dataset(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.dataset.get_instance"] = {"id": "tank/foo"}
    out = await _invoke(mcp, "get_dataset", {"input": {"path": "tank/foo"}})
    assert out == {"id": "tank/foo"}
    assert client.calls[-1] == ("pool.dataset.get_instance", ["tank/foo"])


@pytest.mark.asyncio
async def test_list_snapshots(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["pool.snapshot.query"] = []
    await _invoke(mcp, "list_snapshots", {"input": {"dataset": "tank/foo"}})
    method, params = client.calls[-1]
    filters, _ = params
    assert filters == [["dataset", "=", "tank/foo"]]


@pytest.mark.asyncio
async def test_list_replication_tasks(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["replication.query"] = []
    await _invoke(mcp, "list_replication_tasks", {"input": {}})
    assert client.calls[-1][0] == "replication.query"


@pytest.mark.asyncio
async def test_list_disks(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    storage.register(mcp, allow_write=False)
    client.responses["disk.query"] = []
    await _invoke(mcp, "list_disks", {"input": {}})
    assert client.calls[-1][0] == "disk.query"
