# sql/ — DuckDB-Modelle (staging -> marts)

Die Transform-Schicht des Warehouses. Ausgefuehrt von
[`../pipeline/build.py`](../pipeline/build.py) in fester Reihenfolge:
`staging/*.sql` -> `marts/*.sql`. Alle Modelle sind idempotent
(`CREATE OR REPLACE TABLE`). Formatierung: `sqlfluff` (Dialekt DuckDB, siehe
[`../.sqlfluff`](../.sqlfluff)).

## Modelle

| Datei | Ergebnis | Zweck |
|-------|----------|-------|
| `staging/_sdmx_macros.sql` | Makros | `sdmx_period_to_freq` / `sdmx_period_to_date` (gemeinsam fuer EZB + Bundesbank) |
| `staging/stg_eurostat.sql` | `stg_eurostat` | JSON-stat-Wuerfel zu langem Format auffalten, `freq`/`time_period` ableiten |
| `staging/stg_ezb.sql` | `stg_ezb` | EZB-SDMX-CSV in das Ziel-Schema (nutzt SDMX-Makros) |
| `staging/stg_bundesbank.sql` | `stg_bundesbank` | Bundesbank-SDMX-CSV in das Ziel-Schema (nutzt SDMX-Makros) |
| `staging/_destatis_macros.sql` | Makros | Destatis-Perioden (ISO + deutsche Labels) zu `freq`/`DATE` |
| `staging/stg_destatis.sql` | `stg_destatis` | Destatis-ffcsv in das Ziel-Schema (nutzt Destatis-Makros) |
| `staging/stg_ba.sql` | `stg_ba` | BA-JSON-Beobachtungen in das Ziel-Schema (nutzt geteilte Perioden-Makros) |
| `staging/stg_ifo.sql` | `stg_ifo` | ifo-XLSX-Reihen in das Ziel-Schema (nutzt geteilte Perioden-Makros) |
| `staging/stg_zew.sql` | `stg_zew` | ZEW-XLSX-Reihen in das Ziel-Schema (nutzt geteilte Perioden-Makros) |
| `marts/dim_indicator.sql` | `dim_indicator` | Indikator-Metadaten je `indicator_id` (aus `seed_indicator`) |
| `marts/mart_indicators.sql` | `mart_indicators` | quellenuebergreifende Zeitreihen (aus View `stg_all`), letzter Stand je Periode |

Die View `stg_all` (UNION ALL ueber alle vorhandenen `stg_*`-Tabellen) wird von
`build.py` dynamisch erzeugt, damit der Mart beim Hinzufuegen einer Quelle nicht
angepasst werden muss.

## Ziel-Schema `mart_indicators`

Langes Format, eine Zeile je Beobachtung — Spalten siehe
[`../ARCHITECTURE.md`](../ARCHITECTURE.md) (`source`, `indicator_id`,
`indicator_name`, `geo`, `freq`, `time_period`, `value`, `unit`, `adjustment`,
`asof`, `source_series_key`).

Bei Revisionen zeigt der Mart standardmaessig den **letzten** Stand je
`(indicator_id, time_period)` (hoechstes `asof`); die Staging-Historie bleibt fuer
Vintages erhalten.

Before the mart is built, `check_staging` in `build.py` stops the run if
`dim_indicator` lists an `indicator_id` more than once, or if `stg_all` holds an
`indicator_id` without `dim_indicator` entry or rows with the same
`(indicator_id, time_period, asof)` but a different `freq` or `value`.
`check_coverage` also stops it if `stg_<source>` of the requested source is empty or
lacks a configured series; other sources are not required.

`build()` changes the warehouse in one transaction: a run that fails a check (or
stops on any other error before the export) leaves `warehouse.duckdb` as it was.
A config change that is only valid once two sources are rebuilt, such as swapping an
`indicator_id` between them, therefore fails in either order: delete `warehouse.duckdb`
and rebuild every source with `--no-extract`.

## Weitere Quellen anbinden

1. `staging/stg_<source>.sql` erstellen, das genau die Spalten `indicator_id`,
   `freq`, `time_period`, `value`, `asof` liefert.
2. Metadaten der Reihen in `seed_indicator` bereitstellen (aus der jeweiligen
   `pipeline/config/<source>.yml`; `build.py` uebernimmt das).

Der Mart muss **nicht** angepasst werden: `stg_all` nimmt die neue
`stg_<source>`-Tabelle automatisch auf.

## Hinweis zu Spaltennamen

`value`, `freq`, `source` sind laut Ziel-Schema verbindlich und daher als
Bezeichner in Gebrauch; `asof` wird gequotet, weil `ASOF` ein DuckDB-Keyword ist.
Die entsprechenden `sqlfluff`-Regeln sind in `.sqlfluff` bewusst ausgenommen.
