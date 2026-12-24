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


def _staged(tmp_path, monkeypatch, rows) -> duckdb.DuckDBPyConnection:
    """Build a valid warehouse and replace ``stg_all`` with exactly ``rows``.

    :param tmp_path: Working directory.
    :param monkeypatch: pytest monkeypatch (chdir).
    :param rows: ``(indicator_id, freq, time_period, value, asof)`` tuples.
    :return: Open connection with the real ``dim_indicator``.
    """
    con = duckdb.connect(str(_built(tmp_path, monkeypatch)))
    con.execute("DROP VIEW stg_all")
    con.execute(
        "CREATE TABLE stg_all "
        '(indicator_id TEXT, freq TEXT, time_period DATE, value DOUBLE, "asof" DATE)'
    )
    con.executemany("INSERT INTO stg_all VALUES (?, ?, ?, ?, ?)", rows)
    return con


def _row(value, asof="2026-07-26", freq="M", indicator_id="hicp_manr_de") -> tuple:
    """Return one staging row for January 2026.

    :param value: Observation value.
    :param asof: Vintage date.
    :param freq: Frequency code.
    :param indicator_id: Series key.
    :return: Row tuple matching ``stg_all``.
    """
    return (indicator_id, freq, "2026-01-01", value, asof)


@pytest.mark.parametrize("indicator_id", ["unknown_ind", None])
def test_staging_check_rejects_unknown_key(tmp_path, monkeypatch, indicator_id):
    """A key without ``dim_indicator`` entry is reported, not dropped by the join."""
    con = _staged(tmp_path, monkeypatch, [_row(1.0, indicator_id=indicator_id)])
    with pytest.raises(
        build_module.QualityCheckError, match=f"unknown indicator_id.*: {indicator_id}"
    ):
        build_module.check_staging(con)
    con.close()


@pytest.mark.parametrize(
    "rows",
    [
        [_row(2.1), _row(2.5)],
        [_row(2.1), _row(None)],
        [_row(2.1), _row(2.1, freq="Q")],
    ],
    ids=["value", "null-value", "freq"],
)
def test_staging_check_rejects_same_vintage_conflict(tmp_path, monkeypatch, rows):
    """Disagreeing rows of one vintage fail instead of being collapsed arbitrarily."""
    con = _staged(tmp_path, monkeypatch, rows)
    with pytest.raises(build_module.QualityCheckError, match="1 same-vintage conflict.*hicp"):
        build_module.check_staging(con)
    con.close()


@pytest.mark.parametrize(
    "rows",
    [
        [_row(2.1, asof="2026-07-01"), _row(2.2)],
        [_row(2.2), _row(2.2)],
    ],
    ids=["revision", "identical-duplicate"],
)
def test_staging_check_accepts_revision(tmp_path, monkeypatch, rows):
    """Revisions and identical duplicates pass and yield the latest single mart row."""
    con = _staged(tmp_path, monkeypatch, rows)
    build_module.check_staging(con)
    build_module._run_sql_file(con, build_module.SQL_MARTS / "mart_indicators.sql")
    mart = con.execute('SELECT value, cast("asof" AS TEXT) FROM mart_indicators').fetchall()
    assert mart == [(2.2, "2026-07-26")]
    con.close()


@pytest.mark.parametrize(
    ("indicator_id", "message"),
    [("unknown_ind", "unknown_ind"), ("hicp_manr_de", "same-vintage conflict")],
)
def test_build_fails_before_export(tmp_path, monkeypatch, indicator_id, message):
    """``build`` runs the staging check before the mart is rebuilt or exported."""
    db_path = _built(tmp_path, monkeypatch)
    con = duckdb.connect(str(db_path))
    # A second stg_ table survives the rebuild and feeds stg_all. The fixture already
    # holds 2026-01 for hicp_manr_de, so a different value of that vintage conflicts.
    con.execute(
        "CREATE TABLE stg_extra AS SELECT ? AS indicator_id, 'M' AS freq, "
        "DATE '2026-01-01' AS time_period, 1.0 AS value, DATE '2026-07-26' AS \"asof\"",
        [indicator_id],
    )
    mart_before = con.execute("SELECT * FROM mart_indicators ORDER BY ALL").fetchall()
    con.close()

    export_dir = tmp_path / "export"
    with pytest.raises(build_module.QualityCheckError, match=message):
        build_module.build(
            "eurostat", CONFIG, db_path, asof=date(2026, 7, 26), export_dir=export_dir
        )

    assert not export_dir.exists()
    con = duckdb.connect(str(db_path))
    assert con.execute("SELECT * FROM mart_indicators ORDER BY ALL").fetchall() == mart_before
    con.close()
