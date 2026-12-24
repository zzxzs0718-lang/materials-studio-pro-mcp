"""Catalog, workspace and CIF tools."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from .. import catalog, cif, discovery, workspace
from ._base import fail, mcp, ok, runner


@mcp.tool(name="material_studio_molecule_templates")
def material_studio_molecule_templates() -> dict[str, Any]:
    """List the built-in molecule templates with atom counts and formulas."""
    return ok(templates=catalog.describe())


@mcp.tool(name="material_studio_search_builtin")
def material_studio_search_builtin(
    query: Annotated[str, Field(description="Case-insensitive filename fragment.", max_length=200)] = "",
    category: Annotated[str | None, Field(description="Sub-folder filter, e.g. 'metals'.", max_length=100)] = None,
    max_results: Annotated[int, Field(description="Maximum hits.", ge=1, le=500)] = 50,
) -> dict[str, Any]:
    """Search the installed Materials Studio structure library."""
    root = runner.settings.structures_dir
    if root is None:
        return fail("no structure library found; set MATERIAL_STUDIO_STRUCTURES", available=False)
    root_resolved = root.resolve()
    search_root = (root_resolved / category).resolve() if category else root_resolved
    if not search_root.is_relative_to(root_resolved):
        return fail("category escapes the structure library")
    hits = catalog.search_library(search_root, query, max_results)
    return ok(library=str(root), count=len(hits), results=hits)


@mcp.tool(name="material_studio_load_builtin")
def material_studio_load_builtin(
    relative_path: Annotated[str, Field(description="Library path, e.g. 'semiconductors/Si.msi'.", min_length=1, max_length=500)],
    output_file: Annotated[str, Field(description="Destination file.", min_length=1, max_length=500)],
    convert_to_xsd: Annotated[bool, Field(description="Convert to .xsd after copying (not supported headless).")] = False,
) -> dict[str, Any]:
    """Copy a structure out of the installed library."""
    root = runner.settings.structures_dir
    if root is None:
        return fail("no structure library found; set MATERIAL_STUDIO_STRUCTURES")
    source = Path(relative_path)
    if source.is_absolute():
        return fail("relative_path must be relative to the structure library")
    root_resolved = root.resolve()
    source = (root_resolved / source).resolve()
    try:
        source.relative_to(root_resolved)
    except ValueError:
        return fail("relative_path escapes the structure library")
    if not source.is_file():
        return fail(f"no such library entry: {relative_path}")

    target = Path(output_file)
    if not target.is_absolute():
        target = discovery.workspace_root() / target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    return ok(source=str(source), output=str(target), copied_bytes=target.stat().st_size,
              converted=False)


@mcp.tool(name="material_studio_workspace_list")
def material_studio_workspace_list(
    pattern: Annotated[str, Field(description="Glob relative to the workspace root.", max_length=200)] = "**/*",
    max_entries: Annotated[int, Field(description="Maximum entries, newest first.", ge=1, le=5000)] = 200,
) -> dict[str, Any]:
    """List files the server produced, newest first."""
    try:
        return ok(**workspace.list_workspace(discovery.workspace_root(), pattern, max_entries))
    except workspace.WorkspaceError as exc:
        return fail(str(exc))


@mcp.tool(name="material_studio_workspace_read")
def material_studio_workspace_read(
    relative_path: Annotated[str, Field(description="File path relative to the workspace root.", min_length=1, max_length=500)],
    start_line: Annotated[int, Field(description="First 1-based line.", ge=1)] = 1,
    max_lines: Annotated[int, Field(description="Maximum lines.", ge=1, le=20_000)] = 500,
    max_bytes: Annotated[int, Field(description="Maximum bytes.", ge=1024, le=20_000_000)] = 200_000,
) -> dict[str, Any]:
    """Read a text file inside the workspace (escape-safe)."""
    try:
        return ok(**workspace.read_text_file(
            discovery.workspace_root(), relative_path,
            start_line=start_line, max_lines=max_lines, max_bytes=max_bytes,
        ))
    except workspace.WorkspaceError as exc:
        return fail(str(exc))


@mcp.tool(name="material_studio_fetch_cif")
def material_studio_fetch_cif(
    target: Annotated[str, Field(description="COD id (6-9 digits) or an https CIF URL on an allowed host.", min_length=1, max_length=2000)],
    output_dir: Annotated[str | None, Field(description="Destination folder; defaults to <workspace>/cif.", max_length=500)] = None,
    max_bytes: Annotated[int | None, Field(description="Download cap in bytes, not exceeding the configured server limit.", ge=1024, le=104_857_600)] = None,
) -> dict[str, Any]:
    """Download a COD CIF entry (allowlisted hosts, size-capped)."""
    settings = runner.settings
    destination = Path(output_dir) if output_dir else Path("cif")
    if not destination.is_absolute():
        destination = discovery.workspace_root() / destination
    limit = settings.cif_bytes if max_bytes is None else min(max_bytes, settings.cif_bytes)
    try:
        return ok(**cif.fetch_cif(
            target,
            output_dir=destination,
            allowed_hosts=settings.cif_hosts,
            max_bytes=limit,
        ))
    except (cif.CifError, OSError) as exc:
        return fail(str(exc))
