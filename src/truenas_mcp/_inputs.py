from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .query import QueryFilter, QueryOptions


class QueryInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    filters: list[QueryFilter] = Field(default_factory=list)
    options: QueryOptions = Field(default_factory=QueryOptions)
