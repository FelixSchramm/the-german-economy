"""Tests fuer die Destatis-Anbindung (Build + Transform, offline).

Geprueft wird der deterministische Transform: ffcsv einlesen (Semikolon,
deutsches Dezimalkomma) und Perioden normalisieren — ISO (2026-01) wie auch
deutsche Labels ("Januar 2026", "1. Vierteljahr 2026", "2026"). Der Extract-
Schritt (Auth/Netzzugriff) ist ausgeklammert.

Hinweis: Die realen ffcsv-Spaltennamen und Zeitdarstellungen je Tabelle sind
ohne Live-Zugriff nicht gesichert; die Fixtures modellieren die dokumentierte
Struktur. Siehe pipeline/config/destatis.yml.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb

from pipeline import build as build_module

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _config(indicator_id: str, table: str) -> dict:
    """Baut eine Minimal-Destatis-Konfiguration fuer eine Reihe.

    :param indicator_id: Reihen-Schluessel.
    :param table: GENESIS-Tabellen-ID.
    :return: Konfigurations-Dictionary.
    """
    return {
        "base_url": "https://example.invalid/",
        "series": [
            {
                "indicator_id": indicator_id,
                "table": table,
                "time_column": "Zeit",
                "value_column": "value",
                "indicator_name": "Verbraucherpreisindex (Deutschland)",
                "geo": "DE",
                "unit": "Index 2020=100",
                "adjustment": "nsa",
                "update_rhythm": "monthly",
                "description": "VPI, Monatswerte",
            }
        ],
    }


def _build(tmp_path: Path, monkeypatch, indicator_id: str) -> Path:
    """Legt das Fixture ab und baut das Warehouse fuer eine Reihe.

    :param tmp_path: Arbeitsverzeichnis.
    :param monkeypatch: pytest-Monkeypatch (chdir).
    :param indicator_id: Reihen-Schluessel (auch Fixture-Ordner).
    :return: Pfad zur gebauten DuckDB-Datei.
    """
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw" / "destatis" / indicator_id
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "destatis" / indicator_id / "2026-07-26.csv", raw_dir)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build(
        "destatis", _config(indicator_id, "61111-0001"), db_path, asof=date(2026, 7, 26)
    )
    return db_path


def test_iso_periods_and_german_decimal(tmp_path, monkeypatch):
    """ISO-Monatsperioden und Dezimalkomma landen korrekt im Mart."""
    db_path = _build(tmp_path, monkeypatch, "vpi_index_de")
    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT time_period, value, freq, source
        FROM mart_indicators WHERE indicator_id = 'vpi_index_de'
        ORDER BY time_period
        """).fetchall()
    con.close()
    assert rows == [
        (date(2026, 1, 1), 115.2, "M", "destatis"),
        (date(2026, 2, 1), 115.6, "M", "destatis"),
        (date(2026, 3, 1), 116.0, "M", "destatis"),
    ]


def test_german_period_labels(tmp_path, monkeypatch):
    """Deutsche Perioden-Labels werden auf Periodenbeginn + Frequenz gemappt."""
    db_path = _build(tmp_path, monkeypatch, "vpi_de_labels")
    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT time_period, freq
        FROM mart_indicators WHERE indicator_id = 'vpi_de_labels'
        ORDER BY time_period
        """).fetchall()
    con.close()
    assert rows == [
        (date(2025, 1, 1), "A"),  # "2025"
        (date(2026, 1, 1), "M"),  # "Januar 2026"
        (date(2026, 4, 1), "Q"),  # "2. Vierteljahr 2026"
    ]
