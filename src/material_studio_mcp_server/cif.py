"""Download CIF files from the Crystallography Open Database and summarise them."""

from __future__ import annotations

import hashlib
import http.client
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__

DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = (
    "www.crystallography.net",
    "crystallography.net",
)

_COD_URL_TEMPLATE = "https://www.crystallography.net/cod/{cod_id}.cif"
_USER_AGENT = f"materials-studio-pro-mcp/{__version__}"
_CHUNK_SIZE = 64 * 1024
_MIN_MAX_BYTES = 1024
_MAX_MAX_BYTES = 100 * 1024 * 1024

_COD_ID_RE = re.compile(r"[0-9]{6,9}")
_NON_DIGITS_RE = re.compile(r"\D")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")
_CIF_SNIFF_RE = re.compile(r"(?m)^[ \t]*(?:data_|_cell_length_)")
_ESD_RE = re.compile(r"\(\d+\)$")
_EXPLICIT_PORT_RE = re.compile(r":\d*$")
_LOOP_TOKEN_RE = re.compile(r"'[^']*'|\"[^\"]*\"|\S+")
_LOOP_END_RE = re.compile(r"^(?:_|loop_|data_|save_|stop_|end_)", re.IGNORECASE)
_ATOM_SITE_TAGS = {"_atom_site_label", "_atom_site_fract_x"}
_SUMMARY_TAGS = frozenset(
    {
        "_cell_length_a",
        "_cell_length_b",
        "_cell_length_c",
        "_cell_angle_alpha",
        "_cell_angle_beta",
        "_cell_angle_gamma",
        "_chemical_formula_sum",
        "_symmetry_space_group_name_h-m",
    }
)


class CifError(ValueError):
    """Raised when a CIF cannot be fetched, validated or parsed."""


def fetch_cif(
    target: str,
    *,
    output_dir: Path | str,
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
    max_bytes: int = 10 * 1024 * 1024,
    timeout_s: float = 30.0,
) -> dict[str, object]:
    """Download a CIF from COD and return its path plus a parsed summary.

    ``target`` is a 6-9 digit COD id (optionally written ``cod/<id>``) or an
    https URL on one of ``allowed_hosts``. The payload is stored under
    ``output_dir`` as ``cod_<id>.cif`` (or a sanitised URL basename).

    The returned mapping contains ``path`` (absolute), ``source_url`` (after
    redirects), ``bytes``, ``sha256`` and the fields of
    :func:`parse_cif_summary`.
    """
    url, filename = _resolve_target(target, allowed_hosts)
    payload, source_url = _download(
        url,
        allowed_hosts=allowed_hosts,
        max_bytes=_clamp_max_bytes(max_bytes),
        timeout_s=timeout_s,
    )
    text = payload.decode("utf-8", errors="replace")
    if not _CIF_SNIFF_RE.search(text):
        raise CifError("not a CIF file")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / filename).resolve()
    path.write_bytes(payload)
    return {
        "path": str(path),
        "source_url": source_url,
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        **_summarise_cif(text.splitlines()),
    }


def parse_cif_summary(path: Path | str) -> dict[str, object]:
    """Read a CIF and return its cell, formula, space group and atom count.

    Fields that the file does not provide are reported as ``None``. Raises
    :class:`CifError` when ``path`` is not an existing file.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise CifError(f"CIF file not found: {file_path}")
    lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return _summarise_cif(lines)


def _summarise_cif(lines: list[str]) -> dict[str, object]:
    """Summarise decoded CIF lines with one tag scan plus the atom-site loop scan."""
    values = _first_values(lines)
    return {
        "cell": {
            "a": _cell_value(values.get("_cell_length_a")),
            "b": _cell_value(values.get("_cell_length_b")),
            "c": _cell_value(values.get("_cell_length_c")),
            "alpha": _cell_value(values.get("_cell_angle_alpha")),
            "beta": _cell_value(values.get("_cell_angle_beta")),
            "gamma": _cell_value(values.get("_cell_angle_gamma")),
        },
        "formula": values.get("_chemical_formula_sum"),
        "space_group": values.get("_symmetry_space_group_name_h-m"),
        "atom_count": _atom_count(lines),
    }


def _first_values(lines: list[str]) -> dict[str, str | None]:
    """First unquoted value of each summary tag, keyed by lower-case tag."""
    values: dict[str, str | None] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        tokens = stripped.split(None, 1)
        tag = tokens[0].lower()
        if tag in _SUMMARY_TAGS and tag not in values:
            raw = tokens[1].strip() if len(tokens) > 1 else ""
            values[tag] = _unquote(raw) or None
            if len(values) == len(_SUMMARY_TAGS):
                break  # first value of every tag is fixed; later lines cannot change it
    return values


def _resolve_target(target: str, allowed_hosts: tuple[str, ...]) -> tuple[str, str]:
    """Map a COD id or URL to the request URL and a safe file name."""
    raw = target.strip()
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme:
        return _validate_url(raw, allowed_hosts), _url_filename(parts.path)
    cod_id = _cod_id(raw)
    url = _COD_URL_TEMPLATE.format(cod_id=cod_id)
    return _validate_url(url, allowed_hosts), f"cod_{cod_id}.cif"


def _cod_id(target: str) -> str:
    """Return the digits of a COD id, which must contain 6 to 9 digits."""
    digits = _NON_DIGITS_RE.sub("", target)
    if not _COD_ID_RE.fullmatch(digits):
        raise CifError("COD id must be a 6-9 digit numeric id.")
    return digits


def _validate_url(url: str, allowed_hosts: tuple[str, ...]) -> str:
    """Validate scheme, userinfo, port and host, then return ``url`` unchanged."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise CifError(
            f"only https:// URLs are allowed, got {parts.scheme or 'no'} scheme"
        )
    if "@" in parts.netloc:
        raise CifError(f"URLs with userinfo are not allowed: {url}")
    try:
        explicit_port = parts.port is not None
    except ValueError as exc:
        raise CifError(f"invalid port in URL: {url}") from exc
    if explicit_port or _EXPLICIT_PORT_RE.search(parts.netloc):
        raise CifError(f"URLs with an explicit port are not allowed: {url}")
    host = (parts.hostname or "").lower()
    allowed = {item.strip().lower() for item in allowed_hosts}
    if host not in allowed:
        raise CifError(
            f"host {host or '<empty>'} is not allowed; "
            f"allowed hosts: {', '.join(sorted(allowed))}"
        )
    return url


def _url_filename(path: str) -> str:
    """Derive a deterministic, path-safe file name from a URL path."""
    base = path.rsplit("/", 1)[-1]
    cleaned = _UNSAFE_FILENAME_RE.sub("_", base).strip(". ")
    return cleaned if cleaned.strip("._-") else "cif_download.cif"


def _clamp_max_bytes(max_bytes: int) -> int:
    """Clamp the byte limit into the supported configuration range."""
    return max(_MIN_MAX_BYTES, min(int(max_bytes), _MAX_MAX_BYTES))


def _download(
    url: str,
    *,
    allowed_hosts: tuple[str, ...],
    max_bytes: int,
    timeout_s: float,
) -> tuple[bytes, str]:
    """Fetch ``url`` while enforcing the host allow-list and the byte limit.

    Two attempts: the first with the default TLS settings, the second pinned to TLS 1.2. The COD
    server (and some TLS-inspecting middleboxes) reset TLS 1.3 handshakes with a bare connection
    reset, which Python surfaces as ``UNEXPECTED_EOF``; HTTP status errors are never retried.
    """
    for attempt, max_tls in ((1, None), (2, ssl.TLSVersion.TLSv1_2)):
        try:
            return _download_once(
                url,
                allowed_hosts=allowed_hosts,
                max_bytes=max_bytes,
                timeout_s=timeout_s,
                max_tls=max_tls,
            )
        except urllib.error.HTTPError as exc:
            # A status error will not change on retry.
            raise CifError(f"failed to download CIF from {url}: {exc}") from exc
        except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
            if attempt == 2:
                raise CifError(f"failed to download CIF from {url}: {exc}") from exc


def _open(
    request: urllib.request.Request,
    *,
    allowed_hosts: tuple[str, ...],
    timeout: float | None = None,
    context: ssl.SSLContext | None = None,
):
    """Single seam for the network call; redirects are checked before they are followed."""
    handlers = [_ValidatingRedirect(allowed_hosts)]
    if context is not None:
        # OpenerDirector.open() does not accept a context keyword. Assign the
        # verified TLS context to HTTPSHandler, keeping redirect validation.
        handlers.append(urllib.request.HTTPSHandler(context=context))
    opener = urllib.request.build_opener(*handlers)
    return opener.open(request, timeout=timeout)


class _ValidatingRedirect(urllib.request.HTTPRedirectHandler):
    """Check a redirect target before the request is sent, not after it lands."""

    def __init__(self, allowed_hosts: tuple[str, ...]) -> None:
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl, self.allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_once(
    url: str,
    *,
    allowed_hosts: tuple[str, ...],
    max_bytes: int,
    timeout_s: float,
    max_tls: ssl.TLSVersion | None = None,
) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    open_kwargs: dict = {"timeout": timeout_s}
    if max_tls is not None:
        context = ssl.create_default_context()
        context.maximum_version = max_tls
        open_kwargs["context"] = context
    with _open(request, allowed_hosts=allowed_hosts, **open_kwargs) as response:
        source_url = response.geturl() or url
        # A redirect must not escape the allow-list either.
        _validate_url(source_url, allowed_hosts)
        payload = bytearray()
        while True:
            chunk = response.read(_CHUNK_SIZE)
            if not chunk:
                break
            payload.extend(chunk)
            if len(payload) > max_bytes:
                raise CifError(f"CIF download exceeds the {max_bytes} byte limit")
    return bytes(payload), source_url


def _cell_value(raw: str | None) -> float | None:
    """Return a numeric CIF value with its standard uncertainty removed."""
    if raw is None:
        return None
    tokens = raw.split()
    if not tokens:
        return None
    token = _ESD_RE.sub("", tokens[0])
    if token in {".", "?"}:
        return None
    try:
        return float(token)
    except ValueError:
        return None


def _unquote(value: str) -> str:
    """Strip one matching pair of CIF quote characters."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def _atom_count(lines: list[str]) -> int | None:
    """Count the rows of the first ``_atom_site`` loop, or None when absent."""
    index = 0
    while index < len(lines):
        tokens = lines[index].strip().split()
        if not tokens or tokens[0].lower() != "loop_":
            index += 1
            continue
        index += 1
        tags: list[str] = []
        while index < len(lines) and lines[index].lstrip().startswith("_"):
            tags.append(lines[index].split()[0].lower())
            index += 1
        if not tags:
            continue
        if _ATOM_SITE_TAGS.isdisjoint(tags):
            while index < len(lines) and not _is_loop_end(lines[index]):
                index += 1
            continue
        return _count_loop_rows(lines, index, len(tags))
    return None


def _count_loop_rows(lines: list[str], index: int, columns: int) -> int:
    """Count value rows until the loop ends, tolerating rows split over lines."""
    tokens = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped or stripped.startswith("#"):
            index += 1
            continue
        if _is_loop_end(lines[index]):
            break
        if stripped.startswith(";"):
            index += 1
            while index < len(lines) and not lines[index].startswith(";"):
                index += 1
            index += 1
            tokens += 1
            continue
        tokens += len(_LOOP_TOKEN_RE.findall(stripped))
        index += 1
    return (tokens + columns - 1) // columns if tokens else 0


def _is_loop_end(line: str) -> bool:
    """True when a line starts a new CIF construct instead of loop values."""
    return bool(_LOOP_END_RE.match(line.strip()))