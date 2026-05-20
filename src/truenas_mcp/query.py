from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

QueryOp = Literal["=", "!=", ">", "<", ">=", "<=", "~", "in", "nin", "rin"]


class QueryFilter(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: str
    op: QueryOp
    value: Any

    def to_truenas(self) -> list[Any]:
        return [self.field, self.op, self.value]


class QueryOptions(BaseModel):
    model_config = ConfigDict(frozen=True)

    limit: int | None = Field(default=None, ge=1, le=1000)
    offset: int = Field(default=0, ge=0)
    order_by: list[str] | None = None
    count: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)

    def to_truenas(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.limit is not None:
            out["limit"] = self.limit
        if self.offset:
            out["offset"] = self.offset
        if self.order_by:
            out["order_by"] = list(self.order_by)
        if self.count:
            out["count"] = True
        if self.extra:
            out["extra"] = dict(self.extra)
        return out


def build_query_params(
    filters: list[QueryFilter] | None, options: QueryOptions | None
) -> list[Any]:
    return [
        [f.to_truenas() for f in (filters or [])],
        (options or QueryOptions()).to_truenas(),
    ]
