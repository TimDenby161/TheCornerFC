-- Repeatable. Applied 2026-12-21.
-- 2026-12-21 (owner's request): each manager's nationality, for the flag beside his name on the
-- Managers page. API-Football's /coachs answer already carries it; the coach sync now keeps it.
-- Written by ingest._sync_team_coaches, read by site_clubs.export_managers. Shut to the public key.
create table if not exists coach_nationalities (
    coach_id     int primary key,
    nationality  text not null,
    fetched_at   timestamptz not null default now()
);
alter table coach_nationalities enable row level security;
revoke all on coach_nationalities from anon, authenticated;
