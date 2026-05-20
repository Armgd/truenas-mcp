from __future__ import annotations

from typing import Any, Protocol

from fastmcp.exceptions import ToolError

from .errors import AuthError, JobError, NotFoundError, TrueNASError, ValidationError


class _CtxLike(Protocol):
    @property
    def lifespan_context(self) -> Any: ...


class _ClientLike(Protocol):
    async def call(self, method: str,
                   params: list[Any] | dict[str, Any] | None = ...,
                   **kwargs: Any) -> Any: ...

    async def call_job(self, method: str,
                       params: list[Any] | dict[str, Any] | None = ...,
                       **kwargs: Any) -> Any: ...

    async def query(self, method: str,
                    filters: list[Any] | None = ...,
                    options: dict[str, Any] | None = ...) -> Any: ...


def get_client(ctx: _CtxLike) -> _ClientLike:
    client: _ClientLike = ctx.lifespan_context["client"]
    return client


def _to_tool_error(exc: TrueNASError) -> ToolError:
    if isinstance(exc, AuthError):
        return ToolError(f"TrueNAS auth failed: {exc}")
    if isinstance(exc, ValidationError):
        return ToolError(f"TrueNAS rejected the request: {exc}")
    if isinstance(exc, NotFoundError):
        return ToolError(f"Not found: {exc}")
    if isinstance(exc, JobError):
        return ToolError(f"TrueNAS job failed: {exc}")
    return ToolError(f"TrueNAS error: {exc}")


async def call_tool(
    ctx: _CtxLike,
    method: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.call(method, params)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc


async def call_job_tool(
    ctx: _CtxLike,
    method: str,
    params: list[Any] | dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.call_job(method, params)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc


async def query_tool(
    ctx: _CtxLike,
    method: str,
    filters: list[Any] | None = None,
    options: dict[str, Any] | None = None,
) -> Any:
    client = get_client(ctx)
    try:
        return await client.query(method, filters, options)
    except TrueNASError as exc:
        raise _to_tool_error(exc) from exc
