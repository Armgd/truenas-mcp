from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP

from .._inputs import QueryInput
from .._tool import query_tool


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    async def _q(ctx: Context, method: str, input: QueryInput) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = await query_tool(
            ctx, method,
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )
        return result

    @mcp.tool
    async def list_nfs_shares(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List NFS shares."""
        return await _q(ctx, "sharing.nfs.query", input)

    @mcp.tool
    async def list_smb_shares(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List SMB shares."""
        return await _q(ctx, "sharing.smb.query", input)

    @mcp.tool
    async def list_iscsi_targets(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List iSCSI targets."""
        return await _q(ctx, "iscsi.target.query", input)

    @mcp.tool
    async def list_nvmet_subsystems(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List NVMe-oF subsystems."""
        return await _q(ctx, "nvmet.subsys.query", input)


def _register_write(mcp: FastMCP) -> None:
    pass
