-- Repeatable. Waiting for the owner: staging first, then production, when no job is running.
-- The far-ahead throttle holds across model versions (T-142, checked on production 2026-12-22).
-- After 20261214_snapshot_monthly_far_ahead.sql the snapshot tables still took about 140 MB of
-- rows a week: each change to a model file makes a new version id (5 match versions from 14 to 22
-- December), and the throttle looked for a recent snapshot of the same version, so every new
-- version wrote a row for each of the ~4,600 fixtures more than 60 days away (and ~3,400 line-up
-- rows), about 20 MB a time, for predictions nothing reads: P7 takes each fixture's earliest
-- snapshot, whatever its version, and the site, the evaluations, P13 to P19, the tracker and the
-- line-up record take the last before kickoff.
--
-- 1. The throttle: more than 60 days before kickoff, a prospective snapshot is skipped when the
--    same model (model_versions.version_name, so formation-minutes and start-model line-ups and
--    the national models each keep their own), fixture (and team) and kickoff time has one from
--    the 30 days before it, whatever its version. Nearer kickoff nothing changes: matches within
--    60 days every run (the site), line-ups 60 to 14 days ahead one a week per version, then
--    every run.
-- 2. The rows made far ahead since 2026-12-14 are thinned as the monthly pass did, per model:
--    per fixture (and team), model and kickoff time, the earliest is kept, and of the rows made
--    more than 14 days ahead the newest of each week (60 to 14 days ahead) or of each 30 days
--    (further out). Everything made within 14 days of kickoff is left as it is. On production on
--    2026-12-22 that was 50.6k match and 23.1k line-up rows, about 110 MB of row data.
--
-- One transaction: the guards are off inside it only, and a stop part way changes nothing.
-- Deleting frees space inside the tables for new rows; it does not shrink the database. If the
-- SQL editor loses contact, check before rerunning (a rerun deletes nothing more).
BEGIN;
SET LOCAL statement_timeout = 0;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION skip_far_ahead_snapshot() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    ahead interval := NEW.effective_at - NEW.captured_at;
    model text;
BEGIN
    IF NEW.source <> 'prospective' THEN
        RETURN NEW;
    END IF;
    IF ahead > interval '60 days' THEN
        SELECT v.version_name INTO model FROM model_versions v WHERE v.model_version_id = NEW.model_version_id;
    END IF;
    IF TG_TABLE_NAME = 'match_prediction_snapshots' THEN
        IF ahead > interval '60 days' AND EXISTS (
            SELECT 1 FROM match_prediction_snapshots s
            JOIN model_versions v ON v.model_version_id = s.model_version_id
            WHERE s.fixture_id = NEW.fixture_id
              AND s.captured_at > NEW.captured_at - interval '30 days'
              AND v.version_name IS NOT DISTINCT FROM model
              AND s.source = 'prospective'
              AND s.effective_at = NEW.effective_at) THEN
            RETURN NULL;
        END IF;
    ELSIF TG_TABLE_NAME = 'lineup_prediction_snapshots' THEN
        IF ahead > interval '60 days' AND EXISTS (
            SELECT 1 FROM lineup_prediction_snapshots s
            JOIN model_versions v ON v.model_version_id = s.model_version_id
            WHERE s.fixture_id = NEW.fixture_id AND s.team_id = NEW.team_id
              AND s.captured_at > NEW.captured_at - interval '30 days'
              AND v.version_name IS NOT DISTINCT FROM model
              AND s.source = 'prospective'
              AND s.effective_at = NEW.effective_at) THEN
            RETURN NULL;
        END IF;
        IF ahead > interval '14 days' AND ahead <= interval '60 days' AND EXISTS (
            SELECT 1 FROM lineup_prediction_snapshots s
            WHERE s.fixture_id = NEW.fixture_id AND s.team_id = NEW.team_id
              AND s.captured_at > NEW.captured_at - interval '7 days'
              AND s.model_version_id = NEW.model_version_id
              AND s.source = 'prospective'
              AND s.effective_at = NEW.effective_at) THEN
            RETURN NULL;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION skip_far_ahead_snapshot() FROM PUBLIC;

ALTER TABLE match_prediction_snapshots DISABLE TRIGGER match_snapshots_guard;
DELETE FROM match_prediction_snapshots m
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id, ahead,
               row_number() OVER (PARTITION BY fixture_id, model, effective_at ORDER BY made, snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, model, effective_at,
                                      CASE WHEN ahead > interval '60 days'
                                           THEN 'm' || floor(extract(epoch FROM ahead) / 2592000)
                                           ELSE 'w' || floor(extract(epoch FROM ahead) / 604800) END
                                  ORDER BY made DESC, snapshot_id DESC) AS bucket_n
        FROM (SELECT s.snapshot_id, s.fixture_id, s.effective_at, v.version_name AS model,
                     greatest(s.created_at, s.captured_at) AS made,
                     s.effective_at - greatest(s.created_at, s.captured_at) AS ahead
              FROM match_prediction_snapshots s
              LEFT JOIN model_versions v ON v.model_version_id = s.model_version_id
              WHERE s.source = 'prospective') rows_made
    ) ranked
    WHERE ahead > interval '14 days' AND first_n > 1 AND bucket_n > 1
) gone
WHERE m.snapshot_id = gone.snapshot_id;
ALTER TABLE match_prediction_snapshots ENABLE TRIGGER match_snapshots_guard;

ALTER TABLE lineup_prediction_snapshots DISABLE TRIGGER lineup_prediction_guard;
DELETE FROM lineup_prediction_snapshots l
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id, ahead,
               row_number() OVER (PARTITION BY fixture_id, team_id, model, effective_at ORDER BY made, snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, team_id, model, effective_at,
                                      CASE WHEN ahead > interval '60 days'
                                           THEN 'm' || floor(extract(epoch FROM ahead) / 2592000)
                                           ELSE 'w' || floor(extract(epoch FROM ahead) / 604800) END
                                  ORDER BY made DESC, snapshot_id DESC) AS bucket_n
        FROM (SELECT s.snapshot_id, s.fixture_id, s.team_id, s.effective_at, v.version_name AS model,
                     greatest(s.created_at, s.captured_at) AS made,
                     s.effective_at - greatest(s.created_at, s.captured_at) AS ahead
              FROM lineup_prediction_snapshots s
              LEFT JOIN model_versions v ON v.model_version_id = s.model_version_id
              WHERE s.source = 'prospective') rows_made
    ) ranked
    WHERE ahead > interval '14 days' AND first_n > 1 AND bucket_n > 1
) gone
WHERE l.snapshot_id = gone.snapshot_id;
ALTER TABLE lineup_prediction_snapshots ENABLE TRIGGER lineup_prediction_guard;

COMMIT;
