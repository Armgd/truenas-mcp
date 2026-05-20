from __future__ import annotations

import json

from fastmcp import Context, FastMCP

from ._tool import call_tool, query_tool


def register(mcp: FastMCP) -> None:

    @mcp.resource("truenas://system/info")
    async def system_info(ctx: Context) -> str:
        info = await call_tool(ctx, "system.info")
        return json.dumps(info, default=str)

    @mcp.resource("truenas://pools")
    async def pools(ctx: Context) -> str:
        out = await query_tool(ctx, "pool.query", [], {})
        return json.dumps(out, default=str)

    @mcp.resource("truenas://datasets/{pool}")
    async def datasets(pool: str, ctx: Context) -> str:
        out = await query_tool(ctx, "pool.dataset.query",
                               [["pool", "=", pool]], {})
        return json.dumps(out, default=str)
