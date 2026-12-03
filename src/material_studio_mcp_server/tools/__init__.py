"""Tool package: one module per domain, one shared FastMCP instance."""
from __future__ import annotations

# importing the modules registers their tools on `mcp`
from . import (
    build,  # noqa: F401,E402
    library,  # noqa: F401,E402
    simulate,  # noqa: F401,E402
    status,  # noqa: F401,E402
    structure,  # noqa: F401,E402
)
from ._base import mcp, runner

__all__ = ["mcp", "runner"]
