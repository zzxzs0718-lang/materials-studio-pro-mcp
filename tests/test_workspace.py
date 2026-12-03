import os
import subprocess
import sys
from pathlib import Path

import pytest

from material_studio_mcp_server.workspace import (
    WorkspaceError,
    list_workspace,
    read_text_file,
    resolve_workspace_path,
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "sub").mkdir(parents=True)
    (root / ".material-studio-mcp").mkdir()
    (root / "a.txt").write_text("alpha\n", encoding="utf-8", newline="\n")
    (root / "sub" / "b.txt").write_text("beta\n", encoding="utf-8", newline="\n")
    (root / "中文.txt").write_text("中文内容\n", encoding="utf-8", newline="\n")
    (root / ".material-studio-mcp" / "cache.log").write_text(
        "internal\n", encoding="utf-8", newline="\n"
    )
    (root / "big.log").write_bytes(b"line\n" * 200_000)
    (root / "binary.bin").write_bytes(b"\x00\x01\x02binary")
    os.utime(root / "a.txt", (1000, 1000))
    os.utime(root / "sub" / "b.txt", (2000, 2000))
    os.utime(root / "中文.txt", (3000, 3000))
    return root


def test_list_entries_are_relative_posix_and_skip_internal_dir(root: Path) -> None:
    result = list_workspace(root)

    assert result["root"] == str(root.resolve())
    assert result["truncated"] is False
    paths = [entry["path"] for entry in result["entries"]]
    assert "a.txt" in paths
    assert "sub/b.txt" in paths
    assert "中文.txt" in paths
    assert "sub" in paths
    assert not any(".material-studio-mcp" in path for path in paths)
    assert "\\" not in "".join(paths)

    by_path = {entry["path"]: entry for entry in result["entries"]}
    assert by_path["a.txt"]["is_dir"] is False
    assert by_path["a.txt"]["size"] == len("alpha\n")
    assert by_path["sub"]["is_dir"] is True
    assert by_path["sub"]["size"] == 0
    assert by_path["big.log"]["size"] == 1_000_000

    mtimes = [entry["mtime"] for entry in result["entries"]]
    assert mtimes == sorted(mtimes, reverse=True)
    assert by_path["中文.txt"]["mtime"] > by_path["a.txt"]["mtime"]


def test_list_sorted_by_mtime_descending(tmp_path: Path) -> None:
    root = tmp_path / "ordered"
    root.mkdir()
    older = root / "older.txt"
    newer = root / "newer.txt"
    older.write_text("old\n", encoding="utf-8", newline="\n")
    newer.write_text("new\n", encoding="utf-8", newline="\n")
    os.utime(older, (1_600_000_000, 1_600_000_000))
    os.utime(newer, (1_700_000_000, 1_700_000_000))

    paths = [entry["path"] for entry in list_workspace(root)["entries"]]

    assert paths == ["newer.txt", "older.txt"]


def test_list_respects_max_entries(tmp_path: Path) -> None:
    root = tmp_path / "many"
    root.mkdir()
    for index in range(5):
        (root / f"f{index}.txt").write_text(f"{index}\n", encoding="utf-8", newline="\n")

    all_entries = list_workspace(root)
    capped = list_workspace(root, max_entries=2)

    assert len(all_entries["entries"]) == 5
    assert all_entries["truncated"] is False
    assert len(capped["entries"]) == 2
    assert capped["truncated"] is True


def test_list_honours_pattern(root: Path) -> None:
    paths = [entry["path"] for entry in list_workspace(root, pattern="*.txt")["entries"]]

    assert sorted(paths) == sorted(["a.txt", "中文.txt"])


def test_parent_traversal_is_rejected(root: Path) -> None:
    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        resolve_workspace_path(root, "..\\..\\escape")


def test_absolute_path_outside_root_is_rejected(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text("secret\n", encoding="utf-8", newline="\n")

    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        resolve_workspace_path(root, outside)

    if sys.platform == "win32":
        with pytest.raises(WorkspaceError, match="escapes the workspace"):
            resolve_workspace_path(root, r"C:\Windows\win.ini")


def test_absolute_path_inside_root_is_allowed(root: Path) -> None:
    target = root / "a.txt"

    assert resolve_workspace_path(root, target) == target.resolve()


def test_missing_root_is_rejected(tmp_path: Path) -> None:
    missing = tmp_path / "missing"

    with pytest.raises(WorkspaceError, match="workspace root does not exist"):
        resolve_workspace_path(missing, "a.txt")
    with pytest.raises(WorkspaceError, match="workspace root does not exist"):
        list_workspace(missing)
    with pytest.raises(WorkspaceError, match="workspace root does not exist"):
        read_text_file(missing, "a.txt")


def test_non_escaping_subpath_resolves(root: Path) -> None:
    assert resolve_workspace_path(root, "sub/b.txt") == (root / "sub" / "b.txt").resolve()


def _link_dir(link: Path, target: Path) -> bool:
    """Create a directory link; Windows falls back to a junction (no admin needed)."""

    try:
        link.symlink_to(target, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if sys.platform != "win32":
        return False
    completed = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        text=True,
    )
    return completed.returncode == 0 and link.exists()


def test_symlink_escape_is_rejected(tmp_path: Path) -> None:
    # Windows 上创建 symlink 需要管理员权限或开发者模式，普通测试进程通常建不了，
    # 所以先试 symlink、再退回 junction（建 junction 不需要管理员权限）；两者都失败才跳过。
    # 该保护来自 resolve() 之后判 is_relative_to，symlink 和 junction 都会被 resolve 展开。
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "secret.txt").write_text("secret\n", encoding="utf-8", newline="\n")
    if not _link_dir(root / "link", outside):
        pytest.skip("neither symlink nor junction could be created for this user")

    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        resolve_workspace_path(root, "link/secret.txt")
    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        read_text_file(root, "link/secret.txt")
    assert list_workspace(root)["entries"] == []


def test_list_rejects_escaping_pattern(root: Path) -> None:
    with pytest.raises(WorkspaceError, match="invalid pattern"):
        list_workspace(root, pattern="../*")
    with pytest.raises(WorkspaceError, match="invalid pattern"):
        list_workspace(root, pattern=str(root / "*.txt"))


def test_read_text_file_returns_content(root: Path) -> None:
    result = read_text_file(root, "中文.txt")

    assert result["path"] == "中文.txt"
    assert result["size"] == len("中文内容\n".encode("utf-8"))
    assert result["total_lines"] == 1
    assert result["start_line"] == 1
    assert result["returned_lines"] == 1
    assert result["truncated"] is False
    assert result["content"] == "中文内容"


def test_read_text_file_window(root: Path) -> None:
    target = root / "lines.txt"
    target.write_text(
        "\n".join(f"L{index}" for index in range(1, 11)) + "\n", encoding="utf-8", newline="\n"
    )

    result = read_text_file(root, "lines.txt", start_line=3, max_lines=2)

    assert result["total_lines"] == 10
    assert result["start_line"] == 3
    assert result["returned_lines"] == 2
    assert result["content"] == "L3\nL4"
    assert result["truncated"] is True


def test_read_text_file_start_line_past_end(root: Path) -> None:
    result = read_text_file(root, "a.txt", start_line=99)

    assert result["content"] == ""
    assert result["returned_lines"] == 0
    assert result["truncated"] is False


def test_read_text_file_empty_file(tmp_path: Path) -> None:
    root = tmp_path / "empty-root"
    root.mkdir()
    (root / "empty.txt").write_text("", encoding="utf-8", newline="\n")

    result = read_text_file(root, "empty.txt")

    assert result["size"] == 0
    assert result["total_lines"] == 0
    assert result["returned_lines"] == 0
    assert result["content"] == ""
    assert result["truncated"] is False


def test_read_text_file_max_bytes_truncates(root: Path) -> None:
    file_result = read_text_file(root, "big.log")

    assert file_result["size"] == 1_000_000
    assert file_result["truncated"] is True
    assert file_result["total_lines"] == 200_000
    assert len(file_result["content"]) <= 200_000
    assert file_result["content"].startswith("line\nline\n")
    assert "\ufffd" not in file_result["content"]


def test_read_text_file_small_max_bytes(root: Path) -> None:
    result = read_text_file(root, "a.txt", max_bytes=3)

    assert result["truncated"] is True
    assert result["content"] == "alp"


def test_read_text_file_rejects_binary(root: Path) -> None:
    with pytest.raises(WorkspaceError, match="binary file, not text"):
        read_text_file(root, "binary.bin")


def test_read_text_file_rejects_missing_file(root: Path) -> None:
    with pytest.raises(WorkspaceError, match="file does not exist"):
        read_text_file(root, "nope.txt")


def test_read_text_file_rejects_directory(root: Path) -> None:
    with pytest.raises(WorkspaceError, match="not a file"):
        read_text_file(root, "sub")