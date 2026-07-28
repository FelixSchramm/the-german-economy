"""Test der Freshness-/Health-Berechnung (deploy/health.py, ohne FastAPI).

Baut ein kleines Warehouse aus dem Eurostat-Fixture und prueft, dass
``compute_health`` data_version, Zeilenzahl und den letzten Stand je Quelle
korrekt liefert.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb

from deploy.health import compute_health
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


def test_compute_health_reports_freshness(tmp_path, monkeypatch):
    """compute_health liefert data_version, Zeilenzahl und Stand je Quelle."""
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw" / "eurostat" / "hicp_manr_de"
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "eurostat" / "hicp_manr_de" / "2026-07-26.json", raw_dir)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("eurostat", CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path), read_only=True)
    health = compute_health(con)
    con.close()

    assert health["status"] == "ok"
    assert health["data_version"] == "2026-07-26"
    assert health["rows"] == 4
    assert health["sources"]["eurostat"] == {"last_asof": "2026-07-26", "rows": 4}
