from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP

from .._tool import call_tool


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    @mcp.tool
    async def get_system_info(ctx: Context) -> dict[str, Any]:
        """Return TrueNAS version, hostname, uptime, hardware summary."""
        result: dict[str, Any] = await call_tool(ctx, "system.info")
        return result

    @mcp.tool
    async def get_network_config(ctx: Context) -> dict[str, Any]:
        """Return the global network configuration."""
        result: dict[str, Any] = await call_tool(ctx, "network.configuration.config")
        return result

    @mcp.tool
    async def get_update_status(ctx: Context) -> dict[str, Any]:
        """Return the current update status."""
        result: dict[str, Any] = await call_tool(ctx, "update.status")
        return result


def _register_write(mcp: FastMCP) -> None:
    pass
