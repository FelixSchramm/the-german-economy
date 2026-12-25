-- Mart: quellenuebergreifende, analysebereite Zeitreihen im langen Format.
--
-- Liest die View stg_all (von build.py als UNION ALL ueber alle vorhandenen
-- stg_*-Tabellen erzeugt) und reichert sie mit den Metadaten aus dim_indicator
-- an. Bei Revisionen zeigt der Mart den letzten Stand je (indicator_id,
-- time_period) (hoechstes asof).
--
-- Eingang: stg_all (indicator_id, freq, time_period, value, asof), dim_indicator.
--
-- build.check_staging rejects duplicate metadata keys, unknown keys and same-vintage
-- conflicts beforehand, so the INNER JOIN does not fan out and neither it nor the
-- ranking below drops conflicting evidence.

CREATE OR REPLACE TABLE mart_indicators AS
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
FROM stg_all AS staged
INNER JOIN dim_indicator AS dim
    ON staged.indicator_id = dim.indicator_id
-- Bei mehreren Vintages nur den juengsten Stand je Periode behalten.
QUALIFY
    row_number() OVER (
        PARTITION BY staged.indicator_id, staged.time_period
        ORDER BY staged."asof" DESC
    ) = 1;
