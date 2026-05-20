from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP
from pydantic import BaseModel, ConfigDict

from .._inputs import QueryInput
from .._tool import call_job_tool, call_tool, query_tool


class ServiceInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    service: str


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

    @mcp.tool
    async def start_service(input: ServiceInput, ctx: Context) -> Any:
        """Start a TrueNAS service (e.g. 'ssh', 'smb'). Runs as a job."""
        return await call_job_tool(ctx, "service.start", [input.service])

    @mcp.tool
    async def stop_service(input: ServiceInput, ctx: Context) -> Any:
        """Stop a TrueNAS service. Runs as a job."""
        return await call_job_tool(ctx, "service.stop", [input.service])

    @mcp.tool
    async def restart_service(input: ServiceInput, ctx: Context) -> Any:
        """Restart a TrueNAS service. Runs as a job."""
        return await call_job_tool(ctx, "service.restart", [input.service])
