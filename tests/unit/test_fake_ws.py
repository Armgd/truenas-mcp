import json

import pytest
import websockets


@pytest.mark.asyncio
async def test_fake_responds_to_auth(fake_nas) -> None:
    async with websockets.connect(fake_nas.url) as ws:
        await ws.send(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "auth.login_with_api_key",
                    "params": ["root", "key"],
                }
            )
        )
        resp = json.loads(await ws.recv())
    assert resp == {"jsonrpc": "2.0", "id": 1, "result": True}
    assert fake_nas.calls == [("auth.login_with_api_key", ["root", "key"])]


@pytest.mark.asyncio
async def test_fake_returns_error_for_unknown_method(fake_nas) -> None:
    async with websockets.connect(fake_nas.url) as ws:
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope"}))
        resp = json.loads(await ws.recv())
    assert resp["error"]["code"] == -32601
