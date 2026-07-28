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

from pipeline import build as build_module
from pipeline.extract import ifo, zew

FIXTURES = Path(__file__).resolve().parent / "fixtures"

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
    _place(tmp_path, "ifo", ["ifo_klima", "ifo_lage"])

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ifo", IFO_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT indicator_id, time_period, value, freq
        FROM mart_indicators WHERE indicator_id IN ('ifo_klima', 'ifo_lage')
        ORDER BY indicator_id, time_period
        """).fetchall()
    con.close()

    assert rows == [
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
