"""Structure builders: molecules, crystals, supercells and slabs."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from .. import catalog, discovery, perlgen
from ..schema import (
    BuildCrystalInput,
    BuildMoleculeInput,
    BuildSupercellInput,
    BuildSurfaceSlabInput,
    ForciteQuality,
)
from ._base import execute, fail, mcp


def _absolute(path: str) -> str:
    target = Path(path)
    return str(target) if target.is_absolute() else str((discovery.workspace_root() / target).resolve())


@mcp.tool(name="material_studio_build_molecule")
def material_studio_build_molecule(
    output_file: Annotated[str, Field(description="Output .xsd path.", min_length=1, max_length=500)],
    name: Annotated[str, Field(description="Document name.", max_length=100)] = "molecule",
    template: Annotated[str | None, Field(description="Template: water, methane, benzene, ethanol, tnt.", max_length=50)] = None,
    atoms: Annotated[list[dict[str, Any]] | None, Field(description="Atoms: id, element, x, y, z.")] = None,
    bonds: Annotated[list[dict[str, Any]] | None, Field(description="Bonds: atom1, atom2, type.")] = None,
    optimize: Annotated[bool, Field(description="Run Forcite after building.")] = False,
    forcefield: Annotated[str | None, Field(description="Forcefield for the optimisation.", max_length=100)] = None,
    quality: Annotated[ForciteQuality | None, Field(description="Forcite quality preset.")] = None,
    max_iterations: Annotated[int, Field(description="Forcite iteration cap.", ge=1, le=100_000)] = 200,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Assemble a molecule from a template or explicit atoms and bonds."""
    p = BuildMoleculeInput(
        output_file=output_file, name=name, template=template, atoms=atoms, bonds=bonds,
        optimize=optimize, forcefield=forcefield, quality=quality, max_iterations=max_iterations,
        working_dir=working_dir, timeout_seconds=timeout_seconds, dry_run=dry_run,
    )
    if p.template:
        try:
            atom_list, bond_list = catalog.build(p.template)
        except KeyError as exc:
            return fail(str(exc).strip("'\""), template=p.template)
    else:
        atom_list = [a.model_dump() for a in (p.atoms or [])]
        bond_list = [b.model_dump() for b in (p.bonds or [])]
    if not atom_list:
        return fail("provide either a template or at least one atom")
    ids = [str(atom["id"]) for atom in atom_list]
    dupes = sorted({atom_id for atom_id in ids if ids.count(atom_id) > 1})
    if dupes:
        return fail(f"duplicate atom id: {', '.join(dupes[:5])}")
    known = set(ids)
    dangling = [
        f"{bond['atom1']}-{bond['atom2']}"
        for bond in bond_list
        if bond["atom1"] not in known or bond["atom2"] not in known
    ]
    if dangling:
        return fail(f"bond references an unknown atom id: {', '.join(dangling[:5])}")

    script = perlgen.build_molecule(
        p.name, p.output_file, atom_list, bond_list,
        optimize=p.optimize, forcefield=p.forcefield,
        quality=p.quality.value if p.quality else None,
        max_iterations=p.max_iterations if p.optimize else None,
    )
    return execute(script, prefix="molecule", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run,
                   outputs=[p.output_file],
                   planned={"output_file": p.output_file, "atoms": len(atom_list),
                            "bonds": len(bond_list), "template": p.template})


@mcp.tool(name="material_studio_build_tnt")
def material_studio_build_tnt(
    output_file: Annotated[str, Field(description="Output .xsd path for TNT.", min_length=1, max_length=500)],
    optimize: Annotated[bool, Field(description="Run Forcite after building.")] = False,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Build 2,4,6-trinitrotoluene (C7H5N3O6)."""
    target = _absolute(output_file)
    atoms, bonds = catalog.build("tnt")
    script = perlgen.build_molecule("tnt", target, atoms, bonds, optimize=optimize)
    return execute(script, prefix="tnt", working_dir=working_dir, timeout_seconds=timeout_seconds,
                   dry_run=dry_run, outputs=[target],
                   planned={"output_file": target, "atoms": len(atoms), "bonds": len(bonds)})


@mcp.tool(name="material_studio_build_crystal")
def material_studio_build_crystal(
    output_file: Annotated[str, Field(description="Output .xsd path.", min_length=1, max_length=500)],
    a: Annotated[float, Field(description="Lattice parameter a (A).", gt=0.1, le=500.0)],
    b: Annotated[float, Field(description="Lattice parameter b (A).", gt=0.1, le=500.0)],
    c: Annotated[float, Field(description="Lattice parameter c (A).", gt=0.1, le=500.0)],
    name: Annotated[str, Field(description="Document name.", max_length=100)] = "crystal",
    alpha: Annotated[float, Field(description="Angle alpha (deg).", ge=1.0, le=179.0)] = 90.0,
    beta: Annotated[float, Field(description="Angle beta (deg).", ge=1.0, le=179.0)] = 90.0,
    gamma: Annotated[float, Field(description="Angle gamma (deg).", ge=1.0, le=179.0)] = 90.0,
    space_group: Annotated[str | None, Field(description="Hermann-Mauguin symbol, e.g. 'P 63/m m c'.", max_length=50)] = None,
    fractional_atoms: Annotated[list[dict[str, Any]] | None, Field(description="Atoms: element, u, v, w.")] = None,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Build a periodic crystal from cell parameters and fractional atoms."""
    p = BuildCrystalInput(
        output_file=output_file, name=name, a=a, b=b, c=c, alpha=alpha, beta=beta, gamma=gamma,
        space_group=space_group, fractional_atoms=fractional_atoms,
        working_dir=working_dir, timeout_seconds=timeout_seconds, dry_run=dry_run,
    )
    atom_list = [atom.model_dump() for atom in (p.fractional_atoms or [])]
    script = perlgen.build_crystal(p.name, p.output_file, p.a, p.b, p.c,
                                   p.alpha, p.beta, p.gamma, atom_list, p.space_group)
    return execute(script, prefix="crystal", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run,
                   outputs=[p.output_file],
                   planned={"output_file": p.output_file, "space_group": p.space_group,
                            "fractional_atoms": len(atom_list)})


@mcp.tool(name="material_studio_build_supercell")
def material_studio_build_supercell(
    source_file: Annotated[str, Field(description="Source crystal file.", min_length=1, max_length=500)],
    output_file: Annotated[str, Field(description="Output .xsd path.", min_length=1, max_length=500)],
    u: Annotated[int, Field(description="Repetitions along a.", ge=1, le=20)] = 2,
    v: Annotated[int, Field(description="Repetitions along b.", ge=1, le=20)] = 2,
    w: Annotated[int, Field(description="Repetitions along c.", ge=1, le=20)] = 2,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Expand a unit cell into a supercell."""
    p = BuildSupercellInput(source_file=source_file, output_file=output_file, u=u, v=v, w=w,
                            working_dir=working_dir, timeout_seconds=timeout_seconds, dry_run=dry_run)
    script = perlgen.build_supercell(p.source_file, p.output_file, p.u, p.v, p.w)
    return execute(script, prefix="supercell", working_dir=p.working_dir,
                   timeout_seconds=p.timeout_seconds, dry_run=p.dry_run, outputs=[p.output_file],
                   planned={"supercell": [p.u, p.v, p.w], "output_file": p.output_file})


@mcp.tool(name="material_studio_build_surface_slab")
def material_studio_build_surface_slab(
    source_file: Annotated[str, Field(description="Source crystal file.", min_length=1, max_length=500)],
    output_file: Annotated[str, Field(description="Output slab .xsd path.", min_length=1, max_length=500)],
    h: Annotated[int, Field(description="Miller index h.", ge=-20, le=20)],
    k: Annotated[int, Field(description="Miller index k.", ge=-20, le=20)],
    l: Annotated[int, Field(description="Miller index l.", ge=-20, le=20)],  # noqa: E741
    thickness_angstrom: Annotated[float, Field(description="Slab thickness (A).", gt=0.1, le=500.0)] = 10.0,
    vacuum_angstrom: Annotated[float, Field(description="Vacuum thickness (A); 0 for a 2D surface.", ge=0.0, le=500.0)] = 15.0,
    working_dir: Annotated[str | None, Field(description="Base folder for the job directory.", max_length=500)] = None,
    timeout_seconds: Annotated[int | None, Field(description="Timeout in seconds.", ge=1, le=604_800)] = None,
    dry_run: Annotated[bool, Field(description="Return the Perl instead of running it.")] = False,
) -> dict[str, Any]:
    """Cleave a surface along (h, k, l) and add a vacuum slab."""
    if h == 0 and k == 0 and l == 0:
        return fail("Miller indices (h, k, l) cannot all be zero")
    p = BuildSurfaceSlabInput(
        source_file=source_file, output_file=output_file, h=h, k=k, l=l,
        thickness_angstrom=thickness_angstrom, vacuum_angstrom=vacuum_angstrom,
        working_dir=working_dir, timeout_seconds=timeout_seconds, dry_run=dry_run,
    )
    script = perlgen.surface_slab(p.source_file, p.output_file, p.h, p.k, p.l,
                                  p.thickness_angstrom, p.vacuum_angstrom)
    reply = execute(script, prefix="slab", working_dir=p.working_dir,
                    timeout_seconds=p.timeout_seconds, dry_run=p.dry_run,
                    outputs=[p.output_file],
                    planned={"miller": [p.h, p.k, p.l], "output_file": p.output_file})
    if not reply.get("ok") and not p.dry_run:
        reply["unsupported"] = True
        reply["hint"] = "CleaveSurface cannot be driven headless; cleave in the GUI and use the other tools."
    return reply
