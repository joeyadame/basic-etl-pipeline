-- EIA / ERCOT daily_generation checks and lightweight analysis
-- Purpose: verify pipeline outputs and provide a small analytical SQL layer.

-- 1. Basic sample of the loaded dataset
SELECT *
FROM daily_generation
LIMIT 20;


-- 2. Overall row count and date coverage
SELECT
    COUNT(*) AS row_count,
    COUNT(DISTINCT period) AS distinct_periods,
    MIN(period) AS earliest_entry,
    MAX(period) AS latest_entry
FROM daily_generation;


-- 3. Coverage by fuel type
-- Useful for checking whether one fuel type has unexpectedly sparse coverage.
SELECT
    fueltype,
    COUNT(*) AS row_count,
    COUNT(DISTINCT period) AS distinct_periods,
    MIN(period) AS earliest_entry,
    MAX(period) AS latest_entry
FROM daily_generation
GROUP BY fueltype
ORDER BY fueltype;


-- 4. Required-field sanity check
-- A non-zero result indicates records that should be investigated.
SELECT
    COUNT(*) FILTER (WHERE period IS NULL) AS null_periods,
    COUNT(*) FILTER (WHERE respondent IS NULL) AS null_respondents,
    COUNT(*) FILTER (WHERE fueltype IS NULL) AS null_fueltypes,
    COUNT(*) FILTER (WHERE value IS NULL) AS null_values
FROM daily_generation;


-- 5. Business-key duplicate check
-- Expected key: one observation per period + respondent + fueltype.
SELECT
    period,
    respondent,
    fueltype,
    COUNT(*) AS duplicate_count
FROM daily_generation
GROUP BY period, respondent, fueltype
HAVING COUNT(*) > 1
ORDER BY duplicate_count DESC, period;


-- 6. Business-key integrity cross-check
SELECT
    COUNT(*) AS row_count,
    COUNT(DISTINCT (period, respondent, fueltype)) AS distinct_business_keys,
    COUNT(*) - COUNT(DISTINCT (period, respondent, fueltype)) AS duplicate_key_rows
FROM daily_generation;


-- 7. Cumulative generation by fuel type over time
SELECT
    period,
    fueltype,
    value,
    SUM(value) OVER (
        PARTITION BY fueltype
        ORDER BY period
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_fueltype_generation
FROM daily_generation
ORDER BY period, fueltype;


-- 8. Fuel types ranked by total generation in the loaded snapshot
SELECT
    fueltype,
    SUM(value) AS total_generation,
    RANK() OVER (ORDER BY SUM(value) DESC) AS generation_rank
FROM daily_generation
GROUP BY fueltype
ORDER BY total_generation DESC;


-- 9. Daily generation by fuel type with day-over-day change
-- Aggregates first in case the source contains more than one record per fuel type/day.
WITH daily_fuel_generation AS (
    SELECT
        period,
        fueltype,
        SUM(value) AS daily_generation
    FROM daily_generation
    GROUP BY period, fueltype
)
SELECT
    period,
    fueltype,
    daily_generation,
    LAG(daily_generation) OVER (
        PARTITION BY fueltype
        ORDER BY period
    ) AS prior_day_generation,
    daily_generation - LAG(daily_generation) OVER (
        PARTITION BY fueltype
        ORDER BY period
    ) AS day_over_day_change
FROM daily_fuel_generation
ORDER BY period, fueltype;


-- 10. Largest observed absolute day-over-day changes by fuel type
WITH daily_fuel_generation AS (
    SELECT
        period,
        fueltype,
        SUM(value) AS daily_generation
    FROM daily_generation
    GROUP BY period, fueltype
),
changes AS (
    SELECT
        period,
        fueltype,
        daily_generation,
        LAG(daily_generation) OVER (
            PARTITION BY fueltype
            ORDER BY period
        ) AS prior_day_generation
    FROM daily_fuel_generation
)
SELECT
    period,
    fueltype,
    daily_generation,
    prior_day_generation,
    daily_generation - prior_day_generation AS day_over_day_change
FROM changes
WHERE prior_day_generation IS NOT NULL
ORDER BY ABS(daily_generation - prior_day_generation) DESC
LIMIT 20;

-- 11. Verify full date range daily coverage of all fuel types

WITH next_dates AS (
    SELECT 
        fueltype,
        period AS gap_start,
        LEAD(period) OVER (PARTITION BY fueltype ORDER BY period) AS gap_end
    FROM daily_generation
)
SELECT
    fueltype,
    gap_start + INTERVAL '1 day' AS missing_range_start,
    gap_end - INTERVAL '1 day' AS missing_range_end,
    gap_end::DATE - gap_start::DATE - 1 AS missing_days
FROM 
    next_dates
    WHERE gap_end::DATE - gap_start::DATE > 1;

    -- Database/session context for reproducibility checks
SELECT
    current_database() AS database_name,
    current_schema() AS schema_name,
    current_user AS current_user;