-- Staging Destatis: ffcsv (bereits flach) in das Ziel-Schema ueberfuehren.
--
-- Eingang: raw_destatis (indicator_id, asof DATE, time_period TEXT, value DOUBLE)
--          — von build.py je Reihe aus den konfigurierten ffcsv-Spalten geladen.
-- Nutzt die Destatis-Perioden-Makros (sql/staging/_destatis_macros.sql).
--
-- Zeilen mit unbekanntem Periodenformat (Makro liefert NULL) fallen heraus.

CREATE OR REPLACE TABLE stg_destatis AS
SELECT
    indicator_id,
    destatis_period_to_freq(time_period) AS freq,
    destatis_period_to_date(time_period) AS time_period,
    value,
    "asof"
FROM raw_destatis
WHERE
    value IS NOT NULL
    AND destatis_period_to_date(time_period) IS NOT NULL;
