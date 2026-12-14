-- Repeatable. Applied 2026-12-14, to staging and to production.
-- Stops the prediction snapshots filling the database (T-142, owner's yes 2026-12-14). Every
-- nightly run snapshots every fixture still to be played, months ahead, and ranks drift a little
-- each day, so a new row is written for each fixture every night: about 80% of the rows in
-- match_prediction_snapshots and lineup_prediction_snapshots were made more than 30 days before
-- kickoff, and nothing reads them but the earliest (P7) and the newest.
--
-- From now on a prospective snapshot made far ahead is skipped when the same fixture (and team),
-- model version and kickoff time already has one captured in the 7 days before it: far ahead
-- means more than 60 days before kickoff for a match (the site shows fixtures up to 60 days ahead
-- with the snapshot behind each one's current prediction, publish/site_matches.py FUTURE_DAYS)
-- and more than 14 days for a line-up (nothing reads a line-up predicted further out). The first
-- snapshot of each version is always written, and everything nearer kickoff is written as before.
-- Done in the database, not in match_snapshots.py or lineup_snapshots.py, because those files
-- are fingerprinted: editing them would start new model versions. A skipped row is like a
-- duplicate the writers already ignore (ON CONFLICT DO NOTHING). Costs one index lookup a row,
-- on the indexes the tables already have, and saves the write.
CREATE OR REPLACE FUNCTION skip_far_ahead_snapshot() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.source <> 'prospective' THEN
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME = 'match_prediction_snapshots' THEN
        IF NEW.effective_at - NEW.captured_at > interval '60 days' AND EXISTS (
            SELECT 1 FROM match_prediction_snapshots s
            WHERE s.fixture_id = NEW.fixture_id
              AND s.captured_at > NEW.captured_at - interval '7 days'
              AND s.model_version_id = NEW.model_version_id
              AND s.source = 'prospective'
              AND s.effective_at = NEW.effective_at) THEN
            RETURN NULL;
        END IF;
    ELSIF TG_TABLE_NAME = 'lineup_prediction_snapshots' THEN
        IF NEW.effective_at - NEW.captured_at > interval '14 days' AND EXISTS (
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
DROP TRIGGER IF EXISTS match_snapshots_far_ahead ON match_prediction_snapshots;
CREATE TRIGGER match_snapshots_far_ahead BEFORE INSERT ON match_prediction_snapshots
FOR EACH ROW EXECUTE FUNCTION skip_far_ahead_snapshot();
DROP TRIGGER IF EXISTS lineup_prediction_far_ahead ON lineup_prediction_snapshots;
CREATE TRIGGER lineup_prediction_far_ahead BEFORE INSERT ON lineup_prediction_snapshots
FOR EACH ROW EXECUTE FUNCTION skip_far_ahead_snapshot();
