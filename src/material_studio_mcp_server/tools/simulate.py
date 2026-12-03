"""Simulation tools: Forcite, CASTEP, Reflex and DMol3."""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from .. import perlgen
from ..schema import CastepQuality, CastepTask, ForciteQuality
from ._base import execute, mcp, ok


@mcp.tool(name="material_studio_forcite_optimize")
def material_studio_forcite_optimize(
    input_file: Annotated[str, Field(description="Structure to optimise.", min_length=1, max_length=500)],
    output_file: Annotated[str | None, Field(description="Optional optimised .xsd path.", max_length=500)] = None,
    forcefield: Annotated[str, Field(description="Forcefield, e.g. COMPASS.", max_length=100)] = "COMPASS",
    quality: Annotated[ForciteQuality, Field(description="Calculation quality.")] = ForciteQuality.MEDIUM,
    charge_assignment: Annotated[str, Field(description="Charge assignment mode.", max_length=100)] = "Forcefield assigned",
    max_iterations: Annotated[int, Field(description="Iteration cap.", ge=1, le=100_000)] = 200,
    num_cores: Annotated[int | None, Field(description="Cores for -np.", ge=1, le=256)] = None,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Forcite geometry optimisation; exports the optimised structure."""
    script = perlgen.forcite_optimize(
        input_file, output_file, forcefield=forcefield, quality=quality.value,
        charge=charge_assignment, max_iterations=max_iterations,
    )
    return execute(script, prefix="forcite_opt", working_dir=working_dir,
                   timeout_seconds=timeout_seconds, num_cores=num_cores, dry_run=dry_run,
                   planned={"input_file": input_file, "output_file": output_file, "forcefield": forcefield})


@mcp.tool(name="material_studio_forcite_dynamics")
def material_studio_forcite_dynamics(
    input_file: Annotated[str, Field(description="Structure to run dynamics on.", min_length=1, max_length=500)],
    output_file: Annotated[str | None, Field(description="Optional trajectory/final .xsd path.", max_length=500)] = None,
    forcefield: Annotated[str, Field(description="Forcefield, e.g. COMPASS.", max_length=100)] = "COMPASS",
    quality: Annotated[ForciteQuality, Field(description="Calculation quality.")] = ForciteQuality.MEDIUM,
    num_cores: Annotated[int | None, Field(description="Cores for -np.", ge=1, le=256)] = None,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Forcite molecular dynamics with the task defaults."""
    script = perlgen.forcite_dynamics(input_file, output_file, forcefield=forcefield, quality=quality.value)
    return execute(script, prefix="forcite_md", working_dir=working_dir,
                   timeout_seconds=timeout_seconds, num_cores=num_cores, dry_run=dry_run,
                   planned={"input_file": input_file, "forcefield": forcefield})


@mcp.tool(name="material_studio_castep_calculate")
def material_studio_castep_calculate(
    input_file: Annotated[str, Field(description="Structure for CASTEP.", min_length=1, max_length=500)],
    task: Annotated[CastepTask, Field(description="Energy, GeometryOptimization or BandStructure.")] = CastepTask.ENERGY,
    quality: Annotated[CastepQuality, Field(description="CASTEP quality.")] = CastepQuality.MEDIUM,
    functional: Annotated[str, Field(description="Exchange-correlation functional.", max_length=100)] = "PBE",
    cutoff_energy_ev: Annotated[int | None, Field(description="Plane-wave cutoff (eV).", ge=1, le=100_000)] = None,
    kpoint_separation: Annotated[float | None, Field(description="k-point separation (1/A).", gt=0.0, le=10.0)] = None,
    max_iterations: Annotated[int, Field(description="SCF/optimisation iteration cap.", ge=1, le=2000)] = 50,
    num_cores: Annotated[int | None, Field(description="Cores for -np.", ge=1, le=256)] = None,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Run CASTEP: energy, geometry optimisation or band structure."""
    script = perlgen.castep_run(
        input_file, task=task.value, quality=quality.value, functional=functional,
        cutoff=cutoff_energy_ev, kpoint=kpoint_separation, max_iterations=max_iterations,
    )
    return execute(script, prefix="castep", working_dir=working_dir,
                   timeout_seconds=timeout_seconds, num_cores=num_cores, dry_run=dry_run,
                   planned={"task": task.value, "quality": quality.value, "functional": functional})


@mcp.tool(name="material_studio_castep_energy_script")
def material_studio_castep_energy_script(
    input_file: Annotated[str, Field(description="Structure for the CASTEP energy script.", min_length=1, max_length=500)],
    quality: Annotated[CastepQuality, Field(description="CASTEP quality.")] = CastepQuality.MEDIUM,
    task: Annotated[CastepTask, Field(description="CASTEP task.")] = CastepTask.ENERGY,
    functional: Annotated[str, Field(description="Exchange-correlation functional.", max_length=100)] = "PBE",
    cutoff_energy_ev: Annotated[int | None, Field(description="Plane-wave cutoff (eV).", ge=1, le=100_000)] = None,
    kpoint_separation: Annotated[float | None, Field(description="k-point separation (1/A).", gt=0.0, le=10.0)] = None,
    dry_run: Annotated[bool, Field(description="Unused; this tool only returns the script.")] = True,
) -> dict[str, Any]:
    """Generate a CASTEP energy script for inspection."""
    script = perlgen.castep_template(
        input_file, quality=quality.value, task=task.value, functional=functional,
        cutoff=cutoff_energy_ev, kpoint=kpoint_separation,
    )
    return ok(script=script, task=task.value, quality=quality.value, functional=functional)


@mcp.tool(name="material_studio_reflex_xrd")
def material_studio_reflex_xrd(
    source_file: Annotated[str, Field(description="Crystal structure file.", min_length=1, max_length=500)],
    output_file: Annotated[str | None, Field(description="Optional reflections table export.", max_length=500)] = None,
    two_theta_min: Annotated[float, Field(description="Minimum 2-theta (deg).", ge=0.0, lt=180.0)] = 5.0,
    two_theta_max: Annotated[float, Field(description="Maximum 2-theta (deg).", gt=0.0, le=180.0)] = 60.0,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Simulate a powder XRD pattern."""
    script = perlgen.reflex_xrd(source_file, output_file, two_theta_min, two_theta_max)
    return execute(script, prefix="reflex", working_dir=working_dir,
                   timeout_seconds=timeout_seconds, dry_run=dry_run,
                   planned={"two_theta": [two_theta_min, two_theta_max], "output_file": output_file})


@mcp.tool(name="material_studio_dmol3_optimize")
def material_studio_dmol3_optimize(
    input_file: Annotated[str, Field(description="Structure to optimise.", min_length=1, max_length=500)],
    output_file: Annotated[str | None, Field(description="Optional optimised .xsd path.", max_length=500)] = None,
    quality: Annotated[str, Field(description="Coarse, Medium, Fine or Ultra-fine.", max_length=50)] = "Medium",
    max_iterations: Annotated[int, Field(description="Iteration cap; 0 lets DMol3 decide.", ge=0, le=10_000)] = 50,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """DMol3 geometry optimisation."""
    script = perlgen.dmol3_optimize(input_file, output_file, quality=quality, max_iterations=max_iterations)
    return execute(script, prefix="dmol3", working_dir=working_dir,
                   timeout_seconds=timeout_seconds, dry_run=dry_run,
                   planned={"input_file": input_file, "quality": quality})
