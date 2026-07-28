"""Load/Transform: Rohdateien in DuckDB laden und die SQL-Modelle ausfuehren.

Der Build oeffnet ``warehouse.duckdb`` und aktualisiert **eine** Quelle je Lauf:
er laedt deren juengste Rohdateien in ``raw_<source>``, frischt die
Indikator-Metadaten in der persistenten Tabelle ``seed_indicator`` auf und fuehrt
die zugehoerigen SQL-Modelle aus. Anschliessend werden die quellenuebergreifenden
Tabellen ``dim_indicator`` und ``mart_indicators`` aus allen bereits vorhandenen
Quellen neu gebaut (inkrementell ueber Laeufe hinweg).

Alle SQL-Modelle sind idempotent (``CREATE OR REPLACE``); Re-Runs sind gefahrlos.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import duckdb
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from pipeline.extract._common import latest_raw_file

REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_STAGING = REPO_ROOT / "sql" / "staging"
SQL_MARTS = REPO_ROOT / "sql" / "marts"

#: Quellenkuerzel (CLI) -> Wert der Spalte ``source`` im Ziel-Schema.
SOURCE_LABEL = {
    "eurostat": "eurostat",
    "ezb": "ecb",
    "bundesbank": "bundesbank",
    "destatis": "destatis",
    "ba": "ba",
    "ifo": "ifo",
    "zew": "zew",
}

#: SDMX-Quellen (gleiches Roh-/Staging-Muster, gemeinsamer Helfer).
SDMX_SOURCES = {"ezb", "bundesbank"}

#: XLSX-Quellen (openpyxl-Loader, gemeinsame deutsche Perioden-Makros).
XLSX_SOURCES = {"ifo", "zew"}


def _assert_only_time_varies(indicator_id: str, raw: dict) -> None:
    """Prueft, dass in einer JSON-stat-Antwort nur die Zeitachse variiert.

    Das Eurostat-Staging nimmt an, dass alle Dimensionen ausser ``time`` auf genau
    eine Kategorie gepinnt sind (``size == 1``). Bei Verletzung bricht der Lauf mit
    klarer Meldung ab, statt still falsche Daten zu erzeugen.

    :param indicator_id: Betroffene Reihe (fuer die Fehlermeldung).
    :param raw: Geparste JSON-stat-Antwort.
    :raises ValueError: Wenn eine Nicht-Zeit-Dimension mehr als eine Kategorie hat.
    """
    for dim_id, size in zip(raw["id"], raw["size"]):
        if dim_id != "time" and size != 1:
            raise ValueError(
                f"Reihe '{indicator_id}': Dimension '{dim_id}' hat size={size} "
                "(erwartet 1). Filter in eurostat.yml praezisieren, sodass nur "
                "'time' variiert."
            )


def _file_asof(raw_file: Path, fallback: date) -> str:
    """Liest das ``asof``-Datum aus dem Dateinamen (``<asof>.<suffix>``).

    :param raw_file: Pfad zur Rohdatei.
    :param fallback: Datum, falls der Dateiname kein ISO-Datum ist.
    :return: ISO-Datumsstring.
    """
    return raw_file.stem if len(raw_file.stem) == 10 else fallback.isoformat()


def _load_raw_eurostat(con: duckdb.DuckDBPyConnection, series: list[dict], asof: date) -> None:
    """Laedt die juengste JSON-stat-Rohdatei je Reihe in ``raw_eurostat``.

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
        con.execute(
            "INSERT INTO raw_eurostat VALUES (?, ?, ?)",
            [indicator_id, _file_asof(raw_file, asof), content],
        )


def _load_raw_sdmx(
    con: duckdb.DuckDBPyConnection, source: str, series: list[dict], asof: date
) -> None:
    """Laedt die juengste SDMX-CSV je Reihe in ``raw_<source>``.

    Uebernommen werden nur die Standard-SDMX-Spalten ``TIME_PERIOD`` und
    ``OBS_VALUE``; zusaetzliche Dimensions-/Attributspalten werden ignoriert.

    :param con: Offene DuckDB-Verbindung.
    :param source: Quellenkuerzel, z. B. ``ezb`` oder ``bundesbank``.
    :param series: Reihen-Konfiguration (Liste aus ``<source>.yml``).
    :param asof: Fallback-Abrufdatum, falls kein Dateiname vorliegt.
    :raises FileNotFoundError: Wenn fuer eine Reihe keine Rohdatei existiert.
    """
    table = f"raw_{source}"
    con.execute(
        f"CREATE OR REPLACE TABLE {table} "
        '(indicator_id TEXT, "asof" DATE, time_period TEXT, obs_value DOUBLE)'
    )
    for entry in series:
        indicator_id = entry["indicator_id"]
        raw_file = latest_raw_file(source, indicator_id, "csv")
        if raw_file is None:
            raise FileNotFoundError(
                f"Keine Rohdatei fuer '{indicator_id}'. Zuerst extrahieren: "
                f"python pipeline/run.py --source {source}"
            )
        con.execute(
            f"""
            INSERT INTO {table}
            SELECT
                ? AS indicator_id,
                ? AS asof,
                "TIME_PERIOD" AS time_period,
                try_cast("OBS_VALUE" AS DOUBLE) AS obs_value
            FROM read_csv_auto(?, all_varchar = true)
            """,
            [indicator_id, _file_asof(raw_file, asof), str(raw_file)],
        )


def _load_raw_destatis(con: duckdb.DuckDBPyConnection, series: list[dict], asof: date) -> None:
    """Laedt die juengste ffcsv-Rohdatei je Reihe in ``raw_destatis``.

    ffcsv ist semikolon-getrennt mit deutschem Dezimalkomma. Je Reihe werden die
    konfigurierten Spalten ``time_column`` und ``value_column`` uebernommen.

    :param con: Offene DuckDB-Verbindung.
    :param series: Reihen-Konfiguration (Liste aus ``destatis.yml``).
    :param asof: Fallback-Abrufdatum, falls kein Dateiname vorliegt.
    :raises FileNotFoundError: Wenn fuer eine Reihe keine Rohdatei existiert.
    """
    con.execute(
        "CREATE OR REPLACE TABLE raw_destatis "
        '(indicator_id TEXT, "asof" DATE, time_period TEXT, value DOUBLE)'
    )
    for entry in series:
        indicator_id = entry["indicator_id"]
        raw_file = latest_raw_file("destatis", indicator_id, "csv")
        if raw_file is None:
            raise FileNotFoundError(
                f"Keine Rohdatei fuer '{indicator_id}'. Zuerst extrahieren: "
                "python pipeline/run.py --source destatis"
            )
        # ffcsv: Semikolon-Trenner, deutsches Dezimalkomma -> Wert normalisieren.
        con.execute(
            f"""
            INSERT INTO raw_destatis
            SELECT
                ? AS indicator_id,
                ? AS asof,
                "{entry['time_column']}" AS time_period,
                try_cast(replace("{entry['value_column']}", ',', '.') AS DOUBLE) AS value
            FROM read_csv_auto(?, delim = ';', all_varchar = true)
            """,
            [indicator_id, _file_asof(raw_file, asof), str(raw_file)],
        )


def _load_raw_ba(con: duckdb.DuckDBPyConnection, series: list[dict], asof: date) -> None:
    """Laedt die juengste JSON-Rohdatei je BA-Produkt in ``raw_ba``.

    Je Reihe wird das Beobachtungs-Array unter ``records_path`` entfaltet und
    ``time_key`` / ``value_key`` je Objekt uebernommen.

    :param con: Offene DuckDB-Verbindung.
    :param series: Reihen-Konfiguration (Liste aus ``ba.yml``).
    :param asof: Fallback-Abrufdatum, falls kein Dateiname vorliegt.
    :raises FileNotFoundError: Wenn fuer eine Reihe keine Rohdatei existiert.
    """
    con.execute(
        "CREATE OR REPLACE TABLE raw_ba "
        '(indicator_id TEXT, "asof" DATE, time_period TEXT, value DOUBLE)'
    )
    for entry in series:
        indicator_id = entry["indicator_id"]
        raw_file = latest_raw_file("ba", indicator_id, "json")
        if raw_file is None:
            raise FileNotFoundError(
                f"Keine Rohdatei fuer '{indicator_id}'. Zuerst extrahieren: "
                "python pipeline/run.py --source ba"
            )
        con.execute(
            f"""
            INSERT INTO raw_ba
            WITH recs AS (
                SELECT unnest(cast(json_extract(content, '{entry['records_path']}') AS JSON[])) AS rec
                FROM read_text(?)
            )
            SELECT
                ? AS indicator_id,
                ? AS asof,
                json_extract_string(rec, '$.{entry['time_key']}') AS time_period,
                try_cast(json_extract_string(rec, '$.{entry['value_key']}') AS DOUBLE) AS value
            FROM recs
            """,
            [str(raw_file), indicator_id, _file_asof(raw_file, asof)],
        )


def _cell_to_value(cell) -> float | None:
    """Wandelt einen XLSX-Zellwert in eine Gleitkommazahl (oder ``None``).

    :param cell: Zellwert aus openpyxl (Zahl, String oder ``None``).
    :return: Wert als ``float`` oder ``None`` bei leer/nicht parsebar.
    """
    if cell is None or cell == "":
        return None
    if isinstance(cell, (int, float)):
        return float(cell)
    try:
        return float(str(cell).replace(",", "."))
    except ValueError:
        return None


def _cell_to_period(cell) -> str | None:
    """Wandelt einen XLSX-Zeitzellwert in ein Perioden-Label (monatlich).

    Datumszellen werden auf ``YYYY-MM`` gebracht (die XLSX-Quellen sind
    monatlich); Strings werden unveraendert weitergereicht.

    :param cell: Zellwert aus openpyxl.
    :return: Perioden-Label oder ``None`` bei leer.
    """
    if cell is None or cell == "":
        return None
    if isinstance(cell, datetime):
        return cell.strftime("%Y-%m")
    return str(cell).strip()


def _read_xlsx_series(
    path: Path, sheet: str | None, first_data_row: int, time_col: str, value_col: str
) -> list[tuple[str, float | None]]:
    """Liest (Periode, Wert)-Paare aus einer XLSX-Reihe.

    :param path: Pfad zur XLSX-Datei.
    :param sheet: Blattname oder ``None`` fuer das aktive Blatt.
    :param first_data_row: Erste Datenzeile (1-basiert).
    :param time_col: Spaltenbuchstabe der Zeitspalte, z. B. ``A``.
    :param value_col: Spaltenbuchstabe der Wertspalte, z. B. ``B``.
    :return: Liste aus ``(period_label, value)``; Zeilen ohne Periode entfallen.
    """
    workbook = load_workbook(path, read_only=True, data_only=True)
    worksheet = workbook[sheet] if sheet else workbook.active
    time_idx = column_index_from_string(time_col) - 1
    value_idx = column_index_from_string(value_col) - 1

    rows: list[tuple[str, float | None]] = []
    for row in worksheet.iter_rows(min_row=first_data_row, values_only=True):
        if time_idx >= len(row) or value_idx >= len(row):
            continue
        period = _cell_to_period(row[time_idx])
        if period is None:
            continue
        rows.append((period, _cell_to_value(row[value_idx])))
    workbook.close()
    return rows


def _load_raw_xlsx(con: duckdb.DuckDBPyConnection, source: str, config: dict, asof: date) -> None:
    """Laedt die juengste XLSX je Reihe in ``raw_<source>`` (openpyxl).

    Blatt, erste Datenzeile und Zeitspalte sind quellenweit konfiguriert
    (Top-Level), die Wertspalte je Reihe.

    :param con: Offene DuckDB-Verbindung.
    :param source: Quellenkuerzel, z. B. ``ifo`` oder ``zew``.
    :param config: Geladene Konfiguration der Quelle.
    :param asof: Fallback-Abrufdatum, falls kein Dateiname vorliegt.
    :raises FileNotFoundError: Wenn fuer eine Reihe keine Rohdatei existiert.
    """
    table = f"raw_{source}"
    con.execute(
        f"CREATE OR REPLACE TABLE {table} "
        '(indicator_id TEXT, "asof" DATE, time_period TEXT, value DOUBLE)'
    )
    sheet = config.get("sheet")
    first_data_row = config["first_data_row"]
    time_col = config["time_col"]

    for entry in config["series"]:
        indicator_id = entry["indicator_id"]
        raw_file = latest_raw_file(source, indicator_id, "xlsx")
        if raw_file is None:
            raise FileNotFoundError(
                f"Keine Rohdatei fuer '{indicator_id}'. Zuerst extrahieren: "
                f"python pipeline/run.py --source {source}"
            )
        file_asof = _file_asof(raw_file, asof)
        pairs = _read_xlsx_series(raw_file, sheet, first_data_row, time_col, entry["value_col"])
        con.executemany(
            f"INSERT INTO {table} VALUES (?, ?, ?, ?)",
            [[indicator_id, file_asof, period, value] for period, value in pairs],
        )


def _ensure_seed_table(con: duckdb.DuckDBPyConnection) -> None:
    """Legt die persistente Seed-Tabelle ``seed_indicator`` an, falls noetig.

    :param con: Offene DuckDB-Verbindung.
    """
    con.execute("""
        CREATE TABLE IF NOT EXISTS seed_indicator (
            indicator_id TEXT, source TEXT, indicator_name TEXT, geo TEXT,
            unit TEXT, adjustment TEXT, source_series_key TEXT,
            update_rhythm TEXT, description TEXT
        )
        """)


def _refresh_seed(con: duckdb.DuckDBPyConnection, source: str, series: list[dict], key_of) -> None:
    """Frischt die Metadaten einer Quelle in ``seed_indicator`` auf.

    Loescht die bestehenden Eintraege der Quelle und fuegt sie neu ein
    (idempotent, akkumuliert ueber mehrere Quellen).

    :param con: Offene DuckDB-Verbindung.
    :param source: Wert der Spalte ``source`` (z. B. ``ecb``).
    :param series: Reihen-Konfiguration der Quelle.
    :param key_of: Funktion ``entry -> source_series_key``.
    """
    con.execute("DELETE FROM seed_indicator WHERE source = ?", [source])
    for entry in series:
        con.execute(
            "INSERT INTO seed_indicator VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                entry["indicator_id"],
                source,
                entry["indicator_name"],
                entry["geo"],
                entry["unit"],
                entry["adjustment"],
                key_of(entry),
                entry["update_rhythm"],
                entry["description"],
            ],
        )


def _eurostat_series_key(entry: dict) -> str:
    """Bildet den ``source_series_key`` einer Eurostat-Reihe (Code + Filter).

    :param entry: Reihen-Eintrag aus ``eurostat.yml``.
    :return: Lesbarer Quell-Schluessel, z. B. ``prc_hicp_manr?coicop=CP00``.
    """
    params = entry.get("params", {})
    filter_str = "&".join(f"{key}={value}" for key, value in params.items())
    key = entry["dataset_code"]
    return f"{key}?{filter_str}" if filter_str else key


def _sdmx_series_key(entry: dict) -> str:
    """Bildet den ``source_series_key`` einer SDMX-Reihe (Flow + Key).

    :param entry: Reihen-Eintrag aus einer SDMX-Konfiguration.
    :return: Quell-Schluessel im Format ``<flow>/<key>``.
    """
    return f"{entry['flow']}/{entry['key']}"


def _create_stg_all_view(con: duckdb.DuckDBPyConnection) -> None:
    """Erzeugt die View ``stg_all`` als UNION ALL ueber alle ``stg_*``-Tabellen.

    So muss der Mart beim Hinzufuegen einer Quelle nicht angepasst werden: er
    liest immer alle vorhandenen Staging-Tabellen.

    :param con: Offene DuckDB-Verbindung.
    """
    tables = [
        row[0]
        for row in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name LIKE 'stg\\_%' ESCAPE '\\' "
            "AND table_type = 'BASE TABLE' ORDER BY table_name"
        ).fetchall()
    ]
    selects = [
        f'SELECT indicator_id, freq, time_period, value, "asof" FROM {table}' for table in tables
    ]
    con.execute("CREATE OR REPLACE VIEW stg_all AS " + "\nUNION ALL\n".join(selects))


def _run_sql_file(con: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Fuehrt eine SQL-Datei gegen die Verbindung aus.

    :param con: Offene DuckDB-Verbindung.
    :param path: Pfad zur SQL-Datei.
    """
    con.execute(path.read_text(encoding="utf-8"))


def build(source: str, config: dict, db_path: Path, asof: date | None = None) -> None:
    """Baut/aktualisiert das Warehouse fuer eine Quelle.

    :param source: Quellenkuerzel, z. B. ``eurostat``, ``ezb``, ``bundesbank``.
    :param config: Geladene Konfiguration der Quelle (``series`` u. a.).
    :param db_path: Zielpfad der ``warehouse.duckdb``.
    :param asof: Fallback-Abrufdatum, falls Dateinamen keins liefern.
    :raises ValueError: Bei unbekannter Quelle.
    """
    asof = asof or date.today()
    series = config["series"]
    label = SOURCE_LABEL.get(source)
    if label is None:
        raise ValueError(f"Unbekannte Quelle '{source}'.")

    con = duckdb.connect(str(db_path))
    try:
        # Die JSON-Funktionen sind im DuckDB-Python-Build eingebaut; kein Download.
        _ensure_seed_table(con)

        if source == "eurostat":
            _load_raw_eurostat(con, series, asof)
            _refresh_seed(con, label, series, _eurostat_series_key)
            _run_sql_file(con, SQL_STAGING / "stg_eurostat.sql")
        elif source in SDMX_SOURCES:
            _load_raw_sdmx(con, source, series, asof)
            _refresh_seed(con, label, series, _sdmx_series_key)
            _run_sql_file(con, SQL_STAGING / "_sdmx_macros.sql")
            _run_sql_file(con, SQL_STAGING / f"stg_{source}.sql")
        elif source == "destatis":
            _load_raw_destatis(con, series, asof)
            _refresh_seed(con, label, series, lambda entry: entry["table"])
            _run_sql_file(con, SQL_STAGING / "_destatis_macros.sql")
            _run_sql_file(con, SQL_STAGING / "stg_destatis.sql")
        elif source == "ba":
            _load_raw_ba(con, series, asof)
            _refresh_seed(con, label, series, lambda entry: entry["url"])
            # BA nutzt die geteilten deutschen Perioden-Makros (ISO + Labels).
            _run_sql_file(con, SQL_STAGING / "_destatis_macros.sql")
            _run_sql_file(con, SQL_STAGING / "stg_ba.sql")
        elif source in XLSX_SOURCES:
            _load_raw_xlsx(con, source, config, asof)
            sheet_name = config.get("sheet") or "Sheet1"
            _refresh_seed(con, label, series, lambda entry: f"{sheet_name}!{entry['value_col']}")
            # XLSX-Quellen nutzen die geteilten deutschen Perioden-Makros.
            _run_sql_file(con, SQL_STAGING / "_destatis_macros.sql")
            _run_sql_file(con, SQL_STAGING / f"stg_{source}.sql")

        # Quellenuebergreifende Tabellen aus allen vorhandenen Quellen neu bauen.
        _run_sql_file(con, SQL_MARTS / "dim_indicator.sql")
        _create_stg_all_view(con)
        _run_sql_file(con, SQL_MARTS / "mart_indicators.sql")
    finally:
        con.close()
