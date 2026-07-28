"""FastAPI-App, die das DuckDB-Warehouse lokal vom VPS-Volume liest (ADR-0004).

Serving-Schicht: liest die ausgelieferte ``warehouse.duckdb`` read-only und stellt
einen Freshness-``/health``-Endpunkt sowie einen schlanken Zeitreihen-Zugriff
bereit. Deployment via Docker Compose (FastAPI + Caddy), siehe ``docker-compose.yml``.
"""

from __future__ import annotations

import os

import duckdb
from fastapi import FastAPI, HTTPException

from deploy.health import compute_health

#: Pfad zur ausgelieferten DuckDB-Datei (Symlink auf das aktive Volume, ADR-0004).
DB_PATH = os.environ.get("WAREHOUSE_DB", "/data/warehouse.duckdb")

app = FastAPI(title="The German Economy — Indicator API")


def _connect() -> duckdb.DuckDBPyConnection:
    """Oeffnet eine read-only-Verbindung auf das Warehouse.

    :return: Offene DuckDB-Verbindung.
    :raises HTTPException: 503, wenn die DB nicht erreichbar ist.
    """
    try:
        return duckdb.connect(DB_PATH, read_only=True)
    except duckdb.Error as error:
        raise HTTPException(status_code=503, detail=f"DB nicht erreichbar: {error}")


@app.get("/health")
def health() -> dict:
    """Liefert data_version, letzten Stand je Quelle und DB-Status.

    :return: Health-/Freshness-Status als Dictionary.
    """
    con = _connect()
    try:
        return compute_health(con)
    finally:
        con.close()


@app.get("/indicators")
def indicators() -> list[dict]:
    """Listet die verfuegbaren Indikatoren mit Metadaten.

    :return: Liste der Indikatoren aus ``dim_indicator``.
    """
    con = _connect()
    try:
        cols = [
            "indicator_id",
            "source",
            "indicator_name",
            "geo",
            "unit",
            "adjustment",
            "update_rhythm",
        ]
        rows = con.execute(
            f"SELECT {', '.join(cols)} FROM dim_indicator ORDER BY indicator_id"
        ).fetchall()
        return [dict(zip(cols, row)) for row in rows]
    finally:
        con.close()


@app.get("/series/{indicator_id}")
def series(indicator_id: str) -> dict:
    """Liefert die Zeitreihe eines Indikators (letzter Stand je Periode).

    :param indicator_id: Stabiler Indikator-Schluessel.
    :return: Indikator-Metadaten plus Beobachtungen (``time_period``/``value``).
    :raises HTTPException: 404, wenn der Indikator nicht existiert.
    """
    con = _connect()
    try:
        observations = con.execute(
            "SELECT time_period, value FROM mart_indicators "
            "WHERE indicator_id = ? ORDER BY time_period",
            [indicator_id],
        ).fetchall()
        if not observations:
            raise HTTPException(status_code=404, detail=f"Unbekannter Indikator '{indicator_id}'.")
        return {
            "indicator_id": indicator_id,
            "observations": [
                {"time_period": period.isoformat(), "value": value}
                for period, value in observations
            ],
        }
    finally:
        con.close()
