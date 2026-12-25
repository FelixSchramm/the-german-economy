-- Dimension der Indikatoren: Metadaten je indicator_id.
--
-- Eingang: seed_indicator — von build.py aus den Quell-Konfigurationen
--          (z. B. pipeline/config/eurostat.yml) registriert.
-- Ausgang: dim_indicator (stabile Metadaten, quellenuebergreifend).

CREATE OR REPLACE TABLE dim_indicator AS
SELECT
    indicator_id,
    source,
    indicator_name,
    geo,
    unit,
    adjustment,
    source_series_key,
    update_rhythm,
    description
FROM seed_indicator;
