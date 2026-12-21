-- Repeatable. Applied 2026-12-21.
-- 2026-12-21 (owner's request): when the coach sync last asked API-Football (/coachs?team=)
-- about each club and national team, so a team whose answer names no current coach (most youth
-- sides, some clubs) is asked again a week later, as every other team, instead of every night.
-- Written and read only by ingest._sync_team_coaches. Shut to the public key.
create table if not exists coach_checks (
    team_id     int primary key,
    checked_at  timestamptz not null
);
alter table coach_checks enable row level security;
revoke all on coach_checks from anon, authenticated;
