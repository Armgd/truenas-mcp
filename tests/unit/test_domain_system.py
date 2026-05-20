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


@pytest.mark.asyncio
async def test_list_services_passes_filters_and_options(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["service.query"] = [{"service": "ssh", "state": "RUNNING"}]
    out = await _invoke(
        mcp,
        client,
        "list_services",
        {
            "input": {
                "filters": [{"field": "service", "op": "=", "value": "ssh"}],
                "options": {"limit": 10},
            }
        },
    )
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
    out = await _invoke(mcp, client, "list_users", {"input": {}})
    assert out == [{"username": "root"}]
    method, params = client.calls[-1]
    assert method == "user.query"
    assert params == [[], {}]


@pytest.mark.asyncio
async def test_list_certificates(mcp_and_client) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=False)
    client.responses["certificate.query"] = []
    out = await _invoke(mcp, client, "list_certificates", {"input": {}})
    assert out == []


@pytest.mark.asyncio
async def test_service_controls_hidden_when_allow_write_false(mcp_and_client) -> None:
    mcp, _ = mcp_and_client
    system.register(mcp, allow_write=False)
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    for n in ("start_service", "stop_service", "restart_service"):
        assert n not in names


@pytest.mark.parametrize(
    "tool,method",
    [
        ("start_service", "service.start"),
        ("stop_service", "service.stop"),
        ("restart_service", "service.restart"),
    ],
)
@pytest.mark.asyncio
async def test_service_control_runs_as_job(mcp_and_client, tool, method) -> None:
    mcp, client = mcp_and_client
    system.register(mcp, allow_write=True)

    async def fake_call_job(m, p=None, **_):
        client.calls.append(("JOB:" + m, p))
        return True

    client.call_job = fake_call_job  # type: ignore[attr-defined]

    async with Client(mcp) as c:
        await c.call_tool(tool, {"input": {"service": "ssh"}})
    assert client.calls[-1] == ("JOB:" + method, ["ssh"])
