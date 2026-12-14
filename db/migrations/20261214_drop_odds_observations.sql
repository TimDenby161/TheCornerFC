-- Repeatable. Applied 2026-12-14, to staging and to production.
-- Deletes the history of every bookmaker price change (owner's decision 2026-12-14: odds are kept
-- only to compare the model with the bookmakers, which reads the opening and closing prices in
-- `odds`). The jobs stopped writing odds_observations in commit 52b19e89e (on main since
-- 2026-12-14), so apply this after that commit is live, staging first. Dropping the table frees
-- its disk at once (about 1.2 GB on production), where deleting its rows would not.
--
-- The table refuses UPDATE, DELETE and TRUNCATE (guard_paper_evidence), but not DROP. Old paper
-- decisions keep their odds_observation_id as a bare number: only the reference is dropped, and
-- paper_decisions and paper_outcomes themselves are left as they are.
ALTER TABLE IF EXISTS paper_decisions DROP CONSTRAINT IF EXISTS paper_decisions_odds_observation_id_fkey;
DROP TABLE IF EXISTS odds_observations;
