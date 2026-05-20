from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP
from pydantic import BaseModel, ConfigDict, Field

from .._inputs import QueryInput
from .._tool import call_tool, query_tool


class CreateNfsShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str
    comment: str | None = None
    hosts: list[str] = Field(default_factory=list)
    networks: list[str] = Field(default_factory=list)
    enabled: bool = True


class DeleteShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: int


class CreateSmbShareInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str
    name: str
    comment: str | None = None
    enabled: bool = True
    purpose: str | None = None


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

    def _strip(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if v not in (None, [], "")}

    @mcp.tool
    async def create_nfs_share(
        input: CreateNfsShareInput, ctx: Context
    ) -> dict[str, Any]:
        """Create an NFS share."""
        result: dict[str, Any] = await call_tool(
            ctx, "sharing.nfs.create", [_strip(input.model_dump())]
        )
        return result

    @mcp.tool
    async def delete_nfs_share(input: DeleteShareInput, ctx: Context) -> Any:
        """Delete an NFS share by id."""
        return await call_tool(ctx, "sharing.nfs.delete", [input.id])

    @mcp.tool
    async def create_smb_share(
        input: CreateSmbShareInput, ctx: Context
    ) -> dict[str, Any]:
        """Create an SMB share."""
        result: dict[str, Any] = await call_tool(
            ctx, "sharing.smb.create", [_strip(input.model_dump())]
        )
        return result

    @mcp.tool
    async def delete_smb_share(input: DeleteShareInput, ctx: Context) -> Any:
        """Delete an SMB share by id."""
        return await call_tool(ctx, "sharing.smb.delete", [input.id])
