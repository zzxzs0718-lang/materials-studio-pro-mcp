"""Status, template listing, script validation and raw execution."""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from .. import perlgen
from ..schema import ResponseFormat, RunScriptInput
from ._base import as_markdown, execute, mcp, ok, runner


@mcp.tool(name="material_studio_get_status")
def material_studio_get_status() -> dict[str, Any]:
    """Report the launcher, install home, workspace, structure library and CIF policy."""
    settings = runner.settings
    return ok(
        **runner.status(),
        cif={"allowed_hosts": list(settings.cif_hosts), "max_bytes": settings.cif_bytes},
    )


@mcp.tool(name="material_studio_list_script_templates")
def material_studio_list_script_templates() -> dict[str, Any]:
    """List the built-in workflow templates."""
    return ok(templates=perlgen.catalog())


@mcp.tool(name="material_studio_validate_script")
def material_studio_validate_script(
    script: Annotated[str, Field(description="MaterialsScript Perl source to check.", min_length=1, max_length=500_000)],
) -> dict[str, Any]:
    """Static check of a MaterialsScript program; never executes it."""
    return ok(**perlgen.validate(script))


@mcp.tool(name="material_studio_run_script")
def material_studio_run_script(
    script: Annotated[str, Field(description="MaterialsScript Perl source.", min_length=1, max_length=500_000)],
    args: Annotated[list[str] | None, Field(description="Arguments passed after --.")] = None,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    num_cores: Annotated[int | None, Field(description="Cores for -np.", ge=1, le=256)] = None,
    project_mode: Annotated[bool, Field(description="Run with -project.")] = False,
    job_prefix: Annotated[str, Field(description="Job directory prefix.", min_length=1, max_length=50)] = "custom",
    dry_run: Annotated[bool, Field(description="Return the script instead of running it.")] = False,
    response_format: Annotated[ResponseFormat, Field(description="Return format.")] = ResponseFormat.JSON,
) -> dict[str, Any]:
    """Run arbitrary MaterialsScript Perl in a fresh job directory."""
    p = RunScriptInput(
        script=script, args=args, working_dir=working_dir, timeout_seconds=timeout_seconds,
        num_cores=num_cores, project_mode=project_mode, job_prefix=job_prefix, dry_run=dry_run,
    )
    reply = execute(
        p.script,
        args=p.args,
        prefix=p.job_prefix,
        working_dir=p.working_dir,
        timeout_seconds=p.timeout_seconds,
        num_cores=p.num_cores,
        project=p.project_mode,
        dry_run=p.dry_run,
        planned={"args": p.args or [], "job_prefix": p.job_prefix, "project_mode": p.project_mode},
    )
    if response_format is ResponseFormat.MARKDOWN:
        reply["markdown"] = as_markdown(reply)
    return reply
