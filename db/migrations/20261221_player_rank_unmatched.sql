-- Repeatable. Applied 2026-12-21, to staging and to production.
-- Ties at the top of the player lists (owner, 2026-12-21, MC-0089 and MC-0090): since MC-0082 every
-- position's best regular shares the same Ability, and the lists ordered them by name. The owner
-- chose to order players with the same Ability by their rank before the positions' spreads are
-- matched (club strength and stats).
--   players.rank_unmatched   his current-season rank before the spreads are matched, written by
--                            the player ratings (player_ratings.season_model) once this column is
--                            there; read only by the export to order players with the same Ability
-- The model and the export skip the column until it is there, so this can be applied before or
-- after the Python. About 9,000 numerics: well under 1 MB. Nothing here is reachable by the
-- public key (players keeps row level security; the site reads site.players).
BEGIN;
ALTER TABLE public.players ADD COLUMN IF NOT EXISTS rank_unmatched numeric(4,1);
COMMIT;
