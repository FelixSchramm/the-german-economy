# pipeline/ — ETL fuer das DuckDB-Warehouse

Extract- und Load/Transform-Schicht der Datenpipeline. Zielarchitektur:
[`../ARCHITECTURE.md`](../ARCHITECTURE.md), Betrieb/Deployment:
[`../docs/adr/0004-vps-deployment-und-github-actions-etl.md`](../docs/adr/0004-vps-deployment-und-github-actions-etl.md).

## Aufbau

```
pipeline/
├── config/            # <source>.yml — welche Reihen/Tabellen (deklarativ)
│   ├── eurostat.yml
│   ├── ezb.yml
│   ├── bundesbank.yml
│   ├── destatis.yml
│   ├── ba.yml
│   ├── ifo.yml
│   └── zew.yml
├── extract/
│   ├── _common.py     # http_get/http_post (Retry/Backoff/Ratenlimit), asof-Pfad
│   ├── _sdmx.py       # gemeinsamer SDMX-Helfer (EZB + Bundesbank)
│   ├── eurostat.py    # Abruf + unveraenderte Roh-Ablage je Reihe
│   ├── ezb.py         # duenne Huelle um _sdmx
│   ├── bundesbank.py  # duenne Huelle um _sdmx
│   ├── destatis.py    # Auth-POST (ffcsv), Zugang via DESTATIS_USER/PASS
│   ├── ba.py          # Key-Auth-GET (JSON), Zugang via BA_API_KEY
│   ├── ifo.py         # XLSX-Download (Datums-Muster + 404-Fallback)
│   └── zew.py         # XLSX-Link von Themenseite scrapen
├── build.py           # Rohdateien -> DuckDB laden, SQL-Modelle ausfuehren
└── run.py             # CLI-Einstieg (--source ...)
```

Angebundene Quellen: `eurostat` (JSON-stat), `ezb` / `bundesbank` (SDMX-CSV),
`destatis` (ffcsv, Auth), `ba` (JSON, Key-Auth), `ifo` / `zew` (XLSX).

SQL-Modelle liegen in [`../sql/`](../sql/) (`staging/` -> `marts/`).

## Nutzung

```bash
# Extract + Build (benoetigt Netzzugriff auf die Quelle):
uv run python pipeline/run.py --source eurostat
uv run python pipeline/run.py --source ezb
uv run python pipeline/run.py --source bundesbank

# Nur Build aus bereits abgelegten Rohdateien (offline):
uv run python pipeline/run.py --source ezb --no-extract

# Nur Extract:
uv run python pipeline/run.py --source ezb --no-build
```

Ergebnis ist `warehouse.duckdb` mit `raw_<source>`, `stg_<source>`,
`dim_indicator` und `mart_indicators`. Die Datei ist gitignored (Auslieferung via
rsync/R2, siehe ADR-0004).

Ein Lauf aktualisiert **eine** Quelle, baut aber `dim_indicator` und
`mart_indicators` aus allen bereits vorhandenen Quellen neu (inkrementell). Die
quellenuebergreifende View `stg_all` wird dabei dynamisch ueber alle vorhandenen
`stg_*`-Tabellen erzeugt — neue Quellen brauchen keine Aenderung am Mart.

## Datenfluss (Beispiel Eurostat)

1. **Extract** (`extract/eurostat.py`): je Reihe aus `config/eurostat.yml` die
   JSON-stat-Antwort abrufen und unveraendert unter
   `data/raw/eurostat/<indicator_id>/<asof>.json` ablegen. Keine Transformation.
2. **Load** (`build.py`): je Reihe die juengste Rohdatei in `raw_eurostat` laden
   und die Indikator-Metadaten aus der Konfiguration als `seed_indicator`
   registrieren.
3. **Transform** (`sql/`): `stg_eurostat.sql` faltet den JSON-stat-Wuerfel zu
   langem Format auf; `dim_indicator.sql` + `mart_indicators.sql` bauen die
   analysebereiten Tabellen.

## Konventionen

- **Extract macht keine Transformation** — nur Abruf + Roh-Ablage (`asof`-versioniert).
- **Transform ausschliesslich in SQL** (`sql/`), idempotent (`CREATE OR REPLACE TABLE`).
- Neue Reihen kommen ohne Codeaenderung durch Ergaenzen der `config/<source>.yml` dazu.
- Python `black`/PEP 8/reST-Docstrings; SQL `sqlfluff`-formatiert (Dialekt DuckDB).

## Eurostat-spezifisch: JSON-stat entpacken

JSON-stat kodiert einen mehrdimensionalen Wuerfel: `value` ist ein
duennbesetztes Objekt `{flacher_index: wert}`, `dimension.<d>.category.index`
bildet Kategorien auf Positionen ab. Der flache Index ist zeilen-major ueber die
Dimensionsreihenfolge in `id` mit den Groessen aus `size` kodiert.

Damit das Entpacken im SQL trivial bleibt, pinnt **jede Reihe in `eurostat.yml`
alle Dimensionen ausser `time` auf genau eine Kategorie** (`size == 1`). Dann
gilt: flacher Index == Zeit-Index. `build.py` prueft diese Invariante vor dem
Lauf (`_assert_only_time_varies`) und bricht bei Verletzung mit klarer Meldung ab.

> Hinweis: Diese Anbindung nutzt die JSON-stat-Objektform (`value` als Objekt),
> wie die Eurostat-Dissemination-API sie liefert. Frequenz (`M`/`Q`/`A`) und
> Periodenbeginn (`DATE`) werden im Staging aus dem Perioden-Label abgeleitet.

## Tests

```bash
uv run pytest
```

Die Tests bauen das Warehouse offline aus einem committeten JSON-stat-Fixture
(`tests/fixtures/`) und pruefen den Mart-Inhalt sowie die Idempotenz — der
Extract-Schritt (Netzzugriff) ist bewusst ausgeklammert.
