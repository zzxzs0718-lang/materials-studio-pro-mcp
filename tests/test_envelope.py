"""Envelope parsing, decoding and log metric extraction."""
from __future__ import annotations

from material_studio_mcp_server import envelope


def test_parse_reads_the_object_between_sentinels():
    text = f"banner\n{envelope.SENTINEL_OPEN}\n{{\"ok\": true, \"n\": 3}}\n{envelope.SENTINEL_CLOSE}\nbye"
    assert envelope.parse(text) == {"ok": True, "n": 3}


def test_parse_returns_none_without_sentinels():
    assert envelope.parse("just output") is None


def test_parse_reports_broken_json_instead_of_raising():
    text = f"{envelope.SENTINEL_OPEN}{{not json}}{envelope.SENTINEL_CLOSE}"
    result = envelope.parse(text)
    assert result is not None and "parse_error" in result


def test_decode_prefers_utf8_then_falls_back():
    assert envelope.decode("héllo") == "héllo"
    assert envelope.decode("héllo".encode("utf-8")) == "héllo"
    assert envelope.decode(b"\xff\xfe") != ""


def test_html_to_text_flattens_markup():
    html = "<html><body><tr><td>Completion status:</td><td>(FAIL)</td></tr><br/></body></html>"
    text = envelope.html_to_text(html)
    assert "Completion status:" in text and "<" not in text


def test_failed_detects_known_markers():
    assert envelope.failed(0, "Completion status: (FAIL)", "") is True
    assert envelope.failed(1, "", "") is True
    assert envelope.failed(0, "*** SCF run converged ***", "") is False


def test_metrics_picks_castep_and_forcite_numbers():
    out = "Final energy, E = -123.4567 eV\nTotal Energy : -45.6 kcal/mol"
    found = envelope.metrics(out)
    assert found["castep_final_energy_ev"] == -123.4567
    assert found["forcite_total_energy"] == 45.6 * -1 or found["forcite_total_energy"] == -45.6
    assert found["forcite_energy_unit"] == "kcal/mol"
