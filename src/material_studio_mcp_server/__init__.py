"""MCP server for BIOVIA Materials Studio automation."""

__version__ = "0.4.1"

from .discovery import Settings, load, workspace_root  # noqa: E402
from .job import JobResult, Runner, RunnerUnavailable  # noqa: E402
from .server import main, mcp, runner  # noqa: E402

__all__ = [
    "__version__",
    "Settings",
    "load",
    "workspace_root",
    "JobResult",
    "Runner",
    "RunnerUnavailable",
    "main",
    "mcp",
    "runner",
]
