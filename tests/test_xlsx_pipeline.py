"""Tests fuer die XLSX-Anbindungen (ifo, ZEW) — Build + Transform, offline.

Geprueft wird der deterministische Teil: XLSX je Reihe (Wertspalte) einlesen,
Datumszellen auf Monatsperioden bringen, ins Ziel-Schema mappen. Dazu die reine
Extract-Logik ohne Netz: ZEW-Link-Scraping und ifo-Monats-Rueckfall.

Die Fixtures modellieren ein einfaches Layout (Header Zeile 1, Zeit in A, Werte
ab B). Das ifo-Layout ist ohne die Originaldatei nicht gesichert; das gepruefte
ZEW-Layout bildet ``_place_zew_layout`` mit erfundenen Werten nach.
Siehe pipeline/config/ifo.yml und pipeline/config/zew.yml.
"""

from __future__ import annotations

import shutil
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import duckdb
import pytest
import requests
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from pipeline import build as build_module
from pipeline.extract import _common, ifo, zew

FIXTURES = Path(__file__).resolve().parent / "fixtures"
IFO_YML = Path(__file__).resolve().parent.parent / "pipeline" / "config" / "ifo.yml"
ZEW_YML = IFO_YML.with_name("zew.yml")
ZEW_PAGE_URL = "https://www.zew.de/en/publications/zew-financial-market-survey"
ZEW_LINK = '<a href="https://ftp.zew.de/pub/zew-docs/div/konjunktur.xlsx?v=1">Series</a>'
ZEW_OTHER_LINK = '<a href="/fileadmin/other.xlsx">Other</a>'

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
    """Der Scraper loest den Link absolut auf und behaelt den Query-String."""
    html = '<a href="/fileadmin/xlsx/konjunktur.xlsx?v=1">Download</a>'
    link = zew.find_xlsx_link(html, "https://www.zew.de/das-zew/x", "konjunktur.xlsx")
    assert link == "https://www.zew.de/fileadmin/xlsx/konjunktur.xlsx?v=1"


def _serve_zew(monkeypatch, html: str, body: bytes) -> list[str]:
    """Replace the network call below ``http_get`` with a topic page and a file.

    :param monkeypatch: pytest monkeypatch (HTTP request and retry pauses).
    :param html: Topic page, served on the first request.
    :param body: Response body of every later request.
    :return: List that collects the requested URLs.
    """
    requested = []

    def fake_request(method, url, **kwargs):
        """Build a real response; the topic page answers from its redirect target.

        :param method: HTTP method.
        :param url: Requested URL.
        :param kwargs: Remaining request arguments (unused).
        :return: Stand-in response.
        """
        requested.append(url)
        is_page = len(requested) == 1
        response = requests.Response()
        response.status_code = 200
        response.url = ZEW_PAGE_URL if is_page else url
        response._content = html.encode() if is_page else body
        return response

    monkeypatch.setattr(_common.requests, "request", fake_request)
    monkeypatch.setattr(_common.time, "sleep", lambda seconds: None)
    return requested


def test_zew_extract_selects_the_intended_workbook(tmp_path, monkeypatch):
    """Another workbook or data-href is skipped; a repeated link is not ambiguous."""
    workbook = (FIXTURES / "zew" / "zew_erwartungen" / "2026-07-26.xlsx").read_bytes()
    monkeypatch.chdir(tmp_path)
    data_href = '<a data-href="../div/konjunktur.xlsx?v=0" href="/fileadmin/other.xlsx">Old</a>'
    link = '<a href="../div/konjunktur.xlsx?v=1">Series</a>'
    requested = _serve_zew(monkeypatch, ZEW_OTHER_LINK + data_href + link + link, workbook)

    written = zew.extract(ZEW_YML, asof=date(2026, 12, 27))

    # The relative link resolves against the redirect target, not the configured URL.
    assert requested == [
        "https://www.zew.de/WS99-1",
        "https://www.zew.de/en/div/konjunktur.xlsx?v=1",
    ]
    assert len(written) == 2
    assert all(path.read_bytes() == workbook for path in written)


@pytest.mark.parametrize(
    "html",
    [
        ZEW_OTHER_LINK,
        '<a href="/fileadmin/not_konjunktur.xlsx">Other</a>',
        ZEW_LINK + ZEW_LINK.replace("?v=1", "?v=2"),
    ],
    ids=["missing", "prefix-collision", "ambiguous"],
)
def test_zew_missing_or_ambiguous_link_fails(tmp_path, monkeypatch, html):
    """Without exactly one matching link nothing is downloaded or stored."""
    monkeypatch.chdir(tmp_path)
    requested = _serve_zew(monkeypatch, html, b"")

    with pytest.raises(ValueError, match="konjunktur.xlsx"):
        zew.extract(ZEW_YML, asof=date(2026, 12, 27))

    assert len(requested) == 1
    assert not (tmp_path / "data").exists()


def test_zew_rejects_a_response_that_is_not_xlsx(tmp_path, monkeypatch):
    """An HTML page served with status 200 is not stored as a workbook."""
    monkeypatch.chdir(tmp_path)
    _serve_zew(monkeypatch, ZEW_LINK, b"<html><title>Client Challenge</title></html>")

    with pytest.raises(ValueError, match="Keine XLSX-Datei"):
        zew.extract(ZEW_YML, asof=date(2026, 12, 27))

    assert not (tmp_path / "data").exists()


def _place_zew_layout(tmp_path: Path, header_b: str | None = None) -> None:
    """Store a workbook with the layout of ``konjunktur.xlsx`` and invented values.

    :param tmp_path: Working directory.
    :param header_b: Replacement for the header of column B.
    """
    workbook = Workbook()
    data = workbook.active
    data.title = "data"
    data.append(
        [
            "Date",
            header_b or "ZEW Indicator of Economic Sentiment Germany, balances",
            "Economic Situation Germany, balances",
        ]
    )
    data.append([datetime(2026, 5, 12), 10, -50.5])
    data.append([datetime(2026, 6, 16), 11.5, -49])
    data.append(["Mean:", 10.75, -49.75])
    chart = BarChart()
    chart.add_data(Reference(data, min_col=2, min_row=2, max_row=3))
    workbook.create_chartsheet("shortterm").add_chart(chart)
    workbook.active = 1
    buffer = BytesIO()
    workbook.save(buffer)

    for indicator_id in ("zew_erwartungen", "zew_lage"):
        raw_dir = tmp_path / "data" / "raw" / "zew" / indicator_id
        raw_dir.mkdir(parents=True)
        (raw_dir / "2026-07-26.xlsx").write_bytes(buffer.getvalue())


def test_zew_real_config_reads_the_data_sheet(tmp_path, monkeypatch):
    """The shipped config reads the data sheet behind an active chart without ``Mean:``."""
    monkeypatch.chdir(tmp_path)
    _place_zew_layout(tmp_path)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("zew", zew.load_config(ZEW_YML), db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT indicator_id, time_period, value
        FROM mart_indicators
        ORDER BY indicator_id, time_period
        """).fetchall()
    con.close()

    assert rows == [
        ("zew_erwartungen", date(2026, 5, 1), 10.0),
        ("zew_erwartungen", date(2026, 6, 1), 11.5),
        ("zew_lage", date(2026, 5, 1), -50.5),
        ("zew_lage", date(2026, 6, 1), -49.0),
    ]


def test_zew_moved_column_fails_the_build(tmp_path, monkeypatch):
    """A column with another header is not loaded as the expected series."""
    monkeypatch.chdir(tmp_path)
    _place_zew_layout(tmp_path, header_b="ZEW Indicator of Economic Sentiment Euro Area")

    with pytest.raises(ValueError, match="Spalte B"):
        build_module.build(
            "zew", zew.load_config(ZEW_YML), tmp_path / "warehouse.duckdb", asof=date(2026, 7, 26)
        )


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
