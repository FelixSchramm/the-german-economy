"""Tests fuer die XLSX-Anbindungen (ifo, ZEW) — Build + Transform, offline.

Geprueft wird der deterministische Teil: XLSX je Reihe (Wertspalte) einlesen,
Datumszellen auf Monatsperioden bringen, ins Ziel-Schema mappen. Dazu die reine
Extract-Logik ohne Netz: ZEW-Link-Scraping und ifo-Monats-Rueckfall.

Die realen XLSX-Layouts sind ohne die Originaldateien nicht gesichert; die
Fixtures modellieren ein einfaches Layout (Header Zeile 1, Zeit in A, Werte ab B).
Siehe pipeline/config/ifo.yml und pipeline/config/zew.yml.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest
import requests

from pipeline import build as build_module
from pipeline.extract import _common, ifo, zew

FIXTURES = Path(__file__).resolve().parent / "fixtures"
IFO_YML = Path(__file__).resolve().parent.parent / "pipeline" / "config" / "ifo.yml"

IFO_CONFIG = {
    "sheet": None,
    "first_data_row": 2,
    "time_col": "A",
    "series": [
        {
            "indicator_id": "ifo_klima",
            "value_col": "B",
            "indicator_name": "ifo Geschaeftsklima",
            "geo": "DE",
            "unit": "Index 2015=100",
            "adjustment": "sca",
            "update_rhythm": "monthly",
            "description": "ifo Geschaeftsklima",
        },
        {
            "indicator_id": "ifo_lage",
            "value_col": "C",
            "indicator_name": "ifo Geschaeftslage",
            "geo": "DE",
            "unit": "Index 2015=100",
            "adjustment": "sca",
            "update_rhythm": "monthly",
            "description": "ifo Lage",
        },
        {
            "indicator_id": "ifo_erwartung",
            "value_col": "D",
            "indicator_name": "ifo Geschaeftserwartungen",
            "geo": "DE",
            "unit": "Index 2015=100",
            "adjustment": "sca",
            "update_rhythm": "monthly",
            "description": "ifo Erwartungen",
        },
    ],
}

ZEW_CONFIG = {
    "sheet": None,
    "first_data_row": 2,
    "time_col": "A",
    "series": [
        {
            "indicator_id": "zew_erwartungen",
            "value_col": "B",
            "indicator_name": "ZEW-Konjunkturerwartungen",
            "geo": "DE",
            "unit": "Saldo",
            "adjustment": "nsa",
            "update_rhythm": "monthly",
            "description": "ZEW-Erwartungen",
        }
    ],
}


def _place(tmp_path: Path, source: str, indicator_ids: list[str]) -> None:
    """Kopiert XLSX-Fixtures an die vom Build erwarteten Roh-Pfade.

    :param tmp_path: Arbeitsverzeichnis.
    :param source: Quellenkuerzel.
    :param indicator_ids: Reihen-Schluessel (Ordnernamen).
    """
    for indicator_id in indicator_ids:
        raw_dir = tmp_path / "data" / "raw" / source / indicator_id
        raw_dir.mkdir(parents=True)
        shutil.copy(FIXTURES / source / indicator_id / "2026-07-26.xlsx", raw_dir)


def test_ifo_reads_three_columns(tmp_path, monkeypatch):
    """Aus einer XLSX werden mehrere Reihen (Spalten) korrekt gelesen."""
    monkeypatch.chdir(tmp_path)
    _place(tmp_path, "ifo", ["ifo_klima", "ifo_lage", "ifo_erwartung"])

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ifo", IFO_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT indicator_id, time_period, value, freq
        FROM mart_indicators
        ORDER BY indicator_id, time_period
        """).fetchall()
    con.close()

    assert rows == [
        ("ifo_erwartung", date(2026, 5, 1), 90.9, "M"),
        ("ifo_erwartung", date(2026, 6, 1), 91.2, "M"),
        ("ifo_erwartung", date(2026, 7, 1), 90.6, "M"),
        ("ifo_klima", date(2026, 5, 1), 88.5, "M"),
        ("ifo_klima", date(2026, 6, 1), 89.0, "M"),
        ("ifo_klima", date(2026, 7, 1), 88.1, "M"),
        ("ifo_lage", date(2026, 5, 1), 86.2, "M"),
        ("ifo_lage", date(2026, 6, 1), 86.9, "M"),
        ("ifo_lage", date(2026, 7, 1), 85.7, "M"),
    ]


def test_zew_build(tmp_path, monkeypatch):
    """ZEW-XLSX landet als monatliche Saldo-Reihe im Mart."""
    monkeypatch.chdir(tmp_path)
    _place(tmp_path, "zew", ["zew_erwartungen"])

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("zew", ZEW_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT time_period, value, source, unit
        FROM mart_indicators WHERE indicator_id = 'zew_erwartungen'
        ORDER BY time_period
        """).fetchall()
    con.close()

    assert rows == [
        (date(2026, 5, 1), 12.5, "zew", "Saldo"),
        (date(2026, 6, 1), 14.2, "zew", "Saldo"),
    ]


def test_zew_find_xlsx_link_resolves_relative():
    """Der Scraper findet den ersten XLSX-Link und loest ihn absolut auf."""
    html = '<a href="/fileadmin/xlsx/zew-erwartungen.xlsx">Download</a>'
    link = zew.find_xlsx_link(html, "https://www.zew.de/das-zew/aktuelles/x")
    assert link == "https://www.zew.de/fileadmin/xlsx/zew-erwartungen.xlsx"


def test_ifo_previous_month_wraps_year():
    """Der Monats-Rueckfall springt ueber den Jahreswechsel korrekt."""
    assert ifo._previous_month(2026, 1) == (2025, 12)
    assert ifo._previous_month(2026, 7) == (2026, 6)


def _serve_ifo(monkeypatch, statuses: dict[str, int], body: bytes) -> list[str]:
    """Replace the network call below ``http_get`` with canned ifo responses.

    :param monkeypatch: pytest monkeypatch (HTTP request and retry pauses).
    :param statuses: HTTP status per ``YYYYMM``; other months answer 200.
    :param body: Response body.
    :return: List that collects the requested ``YYYYMM`` values.
    """
    requested = []

    def fake_request(method, url, **kwargs):
        """Build a real response object so that errors are raised as in production.

        :param method: HTTP method.
        :param url: Requested URL, ending in ``<YYYYMM>.xlsx``.
        :param kwargs: Remaining request arguments (unused).
        :return: Stand-in response.
        """
        month = url.removesuffix(".xlsx")[-6:]
        requested.append(month)
        response = requests.Response()
        response.url = url
        response.status_code = statuses.get(month, 200)
        response._content = body
        return response

    monkeypatch.setattr(_common.requests, "request", fake_request)
    monkeypatch.setattr(_common.time, "sleep", lambda seconds: None)
    return requested


def test_ifo_falls_back_to_previous_month_on_404(tmp_path, monkeypatch):
    """A 404 for the current month selects the previous month's workbook."""
    workbook = (FIXTURES / "ifo" / "ifo_klima" / "2026-07-26.xlsx").read_bytes()
    monkeypatch.chdir(tmp_path)
    requested = _serve_ifo(monkeypatch, {"202612": 404}, workbook)

    written = ifo.extract(IFO_YML, asof=date(2026, 12, 27))

    assert requested == ["202612", "202611"]
    assert len(written) == 3
    assert all(path.read_bytes() == workbook for path in written)


@pytest.mark.parametrize("status", [403, 503])
def test_ifo_other_http_errors_do_not_fall_back(tmp_path, monkeypatch, status):
    """403 and a persistent 503 fail the run instead of storing an older file."""
    monkeypatch.chdir(tmp_path)
    requested = _serve_ifo(monkeypatch, {"202612": status}, b"")

    with pytest.raises(requests.HTTPError, match=str(status)):
        ifo.extract(IFO_YML, asof=date(2026, 12, 27))

    assert set(requested) == {"202612"}
    assert not (tmp_path / "data").exists()


def test_ifo_rejects_a_response_that_is_not_xlsx(tmp_path, monkeypatch):
    """An HTML page served with status 200 is not stored as a workbook."""
    monkeypatch.chdir(tmp_path)
    _serve_ifo(monkeypatch, {}, b"<html><title>Client Challenge</title></html>")

    with pytest.raises(ValueError, match="XLSX"):
        ifo.extract(IFO_YML, asof=date(2026, 12, 27))

    assert not (tmp_path / "data").exists()
