"""Locate a Materials Studio install and resolve runtime settings.

Precedence for every knob is: explicit environment variable, then discovery,
then a built-in default. Nothing here launches Materials Studio.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

RUNNER_VARS = ("MATERIAL_STUDIO_RUNNER", "MS_RUNNER", "BIOVIA_MATERIALS_STUDIO_RUNNER")
HOME_VARS = ("MATERIAL_STUDIO_HOME", "MS_HOME", "BIOVIA_MATERIALS_STUDIO_HOME")

# Both launchers ship in etc/Scripting/bin; the server runner is preferred when present.
LAUNCHERS = ("RunMatserver.bat", "RunMatServer.bat", "RunMatScript.bat", "MaterialsScript.bat")

INSTALL_ROOTS = (
    r"C:\Program Files\BIOVIA",
    r"C:\Program Files (x86)\BIOVIA",
    r"D:\Program Files\BIOVIA",
    r"D:\Program Files (x86)\BIOVIA",
    r"E:\Program Files\BIOVIA",
    r"E:\Program Files (x86)\BIOVIA",
    r"C:\Program Files\Dassault Systemes",
    r"C:\Program Files (x86)\Dassault Systemes",
    r"D:\Program Files\Dassault Systemes",
    r"D:\Program Files (x86)\Dassault Systemes",
    r"C:\Program Files\Accelrys",
    r"C:\Program Files (x86)\Accelrys",
    r"D:\Program Files\Accelrys",
    r"D:\Program Files (x86)\Accelrys",
)

DEFAULT_CIF_HOSTS = ("www.crystallography.net", "crystallography.net")
DEFAULT_CIF_BYTES = 10 * 1024 * 1024
MIN_CIF_BYTES = 1024
MAX_CIF_BYTES = 100 * 1024 * 1024


@dataclass(frozen=True)
class Settings:
    """Resolved runtime settings for one server process."""

    workspace: Path
    runner: Path | None = None
    runner_origin: str = "not found"
    install_home: Path | None = None
    timeout_s: int = 3600
    cores: int = 1
    extra_args: tuple[str, ...] = ()
    structures_dir: Path | None = None
    cif_hosts: tuple[str, ...] = DEFAULT_CIF_HOSTS
    cif_bytes: int = DEFAULT_CIF_BYTES
    keep_jobs: int = 0

    @property
    def version(self) -> str | None:
        if self.install_home is None:
            return None
        match = re.search(r"Materials Studio\s+(\d+(?:\.\d+)?)", str(self.install_home))
        return match.group(1) if match else None


# ---------------------------------------------------------------- discovery
def _dedupe(paths) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for path in paths:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            out.append(path)
    return out


def _launchers_under(home: Path) -> list[Path]:
    bin_dir = home / "etc" / "Scripting" / "bin"
    return [bin_dir / name for name in LAUNCHERS]


def candidates() -> list[Path]:
    """Every runner path worth checking, environment override first, newest install first."""
    ordered: list[Path] = [Path(os.environ[var]) for var in RUNNER_VARS if os.environ.get(var)]

    homes: list[Path] = [Path(os.environ[var]) for var in HOME_VARS if os.environ.get(var)]
    for root in INSTALL_ROOTS:
        root_path = Path(root)
        if not root_path.is_dir():
            continue
        try:
            homes.extend(sorted(root_path.glob("Materials Studio*"), reverse=True))
        except OSError:
            continue

    for home in homes:
        ordered.extend(_launchers_under(home))
    return _dedupe(ordered)


def find_runner() -> tuple[Path | None, str]:
    """Return (runner, origin) where origin says how it was found."""
    for var in RUNNER_VARS:
        value = os.environ.get(var)
        if value:
            path = Path(value)
            if path.exists():
                return path, f"env:{var}"
    for path in candidates():
        if path.exists():
            origin = "discovered"
            if any(str(path).startswith(str(Path(os.environ[v]))).lower() for v in HOME_VARS if os.environ.get(v)):
                origin = "install-home"
            return path, origin
    return None, "not found"


def find_install_home(runner: Path | None) -> Path | None:
    for var in HOME_VARS:
        value = os.environ.get(var)
        if value:
            return Path(value)
    if runner is not None:
        # <home>/etc/Scripting/bin/<launcher>
        try:
            return runner.parents[3]
        except IndexError:
            return None
    return None


def find_structures(home: Path | None) -> Path | None:
    """The installed structure library, .xsd on 24.1 and .msi on 20.1."""
    override = os.environ.get("MATERIAL_STUDIO_STRUCTURES")
    if override:
        path = Path(override)
        if path.is_dir():
            return path
    if home is None:
        return None
    for candidate in (home / "share" / "Structures", home / "Share" / "Structures"):
        if candidate.is_dir():
            return candidate
    return None


# ---------------------------------------------------------------- env parsing
def _int_env(name: str, default: int, low: int, high: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(float(raw.strip()))
    except ValueError:
        return default
    return max(low, min(high, value))


def _bytes_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    scale = 1
    for suffix, factor in (("mib", 1024 ** 2), ("mb", 1024 ** 2), ("kib", 1024), ("kb", 1024), ("b", 1)):
        if raw.endswith(suffix):
            raw, scale = raw[: -len(suffix)].strip(), factor
            break
    try:
        value = int(float(raw) * scale)
    except ValueError:
        return default
    return max(MIN_CIF_BYTES, min(MAX_CIF_BYTES, value))


def _hosts_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if not raw:
        return default
    hosts = tuple(part.strip().lower() for part in raw.split(",") if part.strip())
    return hosts or default


def _args_env(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return ()
    # A quoted command fragment is common on Windows; shlex keeps the quotes honest.
    import shlex

    try:
        parts = shlex.split(raw, posix=False)
    except ValueError:
        return tuple(raw.split())
    # posix=False keeps the quotes in the token; list2cmdline would then escape
    # them into literal quote characters in argv.
    return tuple(
        part[1:-1] if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'" else part
        for part in parts
    )


def load(cwd: Path | None = None) -> Settings:
    """Resolve settings once per call; cheap enough to call on every tool."""
    base = Path(os.environ.get("MATERIAL_STUDIO_WORKSPACE") or (cwd or Path.cwd()))
    runner, origin = find_runner()
    home = find_install_home(runner)
    return Settings(
        workspace=base.expanduser().resolve(),
        runner=runner,
        runner_origin=origin,
        install_home=home,
        timeout_s=_int_env("MATERIAL_STUDIO_SCRIPT_TIMEOUT", 3600, 1, 7 * 24 * 3600),
        cores=_int_env("MATERIAL_STUDIO_CORES", 1, 1, 256),
        extra_args=_args_env("MATERIAL_STUDIO_RUNNER_ARGS"),
        structures_dir=find_structures(home),
        cif_hosts=_hosts_env("MS_MCP_ALLOWED_CIF_HOSTS", DEFAULT_CIF_HOSTS),
        cif_bytes=_bytes_env("MS_MCP_MAX_CIF_BYTES", DEFAULT_CIF_BYTES),
        keep_jobs=_int_env("MATERIAL_STUDIO_KEEP_JOBS", 0, 0, 100_000),
    )

def workspace_root(cwd: Path | None = None) -> Path:
    """Workspace root without probing the install (cheap; safe to call per request)."""
    raw = os.environ.get("MATERIAL_STUDIO_WORKSPACE")
    base = Path(raw) if raw else (cwd or Path.cwd())
    return base.expanduser().resolve()
