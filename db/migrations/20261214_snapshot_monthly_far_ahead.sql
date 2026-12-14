-- Repeatable. Applied 2026-12-14, to staging and to production.
-- One snapshot a month, not a week, for predictions made more than 60 days before kickoff
-- (T-142, owner's decision 2026-12-14). After the two thinning passes a fixture still kept about
-- 50 snapshots, one a week from up to a year ahead, and nothing reads those weeks: P7 takes the
-- earliest, everything else the last before kickoff.
--
-- 1. The throttle (20261214_snapshot_far_ahead_throttle.sql) now skips a prospective snapshot made
--    more than 60 days before kickoff when its fixture (and team), version and kickoff time have
--    one from the 30 days before it. Matches nearer than 60 days are written every run, as the
--    site needs; line-ups from 60 to 14 days ahead stay one a week.
-- 2. The existing rows are thinned the same way, across versions as the second pass: per fixture
--    (and team) and kickoff time, the earliest snapshot is kept, and of the rows made more than
--    14 days ahead the newest of each week (60 to 14 days ahead) or of each 30 days (further out).
--    Everything made within 14 days of kickoff is left as it is.
--
-- One transaction: the guards are off inside it only, and a stop part way changes nothing. Run it
-- when no job is running, staging first; if the SQL editor loses contact, check before rerunning.
-- On production it left 187k match rows of 707k and 100k line-up rows of 552k; with the two earlier
-- passes the tables went from 1.06M and 647k rows to that on 2026-12-14.
BEGIN;
SET LOCAL statement_timeout = 0;

CREATE OR REPLACE FUNCTION skip_far_ahead_snapshot() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
DECLARE
    ahead interval := NEW.effective_at - NEW.captured_at;
    gap interval;
BEGIN
    IF NEW.source <> 'prospective' THEN
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME = 'match_prediction_snapshots' THEN
        IF ahead > interval '60 days' AND EXISTS (
            SELECT 1 FROM match_prediction_snapshots s
            WHERE s.fixture_id = NEW.fixture_id
              AND s.captured_at > NEW.captured_at - interval '30 days'
              AND s.model_version_id = NEW.model_version_id
              AND s.source = 'prospective'
              AND s.effective_at = NEW.effective_at) THEN
            RETURN NULL;
        END IF;
    ELSIF TG_TABLE_NAME = 'lineup_prediction_snapshots' THEN
        gap := CASE WHEN ahead > interval '60 days' THEN interval '30 days' ELSE interval '7 days' END;
        IF ahead > interval '14 days' AND EXISTS (
            SELECT 1 FROM lineup_prediction_snapshots s
            WHERE s.fixture_id = NEW.fixture_id AND s.team_id = NEW.team_id
              AND s.captured_at > NEW.captured_at - gap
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
               row_number() OVER (PARTITION BY fixture_id, effective_at ORDER BY made, snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, effective_at,
                                      CASE WHEN ahead > interval '60 days'
                                           THEN 'm' || floor(extract(epoch FROM ahead) / 2592000)
                                           ELSE 'w' || floor(extract(epoch FROM ahead) / 604800) END
                                  ORDER BY made DESC, snapshot_id DESC) AS bucket_n
        FROM (SELECT snapshot_id, fixture_id, effective_at, greatest(created_at, captured_at) AS made,
                     effective_at - greatest(created_at, captured_at) AS ahead
              FROM match_prediction_snapshots WHERE source = 'prospective') rows_made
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
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at ORDER BY made, snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at,
                                      CASE WHEN ahead > interval '60 days'
                                           THEN 'm' || floor(extract(epoch FROM ahead) / 2592000)
                                           ELSE 'w' || floor(extract(epoch FROM ahead) / 604800) END
                                  ORDER BY made DESC, snapshot_id DESC) AS bucket_n
        FROM (SELECT snapshot_id, fixture_id, team_id, effective_at, greatest(created_at, captured_at) AS made,
                     effective_at - greatest(created_at, captured_at) AS ahead
              FROM lineup_prediction_snapshots WHERE source = 'prospective') rows_made
    ) ranked
    WHERE ahead > interval '14 days' AND first_n > 1 AND bucket_n > 1
) gone
WHERE l.snapshot_id = gone.snapshot_id;
ALTER TABLE lineup_prediction_snapshots ENABLE TRIGGER lineup_prediction_guard;

COMMIT;
