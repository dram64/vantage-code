-- How fast does a prediction go stale, and does the AI help?
SELECT days_ahead,
       count(*) AS checked,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY sgp4_km) AS standard_km,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY ai_km) AS ai_km,
       avg(sgp4_held::int) AS standard_held,
       avg(ai_held::int) AS ai_held
FROM checked
GROUP BY days_ahead
ORDER BY days_ahead;
