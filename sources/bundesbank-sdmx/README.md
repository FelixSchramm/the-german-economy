# Deutsche Bundesbank — SDMX-Webservice

Zentrale Quelle für **deutschlandspezifische** monetäre und Finanzstatistiken:
Zinsen, Geldmengen, Bankkredite, Zahlungsbilanz/Leistungsbilanz, Wertpapiere,
Wechselkurse.

- **Betreiber:** Deutsche Bundesbank
- **Zugriffsart:** offene SDMX-REST-API, **keine Authentifizierung**
- **Lizenz:** frei nutzbar mit Quellenangabe

> **Hinweis:** Die alte Zeitreihen-Datenbank wurde zum **30.06.2026**
> abgeschaltet; die Reihen liegen im neuen Statistikportal. Der **SDMX-Webservice
> bleibt** der maschinenlesbare Zugang.

## Enthaltene Daten (relevante Reihen)

| Bereich | Dataflow | Beispiel-Key | Frequenz |
|---------|----------|--------------|----------|
| Wechselkurse | `BBEX3` | `D.USD.EUR.BB.AC.000` | täglich |
| Zinsen/Renditen (u. a. Umlaufsrendite) | `BBSIS` | (diverse) | täglich/monatlich |
| Bankkredite an Unternehmen/Haushalte | `BBK01` / MFI-Statistik | (diverse) | monatlich |
| Zahlungs-/Leistungsbilanz | `BBFBOPV` | (diverse) | monatlich |
| Geldmengenaggregate (dt. Beitrag) | MFI-Bilanzstatistik | (diverse) | monatlich |

Konkrete Keys über das Statistikportal / die Metadaten-Endpunkte ermitteln.
`BBDB2` ist **nicht** die Zahlungsbilanz, sondern laut Metadaten die
Konzernabschlussstatistik.

## Zugriff / API

- **Base URL:** `https://api.statistiken.bundesbank.de/rest/`
- **Muster:** `{base}/data/{flowRef}/{key}?format=sdmx_csv`
- **Formate:** SDMX-ML 2.1, **SDMX-CSV** (`format=sdmx_csv`; Semikolon-getrennt,
  Dezimalpunkt, `.` für fehlende Werte). `format=csv` liefert dagegen das
  Bundesbank-eigene Layout mit Dezimalkomma und ohne `TIME_PERIOD`/`OBS_VALUE`.
- **Beispiel (EUR/USD-Referenzkurs, täglich):**
  ```
  https://api.statistiken.bundesbank.de/rest/data/BBEX3/D.USD.EUR.BB.AC.000?format=sdmx_csv
  ```
- **Wildcards:** leere Key-Position = alle (z. B. `D..EUR.BB.AC.000`); `+` = ODER
- **Metadaten:** `/metadata/...` für Strukturen/Codelisten
- **Doku:** <https://www.bundesbank.de/de/statistiken/zeitreihen-datenbanken/hilfe-zu-sdmx-webservice>

## Aktualisierung

- Marktdaten täglich, Aggregate/Bilanzstatistik monatlich.
- Revisionen bei Statistikreihen möglich → `asof` mitführen.

## DuckDB-Anbindungsplan

> **Status: umgesetzt** (Issue #3). Code:
> [`pipeline/extract/bundesbank.py`](../../pipeline/extract/bundesbank.py) (duenne
> Huelle um den gemeinsamen [`_sdmx.py`](../../pipeline/extract/_sdmx.py)),
> [`sql/staging/stg_bundesbank.sql`](../../sql/staging/stg_bundesbank.sql). Reihen:
> [`pipeline/config/bundesbank.yml`](../../pipeline/config/bundesbank.yml).
> Aktiv sind zwei Wechselkurse (`BBEX3`), die Umlaufsrendite (`BBSIS`, täglich)
> und der Leistungsbilanzsaldo (`BBFBOPV`, monatlich, Mio. EUR). Bankkredite sind
> noch nicht angebunden.

Siehe [`ARCHITECTURE.md`](../../ARCHITECTURE.md). Konkret:

1. **Extract** `pipeline/extract/bundesbank.py`: je `(flowRef, key)` aus
   `config/bundesbank.yml` SDMX-CSV ziehen → `data/raw/bundesbank/<flow>_<key>/<asof>.csv`.
2. **raw** `read_csv_auto` → `raw_bundesbank_<flow>`.
3. **stg** `sql/staging/stg_bundesbank.sql`: `TIME_PERIOD` normalisieren, Ziel-Schema
   (`source='bundesbank'`).
4. **mart**: in `mart_indicators`.

**Aufwand:** niedrig (API wie EZB, gleiches SDMX-Muster → gemeinsamer Helfer mit
`../ezb-data-portal/` möglich). **Stolperstein:** passende Keys finden; CSV-Spalten
je Dataflow leicht unterschiedlich benannt.

## Quellen

- <https://www.bundesbank.de/de/statistiken>
- <https://statistiken.bundesbank.de/content/991208>
