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


def _rows(db_path, table) -> list[tuple]:
    """Return all rows of a warehouse table in a stable order.

    :param db_path: DuckDB file.
    :param table: Table name.
    :return: Sorted rows.
    """
    con = duckdb.connect(str(db_path))
    rows = con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()
    con.close()
    return rows


@pytest.mark.parametrize(
    ("indicator_id", "freq", "time_period", "message"),
    [
        ("unknown_ind", "M", "2026-01-01", "unknown_ind"),
        ("hicp_manr_de", "M", "2026-01-01", "same-vintage conflict"),
        ("hicp_manr_de", "X", "1900-01-01", "freq"),
    ],
    ids=["unknown-key", "conflict", "mart-check"],
)
def test_build_fails_before_export(tmp_path, monkeypatch, indicator_id, freq, time_period, message):
    """A failed staging or mart check exports nothing and keeps the warehouse tables."""
    db_path = _built(tmp_path, monkeypatch)
    con = duckdb.connect(str(db_path))
    # A second stg_ table survives the rebuild and feeds stg_all. The fixture already
    # holds 2026-01 for hicp_manr_de, so a different value of that vintage conflicts.
    con.execute(
        "CREATE TABLE stg_extra AS SELECT ? AS indicator_id, ? AS freq, "
        "CAST(? AS DATE) AS time_period, 1.0 AS value, DATE '2026-07-26' AS \"asof\"",
        [indicator_id, freq, time_period],
    )
    con.close()
    tables = ("stg_eurostat", "dim_indicator", "mart_indicators")
    before = [_rows(db_path, table) for table in tables]
    # Renamed metadata makes a dim_indicator that was not rolled back visible.
    config = {**CONFIG, "series": [{**CONFIG["series"][0], "indicator_name": "renamed"}]}

    export_dir = tmp_path / "export"
    with pytest.raises(build_module.QualityCheckError, match=message):
        build_module.build(
            "eurostat", config, db_path, asof=date(2026, 7, 26), export_dir=export_dir
        )

    assert not export_dir.exists()
    assert [_rows(db_path, table) for table in tables] == before


@pytest.mark.parametrize(
    ("observations", "missing"),
    [
        ({"ecb_a": ""}, "ecb_a"),
        ({"ecb_a": "2.0", "ecb_b": ""}, "ecb_b"),
        ({}, r"\(none configured\)"),
    ],
    ids=["empty-source", "missing-series", "no-series"],
)
def test_build_fails_on_missing_observations(tmp_path, monkeypatch, observations, missing):
    """A requested source or series without observations fails before the export."""
    db_path = _built(tmp_path, monkeypatch)
    marts = tmp_path / "data" / "marts"
    shutil.rmtree(marts)
    for indicator_id, value in observations.items():
        raw_dir = tmp_path / "data" / "raw" / "ezb" / indicator_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "2026-07-26.csv").write_text(f"TIME_PERIOD,OBS_VALUE\n2026-01,{value}\n")
    series = [
        {**CONFIG["series"][0], "indicator_id": indicator_id, "flow": "FM", "key": indicator_id}
        for indicator_id in observations
    ]

    with pytest.raises(build_module.QualityCheckError, match=f"stg_ezb.*: {missing}$"):
        build_module.build("ezb", {"series": series}, db_path, asof=date(2026, 7, 26))

    assert not marts.exists()
    con = duckdb.connect(str(db_path))
    mart = con.execute("SELECT DISTINCT indicator_id FROM mart_indicators").fetchall()
    assert mart == [("hicp_manr_de",)]
    con.close()


def test_coverage_ignores_other_staging_tables():
    """Rows that only ``stg_all`` holds must not cover for the requested source."""
    con = duckdb.connect()
    con.execute("CREATE TABLE stg_ezb (indicator_id TEXT)")
    con.execute("CREATE VIEW stg_all AS SELECT 'ecb_a' AS indicator_id")
    with pytest.raises(build_module.QualityCheckError, match="stg_ezb.*: ecb_a$"):
        build_module.check_coverage(con, "ezb", [{"indicator_id": "ecb_a"}])
    con.close()


def test_build_fails_on_xlsx_series_without_periods(tmp_path, monkeypatch):
    """An XLSX series that yields no row at all is named like any other gap."""
    monkeypatch.chdir(tmp_path)
    series = []
    # Column Z lies outside the sheet, so ifo_lage reads no (period, value) pair.
    for indicator_id, value_col in [("ifo_klima", "B"), ("ifo_lage", "Z")]:
        raw_dir = tmp_path / "data" / "raw" / "ifo" / indicator_id
        raw_dir.mkdir(parents=True)
        shutil.copy(FIXTURES / "ifo" / indicator_id / "2026-07-26.xlsx", raw_dir)
        series.append({**CONFIG["series"][0], "indicator_id": indicator_id, "value_col": value_col})
    config = {"first_data_row": 2, "time_col": "A", "series": series}

    with pytest.raises(build_module.QualityCheckError, match="stg_ifo.*: ifo_lage$"):
        build_module.build("ifo", config, tmp_path / "warehouse.duckdb", asof=date(2026, 7, 26))

    assert not (tmp_path / "data" / "marts").exists()


def test_build_fails_on_indicator_id_of_two_sources(tmp_path, monkeypatch):
    """A second source registering an ``indicator_id`` fails before mart and export."""
    db_path = _built(tmp_path, monkeypatch)
    marts = tmp_path / "data" / "marts"
    shutil.rmtree(marts)
    raw_dir = tmp_path / "data" / "raw" / "ezb" / "hicp_manr_de"
    raw_dir.mkdir(parents=True)
    # A later vintage, so only the double registration can stop the build.
    (raw_dir / "2026-07-27.csv").write_text("TIME_PERIOD,OBS_VALUE\n2026-01,9.0\n")
    series = [{**CONFIG["series"][0], "flow": "FM", "key": "x"}]
    tables = ("dim_indicator", "mart_indicators")
    before = [_rows(db_path, table) for table in tables]

    with pytest.raises(build_module.QualityCheckError, match="more than once: hicp_manr_de$"):
        build_module.build("ezb", {"series": series}, db_path, asof=date(2026, 7, 27))

    assert not marts.exists()
    assert [_rows(db_path, table) for table in tables] == before


def test_failed_build_is_not_published_by_the_next_source(tmp_path, monkeypatch):
    """After a failed ``ezb`` build, a ``bundesbank`` build still exports the ``ezb`` series."""
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "warehouse.duckdb"

    def build(source, indicator_id, asof, value, name="before"):
        """Write one raw SDMX file and build its source.

        :param source: ``ezb`` or ``bundesbank``.
        :param indicator_id: Series key.
        :param asof: Vintage of the raw file.
        :param value: Observation for January 2026; empty means no value.
        :param name: Indicator name in the config.
        """
        raw_dir = tmp_path / "data" / "raw" / source / indicator_id
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{asof}.csv").write_text(f"TIME_PERIOD,OBS_VALUE\n2026-01,{value}\n")
        entry = {**CONFIG["series"][0], "indicator_id": indicator_id, "indicator_name": name}
        config = {"series": [{**entry, "flow": "FM", "key": indicator_id}]}
        build_module.build(source, config, db_path, asof=date.fromisoformat(asof))

    build("ezb", "a", "2026-07-26", "1.0")
    tables = ("stg_ezb", "dim_indicator")
    before = [_rows(db_path, table) for table in tables]

    with pytest.raises(build_module.QualityCheckError, match="stg_ezb.*: a$"):
        build("ezb", "a", "2026-07-27", "", name="after")
    assert [_rows(db_path, table) for table in tables] == before

    build("bundesbank", "z", "2026-07-27", "2.0")
    parquet = tmp_path / "data" / "marts" / "mart_indicators.parquet"
    exported = duckdb.sql(f"SELECT indicator_id FROM '{parquet}' ORDER BY ALL").fetchall()
    assert exported == [("a",), ("z",)]
