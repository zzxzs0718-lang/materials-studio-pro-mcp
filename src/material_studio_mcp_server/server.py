"""MCP server exposing BIOVIA Materials Studio MaterialsScript tools."""
from __future__ import annotations

from . import __version__
from .tools import mcp, runner

__all__ = ["main", "mcp", "runner", "__version__"]


def main() -> None:
    """Console-script entry point."""
    mcp.run()


if __name__ == "__main__":
    main()
