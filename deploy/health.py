"""Freshness-/Health-Berechnung fuer die API (ohne Web-Framework testbar).

Getrennt von ``app.py``, damit die Logik ohne FastAPI-Abhaengigkeit geprueft
werden kann. Grundlage fuer den ``/health``-Endpunkt (ADR-0004): ``data_version``,
letzter erfolgreicher Stand **je Quelle** und DB-Status.
"""

from __future__ import annotations

import duckdb


def compute_health(con: duckdb.DuckDBPyConnection) -> dict:
    """Berechnet den Health-/Freshness-Status aus ``mart_indicators``.

    :param con: Offene (read-only) DuckDB-Verbindung auf das Warehouse.
    :return: Dictionary mit ``data_version``, ``rows``, ``sources`` (letztes
        ``asof`` je Quelle) und ``db``-Status.
    """
    rows_total = con.execute("SELECT count(*) FROM mart_indicators").fetchone()[0]
    data_version = con.execute('SELECT max("asof") FROM mart_indicators').fetchone()[0]
    per_source = con.execute(
        'SELECT source, max("asof") AS last_asof, count(*) AS rows '
        "FROM mart_indicators GROUP BY source ORDER BY source"
    ).fetchall()

    return {
        "status": "ok",
        "db": "connected",
        "data_version": data_version.isoformat() if data_version else None,
        "rows": rows_total,
        "sources": {
            source: {
                "last_asof": last_asof.isoformat() if last_asof else None,
                "rows": rows,
            }
            for source, last_asof, rows in per_source
        },
    }
