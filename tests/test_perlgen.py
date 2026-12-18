"""Perl generation: every generator must emit a runnable, balanced program."""
from __future__ import annotations

import itertools
import math

import pytest

from material_studio_mcp_server import catalog, perlgen


def _balanced(script: str) -> bool:
    stripped = perlgen._STRING_OR_COMMENT.sub("", script)
    return (stripped.count("(") == stripped.count(")")
            and stripped.count("{") == stripped.count("}")
            and stripped.count("[") == stripped.count("]"))


GENERATORS = {
    "import_export": lambda: perlgen.import_export("C:/w/in.cif", "C:/w/out.xsd"),
    "structure_summary": lambda: perlgen.structure_summary("C:/w/in.xsd"),
    "list_atoms": lambda: perlgen.list_atoms("C:/w/in.xsd", 10),
    "build_molecule": lambda: perlgen.build_molecule(
        "water", "C:/w/h2o.xsd", [{"id": "a1", "element": "O", "x": 0, "y": 0, "z": 0}], []
    ),
    "build_tnt": lambda: perlgen.build_molecule(
        "tnt", "C:/w/tnt.xsd", *catalog.build("tnt")
    ),
    "build_crystal": lambda: perlgen.build_crystal("nacl", "C:/w/nacl.xsd", 5.6, 5.6, 5.6),
    "build_supercell": lambda: perlgen.build_supercell("C:/w/in.xsd", "C:/w/out.xsd", 2, 2, 1),
    "surface_slab": lambda: perlgen.surface_slab("C:/w/in.xsd", "C:/w/out.xsd", 1, 0, 0),
    "forcite_optimize": lambda: perlgen.forcite_optimize(
        "C:/w/in.xsd", "C:/w/out.xsd", forcefield="COMPASS", quality="Medium",
        charge="Forcefield assigned", max_iterations=50,
    ),
    "forcite_dynamics": lambda: perlgen.forcite_dynamics("C:/w/in.xsd", None),
    "castep_run": lambda: perlgen.castep_run(
        "C:/w/in.xsd", task="Energy", quality="Medium", functional="PBE",
        cutoff=None, kpoint=None, max_iterations=20,
    ),
    "castep_template": lambda: perlgen.castep_template(
        "C:/w/in.xsd", quality="Medium", task="Energy", functional="PBE", cutoff=400, kpoint=0.04
    ),
    "reflex_xrd": lambda: perlgen.reflex_xrd("C:/w/in.xsd", None, 5.0, 60.0),
    "dmol3_optimize": lambda: perlgen.dmol3_optimize("C:/w/in.xsd", "C:/w/out.xsd"),
}


@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_generator_emits_a_balanced_program(name: str):
    script = GENERATORS[name]()
    assert script.startswith("#!/usr/bin/perl")
    assert "use MaterialsScript qw(:all);" in script
    assert perlgen._STRING_OR_COMMENT.sub("", script).count("{") == perlgen._STRING_OR_COMMENT.sub("", script).count("}")
    assert _balanced(script), f"{name} has unbalanced delimiters"


@pytest.mark.parametrize("name", sorted(GENERATORS))
def test_generator_emits_an_envelope(name: str):
    script = GENERATORS[name]()
    assert "emit(" in script or "print" in script
    assert perlgen.validate(script)["valid"] is True


def test_paths_are_escaped():
    bs = chr(92)
    tricky = "C:" + bs + "data" + bs + "a\"b" + bs + "x.cif"
    script = perlgen.import_export(tricky, "C:/data/it's.xsd")
    # backslashes doubled, double quote untouched (Perl single-quoted string),
    # single quote escaped
    expected = chr(39) + "C:" + bs * 2 + "data" + bs * 2 + 'a"b' + bs * 2 + "x.cif" + chr(39)
    assert expected in script
    assert "it" + bs + chr(39) + "s.xsd" in script


def test_numbers_reject_injection():
    with pytest.raises(TypeError):
        perlgen.num("1; system('calc')")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        perlgen.dmol3_optimize("C:/w/in.xsd", None, max_iterations="5")  # type: ignore[arg-type]


def test_validate_flags_missing_import():
    result = perlgen.validate("my $x = 1;")
    assert result["valid"] is False
    assert any("MaterialsScript" in e for e in result["errors"])


def test_validate_warns_about_unbalanced_brackets():
    result = perlgen.validate("use MaterialsScript qw(:all);\nuse strict;\nmy $x = (1;\n")
    assert result["valid"] is True
    assert any("unbalanced" in w for w in result["warnings"])


def test_catalog_covers_every_generator_tool():
    tools = {entry["tool"] for entry in perlgen.catalog()}
    assert "material_studio_build_crystal" in tools
    assert "material_studio_dmol3_optimize" in tools
    assert len(perlgen.catalog()) == 13


def test_templates_have_the_expected_formulas():
    formulas = {entry["name"]: entry["formula"] for entry in catalog.describe()}
    assert formulas["water"] in ("H2O", "OH2")
    assert formulas["benzene"] == "C6H6"
    assert formulas["tnt"] == "C7H5N3O6"


def test_tnt_has_21_atoms_and_valid_bonds():
    atoms, bonds = catalog.build("tnt")
    ids = {a["id"] for a in atoms}
    assert len(atoms) == 21
    assert all(b["atom1"] in ids and b["atom2"] in ids for b in bonds)
    assert all(b["atom1"] != b["atom2"] for b in bonds)


def _angle(a, b, c):
    v1 = [a[i] - b[i] for i in range(3)]
    v2 = [c[i] - b[i] for i in range(3)]
    dot = sum(x * y for x, y in zip(v1, v2))
    return math.degrees(math.acos(max(-1.0, min(1.0, dot / (math.dist(a, b) * math.dist(b, c))))))


def test_templates_have_chemically_sane_geometry():
    """Bond lengths and angles must be plausible, not merely connected.

    ethanol used to be a linear C-C-O with a 1.25 A C-C bond, and TNT put its
    nitro oxygens 60 deg from the C-N bond with an H...O contact of 0.92 A.
    """
    for name in catalog.TEMPLATE_NAMES:
        atoms, bonds = catalog.build(name)
        pos = {a["id"]: (a["x"], a["y"], a["z"]) for a in atoms}
        for b in bonds:
            d = math.dist(pos[b["atom1"]], pos[b["atom2"]])
            assert 0.9 <= d <= 1.75, f"{name}: {b['atom1']}-{b['atom2']} = {d:.3f} A"

        neighbours: dict[str, list[str]] = {}
        for b in bonds:
            neighbours.setdefault(b["atom1"], []).append(b["atom2"])
            neighbours.setdefault(b["atom2"], []).append(b["atom1"])
        for centre, nitems in neighbours.items():
            for a, c in itertools.combinations(nitems, 2):
                ang = _angle(pos[a], pos[centre], pos[c])
                assert 100.0 <= ang <= 125.0, f"{name}: {a}-{centre}-{c} = {ang:.1f} deg"

        bonded = {frozenset((b["atom1"], b["atom2"])) for b in bonds}
        for a, c in itertools.combinations(pos, 2):
            if frozenset((a, c)) in bonded:
                continue
            assert math.dist(pos[a], pos[c]) >= 1.5, f"{name}: non-bonded clash {a}...{c}"


def test_castep_uses_the_setting_names_ms_20_accepts():
    """CutoffEnergy is rejected by Materials Studio; the property is EnergyCutoff."""
    script = perlgen.castep_run(
        "C:/w/si.xsd", task="Energy", quality="Coarse", functional="PBE",
        cutoff=250, kpoint=0.5, max_iterations=2,
    )
    assert "EnergyCutoff => 250" in script
    assert "CutoffEnergy" not in script
    assert "KPointSeparation => 0.5" in script
    assert "Modules->CASTEP->Energy->Run" in script


def test_castep_geometry_optimization_calls_its_own_task_object():
    """Task => 'GeometryOptimization' is rejected: the legal value has a space."""
    script = perlgen.castep_run(
        "C:/w/si.xsd", task="GeometryOptimization", quality="Coarse",
        functional="PBE", cutoff=None, kpoint=None, max_iterations=2,
    )
    assert "Modules->CASTEP->GeometryOptimization->Run" in script
    assert "Task =>" not in script


def test_castep_band_structure_is_the_properties_task():
    script = perlgen.castep_run(
        "C:/w/si.xsd", task="BandStructure", quality="Coarse",
        functional="PBE", cutoff=None, kpoint=None, max_iterations=2,
    )
    assert 'Task => "Properties"' in script
    assert 'CalculateBandStructure => "Dispersion"' in script
    assert "Modules->CASTEP->Energy->Run" in script


def test_dmol3_uses_iterations_not_max_iterations():
    """MS rejects 'MaxIterations' for DMol3 (GeometryOptimization uses 'Iterations')."""
    script = perlgen.dmol3_optimize("C:/w/w.xsd", "C:/w/o.xsd", max_iterations=5)
    assert '"Iterations" => 5' in script
    assert "MaxIterations" not in script


def _ms_scripting_xml():
    """The scripting definitions shipped with an installed Materials Studio, if any."""
    import glob
    from pathlib import Path

    for base in (
        r"C:\Program Files\BIOVIA", r"C:\Program Files (x86)\BIOVIA",
        r"D:\Program Files\BIOVIA", r"D:\Program Files (x86)\BIOVIA",
    ):
        hits = glob.glob(base + r"\Materials Studio*\share\Components\Scripting")
        if hits:
            return Path(hits[0])
    return None


def test_setting_names_exist_in_the_installed_materials_studio():
    """Setting names we emit must exist in the scripting XML that MS ships.

    This is the check that would have caught MaxIterations (DMol3) and
    CutoffEnergy (CASTEP). It skips on machines without Materials Studio.
    """
    import re

    root = _ms_scripting_xml()
    if root is None:
        pytest.skip("no Materials Studio scripting definitions on this machine")
    text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in root.glob("*.Scripting.xml"))
    names = set(re.findall(r'keyword name="([A-Za-z0-9_]+)"', text))
    required = {
        "Quality", "TheoryLevel", "GeometryOptimizationQuality", "Charge", "UseSymmetry", "Iterations",
        "XCFunctional", "MaxIterations", "EnergyCutoff", "KPointSeparation", "CalculateBandStructure",
        "CurrentForcefield", "AssignForcefieldTypes", "AssignChargeGroups", "ChargeAssignment",
        "TwoThetaMin", "TwoThetaMax", "CreateReflectionsStudyTable",
    }
    missing = required - names
    assert not missing, f"not in the MS scripting definitions: {sorted(missing)}"
