-- Gemeinsame Makros fuer SDMX-Quellen (EZB, Bundesbank).
--
-- SDMX-Perioden kommen in gemischten Frequenzen: taeglich (YYYY-MM-DD),
-- monatlich (YYYY-MM), quartalsweise (YYYY-Qn), jaehrlich (YYYY). Die Makros
-- leiten daraus Frequenz und normalisierten Periodenbeginn (DATE) ab und werden
-- von stg_ezb.sql und stg_bundesbank.sql gemeinsam genutzt.

CREATE OR REPLACE MACRO sdmx_period_to_freq(period) AS (
    CASE
        WHEN period LIKE '____-__-__' THEN 'D'
        WHEN period LIKE '%-Q_' THEN 'Q'
        WHEN period LIKE '____-__' THEN 'M'
        WHEN period LIKE '____' THEN 'A'
    END
);

CREATE OR REPLACE MACRO sdmx_period_to_date(period) AS (
    CASE
        WHEN period LIKE '____-__-__'
            THEN cast(strptime(period, '%Y-%m-%d') AS date)
        WHEN period LIKE '%-Q_'
            THEN make_date(
                cast(substr(period, 1, 4) AS integer),
                (cast(substr(period, 7, 1) AS integer) - 1) * 3 + 1,
                1
            )
        WHEN period LIKE '____-__'
            THEN cast(strptime(period, '%Y-%m') AS date)
        WHEN period LIKE '____'
            THEN make_date(cast(period AS integer), 1, 1)
    END
);
