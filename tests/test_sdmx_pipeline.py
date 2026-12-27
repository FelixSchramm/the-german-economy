"""Tests fuer die SDMX-Anbindungen (EZB, Bundesbank) — Build + Transform, offline.

Wie beim Eurostat-Test wird der Build gegen committete SDMX-CSV-Fixtures gefahren
(Extract/Netzzugriff ausgeklammert) und das Ergebnis im Mart geprueft. Der Fokus
liegt auf dem gemeinsamen SDMX-Pfad: Perioden-Normalisierung (D/M/Q) und die
quellenuebergreifende Zusammenfuehrung im Mart.
"""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import duckdb

from pipeline import build as build_module
from pipeline.extract import _sdmx

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EZB_CONFIG_PATH = Path(__file__).resolve().parents[1] / "pipeline" / "config" / "ezb.yml"

EZB_CONFIG = {
    "base_url": "https://example.invalid/",
    "format": "csvdata",
    "series": [
        {
            "indicator_id": "ecb_mrr",
            "flow": "FM",
            "key": "D.U2.EUR.4F.KR.MRR_FR.LEV",
            "indicator_name": "EZB-Hauptrefinanzierungssatz",
            "geo": "EA",
            "unit": "%",
            "adjustment": "nsa",
            "update_rhythm": "irregular",
            "description": "Leitzins, Niveau",
        }
    ],
}

BBK_CONFIG = {
    "base_url": "https://example.invalid/",
    "format": "csv",
    "series": [
        {
            "indicator_id": "eur_usd_bbk",
            "flow": "BBEX3",
            "key": "D.USD.EUR.BB.AC.000",
            "indicator_name": "Wechselkurs EUR/USD (Bundesbank)",
            "geo": "DE",
            "unit": "USD je EUR",
            "adjustment": "nsa",
            "update_rhythm": "daily",
            "description": "Referenzkurs US-Dollar je Euro",
        }
    ],
}


def _place_fixture(tmp_path: Path, source: str, indicator_id: str) -> None:
    """Kopiert ein CSV-Fixture an den vom Build erwarteten Roh-Pfad.

    :param tmp_path: Arbeitsverzeichnis (Roh-Wurzel).
    :param source: Quellenkuerzel, z. B. ``ezb``.
    :param indicator_id: Reihen-Schluessel (Ordnername).
    """
    raw_dir = tmp_path / "data" / "raw" / source / indicator_id
    raw_dir.mkdir(parents=True)
    shutil.copy(FIXTURES / source / indicator_id / "2026-07-26.csv", raw_dir)


def test_ezb_mart_normalises_daily_periods(tmp_path, monkeypatch):
    """EZB-CSV landet mit taeglicher Frequenz und DATE-Perioden im Mart."""
    monkeypatch.chdir(tmp_path)
    _place_fixture(tmp_path, "ezb", "ecb_mrr")

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ezb", EZB_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT source, time_period, value, freq, unit
        FROM mart_indicators
        WHERE indicator_id = 'ecb_mrr'
        ORDER BY time_period
        """).fetchall()
    con.close()

    assert rows == [
        ("ecb", date(2026, 6, 12), 2.15, "D", "%"),
        ("ecb", date(2026, 7, 24), 2.40, "D", "%"),
    ]


def test_ezb_mart_keeps_mixed_frequencies(tmp_path, monkeypatch):
    """Daily, monthly and quarterly ECB periods keep their own freq and start date.

    The daily and monthly entries come from the real ``ezb.yml``, so the M3 entry is
    exercised too. No quarterly series is configured yet, hence the synthetic one.
    """
    config = _sdmx.load_config(EZB_CONFIG_PATH)
    by_id = {entry["indicator_id"]: entry for entry in config["series"]}
    quarterly = {**by_id["ecb_mrr"], "indicator_id": "quarterly_probe"}
    config["series"] = [by_id["ecb_mrr"], by_id["ecb_m3_yoy"], quarterly]

    monkeypatch.chdir(tmp_path)
    _place_fixture(tmp_path, "ezb", "ecb_mrr")
    _place_fixture(tmp_path, "ezb", "ecb_m3_yoy")
    quarterly_dir = tmp_path / "data" / "raw" / "ezb" / "quarterly_probe"
    quarterly_dir.mkdir()
    (quarterly_dir / "2026-07-26.csv").write_text(
        "TIME_PERIOD,OBS_VALUE\n2026-Q2,1.5\n", encoding="utf-8"
    )

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ezb", config, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT indicator_id, freq, time_period, value
        FROM mart_indicators
        ORDER BY indicator_id, time_period
        """).fetchall()
    con.close()

    assert rows == [
        ("ecb_m3_yoy", "M", date(2026, 5, 1), 3.1),
        ("ecb_m3_yoy", "M", date(2026, 6, 1), 3.4),
        ("ecb_mrr", "D", date(2026, 6, 12), 2.15),
        ("ecb_mrr", "D", date(2026, 7, 24), 2.40),
        ("quarterly_probe", "Q", date(2026, 4, 1), 1.5),
    ]


def test_bundesbank_skips_empty_obs_value(tmp_path, monkeypatch):
    """Leere OBS_VALUE-Zeilen (fehlende Werte) tauchen nicht im Mart auf."""
    monkeypatch.chdir(tmp_path)
    _place_fixture(tmp_path, "bundesbank", "eur_usd_bbk")

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("bundesbank", BBK_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT time_period, value
        FROM mart_indicators
        WHERE indicator_id = 'eur_usd_bbk'
        ORDER BY time_period
        """).fetchall()
    con.close()

    # 2026-07-26 hat leeren OBS_VALUE -> ausgelassen.
    assert rows == [
        (date(2026, 7, 24), 1.0845),
        (date(2026, 7, 25), 1.0902),
    ]


def test_two_sources_accumulate_in_mart(tmp_path, monkeypatch):
    """Zwei nacheinander gebaute Quellen liegen gemeinsam im Mart (inkrementell)."""
    monkeypatch.chdir(tmp_path)
    _place_fixture(tmp_path, "ezb", "ecb_mrr")
    _place_fixture(tmp_path, "bundesbank", "eur_usd_bbk")

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("ezb", EZB_CONFIG, db_path, asof=date(2026, 7, 26))
    build_module.build("bundesbank", BBK_CONFIG, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    sources = con.execute("SELECT DISTINCT source FROM mart_indicators ORDER BY source").fetchall()
    con.close()

    # Nach dem zweiten Lauf muss die EZB-Quelle erhalten geblieben sein.
    assert sources == [("bundesbank",), ("ecb",)]
