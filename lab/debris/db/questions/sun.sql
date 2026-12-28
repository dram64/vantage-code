-- Do predictions get worse when the Sun is active?
-- Rank every tested day by the Sun's brightness, cut the days into four equal groups, compare the misses.
WITH tested_day AS (
    SELECT DISTINCT (epoch AT TIME ZONE 'UTC')::date - 1 AS day    -- the last full day known at the time
    FROM past_case
    WHERE days_ahead BETWEEN 5 AND 9
),
ranked AS (
    SELECT day, f107, ntile(4) OVER (ORDER BY f107, day) AS quarter
    FROM tested_day
    JOIN space_weather USING (day)
)
SELECT (ARRAY['Quietest quarter of days', 'Quiet', 'Active', 'Most active quarter'])[quarter] AS sun,
       round(min(f107)::numeric) AS from_f107,
       round(max(f107)::numeric) AS to_f107,
       count(DISTINCT day) AS days,
       count(*) AS checked,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY sgp4_km) AS miss_km
FROM ranked
JOIN past_case c ON (c.epoch AT TIME ZONE 'UTC')::date - 1 = ranked.day
WHERE c.days_ahead BETWEEN 5 AND 9
GROUP BY quarter
ORDER BY quarter;
