"""Structure input/output tools."""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from .. import perlgen
from ..schema import ImportExportInput, ListAtomsInput, StructureSummaryInput
from ._base import execute, mcp


@mcp.tool(name="material_studio_import_export")
def material_studio_import_export(
    source_file: Annotated[str, Field(description="Structure to import (.cif/.xsd/...).", min_length=1, max_length=500)],
    output_file: Annotated[str, Field(description="Target file to export.", min_length=1, max_length=500)],
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Import a structure and export it to another format."""
    p = ImportExportInput(source_file=source_file, output_file=output_file, working_dir=working_dir,
                          timeout_seconds=timeout_seconds, dry_run=dry_run)
    script = perlgen.import_export(p.source_file, p.output_file)
    return execute(script, prefix="import_export", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run, outputs=[p.output_file],
                   planned={"source_file": p.source_file, "output_file": p.output_file})


@mcp.tool(name="material_studio_structure_summary")
def material_studio_structure_summary(
    source_file: Annotated[str, Field(description="Structure file to summarise.", min_length=1, max_length=500)],
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Atom/bond counts, cell, density and chemical formula."""
    p = StructureSummaryInput(source_file=source_file, working_dir=working_dir,
                              timeout_seconds=timeout_seconds, dry_run=dry_run)
    script = perlgen.structure_summary(p.source_file)
    return execute(script, prefix="summary", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run,
                   planned={"source_file": p.source_file})


@mcp.tool(name="material_studio_list_atoms")
def material_studio_list_atoms(
    source_file: Annotated[str, Field(description="Structure file to read.", min_length=1, max_length=500)],
    max_atoms: Annotated[int, Field(description="Maximum atoms to return.", ge=1, le=100_000)] = 200,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Per-atom element and coordinates (fractional too, for periodic documents)."""
    p = ListAtomsInput(source_file=source_file, max_atoms=max_atoms, working_dir=working_dir,
                       timeout_seconds=timeout_seconds, dry_run=dry_run)
    script = perlgen.list_atoms(p.source_file, p.max_atoms)
    return execute(script, prefix="atoms", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run,
                   planned={"source_file": p.source_file, "max_atoms": p.max_atoms})
