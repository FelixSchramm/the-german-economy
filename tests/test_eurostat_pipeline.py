"""Tests fuer die Eurostat-Anbindung (Build + Transform, offline).

Der Extract-Schritt (Netzzugriff) wird hier nicht getestet; stattdessen wird der
Build gegen ein committetes JSON-stat-Fixture gefahren und das Ergebnis im Mart
geprueft. So ist die kniffligste Schicht (JSON-stat entpacken + Ziel-Schema) auch
ohne Netz reproduzierbar abgesichert.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest

from pipeline import build as build_module

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"

CONFIG = {
    "base_url": "https://example.invalid/",
    "series": [
        {
            "indicator_id": "hicp_manr_de",
            "dataset_code": "prc_hicp_manr",
            "indicator_name": "HVPI, Jahresrate (Deutschland)",
            "geo": "DE",
            "unit": "%",
            "adjustment": "nsa",
            "update_rhythm": "monthly",
            "description": "HVPI, Veraenderung zum Vorjahresmonat",
            "params": {"coicop": "CP00", "unit": "RCH_A"},
        }
    ],
}


@pytest.fixture()
def built_warehouse(tmp_path, monkeypatch):
    """Baut ein Warehouse in einem temporaeren Verzeichnis aus dem Fixture.

    :param tmp_path: pytest-Temporaerverzeichnis.
    :param monkeypatch: pytest-Monkeypatch (Wechsel des Arbeitsverzeichnisses).
    :return: Pfad zur gebauten DuckDB-Datei.
    """
    # build.py sucht Rohdateien relativ zum Arbeitsverzeichnis (data/raw/...).
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw" / "eurostat" / "hicp_manr_de"
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "eurostat" / "hicp_manr_de" / "2026-07-26.json", raw_dir)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("eurostat", CONFIG, db_path, asof=date(2026, 7, 26))
    return db_path


def test_mart_has_expected_rows(built_warehouse):
    """Der Mart enthaelt genau die vier belegten Beobachtungen des Fixtures."""
    con = duckdb.connect(str(built_warehouse))
    rows = con.execute("""
        SELECT time_period, value, freq, source, unit
        FROM mart_indicators
        WHERE indicator_id = 'hicp_manr_de'
        ORDER BY time_period
        """).fetchall()
    con.close()

    # Index 2 (2025-12) fehlt im value-Objekt -> darf nicht auftauchen.
    assert rows == [
        (date(2025, 10, 1), 2.1, "M", "eurostat", "%"),
        (date(2025, 11, 1), 2.4, "M", "eurostat", "%"),
        (date(2026, 1, 1), 2.8, "M", "eurostat", "%"),
        (date(2026, 2, 1), 2.6, "M", "eurostat", "%"),
    ]


def test_build_is_idempotent(built_warehouse):
    """Ein zweiter Build erzeugt dieselbe Zeilenzahl (idempotent)."""
    build_module.build("eurostat", CONFIG, built_warehouse, asof=date(2026, 7, 26))
    con = duckdb.connect(str(built_warehouse))
    count = con.execute("SELECT count(*) FROM mart_indicators").fetchone()[0]
    con.close()
    assert count == 4


def test_only_time_varies_guard():
    """Verletzte Invariante (Nicht-Zeit-Dimension mit size>1) bricht ab."""
    raw = {"id": ["geo", "time"], "size": [2, 5]}
    with pytest.raises(ValueError, match="geo"):
        build_module._assert_only_time_varies("dummy", raw)
