from __future__ import annotations

from typing import Any

from .errors import TransportError


class TrueNASClient:
    def __init__(
        self,
        url: str,
        api_key: str,
        *,
        username: str = "root",
        verify_tls: bool = True,
    ) -> None:
        self.url = url
        self._api_key = api_key
        self.username = username
        self.verify_tls = verify_tls

    async def connect(self) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        raise NotImplementedError

    async def call(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        timeout: float = 30.0,
    ) -> Any:
        raise NotImplementedError

    async def call_job(
        self,
        method: str,
        params: list[Any] | dict[str, Any] | None = None,
        *,
        job_timeout: float = 300.0,
    ) -> Any:
        raise NotImplementedError

    async def query(
        self,
        method: str,
        filters: list[Any] | None = None,
        options: dict[str, Any] | None = None,
    ) -> Any:
        return await self.call(method, [filters or [], options or {}])
