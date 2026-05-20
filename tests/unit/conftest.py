from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from .fake_ws import FakeTrueNAS, fake_truenas


@pytest.fixture
async def fake_nas() -> AsyncIterator[FakeTrueNAS]:
    async with fake_truenas() as f:
        f.respond("auth.login_with_api_key", True)
        yield f
