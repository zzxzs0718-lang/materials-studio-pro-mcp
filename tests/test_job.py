"""Job execution: command construction, job directories and result folding."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from material_studio_mcp_server import discovery, envelope, job


def _settings(tmp_path: Path, runner: Path | None = None, cores: int = 1) -> discovery.Settings:
    return discovery.Settings(workspace=tmp_path, runner=runner, cores=cores)


def test_missing_runner_raises(tmp_path: Path):
    runner = job.Runner(_settings(tmp_path))
    with pytest.raises(job.RunnerUnavailable):
        runner.run("print 1;")


def test_runmatscript_gets_the_stem_and_runs_in_the_job_dir(tmp_path: Path):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    script = tmp_path / "script.pl"
    command = runner.command(script, [], 1, False)
    assert command[-1] == "script"
    assert command[0] == str(launcher)


def test_runmatserver_gets_the_full_path(tmp_path: Path):
    launcher = tmp_path / "RunMatserver.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    command = runner.command(tmp_path / "script.pl", [], 1, False)
    assert command[-1].endswith("script.pl")


def test_cores_and_project_flags(tmp_path: Path):
    launcher = tmp_path / "RunMatserver.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher, cores=4))
    command = runner.command(tmp_path / "script.pl", [], 4, True)
    assert "-np" in command and "4" in command and "-project" in command


def test_command_template_returns_something_executable(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatserver.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    monkeypatch.setenv("MATERIAL_STUDIO_COMMAND_TEMPLATE", '"{runner}" "{script_path}"')
    script = tmp_path / "script.pl"
    command = runner.command(script, [], 1, False)
    if os.name == "nt":
        # CreateProcess takes a command line; a one-element list would be quoted
        # into a single impossible program name.
        assert isinstance(command, str)
        assert command == f'"{launcher}" "{script}"'
    else:
        assert command == [str(launcher), str(script)]


def test_run_captures_the_envelope_and_writes_a_job_dir(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))

    payload = '{"ok": true, "atom_count": 3}'

    class Completed:
        returncode = 0
        stdout = f"banner\n{envelope.SENTINEL_OPEN}\n{payload}\n{envelope.SENTINEL_CLOSE}"
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Completed())
    result = runner.run("print 1;")

    assert result.ok is True
    assert result.data == {"ok": True, "atom_count": 3}
    assert result.script_path.is_file()
    assert result.job_dir.parent.name == "jobs"
    assert result.script_path.read_text(encoding="utf-8") == "print 1;"


def test_run_marks_a_completion_failure_as_not_ok(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))

    class Completed:
        returncode = 0
        stdout = ""
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Completed())
    monkeypatch.setattr(job, "_read", lambda p: (True, "Completion status: (FAIL)"))
    result = runner.run("print 1;")
    assert result.ok is False


def test_timeout_is_reported(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))

    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1, output=b"", stderr=b"")

    monkeypatch.setattr(subprocess, "run", boom)
    result = runner.run("print 1;", timeout_s=1)
    assert result.timed_out is True
    assert result.ok is False


def test_status_reports_the_workspace(tmp_path: Path):
    runner = job.Runner(_settings(tmp_path))
    status = runner.status()
    assert status["workspace_root"] == str(tmp_path)
    assert "runner" in status and "searched_candidates" in status
