import pytest
from fastmcp.exceptions import ToolError

from truenas_mcp._tool import call_tool, get_client
from truenas_mcp.errors import AuthError, TrueNASError


class FakeCtx:
    def __init__(self, client) -> None:
        self.lifespan_context = {"client": client}


class FakeClient:
    def __init__(self, behaviour) -> None:
        self.behaviour = behaviour

    async def call(self, method, params=None, **_):
        return self.behaviour(method, params)


def test_get_client_returns_lifespan_client() -> None:
    c = object()
    assert get_client(FakeCtx(c)) is c


@pytest.mark.asyncio
async def test_call_tool_passes_through_success() -> None:
    client = FakeClient(lambda m, p: {"ok": True})
    out = await call_tool(FakeCtx(client), "x", [])
    assert out == {"ok": True}


@pytest.mark.asyncio
async def test_call_tool_maps_auth_error() -> None:
    def raise_auth(_m, _p):
        raise AuthError("denied", code=-32001)

    client = FakeClient(raise_auth)
    with pytest.raises(ToolError) as exc:
        await call_tool(FakeCtx(client), "x", [])
    assert "auth" in str(exc.value).lower()


@pytest.mark.asyncio
async def test_call_tool_maps_generic_truenaserror() -> None:
    def raise_g(_m, _p):
        raise TrueNASError("kaboom")

    client = FakeClient(raise_g)
    with pytest.raises(ToolError):
        await call_tool(FakeCtx(client), "x", [])
