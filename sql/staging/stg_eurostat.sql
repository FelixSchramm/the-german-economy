-- Staging Eurostat: JSON-stat-Wuerfel zu langem Format auffalten.
--
-- Voraussetzung: In jeder Reihe variiert nur die Dimension "time" (alle anderen
-- Dimensionen sind per Konfiguration auf eine Kategorie gepinnt, size == 1).
-- Dadurch gilt: flacher Index in "value" == Index in "time.category.index".
-- Diese Invariante prueft build.py vor dem Lauf.
--
-- Eingang: raw_eurostat (indicator_id, asof DATE, js JSON) — eine Zeile je Reihe.
-- Ausgang: stg_eurostat im Ziel-Schema (langes Format).

CREATE OR REPLACE TABLE stg_eurostat AS
WITH src AS (
    SELECT
        indicator_id,
        "asof",
        js
    FROM raw_eurostat
),

-- Zeitkategorien: Label (z. B. "2026-01") und ihr numerischer Index.
time_index AS (
    SELECT
        src.indicator_id,
        src."asof",
        t.time_label,
        cast(
            json_extract_string(
                src.js,
                '$.dimension.time.category.index."' || t.time_label || '"'
            ) AS INTEGER
        ) AS time_idx
    FROM src,
        unnest(json_keys(src.js -> '$.dimension.time.category.index')) AS t (time_label)
),

-- Werte: flacher Index (Objekt-Schluessel) und Messwert; "value" ist duennbesetzt.
values_long AS (
    SELECT
        src.indicator_id,
        src."asof",
        cast(v.flat_key AS INTEGER) AS flat_idx,
        try_cast(
            json_extract_string(src.js, '$.value."' || v.flat_key || '"') AS DOUBLE
        ) AS value
    FROM src,
        unnest(json_keys(src.js -> '$.value')) AS v (flat_key)
)

SELECT
    ti.indicator_id,
    -- Frequenz aus dem Perioden-Label ableiten (M/Q/A).
    CASE
        WHEN ti.time_label LIKE '%-Q_' THEN 'Q'
        WHEN ti.time_label LIKE '____-__' THEN 'M'
        WHEN ti.time_label LIKE '____' THEN 'A'
    END AS freq,
    -- Periodenbeginn als DATE normalisieren.
    CASE
        WHEN ti.time_label LIKE '%-Q_'
            THEN make_date(
                cast(substr(ti.time_label, 1, 4) AS INTEGER),
                (cast(substr(ti.time_label, 7, 1) AS INTEGER) - 1) * 3 + 1,
                1
            )
        WHEN ti.time_label LIKE '____-__'
            THEN cast(strptime(ti.time_label, '%Y-%m') AS DATE)
        WHEN ti.time_label LIKE '____'
            THEN make_date(cast(ti.time_label AS INTEGER), 1, 1)
    END AS time_period,
    vl.value,
    ti."asof"
FROM time_index AS ti
INNER JOIN values_long AS vl
    ON
        ti.indicator_id = vl.indicator_id
        AND ti."asof" = vl."asof"
        AND ti.time_idx = vl.flat_idx
WHERE vl.value IS NOT NULL;
