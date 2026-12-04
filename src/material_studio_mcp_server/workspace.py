"""Workspace-scoped file access: list and read files inside the workspace root."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from stat import S_ISDIR, S_ISLNK

INTERNAL_DIR = ".material-studio-mcp"

_BINARY_SNIFF_BYTES = 8192

# Windows marks symlinks, junctions and mount points with this file attribute.
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


class WorkspaceError(ValueError):
    """Raised when a path escapes the workspace or cannot be read as text."""


def resolve_workspace_path(root: Path | str, candidate: str | Path) -> Path:
    """Resolve candidate inside root and reject anything that escapes it."""

    root_path = Path(root).expanduser()
    if not root_path.exists():
        raise WorkspaceError(f"workspace root does not exist: {root_path}")
    root_path = root_path.resolve()
    try:
        # An absolute candidate replaces root, which is why the check below is
        # on the resolved path rather than on the join.
        resolved = (root_path / Path(candidate)).resolve()
    except (OSError, ValueError) as exc:  # ValueError: embedded NUL or bad drive
        raise WorkspaceError(f"cannot resolve path: {candidate}") from exc
    if not resolved.is_relative_to(root_path):
        raise WorkspaceError(f"path escapes the workspace: {candidate}")
    return resolved


def list_workspace(
    root: Path | str,
    pattern: str = "**/*",
    max_entries: int = 500,
) -> dict[str, object]:
    """List workspace entries matching pattern, newest first."""

    root_path = resolve_workspace_path(root, ".")
    pattern_path = Path(pattern)
    if pattern_path.is_absolute() or ".." in pattern_path.parts:
        raise WorkspaceError(f"invalid pattern: {pattern}")
    try:
        matches = list(root_path.glob(pattern))
    except (OSError, ValueError) as exc:
        raise WorkspaceError(f"invalid pattern: {pattern}") from exc

    entries: list[dict[str, object]] = []
    resolved_dirs: dict[Path, Path | None] = {root_path: root_path}

    def resolve_parent(parent: Path) -> Path | None:
        if parent in resolved_dirs:
            return resolved_dirs[parent]
        try:
            resolved = parent.resolve()
        except OSError:
            resolved = None
        resolved_dirs[parent] = resolved
        return resolved

    for path in matches:
        relative = path.relative_to(root_path)
        if INTERNAL_DIR in relative.parts:
            continue
        try:
            link_info = path.lstat()
        except OSError:
            continue
        is_link = S_ISLNK(link_info.st_mode) or bool(
            getattr(link_info, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT
        )
        if is_link:
            try:
                # A link inside the workspace may point outside it: resolve() catches
                # both symlinks and Windows junctions, and such entries are not shown.
                if not path.resolve().is_relative_to(root_path):
                    continue
                info = path.stat()
            except OSError:
                continue
        else:
            # A plain entry can only escape through a parent directory; resolving
            # each directory once is enough and avoids one resolve() per file.
            parent = resolve_parent(path.parent)
            if parent is None or not parent.is_relative_to(root_path):
                continue
            info = link_info
        is_dir = S_ISDIR(info.st_mode)
        entries.append(
            {
                "path": relative.as_posix(),
                "size": 0 if is_dir else info.st_size,
                "mtime": dt.datetime.fromtimestamp(info.st_mtime, dt.timezone.utc).isoformat(),
                "is_dir": is_dir,
                "_mtime": info.st_mtime,
            }
        )

    entries.sort(key=lambda entry: entry["_mtime"], reverse=True)
    for entry in entries:
        del entry["_mtime"]

    limit = max(0, max_entries)
    return {
        "root": str(root_path),
        "entries": entries[:limit],
        "truncated": len(entries) > limit,
    }


def read_text_file(
    root: Path | str,
    relative_path: str,
    *,
    max_bytes: int = 200_000,
    start_line: int = 1,
    max_lines: int = 2000,
) -> dict[str, object]:
    """Read a text file from the workspace within byte and line limits."""

    root_path = resolve_workspace_path(root, ".")
    path = resolve_workspace_path(root_path, relative_path)
    try:
        info = path.stat()
    except OSError as exc:
        raise WorkspaceError(f"file does not exist: {relative_path}") from exc
    if S_ISDIR(info.st_mode):
        raise WorkspaceError(f"not a file: {relative_path}")

    size = info.st_size
    with path.open("rb") as handle:
        head = handle.read(_BINARY_SNIFF_BYTES)
        read_limit = max(0, max_bytes)
        if read_limit <= len(head):
            data = head[:read_limit]
            handle.seek(len(data))
        else:
            data = head + handle.read(read_limit - len(head))
        if b"\x00" in head:
            raise WorkspaceError("binary file, not text")
        byte_truncated = size > len(data)
        total_lines = _count_lines(handle, data) if byte_truncated else None

    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if byte_truncated:
        # Drop the replacement char left by a multi-byte sequence cut at the limit.
        if text.endswith("\ufffd"):
            text = text[:-1]
            lines = text.splitlines()
    else:
        total_lines = len(lines)

    start = max(1, start_line)
    window = lines[start - 1 : start - 1 + max(0, max_lines)]
    truncated = byte_truncated or (start - 1 + len(window)) < total_lines

    return {
        "path": path.relative_to(root_path).as_posix(),
        "size": size,
        "total_lines": total_lines,
        "start_line": start,
        "returned_lines": len(window),
        "truncated": truncated,
        "content": "\n".join(window),
    }


def _count_lines(handle, initial: bytes = b"") -> int:
    """Count lines without holding the whole file in memory."""

    count = initial.count(b"\n")
    last = initial[-1:]
    while chunk := handle.read(1 << 20):
        count += chunk.count(b"\n")
        last = chunk[-1:]
    if last and last != b"\n":
        count += 1
    return count
