from __future__ import annotations

from typing import Any

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from .._inputs import QueryInput
from .._tool import call_tool, query_tool


class GetPoolInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    id_or_name: int | str


class GetDatasetInput(BaseModel):
    model_config = ConfigDict(frozen=True)
    path: str = Field(description="Dataset path, e.g. 'tank/foo'.")


class ListDatasetsInput(QueryInput):
    pool: str | None = Field(default=None,
                             description="Optional pool to scope the listing.")


class ListSnapshotsInput(QueryInput):
    dataset: str | None = Field(default=None,
                                description="Optional dataset path to scope.")


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:

    async def _query(ctx: Context, method: str,
                     filters: list[Any], opts: dict[str, Any]) -> Any:
        return await query_tool(ctx, method, filters, opts)

    @mcp.tool
    async def list_pools(input: QueryInput, ctx: Context) -> list[dict[str, Any]]:
        """List ZFS pools."""
        result: list[dict[str, Any]] = await _query(
            ctx, "pool.query",
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )
        return result

    @mcp.tool
    async def get_pool(input: GetPoolInput, ctx: Context) -> dict[str, Any]:
        """Get a pool by id (int) or name (str)."""
        if isinstance(input.id_or_name, int):
            result: dict[str, Any] = await call_tool(
                ctx, "pool.get_instance", [input.id_or_name]
            )
            return result
        results = await query_tool(
            ctx, "pool.query",
            [["name", "=", input.id_or_name]], {"limit": 1},
        )
        if not results:
            raise ToolError(f"Pool '{input.id_or_name}' not found")
        first: dict[str, Any] = results[0]
        return first

    @mcp.tool
    async def list_datasets(
        input: ListDatasetsInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List datasets, optionally scoped to a pool."""
        filters = [f.to_truenas() for f in input.filters]
        if input.pool:
            filters.append(["pool", "=", input.pool])
        result: list[dict[str, Any]] = await _query(
            ctx, "pool.dataset.query", filters, input.options.to_truenas()
        )
        return result

    @mcp.tool
    async def get_dataset(input: GetDatasetInput, ctx: Context) -> dict[str, Any]:
        """Get a dataset by path."""
        result: dict[str, Any] = await call_tool(
            ctx, "pool.dataset.get_instance", [input.path]
        )
        return result

    @mcp.tool
    async def list_snapshots(
        input: ListSnapshotsInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List snapshots, optionally scoped to a dataset."""
        filters = [f.to_truenas() for f in input.filters]
        if input.dataset:
            filters.append(["dataset", "=", input.dataset])
        result: list[dict[str, Any]] = await _query(
            ctx, "pool.snapshot.query", filters, input.options.to_truenas()
        )
        return result

    @mcp.tool
    async def list_replication_tasks(
        input: QueryInput, ctx: Context
    ) -> list[dict[str, Any]]:
        """List replication tasks."""
        result: list[dict[str, Any]] = await _query(
            ctx, "replication.query",
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )
        return result

    @mcp.tool
    async def list_disks(input: QueryInput, ctx: Context) -> list[dict[str, Any]]:
        """List physical disks."""
        result: list[dict[str, Any]] = await _query(
            ctx, "disk.query",
            [f.to_truenas() for f in input.filters],
            input.options.to_truenas(),
        )
        return result


def _register_write(mcp: FastMCP) -> None:
    pass
