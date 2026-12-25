-- Staging Bundesbank: SDMX-CSV in das Ziel-Schema ueberfuehren.
--
-- Eingang: raw_bundesbank (indicator_id, asof DATE, time_period TEXT,
--          obs_value DOUBLE) — je Reihe voll spezifiziert.
-- Nutzt die gemeinsamen SDMX-Makros (sql/staging/_sdmx_macros.sql).

CREATE OR REPLACE TABLE stg_bundesbank AS
SELECT
    indicator_id,
    sdmx_period_to_freq(time_period) AS freq,
    sdmx_period_to_date(time_period) AS time_period,
    obs_value AS value,
    "asof"
FROM raw_bundesbank
WHERE obs_value IS NOT NULL;
