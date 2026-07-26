"""Load/Transform: Rohdateien in DuckDB laden und die SQL-Modelle ausfuehren.

Der Build oeffnet ``warehouse.duckdb``, laedt je Reihe die juengste Rohdatei in
``raw_eurostat``, seedt ``seed_indicator`` aus der Konfiguration und fuehrt die
SQL-Modelle in Reihenfolge aus (``sql/staging/*`` -> ``sql/marts/*``).

Alle SQL-Modelle sind idempotent (``CREATE OR REPLACE TABLE``); Re-Runs sind
gefahrlos.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb

from pipeline.extract._common import latest_raw_file

REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_STAGING = REPO_ROOT / "sql" / "staging"
SQL_MARTS = REPO_ROOT / "sql" / "marts"


def _assert_only_time_varies(indicator_id: str, raw: dict) -> None:
    """Prueft, dass in einer JSON-stat-Antwort nur die Zeitachse variiert.

    Das Staging-Modell nimmt an, dass alle Dimensionen ausser ``time`` auf genau
    eine Kategorie gepinnt sind (``size == 1``). Bei Verletzung bricht der Lauf
    mit klarer Meldung ab, statt still falsche Daten zu erzeugen.

    :param indicator_id: Betroffene Reihe (fuer die Fehlermeldung).
    :param raw: Geparste JSON-stat-Antwort.
    :raises ValueError: Wenn eine Nicht-Zeit-Dimension mehr als eine Kategorie hat.
    """
    dimension_ids = raw["id"]
    sizes = raw["size"]
    for dim_id, size in zip(dimension_ids, sizes):
        if dim_id != "time" and size != 1:
            raise ValueError(
                f"Reihe '{indicator_id}': Dimension '{dim_id}' hat size={size} "
                "(erwartet 1). Filter in eurostat.yml praezisieren, sodass nur "
                "'time' variiert."
            )


def _load_raw_eurostat(con: duckdb.DuckDBPyConnection, series: list[dict], asof: date) -> None:
    """Laedt die juengste Rohdatei je Reihe in die Tabelle ``raw_eurostat``.

    :param con: Offene DuckDB-Verbindung.
    :param series: Reihen-Konfiguration (Liste aus ``eurostat.yml``).
    :param asof: Fallback-Abrufdatum, falls kein Dateiname vorliegt.
    :raises FileNotFoundError: Wenn fuer eine Reihe keine Rohdatei existiert.
    """
    con.execute('CREATE OR REPLACE TABLE raw_eurostat (indicator_id TEXT, "asof" DATE, js JSON)')
    for entry in series:
        indicator_id = entry["indicator_id"]
        raw_file = latest_raw_file("eurostat", indicator_id, "json")
        if raw_file is None:
            raise FileNotFoundError(
                f"Keine Rohdatei fuer '{indicator_id}'. Zuerst extrahieren: "
                "python pipeline/run.py --source eurostat"
            )
        content = raw_file.read_text(encoding="utf-8")
        _assert_only_time_varies(indicator_id, json.loads(content))
        # asof aus dem Dateinamen (<asof>.json), Fallback auf uebergebenes Datum.
        file_asof = raw_file.stem if len(raw_file.stem) == 10 else asof.isoformat()
        con.execute(
            "INSERT INTO raw_eurostat VALUES (?, ?, ?)",
            [indicator_id, file_asof, content],
        )


def _seed_indicators(con: duckdb.DuckDBPyConnection, source: str, series: list[dict]) -> None:
    """Registriert die Indikator-Metadaten aus der Konfiguration als Seed-Tabelle.

    :param con: Offene DuckDB-Verbindung.
    :param source: Quellenkuerzel, z. B. ``eurostat``.
    :param series: Reihen-Konfiguration (Liste aus ``eurostat.yml``).
    """
    con.execute("""
        CREATE OR REPLACE TABLE seed_indicator (
            indicator_id TEXT, source TEXT, indicator_name TEXT, geo TEXT,
            unit TEXT, adjustment TEXT, source_series_key TEXT,
            update_rhythm TEXT, description TEXT
        )
        """)
    for entry in series:
        params = entry.get("params", {})
        filter_str = "&".join(f"{key}={value}" for key, value in params.items())
        source_series_key = entry["dataset_code"]
        if filter_str:
            source_series_key += "?" + filter_str
        con.execute(
            "INSERT INTO seed_indicator VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                entry["indicator_id"],
                source,
                entry["indicator_name"],
                entry["geo"],
                entry["unit"],
                entry["adjustment"],
                source_series_key,
                entry["update_rhythm"],
                entry["description"],
            ],
        )


def _run_sql_file(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Fuehrt eine SQL-Datei gegen die Verbindung aus.

    :param con: Offene DuckDB-Verbindung.
    :param path: Pfad zur SQL-Datei.
    """
    con.execute(path.read_text(encoding="utf-8"))


def build(config: dict, db_path: Path, asof: date | None = None) -> None:
    """Baut das Warehouse aus den vorhandenen Rohdateien.

    :param config: Geladene Eurostat-Konfiguration (``base_url`` + ``series``).
    :param db_path: Zielpfad der ``warehouse.duckdb``.
    :param asof: Fallback-Abrufdatum, falls Dateinamen keins liefern.
    """
    asof = asof or date.today()
    series = config["series"]

    con = duckdb.connect(str(db_path))
    try:
        # Die JSON-Funktionen sind im DuckDB-Python-Build eingebaut; kein Download.
        _load_raw_eurostat(con, series, asof)
        _seed_indicators(con, "eurostat", series)

        _run_sql_file(con, SQL_STAGING / "stg_eurostat.sql")
        _run_sql_file(con, SQL_MARTS / "dim_indicator.sql")
        _run_sql_file(con, SQL_MARTS / "mart_indicators.sql")
    finally:
        con.close()
