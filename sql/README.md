# sql/ — DuckDB-Modelle (staging -> marts)

Die Transform-Schicht des Warehouses. Ausgefuehrt von
[`../pipeline/build.py`](../pipeline/build.py) in fester Reihenfolge:
`staging/*.sql` -> `marts/*.sql`. Alle Modelle sind idempotent
(`CREATE OR REPLACE TABLE`). Formatierung: `sqlfluff` (Dialekt DuckDB, siehe
[`../.sqlfluff`](../.sqlfluff)).

## Modelle

| Datei | Ergebnis | Zweck |
|-------|----------|-------|
| `staging/stg_eurostat.sql` | `stg_eurostat` | JSON-stat-Wuerfel zu langem Format auffalten, `freq`/`time_period` ableiten |
| `marts/dim_indicator.sql` | `dim_indicator` | Indikator-Metadaten je `indicator_id` (aus `seed_indicator`) |
| `marts/mart_indicators.sql` | `mart_indicators` | quellenuebergreifende Zeitreihen im Ziel-Schema, letzter Stand je Periode |

## Ziel-Schema `mart_indicators`

Langes Format, eine Zeile je Beobachtung — Spalten siehe
[`../ARCHITECTURE.md`](../ARCHITECTURE.md) (`source`, `indicator_id`,
`indicator_name`, `geo`, `freq`, `time_period`, `value`, `unit`, `adjustment`,
`asof`, `source_series_key`).

Bei Revisionen zeigt der Mart standardmaessig den **letzten** Stand je
`(indicator_id, time_period)` (hoechstes `asof`); die Staging-Historie bleibt fuer
Vintages erhalten.

## Weitere Quellen anbinden

1. `staging/stg_<source>.sql` erstellen, das in das Ziel-Schema von
   `mart_indicators` mappt (`indicator_id`, `freq`, `time_period`, `value`,
   `asof`).
2. In `marts/mart_indicators.sql` per `UNION ALL` anfuegen.
3. Metadaten der Reihen in `seed_indicator` bereitstellen (aus der jeweiligen
   `pipeline/config/<source>.yml`).

## Hinweis zu Spaltennamen

`value`, `freq`, `source` sind laut Ziel-Schema verbindlich und daher als
Bezeichner in Gebrauch; `asof` wird gequotet, weil `ASOF` ein DuckDB-Keyword ist.
Die entsprechenden `sqlfluff`-Regeln sind in `.sqlfluff` bewusst ausgenommen.
