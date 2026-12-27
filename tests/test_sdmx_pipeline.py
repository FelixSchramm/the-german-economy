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
from types import SimpleNamespace

import duckdb

from pipeline import build as build_module
from pipeline.extract import _sdmx, bundesbank

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EZB_CONFIG_PATH = Path(__file__).resolve().parents[1] / "pipeline" / "config" / "ezb.yml"
BBK_CONFIG_PATH = EZB_CONFIG_PATH.with_name("bundesbank.yml")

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


def test_bundesbank_extract_requests_sdmx_csv(tmp_path, monkeypatch):
    """The real config asks for SDMX-CSV; plain ``csv`` has no TIME_PERIOD/OBS_VALUE."""
    requests_made = {}

    def fake_get(url, params=None):
        """Record the request instead of calling the source.

        :param url: Requested URL.
        :param params: Query parameters.
        :return: Object with an empty ``text`` body.
        """
        requests_made[url.split("/data/")[1]] = params
        return SimpleNamespace(text="")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(_sdmx, "http_get", fake_get)
    bundesbank.extract(BBK_CONFIG_PATH, asof=date(2026, 7, 26))

    assert all(params == {"format": "sdmx_csv"} for params in requests_made.values())
    assert "BBSIS/D.I.UMR.RD.EUR.A.B.A.A.R.A.A._Z._Z.A" in requests_made
    assert "BBFBOPV/M.N.DE.W1.S1.S1.T.B.CA._Z._Z._Z.EUR._T._X.N.ALL" in requests_made


def test_bundesbank_rate_and_balance_of_payments_reach_mart(tmp_path, monkeypatch):
    """Semicolon SDMX-CSV with BOM and ``.`` for missing days loads into the mart."""
    ids = ["umlaufsrendite_bbk", "leistungsbilanz_bbk"]
    config = _sdmx.load_config(BBK_CONFIG_PATH)
    config["series"] = [entry for entry in config["series"] if entry["indicator_id"] in ids]

    monkeypatch.chdir(tmp_path)
    for indicator_id in ids:
        _place_fixture(tmp_path, "bundesbank", indicator_id)

    db_path = tmp_path / "warehouse.duckdb"
    build_module.build("bundesbank", config, db_path, asof=date(2026, 7, 26))

    con = duckdb.connect(str(db_path))
    rows = con.execute("""
        SELECT indicator_id, freq, unit, time_period, value
        FROM mart_indicators
        ORDER BY indicator_id, time_period
        """).fetchall()
    con.close()

    assert rows == [
        ("leistungsbilanz_bbk", "M", "Mio. EUR", date(2026, 5, 1), 12345.678),
        ("leistungsbilanz_bbk", "M", "Mio. EUR", date(2026, 6, 1), -250.5),
        ("umlaufsrendite_bbk", "D", "%", date(2026, 7, 24), 2.51),
        ("umlaufsrendite_bbk", "D", "%", date(2026, 7, 26), 2.54),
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
