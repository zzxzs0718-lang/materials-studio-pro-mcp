"""Molecule templates and the installed structure library.

Templates are built from geometry (bond lengths and angles) instead of stored
coordinate dumps, so each one is short enough to audit. Bonds are expressed as
atom indices, which keeps the builders free of label bookkeeping.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

OH = 0.9572
CH = 1.089
CC_SINGLE = 1.540
CC_AROMATIC = 1.390
CO = 1.431
CN = 1.470
NO = 1.220

STRUCTURE_SUFFIXES = (".xsd", ".msi", ".cif", ".car", ".pdb", ".mol")

Atoms = list[tuple[str, float, float, float]]
Bonds = list[tuple[int, int, str]]


def water() -> tuple[Atoms, Bonds]:
    angle = math.radians(104.52)
    return (
        [("O", 0.0, 0.0, 0.0), ("H", OH, 0.0, 0.0),
         ("H", OH * math.cos(angle), OH * math.sin(angle), 0.0)],
        [(0, 1, "Single"), (0, 2, "Single")],
    )


def methane() -> tuple[Atoms, Bonds]:
    norm = math.sqrt(3.0)
    corners = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
    atoms: Atoms = [("C", 0.0, 0.0, 0.0)]
    bonds: Bonds = []
    for i, (dx, dy, dz) in enumerate(corners, start=1):
        atoms.append(("H", dx / norm * CH, dy / norm * CH, dz / norm * CH))
        bonds.append((0, i, "Single"))
    return atoms, bonds


def benzene() -> tuple[Atoms, Bonds]:
    atoms: Atoms = []
    for i in range(6):
        angle = math.radians(60.0 * i)
        atoms.append(("C", CC_AROMATIC * math.cos(angle), CC_AROMATIC * math.sin(angle), 0.0))
    for i in range(6):
        angle = math.radians(60.0 * i)
        radius = CC_AROMATIC + CH
        atoms.append(("H", radius * math.cos(angle), radius * math.sin(angle), 0.0))
    bonds: Bonds = []
    for i in range(6):
        bonds.append((i, (i + 1) % 6, "Aromatic"))
        bonds.append((i, 6 + i, "Single"))
    return atoms, bonds


def ethanol() -> tuple[Atoms, Bonds]:
    """Anti conformer in the xy plane; atom 0 is the methyl carbon."""
    atoms: Atoms = [
        ("C", -1.25, 0.0, 0.0),
        ("C", 0.0, 0.0, 0.0),
        ("O", CO, 0.0, 0.0),
        ("H", 0.0, CH, 0.0),
        ("H", -1.72, -1.02, 0.0),
        ("H", -1.72, 0.55, 0.90),
        ("H", -1.72, 0.55, -0.90),
        ("H", CO, -0.55, 0.83),
    ]
    bonds: Bonds = [(0, 1, "Single"), (1, 2, "Single"), (1, 3, "Single"),
                    (0, 4, "Single"), (0, 5, "Single"), (0, 6, "Single"),
                    (2, 7, "Single")]
    return atoms, bonds


def tnt() -> tuple[Atoms, Bonds]:
    """2,4,6-trinitrotoluene: CH3 on C1, NO2 on C2/C4/C6, H on C3/C5."""
    ring = [(CC_AROMATIC * math.cos(math.radians(60 * i)),
             CC_AROMATIC * math.sin(math.radians(60 * i)), 0.0) for i in range(6)]
    atoms: Atoms = [("C", x, y, 0.0) for (x, y, _) in ring]
    bonds: Bonds = [(i, (i + 1) % 6, "Double" if i % 2 == 0 else "Single") for i in range(6)]

    # methyl on C1
    x, y, _ = ring[0]
    radius = math.hypot(x, y)
    mx, my = x / radius * (CC_AROMATIC + 1.510), y / radius * (CC_AROMATIC + 1.510)
    methyl_c = len(atoms)
    atoms.append(("C", mx, my, 0.0))
    bonds.append((0, methyl_c, "Single"))
    for dx, dy, dz in ((0.0, 1.0, 0.0), (0.943, -0.333, 0.54), (0.943, -0.333, -0.54)):
        atoms.append(("H", mx + dx * CH, my + dy * CH, dz * CH))
        bonds.append((methyl_c, len(atoms) - 1, "Single"))

    # nitro groups on C2, C4, C6
    for ring_index in (1, 3, 5):
        x, y, _ = ring[ring_index]
        radius = math.hypot(x, y)
        ux, uy = x / radius, y / radius
        nx, ny = x + ux * CN, y + uy * CN
        nitrogen = len(atoms)
        atoms.append(("N", nx, ny, 0.0))
        bonds.append((ring_index, nitrogen, "Single"))
        for sign in (1, -1):
            ang = math.atan2(uy, ux) + sign * math.radians(120)
            atoms.append(("O", nx + math.cos(ang) * NO, ny + math.sin(ang) * NO, 0.0))
            bonds.append((nitrogen, len(atoms) - 1, "Double"))

    # ring hydrogens on C3 and C5
    for ring_index in (2, 4):
        x, y, _ = ring[ring_index]
        radius = math.hypot(x, y)
        atoms.append(("H", x + x / radius * CH, y + y / radius * CH, 0.0))
        bonds.append((ring_index, len(atoms) - 1, "Single"))
    return atoms, bonds


BUILDERS = {
    "water": water,
    "methane": methane,
    "benzene": benzene,
    "ethanol": ethanol,
    "tnt": tnt,
}

TEMPLATE_NAMES = tuple(BUILDERS)


def build(name: str) -> tuple[list[dict], list[dict]]:
    """Named template as (atom dicts, bond dicts) ready for perlgen.build_molecule."""
    key = name.strip().lower()
    if key not in BUILDERS:
        raise KeyError(f"unknown molecule template '{name}'; available: {', '.join(TEMPLATE_NAMES)}")
    atoms, bonds = BUILDERS[key]()
    atom_dicts = [
        {"id": f"a{i + 1}", "element": el, "x": round(x, 6), "y": round(y, 6), "z": round(z, 6)}
        for i, (el, x, y, z) in enumerate(atoms)
    ]
    bond_dicts = [{"atom1": f"a{i + 1}", "atom2": f"a{j + 1}", "type": kind} for i, j, kind in bonds]
    return atom_dicts, bond_dicts


def formula(elements: Sequence[str]) -> str:
    counts: dict[str, int] = {}
    order: list[str] = []
    for el in elements:
        if el not in counts:
            order.append(el)
        counts[el] = counts.get(el, 0) + 1
    return "".join(el + (str(counts[el]) if counts[el] > 1 else "") for el in order)


def describe() -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for name in TEMPLATE_NAMES:
        atoms, bonds = build(name)
        out.append({
            "name": name,
            "atom_count": len(atoms),
            "bond_count": len(bonds),
            "formula": formula([a["element"] for a in atoms]),
        })
    return out


# ---------------------------------------------------------------- library
def search_library(root: Path | None, query: str, limit: int = 50) -> list[dict[str, str]]:
    """Case-insensitive filename search over the installed structure library."""
    if root is None or not root.is_dir():
        return []
    needle = query.strip().lower()
    hits: list[dict[str, str]] = []
    try:
        entries = sorted(root.rglob("*"))
    except OSError:
        return []
    for path in entries:
        if not path.is_file() or path.suffix.lower() not in STRUCTURE_SUFFIXES:
            continue
        if needle and needle not in path.stem.lower():
            continue
        hits.append({
            "name": path.stem,
            "path": str(path),
            "relative_path": str(path.relative_to(root)),
            "format": path.suffix.lstrip(".").lower(),
        })
        if len(hits) >= limit:
            break
    return hits
