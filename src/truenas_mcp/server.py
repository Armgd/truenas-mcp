from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastmcp import FastMCP

from . import resources as res
from .client import TrueNASClient
from .config import Settings
from .domains import sharing, storage, system

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastMCP) -> AsyncIterator[dict[str, Any]]:
    settings = Settings()
    client = TrueNASClient(
        url=settings.url,
        api_key=settings.api_key.get_secret_value(),
        username=settings.username,
        verify_tls=settings.verify_tls,
    )
    await client.connect()
    try:
        yield {"client": client, "settings": settings}
    finally:
        await client.close()


def build_server() -> FastMCP:
    settings = Settings()
    mcp = FastMCP("truenas", lifespan=lifespan)
    storage.register(mcp, allow_write=settings.allow_write)
    sharing.register(mcp, allow_write=settings.allow_write)
    system.register(mcp, allow_write=settings.allow_write)
    res.register(mcp)
    return mcp


def run_stdio() -> None:
    build_server().run(transport="stdio", show_banner=False)


def run_http() -> None:
    settings = Settings()
    build_server().run(
        transport=settings.mcp_transport,
        host=settings.mcp_host,
        port=settings.mcp_port,
        show_banner=False,
    )
