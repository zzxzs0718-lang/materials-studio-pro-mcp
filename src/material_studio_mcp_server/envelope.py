"""Result envelope exchanged between a generated Perl script and the server.

A generated script prints one JSON object between two sentinel lines. Keeping the
sentinel on its own line means the payload survives whatever else Materials Studio
writes to stdout (banner text, warnings, module chatter).

This module also owns the small text helpers the job layer needs: decoding the
mixed UTF-8 / Windows-ANSI output, turning the HTML log into plain text, and
pulling the handful of numbers out of CASTEP / Forcite logs.
"""
from __future__ import annotations

import json
import re
from html import unescape
from typing import Any

SENTINEL_OPEN = "__MSMCP_RESULT_OPEN__"
SENTINEL_CLOSE = "__MSMCP_RESULT_CLOSE__"


# ---------------------------------------------------------------- decoding
def decode(raw: bytes | str | None) -> str:
    """Decode runner output, which mixes UTF-8 with the Windows ANSI code page."""
    if not raw:
        return ""
    if isinstance(raw, str):
        return raw
    for encoding in ("utf-8", "mbcs", "latin-1"):
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def html_to_text(markup: str) -> str:
    """Flatten the MatStudioLog.htm report into readable lines."""
    if not markup:
        return ""
    text = re.sub(r"(?is)<br\s*/?>", "\n", markup)
    text = re.sub(r"(?is)</(tr|p|div|h\d)>", "\n", text)
    text = re.sub(r"(?is)<[^>]+>", "", text)
    text = unescape(text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


# ---------------------------------------------------------------- envelope
def parse(text: str) -> dict[str, Any] | None:
    """Return the JSON object between the sentinels, or None when absent."""
    start = text.find(SENTINEL_OPEN)
    if start < 0:
        return None
    start += len(SENTINEL_OPEN)
    end = text.find(SENTINEL_CLOSE, start)
    if end < 0:
        return None
    payload = text[start:end].strip()
    if not payload:
        return None
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        return {"parse_error": str(exc), "raw": payload[:4000]}
    return value if isinstance(value, dict) else {"parse_error": "payload was not an object", "raw": payload[:4000]}


# ---------------------------------------------------------------- failure
_FAILURE_MARKERS = (
    "completion status: (fail)",
    "exiting matserver: status failed",
    "couldn't parse the script",
    "syntax error",
    "execution of -e aborted",
    "failed to checkout ms_",
    "this feature is not available",
    "flexnet licensing error",
    "none of the tasks support",
)


def failed(returncode: int, output: str, log_text: str) -> bool:
    """True when the run did not really succeed.

    The batch wrapper returns 0 even when MaterialsScript raised, so the message
    text decides. Every marker below was seen on a real install.
    """
    if returncode != 0:
        return True
    haystack = f"{output}\n{log_text}".lower()
    return any(marker in haystack for marker in _FAILURE_MARKERS)


# ---------------------------------------------------------------- metrics
_NUMBER = r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
_PATTERNS = {
    "castep_final_energy_ev": re.compile(r"Final\s+(?:free\s+)?energy(?:,\s*E)?\s*[:=]\s*" + _NUMBER + r"\s*eV", re.I),
    "castep_final_rms_force_ev_per_ang": re.compile(r"Final\s+RMS\s+(?:force|gradient)\s*[:=]\s*" + _NUMBER, re.I),
    "forcite_total_energy": re.compile(r"Total\s+Energy\s*[:=]\s*" + _NUMBER + r"\s*(kcal/mol|kJ/mol|eV)?", re.I),
    "rms_gradient": re.compile(r"RMS\s+(?:Force|Gradient)\s*[:=]\s*" + _NUMBER, re.I),
}


def metrics(output: str = "", log_text: str = "") -> dict[str, Any]:
    """Pick known computational-chemistry numbers out of the logs."""
    haystack = f"{output}\n{log_text}"
    found: dict[str, Any] = {}
    for name, pattern in _PATTERNS.items():
        match = pattern.search(haystack)
        if not match:
            continue
        try:
            found[name] = float(match.group(1))
        except (TypeError, ValueError):
            continue
        if name == "forcite_total_energy" and match.lastindex and match.lastindex >= 2 and match.group(2):
            found["forcite_energy_unit"] = match.group(2)
    if "castep_final_rms_force_ev_per_ang" in found:
        found.pop("rms_gradient", None)
    return found
