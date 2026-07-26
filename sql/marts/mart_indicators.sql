-- Mart: quellenuebergreifende, analysebereite Zeitreihen im langen Format.
--
-- Fuehrt die Staging-Tabellen aller Quellen zusammen und reichert sie mit den
-- Metadaten aus dim_indicator an. Bei Revisionen zeigt der Mart standardmaessig
-- den letzten Stand je (indicator_id, time_period) (hoechstes asof).
--
-- Eingang: stg_eurostat (weitere stg_* je Quelle spaeter per UNION ALL), dim_indicator.

CREATE OR REPLACE TABLE mart_indicators AS
WITH staged AS (
    SELECT
        indicator_id,
        freq,
        time_period,
        value,
        "asof"
    FROM stg_eurostat
    -- Weitere Quellen anfuegen, sobald ihre Staging-Modelle existieren:
    -- UNION ALL SELECT ... FROM stg_ezb
)

SELECT
    dim.source,
    staged.indicator_id,
    dim.indicator_name,
    dim.geo,
    staged.freq,
    staged.time_period,
    staged.value,
    dim.unit,
    dim.adjustment,
    staged."asof",
    dim.source_series_key
FROM staged
INNER JOIN dim_indicator AS dim
    ON staged.indicator_id = dim.indicator_id
-- Bei mehreren Vintages nur den juengsten Stand je Periode behalten.
QUALIFY
    row_number() OVER (
        PARTITION BY staged.indicator_id, staged.time_period
        ORDER BY staged."asof" DESC
    ) = 1;
