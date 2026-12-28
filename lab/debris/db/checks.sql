-- Every line must return 0 bad rows.
SELECT 'Every saved prediction was loaded' AS name,
       (SELECT coalesce(sum(abs(r.promised - n.loaded)), 0)
        FROM run r CROSS JOIN LATERAL (SELECT count(*) AS loaded FROM prediction p WHERE p.run_id = r.run_id) n) AS bad,
       (SELECT count(*) FROM prediction) AS looked_at
UNION ALL
SELECT 'Each prediction was made before its moment',
       count(*) FILTER (WHERE p.target_at <= r.made_at), count(*)
FROM prediction p JOIN run r USING (run_id)
UNION ALL
SELECT 'Each answer arrived after its prediction',
       count(*) FILTER (WHERE o.seen_at <= r.made_at), count(*)
FROM score s JOIN run r USING (run_id) JOIN orbit o ON (o.norad, o.epoch) = (s.norad, s.truth_epoch)
UNION ALL
SELECT 'No orbit is dated after we downloaded it',
       count(*) FILTER (WHERE epoch > seen_at + interval '72 minutes'), count(*)
FROM orbit
UNION ALL
SELECT 'No day is missing between runs',
       count(*) FILTER (WHERE gap > interval '36 hours'), count(*)
FROM (SELECT made_at - lag(made_at) OVER (ORDER BY made_at) AS gap FROM run) g
UNION ALL
SELECT 'SQL and Python pick the same answer',
       count(*) FILTER (WHERE m.epoch IS DISTINCT FROM s.truth_epoch), count(*)
FROM (SELECT * FROM matched) m FULL JOIN score s USING (run_id, norad, days_ahead);
