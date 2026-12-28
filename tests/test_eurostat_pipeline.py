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
from types import SimpleNamespace

import duckdb
import pytest
import yaml

from pipeline import build as build_module
from pipeline.extract import eurostat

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


def test_gdp_vol_de_metadata_matches_unit():
    """The GDP labels describe the unit that is actually requested from Eurostat.

    ``CLV_PCH_PRE`` is a percentage change on the previous period, so no label may
    claim an index.
    """
    config_path = REPO_ROOT / "pipeline" / "config" / "eurostat.yml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    entry = next(s for s in config["series"] if s["indicator_id"] == "gdp_vol_de")

    assert entry["params"]["unit"] == "CLV_PCH_PRE"
    assert entry["unit"] == "%"
    for label in (entry["indicator_name"], entry["description"]):
        assert "prozentuale Veraenderung zum Vorquartal" in label
        assert "index" not in label.lower()


def test_extract_requests_keys_eurostat_serves(tmp_path, monkeypatch):
    """The shipped config requests the HICP and production keys that return data.

    A live run showed that ``prc_hicp_manr`` ends at 2025-12 (replaced by
    ``prc_hicp_minr``) and that ``indic_bt=PROD`` matches nothing.

    :param tmp_path: pytest temporary directory.
    :param monkeypatch: pytest monkeypatch (working directory and HTTP call).
    """
    requested = {}

    def fake_get(url, params):
        """Record the request instead of calling the source.

        :param url: Requested URL; its last segment is the dataset code.
        :param params: Requested query parameters.
        :return: Stand-in response with an empty body.
        """
        requested[url.rsplit("/", 1)[1]] = params
        return SimpleNamespace(text="{}")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(eurostat, "http_get", fake_get)
    eurostat.extract(REPO_ROOT / "pipeline" / "config" / "eurostat.yml")

    assert requested["prc_hicp_minr"] == {
        "format": "JSON",
        "lang": "EN",
        "geo": "DE",
        "coicop18": "TOTAL",
        "unit": "RCH_A",
    }
    assert requested["sts_inpr_m"]["indic_bt"] == "PRD"
