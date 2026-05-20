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
