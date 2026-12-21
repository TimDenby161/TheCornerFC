-- Repeatable. Applied 2026-12-21.
-- 2026-12-21 (owner's request): every job API-Football lists for the managers of the clubs we
-- follow, so the Managers page can rate each manager on his whole career, not just his current
-- club. Filled by ingest.sync_coaches from the /coachs?team= answers it already fetches (no new
-- API calls); read only by the export. Shut to the public key.
create table if not exists coach_careers (
    coach_id    int not null,
    team_id     int not null,
    start       date not null,
    "end"       date,              -- null: the API lists no end (still there, or it never updated)
    coach_name  text,
    team_name   text,
    fetched_at  timestamptz not null default now(),
    primary key (coach_id, team_id, start)
);
alter table coach_careers enable row level security;
revoke all on coach_careers from anon, authenticated;
