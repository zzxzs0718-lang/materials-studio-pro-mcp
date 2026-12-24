"""Tool layer: dry-run contracts, path handling and error paths (no Materials Studio)."""
from __future__ import annotations

from pathlib import Path

import pytest

from material_studio_mcp_server import discovery, job
from material_studio_mcp_server.schema import BuildMoleculeInput
from material_studio_mcp_server.tools import _base, build, library, simulate, status, structure


@pytest.fixture(autouse=True)
def workspace(monkeypatch, tmp_path: Path):
    """Throwaway workspace plus a launcher that cannot reach Materials Studio."""
    fake = tmp_path / "RunMatScript.bat"
    fake.write_text("@echo off\r\nexit /b 1\r\n", encoding="utf-8")
    monkeypatch.setenv("MATERIAL_STUDIO_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("MATERIAL_STUDIO_RUNNER", str(fake))
    yield tmp_path


def test_get_status_shape():
    reply = status.material_studio_get_status()
    assert reply["ok"] is True
    assert "runner" in reply and "workspace_root" in reply
    assert reply["cif"]["allowed_hosts"]


def test_list_script_templates():
    reply = status.material_studio_list_script_templates()
    assert reply["ok"] is True
    assert len(reply["templates"]) == 13
    assert all({"name", "tool", "description"} <= set(t) for t in reply["templates"])


def test_validate_script_reports_errors():
    reply = status.material_studio_validate_script("my $x = 1;")
    assert reply["ok"] is True
    assert reply["valid"] is False


def test_dry_run_returns_the_script_without_touching_materials_studio():
    reply = structure.material_studio_import_export(
        source_file="models/in.cif", output_file="models/out.xsd", dry_run=True
    )
    assert reply["ok"] is True and reply["dry_run"] is True
    assert "Documents->Import" in reply["script"]
    assert "models" in reply["planned"]["output_file"]


def test_relative_paths_resolve_against_the_workspace(workspace: Path):
    reply = structure.material_studio_structure_summary(source_file="models/water.xsd", dry_run=True)
    assert Path(reply["planned"]["source_file"]) == (workspace / "models" / "water.xsd").resolve()


def test_absolute_paths_are_kept(workspace: Path):
    absolute = str((workspace / "abs.xsd").resolve())
    reply = structure.material_studio_structure_summary(source_file=absolute, dry_run=True)
    assert reply["planned"]["source_file"] == absolute


def test_workspace_read_rejects_escape(workspace: Path):
    reply = library.material_studio_workspace_read(relative_path="..\\..\\Windows\\win.ini")
    assert reply["ok"] is False
    assert "escapes the workspace" in reply.get("error", "")


def test_workspace_read_round_trip(workspace: Path):
    (workspace / "note.txt").write_text("line one\nline two\n", encoding="utf-8")
    reply = library.material_studio_workspace_read(relative_path="note.txt")
    assert reply["ok"] is True
    assert "line one" in reply["content"]


def test_workspace_list_is_confined(workspace: Path):
    (workspace / "a.txt").write_text("x", encoding="utf-8")
    reply = library.material_studio_workspace_list(pattern="*.txt")
    assert reply["ok"] is True
    assert [e["path"] for e in reply["entries"]] == ["a.txt"]


def test_molecule_templates_are_listed():
    reply = library.material_studio_molecule_templates()
    names = {t["name"] for t in reply["templates"]}
    assert {"water", "methane", "benzene", "ethanol", "tnt"} <= names


def test_build_molecule_from_template_dry_run(workspace: Path):
    reply = build.material_studio_build_molecule(output_file="h2o.xsd", template="water", dry_run=True)
    assert reply["ok"] is True
    assert "CreateAtom" in reply["script"]
    assert reply["planned"]["atoms"] == 3


def test_build_molecule_needs_atoms_or_template():
    reply = build.material_studio_build_molecule(output_file="x.xsd", dry_run=True)
    assert reply["ok"] is False
    assert "template" in reply["error"]


def test_unknown_template_is_rejected():
    reply = build.material_studio_build_molecule(output_file="x.xsd", template="unobtainium", dry_run=True)
    assert reply["ok"] is False
    assert "unknown molecule template" in reply["error"]


def test_build_tnt_dry_run_has_21_atoms():
    reply = build.material_studio_build_tnt(output_file="tnt.xsd", dry_run=True)
    assert reply["ok"] is True
    assert reply["planned"]["atoms"] == 21


def test_build_crystal_dry_run_mentions_the_builder(workspace: Path):
    reply = build.material_studio_build_crystal(
        output_file="nacl.xsd", a=5.64, b=5.64, c=5.64, space_group="F m -3 m", dry_run=True
    )
    assert reply["ok"] is True
    assert "Tools->CrystalBuilder->Crystal" in reply["script"]
    assert "F m -3 m" in reply["script"]


def test_surface_slab_dry_run(workspace: Path):
    reply = build.material_studio_build_surface_slab(
        source_file="cu.xsd", output_file="cu100.xsd", h=1, k=0, l=0, dry_run=True
    )
    assert reply["ok"] is True
    assert "CleaveSurface" in reply["script"]


def test_missing_runner_is_reported_as_an_error(monkeypatch, workspace: Path):
    from material_studio_mcp_server import job

    monkeypatch.setattr(job.discovery, "load", lambda cwd=None: discovery.Settings(workspace=workspace))
    reply = structure.material_studio_import_export(source_file="a.cif", output_file="a.xsd")
    assert reply["ok"] is False
    assert "launcher" in reply["error"].lower() or "runner" in reply["error"].lower()


def test_non_ascii_output_path_never_reaches_the_launcher():
    """MS drops non-ASCII paths silently, so the tool must say so instead."""
    reply = build.material_studio_build_molecule(output_file=r"D:\毕设\water.xsd", template="water")
    assert reply["ok"] is False
    assert "ASCII" in reply["error"]
    assert reply.get("script")


def test_generated_paths_stay_ascii():
    assert BuildMoleculeInput(output_file=r"D:\ms-work\water.xsd").output_file.endswith("water.xsd")


def test_tool_reply_carries_only_the_log_tail(tmp_path: Path, monkeypatch):
    """A whole MatStudio log is megabytes; the reply must not be."""
    from material_studio_mcp_server.tools import _base

    class Result:
        ok = True
        ran = True
        timed_out = False
        stdout = "banner"
        stderr = ""
        log_text = "L" * 50_000
        out_text = "O" * 50_000
        data = {"ok": True}

        def as_dict(self):
            return {"job_id": "x", "materials_log": self.log_text, "ok": True}

    monkeypatch.setattr(_base.runner, "run", lambda *a, **k: Result())
    reply = _base.execute("print 1;", prefix="t")
    assert len(reply["materials_log"]) <= 4003
    assert len(reply["materials_output"]) <= 4003


def test_simulate_tools_resolve_relative_paths(workspace: Path):
    """MS runs with cwd = the job dir, so a relative path must be made absolute."""
    cases = [
        lambda: simulate.material_studio_forcite_optimize(input_file="a.xsd", dry_run=True),
        lambda: simulate.material_studio_forcite_dynamics(input_file="a.xsd", dry_run=True),
        lambda: simulate.material_studio_castep_calculate(input_file="a.xsd", dry_run=True),
        lambda: simulate.material_studio_castep_energy_script(input_file="a.xsd"),
        lambda: simulate.material_studio_reflex_xrd(source_file="a.xsd", dry_run=True),
        lambda: simulate.material_studio_dmol3_optimize(input_file="a.xsd", dry_run=True),
    ]
    for build_reply in cases:
        reply = build_reply()
        script = reply["script"]
        assert str(workspace).replace("\\", "\\\\") in script, script.splitlines()[2]


def test_working_dir_is_resolved_against_the_workspace(workspace: Path):
    reply = build.material_studio_build_molecule(
        output_file="h2o.xsd", template="water", working_dir="runs", dry_run=True
    )
    assert reply["planned"] is not None
    model = BuildMoleculeInput(output_file="h2o.xsd", template="water", working_dir="runs")
    assert model.working_dir == str(workspace / "runs")


def test_run_script_forwards_its_args(workspace: Path, monkeypatch):
    """args was documented as "passed after --" but used to be dropped."""
    seen: dict[str, object] = {}

    class Result:
        ok = True
        ran = True
        timed_out = False
        stdout = ""
        stderr = ""
        log_text = ""
        out_text = ""
        data: dict = {}

        def as_dict(self) -> dict:
            return {"job_id": "x"}

    def fake_run(script: str, **kwargs: object):
        seen.update(kwargs)
        seen["script"] = script
        return Result()

    monkeypatch.setattr(_base.runner, "run", fake_run)
    reply = status.material_studio_run_script(script="print 1;", args=["a", "b"], job_prefix="p")
    assert reply["ok"] is True
    assert seen["args"] == ["a", "b"]
    assert seen["prefix"] == "p"


def test_search_builtin_rejects_a_category_that_escapes(workspace: Path, monkeypatch):
    library_root = workspace / "library"
    library_root.mkdir()
    (workspace / "outside").mkdir()
    monkeypatch.setenv("MATERIAL_STUDIO_STRUCTURES", str(library_root))
    reply = library.material_studio_search_builtin(category="../outside")
    assert reply["ok"] is False
    assert "escapes" in reply["error"]


def test_fetch_cif_output_dir_is_workspace_relative(workspace: Path, monkeypatch):
    seen: dict[str, object] = {}

    def fake_fetch(target: str, **kwargs: object) -> dict:
        seen.update(kwargs)
        seen["target"] = target
        return {"ok": True}

    monkeypatch.setattr("material_studio_mcp_server.cif.fetch_cif", fake_fetch)
    library.material_studio_fetch_cif(target="1010364", output_dir="cif_dl")
    assert seen["output_dir"] == workspace / "cif_dl"


def test_a_working_dir_that_is_a_file_gives_a_clean_error(workspace: Path):
    blocker = workspace / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    reply = build.material_studio_build_molecule(
        output_file="h2o.xsd", template="water", working_dir=str(blocker)
    )
    assert reply["ok"] is False
    assert "job directory" in reply["error"]


def test_build_molecule_rejects_dangling_bonds(workspace: Path):
    reply = build.material_studio_build_molecule(
        output_file="x.xsd",
        atoms=[{"id": "a1", "element": "O", "x": 0, "y": 0, "z": 0}],
        bonds=[{"atom1": "a1", "atom2": "a2"}],
        dry_run=True,
    )
    assert reply["ok"] is False
    assert "unknown atom id" in reply["error"]


def test_build_molecule_rejects_duplicate_atom_ids(workspace: Path):
    reply = build.material_studio_build_molecule(
        output_file="x.xsd",
        atoms=[
            {"id": "a1", "element": "O", "x": 0, "y": 0, "z": 0},
            {"id": "a1", "element": "H", "x": 1, "y": 0, "z": 0},
        ],
        dry_run=True,
    )
    assert reply["ok"] is False
    assert "duplicate atom id" in reply["error"]


class _FakeResult:
    def __init__(self, ok=True, out_text="", log_text="", data=None):
        self.ok = ok
        self.ran = True
        self.timed_out = False
        self.stdout = ""
        self.stderr = ""
        self.log_text = log_text
        self.out_text = out_text
        self.data = data

    def as_dict(self):
        return {"job_id": "x", "materials_log": self.log_text, "materials_output": self.out_text}


def test_execute_creates_the_output_folder(workspace: Path, monkeypatch):
    """MS Export refuses a missing folder, so execute() creates it first."""
    monkeypatch.setattr(_base.runner, "run", lambda *a, **k: _FakeResult())
    target = workspace / "new" / "nested" / "out.xsd"
    _base.execute("print 1;", prefix="t", outputs=[str(target)])
    assert target.parent.is_dir()


def test_failure_message_uses_the_script_output_not_the_html_log(workspace: Path, monkeypatch):
    """The HTML log often just says 'couldn't parse'; script.pl.out has the reason."""
    monkeypatch.setattr(
        _base.runner, "run",
        lambda *a, **k: _FakeResult(ok=False, out_text="Destination folder does not exist",
                                    log_text="Couldn't parse the script, possibly a syntax error"),
    )
    reply = _base.execute("print 1;", prefix="t")
    assert "Destination folder does not exist" in reply["error"]


def test_reflex_needs_min_below_max(workspace: Path):
    reply = simulate.material_studio_reflex_xrd(
        source_file="a.xsd", two_theta_min=60.0, two_theta_max=10.0, dry_run=True
    )
    assert reply["ok"] is False
    assert "two_theta_min" in reply["error"]


def test_slab_rejects_all_zero_miller_indices(workspace: Path):
    reply = build.material_studio_build_surface_slab(
        source_file="a.xsd", output_file="s.xsd", h=0, k=0, l=0, dry_run=True
    )
    assert reply["ok"] is False
    assert "Miller" in reply["error"]


def test_fetch_cif_cannot_exceed_configured_download_limit(workspace, monkeypatch):
    seen = {}
    settings = discovery.Settings(workspace=workspace, cif_bytes=2048)
    monkeypatch.setattr(library, "runner", job.Runner(settings))
    def fake_fetch(target, **kwargs):
        seen.update(kwargs)
        return {"path": str(workspace / "test.cif")}
    monkeypatch.setattr(library.cif, "fetch_cif", fake_fetch)
    reply = library.material_studio_fetch_cif("1010364", max_bytes=4096)
    assert seen["max_bytes"] == 2048
    assert reply["ok"] is True


def test_fetch_cif_returns_structured_error(monkeypatch):
    def fake_fetch(*args, **kwargs):
        raise library.cif.CifError("download blocked")
    monkeypatch.setattr(library.cif, "fetch_cif", fake_fetch)
    assert library.material_studio_fetch_cif("1010364") == {
        "ok": False, "error": "download blocked",
    }


def test_execute_reports_output_directory_error(workspace, monkeypatch):
    blocker = workspace / "file"
    blocker.write_text("content", encoding="utf-8")
    monkeypatch.setattr(_base.runner, "run", lambda *args, **kwargs: pytest.fail("must not launch"))
    reply = _base.execute("print 1;", prefix="test", outputs=[str(blocker / "out.xsd")])
    assert reply["ok"] is False
    assert "output directory" in reply["error"]
