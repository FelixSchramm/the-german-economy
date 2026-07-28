-- Staging ifo: XLSX-Reihen (bereits als (Periode, Wert) geladen) ins Ziel-Schema.
--
-- Eingang: raw_ifo (indicator_id, asof DATE, time_period TEXT, value DOUBLE)
--          — von build.py aus der XLSX je Reihe (Wertspalte) geladen.
-- Nutzt die geteilten deutschen Perioden-Makros (sql/staging/_destatis_macros.sql);
-- ifo-Reihen sind monatlich.

CREATE OR REPLACE TABLE stg_ifo AS
SELECT
    indicator_id,
    destatis_period_to_freq(time_period) AS freq,
    destatis_period_to_date(time_period) AS time_period,
    value,
    "asof"
FROM raw_ifo
WHERE
    value IS NOT NULL
    AND destatis_period_to_date(time_period) IS NOT NULL;
