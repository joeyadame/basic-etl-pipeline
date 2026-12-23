-- Run these read-only queries in the Lakebase SQL editor after a successful load.
-- The table has one row per day, respondent and fuel. Values are signed.

-- 1. Which fuels supplied the most net generation each month?
-- The latest month may still be in progress. Shares use the signed monthly total.
WITH monthly AS (
    SELECT
        date_trunc('month', period)::date AS month_start,
        respondent,
        fueltype,
        SUM(value) AS generation
    FROM daily_generation
    GROUP BY 1, 2, 3
)
SELECT
    month_start,
    respondent,
    fueltype,
    generation,
    ROUND(100.0 * generation / NULLIF(SUM(generation) OVER month_group, 0), 2)
        AS share_pct,
    RANK() OVER (month_group ORDER BY generation DESC) AS generation_rank
FROM monthly
WINDOW month_group AS (PARTITION BY month_start, respondent)
ORDER BY month_start DESC, respondent, generation_rank, fueltype;


-- 2. How does generation accumulate for each fuel within the reported year?
SELECT
    period::date AS day,
    respondent,
    fueltype,
    value AS generation,
    SUM(value) OVER (
        PARTITION BY respondent, fueltype, date_trunc('year', period)
        ORDER BY period
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS year_to_date_generation
FROM daily_generation
ORDER BY respondent, fueltype, period;


-- 3. What were the 20 largest changes between consecutive calendar days?
-- LAG alone would silently compare across missing days.
WITH observations AS (
    SELECT
        period::date AS day,
        respondent,
        fueltype,
        value,
        LAG(period::date) OVER series AS previous_day,
        LAG(value) OVER series AS previous_value
    FROM daily_generation
    WINDOW series AS (PARTITION BY respondent, fueltype ORDER BY period)
)
SELECT
    day,
    respondent,
    fueltype,
    value AS generation,
    previous_value,
    value - previous_value AS daily_change
FROM observations
WHERE day - previous_day = 1
ORDER BY ABS(value - previous_value) DESC, day, respondent, fueltype
LIMIT 20;
