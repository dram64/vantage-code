-- Every checked one-day prediction: how low the piece flies, how far off we were, and whether our range held.
SELECT round(perigee_km)::int AS height, sgp4_km AS miss, sgp4_held::int AS held
FROM checked
WHERE days_ahead = 1
ORDER BY run_id, norad;
