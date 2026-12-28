-- For every saved prediction, find the later orbit closest to its target time, within 12 hours.
SELECT p.run_id, p.norad, p.days_ahead, truth.epoch
FROM prediction p
JOIN run r USING (run_id)
CROSS JOIN LATERAL (
    SELECT o.epoch
    FROM orbit o
    WHERE o.norad = p.norad
      AND o.epoch BETWEEN p.target_at - interval '12 hours' AND p.target_at + interval '12 hours'
      AND o.seen_at > r.made_at
      AND o.epoch > p.orbit_epoch
    ORDER BY abs(extract(epoch FROM o.epoch - p.target_at))
    LIMIT 1
) truth
WHERE p.target_at <= (SELECT max(seen_at) FROM orbit)
