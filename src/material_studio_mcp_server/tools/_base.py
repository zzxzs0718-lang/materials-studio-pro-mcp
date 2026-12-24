"""Shared plumbing for the tool modules."""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

try:  # the package moved between MCP releases
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover
    from mcp.server.mcpserver import MCPServer as FastMCP  # type: ignore

from ..job import NonAsciiPath, Runner, RunnerUnavailable

mcp = FastMCP("material_studio_mcp")
runner = Runner()


def ok(**payload: Any) -> dict[str, Any]:
    return {"ok": True, **payload}


def fail(message: str, **payload: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, **payload}


def tail(text: str, limit: int = 2000) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else "..." + text[-limit:]


def execute(
    script: str,
    *,
    prefix: str,
    args: Sequence[str] | None = None,
    working_dir: str | None = None,
    timeout_seconds: int | None = None,
    num_cores: int | None = None,
    project: bool = False,
    dry_run: bool = False,
    planned: dict[str, Any] | None = None,
    outputs: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run ``script`` or hand it back unchanged when ``dry_run`` is set."""
    if dry_run:
        return ok(dry_run=True, script=script, planned=planned or {})
    if outputs:
        # Materials Studio's Export() refuses a missing folder: create it first.
        try:
            for target in outputs:
                if target:
                    Path(target).parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return fail(f"cannot create the output directory: {exc}", script=script)
    try:
        result = runner.run(
            script,
            args=args,
            cwd=working_dir,
            timeout_s=timeout_seconds,
            cores=num_cores,
            project=project,
            prefix=prefix,
        )
    except (RunnerUnavailable, NonAsciiPath) as exc:
        return fail(str(exc), script=script)
    except OSError as exc:
        # e.g. working_dir points at a file: keep it a reply, not an MCP crash
        return fail(f"cannot create the job directory: {exc}", script=script)

    payload = {k: v for k, v in result.as_dict().items() if k not in ("stdout", "stderr")}
    payload["stdout"] = tail(result.stdout)
    payload["stderr"] = tail(result.stderr)
    # Whole logs go to disk; the reply carries only the tail a caller can read.
    payload["materials_log"] = tail(result.log_text, 4000)
    payload["materials_output"] = tail(result.out_text, 4000)
    payload["ok"] = result.ok
    if result.ok:
        if isinstance(result.data, dict):
            payload.update({k: v for k, v in result.data.items() if k != "ok"})
    elif not result.ran:
        payload["error"] = (
            "Materials Studio did not run the script: it exited without writing a log. "
            "Check that the launcher works and the job directory is writable."
        )
    else:
        reason = None
        if isinstance(result.data, dict):
            reason = result.data.get("error")
            if not reason and "parse_error" in result.data:
                reason = f"invalid Materials Studio result: {result.data['parse_error']}"
        # script.pl.out carries the real message ("file does not exist", "destination
        # folder ... not exist"); the HTML log often only says "couldn't parse".
        payload["error"] = (
            reason or tail(result.out_text, 2000) or result.log_text
            or tail(result.stderr) or tail(result.stdout) or "Materials Studio reported a failure."
        )
    if result.timed_out:
        payload["error"] = f"timed out after {timeout_seconds or runner.settings.timeout_s}s"
    return payload


def as_markdown(reply: dict[str, Any]) -> str:
    lines = [f"**Materials Studio job: {'ok' if reply.get('ok') else 'failed'}**", ""]
    if reply.get("error"):
        lines.append(f"- error: `{reply['error']}`")
    for key in ("job_id", "job_dir", "return_code", "output", "log_file"):
        if reply.get(key) is not None:
            lines.append(f"- {key}: `{reply[key]}`")
    if reply.get("parsed_json"):
        lines += ["", "```json", json.dumps(reply["parsed_json"], indent=2)[:4000], "```"]
    return "\n".join(lines)
