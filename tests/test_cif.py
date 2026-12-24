"""Offline tests for the COD CIF downloader and parser."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

import pytest

from material_studio_mcp_server import __version__
from material_studio_mcp_server import cif as cif_module
from material_studio_mcp_server.cif import (
    DEFAULT_ALLOWED_HOSTS,
    CifError,
    fetch_cif,
    parse_cif_summary,
)

COD_URL = "https://www.crystallography.net/cod/1010364.cif"

SAMPLE_CIF = """data_1010364

_cell_length_a    5.430(2)
_cell_length_b    5.430(2)
_cell_length_c    5.430(2)
_cell_angle_alpha 90.0
_cell_angle_beta  90.0
_cell_angle_gamma 90.0
_chemical_formula_sum  'Si2'
_symmetry_space_group_name_H-M  'F d -3 m'

loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
Si1 0.0 0.0 0.0
Si2 0.25 0.25 0.25
""".encode("utf-8")


class FakeResponse:
    """Minimal stand-in for the object `urllib.request.urlopen` returns."""

    def __init__(
        self, payload: bytes, url: str, chunk_limit: int | None = None
    ) -> None:
        self._payload = payload
        self._url = url
        self._chunk_limit = chunk_limit
        self._position = 0
        self.bytes_served = 0

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False

    def geturl(self) -> str:
        return self._url

    def read(self, size: int = -1) -> bytes:
        take = len(self._payload) - self._position
        if size is not None and size >= 0:
            take = min(take, size)
        if self._chunk_limit is not None:
            take = min(take, self._chunk_limit)
        chunk = self._payload[self._position : self._position + take]
        self._position += len(chunk)
        self.bytes_served += len(chunk)
        return chunk


def install_urlopen(
    monkeypatch: pytest.MonkeyPatch, response: FakeResponse
) -> dict[str, object]:
    """Patch the network seam and capture the request it received."""
    captured: dict[str, object] = {}

    def fake_open(
        request: urllib.request.Request, timeout: float | None = None, **kwargs: object
    ) -> FakeResponse:
        captured["request"] = request
        captured["timeout"] = timeout
        return response

    monkeypatch.setattr("material_studio_mcp_server.cif._open", fake_open)
    return captured


def forbid_urlopen(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("urlopen must not be called")

    monkeypatch.setattr("material_studio_mcp_server.cif._open", explode)


def test_fetch_cif_downloads_and_summarises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured = install_urlopen(monkeypatch, FakeResponse(SAMPLE_CIF, COD_URL))
    output_dir = tmp_path / "downloads"

    result = fetch_cif("1010364", output_dir=output_dir)

    path = output_dir / "cod_1010364.cif"
    assert path.is_file()
    assert path.read_bytes() == SAMPLE_CIF
    assert result["path"] == str(path.resolve())
    assert Path(str(result["path"])).is_absolute()
    assert result["source_url"] == COD_URL
    assert result["bytes"] == len(SAMPLE_CIF)
    assert result["sha256"] == hashlib.sha256(SAMPLE_CIF).hexdigest()
    assert result["cell"] == {
        "a": 5.43,
        "b": 5.43,
        "c": 5.43,
        "alpha": 90.0,
        "beta": 90.0,
        "gamma": 90.0,
    }
    assert result["formula"] == "Si2"
    assert result["space_group"] == "F d -3 m"
    assert result["atom_count"] == 2
    assert set(result) == {
        "path",
        "source_url",
        "bytes",
        "sha256",
        "cell",
        "formula",
        "space_group",
        "atom_count",
    }

    request = captured["request"]
    assert isinstance(request, urllib.request.Request)
    assert request.full_url == COD_URL
    assert request.header_items() == [("User-agent", f"materials-studio-pro-mcp/{__version__}")]
    assert captured["timeout"] == 30.0


@pytest.mark.parametrize("target", ["1010364", "cod/1010364"])
def test_fetch_cif_normalises_cod_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, target: str
) -> None:
    captured = install_urlopen(monkeypatch, FakeResponse(SAMPLE_CIF, COD_URL))

    result = fetch_cif(target, output_dir=tmp_path)

    request = captured["request"]
    assert isinstance(request, urllib.request.Request)
    assert request.full_url == COD_URL
    assert Path(str(result["path"])).name == "cod_1010364.cif"


def test_fetch_cif_sanitises_url_basename(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    url = "https://www.crystallography.net/cod/a b;c.cif"
    install_urlopen(monkeypatch, FakeResponse(SAMPLE_CIF, url))

    result = fetch_cif(url, output_dir=tmp_path)

    assert Path(str(result["path"])).name == "a_b_c.cif"


def test_fetch_cif_accepts_cell_length_only_payload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payload = b"_cell_length_a 5.0\n_cell_length_b 5.0\n"
    install_urlopen(monkeypatch, FakeResponse(payload, COD_URL))

    result = fetch_cif("1010364", output_dir=tmp_path)

    assert result["cell"] == {
        "a": 5.0,
        "b": 5.0,
        "c": None,
        "alpha": None,
        "beta": None,
        "gamma": None,
    }


def test_fetch_cif_stops_at_max_bytes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    payload = SAMPLE_CIF + b"# " + b"x" * 4000 + b"\n"
    response = FakeResponse(payload, COD_URL, chunk_limit=256)
    install_urlopen(monkeypatch, response)

    with pytest.raises(CifError, match="byte limit"):
        fetch_cif("1010364", output_dir=tmp_path, max_bytes=1024)

    assert response.bytes_served < len(payload)
    assert not (tmp_path / "cod_1010364.cif").exists()


def test_fetch_cif_clamps_tiny_max_bytes_to_floor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_urlopen(monkeypatch, FakeResponse(SAMPLE_CIF, COD_URL))

    result = fetch_cif("1010364", output_dir=tmp_path, max_bytes=10)

    assert result["bytes"] == len(SAMPLE_CIF)


def test_fetch_cif_rejects_unknown_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    forbid_urlopen(monkeypatch)

    with pytest.raises(CifError) as excinfo:
        fetch_cif("https://evil.example.com/1010364.cif", output_dir=tmp_path)

    message = str(excinfo.value)
    assert "evil.example.com" in message
    for host in DEFAULT_ALLOWED_HOSTS:
        assert host in message


def test_fetch_cif_rejects_redirect_to_foreign_host(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class ReadForbidden(FakeResponse):
        def read(self, size: int = -1) -> bytes:
            raise AssertionError("payload must not be read after a bad redirect")

    install_urlopen(
        monkeypatch,
        ReadForbidden(SAMPLE_CIF, "https://evil.example.com/1010364.cif"),
    )

    with pytest.raises(CifError, match="allowed hosts"):
        fetch_cif(COD_URL, output_dir=tmp_path)


def test_fetch_cif_rejects_non_cif_payload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    install_urlopen(monkeypatch, FakeResponse(b"<html>nope</html>", COD_URL))

    with pytest.raises(CifError, match="not a CIF file"):
        fetch_cif("1010364", output_dir=tmp_path)

    assert not (tmp_path / "cod_1010364.cif").exists()


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("http://www.crystallography.net/cod/1010364.cif", "https"),
        ("https://user@www.crystallography.net/cod/1010364.cif", "userinfo"),
        ("https://www.crystallography.net:8443/cod/1010364.cif", "port"),
    ],
)
def test_fetch_cif_rejects_unsafe_urls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, target: str, message: str
) -> None:
    forbid_urlopen(monkeypatch)

    with pytest.raises(CifError, match=message):
        fetch_cif(target, output_dir=tmp_path)


@pytest.mark.parametrize("target", ["12345", "1234567890", "not-an-id"])
def test_fetch_cif_rejects_invalid_cod_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, target: str
) -> None:
    forbid_urlopen(monkeypatch)

    with pytest.raises(CifError, match="6-9 digit"):
        fetch_cif(target, output_dir=tmp_path)


def test_parse_cif_summary_reads_fields(tmp_path: Path) -> None:
    path = tmp_path / "sample.cif"
    path.write_bytes(SAMPLE_CIF)

    summary = parse_cif_summary(path)

    cell = summary["cell"]
    assert isinstance(cell, dict)
    assert cell["a"] == 5.43
    assert cell["b"] == 5.43
    assert cell["gamma"] == 90.0
    assert summary["formula"] == "Si2"
    assert summary["space_group"] == "F d -3 m"
    assert summary["atom_count"] == 2


def test_parse_cif_summary_leaves_missing_fields_none(tmp_path: Path) -> None:
    path = tmp_path / "minimal.cif"
    path.write_text("data_minimal\n_cell_length_a 7.5\n", encoding="utf-8")

    summary = parse_cif_summary(path)

    assert summary["cell"] == {
        "a": 7.5,
        "b": None,
        "c": None,
        "alpha": None,
        "beta": None,
        "gamma": None,
    }
    assert summary["formula"] is None
    assert summary["space_group"] is None
    assert summary["atom_count"] is None


def test_parse_cif_summary_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(CifError, match="not found"):
        parse_cif_summary(tmp_path / "missing.cif")
def test_download_retries_once_on_connection_reset(monkeypatch) -> None:
    import urllib.error

    from material_studio_mcp_server import cif

    calls = {"n": 0}

    def flaky(url, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.URLError(OSError(10054, "connection reset"))
        return b"data_x\n_cell_length_a 1\n", url

    monkeypatch.setattr(cif, "_download_once", flaky)
    payload, source = cif._download(
        "https://www.crystallography.net/cod/1000000.cif",
        allowed_hosts=("www.crystallography.net",),
        max_bytes=1024,
        timeout_s=5.0,
    )
    assert payload.startswith(b"data_x")
    assert source.endswith("1000000.cif")
    assert calls["n"] == 2


def test_download_falls_back_to_tls12(monkeypatch) -> None:
    import ssl as _ssl
    import urllib.error

    from material_studio_mcp_server import cif

    seen: list = []

    def flaky(url, **kwargs):
        seen.append(kwargs.get("max_tls"))
        if len(seen) == 1:
            raise urllib.error.URLError(_ssl.SSLEOFError("EOF occurred in violation of protocol"))
        return b"data_x\n_cell_length_a 1\n", url

    monkeypatch.setattr(cif, "_download_once", flaky)
    payload, _ = cif._download(
        "https://www.crystallography.net/cod/1000000.cif",
        allowed_hosts=("www.crystallography.net",),
        max_bytes=1024,
        timeout_s=5.0,
    )
    assert payload.startswith(b"data_x")
    assert seen == [None, _ssl.TLSVersion.TLSv1_2]


def test_download_does_not_retry_http_errors(monkeypatch) -> None:
    import urllib.error

    from material_studio_mcp_server import cif

    calls = {"n": 0}

    def not_found(url, **kwargs):
        calls["n"] += 1
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)

    monkeypatch.setattr(cif, "_download_once", not_found)
    try:
        cif._download(
            "https://www.crystallography.net/cod/1000000.cif",
            allowed_hosts=("www.crystallography.net",),
            max_bytes=1024,
            timeout_s=5.0,
        )
    except cif.CifError as exc:
        assert "404" in str(exc) or "Not Found" in str(exc)
    else:
        raise AssertionError("HTTPError should surface as CifError")
    assert calls["n"] == 1


def test_redirect_to_a_foreign_host_is_rejected_before_it_is_followed():
    handler = cif_module._ValidatingRedirect(DEFAULT_ALLOWED_HOSTS)
    with pytest.raises(CifError):
        handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/x.cif")


def test_cod_id_respects_configured_allowlist(tmp_path, monkeypatch):
    forbid_urlopen(monkeypatch)
    with pytest.raises(CifError, match="not allowed"):
        fetch_cif("1010364", output_dir=tmp_path, allowed_hosts=("example.org",))


def test_tls_fallback_uses_context_in_https_handler(tmp_path, monkeypatch):
    import ssl
    import urllib.error

    contexts = []

    class FakeOpener:
        def open(self, request, timeout=None):
            if len(contexts) == 1:
                raise urllib.error.URLError(OSError("connection reset"))
            return FakeResponse(SAMPLE_CIF, request.full_url)

    def fake_build_opener(*handlers):
        https_handlers = [h for h in handlers if isinstance(h, urllib.request.HTTPSHandler)]
        contexts.append(https_handlers[0]._context if https_handlers else None)
        assert any(isinstance(h, cif_module._ValidatingRedirect) for h in handlers)
        return FakeOpener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_build_opener)
    result = fetch_cif("1010364", output_dir=tmp_path)
    assert result["atom_count"] == 2
    assert contexts[0] is None
    assert contexts[1].maximum_version == ssl.TLSVersion.TLSv1_2
    assert contexts[1].check_hostname
    assert contexts[1].verify_mode == ssl.CERT_REQUIRED
