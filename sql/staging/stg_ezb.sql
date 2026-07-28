-- Staging EZB: SDMX-CSV in das Ziel-Schema ueberfuehren.
--
-- Eingang: raw_ezb (indicator_id, asof DATE, time_period TEXT, obs_value DOUBLE)
--          — je Reihe voll spezifiziert (eine Beobachtung je Periode).
-- Nutzt die gemeinsamen SDMX-Makros (sql/staging/_sdmx_macros.sql).

CREATE OR REPLACE TABLE stg_ezb AS
SELECT
    indicator_id,
    sdmx_period_to_freq(time_period) AS freq,
    sdmx_period_to_date(time_period) AS time_period,
    obs_value AS value,
    "asof"
FROM raw_ezb
WHERE obs_value IS NOT NULL;
