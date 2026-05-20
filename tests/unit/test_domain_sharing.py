from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from truenas_mcp.domains import sharing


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
    return mcp, client


async def _invoke(mcp, name, args):
    async with Client(mcp) as c:
        return (await c.call_tool(name, args)).data


@pytest.mark.parametrize("tool,method", [
    ("list_nfs_shares",       "sharing.nfs.query"),
    ("list_smb_shares",       "sharing.smb.query"),
    ("list_iscsi_targets",    "iscsi.target.query"),
    ("list_nvmet_subsystems", "nvmet.subsys.query"),
])
@pytest.mark.asyncio
async def test_listing_tool_calls_correct_method(mcp_and_client, tool, method) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=False)
    client.responses[method] = []
    out = await _invoke(mcp, tool, {"input": {}})
    assert out == []
    assert client.calls[-1][0] == method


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
                  {"input": {"path": "/mnt/tank/foo", "comment": "exports",
                             "hosts": ["10.0.0.0/24"]}})
    method, params = client.calls[-1]
    assert method == "sharing.nfs.create"
    assert params == [{"path": "/mnt/tank/foo", "comment": "exports",
                       "hosts": ["10.0.0.0/24"], "enabled": True}]


@pytest.mark.asyncio
async def test_delete_nfs_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.nfs.delete"] = True
    await _invoke(mcp, "delete_nfs_share", {"input": {"id": 1}})
    assert client.calls[-1] == ("sharing.nfs.delete", [1])


@pytest.mark.asyncio
async def test_create_smb_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.smb.create"] = {"id": 1}
    await _invoke(mcp, "create_smb_share",
                  {"input": {"path": "/mnt/tank/foo", "name": "foo"}})
    _, params = client.calls[-1]
    assert params == [{"path": "/mnt/tank/foo", "name": "foo", "enabled": True}]


@pytest.mark.asyncio
async def test_delete_smb_share(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    sharing.register(mcp, allow_write=True)
    client.responses["sharing.smb.delete"] = True
    await _invoke(mcp, "delete_smb_share", {"input": {"id": 5}})
    assert client.calls[-1] == ("sharing.smb.delete", [5])
