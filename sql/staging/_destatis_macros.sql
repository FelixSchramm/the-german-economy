-- Makros zur Normalisierung von Destatis-GENESIS-Perioden.
--
-- GENESIS liefert Perioden je nach Tabelle als ISO-artige Werte (2026, 2026-01,
-- 2026-Q1) oder als deutsche Labels ("1. Vierteljahr 2026", "Januar 2026"). Die
-- Makros decken beide Faelle ab. Bei unbekanntem Format liefern sie NULL, sodass
-- solche Zeilen im Staging herausfallen (statt still falsch gedeutet zu werden).

CREATE OR REPLACE MACRO destatis_month_num(label) AS (
    CASE lower(label)
        WHEN 'januar' THEN 1
        WHEN 'februar' THEN 2
        WHEN 'maerz' THEN 3
        WHEN 'märz' THEN 3
        WHEN 'april' THEN 4
        WHEN 'mai' THEN 5
        WHEN 'juni' THEN 6
        WHEN 'juli' THEN 7
        WHEN 'august' THEN 8
        WHEN 'september' THEN 9
        WHEN 'oktober' THEN 10
        WHEN 'november' THEN 11
        WHEN 'dezember' THEN 12
    END
);

CREATE OR REPLACE MACRO destatis_period_to_freq(period) AS (
    CASE
        WHEN period LIKE '____-__-__' THEN 'D'
        WHEN period LIKE '%-Q_' THEN 'Q'
        WHEN period LIKE '%Vierteljahr%' THEN 'Q'
        WHEN period LIKE '____-__' THEN 'M'
        WHEN destatis_month_num(split_part(period, ' ', 1)) IS NOT NULL THEN 'M'
        WHEN period LIKE '____' THEN 'A'
    END
);

CREATE OR REPLACE MACRO destatis_period_to_date(period) AS (
    CASE
        -- ISO: taeglich
        WHEN period LIKE '____-__-__' THEN cast(strptime(period, '%Y-%m-%d') AS date)
        -- ISO-Quartal: 2026-Q1
        -- Must precede '____-__', which also matches '2026-Q1'.
        WHEN period LIKE '%-Q_'
            THEN make_date(
                cast(substr(period, 1, 4) AS integer),
                (cast(substr(period, 7, 1) AS integer) - 1) * 3 + 1,
                1
            )
        -- ISO: monatlich / jaehrlich
        WHEN period LIKE '____-__' THEN cast(strptime(period, '%Y-%m') AS date)
        WHEN period LIKE '____' THEN make_date(cast(period AS integer), 1, 1)
        -- Deutsches Quartal: "1. Vierteljahr 2026"
        WHEN period LIKE '%Vierteljahr%'
            THEN make_date(
                cast(regexp_extract(period, '(\d{4})', 1) AS integer),
                (cast(substr(period, 1, 1) AS integer) - 1) * 3 + 1,
                1
            )
        -- Deutscher Monat: "Januar 2026"
        WHEN destatis_month_num(split_part(period, ' ', 1)) IS NOT NULL
            THEN make_date(
                cast(regexp_extract(period, '(\d{4})', 1) AS integer),
                destatis_month_num(split_part(period, ' ', 1)),
                1
            )
    END
);
