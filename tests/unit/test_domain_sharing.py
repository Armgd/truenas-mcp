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
