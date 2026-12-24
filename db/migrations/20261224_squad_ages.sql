-- Repeatable. NOT YET APPLIED (write the date here once it has been).
-- The age each club's squad list gives a player (/players/squads, fetched every night already), kept
-- because API-Football has no usable birth date for many academy and non-league players: without one
-- the Club Planner can't tell whether he counts on a squad list (owner's decision 2026-12-24). Only
-- the export reads it (export_birth_years); no rating or prediction does. The jobs run with or
-- without the column, so it can be applied before or after the code that fills it. No new rows, no
-- API calls, about 2 bytes a player. The table stays shut to the public key (row level security on).
-- Also in db/schema.sql.
ALTER TABLE public.team_squads ADD COLUMN IF NOT EXISTS age smallint;
