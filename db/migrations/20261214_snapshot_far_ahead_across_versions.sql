-- Repeatable. Applied 2026-12-14, to staging and to production.
-- A second pass of 20261214_snapshot_far_ahead_cleanup.sql (T-142, owner's yes 2026-12-14). The
-- first pass kept the earliest and one a week of the far-ahead snapshots for each model version,
-- and until 2026-11-25 every commit made a new version, so most fixtures' far-ahead rows were
-- spread over many versions and stayed. Nothing reads a far-ahead snapshot by version: P13 to
-- P19, the Model Change Tracker and the line-up record take the last snapshot before kickoff,
-- and P7 takes the earliest of each fixture whatever its version (experiments/prospective/
-- evaluate.py earliest_ahead). So this pass keeps, per fixture (and team) and kickoff time, the
-- earliest snapshot and the newest made in each week before kickoff, across versions.
--
-- As the first pass: only prospective rows made more than 14 days before kickoff are touched,
-- the guards are off inside this transaction only, a stop part way rolls everything back, and
-- the space is made reusable by autovacuum rather than given back to the disk. Run it when no
-- job is running, staging first. On production it deleted about 149k more match rows (856k to
-- 707k) and no line-up rows, whose versions had changed less often.
BEGIN;
SET LOCAL statement_timeout = 0;

ALTER TABLE match_prediction_snapshots DISABLE TRIGGER match_snapshots_guard;
DELETE FROM match_prediction_snapshots m
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id,
               effective_at - greatest(created_at, captured_at) AS ahead,
               row_number() OVER (PARTITION BY fixture_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, effective_at,
                                      floor(extract(epoch FROM effective_at - greatest(created_at, captured_at)) / 604800)
                                  ORDER BY greatest(created_at, captured_at) DESC, snapshot_id DESC) AS week_n
        FROM match_prediction_snapshots
        WHERE source = 'prospective'
    ) ranked
    WHERE ahead > interval '14 days' AND first_n > 1 AND week_n > 1
) gone
WHERE m.snapshot_id = gone.snapshot_id;
ALTER TABLE match_prediction_snapshots ENABLE TRIGGER match_snapshots_guard;

ALTER TABLE lineup_prediction_snapshots DISABLE TRIGGER lineup_prediction_guard;
DELETE FROM lineup_prediction_snapshots l
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id,
               effective_at - greatest(created_at, captured_at) AS ahead,
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at,
                                      floor(extract(epoch FROM effective_at - greatest(created_at, captured_at)) / 604800)
                                  ORDER BY greatest(created_at, captured_at) DESC, snapshot_id DESC) AS week_n
        FROM lineup_prediction_snapshots
        WHERE source = 'prospective'
    ) ranked
    WHERE ahead > interval '14 days' AND first_n > 1 AND week_n > 1
) gone
WHERE l.snapshot_id = gone.snapshot_id;
ALTER TABLE lineup_prediction_snapshots ENABLE TRIGGER lineup_prediction_guard;

COMMIT;
