"""Generate MaterialsScript (Perl) programs for the MCP tools.

Every generator returns a complete program: a prelude with four JSON helpers, the
operation itself, and one ``emit(...)`` call that writes the result envelope. The
server never assembles Perl fragments itself, so quoting and number formatting live
in exactly one place.

Values passed to ``emit`` must already be JSON-ready strings, which is why the
generators wrap them with ``jstr`` / ``jbool`` / ``jnum``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Sequence

from .envelope import SENTINEL_CLOSE, SENTINEL_OPEN

PRELUDE = f"""#!/usr/bin/perl
use strict;
use warnings;
use MaterialsScript qw(:all);

my $OPEN  = "{SENTINEL_OPEN}";
my $CLOSE = "{SENTINEL_CLOSE}";

sub _esc {{
    my ($s) = @_;
    $s = '' unless defined $s;
    $s =~ s/\\\\/\\\\\\\\/g;
    $s =~ s/"/\\\\"/g;
    $s =~ s/\\r/\\\\r/g;
    $s =~ s/\\n/\\\\n/g;
    $s =~ s/\\t/\\\\t/g;
    return $s;
}}

sub jstr  {{ return '"' . _esc(defined $_[0] ? $_[0] : '') . '"'; }}
sub jbool {{ return $_[0] ? 'true' : 'false'; }}
sub jnum  {{ my ($v) = @_; return defined $v ? $v : 'null'; }}

sub emit {{
    my @pairs;
    while (my ($k, $v) = splice(@_, 0, 2)) {{
        push @pairs, jstr($k) . ':' . $v;
    }}
    print "\\n$OPEN\\n{{", join(',', @pairs), "}}\\n$CLOSE\\n";
}}
"""


# ---------------------------------------------------------------- helpers
def lit(value: str | Path) -> str:
    """A Perl single-quoted literal. Backslashes and quotes are escaped."""
    raw = str(value)
    return "'" + raw.replace("\\", "\\\\").replace("'", "\\'") + "'"


def num(value: float | int) -> str:
    """A bare Perl number; rejects anything that could inject code."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"expected a number, got {type(value).__name__}")
    return f"{value:.10g}"


def emit(**pairs: str) -> str:
    """The final Perl statement. Values must already be JSON-ready."""
    arguments = ", ".join(f"{lit(key)} => {value}" for key, value in pairs.items())
    return f"emit({arguments});"


class Perl:
    """Small line-oriented builder; keeps indentation predictable."""

    def __init__(self) -> None:
        self._chunks: list[str] = [PRELUDE]

    def add(self, *lines: str) -> "Perl":
        self._chunks.append("\n".join(lines))
        return self

    def raw(self, block: str) -> "Perl":
        self._chunks.append(block)
        return self

    def render(self) -> str:
        body = "\n".join(chunk for chunk in self._chunks if chunk.strip())
        return body.rstrip() + "\n"


def _header(project: str) -> Perl:
    return Perl().add(
        f"# project: {project}",
        "",
    )


# ---------------------------------------------------------------- validation
_DEFAULT_CASTEP_ITERATIONS = 50

_STRING_OR_COMMENT = re.compile(
    r"""#[^\r\n]*|'(?:\\.|[^'\\])*'?|"(?:\\.|[^"\\])*"?""",
    re.VERBOSE | re.DOTALL,
)


def validate(source: str) -> dict[str, Any]:
    """Cheap static check for a user-supplied MaterialsScript program."""
    errors: list[str] = []
    warnings: list[str] = []
    if "MaterialsScript" not in source:
        errors.append("missing 'use MaterialsScript qw(:all);'")
    if "use strict" not in source:
        warnings.append("add 'use strict;' so typos fail loudly")
    if not any(token in source for token in ("Documents->Import", "Documents->New", "$Documents{")):
        warnings.append("no document import/new call found")
    if "RunMatScript" in source or "RunMatserver" in source:
        warnings.append("looks like a launcher command; pass Perl only")

    stripped = _STRING_OR_COMMENT.sub("", source)
    for opening, closing, label in (("(", ")", "parentheses"), ("{", "}", "braces"), ("[", "]", "brackets")):
        left, right = stripped.count(opening), stripped.count(closing)
        if left != right:
            warnings.append(f"unbalanced {label}: {left} x '{opening}' vs {right} x '{closing}'")
    return {"valid": not errors, "errors": errors, "warnings": warnings}


# ---------------------------------------------------------------- operations
def import_export(source: str, target: str) -> str:
    return _header("import_export").add(
        f"my $source = {lit(source)};",
        f"my $target = {lit(target)};",
        "",
        "my $doc = Documents->Import($source);",
        "$doc->Export($target);",
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            output="jstr($target)",
            document_name="jstr($doc->Name)",
        ),
    ).render()


def structure_summary(source: str) -> str:
    return _header("structure_summary").add(
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        "# a periodic document exposes Lattice3D; a molecule does not",
        "my $periodic = eval { $doc->Lattice3D->CellVolume; 1 } ? 1 : 0;",
        "my $atoms = $periodic ? eval { $doc->UnitCell->Atoms } : eval { $doc->Atoms };",
        "my $n_atoms = $atoms ? scalar(@$atoms) : 0;",
        "",
        "my ($a, $b, $c, $alpha, $beta, $gamma, $volume) = (0, 0, 0, 0, 0, 0, 0);",
        "my $group = '';",
        "if ($periodic) {",
        "    eval {",
        "        $a = $doc->Lattice3D->LengthA;  $b = $doc->Lattice3D->LengthB;  $c = $doc->Lattice3D->LengthC;",
        "        $alpha = $doc->Lattice3D->AngleAlpha; $beta = $doc->Lattice3D->AngleBeta; $gamma = $doc->Lattice3D->AngleGamma;",
        "        $volume = $doc->Lattice3D->CellVolume;",
        "        $group = $doc->Lattice3D->GroupName;",
        "    };",
        "}",
        "",
        "eval { $doc->CalculateBonds; 1 };",
        "my $bonds = eval { $doc->Bonds };",
        "my $n_bonds = $bonds ? scalar(@$bonds) : 0;",
        "",
        "my $formula = eval { $doc->ChemicalFormula };",
        "if (!$formula && $atoms) {",
        "    my (%counts, @order);",
        "    foreach my $atom (@$atoms) {",
        "        my $el = eval { $atom->ElementSymbol } || '?';",
        "        push @order, $el unless exists $counts{$el};",
        "        $counts{$el}++;",
        "    }",
        "    $formula = join('', map { $_ . ($counts{$_} > 1 ? $counts{$_} : '') } @order);",
        "}",
        "",
        "my $density = 0;",
        "if ($volume > 0 && $atoms) {",
        "    my $mass = 0;",
        "    eval { foreach my $atom (@$atoms) { $mass += $atom->Mass; } };",
        "    # g/cm3 from amu and A^3: 1 amu/A^3 = 1.66054 g/cm3",
        "    $density = $mass / $volume * 1.66053906660;",
        "}",
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            document_name="jstr($doc->Name)",
            is_periodic="jbool($periodic)",
            atom_count="jnum($n_atoms)",
            bond_count="jnum($n_bonds)",
            chemical_formula="jstr($formula)",
            space_group="jstr($group)",
            cell_a="jnum($a)",
            cell_b="jnum($b)",
            cell_c="jnum($c)",
            alpha="jnum($alpha)",
            beta="jnum($beta)",
            gamma="jnum($gamma)",
            cell_volume="jnum($volume)",
            density_g_cm3="jnum($density)",
        ),
    ).render()


def list_atoms(source: str, max_atoms: int = 200) -> str:
    return _header("list_atoms").add(
        f"my $source = {lit(source)};",
        f"my $limit = {int(max_atoms)};",
        "my $doc = Documents->Import($source);",
        "my $periodic = eval { $doc->Lattice3D->CellVolume; 1 } ? 1 : 0;",
        "my $atoms = $periodic ? eval { $doc->UnitCell->Atoms } : eval { $doc->Atoms };",
        "my $total = $atoms ? scalar(@$atoms) : 0;",
        "",
        "my @rows;",
        "my $index = 0;",
        "foreach my $atom (@$atoms) {",
        "    last if $index >= $limit;",
        "    $index++;",
        "    my $el = eval { $atom->ElementSymbol } || '';",
        "    my ($x, $y, $z) = (0, 0, 0);",
        "    eval { $x = $atom->X; $y = $atom->Y; $z = $atom->Z; };",
        "    my $frac = 'null';",
        "    if ($periodic) {",
        "        my $p = eval { $doc->Lattice3D->ToFractionalPosition(Point(X => $x, Y => $y, Z => $z)) };",
        "        $frac = sprintf('[%.6f,%.6f,%.6f]', $p->X, $p->Y, $p->Z) if $p;",
        "    }",
        "    push @rows, '{\"index\":' . $index . ',\"element\":' . jstr($el)",
        "        . ',\"x\":' . $x . ',\"y\":' . $y . ',\"z\":' . $z",
        "        . ',\"fractional\":' . $frac . '}';",
        "}",
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            is_periodic="jbool($periodic)",
            atom_count="jnum($total)",
            returned="jnum($index)",
            truncated="jbool($index < $total)",
            atoms="'[' . join(',', @rows) . ']'",
        ),
    ).render()


def build_molecule(
    name: str,
    target: str,
    atoms: Sequence[dict[str, Any]],
    bonds: Sequence[dict[str, str]],
    *,
    optimize: bool = False,
    forcefield: str | None = None,
    quality: str | None = None,
    max_iterations: int | None = None,
) -> str:
    lines: list[str] = [
        f"my $name = {lit(name)};",
        f"my $target = {lit(target)};",
        'my $doc = Documents->New($name . ".xsd");',
        "my %atom;",
        "",
    ]
    for atom in atoms:
        atom_id = lit(str(atom["id"]))
        lines.append(
            f"$atom{{{atom_id}}} = $doc->CreateAtom({lit(str(atom['element']))}, "
            f"Point(X => {num(float(atom['x']))}, Y => {num(float(atom['y']))}, Z => {num(float(atom['z']))}));"
        )
    lines.append("")
    for bond in bonds:
        lines.append(
            f"$doc->CreateBond($atom{{{lit(str(bond['atom1']))}}}, $atom{{{lit(str(bond['atom2']))}}}, "
            f"{lit(str(bond['type']))});"
        )
    lines += ["", "my $optimised = 0;", 'my $optimise_error = "";']
    if optimize:
        settings = []
        if forcefield:
            settings.append(f"    CurrentForcefield => {lit(forcefield)},")
        if quality:
            settings.append(f"    Quality => {lit(quality)},")
        if max_iterations is not None:
            settings.append(f"    MaxIterations => {int(max_iterations)},")
        lines += ["eval {"]
        if settings:
            lines += ["    Modules->Forcite->ChangeSettings(["] + settings + ["    ]);"]
        lines += [
            "    Modules->Forcite->GeometryOptimization->Run($doc);",
            "    $optimised = 1;",
            "};",
            "if ($@) { $optimise_error = $@; }",
        ]
    lines += [
        "",
        '$doc->Export($target, Settings(Version => "2020"));',
        "",
        emit(
            ok="jbool(1)",
            name="jstr($name)",
            output="jstr($target)",
            atom_count=f"jnum({len(atoms)})",
            bond_count=f"jnum({len(bonds)})",
            optimized="jbool($optimised)",
            optimization_error="jstr($optimise_error)",
        ),
    ]
    return _header("build_molecule").raw("\n".join(lines)).render()


def build_crystal(
    name: str,
    target: str,
    a: float,
    b: float,
    c: float,
    alpha: float = 90.0,
    beta: float = 90.0,
    gamma: float = 90.0,
    atoms: Sequence[dict[str, Any]] | None = None,
    space_group: str | None = None,
) -> str:
    lines = [
        f"my $name = {lit(name)};",
        f"my $target = {lit(target)};",
        "",
        "# Documents->New always returns a non-periodic document, so the lattice is",
        "# created through the CrystalBuilder tool; the space group expands the atoms.",
        'my $doc = Documents->New($name . ".xsd");',
        "my $builder = Tools->CrystalBuilder->Crystal;",
        f"$builder->SetSpaceGroup({lit(space_group) if space_group else lit('P 1')});",
        f"$builder->SetCellParameters({num(a)}, {num(b)}, {num(c)}, {num(alpha)}, {num(beta)}, {num(gamma)});",
        "$builder->Build($doc);",
        "",
    ]
    for atom in atoms or []:
        u = float(atom.get("u", atom.get("x", 0.0)))
        v = float(atom.get("v", atom.get("y", 0.0)))
        w = float(atom.get("w", atom.get("z", 0.0)))
        lines.append(
            f"$doc->CreateAtom({lit(str(atom['element']))}, "
            f"$doc->Lattice3D->FromFractionalPosition(Point(X => {num(u)}, Y => {num(v)}, Z => {num(w)})));"
        )
    lines += [
        "",
        '$doc->Export($target, Settings(Version => "2020"));',
        "",
        "my $n = 0;",
        "eval { my $atoms = $doc->UnitCell->Atoms; $n = scalar(@$atoms); };",
        "my $volume = eval { $doc->Lattice3D->CellVolume } || 0;",
        "my $group = eval { $doc->Lattice3D->GroupName } || '';",
        "",
        emit(
            ok="jbool(1)",
            name="jstr($name)",
            output="jstr($target)",
            atom_count="jnum($n)",
            cell_volume="jnum($volume)",
            space_group="jstr($group)",
            status="jstr('created')",
        ),
    ]
    return _header("build_crystal").raw("\n".join(lines)).render()


def build_supercell(source: str, target: str, u: int, v: int, w: int) -> str:
    return _header("build_supercell").add(
        f"my $source = {lit(source)};",
        f"my $target = {lit(target)};",
        "my $doc = Documents->Import($source);",
        f"$doc->BuildSuperCell({int(u)}, {int(v)}, {int(w)});",
        '$doc->Export($target, Settings(Version => "2020"));',
        "",
        "my $n = 0;",
        "eval { my $atoms = $doc->UnitCell->Atoms; $n = scalar(@$atoms); };",
        "my $volume = eval { $doc->Lattice3D->CellVolume } || 0;",
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            output="jstr($target)",
            supercell=f"jstr('[{int(u)},{int(v)},{int(w)}]')",
            atom_count="jnum($n)",
            cell_volume="jnum($volume)",
        ),
    ).render()


def surface_slab(
    source: str,
    target: str,
    h: int,
    k: int,
    l: int,
    thickness: float = 10.0,
    vacuum: float = 15.0,
) -> str:
    lines = [
        f"my $source = {lit(source)};",
        f"my $target = {lit(target)};",
        "my $crystal = Documents->Import($source);",
        "",
        f"Tools->SurfaceBuilder->CleaveSurface->DefineCleave($crystal, {int(h)}, {int(k)}, {int(l)});",
        f'Tools->SurfaceBuilder->CleaveSurface->SetThickness({num(thickness)}, "Angstrom");',
        "my $surface = Tools->SurfaceBuilder->CleaveSurface->Cleave;",
    ]
    if vacuum > 0:
        lines.append(f"$surface->BuildVacuumSlab(Settings(VacuumThickness => {num(vacuum)}));")
    lines += [
        '$surface->Export($target, Settings(Version => "2020"));',
        "",
        "my $n = eval { my $atoms = $surface->Atoms; scalar(@$atoms) } || 0;",
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            output="jstr($target)",
            miller_indices=f"jstr('[{int(h)},{int(k)},{int(l)}]')",
            thickness_angstrom=f"jnum({num(thickness)})",
            vacuum_angstrom=f"jnum({num(vacuum)})",
            atom_count="jnum($n)",
        ),
    ]
    return _header("surface_slab").raw("\n".join(lines)).render()


def forcite_optimize(
    source: str,
    target: str | None,
    *,
    forcefield: str,
    quality: str,
    charge: str,
    max_iterations: int,
) -> str:
    target_lit = lit(target or "")
    return _header("forcite_optimize").add(
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        "Modules->Forcite->ChangeSettings([",
        f"    CurrentForcefield => {lit(forcefield)},",
        f"    Quality => {lit(quality)},",
        '    AssignForcefieldTypes => "Yes",',
        '    AssignChargeGroups => "Yes",',
        f"    ChargeAssignment => {lit(charge)},",
        f"    MaxIterations => {int(max_iterations)}",
        "]);",
        "",
        "my $results = eval { Modules->Forcite->GeometryOptimization->Run($doc) };",
        'my $error = $@ || "";',
        "my $converged = 0;",
        "my $exported = 0;",
        "my $target = " + target_lit + ";",
        "if ($results) {",
        "    $converged = eval { $results->Converged } ? 1 : 0;",
        "    my $structure = eval { $results->Structure };",
        "    if ($structure && $target ne '') {",
        "        $exported = eval { $structure->Export($target); 1 } ? 1 : 0;",
        "        $error .= $@ unless $exported;",
        "    }",
        "}",
        "",
        emit(
            ok="jbool($results ? 1 : 0)",
            input="jstr($source)",
            output="jstr($target)",
            document_name="jstr($doc->Name)",
            forcefield=f"jstr({lit(forcefield)})",
            quality=f"jstr({lit(quality)})",
            converged="jbool($converged)",
            exported="jbool($exported)",
            error="jstr($error)",
        ),
    ).render()


def forcite_dynamics(
    source: str,
    target: str | None,
    *,
    forcefield: str = "COMPASS",
    quality: str = "Medium",
) -> str:
    lines = [
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        "Modules->Forcite->ChangeSettings([",
        f"    CurrentForcefield => {lit(forcefield)},",
        f"    Quality => {lit(quality)},",
        '    AssignForcefieldTypes => "Yes",',
        '    AssignChargeGroups => "Yes"',
        "]);",
        "",
        "# This build rejects ensemble/temperature/steps from a headless script, so the",
        "# run uses the task defaults and only forcefield/quality are applied.",
        "my $results = Modules->Forcite->Dynamics->Run($doc);",
        "",
    ]
    if target:
        lines.append(f'$doc->Export({lit(target)}, Settings(Version => "2020"));')
        lines.append("")
    lines.append(
        emit(
            ok="jbool(1)",
            input="jstr($source)",
            output=f"jstr({lit(target or '')})",
            document_name="jstr($doc->Name)",
            forcefield=f"jstr({lit(forcefield)})",
            quality=f"jstr({lit(quality)})",
            status="jstr('completed')",
        )
    )
    return _header("forcite_dynamics").raw("\n".join(lines)).render()


def castep_run(
    source: str,
    *,
    task: str,
    quality: str,
    functional: str,
    cutoff: int | None,
    kpoint: float | None,
    max_iterations: int,
) -> str:
    """CASTEP run.

    Measured on MS 20.1: the Energy/GeometryOptimization objects take the
    task implicitly (`Task => "GeometryOptimization"` is rejected because the
    legal value is "Geometry Optimization"), and a band structure is the
    Properties task with CalculateBandStructure set.
    """
    settings = [
        f"    Quality => {lit(quality)},",
        f"    XCFunctional => {lit(functional)},",
        f"    MaxIterations => {int(max_iterations)},",
    ]
    if cutoff is not None:
        settings.append(f"    EnergyCutoff => {int(cutoff)},")
    if kpoint is not None:
        settings.append(f"    KPointSeparation => {num(kpoint)},")
    if task == "BandStructure":
        settings = [
            '    Task => "Properties",',
            '    CalculateBandStructure => "Dispersion",',
            *settings,
        ]
        call = "Modules->CASTEP->Energy->Run"
    elif task == "GeometryOptimization":
        call = "Modules->CASTEP->GeometryOptimization->Run"
    else:
        call = "Modules->CASTEP->Energy->Run"
    settings[-1] = settings[-1].rstrip(",")
    return _header("castep_run").add(
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        f"my $results = {call}($doc, Settings(",
        *settings,
        "));",
        "",
        "my $energy = eval { $results->TotalEnergy };",
        'my $error = $@ || "";',
        "",
        emit(
            ok="jbool($results ? 1 : 0)",
            input="jstr($source)",
            task=f"jstr({lit(task)})",
            quality=f"jstr({lit(quality)})",
            functional=f"jstr({lit(functional)})",
            total_energy="jnum($energy)",
            error="jstr($error)",
        ),
    ).render()


def castep_template(
    source: str,
    *,
    quality: str,
    task: str,
    functional: str,
    cutoff: int | None,
    kpoint: float | None,
) -> str:
    settings = [
        f"    Quality => {lit(quality)},",
        f"    XCFunctional => {lit(functional)},",
        f"    MaxIterations => {int(_DEFAULT_CASTEP_ITERATIONS)},",
    ]
    if cutoff is not None:
        settings.append(f"    EnergyCutoff => {int(cutoff)},")
    if kpoint is not None:
        settings.append(f"    KPointSeparation => {num(kpoint)},")
    if task == "BandStructure":
        settings = ['    Task => "Properties",', '    CalculateBandStructure => "Dispersion",', *settings]
        call = "Modules->CASTEP->Energy->Run"
    elif task == "GeometryOptimization":
        call = "Modules->CASTEP->GeometryOptimization->Run"
    else:
        call = "Modules->CASTEP->Energy->Run"
    settings[-1] = settings[-1].rstrip(",")
    return _header("castep_template").add(
        f"my $input = {lit(source)};",
        "my $doc = Documents->Import($input);",
        f"my $results = {call}($doc, Settings(",
        *[s + ("," if i < len(settings) - 1 else "") for i, s in enumerate(settings)],
        "));",
        'print "CASTEP Energy finished for " . $doc->Name . "\\n";',
    ).render()


def reflex_xrd(source: str, target: str | None, two_theta_min: float, two_theta_max: float) -> str:
    lines = [
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        "Modules->Reflex->ChangeSettings(Settings(",
        f"    TwoThetaMin => {num(two_theta_min)},",
        f"    TwoThetaMax => {num(two_theta_max)}",
        "));",
        "",
        'my $results = Modules->Reflex->PowderDiffraction->Run($doc, Settings(CreateReflectionsStudyTable => "Yes"));',
    ]
    if target:
        lines += ["", f"eval {{ $results->ReflectionsStudyTable->Export({lit(target)}); 1 }};"]
    lines += [
        "",
        emit(
            ok="jbool(1)",
            source="jstr($source)",
            two_theta_min=f"jnum({num(two_theta_min)})",
            two_theta_max=f"jnum({num(two_theta_max)})",
            status="jstr('completed')",
        ),
    ]
    return _header("reflex_xrd").raw("\n".join(lines)).render()


def dmol3_optimize(
    source: str,
    target: str | None,
    *,
    quality: str = "Medium",
    max_iterations: int = 50,
) -> str:
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int):
        raise TypeError("max_iterations must be an integer")
    settings = [
        f'        "Quality" => {lit(quality)},',
        '        "TheoryLevel" => "GGA",',
        f'        "GeometryOptimizationQuality" => {lit(quality)},',
        '        "Charge" => 0,',
        '        "UseSymmetry" => "No"',
    ]
    if max_iterations > 0:
        # DMol3 has no "MaxIterations" setting (MS rejects the whole ChangeSettings
        # call); the GeometryOptimization step cap is called "Iterations".
        settings[-1] += ","
        settings.append(f'        "Iterations" => {max_iterations}')
    lines = [
        f"my $source = {lit(source)};",
        "my $doc = Documents->Import($source);",
        "",
        "my $results;",
        "my $ok = 0;",
        'my $error = "";',
        "eval {",
        "    Modules->DMol3->ChangeSettings(Settings(",
        *["    " + s for s in settings],
        "    ));",
        "    $results = Modules->DMol3->GeometryOptimization->Run($doc);",
        "    $ok = 1;",
        "};",
        "if ($@) { $error = $@; }",
        "",
        "my $converged = eval { $results->Converged } ? 1 : 0;",
        "my $energy = eval { $results->TotalEnergy };",
        "my $optimised = eval { $results->Structure };",
        "$doc = $optimised if $optimised;",
    ]
    if target:
        lines.append(f'eval {{ $doc->Export({lit(target)}, Settings(Version => "2020")); 1 }};')
    lines += [
        "",
        emit(
            ok="jbool($ok)",
            input="jstr($source)",
            output=f"jstr({lit(target or '')})",
            quality=f"jstr({lit(quality)})",
            theory_level="jstr('GGA')",
            max_iterations=f"jnum({max_iterations})",
            converged="jbool($converged)",
            total_energy="jnum($energy)",
            error="jstr($error)",
        ),
    ]
    return _header("dmol3_optimize").raw("\n".join(lines)).render()


# ---------------------------------------------------------------- catalog
def catalog() -> list[dict[str, str]]:
    """The list returned by material_studio_list_script_templates."""
    entries = [
        ("import_export", "material_studio_import_export", "Import a structure and export it to another format."),
        ("structure_summary", "material_studio_structure_summary", "Import a structure and report atoms, cell, density and formula."),
        ("list_atoms", "material_studio_list_atoms", "Import a structure and report per-atom coordinates."),
        ("build_molecule", "material_studio_build_molecule", "Assemble a molecule from atoms and bonds."),
        ("build_crystal", "material_studio_build_crystal", "Build a periodic crystal from cell parameters and fractional atoms."),
        ("build_supercell", "material_studio_build_supercell", "Expand a cell with BuildSuperCell."),
        ("surface_slab", "material_studio_build_surface_slab", "Cleave a surface and add a vacuum slab."),
        ("forcite_optimize", "material_studio_forcite_optimize", "Forcite geometry optimisation."),
        ("forcite_dynamics", "material_studio_forcite_dynamics", "Forcite molecular dynamics."),
        ("castep_calculate", "material_studio_castep_calculate", "CASTEP energy / optimisation / band structure run."),
        ("castep_template", "material_studio_castep_energy_script", "CASTEP energy script for inspection."),
        ("reflex_xrd", "material_studio_reflex_xrd", "Reflex powder diffraction with a 2-theta range."),
        ("dmol3_optimize", "material_studio_dmol3_optimize", "DMol3 geometry optimisation."),
    ]
    return [{"name": name, "tool": tool, "description": desc} for name, tool, desc in entries]
