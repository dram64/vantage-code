-- Which pieces are hardest to predict? Group them by the lowest point of their orbit.
WITH banded AS (
    SELECT *,
           CASE WHEN perigee_km < 500 THEN 1
                WHEN perigee_km < 600 THEN 2
                WHEN perigee_km < 700 THEN 3
                WHEN perigee_km < 800 THEN 4
                ELSE 5 END AS band
    FROM checked
    WHERE days_ahead = 1
)
SELECT (ARRAY['Below 500 km', '500 to 600 km', '600 to 700 km', '700 to 800 km', 'Above 800 km'])[band] AS height,
       count(*) AS checked,
       count(DISTINCT norad) AS pieces,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY sgp4_km) AS miss_km
FROM banded
GROUP BY band
ORDER BY band;
