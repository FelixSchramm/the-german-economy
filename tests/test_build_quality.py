"""Tests fuer Qualitaetspruefungen und Parquet-Export im Build.

Der Extract-Schritt ist ausgeklammert; geprueft werden die build-internen
Absicherungen (ADR-0002) und der Marts-Export.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb
import pytest

from pipeline import build as build_module

FIXTURES = Path(__file__).resolve().parent / "fixtures"

CONFIG = {
    "base_url": "https://example.invalid/",
    "series": [
        {
            "indicator_id": "hicp_manr_de",
            "dataset_code": "prc_hicp_manr",
            "indicator_name": "HVPI, Jahresrate",
            "geo": "DE",
            "unit": "%",
            "adjustment": "nsa",
            "update_rhythm": "monthly",
            "description": "HVPI",
            "params": {"coicop": "CP00"},
        }
    ],
}


def _built(tmp_path, monkeypatch) -> Path:
    """Baut ein gueltiges Warehouse aus dem Eurostat-Fixture.

    :param tmp_path: Arbeitsverzeichnis.
    :param monkeypatch: pytest-Monkeypatch (chdir).
    :return: Pfad zur DuckDB-Datei.
    """
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw" / "eurostat" / "hicp_manr_de"
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "eurostat" / "hicp_manr_de" / "2026-07-26.json", raw_dir)
    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("eurostat", CONFIG, db_path, asof=date(2026, 7, 26))
    return db_path


def test_parquet_export_written(tmp_path, monkeypatch):
    """Der Build schreibt die Marts als Parquet nach data/marts."""
    _built(tmp_path, monkeypatch)
    marts = tmp_path / "data" / "marts"
    assert (marts / "mart_indicators.parquet").exists()
    assert (marts / "dim_indicator.parquet").exists()


def test_quality_check_detects_duplicate(tmp_path, monkeypatch):
    """Doppelte (indicator_id, time_period) loesen einen QualityCheckError aus."""
    db_path = _built(tmp_path, monkeypatch)
    con = duckdb.connect(str(db_path))
    # Ein Duplikat kuenstlich einschleusen und die Pruefung direkt aufrufen.
    con.execute(
        "INSERT INTO mart_indicators "
        "SELECT * FROM mart_indicators WHERE indicator_id = 'hicp_manr_de' LIMIT 1"
    )
    with pytest.raises(build_module.QualityCheckError, match="doppelte"):
        build_module.run_quality_checks(con)
    con.close()


def test_quality_check_detects_bad_freq(tmp_path, monkeypatch):
    """Eine ungueltige Frequenz loest einen QualityCheckError aus."""
    db_path = _built(tmp_path, monkeypatch)
    con = duckdb.connect(str(db_path))
    con.execute("UPDATE mart_indicators SET freq = 'X' WHERE true")
    with pytest.raises(build_module.QualityCheckError, match="freq"):
        build_module.run_quality_checks(con)
    con.close()
