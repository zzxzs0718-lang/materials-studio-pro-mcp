"""Run a MaterialsScript program in an isolated job directory.

One job = one directory: ``script.pl``, the launcher's ``.out``, the HTML log and
anything the script exported. Nothing is written outside that directory unless the
script itself writes there.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from . import discovery, envelope

JOBS_SUBDIR = Path(".material-studio-mcp") / "jobs"


class RunnerUnavailable(RuntimeError):
    """No Materials Studio launcher could be found."""


@dataclass(frozen=True)
class JobResult:
    job_id: str
    job_dir: Path
    script_path: Path
    command: list[str] | str
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    ok: bool
    data: dict[str, Any] | None
    log_path: Path | None
    log_text: str
    out_path: Path | None
    out_text: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "job_dir": str(self.job_dir),
            "script_path": str(self.script_path),
            "command": self.command,
            "return_code": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timed_out": self.timed_out,
            "success": self.ok,
            "parsed_json": self.data,
            "log_file": str(self.log_path) if self.log_path else None,
            "materials_log": self.log_text,
            "output_file": str(self.out_path) if self.out_path else None,
            "materials_output": self.out_text,
        }


def _safe_prefix(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned or "msjob"


def _read(path: Path) -> tuple[bool, str]:
    try:
        return True, path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False, ""
    except OSError:
        return True, ""


class Runner:
    """Thin wrapper around the local MaterialsStudio launcher."""

    def __init__(self, settings: discovery.Settings | None = None) -> None:
        self._fixed = settings
        self._resolved: discovery.Settings | None = None
        self._key: tuple[str | None, str | None] | None = None

    @property
    def settings(self) -> discovery.Settings:
        """Re-resolve when the knobs that matter change (keeps tests honest)."""
        if self._fixed is not None:
            return self._fixed
        key = (os.environ.get("MATERIAL_STUDIO_RUNNER"), os.environ.get("MATERIAL_STUDIO_WORKSPACE"))
        if key != self._key or self._resolved is None:
            self._resolved = discovery.load()
            self._key = key
        return self._resolved
    # ------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        s = self.settings
        runner_ok = bool(s.runner and s.runner.exists())
        return {
            "connected": runner_ok,
            "runner": str(s.runner) if s.runner else None,
            "runner_exists": runner_ok,
            "runner_source": s.runner_origin,
            "install_home": str(s.install_home) if s.install_home else None,
            "version": s.version,
            "workspace_root": str(s.workspace),
            "default_timeout_seconds": s.timeout_s,
            "default_cores": s.cores,
            "builtin_structures_path": str(s.structures_dir) if s.structures_dir else None,
            "builtin_structures_available": bool(s.structures_dir and s.structures_dir.is_dir()),
            "extra_runner_args": list(s.extra_args),
            "searched_candidates": [str(p) for p in discovery.candidates()[:25]],
            "searched_candidate_count": len(discovery.candidates()),
            "notes": [
                "Set MATERIAL_STUDIO_RUNNER when the launcher lives outside the default layout.",
                "Materials Studio 20.1 and 24.1 are both supported through MaterialsScript Perl.",
            ],
        }

    # ------------------------------------------------------------ running
    def command(self, script_path: Path, args: Sequence[str], cores: int, project: bool) -> list[str] | str:
        s = self.settings
        template = os.environ.get("MATERIAL_STUDIO_COMMAND_TEMPLATE")
        if template:
            line = template.format(
                runner=str(s.runner),
                script=script_path.stem,
                script_path=str(script_path),
                args=subprocess.list2cmdline(list(args)),
            )
            # Windows takes a command line, POSIX needs it split into argv.
            return line if os.name == "nt" else shlex.split(line)

        assert s.runner is not None
        is_batch_script = s.runner.name.lower() == "runmatscript.bat"
        parts = [str(s.runner)]
        if cores > 1:
            parts += ["-np", str(cores)]
        if project:
            parts += ["-project"]
        parts += list(s.extra_args)
        # RunMatScript.bat appends ".pl" itself, so it wants the stem in the job cwd;
        # RunMatserver.bat takes a path.
        parts.append(script_path.stem if is_batch_script else str(script_path))
        if args:
            parts.append("--")
            parts.extend(args)
        return parts

    def run(
        self,
        script: str,
        *,
        args: Sequence[str] | None = None,
        cwd: str | Path | None = None,
        timeout_s: int | None = None,
        cores: int | None = None,
        project: bool = False,
        prefix: str = "msjob",
    ) -> JobResult:
        s = self.settings
        if not s.runner or not s.runner.exists():
            raise RunnerUnavailable(
                "Materials Studio launcher not found. Set MATERIAL_STUDIO_RUNNER to "
                "RunMatScript.bat or RunMatserver.bat for your install."
            )

        base = Path(cwd).expanduser().resolve() if cwd else s.workspace
        job_dir = base / JOBS_SUBDIR / (
            f"{_safe_prefix(prefix)}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"
        )
        job_dir.mkdir(parents=True, exist_ok=False)
        script_path = job_dir / "script.pl"
        script_path.write_text(script, encoding="utf-8")

        command = self.command(script_path, list(args or ()), cores if cores is not None else s.cores, project)
        env = os.environ.copy()
        env["MATERIAL_STUDIO_MCP_JOB_DIR"] = str(job_dir)
        timeout = timeout_s or s.timeout_s

        timed_out = False
        try:
            completed = subprocess.run(
                command, cwd=str(job_dir), env=env, capture_output=True, timeout=timeout, check=False
            )
            stdout = envelope.decode(completed.stdout)
            stderr = envelope.decode(completed.stderr)
            returncode = completed.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = envelope.decode(exc.stdout)
            stderr = envelope.decode(exc.stderr)
            returncode = -1
            timed_out = True

        out_path = script_path.with_suffix(".pl.out")
        log_path = job_dir / "scriptMatStudioLog.htm"
        has_out, out_text = _read(out_path)
        has_log, log_html = _read(log_path)
        log_text = envelope.html_to_text(log_html)
        combined = "\n".join(part for part in (stdout, out_text) if part)

        ok = (not timed_out) and not envelope.failed(returncode, out_text, log_html)
        data = envelope.parse(combined)
        extra = envelope.metrics(combined, log_text)
        if extra:
            data = dict(data or {})
            data.setdefault("metrics", extra)

        return JobResult(
            job_id=job_dir.name,
            job_dir=job_dir,
            script_path=script_path,
            command=command,
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            ok=ok,
            data=data,
            log_path=log_path if has_log else None,
            log_text=log_text,
            out_path=out_path if has_out else None,
            out_text=out_text,
        )
