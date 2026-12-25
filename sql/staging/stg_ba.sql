-- Staging Bundesagentur fuer Arbeit: JSON-Beobachtungen ins Ziel-Schema.
--
-- Eingang: raw_ba (indicator_id, asof DATE, time_period TEXT, value DOUBLE)
--          — von build.py aus dem konfigurierten records_path entfaltet.
-- Nutzt die geteilten deutschen Perioden-Makros (sql/staging/_destatis_macros.sql):
-- BA-Reihen sind monatlich, Perioden meist ISO (2026-05) oder deutsche Labels.
--
-- Zeilen mit unbekanntem Periodenformat (Makro liefert NULL) fallen heraus.

CREATE OR REPLACE TABLE stg_ba AS
SELECT
    indicator_id,
    destatis_period_to_freq(time_period) AS freq,
    destatis_period_to_date(time_period) AS time_period,
    value,
    "asof"
FROM raw_ba
WHERE
    value IS NOT NULL
    AND destatis_period_to_date(time_period) IS NOT NULL;
