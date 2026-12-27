# ZEW-Konjunkturerwartungen (ZEW-Finanzmarkttest)

Vorlaufender Stimmungsindikator aus der Befragung von bis zu ~350
Finanzmarktexpertinnen und -experten zur erwarteten Konjunktur der nächsten
sechs Monate. **Läuft dem ifo tendenziell ~1 Monat voraus.** Erhoben seit
Dezember 1991.

- **Betreiber:** ZEW — Leibniz-Zentrum für Europäische Wirtschaftsforschung, Mannheim
- **Zugriffsart:** **kein offenes API** — Veröffentlichung auf der Website,
  historische Reihen als XLSX/CSV (teils über Spiegel wie IWH)
- **Lizenz:** ZEW-Nutzungsbedingungen (Quellenangabe; Weiterverwendung prüfen)

## Enthaltene Daten (relevante Reihen)

| Reihe | Beschreibung | Frequenz |
|-------|--------------|----------|
| ZEW-Konjunkturerwartungen | Saldo (positiv minus negativ), 6-Monats-Ausblick | monatlich |
| Lageeinschätzung | Einschätzung der aktuellen Lage | monatlich |
| Inflations-/Zinserwartungen | weitere Salden aus dem Finanzmarkttest | monatlich |
| Euroraum-Erwartungen | ZEW-Konjunkturerwartungen für den Euroraum | monatlich |

## Zugriff / Download

- **Themenseite (Kurzlink):** <https://www.zew.de/WS99-1> (leitet weiter auf
  <https://www.zew.de/en/publications/zew-expertises-research-reports/research-reports/business-cycle/zew-financial-market-survey>;
  die frühere Adresse `https://www.zew.de/das-zew/aktuelles/zew-konjunkturerwartungen`
  lieferte am 2026-12-27 HTTP 404).
- **Formate:** XLSX (`konjunktur.xlsx`, Link auf der Themenseite trägt einen
  variablen Query-Parameter `?v=...`)
- **Alternative Spiegel/lange Reihen:** IWH-Konjunkturdaten —
  <https://www.iwh-halle.de/en/research/data-and-analysis/macroeconomic-reports/macro-data-download>
- **Hinweis:** Kein stabiles, dokumentiertes URL-Muster wie bei ifo — der
  aktuelle Datei-Link wird von der Themenseite über den erwarteten Dateinamen
  `konjunktur.xlsx` ermittelt.

## Aktualisierung

- Monatlich, Veröffentlichung meist zur Monatsmitte.
- Salden werden i. d. R. nicht revidiert (Umfragewerte), aber Ausgangswerte prüfen.

## DuckDB-Anbindungsplan

> **Status: umgesetzt und live verifiziert (2026-12-27)** (Issue #7). Code:
> [`pipeline/extract/zew.py`](../../pipeline/extract/zew.py) (wählt eindeutig
> den Link auf `konjunktur.xlsx` relativ zur Weiterleitungs-URL, bricht bei
> fehlendem oder mehrdeutigem Link sowie bei Nicht-XLSX-Antworten ab),
> [`sql/staging/stg_zew.sql`](../../sql/staging/stg_zew.sql). Reihen:
> [`pipeline/config/zew.yml`](../../pipeline/config/zew.yml). XLSX-Lesen via
> openpyxl.
>
> **Live-Prüfung 2026-12-27:** `https://www.zew.de/WS99-1` leitete auf die
> englische Umfrageseite weiter und enthielt genau einen passenden Link
> (`https://ftp.zew.de/pub/zew-docs/div/konjunktur.xlsx?v=1797418256`, 67.026
> Bytes). Das aktive Blatt ist ein Diagramm (`shortterm1 (english heading)`),
> daher liest `zew.yml` explizit Blatt `data` ab Zeile 2. Die Spaltenköpfe
> werden im Build geprüft (`B`: `ZEW Indicator of Economic Sentiment Germany, balances`,
> `C`: `Economic Situation Germany, balances`). Die Abschlusszeile `Mean:` fällt
> im Staging über `destatis_period_to_date(time_period) IS NOT NULL` heraus.
> Ergebnis im Mart: je 421 Monatswerte (`1991-12-01` bis `2026-12-01`); die
> jüngsten Stände stimmen mit der ZEW-Pressemitteilung vom 2026-12-15 überein
> (`zew_erwartungen`: 2026-12 = `24.0`, 2026-11 = `35.6`; `zew_lage`:
> 2026-12 = `-38.1`, 2026-11 = `-33.2`).

Siehe [`ARCHITECTURE.md`](../../ARCHITECTURE.md). Konkret:

1. **Extract** `pipeline/extract/zew.py`: Themenseite (`topic_url`) laden, den
   eindeutigen Link auf `workbook_file` (`konjunktur.xlsx`) gegen die finale URL
   nach Weiterleitung auflösen, ZIP-Signatur prüfen und Datei nach
   `data/raw/zew/<indicator_id>/<asof>.xlsx` ablegen.
2. **raw** openpyxl → `raw_zew` (inkl. Prüfung der Spaltenüberschrift `header`).
3. **stg** `sql/staging/stg_zew.sql`: Perioden zu `DATE`, `indicator_id`
   (`zew_erwartungen`, `zew_lage`), `source='zew'`, Zeile `Mean:` entfällt.
4. **mart**: in `mart_indicators`.

**Aufwand:** mittel-hoch (kein API, kein stabiles URL-Muster → Scraping des
Datei-Links nötig, wartungsintensiver). **Stolperstein:** Link-Extraktion oder
Spaltenprüfung bricht bei Website-/Layout-Umbau; dann greift der manuelle
IWH-Fallback unten.

### Manueller Fallback (IWH)

Es ist **kein automatischer IWH-Fallback** implementiert — die IWH-Downloadseite
dient als manueller Spiegel, wenn `python pipeline/run.py --source zew`
fehlschlägt (z. B. fehlender/mehrdeutiger Link, Nicht-XLSX-Antwort oder geänderte
Spaltenüberschrift):

1. IWH-Downloadseite öffnen:
   <https://www.iwh-halle.de/en/research/data-and-analysis/macroeconomic-reports/macro-data-download>
   (antwortete am 2026-12-27 mit HTTP 200; die dort verlinkte Datei wurde nicht
   automatisiert geprüft).
2. Die aktuelle Arbeitsmappe mit den ZEW-Zeitreihen manuell herunterladen und
   Blattname, Kopfzeile, Datumsspalte sowie die Saldenspalten prüfen — das
   IWH-Layout muss nicht mit `konjunktur.xlsx` übereinstimmen.
3. Die letzten Monatswerte gegen die aktuelle ZEW-Mitteilung abgleichen
   (Konjunkturerwartungen und Lageeinschätzung Deutschland).
4. Bei passendem Layout die Datei als
   `data/raw/zew/zew_erwartungen/<YYYY-MM-DD>.xlsx` und
   `data/raw/zew/zew_lage/<YYYY-MM-DD>.xlsx` ablegen und den Build ohne Abruf
   starten: `python pipeline/run.py --source zew --no-extract`. Weicht das Layout
   ab, entweder `pipeline/config/zew.yml` (`sheet`, `first_data_row`, `time_col`,
   `value_col`, `header`) gezielt in einem PR anpassen oder eine lokal
   angepasste Arbeitsmappe verwenden. Keine heruntergeladenen Rohdaten committen.

## Quellen

- <https://www.zew.de/WS99-1>
- <https://www.zew.de/en/publications/zew-expertises-research-reports/research-reports/business-cycle/zew-financial-market-survey>
- <https://www.iwh-halle.de/en/research/data-and-analysis/macroeconomic-reports/macro-data-download>
