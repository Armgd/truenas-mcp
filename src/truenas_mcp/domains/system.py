from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP

from .._inputs import QueryInput
from .._tool import call_tool, query_tool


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

    async def _q(ctx: Context, method: str, input: QueryInput) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await query_tool(
            ctx, method,
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )
        return result

    @mcp.tool
    async def list_services(input: QueryInput, ctx: Context) -> list[dict[str, Any]]:
        """List services (use filters to narrow, e.g. service = 'ssh')."""
        return await _q(ctx, "service.query", input)

    @mcp.tool
    async def list_users(input: QueryInput, ctx: Context) -> list[dict[str, Any]]:
        """List local users."""
        return await _q(ctx, "user.query", input)

    @mcp.tool
    async def list_certificates(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List certificates."""
        return await _q(ctx, "certificate.query", input)


def _register_write(mcp: FastMCP) -> None:
    pass
