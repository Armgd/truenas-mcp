import pytest

from truenas_mcp.client import TrueNASClient


@pytest.mark.asyncio
async def test_reconnects_after_unexpected_close(fake_nas) -> None:
    fake_nas.respond("system.info", {"v": 1})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        assert await client.call("system.info") == {"v": 1}
        assert client._ws is not None
        await client._ws.close()
        assert await client.call("system.info") == {"v": 1}
    finally:
        await client.close()
