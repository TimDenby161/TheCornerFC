-- Repeatable. Applied 2026-12-14, to staging and to production.
-- Thins the prediction snapshots made long before kickoff (T-142, owner's yes 2026-12-14), the
-- rows 20261214_snapshot_far_ahead_throttle.sql stops writing from now on: apply that one first.
-- On production it deleted 202k of 1.06M match and 96k of 647k line-up rows (about 0.5 GB):
-- less than the 2 GB estimated beforehand, because until 2026-11-25 every commit made a new model
-- version, and the earliest and weekly rows are kept for each version.
--
-- A prospective snapshot made more than 14 days before its kickoff is deleted unless it is
-- (a) the earliest of its fixture (and team), model version and kickoff time, which is what P7
-- reads, or (b) the newest of those made in the same week before kickoff, so one a week is kept
-- and the newest snapshot of every fixture always stays (the site's match detail reads it).
-- Everything made within 14 days of kickoff, and every late observation and reconstruction, is
-- left as it is: the evaluations and the site read the last snapshot before kickoff.
--
-- The tables refuse DELETE (guard_match_snapshot, guard_lineup_snapshot), so each guard is
-- switched off for this transaction only and back on before it ends; the jobs' inserts wait for
-- it. Run it when no job is running (not on a match-day afternoon), staging first. If the SQL
-- editor stops it part way, the transaction is rolled back and nothing has changed. Deleting
-- does not shrink the files: autovacuum makes the space reusable, so the tables stop growing for
-- months; giving the disk back needs VACUUM FULL, a separate decision.
BEGIN;
SET LOCAL statement_timeout = 0;

ALTER TABLE match_prediction_snapshots DISABLE TRIGGER match_snapshots_guard;
DELETE FROM match_prediction_snapshots m
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id,
               effective_at - greatest(created_at, captured_at) AS ahead,
               row_number() OVER (PARTITION BY fixture_id, model_version_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, model_version_id, effective_at,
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
               row_number() OVER (PARTITION BY fixture_id, team_id, model_version_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, team_id, model_version_id, effective_at,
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
