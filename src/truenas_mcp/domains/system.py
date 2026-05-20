from __future__ import annotations

from fastmcp import FastMCP


def register(mcp: FastMCP, *, allow_write: bool) -> None:
    _register_read(mcp)
    if allow_write:
        _register_write(mcp)


def _register_read(mcp: FastMCP) -> None:
    pass


def _register_write(mcp: FastMCP) -> None:
    pass
