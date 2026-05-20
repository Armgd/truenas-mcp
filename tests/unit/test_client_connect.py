import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import AuthError


@pytest.mark.asyncio
async def test_connect_authenticates_with_api_key(fake_nas) -> None:
    fake_nas.respond("auth.login_with_api_key", True)
    client = TrueNASClient(fake_nas.url, api_key="secret", username="admin",
                           verify_tls=False)
    await client.connect()
    try:
        assert fake_nas.calls == [("auth.login_with_api_key", ["admin", "secret"])]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_connect_raises_auth_error_on_failure(fake_nas) -> None:
    fake_nas.error("auth.login_with_api_key", -32001, "bad key")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    with pytest.raises(AuthError):
        await client.connect()


@pytest.mark.asyncio
async def test_close_is_idempotent(fake_nas) -> None:
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    await client.close()
    await client.close()
