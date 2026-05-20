from __future__ import annotations

import os

import pytest

from truenas_mcp.client import TrueNASClient

pytestmark = pytest.mark.integration

INTEGRATION = os.environ.get("TRUENAS_INTEGRATION") == "1"


@pytest.fixture
async def live_client():
    if not INTEGRATION:
        pytest.skip(
            "set TRUENAS_INTEGRATION=1 and TRUENAS_URL/TRUENAS_API_KEY "
            "to run live integration tests"
        )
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
