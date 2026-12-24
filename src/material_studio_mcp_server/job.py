"""Run a MaterialsScript program in an isolated job directory.

One job = one directory: ``script.pl``, the launcher's ``.out``, the HTML log and
anything the script exported. Nothing is written outside that directory unless the
script itself writes there.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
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


class NonAsciiPath(ValueError):
    """Materials Studio's Perl bridge cannot take a non-ASCII path.

    Measured on MS 20.1: Export() raises "BSTR could not be converted to narrow
    CP_ACP string" for any non-ASCII path, and a non-ASCII working directory makes
    the launcher exit 0 without writing a log at all.
    """


_ASCII_HINT = (
    "Materials Studio's Perl bridge only handles ASCII paths; use an ASCII "
    "directory such as D:\\ms-work."
)


def _require_ascii(path: Path, what: str) -> None:
    text = str(path)
    if text.isascii():
        return
    bad = next(ch for ch in text if not ch.isascii())
    raise NonAsciiPath(f"{what} contains {bad!r} (U+{ord(bad):04X}): {text}. {_ASCII_HINT}")


def _require_ascii_script(script: str) -> None:
    """The Perl bridge fails on any non-ASCII string, so never launch such a program.

    Measured on MS 20.1: Export() aborts with "BSTR could not be converted to
    narrow CP_ACP string" for a single non-ASCII character, paths and document
    names alike. Comments are rejected too - cheaper than a silent empty job.
    """
    for number, line in enumerate(script.splitlines(), 1):
        if line.isascii():
            continue
        bad = next(ch for ch in line if not ch.isascii())
        raise NonAsciiPath(
            f"script line {number} contains {bad!r} (U+{ord(bad):04X}): {line.strip()[:120]}. "
            f"{_ASCII_HINT}"
        )


def _prune_jobs(jobs_dir: Path, keep: int) -> None:
    """Delete the oldest job directories, keeping ``keep`` of them."""
    try:
        dirs = sorted((p for p in jobs_dir.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    for old in dirs[: max(0, len(dirs) - keep)]:
        shutil.rmtree(old, ignore_errors=True)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill the launcher and the Materials Studio processes it spawned."""
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
    else:
        proc.kill()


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
    ran: bool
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
            "ran": self.ran,
            "success": self.ok,
            "parsed_json": self.data,
            "log_file": str(self.log_path) if self.log_path else None,
            "materials_log": self.log_text,
            "materials_output": self.out_text,
            "materials_output_file": str(self.out_path) if self.out_path else None,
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
        _candidates = discovery.candidates()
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
            "keep_jobs": s.keep_jobs,
            "builtin_structures_path": str(s.structures_dir) if s.structures_dir else None,
            "builtin_structures_available": bool(s.structures_dir and s.structures_dir.is_dir()),
            "extra_runner_args": list(s.extra_args),
            "searched_candidates": [str(p) for p in _candidates[:25]],
            "searched_candidate_count": len(_candidates),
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
        _require_ascii(base, "working directory")
        job_dir = base / JOBS_SUBDIR / (
            f"{_safe_prefix(prefix)}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"
        )
        job_dir.mkdir(parents=True, exist_ok=False)
        _require_ascii_script(script)
        script_path = job_dir / "script.pl"
        script_path.write_text(script, encoding="utf-8")

        command = self.command(script_path, list(args or ()), cores if cores is not None else s.cores, project)
        env = os.environ.copy()
        env["MATERIAL_STUDIO_MCP_JOB_DIR"] = str(job_dir)
        # A POSIX locale inherited from the client makes the bundled perl warn and
        # changes how it decodes file names.
        for var in ("LANG", "LC_ALL", "LC_CTYPE"):
            env.pop(var, None)
        timeout = timeout_s or s.timeout_s

        creation = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        proc = subprocess.Popen(
            command, cwd=str(job_dir), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=creation,
        )
        timed_out = False
        try:
            raw_out, raw_err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
            raw_out, raw_err = proc.communicate(timeout=30)
        stdout = envelope.decode(raw_out)
        stderr = envelope.decode(raw_err)
        returncode = -1 if timed_out else proc.returncode

        out_path = script_path.with_suffix(".pl.out")
        log_path = job_dir / "scriptMatStudioLog.htm"
        has_out, out_text = _read(out_path)
        has_log, log_html = _read(log_path)
        log_text = envelope.html_to_text(log_html)
        combined = "\n".join(part for part in (stdout, out_text) if part)

        data = envelope.parse(combined)
        # No log and no envelope means the launcher never actually ran the script
        # (exit code 0 with no output at all is what a bad path looks like).
        ran = has_log or data is not None
        payload_failed = data is not None and (
            data.get("ok") is False
            or data.get("success") is False
            or "parse_error" in data
        )
        diagnostic = "\n".join(part for part in (combined, stderr) if part)
        ok = (
            not timed_out and ran and not payload_failed
            and not envelope.failed(returncode, diagnostic, f"{log_html}\n{log_text}")
        )
        extra = envelope.metrics(combined, log_text)
        if extra:
            data = dict(data or {})
            data.setdefault("metrics", extra)

        if s.keep_jobs:
            _prune_jobs(job_dir.parent, s.keep_jobs)

        return JobResult(
            job_id=job_dir.name,
            job_dir=job_dir,
            script_path=script_path,
            command=command,
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            ran=ran,
            ok=ok,
            data=data,
            log_path=log_path if has_log else None,
            log_text=log_text,
            out_path=out_path if has_out else None,
            out_text=out_text,
        )
