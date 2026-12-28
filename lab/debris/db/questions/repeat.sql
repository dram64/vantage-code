-- When a piece misses our range once, does it miss again the next day?
WITH in_order AS (
    SELECT norad, made_at, sgp4_held,
           lag(sgp4_held) OVER piece AS held_before,
           made_at - lag(made_at) OVER piece AS since_last
    FROM checked
    WHERE days_ahead = 1
    WINDOW piece AS (PARTITION BY norad ORDER BY made_at)
)
SELECT CASE WHEN held_before THEN 'After a hit' ELSE 'After a miss' END AS last_time,
       count(*) AS checked,
       count(*) FILTER (WHERE NOT sgp4_held) AS missed,
       avg((NOT sgp4_held)::int) AS miss_rate
FROM in_order
WHERE held_before IS NOT NULL
  AND since_last < interval '2 days'
GROUP BY held_before
ORDER BY held_before DESC;
