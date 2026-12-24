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


class _FakeProc:
    """Stand-in for subprocess.Popen around the launcher."""

    def __init__(self, rc: int = 0, out: bytes = b"", err: bytes = b"", hang: bool = False) -> None:
        self.returncode = rc
        self.pid = 4321
        self._out, self._err, self._hang = out, err, hang

    def communicate(self, timeout: float | None = None):
        if self._hang:
            self._hang = False  # hang once, then behave like a killed process
            raise subprocess.TimeoutExpired("launcher", timeout, output=b"", stderr=b"")
        return self._out, self._err


def test_run_captures_the_envelope_and_writes_a_job_dir(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))

    payload = '{"ok": true, "atom_count": 3}'

    stdout = f"banner\n{envelope.SENTINEL_OPEN}\n{payload}\n{envelope.SENTINEL_CLOSE}".encode()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc(out=stdout))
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

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc())
    monkeypatch.setattr(job, "_read", lambda p: (True, "Completion status: (FAIL)"))
    result = runner.run("print 1;")
    assert result.ok is False


def test_timeout_is_reported(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))

    killed: list[int] = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc(hang=True))
    monkeypatch.setattr(job, "_kill_tree", lambda proc: killed.append(proc.pid))
    result = runner.run("print 1;", timeout_s=1)
    assert result.timed_out is True
    assert result.ok is False
    assert killed == [4321], "the whole process tree must be killed, not just the launcher"


def test_non_ascii_working_dir_is_rejected_before_launching(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    with pytest.raises(job.NonAsciiPath):
        runner.run("print 1;", cwd=tmp_path / "毕设")


def test_exit_zero_without_a_log_is_not_success(tmp_path: Path, monkeypatch):
    """What a non-ASCII path used to look like: rc 0, no log, no envelope."""
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc())
    result = runner.run("print 1;")
    assert result.ran is False
    assert result.ok is False


def test_status_reports_the_workspace(tmp_path: Path):
    runner = job.Runner(_settings(tmp_path))
    status = runner.status()
    assert status["workspace_root"] == str(tmp_path)
    assert "runner" in status and "searched_candidates" in status


def test_script_with_non_ascii_is_refused(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    with pytest.raises(job.NonAsciiPath) as exc:
        runner.run("my $f = 'D:\\毕设\\a.xsd';")
    assert "ASCII" in str(exc.value)


def test_keep_jobs_prunes_the_oldest_directories(tmp_path: Path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    settings = discovery.Settings(workspace=tmp_path, runner=launcher, keep_jobs=2)
    runner = job.Runner(settings)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc())

    import time

    for i in range(4):
        runner.run("print 1;")
        time.sleep(0.01)
    jobs = sorted(p.name for p in (tmp_path / ".material-studio-mcp" / "jobs").iterdir())
    assert len(jobs) == 2


@pytest.mark.parametrize("payload", [
    '{"ok": false, "error": "Calculation failed"}',
    '{"success": false, "error": "Calculation failed"}',
    '{"ok": invalid}',
])
def test_run_does_not_report_failed_or_invalid_envelope_as_success(tmp_path, monkeypatch, payload):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    stdout = f"{envelope.SENTINEL_OPEN}\n{payload}\n{envelope.SENTINEL_CLOSE}".encode()
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc(out=stdout))
    result = runner.run("print 1;")
    assert result.ran is True
    assert result.ok is False


def test_run_checks_failure_markers_in_launcher_stdout(tmp_path, monkeypatch):
    launcher = tmp_path / "RunMatScript.bat"
    launcher.write_text("@echo off\n", encoding="utf-8")
    runner = job.Runner(_settings(tmp_path, launcher))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: _FakeProc(out=b"Completion status: (FAIL)"))
    monkeypatch.setattr(job, "_read", lambda p: (True, "log exists"))
    assert runner.run("print 1;").ok is False
