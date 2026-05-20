import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import AuthError, TrueNASError, ValidationError


@pytest.mark.asyncio
async def test_auth_error_is_raised(fake_nas) -> None:
    fake_nas.error("system.info", -32001, "no")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(AuthError):
            await client.call("system.info")
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_validation_error_is_raised(fake_nas) -> None:
    fake_nas.error("pool.create", -32002, "bad")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(ValidationError):
            await client.call("pool.create", [])
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_unknown_code_falls_back_to_truenaserror(fake_nas) -> None:
    fake_nas.error("nope", -32601, "missing")
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(TrueNASError) as exc:
            await client.call("nope")
        assert exc.value.code == -32601
    finally:
        await client.close()
