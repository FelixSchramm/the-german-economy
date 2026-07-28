"""Tests fuer die BA-Anbindung (Build + Transform, offline).

Geprueft wird der deterministische Transform: JSON-Beobachtungsarray entfalten
(``records_path`` / ``time_key`` / ``value_key``), Perioden normalisieren, fehlende
Werte auslassen. Der Extract-Schritt (Key-Auth/Netzzugriff) ist ausgeklammert.

Hinweis: Endpunkt-URLs, Auth-Header und JSON-Struktur der jungen BA-API sind
ohne Live-Zugriff nicht gesichert; das Fixture modelliert eine plausible
Struktur. Siehe pipeline/config/ba.yml.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb

from pipeline import build as build_module

FIXTURES = Path(__file__).resolve().parent / "fixtures"

CONFIG = {
    "api_key_header": "X-API-Key",
    "series": [
        {
            "indicator_id": "alo_quote_de",
            "url": "https://example.invalid/alo",
            "records_path": "$.data",
            "time_key": "monat",
            "value_key": "quote",
            "indicator_name": "Arbeitslosenquote (Bund, BA)",
            "geo": "DE",
            "unit": "%",
            "adjustment": "nsa",
            "update_rhythm": "monthly",
            "description": "Arbeitslosenquote, Bund",
        }
    ],
}


def test_ba_unnests_json_and_skips_null(tmp_path, monkeypatch):
    """Das JSON-Array wird entfaltet; der Null-Wert faellt heraus."""
    monkeypatch.chdir(tmp_path)
    raw_dir = tmp_path / "data" / "raw" / "ba" / "alo_quote_de"
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / "ba" / "alo_quote_de" / "2026-07-26.json", raw_dir)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ba", CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT time_period, value, freq, source, unit
        FROM mart_indicators WHERE indicator_id = 'alo_quote_de'
        ORDER BY time_period
        """).fetchall()
    con.close()

    # 2026-07 hat quote=null -> ausgelassen.
    assert rows == [
        (date(2026, 5, 1), 6.1, "M", "ba", "%"),
        (date(2026, 6, 1), 6.3, "M", "ba", "%"),
    ]
