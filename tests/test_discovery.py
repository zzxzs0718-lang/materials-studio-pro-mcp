"""Discovery: env overrides, candidate ordering, and unit parsing."""
from __future__ import annotations

from pathlib import Path

from material_studio_mcp_server import discovery


def test_workspace_root_honours_env(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MATERIAL_STUDIO_WORKSPACE", str(tmp_path))
    assert discovery.workspace_root() == tmp_path.resolve()


def test_workspace_root_falls_back_to_cwd(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("MATERIAL_STUDIO_WORKSPACE", raising=False)
    assert discovery.workspace_root(tmp_path) == tmp_path.resolve()


def test_runner_env_wins(monkeypatch, tmp_path: Path):
    fake = tmp_path / "RunMatScript.bat"
    fake.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setenv("MATERIAL_STUDIO_RUNNER", str(fake))
    runner, origin = discovery.find_runner()
    assert runner == fake
    assert origin == "env:MATERIAL_STUDIO_RUNNER"


def test_candidates_start_with_the_env_override(monkeypatch, tmp_path: Path):
    fake = tmp_path / "RunMatserver.bat"
    monkeypatch.setenv("MATERIAL_STUDIO_RUNNER", str(fake))
    assert discovery.candidates()[0] == fake


def test_settings_parse_cores_and_timeout(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MATERIAL_STUDIO_CORES", "8")
    monkeypatch.setenv("MATERIAL_STUDIO_SCRIPT_TIMEOUT", "120")
    settings = discovery.load(tmp_path)
    assert settings.cores == 8
    assert settings.timeout_s == 120


def test_cores_are_clamped(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MATERIAL_STUDIO_CORES", "9999")
    assert discovery.load(tmp_path).cores == 256


def test_cif_size_suffixes(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MS_MCP_MAX_CIF_BYTES", "2MiB")
    assert discovery.load(tmp_path).cif_bytes == 2 * 1024 * 1024


def test_cif_hosts_are_normalised(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MS_MCP_ALLOWED_CIF_HOSTS", " Example.org , cod.local ")
    assert discovery.load(tmp_path).cif_hosts == ("example.org", "cod.local")
