-- The Corner FC schema for API-Football data (Supabase / Postgres).
-- Builds a new, empty database in one run (staging was made this way on 2026-10-12). It is NOT
-- for running again on a database that already has it: later sections change what earlier
-- ones create (a view's columns, a function's return type), so a second run stops with an
-- error. Change an existing database with the one migration it lacks (db/migrations/).

create table if not exists leagues (
    league_id     int primary key,
    name          text not null,
    type          text,
    country       text,
    country_code  text,
    logo          text,
    updated_at    timestamptz not null default now()
);

create table if not exists league_seasons (
    league_id   int not null references leagues(league_id),
    season      int not null,
    start_date  date,
    end_date    date,
    is_current  boolean,
    coverage    jsonb,
    updated_at  timestamptz not null default now(),
    primary key (league_id, season)
);

create table if not exists venues (
    venue_id  int primary key,
    name      text,
    address   text,
    city      text,
    capacity  int,
    surface   text,
    image     text,
    updated_at timestamptz not null default now()
);

create table if not exists teams (
    team_id   int primary key,
    name      text not null,
    code      text,
    country   text,
    founded   int,
    national  boolean,
    logo      text,
    venue_id  int references venues(venue_id),
    updated_at timestamptz not null default now()
);

-- Which teams took part in which league season
create table if not exists team_seasons (
    team_id    int not null references teams(team_id),
    league_id  int not null references leagues(league_id),
    season     int not null,
    primary key (team_id, league_id, season)
);

create table if not exists fixtures (
    fixture_id     int primary key,
    league_id      int not null references leagues(league_id),
    season         int not null,
    round          text,
    kickoff        timestamptz,
    referee        text,
    venue_id       int,
    venue_name     text,
    venue_city     text,
    status_short   text,
    status_long    text,
    elapsed        int,
    home_team_id   int not null references teams(team_id),
    away_team_id   int not null references teams(team_id),
    home_goals     int,
    away_goals     int,
    ht_home        int,
    ht_away        int,
    ft_home        int,
    ft_away        int,
    et_home        int,
    et_away        int,
    pen_home       int,
    pen_away       int,
    home_winner    boolean,
    away_winner    boolean,
    stats_fetched_at timestamptz,
    updated_at     timestamptz not null default now()
);
create index if not exists fixtures_league_season_idx on fixtures (league_id, season);
create index if not exists fixtures_kickoff_idx on fixtures (kickoff);
create index if not exists fixtures_home_idx on fixtures (home_team_id);
create index if not exists fixtures_away_idx on fixtures (away_team_id);

-- One row per team per fixture
create table if not exists fixture_team_stats (
    fixture_id         int not null references fixtures(fixture_id) on delete cascade,
    team_id            int not null references teams(team_id),
    is_home            boolean,
    shots_on_goal      int,
    shots_off_goal     int,
    total_shots        int,
    blocked_shots      int,
    shots_inside_box   int,
    shots_outside_box  int,
    fouls              int,
    corners            int,
    offsides           int,
    possession_pct     numeric(5,2),
    yellow_cards       int,
    red_cards          int,
    goalkeeper_saves   int,
    passes_total       int,
    passes_accurate    int,
    passes_pct         numeric(5,2),
    expected_goals     numeric(6,2),
    goals_prevented    numeric(6,2),
    raw                jsonb,
    updated_at         timestamptz not null default now(),
    primary key (fixture_id, team_id)
);

create table if not exists standings (
    league_id       int not null references leagues(league_id),
    season          int not null,
    group_name      text not null,
    team_id         int not null references teams(team_id),
    rank            int,
    points          int,
    goal_diff       int,
    form            text,
    status          text,
    description     text,
    played          int,
    win             int,
    draw            int,
    lose            int,
    goals_for       int,
    goals_against   int,
    home_played     int,
    home_win        int,
    home_draw       int,
    home_lose       int,
    home_goals_for  int,
    home_goals_against int,
    away_played     int,
    away_win        int,
    away_draw       int,
    away_lose       int,
    away_goals_for  int,
    away_goals_against int,
    api_updated_at  timestamptz,
    updated_at      timestamptz not null default now(),
    primary key (league_id, season, group_name, team_id)
);

create table if not exists bookmakers (
    bookmaker_id  int primary key,
    name          text not null
);

create table if not exists bet_types (
    bet_id  int primary key,
    name    text not null
);

-- Latest pre-match price per fixture / bookmaker / market / selection.
-- API-Football only serves odds ~1-14 days before kickoff, so run the odds sync regularly.
create table if not exists odds (
    fixture_id      int not null,
    bookmaker_id    int not null references bookmakers(bookmaker_id),
    bet_id          int not null references bet_types(bet_id),
    selection       text not null,
    odd             numeric(10,3),
    api_updated_at  timestamptz,
    updated_at      timestamptz not null default now(),
    primary key (fixture_id, bookmaker_id, bet_id, selection)
);
create index if not exists odds_fixture_idx on odds (fixture_id);
-- Opening price (first time seen). `odd` stops updating at kickoff, so it's the closing price.
alter table odds add column if not exists first_odd numeric(10,3);
alter table odds add column if not exists first_seen_at timestamptz;
update odds set first_odd = odd, first_seen_at = updated_at where first_odd is null;

-- Players (config.PLAYER_LEAGUES) and their per-season stats from API-Football /players
create table if not exists players (
    player_id    int primary key,
    name         text not null,
    firstname    text,
    lastname     text,
    birth_date   date,
    nationality  text,
    updated_at   timestamptz not null default now()
);
-- Height, weight and the photo link were stored and never read (audit D8): gone 2026-10-08
-- (db/migrations/20261008_drop_unused_person_fields.sql, applied 2026-10-09)
alter table players drop column if exists height_cm, drop column if exists weight_kg, drop column if exists photo;

-- One row per player per team per league season (a mid-season transfer gives two rows)
create table if not exists player_seasons (
    player_id           int not null references players(player_id),
    team_id             int not null,
    league_id           int not null,
    season              int not null,
    position            text,
    shirt_number        int,
    appearances         int,
    starts              int,
    minutes             int,
    rating              numeric(5,3),
    captain             boolean,
    subbed_in           int,
    subbed_out          int,
    bench               int,
    goals               int,
    assists             int,
    goals_conceded      int,
    saves               int,
    shots               int,
    shots_on            int,
    passes              int,
    key_passes          int,
    pass_accuracy       int,
    tackles             int,
    blocks              int,
    interceptions       int,
    duels               int,
    duels_won           int,
    dribbles            int,
    dribbles_won        int,
    dribbled_past       int,
    fouls_drawn         int,
    fouls_committed     int,
    yellow_cards        int,
    yellow_red_cards    int,
    red_cards           int,
    penalties_won       int,
    penalties_committed int,
    penalties_scored    int,
    penalties_missed    int,
    penalties_saved     int,
    updated_at          timestamptz not null default now(),
    primary key (player_id, team_id, league_id, season)
);
create index if not exists player_seasons_team_idx on player_seasons (team_id, season);

-- Players listed as missing or doubtful for a fixture (API-Football /injuries)
create table if not exists injuries (
    fixture_id   int not null,
    player_id    int not null,
    team_id      int not null,
    league_id    int,
    season       int,
    type         text,     -- 'Missing Fixture' or 'Questionable'
    reason       text,     -- e.g. 'Hamstring Injury', 'Suspended'
    updated_at   timestamptz not null default now(),
    primary key (fixture_id, player_id)
);
create index if not exists injuries_team_idx on injuries (team_id, fixture_id);

-- Who played in each match and for how long (config.INJURY_MODEL_LEAGUES only), from the
-- player block of /fixtures?ids=. Only players with minutes are stored.
create table if not exists fixture_players (
    fixture_id  int not null,
    team_id     int not null,
    player_id   int not null,
    minutes     smallint not null,
    started     boolean,
    position    text,          -- G / D / M / F
    rating      numeric(3,1),
    primary key (fixture_id, player_id)
);
create index if not exists fixture_players_team_idx on fixture_players (team_id, fixture_id);
-- Per-match stat line (smallint; nulls take no space)
alter table fixture_players add column if not exists goals smallint;
alter table fixture_players add column if not exists assists smallint;
alter table fixture_players add column if not exists shots smallint;
alter table fixture_players add column if not exists shots_on smallint;
alter table fixture_players add column if not exists key_passes smallint;
alter table fixture_players add column if not exists passes smallint;
alter table fixture_players add column if not exists passes_accurate smallint;
alter table fixture_players add column if not exists tackles smallint;
alter table fixture_players add column if not exists interceptions smallint;
alter table fixture_players add column if not exists blocks smallint;
alter table fixture_players add column if not exists duels smallint;
alter table fixture_players add column if not exists duels_won smallint;
alter table fixture_players add column if not exists dribbles smallint;
alter table fixture_players add column if not exists dribbles_won smallint;
alter table fixture_players add column if not exists fouls_committed smallint;
alter table fixture_players add column if not exists fouls_drawn smallint;
alter table fixture_players add column if not exists yellow_cards smallint;
alter table fixture_players add column if not exists red_cards smallint;
alter table fixture_players add column if not exists saves smallint;
alter table fixture_players add column if not exists goals_conceded smallint;
alter table fixture_players add column if not exists penalties_saved smallint;
alter table fixture_players add column if not exists dribbled_past smallint;        -- times an opponent dribbled past him
alter table fixture_players add column if not exists penalties_committed smallint;
alter table fixture_players add column if not exists penalties_won smallint;      -- fantasy v1.5 penalty takers
alter table fixture_players add column if not exists penalties_scored smallint;
alter table fixture_players add column if not exists penalties_missed smallint;
-- Starting position from the line-up: grid "row:col" and the role derived from it with the
-- formation (positions.py), e.g. 'LB', 'DM', 'RW'. Null for substitutes.
alter table fixture_players add column if not exists grid text;
alter table fixture_players add column if not exists role text;
create table if not exists fixture_formations (
    fixture_id  int not null,
    team_id     int not null,
    formation   text,
    primary key (fixture_id, team_id)
);
alter table fixture_formations add column if not exists coach_id int;   -- the manager on the line-up
-- Starting XIs for cup and European matches of clubs in the per-match player leagues
-- (ingest.sync_cup_lineups): who started where, for the club page's formations and starts.
-- Kept apart from fixture_players so the player ratings stay league-only.
create table if not exists fixture_lineups (
    fixture_id  int not null,
    team_id     int not null,
    player_id   int not null,
    grid        text,
    role        text,
    primary key (fixture_id, player_id)
);
-- Each club's home kit colours (hex, no #) from its latest home line-up, for the club page pitch
create table if not exists team_colors (
    team_id     int primary key,
    fixture_id  int not null,
    kickoff     timestamptz not null,
    shirt       text,
    number      text
);
-- Each club's and national team's current manager (/coachs?team=, ingest.sync_coaches and
-- sync_national_coaches) and when he started there
create table if not exists team_coaches (
    team_id     int primary key,
    coach_id    int,
    name        text,
    since       date,
    fetched_at  timestamptz not null default now()
);
alter table team_coaches drop column if exists photo;   -- never read (audit D8), as above
-- Player rank (0-100) going into each match, from matches before it (player_ratings.py).
-- Its own table, rebuilt with truncate + copy, so fixture_players isn't rewritten nightly.
-- No key or index: it's only ever rebuilt in full, and an index would double its size.
create table if not exists fixture_player_ranks (
    fixture_id   int not null,
    player_id    int not null,
    player_rank  numeric(4,1)
);
alter table fixture_player_ranks drop constraint if exists fixture_player_ranks_pkey;
alter table fixture_players drop column if exists player_rank;
alter table fixtures add column if not exists players_fetched_at timestamptz;

-- Clubs each player was at, by season, in any league (/players/teams). Used to name the club
-- (and its level) for seasons with no minutes in the player-data leagues.
create table if not exists player_career_teams (
    player_id  int not null,
    season     int not null,
    team_id    int not null,
    primary key (player_id, season, team_id)
);

-- Current squads of the clubs in the per-match player leagues (/players/squads?team=, nightly):
-- a player's club on the site, and squad members are listed whatever their minutes
create table if not exists team_squads (
    team_id     int not null,
    player_id   int not null,
    fetched_at  timestamptz not null default now(),
    primary key (team_id, player_id)
);
create index if not exists team_squads_player_idx on team_squads (player_id);

-- How good each player would be in each outfield position group now (player_ratings.py,
-- rebuilt on every run): his recent stats scored as that position, against its players
create table if not exists player_position_ranks (
    player_id      int not null,
    role_group     text not null,       -- CB FB WB DM CM AM W ST
    position_rank  numeric(4,1),
    primary key (player_id, role_group)
);

-- Each player's next seasons (player_ratings.py, rebuilt on every run): his current rank
-- moved along the age curve for his position
create table if not exists player_projected_ranks (
    player_id       int not null,
    season          int not null,
    projected_rank  numeric(4,1),
    primary key (player_id, season)
);

-- Hand corrections to player details from API-Football (which the nightly sync would
-- overwrite on players itself); applied when the site data is exported
create table if not exists player_overrides (
    player_id    int primary key,
    nationality  text              -- null: keep API-Football's
);

-- Latest current-club check (/players/squads) of a player who hasn't played this season
-- (ingest.check_retired): one made after his last season finding no club marks him retired
create table if not exists player_career_checks (
    player_id   int primary key,
    season      int not null,              -- the current season when checked
    team_id     int,                       -- a club whose squad he's in; null: none
    checked_at  timestamptz not null default now()
);
alter table player_career_checks add column if not exists team_id int;

-- Player rank for each season: minutes-weighted average of his rank after each match that
-- season (player_ratings.py, rebuilt on every run)
create table if not exists player_season_ranks (
    player_id    int not null,
    season       int not null,
    season_rank  numeric(4,1),
    minutes      int,
    primary key (player_id, season)
);
-- for a gap season (minutes = 0): the club he was at, from player_career_teams
alter table player_season_ranks add column if not exists team_id int;

-- Team ratings per fixture from player ranks (player_ratings.py), all as known before kickoff
create table if not exists fixture_team_ratings (
    fixture_id           int not null,
    team_id              int not null,
    predicted_xi_rating  numeric(5,2),   -- average rank of the predicted XI
    predicted_xi_size    smallint,
    recent_xi_rating     numeric(5,2),   -- average rank of the XIs started in the last 5 matches
    actual_xi_rating     numeric(5,2),   -- average rank of the XI that started (finished matches)
    primary key (fixture_id, team_id)
);
-- The same averages by line (GK, DEF, MID, FWD), for the XI that started and the predicted XI.
-- A starter's line is the role he started in (LM/RM count as MID, LW/RW as FWD).
alter table fixture_team_ratings add column if not exists actual_gk  numeric(5,2);
alter table fixture_team_ratings add column if not exists actual_def numeric(5,2);
alter table fixture_team_ratings add column if not exists actual_mid numeric(5,2);
alter table fixture_team_ratings add column if not exists actual_fwd numeric(5,2);
alter table fixture_team_ratings add column if not exists predicted_gk  numeric(5,2);
alter table fixture_team_ratings add column if not exists predicted_def numeric(5,2);
alter table fixture_team_ratings add column if not exists predicted_mid numeric(5,2);
alter table fixture_team_ratings add column if not exists predicted_fwd numeric(5,2);
-- Predicted XI for upcoming fixtures (rebuilt nightly)
create table if not exists predicted_lineups (
    fixture_id   int not null,
    team_id      int not null,
    player_id    int not null,
    position     text,
    player_rank  numeric(4,1),
    primary key (fixture_id, player_id)
);
-- Predicted XI the replay works out for every finished match, from what it knew before kick-off
-- (rebuilt nightly; the Line-up record tab's reconstructed history, not captured evidence)
create table if not exists reconstructed_lineups (
    fixture_id   int not null,
    team_id      int not null,
    players      int[] not null,   -- the predicted XI, in slot order
    roles        text[] not null,  -- each one's predicted role, same order
    primary key (fixture_id, team_id)
);
alter table players add column if not exists current_rank numeric(4,1);
alter table players add column if not exists rank_position text;
alter table players add column if not exists rank_minutes int;

-- Club ranking (see thecornerfc/ranking.py). Rebuilt from scratch on every run.
-- Every team starts from leagues.starting_rank of the first league it plays in.
alter table leagues add column if not exists starting_rank numeric;

create table if not exists team_rank_history (
    fixture_id   int not null,
    team_id      int not null,
    match_no     int not null,
    kickoff      timestamptz,
    is_home      boolean,
    opponent_id  int,
    rank_before  double precision,
    rank_after   double precision,
    exp_diff     double precision,
    act_diff     int,
    rank_change  double precision,
    primary key (fixture_id, team_id)
);
create index if not exists team_rank_history_team_idx on team_rank_history (team_id, match_no);
-- LT ALGO going into the match: the club level used by the player ranks
alter table team_rank_history add column if not exists lt_before double precision;
-- Attack / defence and home / away after the match (ranking.side_ratings): attack and defence
-- average to rank_after; home and away are rank_after plus / minus the club's own home edge
alter table team_rank_history add column if not exists attack_after double precision;
alter table team_rank_history add column if not exists defence_after double precision;
alter table team_rank_history add column if not exists home_after double precision;
alter table team_rank_history add column if not exists away_after double precision;
-- What the projections need going into the match: the club's attack/defence split s and home
-- edge e before it, and its expected goals base in that competition (ranking.side_ratings)
alter table team_rank_history add column if not exists split_before double precision;
alter table team_rank_history add column if not exists edge_before double precision;
alter table team_rank_history add column if not exists goal_base double precision;
-- Each competition's goal base now (home, away), for projecting upcoming fixtures
alter table leagues add column if not exists goal_base_home double precision;
alter table leagues add column if not exists goal_base_away double precision;

create table if not exists team_rankings (
    team_id        int primary key,
    league_id      int,
    starting_rank  double precision,
    played         int,
    last_match     timestamptz,
    current_rank   double precision,
    st_algo        double precision,
    rank_30        double precision,
    rank_100       double precision,
    lt_algo        double precision,
    hg             double precision,
    ha             double precision,
    ag             double precision,
    aa             double precision
);
alter table team_rankings add column if not exists rank_volatility double precision;
alter table team_rankings add column if not exists reliability double precision;
alter table team_rankings add column if not exists attack double precision;       -- now, as above
alter table team_rankings add column if not exists defence double precision;
alter table team_rankings add column if not exists home_rating double precision;
alter table team_rankings add column if not exists away_rating double precision;

-- Projected score and win/draw/loss chances for upcoming fixtures (see
-- thecornerfc/predictions.py). Rebuilt nightly after the rankings.
create table if not exists fixture_predictions (
    fixture_id        int primary key,
    kickoff           timestamptz,
    league_id         int,
    home_team_id      int,
    away_team_id      int,
    home_rank         double precision,
    away_rank         double precision,
    exp_diff          double precision,   -- expected goal difference (home - away)
    home_xg           double precision,   -- projected home goals
    away_xg           double precision,   -- projected away goals
    p_home            double precision,
    p_draw            double precision,
    p_away            double precision,
    likely_score      text,               -- single most likely scoreline
    home_reliability  double precision,
    away_reliability  double precision,
    updated_at        timestamptz not null default now()
);

-- 'live' = made before kickoff by the nightly run; 'backfill' = reconstructed afterwards
-- from pre-match ranks and goal averages (what the current model would have said)
alter table fixture_predictions add column if not exists source text not null default 'live';
-- 1 (terrible) - 5 (excellent) grade of the projection once the match is finished, plus the
-- five 0-5 factor scores it is weighted from (see thecornerfc/rating.py)
-- Missing-player strength from the injury lists (1.0 = one ever-present player), see
-- thecornerfc/injuries.py; null where there's no injury list
alter table fixture_predictions add column if not exists home_missing double precision;
alter table fixture_predictions add column if not exists away_missing double precision;
alter table fixture_predictions add column if not exists p_over25 double precision;
alter table fixture_predictions add column if not exists p_btts double precision;
alter table fixture_predictions add column if not exists rating smallint;
alter table fixture_predictions add column if not exists rating_winner smallint;
alter table fixture_predictions add column if not exists rating_margin smallint;
alter table fixture_predictions add column if not exists rating_clean_sheets smallint;
alter table fixture_predictions add column if not exists rating_shape smallint;
alter table fixture_predictions add column if not exists rating_goals smallint;

create or replace view upcoming_predictions as
select p.kickoff, l.name as competition, l.country, f.round,
       h.name as home_team, a.name as away_team,
       round(p.home_xg::numeric, 2) as home_goals, round(p.away_xg::numeric, 2) as away_goals,
       p.likely_score,
       round((100 * p.p_home)::numeric, 1) as home_win_pct,
       round((100 * p.p_draw)::numeric, 1) as draw_pct,
       round((100 * p.p_away)::numeric, 1) as away_win_pct,
       round(p.exp_diff::numeric, 2) as expected_margin,
       round(p.home_rank::numeric, 0) as home_rank, round(p.away_rank::numeric, 0) as away_rank,
       round(least(p.home_reliability, p.away_reliability)::numeric, 0) as reliability,
       p.fixture_id
from fixture_predictions p
join fixtures f using (fixture_id)
join leagues l on l.league_id = p.league_id
join teams h on h.team_id = p.home_team_id
join teams a on a.team_id = p.away_team_id
order by p.kickoff;

-- Paper bets placed by the model (see thecornerfc/betting.py): never real money.
create table if not exists paper_bets (
    bet_id          bigserial primary key,
    strategy        text not null,       -- 'early' (night before) or 'late' (just before kickoff)
    fixture_id      int not null,
    league_id       int,
    kickoff         timestamptz,
    market          text not null,       -- '1X2', 'OU15', 'OU25', 'OU35', 'OU45', 'BTTS'
    selection       text not null,       -- e.g. 'Home', 'Over 2.5', 'Yes'
    model_prob      double precision,
    fair_prob       double precision,    -- bookmakers' average, margin removed, when placed
    odds_taken      numeric(10,3),       -- best price across bookmakers when placed
    bookmaker_id    int,
    edge            double precision,    -- model_prob * odds_taken - 1
    stake           numeric(10,2) not null default 1,
    placed_at       timestamptz not null default now(),
    closing_odds    numeric(10,3),       -- best price at kickoff
    closing_fair    double precision,    -- fair probability at kickoff
    clv             double precision,    -- odds_taken * closing_fair - 1 (beat the close if > 0)
    result          text,                -- 'win', 'loss', 'void'
    profit          numeric(10,3),
    settled_at      timestamptz,
    unique (strategy, fixture_id, market, selection)
);
-- Kind of disagreement (betting.bet_tags): cup / big5 / league, promoted, thin_data, streak,
-- favourite / outsider, gap10
alter table paper_bets add column if not exists tags text[];
create index if not exists paper_bets_fixture_idx on paper_bets (fixture_id);

-- Supabase exposes the public schema through its REST API; enable RLS with no
-- policies so these tables are only reachable via the postgres/service role.
alter table leagues            enable row level security;
alter table league_seasons     enable row level security;
alter table venues             enable row level security;
alter table teams              enable row level security;
alter table team_seasons       enable row level security;
alter table fixtures           enable row level security;
alter table fixture_team_stats enable row level security;
alter table standings          enable row level security;
alter table bookmakers         enable row level security;
alter table bet_types          enable row level security;
alter table odds               enable row level security;
alter table team_rank_history  enable row level security;
alter table team_rankings      enable row level security;
alter table fixture_predictions enable row level security;
alter table players            enable row level security;
alter table player_seasons     enable row level security;
alter table injuries           enable row level security;
alter table fixture_players    enable row level security;
alter table paper_bets         enable row level security;
alter table fixture_team_ratings enable row level security;
alter table predicted_lineups  enable row level security;
alter table reconstructed_lineups enable row level security;
alter table fixture_formations enable row level security;
alter table team_coaches       enable row level security;
alter table team_colors        enable row level security;
alter table fixture_lineups    enable row level security;
-- Additive and repeatable. No existing model output/history is modified.
CREATE TABLE IF NOT EXISTS model_versions (
    model_version_id text PRIMARY KEY CHECK (model_version_id ~ '^mv_[0-9a-f]{64}$'),
    model_type text NOT NULL CHECK (model_type IN ('club','player','lineup','match','betting','fantasy')),
    version_name text NOT NULL CHECK (length(trim(version_name)) > 0),
    code_sha text CHECK (code_sha IS NULL OR code_sha ~ '^[0-9a-f]{40}([0-9a-f]{24})?$'),
    configuration jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(configuration) = 'object'),
    training_start timestamptz,
    training_end timestamptz,
    evaluation_start timestamptz,
    evaluation_end timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    notes text NOT NULL DEFAULT '',
    CHECK ((training_start IS NULL AND training_end IS NULL) OR
           (training_start IS NOT NULL AND training_end IS NOT NULL AND training_start < training_end)),
    CHECK ((evaluation_start IS NULL AND evaluation_end IS NULL) OR
           (evaluation_start IS NOT NULL AND evaluation_end IS NOT NULL AND evaluation_start < evaluation_end))
);
CREATE INDEX IF NOT EXISTS model_versions_type_created_idx ON model_versions(model_type, created_at);
-- Names are labels, not unique identities. Changed configuration/SHA gets a new ID.
COMMENT ON TABLE model_versions IS 'Immutable model provenance registry shared by domain-specific outputs/snapshots. Register through thecornerfc.model_versions.';
COMMENT ON COLUMN model_versions.created_at IS 'Database row insertion time. Never source observation time or event time.';
COMMENT ON COLUMN model_versions.training_start IS 'Inclusive training window start; end is exclusive. NULL pair means not applicable/unknown.';
COMMENT ON COLUMN model_versions.evaluation_start IS 'Inclusive evaluation window start; end is exclusive. NULL pair means not applicable/unknown.';

CREATE OR REPLACE FUNCTION prevent_model_version_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Model versions are immutable; register a new version instead';
END;
$$;
DROP TRIGGER IF EXISTS model_versions_immutable ON model_versions;
CREATE TRIGGER model_versions_immutable BEFORE UPDATE OR DELETE ON model_versions
FOR EACH ROW EXECUTE FUNCTION prevent_model_version_mutation();
ALTER TABLE model_versions ENABLE ROW LEVEL SECURITY;
-- Requires 20260926_model_versions.sql. Existing prediction rows are untouched.
CREATE TABLE IF NOT EXISTS match_prediction_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    fixture_id integer NOT NULL,
    league_id integer NOT NULL,
    home_team_id integer NOT NULL,
    away_team_id integer NOT NULL,
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    source text NOT NULL CHECK (source IN ('prospective','reconstruction','late_observation')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL, -- kickoff known at capture time
    model_reference_at timestamptz NOT NULL, -- clock used for rank blend/history window
    seconds_to_kickoff double precision NOT NULL,
    p_home double precision NOT NULL CHECK (p_home BETWEEN 0 AND 1),
    p_draw double precision NOT NULL CHECK (p_draw BETWEEN 0 AND 1),
    p_away double precision NOT NULL CHECK (p_away BETWEEN 0 AND 1),
    home_xg double precision NOT NULL CHECK (home_xg >= 0),
    away_xg double precision NOT NULL CHECK (away_xg >= 0),
    exp_diff double precision NOT NULL,
    likely_score text,
    p_over25 double precision NOT NULL,
    p_btts double precision NOT NULL,
    inputs jsonb NOT NULL CHECK (jsonb_typeof(inputs)='object'),
    content_hash text NOT NULL,
    CHECK (abs(p_home+p_draw+p_away-1) < 0.000001),
    CHECK (source <> 'prospective' OR (captured_at < effective_at AND created_at < effective_at)),
    UNIQUE(fixture_id, model_version_id, source, content_hash)
);
CREATE INDEX IF NOT EXISTS match_snapshots_fixture_capture_idx ON match_prediction_snapshots(fixture_id,captured_at);
CREATE OR REPLACE FUNCTION guard_match_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Match prediction snapshots are append only';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM model_versions WHERE model_version_id=NEW.model_version_id AND model_type='match') THEN
        RAISE EXCEPTION 'Match snapshots require a match model version';
    END IF;
    NEW.created_at := clock_timestamp();
    IF NEW.source='prospective' AND (NEW.captured_at >= NEW.effective_at OR NEW.created_at >= NEW.effective_at) THEN
        NEW.source := 'late_observation';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS match_snapshots_guard ON match_prediction_snapshots;
CREATE TRIGGER match_snapshots_guard BEFORE INSERT OR UPDATE OR DELETE ON match_prediction_snapshots
FOR EACH ROW EXECUTE FUNCTION guard_match_snapshot();
DROP TRIGGER IF EXISTS match_snapshots_no_truncate ON match_prediction_snapshots;
CREATE TRIGGER match_snapshots_no_truncate BEFORE TRUNCATE ON match_prediction_snapshots
FOR EACH STATEMENT EXECUTE FUNCTION guard_match_snapshot();
ALTER TABLE match_prediction_snapshots ENABLE ROW LEVEL SECURITY;
COMMENT ON TABLE match_prediction_snapshots IS 'Append-only predictions. Only source=prospective is genuine pre-event capture; reconstructions and late observations must be excluded from prospective evaluation.';
-- Requires model_versions. No existing lineups/injuries are modified.
CREATE TABLE IF NOT EXISTS lineup_prediction_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    source text NOT NULL CHECK(source IN ('prospective','late_observation')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL,
    seconds_to_kickoff double precision NOT NULL,
    players jsonb NOT NULL CHECK(jsonb_typeof(players)='array'),
    selection_inputs jsonb NOT NULL CHECK(jsonb_typeof(selection_inputs)='object'),
    availability jsonb NOT NULL CHECK(jsonb_typeof(availability)='object'),
    content_hash text NOT NULL,
    CHECK(source <> 'prospective' OR (captured_at < effective_at AND created_at < effective_at)),
    UNIQUE(fixture_id,team_id,model_version_id,source,content_hash)
);
CREATE INDEX IF NOT EXISTS lineup_snapshot_fixture_idx ON lineup_prediction_snapshots(fixture_id,team_id,captured_at);
CREATE TABLE IF NOT EXISTS official_lineup_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    source text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL,
    formation text,
    players jsonb NOT NULL CHECK(jsonb_typeof(players)='array'),
    content_hash text NOT NULL,
    UNIQUE(fixture_id,team_id,source,content_hash)
);
CREATE INDEX IF NOT EXISTS official_lineup_fixture_idx ON official_lineup_snapshots(fixture_id,team_id,captured_at);
CREATE OR REPLACE FUNCTION guard_lineup_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Lineup evidence is append only';
    END IF;
    NEW.created_at := clock_timestamp();
    IF TG_TABLE_NAME='lineup_prediction_snapshots' THEN
        IF NOT EXISTS (SELECT 1 FROM model_versions WHERE model_version_id=NEW.model_version_id AND model_type='lineup') THEN
            RAISE EXCEPTION 'Lineup predictions require a lineup model version';
        END IF;
        IF NEW.captured_at>=NEW.effective_at OR NEW.created_at>=NEW.effective_at THEN
            NEW.source := 'late_observation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS lineup_prediction_guard ON lineup_prediction_snapshots;
CREATE TRIGGER lineup_prediction_guard BEFORE INSERT OR UPDATE OR DELETE ON lineup_prediction_snapshots
FOR EACH ROW EXECUTE FUNCTION guard_lineup_snapshot();
DROP TRIGGER IF EXISTS lineup_prediction_truncate_guard ON lineup_prediction_snapshots;
CREATE TRIGGER lineup_prediction_truncate_guard BEFORE TRUNCATE ON lineup_prediction_snapshots
FOR EACH STATEMENT EXECUTE FUNCTION guard_lineup_snapshot();
DROP TRIGGER IF EXISTS official_lineup_guard ON official_lineup_snapshots;
CREATE TRIGGER official_lineup_guard BEFORE INSERT OR UPDATE OR DELETE ON official_lineup_snapshots
FOR EACH ROW EXECUTE FUNCTION guard_lineup_snapshot();
DROP TRIGGER IF EXISTS official_lineup_truncate_guard ON official_lineup_snapshots;
CREATE TRIGGER official_lineup_truncate_guard BEFORE TRUNCATE ON official_lineup_snapshots
FOR EACH STATEMENT EXECUTE FUNCTION guard_lineup_snapshot();
ALTER TABLE lineup_prediction_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE official_lineup_snapshots ENABLE ROW LEVEL SECURITY;
-- Requires model_versions and match_prediction_snapshots. No legacy rows are rewritten.
CREATE TABLE IF NOT EXISTS odds_observations (
    observation_id bigserial PRIMARY KEY,
    fixture_id integer NOT NULL,
    bookmaker_id integer NOT NULL,
    market_id integer NOT NULL,
    selection text NOT NULL,
    odds numeric NOT NULL CHECK(odds > 1),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz,
    provider_updated_at timestamptz,
    source text NOT NULL
);
CREATE INDEX IF NOT EXISTS odds_observations_lookup_idx
ON odds_observations(fixture_id,bookmaker_id,market_id,selection,captured_at DESC,observation_id DESC);
CREATE TABLE IF NOT EXISTS paper_decisions (
    decision_id bigserial PRIMARY KEY,
    paper_bet_id bigint NOT NULL UNIQUE REFERENCES paper_bets(bet_id) ON DELETE RESTRICT,
    fixture_id integer NOT NULL,
    strategy text NOT NULL,
    strategy_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    prediction_snapshot_id bigint NOT NULL REFERENCES match_prediction_snapshots(snapshot_id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL, -- decision timestamp
    effective_at timestamptz NOT NULL, -- known kickoff
    market text NOT NULL,
    market_id integer NOT NULL,
    selection text NOT NULL,
    bookmaker_id integer NOT NULL,
    model_probability double precision NOT NULL,
    raw_implied_probability double precision NOT NULL,
    fair_probability double precision,
    odds_taken numeric NOT NULL,
    market_margin double precision, -- chosen bookmaker's complete market overround
    edge double precision NOT NULL,
    edge_formula text NOT NULL,
    stake_units numeric NOT NULL,
    odds_observation_id bigint REFERENCES odds_observations(observation_id) ON DELETE RESTRICT,
    evidence jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS paper_outcomes (
    outcome_id bigserial PRIMARY KEY,
    decision_id bigint NOT NULL REFERENCES paper_decisions(decision_id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    source text NOT NULL,
    closing_odds numeric,
    closing_fair_probability double precision,
    price_clv double precision,
    probability_movement double precision,
    result text NOT NULL,
    profit_units numeric NOT NULL,
    evidence jsonb NOT NULL,
    content_hash text NOT NULL,
    UNIQUE(decision_id,content_hash)
);
CREATE OR REPLACE FUNCTION guard_paper_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Odds and paper evidence are append only';
    END IF;
    NEW.created_at := clock_timestamp();
    IF TG_TABLE_NAME='paper_decisions' THEN
        IF NOT EXISTS (SELECT 1 FROM model_versions WHERE model_version_id=NEW.strategy_version_id AND model_type='betting') THEN
            RAISE EXCEPTION 'Paper decisions require a betting strategy version';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM match_prediction_snapshots s WHERE s.snapshot_id=NEW.prediction_snapshot_id
            AND s.model_version_id=NEW.model_version_id AND s.fixture_id=NEW.fixture_id
            AND s.source='prospective' AND s.captured_at<=NEW.captured_at AND s.created_at<=NEW.captured_at) THEN
            RAISE EXCEPTION 'Paper decision requires its actual prospective prediction snapshot';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['odds_observations','paper_decisions','paper_outcomes'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS evidence_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION guard_paper_evidence()',t);
        EXECUTE format('DROP TRIGGER IF EXISTS evidence_truncate_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER evidence_truncate_guard BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION guard_paper_evidence()',t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    END LOOP;
END;
$$;
-- Requires model_versions. Existing player tables/history are untouched.
CREATE TABLE IF NOT EXISTS player_rating_captures (
    capture_id bigserial PRIMARY KEY,
    capture_date date NOT NULL UNIQUE,
    captured_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    season integer NOT NULL,
    population integer NOT NULL CHECK(population>=0),
    CHECK(capture_date=(captured_at AT TIME ZONE 'UTC')::date)
);
CREATE TABLE IF NOT EXISTS player_rating_history (
    capture_id bigint NOT NULL REFERENCES player_rating_captures(capture_id) ON DELETE RESTRICT,
    player_id integer NOT NULL,
    rating numeric(4,1) NOT NULL,
    world_rank integer NOT NULL,
    position text,
    rating_group text,
    team_id integer,
    team_source text NOT NULL,
    window_minutes integer,
    season_minutes integer,
    rating_source text NOT NULL,
    PRIMARY KEY(capture_id,player_id)
);
CREATE INDEX IF NOT EXISTS player_rating_history_player_idx ON player_rating_history(player_id,capture_id);
CREATE OR REPLACE FUNCTION guard_player_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Player rating history is append only';
    END IF;
    IF TG_TABLE_NAME='player_rating_captures' THEN
        NEW.created_at:=clock_timestamp();
        IF NOT EXISTS(SELECT 1 FROM model_versions WHERE model_version_id=NEW.model_version_id AND model_type='player') THEN
            RAISE EXCEPTION 'Player captures require a player model version';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['player_rating_captures','player_rating_history'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS player_history_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER player_history_guard BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION guard_player_history()',t);
        EXECUTE format('DROP TRIGGER IF EXISTS player_history_truncate_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER player_history_truncate_guard BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION guard_player_history()',t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    END LOOP;
END; $$;
CREATE OR REPLACE VIEW player_rating_snapshot_history AS
SELECT h.*, c.captured_at,c.created_at,c.capture_date,c.model_version_id,c.season,c.population
FROM player_rating_history h JOIN player_rating_captures c USING(capture_id);
-- Positive rating change = improved rating. Positive rank movement = moved up.
-- Baselines use actual stored observations at/before the requested horizon.
CREATE OR REPLACE VIEW player_rating_movement AS
WITH latest AS (
    SELECT DISTINCT ON(player_id) * FROM player_rating_snapshot_history
    ORDER BY player_id,captured_at DESC,capture_id DESC
)
SELECT n.player_id,n.captured_at,n.rating,n.world_rank,n.model_version_id,n.season,
       horizon.label AS horizon, b.captured_at AS baseline_at,b.model_version_id AS baseline_model_version_id,
       n.rating-b.rating AS rating_change,b.world_rank-n.world_rank AS rank_movement,
       CASE WHEN b.capture_id IS NOT NULL THEN n.model_version_id IS DISTINCT FROM b.model_version_id END AS model_changed,
       n.population AS population,b.population AS baseline_population
FROM latest n CROSS JOIN (VALUES ('7d',7),('30d',30),('90d',90),('season',0)) horizon(label,days)
LEFT JOIN LATERAL (
    SELECT p.* FROM player_rating_snapshot_history p
    WHERE p.player_id=n.player_id AND
      ((horizon.days>0 AND p.captured_at<=n.captured_at-make_interval(days=>horizon.days))
       OR (horizon.days=0 AND p.season=n.season AND p.captured_at<n.captured_at))
    ORDER BY CASE WHEN horizon.days=0 THEN p.captured_at END ASC,
             CASE WHEN horizon.days>0 THEN p.captured_at END DESC,p.capture_id DESC
    LIMIT 1
) b ON true;

REVOKE ALL ON player_rating_snapshot_history,player_rating_movement FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON player_rating_snapshot_history,player_rating_movement FROM %I',r);
        END IF;
    END LOOP;
END; $$;

-- Prospective capture for protocols P1/P2 (experiments/prospective/PROTOCOLS.md). Additive only:
-- new append-only tables and nullable columns; no existing rows are rewritten.
-- Dated registered squads: one row whenever a club's /players/squads list changes.
CREATE TABLE IF NOT EXISTS squad_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    team_id integer NOT NULL,
    source text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    players jsonb NOT NULL CHECK(jsonb_typeof(players)='array'), -- API ids plus the mapped match-data id
    content_hash text NOT NULL
);
CREATE INDEX IF NOT EXISTS squad_snapshots_team_idx ON squad_snapshots(team_id,captured_at DESC);
-- Verified transfer events as reported by /transfers; identical reports are stored once.
CREATE TABLE IF NOT EXISTS transfer_observations (
    observation_id bigserial PRIMARY KEY,
    player_id integer NOT NULL, -- API-Football player id
    player_name text,
    transfer_date date,
    transfer_type text,
    team_in integer,
    team_out integer,
    source text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    content_hash text NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS transfer_observations_player_idx ON transfer_observations(player_id,transfer_date);
-- One row per /transfers?team= request, so unchanged squads are not re-fetched.
CREATE TABLE IF NOT EXISTS transfer_fetches (
    team_id integer NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    records integer NOT NULL
);
CREATE INDEX IF NOT EXISTS transfer_fetches_team_idx ON transfer_fetches(team_id,fetched_at DESC);
CREATE OR REPLACE FUNCTION guard_squad_transfer_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Squad and transfer evidence is append only';
    END IF;
    IF TG_TABLE_NAME IN ('squad_snapshots','transfer_observations') THEN
        NEW.created_at := clock_timestamp();
    END IF;
    RETURN NEW;
END;
$$;
DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['squad_snapshots','transfer_observations','transfer_fetches'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS squad_transfer_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER squad_transfer_guard BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION guard_squad_transfer_evidence()',t);
        EXECUTE format('DROP TRIGGER IF EXISTS squad_transfer_truncate_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER squad_transfer_truncate_guard BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION guard_squad_transfer_evidence()',t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    END LOOP;
END; $$;
-- Rating components for each daily player capture (NULL for captures before 2026-09-27):
-- rolling stat percentile, the window's minutes-weighted club rank, the rolling club-scaled
-- rating, and the same formula with club strength fixed at 1000 (club-neutral).
ALTER TABLE player_rating_history ADD COLUMN IF NOT EXISTS stat_percentile double precision;
ALTER TABLE player_rating_history ADD COLUMN IF NOT EXISTS window_club_rank double precision;
ALTER TABLE player_rating_history ADD COLUMN IF NOT EXISTS window_rating numeric(4,1);
ALTER TABLE player_rating_history ADD COLUMN IF NOT EXISTS neutral_rating numeric(4,1);

-- Fantasy Premier League evidence for future fantasy-model validation. Requires model_versions.
-- Additive and repeatable; nothing existing is modified. No fantasy model reads these tables yet.
-- Source licensing: README "Fantasy Premier League evidence". Capture is off unless FPL_CAPTURE_ENABLED.
-- Seasons are keyed by start year, as API-Football (2026 = 2026/27). FPL ids are per season.

-- Gameweek deadlines as observed. A moved deadline appends a row; the old one stays.
CREATE TABLE IF NOT EXISTS fpl_gameweeks (
    season integer NOT NULL,
    event_id integer NOT NULL,                  -- FPL gameweek number
    name text,
    deadline timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    first_captured_at timestamptz NOT NULL,
    PRIMARY KEY (season, event_id, deadline)
);
-- Pre-deadline source state: one header per distinct state of the next gameweek's inputs.
CREATE TABLE IF NOT EXISTS fpl_captures (
    capture_id bigserial PRIMARY KEY,
    season integer NOT NULL,
    event_id integer NOT NULL,                  -- next gameweek whose deadline had not passed
    source text NOT NULL CHECK(source IN ('prospective','late_observation')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL,          -- that gameweek's deadline as observed
    seconds_to_deadline double precision NOT NULL,
    fixtures jsonb NOT NULL CHECK(jsonb_typeof(fixtures)='array'),  -- schedule known at capture
    player_count integer NOT NULL,
    content_hash text NOT NULL,
    CHECK(source <> 'prospective' OR (captured_at < effective_at AND created_at < effective_at))
);
CREATE INDEX IF NOT EXISTS fpl_captures_event_idx ON fpl_captures(season,event_id,captured_at DESC);
CREATE TABLE IF NOT EXISTS fpl_player_states (
    capture_id bigint NOT NULL REFERENCES fpl_captures(capture_id) ON DELETE RESTRICT,
    fpl_player_id integer NOT NULL,             -- FPL element id (this season only)
    fpl_code integer,                           -- FPL player code (stable across seasons)
    web_name text,
    fpl_team_id integer,
    element_type smallint,
    position text,                              -- FPL's own short label for element_type
    price_tenths integer,                       -- now_cost: 55 = 5.5m
    status text,                                -- FPL code as given (a, d, i, s, u, n)
    chance_this_round smallint,
    chance_next_round smallint,
    news text,
    news_added timestamptz,
    PRIMARY KEY (capture_id, fpl_player_id)
);
-- FPL team/player -> API-Football id. A changed mapping appends a row; unmatched stays NULL.
CREATE TABLE IF NOT EXISTS fpl_id_map (
    map_id bigserial PRIMARY KEY,
    kind text NOT NULL CHECK(kind IN ('team','player')),
    season integer NOT NULL,
    fpl_id integer NOT NULL,
    fpl_code integer,
    api_id integer,
    method text NOT NULL,
    detail jsonb NOT NULL CHECK(jsonb_typeof(detail)='object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    content_hash text NOT NULL,
    CHECK((api_id IS NULL) = (method IN ('unmatched','ambiguous')))
);
CREATE INDEX IF NOT EXISTS fpl_id_map_idx ON fpl_id_map(kind,season,fpl_id,captured_at DESC);
-- Actual points as observed after a gameweek. Bonus/correction changes append a new state.
CREATE TABLE IF NOT EXISTS fpl_result_captures (
    result_capture_id bigserial PRIMARY KEY,
    season integer NOT NULL,
    event_id integer NOT NULL,
    finished boolean NOT NULL,
    data_checked boolean NOT NULL,              -- FPL marks the gameweek's points final
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    player_count integer NOT NULL,
    content_hash text NOT NULL
);
CREATE INDEX IF NOT EXISTS fpl_result_captures_event_idx ON fpl_result_captures(season,event_id,captured_at DESC);
CREATE TABLE IF NOT EXISTS fpl_player_results (
    result_capture_id bigint NOT NULL REFERENCES fpl_result_captures(result_capture_id) ON DELETE RESTRICT,
    fpl_player_id integer NOT NULL,
    total_points integer NOT NULL,
    minutes integer,
    stats jsonb NOT NULL CHECK(jsonb_typeof(stats)='object'),
    explain jsonb NOT NULL CHECK(jsonb_typeof(explain)='array'),  -- per fixture (double gameweeks)
    PRIMARY KEY (result_capture_id, fpl_player_id)
);
-- Fantasy model outputs. No model writes here yet; see thecornerfc.fpl.make_prediction_snapshot.
CREATE TABLE IF NOT EXISTS fantasy_prediction_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    season integer NOT NULL,
    event_id integer NOT NULL,
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    input_capture_id bigint REFERENCES fpl_captures(capture_id) ON DELETE RESTRICT,
    source text NOT NULL CHECK(source IN ('prospective','reconstruction','late_observation')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL,          -- deadline
    seconds_to_deadline double precision NOT NULL,
    predictions jsonb NOT NULL CHECK(jsonb_typeof(predictions)='array'),
    inputs jsonb NOT NULL CHECK(jsonb_typeof(inputs)='object'),
    content_hash text NOT NULL,
    CHECK(source <> 'prospective' OR (input_capture_id IS NOT NULL
          AND captured_at < effective_at AND created_at < effective_at)),
    UNIQUE(season,event_id,model_version_id,source,content_hash)
);
CREATE INDEX IF NOT EXISTS fantasy_snapshots_event_idx ON fantasy_prediction_snapshots(season,event_id,captured_at);
CREATE OR REPLACE FUNCTION guard_fpl_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE input record;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Fantasy evidence is append only';
    END IF;
    IF TG_TABLE_NAME IN ('fpl_player_states','fpl_player_results') THEN
        RETURN NEW;
    END IF;
    NEW.created_at := clock_timestamp();
    -- Nested: PL/pgSQL does not short-circuit AND, and only some guarded tables have source.
    IF TG_TABLE_NAME = 'fpl_captures' THEN
        IF NEW.source = 'prospective'
           AND (NEW.captured_at >= NEW.effective_at OR NEW.created_at >= NEW.effective_at) THEN
            NEW.source := 'late_observation';
        END IF;
    END IF;
    IF TG_TABLE_NAME = 'fantasy_prediction_snapshots' THEN
        IF NOT EXISTS (SELECT 1 FROM model_versions WHERE model_version_id=NEW.model_version_id AND model_type='fantasy') THEN
            RAISE EXCEPTION 'Fantasy predictions require a fantasy model version';
        END IF;
        IF NEW.input_capture_id IS NOT NULL THEN
            SELECT season, event_id, captured_at INTO input FROM fpl_captures WHERE capture_id=NEW.input_capture_id;
            IF input.season <> NEW.season OR input.event_id <> NEW.event_id THEN
                RAISE EXCEPTION 'Input capture is for a different gameweek';
            END IF;
            IF input.captured_at > NEW.captured_at THEN
                RAISE EXCEPTION 'Input capture was observed after the prediction';
            END IF;
        END IF;
        IF NEW.source = 'prospective' AND (NEW.captured_at >= NEW.effective_at OR NEW.created_at >= NEW.effective_at) THEN
            NEW.source := 'late_observation';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DO $$ DECLARE t text; BEGIN
    FOREACH t IN ARRAY ARRAY['fpl_gameweeks','fpl_captures','fpl_player_states','fpl_id_map',
                             'fpl_result_captures','fpl_player_results','fantasy_prediction_snapshots'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS fpl_evidence_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER fpl_evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION guard_fpl_evidence()',t);
        EXECUTE format('DROP TRIGGER IF EXISTS fpl_evidence_truncate_guard ON %I',t);
        EXECUTE format('CREATE TRIGGER fpl_evidence_truncate_guard BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION guard_fpl_evidence()',t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    END LOOP;
END; $$;
-- Latest observed deadline per gameweek, and latest mapping per FPL id.
CREATE OR REPLACE VIEW fpl_gameweek_deadlines AS
SELECT DISTINCT ON (season,event_id) season, event_id, name, deadline, first_captured_at
FROM fpl_gameweeks ORDER BY season, event_id, first_captured_at DESC, deadline DESC;
CREATE OR REPLACE VIEW fpl_id_map_current AS
SELECT DISTINCT ON (kind,season,fpl_id) kind, season, fpl_id, fpl_code, api_id, method, detail, captured_at
FROM fpl_id_map ORDER BY kind, season, fpl_id, captured_at DESC, map_id DESC;
REVOKE ALL ON fpl_gameweek_deadlines,fpl_id_map_current FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON fpl_gameweek_deadlines,fpl_id_map_current FROM %I',r);
        END IF;
    END LOOP;
END; $$;
-- Fantasy model output per team-fixture, keyed by API-Football ids (no FPL data needed). Requires
-- model_versions. Additive: nothing existing is modified. Written by thecornerfc.fantasy_snapshots.
-- fantasy_prediction_snapshots (FPL ids, per gameweek) is built from these by fantasy_gameweek.py.
CREATE TABLE IF NOT EXISTS fantasy_fixture_snapshots (
    snapshot_id bigserial PRIMARY KEY,
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    model_version_id text NOT NULL REFERENCES model_versions(model_version_id) ON DELETE RESTRICT,
    source text NOT NULL CHECK(source IN ('prospective','late_observation')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    captured_at timestamptz NOT NULL,
    effective_at timestamptz NOT NULL,          -- kickoff
    seconds_to_kickoff double precision NOT NULL,
    predictions jsonb NOT NULL CHECK(jsonb_typeof(predictions)='array'),  -- per player: every component
    inputs jsonb NOT NULL CHECK(jsonb_typeof(inputs)='object'),            -- team goals, availability, benchmarks
    content_hash text NOT NULL,
    CHECK(source <> 'prospective' OR (captured_at < effective_at AND created_at < effective_at)),
    UNIQUE(fixture_id,team_id,model_version_id,source,content_hash)
);
CREATE INDEX IF NOT EXISTS fantasy_fixture_snapshots_idx ON fantasy_fixture_snapshots(fixture_id,team_id,captured_at);
CREATE OR REPLACE FUNCTION guard_fantasy_fixture_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Fantasy snapshots are append only';
    END IF;
    NEW.created_at := clock_timestamp();
    IF NOT EXISTS (SELECT 1 FROM model_versions WHERE model_version_id=NEW.model_version_id AND model_type='fantasy') THEN
        RAISE EXCEPTION 'Fantasy snapshots require a fantasy model version';
    END IF;
    IF NEW.captured_at>=NEW.effective_at OR NEW.created_at>=NEW.effective_at THEN
        NEW.source := 'late_observation';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS fantasy_fixture_snapshot_guard ON fantasy_fixture_snapshots;
CREATE TRIGGER fantasy_fixture_snapshot_guard BEFORE INSERT OR UPDATE OR DELETE ON fantasy_fixture_snapshots
FOR EACH ROW EXECUTE FUNCTION guard_fantasy_fixture_snapshot();
DROP TRIGGER IF EXISTS fantasy_fixture_snapshot_truncate_guard ON fantasy_fixture_snapshots;
CREATE TRIGGER fantasy_fixture_snapshot_truncate_guard BEFORE TRUNCATE ON fantasy_fixture_snapshots
FOR EACH STATEMENT EXECUTE FUNCTION guard_fantasy_fixture_snapshot();
ALTER TABLE fantasy_fixture_snapshots ENABLE ROW LEVEL SECURITY;

-- Additive and repeatable. National team matches from API-Football (config.NATIONAL_TEAM_LEAGUES),
-- for the Nations ranking (nations.py), which adds them to the public results dataset where it
-- doesn't have them yet. Kept apart from fixtures: every club model reads all of fixtures.
-- Team names are stored as sent, since national teams aren't in teams.
CREATE TABLE IF NOT EXISTS national_fixtures (
    fixture_id    integer PRIMARY KEY,
    league_id     integer NOT NULL,
    season        integer NOT NULL,
    tournament    text,               -- API-Football's competition name
    round         text,
    kickoff       timestamptz,
    venue_name    text,
    venue_city    text,
    status_short  text,
    home_team_id  integer NOT NULL,
    away_team_id  integer NOT NULL,
    home_name     text NOT NULL,
    away_name     text NOT NULL,
    home_goals    integer,            -- after extra time, before penalties
    away_goals    integer,
    neutral       boolean,            -- null: not known (nations.py assumes finals are neutral)
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS national_fixtures_kickoff ON national_fixtures (kickoff);
ALTER TABLE national_fixtures ENABLE ROW LEVEL SECURITY;
-- Starting XIs, formations and coaches for national_fixtures (ingest.sync_national_lineups), as
-- fixture_lineups and fixture_formations hold them for clubs. Own tables: the club models read
-- every row of those two.
ALTER TABLE national_fixtures ADD COLUMN IF NOT EXISTS players_fetched_at timestamptz;
CREATE TABLE IF NOT EXISTS national_fixture_formations (
    fixture_id  integer NOT NULL,
    team_id     integer NOT NULL,
    formation   text,
    coach_id    integer,              -- the manager on the line-up
    PRIMARY KEY (fixture_id, team_id)
);
CREATE TABLE IF NOT EXISTS national_fixture_lineups (
    fixture_id  integer NOT NULL,
    team_id     integer NOT NULL,
    player_id   integer NOT NULL,
    grid        text,
    role        text,
    PRIMARY KEY (fixture_id, player_id)
);
CREATE INDEX IF NOT EXISTS national_fixture_lineups_player ON national_fixture_lineups (player_id);
ALTER TABLE national_fixture_formations ENABLE ROW LEVEL SECURITY;
ALTER TABLE national_fixture_lineups ENABLE ROW LEVEL SECURITY;
-- Each player's stat line in national_fixtures matches, and the coach's and players' names
-- (ingest.sync_national_lineups). Own table, as fixture_players is for clubs: the player ratings
-- read every row of that one.
ALTER TABLE national_fixture_formations ADD COLUMN IF NOT EXISTS coach_name text;
ALTER TABLE national_fixture_lineups ADD COLUMN IF NOT EXISTS player_name text;
CREATE TABLE IF NOT EXISTS national_fixture_players (LIKE fixture_players INCLUDING DEFAULTS);
ALTER TABLE national_fixture_players ADD COLUMN IF NOT EXISTS player_name text;  -- as sent: not every international is in players
CREATE UNIQUE INDEX IF NOT EXISTS national_fixture_players_key ON national_fixture_players (fixture_id, player_id);
CREATE INDEX IF NOT EXISTS national_fixture_players_team ON national_fixture_players (team_id, fixture_id);
ALTER TABLE national_fixture_players ENABLE ROW LEVEL SECURITY;

-- FPL's penalty order, 1 = first choice (fantasy v1.5; db/migrations/20260930_fpl_penalty_order.sql)
ALTER TABLE fpl_player_states ADD COLUMN IF NOT EXISTS penalties_order smallint;

-- My FPL team locks (db/migrations/20260930_fpl_team_locks.sql)
-- Additive and repeatable. My FPL team page (README: My FPL team; owner's decision 2026-09-30):
-- the owner's "I've made these transfers" locks, written from the public site. The page carries
-- Supabase's public anon key, so anon gets exactly this: read the locks (the plan they record is
-- on the page anyway) and call lock_fpl_transfers / unlock_fpl_transfers, which check a
-- passphrase whose hash only the owner sets (in the SQL editor, see README). After 10 wrong
-- passphrases in an hour an entry is locked out for the rest of that hour.
-- Also closes anon's read of the upcoming_predictions view: views skip RLS, and nothing reads it
-- through the API.
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
CREATE TABLE IF NOT EXISTS fpl_team_locks (
    entry_id integer NOT NULL,
    season integer NOT NULL,
    event_id integer NOT NULL,
    -- [{out, in, out_name, in_name, sell, buy}]: API-Football ids (negative FPL id if unmatched), tenths
    transfers jsonb NOT NULL CHECK (jsonb_typeof(transfers) = 'array' AND jsonb_array_length(transfers) <= 15),
    locked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entry_id, season, event_id)
);
CREATE TABLE IF NOT EXISTS fpl_team_keys (
    entry_id integer PRIMARY KEY,
    key_hash text NOT NULL            -- extensions.crypt(passphrase, extensions.gen_salt('bf'))
);
CREATE TABLE IF NOT EXISTS fpl_team_key_failures (
    entry_id integer NOT NULL,
    failed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS fpl_team_key_failures_idx ON fpl_team_key_failures (entry_id, failed_at);
ALTER TABLE fpl_team_locks ENABLE ROW LEVEL SECURITY;
ALTER TABLE fpl_team_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE fpl_team_key_failures ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS fpl_team_locks_read ON fpl_team_locks;
CREATE POLICY fpl_team_locks_read ON fpl_team_locks FOR SELECT USING (true);

-- NULL when the passphrase is right, else why not. Wrong ones are counted (the caller returns
-- rather than raising, so the count is kept).
CREATE OR REPLACE FUNCTION fpl_team_key_check(p_entry integer, p_key text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, extensions, pg_temp AS $$
DECLARE
    h text;
BEGIN
    DELETE FROM fpl_team_key_failures WHERE failed_at < now() - interval '1 day';
    IF (SELECT count(*) FROM fpl_team_key_failures
        WHERE entry_id = p_entry AND failed_at > now() - interval '1 hour') >= 10 THEN
        RETURN 'Too many wrong passphrases: try again in an hour';
    END IF;
    SELECT key_hash INTO h FROM fpl_team_keys WHERE entry_id = p_entry;
    IF h IS NULL THEN
        RETURN 'No passphrase set for this team yet';
    END IF;
    IF p_key IS NOT NULL AND crypt(p_key, h) = h THEN
        RETURN NULL;
    END IF;
    INSERT INTO fpl_team_key_failures (entry_id) VALUES (p_entry);
    RETURN 'Wrong passphrase';
END;
$$;

CREATE OR REPLACE FUNCTION lock_fpl_transfers(p_entry integer, p_season integer, p_event integer,
                                              p_transfers jsonb, p_key text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, extensions, pg_temp AS $$
DECLARE
    why text := fpl_team_key_check(p_entry, p_key);
    stamp timestamptz;
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    IF p_season IS NULL OR p_event IS NULL OR p_season NOT BETWEEN 2020 AND 2100 OR p_event NOT BETWEEN 1 AND 38
       OR jsonb_typeof(p_transfers) IS DISTINCT FROM 'array' OR jsonb_array_length(p_transfers) > 15
       OR octet_length(p_transfers::text) > 8000 THEN
        RETURN jsonb_build_object('ok', false, 'error', 'Not a valid lock');
    END IF;
    INSERT INTO fpl_team_locks (entry_id, season, event_id, transfers) VALUES (p_entry, p_season, p_event, p_transfers)
    ON CONFLICT (entry_id, season, event_id) DO UPDATE SET transfers = EXCLUDED.transfers, locked_at = now()
    RETURNING locked_at INTO stamp;
    RETURN jsonb_build_object('ok', true, 'locked_at', stamp);
END;
$$;

CREATE OR REPLACE FUNCTION unlock_fpl_transfers(p_entry integer, p_season integer, p_event integer, p_key text)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, extensions, pg_temp AS $$
DECLARE
    why text := fpl_team_key_check(p_entry, p_key);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    DELETE FROM fpl_team_locks WHERE entry_id = p_entry AND season = p_season AND event_id = p_event;
    RETURN jsonb_build_object('ok', true);
END;
$$;

-- New tables and functions get Supabase's default grants to anon; replace them with the above
REVOKE ALL ON fpl_team_locks, fpl_team_keys, fpl_team_key_failures FROM PUBLIC;
REVOKE ALL ON FUNCTION fpl_team_key_check(integer, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION lock_fpl_transfers(integer, integer, integer, jsonb, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION unlock_fpl_transfers(integer, integer, integer, text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON fpl_team_locks, fpl_team_keys, fpl_team_key_failures FROM %I', r);
            EXECUTE format('GRANT SELECT ON fpl_team_locks TO %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION fpl_team_key_check(integer, text) FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION lock_fpl_transfers(integer, integer, integer, jsonb, text) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION unlock_fpl_transfers(integer, integer, integer, text) TO %I', r);
            IF to_regclass('upcoming_predictions') IS NOT NULL THEN
                EXECUTE format('REVOKE ALL ON upcoming_predictions FROM %I', r);
            END IF;
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='local_readonly') THEN
        GRANT SELECT ON fpl_team_locks TO local_readonly;
    END IF;
END; $$;

-- Owner-only FPL data (db/migrations/20261003_fpl_owner_docs.sql)
-- Additive and repeatable. Applied 2026-10-03.
-- FPL data for the owner only (audit/findings.md L3, decision P2 (a), owner's decision 2026-10-02).
-- FPL's terms (cl. 28(d), 29) don't allow its data to be republished, so the FPL predictions
-- (FPL prices, positions, status, gameweeks) and the owner's team are no longer in docs/data. The
-- export and `fpl team` write them here instead, and the site reads them through fpl_owner_data,
-- which checks the same passphrase as the lock-in (fpl_team_key_check: 10 wrong in an hour locks
-- the entry out for the rest of that hour). The lock-ins are read the same way, so anon loses its
-- direct read of fpl_team_locks.
CREATE TABLE IF NOT EXISTS fpl_owner_docs (
    name text PRIMARY KEY CHECK (name IN ('fpl_predictions', 'fpl_team')),
    doc jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE fpl_owner_docs ENABLE ROW LEVEL SECURITY;

-- {ok, docs: {fpl_predictions, fpl_team}, locks: [{season, event_id, transfers, locked_at}]} when
-- the passphrase is right, else {ok: false, error}
CREATE OR REPLACE FUNCTION fpl_owner_data(p_entry integer, p_key text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, extensions, pg_temp AS $$
DECLARE
    why text := fpl_team_key_check(p_entry, p_key);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    RETURN jsonb_build_object('ok', true,
        'docs', coalesce((SELECT jsonb_object_agg(name, doc) FROM fpl_owner_docs), '{}'::jsonb),
        'locks', coalesce((SELECT jsonb_agg(jsonb_build_object('season', season, 'event_id', event_id,
                                                               'transfers', transfers, 'locked_at', locked_at))
                           FROM fpl_team_locks WHERE entry_id = p_entry), '[]'::jsonb));
END;
$$;

REVOKE ALL ON fpl_owner_docs FROM PUBLIC;
REVOKE ALL ON FUNCTION fpl_owner_data(integer, text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON fpl_owner_docs FROM %I', r);
            EXECUTE format('REVOKE ALL ON fpl_team_locks FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION fpl_owner_data(integer, text) TO %I', r);
        END IF;
    END LOOP;
END; $$;
DROP POLICY IF EXISTS fpl_team_locks_read ON fpl_team_locks;

-- Owner-only FPL pages check the sign-in (db/migrations/20261004_fpl_owner_login.sql)
-- Repeatable. Applied 2026-10-04, with the site change that goes with it (the site before it
-- called the passphrase functions this drops).
-- The owner-only FPL pages check who is signed in instead of a passphrase (owner's decision
-- 2026-10-04; README: Accounts, My FPL team). fpl_team_owners holds the email address allowed for
-- an entry; it is set in the SQL editor (README: My FPL team), not here. fpl_owner_data and
-- lock/unlock_fpl_transfers lose their passphrase argument and can be called by signed-in
-- visitors only (authenticated), not with the public key alone, and answer {ok: false} to anyone
-- but the owner. An address only counts once Supabase Auth has confirmed it (Google sign-in, or
-- the emailed link), so signing up with the owner's address doesn't pass without that mailbox.
-- The passphrase functions and tables are dropped. Don't re-run 20260930_fpl_team_locks.sql or
-- 20261003_fpl_owner_docs.sql on their own after this: they would bring the passphrase back.
-- Also in db/schema.sql.
CREATE TABLE IF NOT EXISTS fpl_team_owners (
    entry_id integer PRIMARY KEY,
    email text NOT NULL
);
ALTER TABLE fpl_team_owners ENABLE ROW LEVEL SECURITY;

DROP FUNCTION IF EXISTS fpl_owner_data(integer, text);
DROP FUNCTION IF EXISTS lock_fpl_transfers(integer, integer, integer, jsonb, text);
DROP FUNCTION IF EXISTS unlock_fpl_transfers(integer, integer, integer, text);
DROP FUNCTION IF EXISTS fpl_team_key_check(integer, text);
DROP TABLE IF EXISTS fpl_team_key_failures, fpl_team_keys;

-- NULL when the caller is signed in as the entry's owner, else why not
CREATE OR REPLACE FUNCTION fpl_team_owner_check(p_entry integer) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT CASE
        WHEN auth.uid() IS NULL THEN 'Sign in to see this'
        WHEN EXISTS (SELECT 1 FROM auth.users u JOIN fpl_team_owners o ON lower(o.email) = lower(u.email)
                     WHERE u.id = auth.uid() AND o.entry_id = p_entry AND u.email_confirmed_at IS NOT NULL) THEN NULL
        ELSE 'This account isn''t the site owner''s'
    END;
$$;

-- {ok, docs: {fpl_predictions, fpl_team}, locks: [{season, event_id, transfers, locked_at}]} for
-- the owner, else {ok: false, error}
CREATE OR REPLACE FUNCTION fpl_owner_data(p_entry integer) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    why text := fpl_team_owner_check(p_entry);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    RETURN jsonb_build_object('ok', true,
        'docs', coalesce((SELECT jsonb_object_agg(name, doc) FROM fpl_owner_docs), '{}'::jsonb),
        'locks', coalesce((SELECT jsonb_agg(jsonb_build_object('season', season, 'event_id', event_id,
                                                               'transfers', transfers, 'locked_at', locked_at))
                           FROM fpl_team_locks WHERE entry_id = p_entry), '[]'::jsonb));
END;
$$;

CREATE OR REPLACE FUNCTION lock_fpl_transfers(p_entry integer, p_season integer, p_event integer,
                                              p_transfers jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    why text := fpl_team_owner_check(p_entry);
    stamp timestamptz;
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    IF p_season IS NULL OR p_event IS NULL OR p_season NOT BETWEEN 2020 AND 2100 OR p_event NOT BETWEEN 1 AND 38
       OR jsonb_typeof(p_transfers) IS DISTINCT FROM 'array' OR jsonb_array_length(p_transfers) > 15
       OR octet_length(p_transfers::text) > 8000 THEN
        RETURN jsonb_build_object('ok', false, 'error', 'Not a valid lock');
    END IF;
    INSERT INTO fpl_team_locks (entry_id, season, event_id, transfers) VALUES (p_entry, p_season, p_event, p_transfers)
    ON CONFLICT (entry_id, season, event_id) DO UPDATE SET transfers = EXCLUDED.transfers, locked_at = now()
    RETURNING locked_at INTO stamp;
    RETURN jsonb_build_object('ok', true, 'locked_at', stamp);
END;
$$;

CREATE OR REPLACE FUNCTION unlock_fpl_transfers(p_entry integer, p_season integer, p_event integer)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    why text := fpl_team_owner_check(p_entry);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    DELETE FROM fpl_team_locks WHERE entry_id = p_entry AND season = p_season AND event_id = p_event;
    RETURN jsonb_build_object('ok', true);
END;
$$;

REVOKE ALL ON fpl_team_owners FROM PUBLIC;
REVOKE ALL ON FUNCTION fpl_team_owner_check(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION fpl_owner_data(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION lock_fpl_transfers(integer, integer, integer, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION unlock_fpl_transfers(integer, integer, integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON fpl_team_owners FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION fpl_team_owner_check(integer) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION fpl_owner_data(integer) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION lock_fpl_transfers(integer, integer, integer, jsonb) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION unlock_fpl_transfers(integer, integer, integer) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION fpl_owner_data(integer) TO authenticated;
        GRANT EXECUTE ON FUNCTION lock_fpl_transfers(integer, integer, integer, jsonb) TO authenticated;
        GRANT EXECUTE ON FUNCTION unlock_fpl_transfers(integer, integer, integer) TO authenticated;
    END IF;
END; $$;

-- Check afterwards (expect no rows: the public key alone can call nothing):
--   select p.oid::regprocedure from pg_proc p where p.pronamespace='public'::regnamespace
--     and has_function_privilege('anon', p.oid, 'execute');

-- Deleting your own account (db/migrations/20261004_delete_my_account.sql)
-- Additive and repeatable. Applied 2026-10-04.
-- Accounts (README: Accounts): a signed-in visitor can delete their own account from the site's
-- account box. Supabase's API has no call for that with the public key, so this function does it,
-- for the caller only: auth.uid() comes from their sign-in token and is null for anyone else, so
-- nothing is deleted. Removing the auth.users row removes their sign-in identities and sessions
-- with it. Also in db/schema.sql.
CREATE OR REPLACE FUNCTION delete_my_account() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = '' AS $$
    DELETE FROM auth.users WHERE id = (SELECT auth.uid());
$$;

REVOKE ALL ON FUNCTION delete_my_account() FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='anon') THEN
        REVOKE ALL ON FUNCTION delete_my_account() FROM anon;
    END IF;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION delete_my_account() TO authenticated;
    END IF;
END; $$;

-- Check afterwards (expect one row: authenticated):
--   select grantee from information_schema.routine_privileges
--    where routine_schema='public' and routine_name='delete_my_account' and grantee in ('anon','authenticated','PUBLIC');

-- The public key holds no grant on any table (db/migrations/20261001_anon_grants.sql)
-- Here, where it was applied to the live database: after the owner-only functions it gives back
-- to signed-in visitors, and before the site_* functions below, which grant themselves. It was
-- missing from this file until 2026-10-12, when a database built from it (staging) answered the
-- public key with empty lists where the live one refuses.
-- Repeatable. Applied 2026-10-04 (audit/findings.md S1; public-API audit of 2026-10-01).
-- The site's public key (anon) should hold nothing, and signed-in visitors (authenticated)
-- exactly what docs/assets/app.js calls for them: fpl_owner_data and lock_fpl_transfers /
-- unlock_fpl_transfers, which answer only the owner (20261004_fpl_owner_login.sql), and
-- delete_my_account. Until 2026-10-04 this file gave the passphrase versions of the first three
-- to anon as well; that is how it was first run.
-- Before it, anon and authenticated held every privilege on almost every table, so row level security with no policies is the only
-- barrier, and a new table gets the same grants the moment it is created.
-- 1. Row level security on the eight tables that db/schema.sql never gave it (live already has it).
-- 2. Take every table, view, sequence and function grant in public away from anon, authenticated
--    and PUBLIC, then give signed-in visitors back the functions the site uses.
-- 3. New tables, sequences and functions made by the role running this (postgres) start closed.
-- The pipeline (DATABASE_URL, postgres) and local_readonly are not touched. After this, anon
-- reads of the other tables answer 401 instead of 200 with no rows.
-- When applied, append this file to db/schema.sql as the other migrations are.
ALTER TABLE fixture_player_ranks   ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_career_checks   ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_career_teams    ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_overrides       ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_position_ranks  ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_projected_ranks ENABLE ROW LEVEL SECURITY;
ALTER TABLE player_season_ranks    ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_squads            ENABLE ROW LEVEL SECURITY;

DO $$ DECLARE r text; f regprocedure; BEGIN
    -- Functions one by one, so an extension's functions that happen to live in public are left alone
    FOR f IN SELECT p.oid::regprocedure FROM pg_proc p
             WHERE p.pronamespace = 'public'::regnamespace
               AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC', f);
        FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
            IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
                EXECUTE format('REVOKE ALL ON FUNCTION %s FROM %I', f, r);
            END IF;
        END LOOP;
    END LOOP;
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);      -- views too
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %I', r);
        END IF;
    END LOOP;
    -- Signed-in visitors only: deleting their own account (20261004_delete_my_account.sql) and the
    -- owner-only FPL functions (20261004_fpl_owner_login.sql). Each is skipped until it exists.
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        FOREACH r IN ARRAY ARRAY['delete_my_account()', 'fpl_owner_data(integer)',
                                 'lock_fpl_transfers(integer, integer, integer, jsonb)',
                                 'unlock_fpl_transfers(integer, integer, integer)'] LOOP
            IF to_regprocedure(r) IS NOT NULL THEN
                EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO authenticated', r);
            END IF;
        END LOOP;
    END IF;
END; $$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
-- PUBLIC's EXECUTE on new functions is a database-wide default, which a per-schema revoke can't
-- remove: this covers functions this role creates in any schema.
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Check afterwards (each should return no rows). Tables made in the dashboard's Table editor may
-- be created by another role (supabase_admin), whose defaults this can't change: re-run the checks
-- after adding one there.
--   select relname from pg_class where relnamespace='public'::regnamespace and relkind in ('r','p')
--     and not relrowsecurity;
--   select grantee, table_name, privilege_type from information_schema.role_table_grants
--     where table_schema='public' and grantee in ('anon','authenticated','PUBLIC');
--   select p.oid::regprocedure from pg_proc p where p.pronamespace='public'::regnamespace
--     and has_function_privilege('anon', p.oid, 'execute');

-- Trigger functions: fixed search_path (db/migrations/20261004_guard_search_path.sql)

-- Repeatable. Applied 2026-10-04.
-- Supabase's Security Advisor warns that the eight trigger functions behind the append-only
-- tables have no fixed search_path ("Function Search Path Mutable"). They read only tables in
-- public, so pinning the path changes nothing they do; it stops a same-named object in another
-- schema being picked up instead. Also in db/schema.sql.
ALTER FUNCTION prevent_model_version_mutation() SET search_path = public, pg_temp;
ALTER FUNCTION guard_match_snapshot()           SET search_path = public, pg_temp;
ALTER FUNCTION guard_lineup_snapshot()          SET search_path = public, pg_temp;
ALTER FUNCTION guard_paper_evidence()           SET search_path = public, pg_temp;
ALTER FUNCTION guard_player_history()           SET search_path = public, pg_temp;
ALTER FUNCTION guard_squad_transfer_evidence()  SET search_path = public, pg_temp;
ALTER FUNCTION guard_fpl_evidence()             SET search_path = public, pg_temp;
ALTER FUNCTION guard_fantasy_fixture_snapshot() SET search_path = public, pg_temp;

-- Check afterwards (expect no rows):
--   select p.proname from pg_proc p where p.pronamespace='public'::regnamespace
--     and (p.proname like 'guard\_%' or p.proname = 'prevent_model_version_mutation')
--     and not exists (select 1 from unnest(coalesce(p.proconfig, '{}')) c where c like 'search_path=%');

-- The site's data in the database (db/migrations/20261004_site_docs.sql)

-- Additive and repeatable. Applied 2026-10-04.
-- The site's data in the database (audit/db-api-plan.md; owner's go-ahead 2026-10-04). Step 1 of
-- the move away from docs/data: every file the export publishes is also kept here, one row per
-- file, keyed by its path without ".json" ('matches', 'clubs/42'). The export writes the rows
-- (export.mirror_site_docs); nothing on the site reads them yet.
--   site.docs    in its own schema, which the Data API doesn't expose: no key can reach the table.
--   site_doc()   the only way in. Fixed SQL, one row by primary key, 3 second limit.
--   paid         rows marked paid are never returned by site_doc. A later migration adds the
--                subscriber check; until then nothing is marked paid.
-- Also in db/schema.sql.
CREATE SCHEMA IF NOT EXISTS site;
REVOKE ALL ON SCHEMA site FROM PUBLIC;

CREATE TABLE IF NOT EXISTS site.docs (
    key text PRIMARY KEY CHECK (key ~ '^[a-z_]+(/[0-9]+)?$'),
    body jsonb NOT NULL,
    sha256 text NOT NULL,                       -- of the published file: unchanged rows aren't rewritten
    paid boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE site.docs ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.docs FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_doc(p_key text) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' SET statement_timeout = '3s' AS $$
    SELECT body FROM site.docs WHERE key = p_key AND NOT paid;
$$;

REVOKE ALL ON FUNCTION public.site_doc(text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON SCHEMA site FROM %I', r);
            EXECUTE format('REVOKE ALL ON site.docs FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_doc(text) TO %I', r);
        END IF;
    END LOOP;
END; $$;

-- Check afterwards:
--   select has_schema_privilege('anon', 'site', 'usage'), has_table_privilege('anon', 'site.docs', 'select');   -- f, f
--   select count(*), pg_size_pretty(pg_total_relation_size('site.docs')) from site.docs;    -- after the next export: about 9,700 rows
--   select jsonb_typeof(public.site_doc('rankings'));                                       -- object

-- Repeatable. Applied 2026-10-05.
-- Step 3 of the move away from docs/data (audit/db-api-plan.md): the site reads its data through
-- site_doc(). A file on GitHub Pages is kept by the browser for as long as its content hash stands
-- (data/manifest.json); a database row needs the same, or every visit downloads everything again.
--   p_v          the 16-character content hash the site has for the row (from the 'manifest' row).
--                When it is the row's hash the answer may be kept for a year: the address changes
--                when the content does. Without it, or with a stale one, the answer is not kept.
--   site_doc()   still the only way in, still one row by primary key, still never a paid row.
-- The one-argument function is replaced, not kept: two functions that both answer
-- site_doc(p_key) would make the call ambiguous.
-- Also in db/schema.sql.
BEGIN;

DROP FUNCTION IF EXISTS public.site_doc(text);

CREATE OR REPLACE FUNCTION public.site_doc(p_key text, p_v text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' SET statement_timeout = '3s' AS $$
DECLARE
    doc record;
BEGIN
    SELECT body, sha256 INTO doc FROM site.docs WHERE key = p_key AND NOT paid;
    PERFORM pg_catalog.set_config('response.headers',
        CASE WHEN doc.sha256 IS NOT NULL AND p_v = pg_catalog.left(doc.sha256, 16)
             THEN '[{"Cache-Control": "public, max-age=31536000, immutable"}]'
             ELSE '[{"Cache-Control": "no-cache"}]' END, true);
    RETURN doc.body;
END; $$;

REVOKE ALL ON FUNCTION public.site_doc(text, text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_doc(text, text) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

-- Check afterwards:
--   select jsonb_typeof(public.site_doc('rankings'));                                        -- object
--   select jsonb_typeof(public.site_doc('rankings', left(sha256, 16))) from site.docs where key = 'rankings';   -- object
--   select has_table_privilege('anon', 'site.docs', 'select');                               -- f

-- Repeatable. Applied 2026-10-05.
-- site_doc() was slow on the big rows: 2 to 4 seconds for 'players' (5 MB) and over the anon
-- role's 3 second limit for 'lineups_history' (8 MB), more so with several readers at once
-- (measured 2026-10-05, the day the site started reading the table). The time went on rebuilding
-- the JSON on every read: the row was stored as jsonb, turned back into text, wrapped by the
-- Data API and unwrapped again. Now nothing is rebuilt:
--   body         is json, not jsonb: the published file's own text, stored and returned as it is.
--                Nothing queries inside it, which is all jsonb was for.
--   site_doc()   returns the "application/json" domain, which tells the Data API (PostgREST 12+)
--                that the value is already the response body. A key with no row answers null,
--                as before.
-- Also in db/schema.sql.
BEGIN;

ALTER TABLE site.docs ALTER COLUMN body TYPE json USING body::json;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_type t JOIN pg_catalog.pg_namespace n ON n.oid = t.typnamespace
                   WHERE n.nspname = 'public' AND t.typname = 'application/json') THEN
        CREATE DOMAIN public."application/json" AS json;
    END IF;
END; $$;

DROP FUNCTION IF EXISTS public.site_doc(text, text);     -- the return type changes, so it can't be replaced in place

CREATE FUNCTION public.site_doc(p_key text, p_v text DEFAULT NULL) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    doc record;
BEGIN
    SELECT body, sha256 INTO doc FROM site.docs WHERE key = p_key AND NOT paid;
    PERFORM pg_catalog.set_config('response.headers',
        CASE WHEN doc.sha256 IS NOT NULL AND p_v = pg_catalog.left(doc.sha256, 16)
             THEN '[{"Cache-Control": "public, max-age=31536000, immutable"}]'
             ELSE '[{"Cache-Control": "no-cache"}]' END, true);
    RETURN coalesce(doc.body, 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_doc(text, text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_doc(text, text) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';      -- the Data API picks up the new return type straight away

-- Check afterwards:
--   select pg_typeof(body) from site.docs limit 1;                                           -- json
--   select left(public.site_doc('manifest')::text, 20), public.site_doc('nothing_here')::text;   -- {"files": ...   null
--   select has_table_privilege('anon', 'site.docs', 'select');                               -- f
-- To go back: run db/migrations/20261005_site_doc_cache.sql again after
--   DROP FUNCTION public.site_doc(text, text);   (the column can stay json)

-- Repeatable. Applied 2026-10-05.
-- A match's line-ups, asked for when its card is opened (owner, 2026-10-05: a page gets the data
-- it shows, when it shows it). Until now the export worked out every match's line-ups ahead of
-- time (2.7 MB inside players.json, then 7,000 one-match files for a few hours). They are already
-- in the database, so the site asks for one match's:
--   site_lineups(fixture)   {"id", "xi", "actual", "prematch"}, each {team: [[player, name, role, rank], ...]}
--                           or null. xi: the predicted XI. actual: the XI that started, for a
--                           finished match from the last 21 days (export.PAST_DAYS), each player
--                           with his rank going into it. prematch: the XI the model predicted
--                           before the team sheet was first seen. The same rows, rules and order
--                           the export used (export_players before this), nothing more.
-- Fixed SQL, one match by its id, definer's rights with an empty search path; the tables
-- themselves stay closed to the public key. The answer is not kept by the browser: a line-up
-- can change before kick-off.
-- fixture_player_ranks had no index (it is truncated and copied every night); one is added so
-- a match's ranks are a lookup, not a scan of 945,000 rows.
-- Needs public."application/json" (20261005_site_doc_raw.sql). Also in db/schema.sql.
BEGIN;

CREATE INDEX IF NOT EXISTS fixture_player_ranks_fixture_idx ON public.fixture_player_ranks (fixture_id, player_id);

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'xi', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t),
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, coalesce(r.player_rank, p.current_rank)::float8)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', (e.v->>'player_rating')::float8)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select left(public.site_lineups((select fixture_id from predicted_lineups limit 1))::text, 120);   -- {"id" : ..., "xi" : {...
--   select public.site_lineups(1)::text;                                                                -- every part null
--   select has_table_privilege('anon', 'public.predicted_lineups', 'select');                           -- f

-- Repeatable. Applied 2026-10-05. The function was replaced the same day by
-- 20261005_site_lineup_history_fast.sql: this version read every row on every request.
-- The Line-up record's reconstructed history, asked for as it is shown (owner, 2026-10-05: a page
-- gets the data it shows). Until now the site downloaded every scored line-up (63,000 rows,
-- 6.5 MB) and added them up in the browser to show four totals, a few tables and 50 rows.
--   site.lineup_history    one row per team line-up, scored by the export in Python
--                          (export.export_lineup_history; rewritten whole on each run). In the
--                          site schema, which the Data API doesn't expose.
--   site_lineup_history()  the totals, tables and the newest p_limit rows for a range (p_days:
--                          the last so many days, null for all) and competitions (p_leagues, null
--                          for all), with the names of the clubs and players in them and no
--                          others. The same sums the browser did, so the tab reads the same.
-- Fixed SQL, definer's rights with an empty search path, at most 1,000 rows listed.
-- Needs public."application/json" (20261005_site_doc_raw.sql). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS site.lineup_history (
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    kickoff timestamptz NOT NULL,
    day date NOT NULL,                       -- the match date, as the tab shows it
    league_id integer,
    opponent_id integer,
    home boolean NOT NULL,
    correct smallint NOT NULL,               -- starters the predicted XI named
    roles_right smallint NOT NULL,           -- of them, put where they played
    roles_known smallint NOT NULL,           -- of them, with both positions known
    lines smallint[] NOT NULL,               -- [starters, of them named] for GK, DEF, MID, FWD
    missed integer[] NOT NULL,               -- starters it left out
    wrong integer[] NOT NULL,                -- players it picked instead
    PRIMARY KEY (fixture_id, team_id)
);
ALTER TABLE site.lineup_history ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.lineup_history FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_lineup_history(p_days integer DEFAULT NULL, p_leagues integer[] DEFAULT NULL,
                                                      p_limit integer DEFAULT 50) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH h AS (SELECT * FROM site.lineup_history),
        -- the chosen range, before the competition menu (the menu's counts come from this)
        scope AS (SELECT * FROM h WHERE p_days IS NULL
                     OR h.day::timestamp + interval '12 hours' >= (pg_catalog.now() AT TIME ZONE 'UTC') - pg_catalog.make_interval(days => p_days)),
        -- pos: a line-up's place oldest first, so clubs and competitions that tie stay in the order they first appear
        list AS (SELECT scope.*, pg_catalog.row_number() OVER (ORDER BY scope.kickoff, scope.fixture_id, scope.team_id) AS pos
                 FROM scope WHERE p_leagues IS NULL OR scope.league_id = ANY (p_leagues)),
        t AS (SELECT count(*) AS n, coalesce(sum(correct), 0) AS correct, count(*) FILTER (WHERE correct = 11) AS perfect,
                     coalesce(sum(roles_right), 0) AS roles_right, coalesce(sum(roles_known), 0) AS roles_known,
                     count(DISTINCT fixture_id) AS matches, min(day) AS first, max(day) AS last FROM list),
        -- average per day; per week past four weeks, per month past six months
        step AS (SELECT CASE WHEN t.last - t.first > 183 THEN 'month' WHEN t.last - t.first > 28 THEN 'week' ELSE 'day' END AS unit FROM t),
        shown AS (SELECT * FROM list ORDER BY kickoff DESC, fixture_id DESC, team_id DESC
                  LIMIT least(greatest(coalesce(p_limit, 50), 1), 1000)),
        tally AS (SELECT 'missed' AS kind, u.player, l.team_id, l.kickoff, l.fixture_id FROM list l, pg_catalog.unnest(l.missed) u(player)
                  UNION ALL
                  SELECT 'wrong', u.player, l.team_id, l.kickoff, l.fixture_id FROM list l, pg_catalog.unnest(l.wrong) u(player)),
        -- the players it got wrong most often (twice or more), each with the club of his first row: the top
        -- 15 by times, with everyone level with the 15th (the page puts those in name order and cuts)
        often AS (SELECT x.kind, x.player, x.n, x.team_id FROM (
                      SELECT g.kind, g.player, g.n, g.team_id, pg_catalog.rank() OVER (PARTITION BY g.kind ORDER BY g.n DESC) AS place
                      FROM (SELECT kind, player, count(*) AS n,
                                   (pg_catalog.array_agg(team_id ORDER BY kickoff, fixture_id, team_id))[1] AS team_id
                            FROM tally GROUP BY kind, player HAVING count(*) >= 2) g) x
                  WHERE x.place <= 15),
        club AS (SELECT team_id, count(*) AS n, sum(correct) AS correct, count(*) FILTER (WHERE correct = 11) AS perfect, min(pos) AS pos
                 FROM list GROUP BY team_id)
        SELECT pg_catalog.json_build_object(
            'available', true,
            'any', EXISTS (SELECT 1 FROM h),
            'leagues', (SELECT coalesce(pg_catalog.json_agg(x.league_id), '[]'::json) FROM (SELECT DISTINCT league_id FROM h) x),
            'scope', (SELECT coalesce(pg_catalog.json_object_agg(x.league_id, x.n), '{}'::json)
                      FROM (SELECT league_id, count(*) AS n FROM scope GROUP BY league_id) x),
            'total', t.n, 'correct', t.correct, 'perfect', t.perfect, 'roles_right', t.roles_right, 'roles_known', t.roles_known,
            'matches', t.matches, 'first', t.first, 'last', t.last,
            'counts', (SELECT coalesce(pg_catalog.json_object_agg(x.correct, x.n), '{}'::json)
                       FROM (SELECT correct, count(*) AS n FROM list GROUP BY correct) x),
            'step', step.unit,
            'trend', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.k, x.n, x.correct, x.perfect) ORDER BY x.k DESC), '[]'::json)
                      FROM (SELECT pg_catalog.date_trunc(step.unit, l.day::timestamp)::date AS k, count(*) AS n, sum(l.correct) AS correct,
                                   count(*) FILTER (WHERE l.correct = 11) AS perfect
                            FROM list l GROUP BY 1) x),
            'lines', (SELECT pg_catalog.json_build_array(sum(lines[1]), sum(lines[2]), sum(lines[3]), sum(lines[4]),
                                                         sum(lines[5]), sum(lines[6]), sum(lines[7]), sum(lines[8])) FROM list),
            'comps', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.league_id, x.n, x.correct, x.perfect, x.roles_right, x.roles_known) ORDER BY x.pos), '[]'::json)
                      FROM (SELECT league_id, count(*) AS n, sum(correct) AS correct, count(*) FILTER (WHERE correct = 11) AS perfect,
                                   sum(roles_right) AS roles_right, sum(roles_known) AS roles_known, min(pos) AS pos FROM list GROUP BY league_id) x),
            'clubs', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.team_id, c.n, c.correct, c.perfect) ORDER BY c.pos), '[]'::json) FROM club c),
            'missed', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                       FROM often o WHERE o.kind = 'missed'),
            'wrong', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                      FROM often o WHERE o.kind = 'wrong'),
            'missed_total', (SELECT coalesce(sum(pg_catalog.cardinality(missed)), 0) FROM list),
            -- the line-ups on screen, newest first: [date, team, opponent, home, competition, right, missed]
            'rows', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(s.day, s.team_id, s.opponent_id, s.home::int, s.league_id, s.correct,
                                                                                    pg_catalog.to_json(s.missed))
                                                         ORDER BY s.kickoff DESC, s.fixture_id DESC, s.team_id DESC), '[]'::json) FROM shown s),
            -- names for the ids above, and no others
            'teams', (SELECT coalesce(pg_catalog.json_object_agg(tm.team_id, tm.name), '{}'::json) FROM public.teams tm
                      WHERE tm.team_id IN (SELECT team_id FROM club UNION SELECT opponent_id FROM shown UNION SELECT team_id FROM often)),
            'players', (SELECT coalesce(pg_catalog.json_object_agg(pp.player_id, pp.name), '{}'::json) FROM public.players pp
                        WHERE pp.player_id IN (SELECT player FROM often UNION SELECT pg_catalog.unnest(missed) FROM shown)))
        FROM t, step
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineup_history(integer, integer[], integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON site.lineup_history FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineup_history(integer, integer[], integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select has_table_privilege('anon', 'site.lineup_history', 'select');                    -- f
--   select public.site_lineup_history()::json->>'any';                                      -- false until the next export, then true
--   select public.site_lineup_history(30, '{39}', 5)::json->>'total';                       -- after it: Premier League line-ups in the last 30 days

-- Repeatable. Applied 2026-10-05.
-- site_lineup_history() was too slow for the whole history. Measured on 2026-10-05, the evening
-- it went live: about 2 seconds for all 63,369 line-ups against the public key's 3 second limit
-- (filtered views 0.3 to 0.5 seconds), and several at once failed. It read every row for each
-- total, and unpacked 340,000 missed and wrong picks, on every request, for figures that only
-- change when the export runs. Now:
--   site.lineup_history_teams, _days, _often   the whole history counted once per export: per
--                          competition and club, per competition and match date, and per player
--                          the model got wrong and competition. A few hundred to a few thousand
--                          short rows each.
--   site.lineup_history_refresh()   fills them from site.lineup_history. The export calls it after
--                          rewriting that table (export.export_lineup_history); this migration
--                          calls it once, so no export is needed first.
--   site_lineup_history()  same arguments, same answer. The whole history is summed from the
--                          counted tables; a range (a year is under 10,000 line-ups) is counted
--                          from the rows, found by an index on the match date. The rows listed
--                          come by an index, newest first.
-- On a copy of the data the answers were identical to the first version's in fourteen
-- combinations of range, competitions and rows listed, and the whole history took 38 ms where it
-- had taken 592.
-- Needs 20261005_site_lineup_history.sql. Also in db/schema.sql.
BEGIN;

-- counted once per export, so the whole history is read from a few hundred rows, not 63,000
CREATE TABLE IF NOT EXISTS site.lineup_history_teams (      -- per competition and club
    league_id integer, team_id integer NOT NULL,
    n integer NOT NULL, correct integer NOT NULL, perfect integer NOT NULL, roles_right integer NOT NULL, roles_known integer NOT NULL,
    counts integer[] NOT NULL,               -- line-ups by starters named, 0 to 11
    lines integer[] NOT NULL,                -- [starters, of them named] for GK, DEF, MID, FWD, added up
    pos bigint[] NOT NULL                    -- its first line-up: [kick-off in seconds, fixture, team]
);
CREATE TABLE IF NOT EXISTS site.lineup_history_days (       -- per competition and match date
    league_id integer, day date NOT NULL,
    n integer NOT NULL, correct integer NOT NULL, perfect integer NOT NULL, matches integer NOT NULL
);
CREATE TABLE IF NOT EXISTS site.lineup_history_often (      -- per player it got wrong, and competition
    kind text NOT NULL,                      -- 'missed': started but not picked; 'wrong': picked but didn't start
    player integer NOT NULL, league_id integer,
    n integer NOT NULL,
    pos bigint[] NOT NULL                    -- the first line-up it happened in
);
CREATE INDEX IF NOT EXISTS lineup_history_day_idx ON site.lineup_history (day);
CREATE INDEX IF NOT EXISTS lineup_history_newest_idx ON site.lineup_history (kickoff DESC, fixture_id DESC, team_id DESC);

DO $$ DECLARE t text; r text; BEGIN
    FOREACH t IN ARRAY ARRAY['site.lineup_history_teams', 'site.lineup_history_days', 'site.lineup_history_often'] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC', t);
        FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
            IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
                EXECUTE format('REVOKE ALL ON %s FROM %I', t, r);
            END IF;
        END LOOP;
    END LOOP;
END; $$;

CREATE OR REPLACE FUNCTION site.lineup_history_refresh() RETURNS void
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    DELETE FROM site.lineup_history_teams;
    INSERT INTO site.lineup_history_teams (league_id, team_id, n, correct, perfect, roles_right, roles_known, counts, lines, pos)
    SELECT h.league_id, h.team_id, count(*), sum(h.correct), count(*) FILTER (WHERE h.correct = 11), sum(h.roles_right), sum(h.roles_known),
           ARRAY[count(*) FILTER (WHERE h.correct = 0), count(*) FILTER (WHERE h.correct = 1), count(*) FILTER (WHERE h.correct = 2),
                 count(*) FILTER (WHERE h.correct = 3), count(*) FILTER (WHERE h.correct = 4), count(*) FILTER (WHERE h.correct = 5),
                 count(*) FILTER (WHERE h.correct = 6), count(*) FILTER (WHERE h.correct = 7), count(*) FILTER (WHERE h.correct = 8),
                 count(*) FILTER (WHERE h.correct = 9), count(*) FILTER (WHERE h.correct = 10), count(*) FILTER (WHERE h.correct = 11)],
           ARRAY[sum(h.lines[1]), sum(h.lines[2]), sum(h.lines[3]), sum(h.lines[4]), sum(h.lines[5]), sum(h.lines[6]), sum(h.lines[7]), sum(h.lines[8])],
           min(ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id])
    FROM site.lineup_history h GROUP BY h.league_id, h.team_id;
    DELETE FROM site.lineup_history_days;
    INSERT INTO site.lineup_history_days (league_id, day, n, correct, perfect, matches)
    SELECT h.league_id, h.day, count(*), sum(h.correct), count(*) FILTER (WHERE h.correct = 11), count(DISTINCT h.fixture_id)
    FROM site.lineup_history h GROUP BY h.league_id, h.day;
    DELETE FROM site.lineup_history_often;
    INSERT INTO site.lineup_history_often (kind, player, league_id, n, pos)
    SELECT u.kind, u.player, h.league_id, count(*), min(ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id])
    FROM site.lineup_history h,
         LATERAL (SELECT 'missed' AS kind, pg_catalog.unnest(h.missed) AS player
                  UNION ALL SELECT 'wrong', pg_catalog.unnest(h.wrong)) u
    GROUP BY u.kind, u.player, h.league_id;
    ANALYZE site.lineup_history;
    ANALYZE site.lineup_history_teams;
    ANALYZE site.lineup_history_days;
    ANALYZE site.lineup_history_often;
END; $$;
REVOKE ALL ON FUNCTION site.lineup_history_refresh() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_lineup_history(p_days integer DEFAULT NULL, p_leagues integer[] DEFAULT NULL,
                                                      p_limit integer DEFAULT 50) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH since AS (-- the first match date in the range: a match counts from noon on its day
                       SELECT ((pg_catalog.now() AT TIME ZONE 'UTC') - pg_catalog.make_interval(days => p_days) + interval '12 hours'
                               - interval '1 microsecond')::date AS day),
        -- The range's line-ups added up per competition and club, and per competition and match
        -- date: read ready-counted for the whole history, counted from the rows for a range (a
        -- year is under 10,000 of them). Everything below is summed from these, so the whole
        -- history costs no more than a week. pos: a group's first line-up, as an array that sorts
        -- oldest first.
        teams AS (SELECT a.league_id, a.team_id, a.n, a.correct, a.perfect, a.roles_right, a.roles_known, a.counts, a.lines, a.pos
                  FROM site.lineup_history_teams a WHERE p_days IS NULL
                  UNION ALL
                  SELECT h.league_id, h.team_id, count(*)::int, sum(h.correct)::int, (count(*) FILTER (WHERE h.correct = 11))::int,
                         sum(h.roles_right)::int, sum(h.roles_known)::int,
                         ARRAY[count(*) FILTER (WHERE h.correct = 0), count(*) FILTER (WHERE h.correct = 1), count(*) FILTER (WHERE h.correct = 2),
                               count(*) FILTER (WHERE h.correct = 3), count(*) FILTER (WHERE h.correct = 4), count(*) FILTER (WHERE h.correct = 5),
                               count(*) FILTER (WHERE h.correct = 6), count(*) FILTER (WHERE h.correct = 7), count(*) FILTER (WHERE h.correct = 8),
                               count(*) FILTER (WHERE h.correct = 9), count(*) FILTER (WHERE h.correct = 10), count(*) FILTER (WHERE h.correct = 11)]::int[],
                         ARRAY[sum(h.lines[1]), sum(h.lines[2]), sum(h.lines[3]), sum(h.lines[4]), sum(h.lines[5]), sum(h.lines[6]), sum(h.lines[7]), sum(h.lines[8])]::int[],
                         min(ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id])
                  FROM site.lineup_history h, since WHERE p_days IS NOT NULL AND h.day >= since.day GROUP BY h.league_id, h.team_id),
        days AS (SELECT a.league_id, a.day, a.n, a.correct, a.perfect, a.matches FROM site.lineup_history_days a WHERE p_days IS NULL
                 UNION ALL
                 SELECT h.league_id, h.day, count(*)::int, sum(h.correct)::int, (count(*) FILTER (WHERE h.correct = 11))::int, (count(DISTINCT h.fixture_id))::int
                 FROM site.lineup_history h, since WHERE p_days IS NOT NULL AND h.day >= since.day GROUP BY h.league_id, h.day),
        -- ... and for the chosen competitions (teams itself is the range before the menu, for the menu's counts)
        lt AS (SELECT * FROM teams WHERE p_leagues IS NULL OR teams.league_id = ANY (p_leagues)),
        ld AS (SELECT * FROM days WHERE p_leagues IS NULL OR days.league_id = ANY (p_leagues)),
        t AS (SELECT a.n, a.correct, a.perfect, a.roles_right, a.roles_known, b.matches, b.first, b.last
              FROM (SELECT coalesce(sum(n), 0) AS n, coalesce(sum(correct), 0) AS correct, coalesce(sum(perfect), 0) AS perfect,
                           coalesce(sum(roles_right), 0) AS roles_right, coalesce(sum(roles_known), 0) AS roles_known FROM lt) a,
                   (SELECT coalesce(sum(matches), 0) AS matches, min(day) AS first, max(day) AS last FROM ld) b),
        -- average per day; per week past four weeks, per month past six months
        step AS (SELECT CASE WHEN t.last - t.first > 183 THEN 'month' WHEN t.last - t.first > 28 THEN 'week' ELSE 'day' END AS unit FROM t),
        -- the line-ups listed, newest first
        shown AS (SELECT h.* FROM site.lineup_history h, since
                  WHERE (p_days IS NULL OR h.day >= since.day) AND (p_leagues IS NULL OR h.league_id = ANY (p_leagues))
                  ORDER BY h.kickoff DESC, h.fixture_id DESC, h.team_id DESC
                  LIMIT least(greatest(coalesce(p_limit, 50), 1), 1000)),
        -- the players it got wrong, by competition: ready-counted for the whole history, from the rows for a range
        tally AS (SELECT o.kind, o.player, o.n, o.pos FROM site.lineup_history_often o
                  WHERE p_days IS NULL AND (p_leagues IS NULL OR o.league_id = ANY (p_leagues))
                  UNION ALL
                  SELECT u.kind, u.player, 1, ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id]
                  FROM site.lineup_history h, since,
                       LATERAL (SELECT 'missed' AS kind, pg_catalog.unnest(h.missed) AS player
                                UNION ALL SELECT 'wrong', pg_catalog.unnest(h.wrong)) u
                  WHERE p_days IS NOT NULL AND h.day >= since.day AND (p_leagues IS NULL OR h.league_id = ANY (p_leagues))),
        -- the ones it got wrong most often (twice or more), each with the club of his first row: the top
        -- 15 by times, with everyone level with the 15th (the page puts those in name order and cuts)
        often AS (SELECT x.kind, x.player, x.n, x.team_id FROM (
                      SELECT g.kind, g.player, g.n, g.team_id, pg_catalog.rank() OVER (PARTITION BY g.kind ORDER BY g.n DESC) AS place
                      FROM (SELECT kind, player, sum(n) AS n, (min(pos))[3]::int AS team_id
                            FROM tally GROUP BY kind, player HAVING sum(n) >= 2) g) x
                  WHERE x.place <= 15),
        club AS (SELECT team_id, sum(n) AS n, sum(correct) AS correct, sum(perfect) AS perfect, min(pos) AS pos FROM lt GROUP BY team_id)
        SELECT pg_catalog.json_build_object(
            'available', true,
            'any', EXISTS (SELECT 1 FROM site.lineup_history),
            'leagues', (SELECT coalesce(pg_catalog.json_agg(x.league_id ORDER BY x.league_id), '[]'::json) FROM (SELECT league_id FROM site.lineup_history_teams GROUP BY league_id) x),
            'scope', (SELECT coalesce(pg_catalog.json_object_agg(x.league_id, x.n), '{}'::json)
                      FROM (SELECT league_id, sum(n) AS n FROM teams GROUP BY league_id) x),
            'total', t.n, 'correct', t.correct, 'perfect', t.perfect, 'roles_right', t.roles_right, 'roles_known', t.roles_known,
            'matches', t.matches, 'first', t.first, 'last', t.last,
            'counts', (SELECT coalesce(pg_catalog.json_object_agg(x.k, x.n), '{}'::json)
                       FROM (SELECT u.i - 1 AS k, sum(u.v) AS n FROM lt, pg_catalog.unnest(lt.counts) WITH ORDINALITY u(v, i)
                             GROUP BY u.i HAVING sum(u.v) > 0) x),
            'step', step.unit,
            'trend', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.k, x.n, x.correct, x.perfect) ORDER BY x.k DESC), '[]'::json)
                      FROM (SELECT pg_catalog.date_trunc(step.unit, l.day::timestamp)::date AS k, sum(l.n) AS n, sum(l.correct) AS correct,
                                   sum(l.perfect) AS perfect
                            FROM ld l GROUP BY 1) x),
            'lines', (SELECT coalesce(pg_catalog.json_agg(x.s ORDER BY x.i), '[null,null,null,null,null,null,null,null]'::json)
                      FROM (SELECT u.i, sum(u.v) AS s FROM lt, pg_catalog.unnest(lt.lines) WITH ORDINALITY u(v, i) GROUP BY u.i) x),
            'comps', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.league_id, x.n, x.correct, x.perfect, x.roles_right, x.roles_known) ORDER BY x.pos), '[]'::json)
                      FROM (SELECT league_id, sum(n) AS n, sum(correct) AS correct, sum(perfect) AS perfect,
                                   sum(roles_right) AS roles_right, sum(roles_known) AS roles_known, min(pos) AS pos FROM lt GROUP BY league_id) x),
            'clubs', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.team_id, c.n, c.correct, c.perfect) ORDER BY c.pos), '[]'::json) FROM club c),
            'missed', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                       FROM often o WHERE o.kind = 'missed'),
            'wrong', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                      FROM often o WHERE o.kind = 'wrong'),
            'missed_total', (SELECT coalesce(sum(n), 0) FROM tally WHERE kind = 'missed'),
            -- the line-ups on screen, newest first: [date, team, opponent, home, competition, right, missed]
            'rows', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(s.day, s.team_id, s.opponent_id, s.home::int, s.league_id, s.correct,
                                                                                    pg_catalog.to_json(s.missed))
                                                         ORDER BY s.kickoff DESC, s.fixture_id DESC, s.team_id DESC), '[]'::json) FROM shown s),
            -- names for the ids above, and no others
            'teams', (SELECT coalesce(pg_catalog.json_object_agg(tm.team_id, tm.name), '{}'::json) FROM public.teams tm
                      WHERE tm.team_id IN (SELECT team_id FROM club UNION SELECT opponent_id FROM shown UNION SELECT team_id FROM often)),
            'players', (SELECT coalesce(pg_catalog.json_object_agg(pp.player_id, pp.name), '{}'::json) FROM public.players pp
                        WHERE pp.player_id IN (SELECT player FROM often UNION SELECT pg_catalog.unnest(missed) FROM shown)))
        FROM t, step
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineup_history(integer, integer[], integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION site.lineup_history_refresh() FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineup_history(integer, integer[], integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

SELECT site.lineup_history_refresh();       -- count what the last export stored

COMMIT;

-- Check afterwards:
--   select (select count(*) from site.lineup_history_teams), (select count(*) from site.lineup_history_days), (select count(*) from site.lineup_history_often);   -- a few hundred, about 15,000, about 37,000
--   select public.site_lineup_history()::json->>'total';                                   -- 63,369 on 2026-10-05
--   select has_table_privilege('anon', 'site.lineup_history_teams', 'select');             -- f

-- Repeatable. Applied 2026-10-05.
-- The matches as rows in the database, not as files (owner, 2026-10-05: convert Matches and the
-- match model detail to tables and queries, with Players to follow). First use: a match's model
-- detail, which was one stored file per match (4,088 of them).
--   site.matches             one row per match on the site: when, who, its competition, the match
--                            as the site draws it (data: an array in the order of the export's
--                            SITE_MATCH_FIELDS), the key reasons its card shows and the full model
--                            detail. Rewritten whole by each export (export.store_matches). In the
--                            site schema, which the Data API doesn't expose.
--   site_match_detail(fixture)   {"id", "why"} for one match on the site (why is null where the
--                            prediction has no breakdown), or null for a match that isn't there.
-- The queries for a day's, a club's and a competition's matches come in a later migration; the
-- indexes they need are here so the table doesn't have to be rebuilt.
-- Needs public."application/json" (20261005_site_doc_raw.sql). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS site.matches (
    fixture_id integer PRIMARY KEY,
    kickoff timestamptz NOT NULL,
    league_id integer,
    home_id integer,
    away_id integer,
    status text,
    data json NOT NULL,
    reasons json,
    why json
);
CREATE INDEX IF NOT EXISTS matches_kickoff_idx ON site.matches (kickoff);
CREATE INDEX IF NOT EXISTS matches_league_idx ON site.matches (league_id, kickoff);
CREATE INDEX IF NOT EXISTS matches_home_idx ON site.matches (home_id, kickoff);
CREATE INDEX IF NOT EXISTS matches_away_idx ON site.matches (away_id, kickoff);
ALTER TABLE site.matches ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.matches FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_match_detail(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN coalesce((SELECT pg_catalog.json_build_object('id', m.fixture_id, 'why', m.why)
                     FROM site.matches m WHERE m.fixture_id = p_fixture), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_match_detail(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON site.matches FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_match_detail(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select has_table_privilege('anon', 'site.matches', 'select');        -- f
--   select public.site_match_detail(1)::text;                            -- null (no such match)
--   select count(*), count(why) from site.matches;                       -- after the next export: about 5,200 and 4,100

-- Repeatable. Applied 2026-10-05.
-- The Matches tab and every other view that shows matches ask the database for the ones they
-- show (owner, 2026-10-05), where each downloaded all 5,200 matches across 80 days (1.2 MB) and
-- the key reasons for 4,100 of them.
--   site_matches(from, to, leagues, team, ids)   the matches that fit every argument given: a
--                          day (kick-off from..to, which the page works out from the visitor's
--                          own clock), a competition's (its rounds), a club's (its page), or a
--                          list of ids (the ones Model vs Market lists). {"matches": the rows in
--                          the export's SITE_MATCH_FIELDS order, oldest first, "reasons": {id:
--                          the key reasons its card shows}}. With no argument it returns nothing,
--                          and never more than 2,000 rows.
--   site_match_days(tz)    what the date controls and the competition menu need without any
--                          match: how many matches (postponed ones left out) each competition has
--                          on each day of the visitor's calendar, the competitions with matches,
--                          and the international ones, most matches first. tz is an IANA zone
--                          name ("Europe/London"); one the database doesn't know counts as UTC.
--   site_match_detail(fixture)   as before, now with the name and code of the model version that
--                          made the prediction, which came from the file of every match's reasons.
--   site.matches.intl      whether it is a national team match (the last of SITE_MATCH_FIELDS),
--                          as a column the menu query can count.
-- Needs 20261005_site_matches.sql. Also in db/schema.sql.
BEGIN;

ALTER TABLE site.matches ADD COLUMN IF NOT EXISTS intl boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION public.site_matches(p_from timestamptz DEFAULT NULL, p_to timestamptz DEFAULT NULL,
                                               p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL,
                                               p_ids integer[] DEFAULT NULL) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'matches', coalesce(pg_catalog.json_agg(x.data ORDER BY x.kickoff, x.fixture_id), '[]'::json),
            'reasons', coalesce(pg_catalog.json_object_agg(x.fixture_id, x.reasons) FILTER (WHERE x.reasons IS NOT NULL), '{}'::json))
        FROM (SELECT m.fixture_id, m.kickoff, m.data, m.reasons FROM site.matches m
              WHERE (p_from IS NOT NULL OR p_to IS NOT NULL OR p_leagues IS NOT NULL OR p_team IS NOT NULL OR p_ids IS NOT NULL)
                AND (p_from IS NULL OR m.kickoff >= p_from) AND (p_to IS NULL OR m.kickoff < p_to)
                AND (p_leagues IS NULL OR m.league_id = ANY (p_leagues))
                AND (p_team IS NULL OR m.home_id = p_team OR m.away_id = p_team)
                AND (p_ids IS NULL OR m.fixture_id = ANY (p_ids))
              ORDER BY m.kickoff, m.fixture_id LIMIT 2000) x
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_match_days(p_tz text DEFAULT 'UTC') RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    tz text := coalesce(pg_catalog.left(p_tz, 64), 'UTC');
BEGIN
    BEGIN
        PERFORM pg_catalog.now() AT TIME ZONE tz;
    EXCEPTION WHEN OTHERS THEN
        tz := 'UTC';
    END;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN pg_catalog.json_build_object(
        'days', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.day, x.league_id, x.n) ORDER BY x.day, x.league_id), '[]'::json)
                 FROM (SELECT (m.kickoff AT TIME ZONE tz)::date AS day, m.league_id, count(*) AS n
                       FROM site.matches m WHERE m.status IS DISTINCT FROM 'PST' GROUP BY 1, 2) x),
        'leagues', (SELECT coalesce(pg_catalog.json_agg(x.league_id ORDER BY x.league_id), '[]'::json)
                    FROM (SELECT m.league_id FROM site.matches m WHERE m.league_id IS NOT NULL GROUP BY 1) x),
        'intl', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.league_id, x.n) ORDER BY x.n DESC, x.league_id), '[]'::json)
                 FROM (SELECT m.league_id, count(*) AS n FROM site.matches m WHERE m.intl GROUP BY 1) x));
END; $$;

CREATE OR REPLACE FUNCTION public.site_match_detail(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN coalesce((SELECT pg_catalog.json_build_object(
                                'id', m.fixture_id, 'why', m.why,
                                'model', (SELECT pg_catalog.json_build_object('name', v.version_name, 'code', pg_catalog.left(v.code_sha, 7))
                                          FROM public.model_versions v WHERE v.model_version_id = m.why->>'model'))
                     FROM site.matches m WHERE m.fixture_id = p_fixture), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_match_days(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_match_detail(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_match_days(text) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_match_detail(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select public.site_matches()::text;                                                     -- {"matches" : [], "reasons" : {}}
--   select json_array_length(public.site_matches(p_leagues => '{39}')::json->'matches');    -- after the next export: the Premier League's matches on the site
--   select json_array_length(public.site_match_days('Europe/London')::json->'days');        -- after it: a row per day and competition

-- Repeatable. Applied 2026-10-05.
-- The players as rows in the database, not as one file (owner, 2026-10-05: convert Players to a
-- table and query functions). Until now every view that showed a player downloaded all 7,500 of
-- them (players.json, 1.4 MB) and filtered, sorted and searched them in the browser.
--   site.players             one row per listed player: the columns the queries filter and sort
--                            on, and the player as the site draws him (data: an array in the
--                            order of the export's SITE_PLAYER_FIELDS). Rewritten whole by each
--                            export (export.store_players). In the site schema, which the Data
--                            API doesn't expose.
--   site_players(...)        the players that fit every argument given, in the order asked for,
--                            p_limit of them from p_offset: {"total": how many fit, "rows": [...]}.
--                            The Players table asks for the 100 rows on screen; a club's page
--                            asks for that club's players (p_teams), a nation's page for that
--                            nationality (p_nats), other views for players by id (p_ids).
--                            With p_count it returns, for the same arguments, how many fit per
--                            league and club ({"counts": [[league, club, n], ...]}): the numbers
--                            in the Players view's competition menu.
--   site_player_facets()     what the Players view's filters need without any player: the age,
--                            Ability and minutes ranges, how many play each position, the clubs
--                            (with the league each is listed under) and the nationalities.
--   site_next_xi(team)       a club's predicted XI for its next match, {"fixture", "players":
--                            [[player, name, position, rank], ...]} in team-sheet order, or null.
--                            Read from predicted_lineups, as the export did for every club at once.
-- Arguments of site_players (all optional; a range is '{from,to}', either end NULL for open):
--   p_ids, p_leagues, p_teams, p_nats   he is one of these players, in one of these leagues, at
--                            one of these clubs, of one of these nationalities
--   p_not_leagues            he isn't in one of these leagues (the view's Exclude chips)
--   p_positions              he plays one of these (his main position, or one he has started in
--                            for a quarter of his minutes over 12 months)
--   p_age, p_ab, p_crank, p_mins   his age, Ability as shown, club's world rank, and minutes
--                            over his last 20 appearances are inside the range
--   p_q, p_words             the search: his name contains p_q (lower case, as typed), or every
--                            word starts a word of his name or of his club's search text. The
--                            page knows the clubs' search text (short forms, leagues, countries),
--                            so each element of p_words is "word|1 if it fits a player with no
--                            club|the ids of the clubs it fits, comma-separated".
--   p_sort, p_groups         "age" (youngest first), "ga" (goals and assists), "pos" (his best
--                            rank in the role groups p_groups), "s0", "s1", ... (a season's rank,
--                            newest first) or "f0", "f1", ... (a projected season); highest
--                            first, blanks last, ties in the export's order. Default "s0".
--   p_limit, p_offset        at most 2,000 rows a call
-- Fixed SQL, definer's rights with an empty search path; the tables stay closed to the public
-- key. Needs public."application/json" (20261005_site_doc_raw.sql). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS site.players (
    player_id integer PRIMARY KEY,
    ord integer NOT NULL,                     -- his place in the export's order (current rank, highest first)
    name_lc text NOT NULL,                    -- his name in lower case
    name_fold text NOT NULL,                  -- and without accents or punctuation, as the site's search folds text
    team_id integer,
    league_id integer,
    age integer,
    nationality text,
    plays text[] NOT NULL,
    ability integer,                          -- this season's rank, rounded as the site shows it
    club_world integer,                       -- his club's place among every ranked club
    minutes integer,
    seasons double precision[] NOT NULL,      -- his rank each season, newest first
    future double precision[] NOT NULL,       -- and each projected season, oldest first
    pos_ranks jsonb NOT NULL,                 -- {role group: his rank as that position}
    ga double precision,                      -- goals + assists this season, goals breaking ties
    data json NOT NULL
);
CREATE INDEX IF NOT EXISTS players_team_idx ON site.players (team_id);
CREATE INDEX IF NOT EXISTS players_league_idx ON site.players (league_id);
CREATE INDEX IF NOT EXISTS players_nationality_idx ON site.players (nationality);
ALTER TABLE site.players ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.players FROM PUBLIC;

-- a club's next predicted XI is looked up by club (the table's key is the fixture and the player)
CREATE INDEX IF NOT EXISTS predicted_lineups_team_idx ON public.predicted_lineups (team_id);

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos') OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.ord, p.data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR (p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_player_facets() RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'players', count(*),
            'age', CASE WHEN min(p.age) IS NOT NULL THEN pg_catalog.json_build_array(min(p.age), max(p.age)) END,
            'ability', CASE WHEN min(p.ability) IS NOT NULL THEN pg_catalog.json_build_array(min(p.ability), max(p.ability)) END,
            'minutes', coalesce(max(p.minutes), 0),
            'positions', (SELECT coalesce(pg_catalog.json_object_agg(x.pos, x.n), '{}'::json)
                          FROM (SELECT r.pos, count(*) AS n FROM site.players q, pg_catalog.unnest(q.plays) r(pos) GROUP BY 1) x),
            -- each club once, with the league of its highest-ranked player
            'clubs', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.team_id, x.league_id) ORDER BY x.ord), '[]'::json)
                      FROM (SELECT DISTINCT ON (q.team_id) q.team_id, q.league_id, q.ord FROM site.players q
                            WHERE q.team_id IS NOT NULL ORDER BY q.team_id, q.ord) x),
            'nats', (SELECT coalesce(pg_catalog.json_agg(x.nationality ORDER BY x.nationality), '[]'::json)
                     FROM (SELECT DISTINCT q.nationality FROM site.players q WHERE q.nationality <> '') x))
        FROM site.players p
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_next_xi(p_team integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN coalesce((
        SELECT pg_catalog.json_build_object(
            'fixture', x.fixture_id,
            -- team-sheet order: keeper, defence right to left, midfield, attack
            'players', pg_catalog.json_agg(
                pg_catalog.json_build_array(x.player_id, x.name, x.position, x.player_rank::float8)
                ORDER BY coalesce(pg_catalog.array_position(
                             ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'], x.position), 99),
                         coalesce(x.player_rank, 0) DESC, x.player_id))
        FROM (SELECT pl.fixture_id, pl.player_id, p.name, pl.position, pl.player_rank
              FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
              WHERE pl.team_id = p_team
                AND pl.fixture_id = (SELECT pl2.fixture_id FROM public.predicted_lineups pl2
                                     JOIN public.fixtures f2 ON f2.fixture_id = pl2.fixture_id
                                     WHERE pl2.team_id = p_team ORDER BY f2.kickoff, pl2.fixture_id LIMIT 1)) x
        GROUP BY x.fixture_id), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_players(integer[], integer[], integer[], text[], integer[], text[], integer[], integer[], integer[], integer[], text, text[], text, text[], integer, integer, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_player_facets() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_next_xi(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON site.players FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_players(integer[], integer[], integer[], text[], integer[], text[], integer[], integer[], integer[], integer[], text, text[], text, text[], integer, integer, boolean) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_player_facets() TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_next_xi(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select has_table_privilege('anon', 'site.players', 'select');                         -- f
--   select public.site_players()::text;                                                   -- {"total" : 0, "rows" : []} until the next export
--   select (public.site_players(p_limit => 1)::json->>'total')::int;                      -- after it: about 7,500
--   select public.site_player_facets()::json->'age';                                      -- after it: [15, 45] or so
--   select left(public.site_next_xi((select team_id from predicted_lineups limit 1))::text, 80);   -- {"fixture" : ..., "players" : [[...

-- Repeatable. Applied 2026-10-05.
-- site_next_xi(team) was slow on the real database: about 0.2 s of work a call, 4 to 7 s each
-- with twenty at once, and some stopped at the public key's 3 second limit. To find a club's
-- next match with a predicted XI, the database walked every fixture in kick-off order from the
-- oldest (124,000 of them) looking for one of that club's, where the club has about thirty.
-- Now it takes the club's own fixtures first (by the index on predicted_lineups.team_id) and
-- picks the earliest of those: 0.4 ms. The answer is the same. (It was fast on the test copy,
-- which only held the fixtures with a predicted line-up.)
-- Replaces the function from 20261005_site_players.sql. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_next_xi(p_team integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    next_fixture integer;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    -- the club's fixtures with a predicted XI, then the earliest (OFFSET 0 keeps the two steps apart)
    SELECT f.fixture_id INTO next_fixture
    FROM (SELECT DISTINCT pl.fixture_id FROM public.predicted_lineups pl WHERE pl.team_id = p_team OFFSET 0) mine
    JOIN public.fixtures f ON f.fixture_id = mine.fixture_id
    ORDER BY f.kickoff, f.fixture_id LIMIT 1;
    RETURN coalesce((
        SELECT pg_catalog.json_build_object(
            'fixture', next_fixture,
            -- team-sheet order: keeper, defence right to left, midfield, attack
            'players', pg_catalog.json_agg(
                pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8)
                ORDER BY coalesce(pg_catalog.array_position(
                             ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'], pl.position), 99),
                         coalesce(pl.player_rank, 0) DESC, pl.player_id))
        FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
        WHERE pl.fixture_id = next_fixture AND pl.team_id = p_team
        HAVING count(*) > 0), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_next_xi(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_next_xi(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select left(public.site_next_xi((select team_id from predicted_lineups limit 1))::text, 80);   -- {"fixture" : ..., "players" : [[...
--   select public.site_next_xi(-1)::text;                                                          -- null

-- Repeatable. Applied 2026-10-06.
-- The paid tier's foundation, switched off (owner, 2026-10-06: build everything but the
-- checkout; nothing changes for visitors until the switch is turned on).
--   subscriptions          who has paid: one row per account, written only by the payment
--                          provider's webhook when there is one (and by hand until then). No key
--                          can read or write it.
--   site.settings          the site's switches. 'paywall' is false: while it is, everyone gets
--                          everything, exactly as before this migration.
--   site.subscriber()      whether the caller is signed in with a live subscription, or is the
--                          site's owner (fpl_team_owners, as the FPL pages check).
--   site.entitled()        whether the caller gets the paid content: the paywall is off, or
--                          site.subscriber().
--   my_subscription()      what the page needs to know about the caller: {"paywall", "signed_in",
--                          "subscriber", "status", "plan", "renews_at", "ends"}.
--   site.matches.data_free, data_locked   a match's row with the paid fields blanked, written by
--                          the export beside the full row (export.store_matches):
--                            data_free    no projected goals, likely score, over 2.5, both to
--                                         score, absences or line-up ratings; the win, draw and
--                                         loss chances stay
--                            data_locked  the chances gone as well
--   site_matches(...)      as before for anyone entitled. Otherwise a match that hasn't kicked
--                          off comes back as data_free when it is within 7 days and data_locked
--                          beyond that, without its key reasons, and the answer carries
--                          "paywall": true so the page can say what is behind the lock. Matches
--                          that have kicked off are always whole: the record is free.
--   site_match_detail(fixture)   the model detail of a match that hasn't kicked off is for the
--                          entitled only ("locked": true otherwise).
-- The free and paid line is the owner's of 2026-10-04 (audit/commercial-plan.md): free is the
-- chances for the next 7 days; depth and matches further ahead are paid.
-- To switch the paywall on later (not now: the league pages, line-ups and player ranks aren't
-- gated yet):  update site.settings set value = 'true' where key = 'paywall';
-- Needs 20261005_site_matches_queries.sql and 20261004_fpl_owner_login.sql. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.subscriptions (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    status text NOT NULL CHECK (status IN ('active', 'trialing', 'past_due', 'canceled')),
    plan text,                                -- 'monthly' or 'yearly'
    current_period_end timestamptz,           -- paid up to here
    cancel_at_period_end boolean NOT NULL DEFAULT false,
    provider text,                            -- who takes the payment, and its ids for this customer
    provider_customer text,
    provider_subscription text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.subscriptions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.subscriptions FROM PUBLIC;

CREATE TABLE IF NOT EXISTS site.settings (
    key text PRIMARY KEY,
    value jsonb NOT NULL
);
ALTER TABLE site.settings ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.settings FROM PUBLIC;
INSERT INTO site.settings (key, value) VALUES ('paywall', 'false') ON CONFLICT (key) DO NOTHING;

-- A subscription counts while it is paid up; a failed renewal keeps it for 3 days of retries
CREATE OR REPLACE FUNCTION site.subscriber() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT EXISTS (SELECT 1 FROM public.subscriptions b
                   WHERE b.user_id = auth.uid() AND b.status IN ('active', 'trialing', 'past_due')
                     AND (b.current_period_end IS NULL OR b.current_period_end + interval '3 days' > pg_catalog.now()))
        OR EXISTS (SELECT 1 FROM auth.users u JOIN public.fpl_team_owners o ON pg_catalog.lower(o.email) = pg_catalog.lower(u.email)
                   WHERE u.id = auth.uid() AND u.email_confirmed_at IS NOT NULL);
$$;
CREATE OR REPLACE FUNCTION site.entitled() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT NOT coalesce((SELECT s.value = 'true'::jsonb FROM site.settings s WHERE s.key = 'paywall'), false)
        OR site.subscriber();
$$;
REVOKE ALL ON FUNCTION site.subscriber() FROM PUBLIC;
REVOKE ALL ON FUNCTION site.entitled() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.my_subscription() RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    b public.subscriptions;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    SELECT * INTO b FROM public.subscriptions s WHERE s.user_id = auth.uid();
    RETURN pg_catalog.json_build_object(
        'paywall', coalesce((SELECT s.value = 'true'::jsonb FROM site.settings s WHERE s.key = 'paywall'), false),
        'signed_in', auth.uid() IS NOT NULL,
        'subscriber', site.subscriber(),
        'status', b.status, 'plan', b.plan, 'renews_at', b.current_period_end,
        'ends', coalesce(b.cancel_at_period_end, false));
END; $$;

ALTER TABLE site.matches ADD COLUMN IF NOT EXISTS data_free json;
ALTER TABLE site.matches ADD COLUMN IF NOT EXISTS data_locked json;
-- The rows already stored, until the next export rewrites them. The positions are those of
-- export.SITE_MATCH_FIELDS (export.MATCH_PAID_DEPTH, MATCH_PAID_CHANCES; a test keeps them in step)
UPDATE site.matches m SET
    data_free = (SELECT pg_catalog.json_agg(CASE WHEN e.i - 1 = ANY (ARRAY[14,15,16,28,29,30,31,32,33,34,35]) THEN 'null'::json ELSE e.v END ORDER BY e.i)
                 FROM pg_catalog.json_array_elements(m.data) WITH ORDINALITY e(v, i)),
    data_locked = (SELECT pg_catalog.json_agg(CASE WHEN e.i - 1 = ANY (ARRAY[11,12,13,14,15,16,28,29,30,31,32,33,34,35]) THEN 'null'::json ELSE e.v END ORDER BY e.i)
                   FROM pg_catalog.json_array_elements(m.data) WITH ORDINALITY e(v, i))
WHERE m.data_free IS NULL OR m.data_locked IS NULL;

CREATE OR REPLACE FUNCTION public.site_matches(p_from timestamptz DEFAULT NULL, p_to timestamptz DEFAULT NULL,
                                               p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL,
                                               p_ids integer[] DEFAULT NULL) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    whole boolean := site.entitled();
    soon timestamptz := pg_catalog.now() + interval '7 days';
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'matches', coalesce(pg_catalog.json_agg(x.data ORDER BY x.kickoff, x.fixture_id), '[]'::json),
            'reasons', coalesce(pg_catalog.json_object_agg(x.fixture_id, x.reasons) FILTER (WHERE x.reasons IS NOT NULL), '{}'::json),
            'paywall', NOT whole)
        FROM (SELECT m.fixture_id, m.kickoff,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.data
                          WHEN m.kickoff <= soon THEN coalesce(m.data_free, m.data_locked)
                          ELSE m.data_locked END AS data,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.reasons END AS reasons
              FROM site.matches m
              WHERE (p_from IS NOT NULL OR p_to IS NOT NULL OR p_leagues IS NOT NULL OR p_team IS NOT NULL OR p_ids IS NOT NULL)
                AND (p_from IS NULL OR m.kickoff >= p_from) AND (p_to IS NULL OR m.kickoff < p_to)
                AND (p_leagues IS NULL OR m.league_id = ANY (p_leagues))
                AND (p_team IS NULL OR m.home_id = p_team OR m.away_id = p_team)
                AND (p_ids IS NULL OR m.fixture_id = ANY (p_ids))
                -- a row the export hasn't given its blanked copies yet is left out for the
                -- unentitled, not shown whole
                AND (whole OR m.kickoff <= pg_catalog.now() OR m.data_locked IS NOT NULL)
              ORDER BY m.kickoff, m.fixture_id LIMIT 2000) x
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_match_detail(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN coalesce((SELECT CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN pg_catalog.json_build_object(
                                'id', m.fixture_id, 'why', m.why,
                                'model', (SELECT pg_catalog.json_build_object('name', v.version_name, 'code', pg_catalog.left(v.code_sha, 7))
                                          FROM public.model_versions v WHERE v.model_version_id = m.why->>'model'))
                            ELSE pg_catalog.json_build_object('id', m.fixture_id, 'why', NULL, 'locked', true) END
                     FROM site.matches m WHERE m.fixture_id = p_fixture), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.my_subscription() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_match_detail(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON public.subscriptions FROM %I', r);
            EXECUTE format('REVOKE ALL ON site.settings FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION site.subscriber() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION site.entitled() FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.my_subscription() TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_match_detail(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select value from site.settings where key = 'paywall';                                  -- false
--   select has_table_privilege('anon', 'public.subscriptions', 'select');                   -- f
--   select public.my_subscription()::text;                                                  -- {"paywall" : false, "signed_in" : false, "subscriber" : false, ...}
--   select count(*), count(data_free), count(data_locked) from site.matches;                -- three equal numbers
--   select public.site_matches(p_leagues => '{39}')::json->>'paywall';                      -- false

-- Repeatable. Applied 2026-10-06.
-- A league's page from one question, so the paid tier can cut it down (owner, 2026-10-06). A
-- league's file carries every remaining fixture's projected goals and chances, which the page
-- plays out for the projected table: paid content, by the owner's line of 2026-10-04.
--   site_league(id)   the league's page data. Once this function exists the export writes two
--                     rows for each league (export.export_leagues): "leagues/<id>", cut down
--                     (chances only for fixtures in the next 7 days, no projected goals, and
--                     "cut": true so the page can say what is behind the lock), and
--                     "paid_leagues/<id>", whole and marked paid, which site_doc() never
--                     returns. This returns the whole one to anyone entitled (everyone, while
--                     the paywall is off: site.entitled()) and the cut-down one otherwise. Until
--                     the export has written the paid row, everyone gets "leagues/<id>", which
--                     is still whole.
-- Needs 20261006_paid_tier.sql. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_league(p_id integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    doc json;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    IF site.entitled() THEN
        SELECT d.body INTO doc FROM site.docs d WHERE d.key = 'paid_leagues/' || p_id AND d.paid;
    END IF;
    IF doc IS NULL THEN
        SELECT d.body INTO doc FROM site.docs d WHERE d.key = 'leagues/' || p_id AND NOT d.paid;
    END IF;
    RETURN coalesce(doc, 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_league(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_league(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select left(public.site_league(39)::text, 60);                                  -- {"id":39,"season":2026,...
--   select public.site_league(-1)::text;                                            -- null
--   select count(*) from site.docs where paid;                                      -- after the next export: one per league (70)
--   select public.site_doc('paid_leagues/39')::text;                                -- null, always

-- Repeatable. Applied 2026-10-06.
-- Predicted line-ups for the paid tier (owner's line of 2026-10-04: predicted line-ups are
-- paid). Both functions are the ones already live with one thing added; while the paywall is
-- off (site.entitled() true for everyone) they answer exactly as before, plus "locked": false.
--   site_lineups(fixture)   the predicted XI ("xi") of a match that hasn't kicked off is null
--                           for anyone not entitled, with "locked": true. The XI that started
--                           and the one predicted before the team sheet ("actual", "prematch")
--                           only exist for finished matches and stay free: the record is free.
--   site_next_xi(team)      {"fixture", "players": null, "locked": true} for anyone not entitled.
-- Needs 20261006_paid_tier.sql, 20261005_site_lineups.sql and 20261005_site_next_xi_fast.sql.
-- Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled
    whole boolean := site.entitled()
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, coalesce(r.player_rank, p.current_rank)::float8)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', (e.v->>'player_rating')::float8)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_next_xi(p_team integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    next_fixture integer;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    -- the club's fixtures with a predicted XI, then the earliest (OFFSET 0 keeps the two steps apart)
    SELECT f.fixture_id INTO next_fixture
    FROM (SELECT DISTINCT pl.fixture_id FROM public.predicted_lineups pl WHERE pl.team_id = p_team OFFSET 0) mine
    JOIN public.fixtures f ON f.fixture_id = mine.fixture_id
    ORDER BY f.kickoff, f.fixture_id LIMIT 1;
    IF next_fixture IS NOT NULL AND NOT site.entitled() THEN
        RETURN pg_catalog.json_build_object('fixture', next_fixture, 'players', NULL, 'locked', true);
    END IF;
    RETURN coalesce((
        SELECT pg_catalog.json_build_object(
            'fixture', next_fixture,
            -- team-sheet order: keeper, defence right to left, midfield, attack
            'players', pg_catalog.json_agg(
                pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8)
                ORDER BY coalesce(pg_catalog.array_position(
                             ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'], pl.position), 99),
                         coalesce(pl.player_rank, 0) DESC, pl.player_id))
        FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
        WHERE pl.fixture_id = next_fixture AND pl.team_id = p_team
        HAVING count(*) > 0), 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_next_xi(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_next_xi(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select public.site_lineups((select fixture_id from predicted_lineups limit 1))::json->>'locked';        -- false
--   select left(public.site_next_xi((select team_id from predicted_lineups limit 1))::text, 80);            -- {"fixture" : ..., "players" : [[...

-- Repeatable. Applied 2026-10-06.
-- Player ranks for the paid tier (owner's line of 2026-10-04: the top 50 overall and the top 10
-- of each league are free, the full list is paid). While the paywall is off (site.entitled()
-- true for everyone) every answer is as before, plus "paywall": false.
--   site.players.free, data_free   whether he is in the free slice, and his row with the paid
--                          fields null (rank, season ranks, projected seasons, position ranks,
--                          his places): written by the export (export.site_player_rows). Who he
--                          is, his club, age, minutes, goals and assists stay.
--   site_players(...)      the live function with this added: for anyone not entitled, a player
--                          outside the free slice comes back as data_free; he has no place in
--                          an order by rank (he follows the ranked ones, by name), and a filter
--                          on Ability leaves him out. The answer carries "paywall": true.
--   site_player_page(id)   a player's page file. Once this function exists the export writes a
--                          player outside the free slice two rows: "players/<id>" without his
--                          rank going into each match or his rating movement ("cut": true), and
--                          "paid_players/<id>", whole and marked paid, which site_doc() never
--                          returns. This returns the whole one to anyone entitled and the
--                          cut-down one otherwise. A player in the free slice has one, whole.
-- Needs 20261006_paid_tier.sql and 20261005_site_players.sql. Also in db/schema.sql.
BEGIN;

ALTER TABLE site.players ADD COLUMN IF NOT EXISTS free boolean NOT NULL DEFAULT false;
ALTER TABLE site.players ADD COLUMN IF NOT EXISTS data_free json;
-- The rows already stored, until the next export rewrites them. The positions are those of
-- export.SITE_PLAYER_FIELDS (export.PLAYER_PAID_FIELDS; world is 15 and lg 16; a test keeps them in step)
UPDATE site.players p SET
    free = coalesce((p.data->>15)::integer <= 50, false) OR coalesce((p.data->>16)::integer <= 10, false),
    data_free = (SELECT pg_catalog.json_agg(CASE WHEN e.i - 1 = ANY (ARRAY[3,7,9,12,13,15,16,18,20]) THEN 'null'::json ELSE e.v END ORDER BY e.i)
                 FROM pg_catalog.json_array_elements(p.data) WITH ORDINALITY e(v, i))
WHERE p.data_free IS NULL;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos') OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, no
                   -- place in an order by rank, and the same place as the others like him otherwise
                   CASE WHEN whole OR p.free THEN p.ord ELSE 1000000 END AS ord,
                   CASE WHEN whole OR p.free THEN p.data ELSE p.data_free END AS data,
                   CASE WHEN NOT (whole OR p.free) AND sort_key NOT IN ('age', 'ga') THEN NULL
                        WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_player_page(p_id integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    doc json;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    IF site.entitled() THEN
        SELECT d.body INTO doc FROM site.docs d WHERE d.key = 'paid_players/' || p_id AND d.paid;
    END IF;
    IF doc IS NULL THEN
        SELECT d.body INTO doc FROM site.docs d WHERE d.key = 'players/' || p_id AND NOT d.paid;
    END IF;
    RETURN coalesce(doc, 'null'::json);
END; $$;

REVOKE ALL ON FUNCTION public.site_players(integer[], integer[], integer[], text[], integer[], text[], integer[], integer[], integer[], integer[], text, text[], text, text[], integer, integer, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_player_page(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_players(integer[], integer[], integer[], text[], integer[], text[], integer[], integer[], integer[], integer[], text, text[], text, text[], integer, integer, boolean) TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_player_page(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select count(*), count(*) filter (where free), count(data_free) from site.players;      -- about 7,500, several hundred, 7,500
--   select public.site_players(p_limit => 1)::json->>'paywall';                             -- false
--   select left(public.site_player_page((select player_id from site.players limit 1))::text, 40);   -- {"id":...

-- Repeatable. Applied 2026-10-06.
-- Ranks in the line-ups of finished matches are for subscribers too (owner, 2026-10-06: "hide
-- those ranks"): they would give away the paid player ranks one match at a time. site_lineups()
-- is the function of 20261006_paid_lineups.sql with this added: for anyone not entitled, each
-- player in "actual" and "prematch" comes without his rank ([player, name, role, null]). Who
-- started and who the model predicted stay free. While the paywall is off nothing changes.
-- Needs 20261006_paid_lineups.sql. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, CASE WHEN paid THEN coalesce(r.player_rank, p.current_rank)::float8 END)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', CASE WHEN paid THEN (e.v->>'player_rating')::float8 END)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards (a finished match from the last 21 days):
--   select public.site_lineups((select fixture_id from fixtures where status_short = 'FT' order by kickoff desc limit 1))::json->'actual' is not null;   -- t, with ranks while the paywall is off

-- Repeatable. Applied 2026-10-06.
-- The free slice of the player ranks is the top 50 overall and the top 10 of the five big
-- leagues only (owner, 2026-10-06), not the top 10 of every league: with the paywall on, a
-- nation's page showed lower-league players' ranks above internationals whose ranks were hidden.
-- The export marks the slice from its next run (export.FREE_LEAGUES); this marks the rows already
-- stored. A player who leaves the slice keeps a whole page file ("players/<id>") until that
-- export writes his cut-down one, so run a nightly sync after this.
-- The positions are those of export.SITE_PLAYER_FIELDS: world is 15 and lg 16.
UPDATE site.players p SET
    free = coalesce((p.data->>15)::integer <= 50, false)
        OR (p.league_id = ANY (ARRAY[39, 140, 135, 78, 61]) AND coalesce((p.data->>16)::integer <= 10, false));

-- Check afterwards:
--   select count(*) filter (where free), count(*) from site.players;      -- about 90 of 7,500

-- Repeatable. Applied 2026-10-07 (the owner's report; checked from outside 2026-10-08).
-- The player ranks behind the paywall (owner, 2026-10-07): every list is in the order a
-- subscriber sees, with the ranks outside the free slice hidden; and the free slice is the top 50
-- overall, the top 10 of every league again, and the top 10 of each position.
--   site.players.free      also the top 10 of each league (it was the five big leagues' since
--                          20261006_paid_players_slice.sql) and of each position on the Players
--                          tab's pitch: of the players listed under it (plays), the ten best by
--                          their rank as it (pos_ranks, by role group as positions.GROUPS), the
--                          order the tab puts them in when it is picked. A tie shares the higher
--                          place, as in the export. Only rows that join the slice are written.
--   site.players.data_free keeps his place in the export's order (ord, position 20 of
--                          export.SITE_PLAYER_FIELDS), which the page sorts its own lists by.
--   site_players(...)      the live function with one change: a player outside the free slice,
--                          for anyone not entitled, still comes back as data_free but in the
--                          place the sort gives him (he used to follow the ranked players, by
--                          name). A filter on Ability still leaves him out.
-- The export does the first two from its next run (export.FREE_POSITION, PLAYER_PAID_FIELDS). A
-- player who joins the slice keeps his cut-down page file ("players/<id>") until that export
-- writes his whole one, so run a nightly sync after this.
-- Needs 20261006_paid_players.sql. Also in db/schema.sql.
BEGIN;

UPDATE site.players p SET free = true
WHERE NOT p.free AND (coalesce((p.data->>16)::integer <= 10, false) OR p.player_id IN (
    SELECT t.player_id
    FROM (SELECT s.player_id,
                 rank() OVER (PARTITION BY r.role ORDER BY (s.pos_ranks->>r.grp)::double precision DESC) AS place
          FROM site.players s
          JOIN (VALUES ('GK', 'GK'), ('CB', 'CB'), ('LB', 'FB'), ('RB', 'FB'), ('LWB', 'WB'), ('RWB', 'WB'),
                       ('DM', 'DM'), ('CM', 'CM'), ('AM', 'AM'), ('LW', 'W'), ('RW', 'W'), ('LM', 'W'), ('RM', 'W'),
                       ('ST', 'ST')) AS r(role, grp) ON r.role = ANY (s.plays)
          WHERE s.pos_ranks->>r.grp IS NOT NULL) t
    WHERE t.place <= 10));

UPDATE site.players p SET
    data_free = (SELECT pg_catalog.json_agg(CASE WHEN e.i - 1 = 20 THEN pg_catalog.to_json(p.ord) ELSE e.v END ORDER BY e.i)
                 FROM pg_catalog.json_array_elements(p.data_free) WITH ORDINALITY e(v, i))
WHERE p.data_free IS NOT NULL AND p.data_free->>20 IS NULL;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos') OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, in
                   -- the place the sort gives him (the order is a subscriber's, the ranks are hidden)
                   p.ord,
                   CASE WHEN whole OR p.free THEN p.data ELSE p.data_free END AS data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards:
--   select count(*) filter (where free), count(*), count(*) filter (where data_free->>20 is null) from site.players;   -- several hundred, about 7,500, 0
--   select public.site_players(p_limit => 1)::json->>'paywall';                                                         -- false

-- National team projections (db/migrations/20261007_national_predictions.sql)
-- Additive and repeatable. Applied 2026-10-07. Projected scores and win/draw/loss chances for national team matches
-- (thecornerfc/national_predictions.py), so the Matches tab shows internationals as it shows club
-- matches (owner, 2026-10-07). Own table, as national_fixtures is: the stats, the paper bets and
-- the prediction ratings read every row of fixture_predictions. Written by the nightly run for
-- matches that haven't kicked off; a match's row is left alone after that, apart from its rating.
-- Until this is applied the nightly run logs that it skipped the projections and the site shows
-- internationals as before. Also in db/schema.sql.
CREATE TABLE IF NOT EXISTS national_fixture_predictions (
    fixture_id          integer PRIMARY KEY,
    kickoff             timestamptz,
    league_id           integer,
    home_team_id        integer,
    away_team_id        integer,
    home_rank           double precision,   -- national team Elo (nations.py) when projected
    away_rank           double precision,
    neutral             boolean,            -- no home advantage counted
    exp_diff            double precision,   -- expected goal difference (home - away)
    home_xg             double precision,   -- projected home goals
    away_xg             double precision,
    p_home              double precision,
    p_draw              double precision,
    p_away              double precision,
    likely_score        text,
    p_over25            double precision,
    p_btts              double precision,
    -- 1-5 grade of the projection once the match is finished, and its factor scores (rating.py)
    rating              smallint,
    rating_winner       smallint,
    rating_margin       smallint,
    rating_clean_sheets smallint,
    rating_shape        smallint,
    rating_goals        smallint,
    updated_at          timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE national_fixture_predictions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON national_fixture_predictions FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON national_fixture_predictions FROM %I', r);
        END IF;
    END LOOP;
END; $$;

-- Check afterwards:
--   select has_table_privilege('anon', 'national_fixture_predictions', 'select');   -- f
--   select count(*) from national_fixture_predictions;                              -- 0 until the next nightly run

-- The EFL predictions in the owner store (db/migrations/20261007_owner_docs_efl.sql)
-- Repeatable. Applied 2026-10-07. The EFL Fantasy predictions have been owner-only since 2026-10-04 (audit L11): the
-- export writes them to fpl_owner_docs as 'efl_predictions' (export.store_owner_doc), but the
-- table's check allowed only the two FPL names, so every write since then was refused and the tab
-- said "No upcoming EFL gameweeks yet." This lets the third name in. fpl_owner_data already
-- returns every row, so nothing else changes; the next export stores the document.
-- Also in db/schema.sql.
BEGIN;
ALTER TABLE fpl_owner_docs DROP CONSTRAINT IF EXISTS fpl_owner_docs_name_check;
ALTER TABLE fpl_owner_docs ADD CONSTRAINT fpl_owner_docs_name_check
    CHECK (name IN ('fpl_predictions', 'fpl_team', 'efl_predictions'));
COMMIT;

-- Check afterwards:
--   select pg_get_constraintdef(oid) from pg_constraint where conname = 'fpl_owner_docs_name_check';   -- lists the three names
--   select name, updated_at from fpl_owner_docs order by name;                                          -- efl_predictions after the next export

-- The owner's marks on the FPL tab (db/migrations/20261007_fpl_player_marks.sql)
-- Repeatable. For the owner to apply in the SQL editor, with the site change that goes with it
-- (the FPL tab's "Mine" and "Target" boxes; until it is applied the boxes say they couldn't save).
-- The owner's own marks against players on the FPL tab: in his team, or one he wants. One row a
-- marked player (ours: players.id, as the predictions key them); a player with neither mark has no
-- row. Owner only, like the lock-ins: the table can't be read or written through the API, and
-- mark_fpl_player answers {ok: false} to anyone but the sign-in named in fpl_team_owners.
-- fpl_owner_data returns them with the documents and the locks, as marks: [[player, mine, target]].
-- Also in db/schema.sql.
CREATE TABLE IF NOT EXISTS fpl_player_marks (
    entry_id integer NOT NULL,
    player_id integer NOT NULL,
    mine boolean NOT NULL DEFAULT false,
    target boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (entry_id, player_id),
    CHECK (mine OR target)
);
ALTER TABLE fpl_player_marks ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION mark_fpl_player(p_entry integer, p_player integer, p_mine boolean, p_target boolean)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    why text := fpl_team_owner_check(p_entry);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    IF p_player IS NULL OR p_player <= 0 OR p_mine IS NULL OR p_target IS NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', 'Not a valid mark');
    END IF;
    IF NOT (p_mine OR p_target) THEN
        DELETE FROM fpl_player_marks WHERE entry_id = p_entry AND player_id = p_player;
    ELSIF (SELECT count(*) FROM fpl_player_marks WHERE entry_id = p_entry AND player_id <> p_player) >= 500 THEN
        RETURN jsonb_build_object('ok', false, 'error', 'Too many marked players');
    ELSE
        INSERT INTO fpl_player_marks (entry_id, player_id, mine, target) VALUES (p_entry, p_player, p_mine, p_target)
        ON CONFLICT (entry_id, player_id) DO UPDATE SET mine = EXCLUDED.mine, target = EXCLUDED.target, updated_at = now();
    END IF;
    RETURN jsonb_build_object('ok', true);
END;
$$;

-- {ok, docs, locks, marks: [[player, mine, target]]} for the owner, else {ok: false, error}
CREATE OR REPLACE FUNCTION fpl_owner_data(p_entry integer) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    why text := fpl_team_owner_check(p_entry);
BEGIN
    IF why IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'error', why);
    END IF;
    RETURN jsonb_build_object('ok', true,
        'docs', coalesce((SELECT jsonb_object_agg(name, doc) FROM fpl_owner_docs), '{}'::jsonb),
        'locks', coalesce((SELECT jsonb_agg(jsonb_build_object('season', season, 'event_id', event_id,
                                                               'transfers', transfers, 'locked_at', locked_at))
                           FROM fpl_team_locks WHERE entry_id = p_entry), '[]'::jsonb),
        'marks', coalesce((SELECT jsonb_agg(jsonb_build_array(player_id, mine, target))
                           FROM fpl_player_marks WHERE entry_id = p_entry), '[]'::jsonb));
END;
$$;

REVOKE ALL ON fpl_player_marks FROM PUBLIC;
REVOKE ALL ON FUNCTION mark_fpl_player(integer, integer, boolean, boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION fpl_owner_data(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON fpl_player_marks FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION mark_fpl_player(integer, integer, boolean, boolean) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION fpl_owner_data(integer) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION mark_fpl_player(integer, integer, boolean, boolean) TO authenticated;
        GRANT EXECUTE ON FUNCTION fpl_owner_data(integer) TO authenticated;
    END IF;
END; $$;

-- Check afterwards:
--   select has_table_privilege('anon', 'fpl_player_marks', 'select'), has_table_privilege('authenticated', 'fpl_player_marks', 'select');   -- f, f
--   select has_function_privilege('anon', 'mark_fpl_player(integer, integer, boolean, boolean)', 'execute');                                -- f
--   select * from fpl_player_marks;                                                                                                          -- a row for each box ticked on the FPL tab

-- National team 90-minute scores (db/migrations/20261007_national_ft_scores.sql)
-- Additive and repeatable. The 90-minute score of national team matches (owner, 2026-10-07: paper bets on
-- internationals). national_fixtures has only the score after extra time; bookmakers settle on
-- 90 minutes, so a match that went to extra time needs this one. Filled by the nightly and
-- match-day runs from the day this is applied (ingest._national_rows leaves the columns out
-- until then). Until it is applied, a paper bet on a match that went to extra time is settled
-- void; one that finished in 90 minutes is settled as normal. Also in db/schema.sql.
ALTER TABLE national_fixtures ADD COLUMN IF NOT EXISTS ft_home integer;   -- after 90 minutes
ALTER TABLE national_fixtures ADD COLUMN IF NOT EXISTS ft_away integer;
-- Check:
--   select count(*) from information_schema.columns where table_name = 'national_fixtures' and column_name in ('ft_home', 'ft_away');   -- 2

-- Which database this is (db/migrations/20261012_database_environment.sql)
-- Repeatable. Applied 2026-10-12, to staging and to production, and each one's row set.
-- Which database this is (owner, 2026-10-12: a staging copy beside production). Each database
-- says of itself whether it is production or staging, in the row 'environment' of site.settings,
-- and a run that may write checks the answer before it does (config.verify_database; one of
-- three checks, with the address and the credentials themselves; guide/environments.md).
--
-- This file carries no value, so the schema is the same in both. After applying it, set the row
-- ONCE, by hand, in the database it describes:
--     insert into site.settings (key, value) values ('environment', '"production"');   -- in production
--     insert into site.settings (key, value) values ('environment', '"staging"');      -- in staging
-- From then on the row can't be changed or deleted, and the table can't be emptied: only someone
-- who can drop the trigger can alter it, which no job or page does.
--
-- Production: apply this and set the row BEFORE the code that asks for it is on main. That code
-- stops a job whose database doesn't answer; the site then goes on showing the last export.
CREATE OR REPLACE FUNCTION site.keep_environment() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    IF TG_OP = 'TRUNCATE' THEN
        RAISE EXCEPTION 'site.settings is never emptied: it says which database this is';
    END IF;
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        IF OLD.key = 'environment' THEN
            RAISE EXCEPTION 'site.settings: environment is set once and never changed';
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.key = 'environment' AND NEW.value NOT IN ('"production"'::jsonb, '"staging"'::jsonb) THEN
        RAISE EXCEPTION 'site.settings: environment is "production" or "staging"';
    END IF;
    RETURN NEW;
END; $$;

DROP TRIGGER IF EXISTS keep_environment ON site.settings;
CREATE TRIGGER keep_environment BEFORE INSERT OR UPDATE OR DELETE ON site.settings
    FOR EACH ROW EXECUTE FUNCTION site.keep_environment();
DROP TRIGGER IF EXISTS keep_environment_whole ON site.settings;
CREATE TRIGGER keep_environment_whole BEFORE TRUNCATE ON site.settings
    FOR EACH STATEMENT EXECUTE FUNCTION site.keep_environment();

-- The one way to read it. Fixed SQL; in the schema the Data API doesn't expose, so no key reaches it.
CREATE OR REPLACE FUNCTION site.environment() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT s.value #>> '{}' FROM site.settings s WHERE s.key = 'environment';
$$;
REVOKE ALL ON FUNCTION site.keep_environment() FROM PUBLIC;
REVOKE ALL ON FUNCTION site.environment() FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION site.environment() FROM %I', r);
        END IF;
    END LOOP;
    -- the read-only role this machine uses may ask (scripts/environment.py status), and nothing more
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='local_readonly') THEN
        GRANT USAGE ON SCHEMA site TO local_readonly;
        GRANT EXECUTE ON FUNCTION site.environment() TO local_readonly;
    END IF;
END; $$;

-- Check afterwards:
--   select site.environment();                                                   -- null until the row is set, then production (or staging)
--   update site.settings set value = '"staging"' where key = 'environment';      -- refused
--   delete from site.settings where key = 'environment';                         -- refused
--   update site.settings set value = value where key = 'paywall';                -- still allowed
--   select has_function_privilege('anon', 'site.environment()', 'execute');      -- f

-- Repeatable. Applied 2026-10-13, to staging and to production.
-- The Admin area (owner's decision 2026-10-13): Model vs Market and Paper Simulation become the
-- administrator's only, and a Model Change Tracker joins them. Until now the paper bets were a
-- row of site.docs ('bets'), which the public key can read; from this migration the export
-- writes them to admin_docs, and the row in site.docs goes with the next export.
--
--   site_admins          the email address of each administrator. Set in the SQL editor, never
--                        here (the repository is public):
--                          insert into site_admins (email) values ('...') on conflict do nothing;
--                        An address only counts once Supabase Auth has confirmed it (a Google
--                        sign-in, or the emailed link), so signing up with it without that
--                        mailbox passes nothing. Being signed in is not enough, and neither is
--                        being the FPL entry's owner (fpl_team_owners): this is its own list.
--   site.is_admin()      whether the caller is one. In the schema the Data API doesn't expose.
--   am_admin()           the same, for the site's server to ask with a visitor's own token
--                        before it serves anything under /admin. Signed-in callers only.
--   admin_docs           the private documents, one row each, written by the export
--                        (export.store_admin_doc): 'bets' and 'model_changes'.
--   admin_doc(name)      {"ok": true, "doc": ...} for an administrator, {"ok": false} for anyone
--                        else. Fixed SQL, one row by primary key. Signed-in callers only: the
--                        public key alone can't call it.
--   model_changes        one row for each change to a model that was proposed: what was
--                        registered before it was tested, as written. Append only.
--   model_change_events  what happened to it afterwards, in order: results, a decision, a
--                        deployment, a correction. Append only: a correction is a new row, and
--                        nothing recorded is ever rewritten or removed.
-- Both are filled by the export from experiments/changes/*.json
-- (thecornerfc/evidence/model_changes.py). Nothing here is reachable by the public key.
-- Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.site_admins (
    email text PRIMARY KEY CHECK (email = lower(email) AND position('@' in email) > 1)
);
ALTER TABLE public.site_admins ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.admin_docs (
    name text PRIMARY KEY CHECK (name IN ('bets', 'model_changes')),
    doc jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.admin_docs ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.model_changes (
    change_id text PRIMARY KEY CHECK (change_id ~ '^MC-[0-9]{4}$'),
    registration jsonb NOT NULL CHECK (jsonb_typeof(registration) = 'object'),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE public.model_changes ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.model_change_events (
    change_id text NOT NULL REFERENCES public.model_changes(change_id) ON DELETE RESTRICT,
    seq integer NOT NULL CHECK (seq >= 1),
    body jsonb NOT NULL CHECK (jsonb_typeof(body) = 'object'),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (change_id, seq)
);
ALTER TABLE public.model_change_events ENABLE ROW LEVEL SECURITY;

-- What was recorded stays as it was recorded
CREATE OR REPLACE FUNCTION public.guard_model_changes() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'The model change record is append only: record a correction as a new event';
    END IF;
    NEW.recorded_at := pg_catalog.clock_timestamp();
    RETURN NEW;
END;
$$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['model_changes', 'model_change_events'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS change_guard ON public.%I', t);
        EXECUTE format('CREATE TRIGGER change_guard BEFORE INSERT OR UPDATE OR DELETE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.guard_model_changes()', t);
        EXECUTE format('DROP TRIGGER IF EXISTS change_truncate_guard ON public.%I', t);
        EXECUTE format('CREATE TRIGGER change_truncate_guard BEFORE TRUNCATE ON public.%I FOR EACH STATEMENT EXECUTE FUNCTION public.guard_model_changes()', t);
    END LOOP;
END;
$$;

CREATE OR REPLACE FUNCTION site.is_admin() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT auth.uid() IS NOT NULL AND EXISTS (
        SELECT 1 FROM auth.users u JOIN public.site_admins a ON a.email = pg_catalog.lower(u.email)
        WHERE u.id = auth.uid() AND u.email_confirmed_at IS NOT NULL);
$$;

CREATE OR REPLACE FUNCTION public.am_admin() RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    RETURN site.is_admin();
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_doc(p_name text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'doc', (SELECT d.doc FROM public.admin_docs d WHERE d.name = p_name),
        'updated_at', (SELECT d.updated_at FROM public.admin_docs d WHERE d.name = p_name));
END;
$$;

REVOKE ALL ON public.site_admins, public.admin_docs, public.model_changes, public.model_change_events FROM PUBLIC;
REVOKE ALL ON FUNCTION public.guard_model_changes() FROM PUBLIC;
REVOKE ALL ON FUNCTION site.is_admin() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.am_admin() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.admin_doc(text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON public.site_admins, public.admin_docs, public.model_changes, public.model_change_events FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.guard_model_changes() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION site.is_admin() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.am_admin() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.admin_doc(text) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.am_admin() TO authenticated;
        GRANT EXECUTE ON FUNCTION public.admin_doc(text) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Afterwards, in the SQL editor of the same database (the address is not kept in the repository):
--   insert into site_admins (email) values ('<the administrator''s sign-in address, in lower case>') on conflict do nothing;
-- Check afterwards:
--   select has_function_privilege('anon', 'public.admin_doc(text)', 'execute');            -- f
--   select has_function_privilege('anon', 'public.am_admin()', 'execute');                 -- f
--   select has_function_privilege('authenticated', 'public.admin_doc(text)', 'execute');   -- t
--   select has_table_privilege('anon', 'public.admin_docs', 'select'),
--          has_table_privilege('authenticated', 'public.admin_docs', 'select'),
--          has_table_privilege('authenticated', 'public.site_admins', 'select');           -- f, f, f
--   select public.admin_doc('bets');                                                        -- {"ok": false} here: the editor is no signed-in visitor
--   select count(*) from site_admins;                                                       -- 1
--   select name, updated_at from admin_docs order by name;                                  -- bets, model_changes after the next export
--   select count(*) from site.docs where key = 'bets';                                      -- 0 after the next export
--   update model_changes set sha256 = sha256;                                               -- refused once it has rows

-- Repeatable. Applied 2026-10-13, to production and to staging.
-- The Admin area's third document (owner's decision 2026-10-13): how every change in the model
-- change record that can be run is doing on live matches, written by the Live tracking workflow
-- (experiments/prospective/live_p15.py --store, protocol P15) as 'live_tracking'. admin_docs
-- allowed only the two names it began with (20261013_admin_area.sql), so this lets the third in.
-- admin_doc() already answers any row to an administrator and no one else, so nothing else
-- changes. Until this is applied the workflow's write is refused and the page shows no live
-- figures.
-- Also in db/schema.sql.
BEGIN;
ALTER TABLE public.admin_docs DROP CONSTRAINT IF EXISTS admin_docs_name_check;
ALTER TABLE public.admin_docs ADD CONSTRAINT admin_docs_name_check
    CHECK (name IN ('bets', 'model_changes', 'live_tracking'));
COMMIT;

-- Check afterwards:
--   select pg_get_constraintdef(oid) from pg_constraint where conname = 'admin_docs_name_check';   -- lists the three names
--   select name, updated_at from admin_docs order by name;                                          -- live_tracking after the workflow's next run
--   select has_table_privilege('anon', 'public.admin_docs', 'select');                              -- f, as before

-- Repeatable. Applied 2026-10-14, to staging and to production.
-- Two match models side by side, with a switch (owner's decision 2026-10-14, step 3 of the plan
-- after P17 and the A18 refit): the jobs run the club-rank model ('base', MC-0028) and the same
-- model with A18's boosted trees on top ('a18'). The one the switch names writes
-- fixture_predictions, which the site, the paper bets and everything else read; each model's last
-- prediction before each kickoff is kept in challenger_predictions, whichever is live, so the two
-- can be compared on the same matches (protocol P18) and A18 always learns from the base model's
-- own history.
--
--   match_model_switch       one row: which model is live. Changed only through
--                            admin_set_match_model(), by an administrator (site_admins).
--   match_model_switches     every change of it, in order: when, which way, by whom. Append only.
--   challenger_predictions   every model, live or not: one row per fixture and model, rewritten
--                            by each run until kickoff and never after it, so it keeps the last
--                            prediction made before the match.
--   admin_match_model()      {"ok": true, "live": ..., "switches": [...]} for an administrator,
--                            {"ok": false} for anyone else. Signed-in callers only.
--   admin_set_match_model(p) the same, after switching to p ('base' or 'a18'); from the next run.
-- Nothing here is reachable by the public key. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.match_model_switch (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    live text NOT NULL DEFAULT 'base' CHECK (live IN ('base', 'a18')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO public.match_model_switch (id) VALUES (true) ON CONFLICT (id) DO NOTHING;
ALTER TABLE public.match_model_switch ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.match_model_switches (
    switched_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    live text NOT NULL CHECK (live IN ('base', 'a18')),
    switched_by text NOT NULL,
    PRIMARY KEY (switched_at)
);
ALTER TABLE public.match_model_switches ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.challenger_predictions (
    fixture_id integer NOT NULL REFERENCES public.fixtures(fixture_id) ON DELETE CASCADE,
    model text NOT NULL CHECK (model IN ('base', 'a18')),
    model_version_id text NOT NULL REFERENCES public.model_versions(model_version_id) ON DELETE RESTRICT,
    kickoff timestamptz NOT NULL,
    home_match_rank double precision,
    away_match_rank double precision,
    home_xg double precision NOT NULL,
    away_xg double precision NOT NULL,
    p_home double precision NOT NULL,
    p_draw double precision NOT NULL,
    p_away double precision NOT NULL,
    p_over25 double precision,
    p_btts double precision,
    captured_at timestamptz NOT NULL,
    written_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (fixture_id, model)
);
ALTER TABLE public.challenger_predictions ENABLE ROW LEVEL SECURITY;

-- The switch log is append only, and a challenger prediction stands once its match has kicked off
CREATE OR REPLACE FUNCTION public.guard_match_models() RETURNS trigger
LANGUAGE plpgsql SET search_path = '' AS $$
BEGIN
    IF TG_TABLE_NAME = 'match_model_switches' THEN
        IF TG_OP <> 'INSERT' THEN
            RAISE EXCEPTION 'The switch log is append only';
        END IF;
        NEW.switched_at := pg_catalog.clock_timestamp();
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' OR TG_OP = 'TRUNCATE' THEN
        RAISE EXCEPTION 'Challenger predictions are kept';
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.kickoff <= pg_catalog.clock_timestamp() THEN
        RETURN NULL;                 -- the match has started: the last prediction before it stands
    END IF;
    IF NEW.kickoff <= pg_catalog.clock_timestamp() THEN
        RETURN NULL;                 -- nothing is written for a match that has started
    END IF;
    NEW.written_at := pg_catalog.clock_timestamp();
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS switch_guard ON public.match_model_switches;
CREATE TRIGGER switch_guard BEFORE INSERT OR UPDATE OR DELETE ON public.match_model_switches
    FOR EACH ROW EXECUTE FUNCTION public.guard_match_models();
DROP TRIGGER IF EXISTS switch_truncate_guard ON public.match_model_switches;
CREATE TRIGGER switch_truncate_guard BEFORE TRUNCATE ON public.match_model_switches
    FOR EACH STATEMENT EXECUTE FUNCTION public.guard_match_models();
DROP TRIGGER IF EXISTS challenger_guard ON public.challenger_predictions;
CREATE TRIGGER challenger_guard BEFORE INSERT OR UPDATE OR DELETE ON public.challenger_predictions
    FOR EACH ROW EXECUTE FUNCTION public.guard_match_models();
DROP TRIGGER IF EXISTS challenger_truncate_guard ON public.challenger_predictions;
CREATE TRIGGER challenger_truncate_guard BEFORE TRUNCATE ON public.challenger_predictions
    FOR EACH STATEMENT EXECUTE FUNCTION public.guard_match_models();

CREATE OR REPLACE FUNCTION public.admin_match_model() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'live', (SELECT s.live FROM public.match_model_switch s),
        'switches', (SELECT pg_catalog.coalesce(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                         'at', x.switched_at, 'live', x.live) ORDER BY x.switched_at DESC), '[]'::jsonb)
                     FROM (SELECT w.switched_at, w.live FROM public.match_model_switches w
                           ORDER BY w.switched_at DESC LIMIT 50) x));
END;
$$;

CREATE OR REPLACE FUNCTION public.admin_set_match_model(p_live text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE who text;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() OR p_live IS NULL OR p_live NOT IN ('base', 'a18') THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    IF (SELECT s.live FROM public.match_model_switch s) IS DISTINCT FROM p_live THEN
        SELECT pg_catalog.lower(u.email) INTO who FROM auth.users u WHERE u.id = auth.uid();
        UPDATE public.match_model_switch SET live = p_live, updated_at = pg_catalog.now() WHERE id;
        INSERT INTO public.match_model_switches (live, switched_by) VALUES (p_live, who);
    END IF;
    RETURN public.admin_match_model();
END;
$$;

REVOKE ALL ON public.match_model_switch, public.match_model_switches, public.challenger_predictions FROM PUBLIC;
REVOKE ALL ON FUNCTION public.guard_match_models() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.admin_match_model() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.admin_set_match_model(text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON public.match_model_switch, public.match_model_switches, public.challenger_predictions FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.guard_match_models() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.admin_match_model() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.admin_set_match_model(text) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.admin_match_model() TO authenticated;
        GRANT EXECUTE ON FUNCTION public.admin_set_match_model(text) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Check afterwards:
--   select live from match_model_switch;                                                         -- base
--   select has_function_privilege('anon', 'public.admin_set_match_model(text)', 'execute');      -- f
--   select has_function_privilege('authenticated', 'public.admin_set_match_model(text)', 'execute');  -- t
--   select has_table_privilege('anon', 'public.challenger_predictions', 'select'),
--          has_table_privilege('authenticated', 'public.match_model_switch', 'select');          -- f, f
--   select public.admin_set_match_model('a18');                                                  -- {"ok": false} here: the editor is no signed-in visitor
--   delete from match_model_switches;                                                            -- refused once it has rows

-- Repeatable. Applied 2026-10-14, to staging and to production.
-- Mends admin_match_model() (20261014_challenger_model.sql), so the Admin area's switch card shows
-- (found 2026-10-14, when the owner could not see it): it called pg_catalog.coalesce, which does not
-- exist, since COALESCE is part of SQL's grammar and not a function. Every call failed, the
-- site took no answer as no administrator, and admin_set_match_model(), which returns this, failed
-- too. Same answer, same grants (CREATE OR REPLACE keeps them). Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.admin_match_model() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'live', (SELECT s.live FROM public.match_model_switch s),
        'switches', (SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                         'at', x.switched_at, 'live', x.live) ORDER BY x.switched_at DESC), '[]'::jsonb)
                     FROM (SELECT w.switched_at, w.live FROM public.match_model_switches w
                           ORDER BY w.switched_at DESC LIMIT 50) x));
END;
$$;

COMMIT;

-- Check afterwards, signed in as the owner for a moment and undone:
--   begin;
--   select set_config('request.jwt.claims', json_build_object('role', 'authenticated',
--     'sub', (select id from auth.users where lower(email) = 'timdenby161@gmail.com'))::text, true);
--   set local role authenticated;
--   select public.admin_match_model();                 -- {"ok": true, "live": "base", "switches": []}
--   rollback;
--   select public.admin_match_model();                 -- {"ok": false} here: the editor is no signed-in visitor

-- Repeatable. Applied 2026-10-14, to staging and to production.
-- The two match models compared, for the Admin area's switch card (owner's decision 2026-10-14:
-- "the proper data in front of me to compare the two" before switching). Reads only.
--
--   admin_match_model_compare()  {"ok": false} for anyone but an administrator; for one:
--     finished   each model's log loss, Brier and share of right results on the same finished
--                matches since P18's start (2026-10-15), both predictions captured and written
--                before kickoff, scored on the 90-minute score: P18's population, so the gap here
--                is the one P18 judges (experiments/prospective/live_p18.py)
--     upcoming   fixtures not yet kicked off with both models' rows: how many, how often the two
--                pick a different favourite, the mean gap in each of home, draw and away
--     apart      the twenty upcoming fixtures where the two are furthest apart, both models'
--                chances and expected goals side by side
-- Cost: reads challenger_predictions (two rows a fixture) and fixtures by primary key, only when
-- the administrator opens the tracker; nothing is stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.admin_match_model_compare() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE finished jsonb; upcoming jsonb; apart jsonb;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;

    WITH done AS (
        SELECT f.fixture_id,
               CASE WHEN f.ft_home > f.ft_away THEN 0 WHEN f.ft_home = f.ft_away THEN 1 ELSE 2 END AS y,
               c.model, c.p_home, c.p_draw, c.p_away
        FROM public.fixtures f
        JOIN public.challenger_predictions c ON c.fixture_id = f.fixture_id
        WHERE f.kickoff >= '2026-10-15'::timestamptz AND f.status_short IN ('FT', 'AET', 'PEN')
          AND f.ft_home IS NOT NULL AND f.ft_away IS NOT NULL
          AND c.captured_at < f.kickoff AND c.written_at < f.kickoff
    ), paired AS (
        SELECT * FROM (SELECT d.*, pg_catalog.count(*) OVER (PARTITION BY d.fixture_id) AS models FROM done d) x
        WHERE x.models = 2
    ), scored AS (
        SELECT p.model,
               -pg_catalog.ln(GREATEST(CASE p.y WHEN 0 THEN p.p_home WHEN 1 THEN p.p_draw ELSE p.p_away END, 1e-12)) AS loss,
               pg_catalog.power(p.p_home - (p.y = 0)::int, 2) + pg_catalog.power(p.p_draw - (p.y = 1)::int, 2)
                 + pg_catalog.power(p.p_away - (p.y = 2)::int, 2) AS brier,
               (CASE p.y WHEN 0 THEN p.p_home WHEN 1 THEN p.p_draw ELSE p.p_away END
                  >= GREATEST(p.p_home, p.p_draw, p.p_away))::int AS right_result
        FROM paired p
    )
    SELECT COALESCE(pg_catalog.jsonb_object_agg(s.model, pg_catalog.jsonb_build_object(
               'n', s.n, 'log_loss', s.log_loss, 'brier', s.brier, 'accuracy', s.accuracy)), '{}'::jsonb)
    INTO finished
    FROM (SELECT model, pg_catalog.count(*) AS n, pg_catalog.avg(loss) AS log_loss,
                 pg_catalog.avg(brier) AS brier, pg_catalog.avg(right_result) AS accuracy
          FROM scored GROUP BY model) s;

    WITH next AS (
        SELECT f.fixture_id, f.kickoff, l.name AS league, th.name AS home, ta.name AS away,
               b.p_home AS b_home, b.p_draw AS b_draw, b.p_away AS b_away, b.home_xg AS b_hxg, b.away_xg AS b_axg,
               a.p_home AS a_home, a.p_draw AS a_draw, a.p_away AS a_away, a.home_xg AS a_hxg, a.away_xg AS a_axg
        FROM public.challenger_predictions b
        JOIN public.challenger_predictions a ON a.fixture_id = b.fixture_id AND a.model = 'a18'
        JOIN public.fixtures f ON f.fixture_id = b.fixture_id
        JOIN public.leagues l ON l.league_id = f.league_id
        JOIN public.teams th ON th.team_id = f.home_team_id
        JOIN public.teams ta ON ta.team_id = f.away_team_id
        WHERE b.model = 'base' AND f.kickoff > pg_catalog.now()
    ), gaps AS (
        SELECT n.*,
               GREATEST(pg_catalog.abs(n.a_home - n.b_home), pg_catalog.abs(n.a_draw - n.b_draw),
                        pg_catalog.abs(n.a_away - n.b_away)) AS gap,
               (CASE WHEN n.b_home >= GREATEST(n.b_draw, n.b_away) THEN 0 WHEN n.b_draw >= n.b_away THEN 1 ELSE 2 END)
                 <> (CASE WHEN n.a_home >= GREATEST(n.a_draw, n.a_away) THEN 0 WHEN n.a_draw >= n.a_away THEN 1 ELSE 2 END) AS differ
        FROM next n
    )
    SELECT pg_catalog.jsonb_build_object(
               'n', pg_catalog.count(*),
               'different_favourite', pg_catalog.count(*) FILTER (WHERE g.differ),
               'mean_gap', pg_catalog.jsonb_build_object(
                   'home', pg_catalog.avg(pg_catalog.abs(g.a_home - g.b_home)),
                   'draw', pg_catalog.avg(pg_catalog.abs(g.a_draw - g.b_draw)),
                   'away', pg_catalog.avg(pg_catalog.abs(g.a_away - g.b_away))),
               'a18_home_higher', pg_catalog.count(*) FILTER (WHERE g.a_home > g.b_home)),
           (SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                       'fixture', t.fixture_id, 'kickoff', t.kickoff, 'league', t.league, 'home', t.home, 'away', t.away,
                       'differ', t.differ, 'gap', t.gap,
                       'base', pg_catalog.jsonb_build_array(t.b_home, t.b_draw, t.b_away, t.b_hxg, t.b_axg),
                       'a18', pg_catalog.jsonb_build_array(t.a_home, t.a_draw, t.a_away, t.a_hxg, t.a_axg))
                   ORDER BY t.gap DESC, t.kickoff), '[]'::jsonb)
            FROM (SELECT * FROM gaps ORDER BY gap DESC, kickoff LIMIT 20) t)
    INTO upcoming, apart
    FROM gaps g;

    RETURN pg_catalog.jsonb_build_object('ok', true, 'start', '2026-10-15',
        'finished', finished, 'upcoming', upcoming, 'apart', apart);
END;
$$;

REVOKE ALL ON FUNCTION public.admin_match_model_compare() FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.admin_match_model_compare() FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.admin_match_model_compare() TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Check afterwards, signed in as the owner for a moment and undone:
--   begin;
--   select set_config('request.jwt.claims', json_build_object('role', 'authenticated',
--     'sub', (select id from auth.users where lower(email) = 'timdenby161@gmail.com'))::text, true);
--   set local role authenticated;
--   select public.admin_match_model_compare();   -- {"ok": true, "finished": {...}, "upcoming": {"n": ...}, "apart": [...]}
--   rollback;
--   select has_function_privilege('anon', 'public.admin_match_model_compare()', 'execute');   -- f

-- Repeatable. Applied 2026-10-15, to staging and to production.
-- The bookmakers beside the two match models on the Admin area's switch card (owner's request
-- 2026-10-15: "a bookies column so we can see all 3"). Replaces admin_match_model_compare()
-- (20261014_match_model_compare.sql) with the same answer and two additions:
--   finished.market        the bookmakers' log loss, Brier and share of right results on the
--                          finished matches that have stored prices, with base_priced and
--                          a18_priced: the two models on exactly those matches, so all three are
--                          read on the same games
--   apart[].market         the bookmakers' home, draw and away chances for an upcoming fixture,
--                          or null where no prices are stored yet (about 14 days before kickoff)
-- The bookmakers' chances are the Stats page's (site_record.market_consensus): each bookmaker's
-- complete home/draw/away set with its margin removed, averaged; odds.odd stops updating at
-- kickoff, so it is the closing price. Reads only; odds by fixture (odds_fixture_idx), for the
-- few dozen fixtures in question. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.admin_match_model_compare() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE finished jsonb; upcoming jsonb; apart jsonb;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF NOT site.is_admin() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;

    WITH done AS (
        SELECT f.fixture_id,
               CASE WHEN f.ft_home > f.ft_away THEN 0 WHEN f.ft_home = f.ft_away THEN 1 ELSE 2 END AS y,
               c.model, c.p_home, c.p_draw, c.p_away
        FROM public.fixtures f
        JOIN public.challenger_predictions c ON c.fixture_id = f.fixture_id
        WHERE f.kickoff >= '2026-10-15'::timestamptz AND f.status_short IN ('FT', 'AET', 'PEN')
          AND f.ft_home IS NOT NULL AND f.ft_away IS NOT NULL
          AND c.captured_at < f.kickoff AND c.written_at < f.kickoff
    ), paired AS (
        SELECT * FROM (SELECT d.*, pg_catalog.count(*) OVER (PARTITION BY d.fixture_id) AS models FROM done d) x
        WHERE x.models = 2
    ), priced AS (
        SELECT b.fixture_id,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Home') AS p_home,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Draw') AS p_draw,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Away') AS p_away
        FROM (SELECT o.fixture_id, o.selection AS sel,
                     (1 / o.odd::float8) / pg_catalog.sum(1 / o.odd::float8) OVER w AS p,
                     pg_catalog.count(*) OVER w AS k
              FROM public.odds o
              WHERE o.bet_id = 1 AND o.odd > 1 AND o.selection IN ('Home', 'Draw', 'Away')
                AND o.fixture_id IN (SELECT p.fixture_id FROM paired p)
              WINDOW w AS (PARTITION BY o.fixture_id, o.bookmaker_id)) b
        WHERE b.k = 3
        GROUP BY b.fixture_id
    ), rows_all AS (
        SELECT p.model AS who, p.y, p.p_home, p.p_draw, p.p_away FROM paired p
        UNION ALL
        SELECT p.model || '_priced', p.y, p.p_home, p.p_draw, p.p_away
        FROM paired p WHERE p.fixture_id IN (SELECT m.fixture_id FROM priced m)
        UNION ALL
        SELECT 'market', p.y, m.p_home, m.p_draw, m.p_away
        FROM priced m JOIN (SELECT DISTINCT x.fixture_id, x.y FROM paired x) p ON p.fixture_id = m.fixture_id
    ), scored AS (
        SELECT r.who,
               -pg_catalog.ln(GREATEST(CASE r.y WHEN 0 THEN r.p_home WHEN 1 THEN r.p_draw ELSE r.p_away END, 1e-12)) AS loss,
               pg_catalog.power(r.p_home - (r.y = 0)::int, 2) + pg_catalog.power(r.p_draw - (r.y = 1)::int, 2)
                 + pg_catalog.power(r.p_away - (r.y = 2)::int, 2) AS brier,
               (CASE r.y WHEN 0 THEN r.p_home WHEN 1 THEN r.p_draw ELSE r.p_away END
                  >= GREATEST(r.p_home, r.p_draw, r.p_away))::int AS right_result
        FROM rows_all r
    )
    SELECT COALESCE(pg_catalog.jsonb_object_agg(s.who, pg_catalog.jsonb_build_object(
               'n', s.n, 'log_loss', s.log_loss, 'brier', s.brier, 'accuracy', s.accuracy)), '{}'::jsonb)
    INTO finished
    FROM (SELECT who, pg_catalog.count(*) AS n, pg_catalog.avg(loss) AS log_loss,
                 pg_catalog.avg(brier) AS brier, pg_catalog.avg(right_result) AS accuracy
          FROM scored GROUP BY who) s;

    WITH next AS (
        SELECT f.fixture_id, f.kickoff, l.name AS league, th.name AS home, ta.name AS away,
               b.p_home AS b_home, b.p_draw AS b_draw, b.p_away AS b_away, b.home_xg AS b_hxg, b.away_xg AS b_axg,
               a.p_home AS a_home, a.p_draw AS a_draw, a.p_away AS a_away, a.home_xg AS a_hxg, a.away_xg AS a_axg
        FROM public.challenger_predictions b
        JOIN public.challenger_predictions a ON a.fixture_id = b.fixture_id AND a.model = 'a18'
        JOIN public.fixtures f ON f.fixture_id = b.fixture_id
        JOIN public.leagues l ON l.league_id = f.league_id
        JOIN public.teams th ON th.team_id = f.home_team_id
        JOIN public.teams ta ON ta.team_id = f.away_team_id
        WHERE b.model = 'base' AND f.kickoff > pg_catalog.now()
    ), gaps AS (
        SELECT n.*,
               GREATEST(pg_catalog.abs(n.a_home - n.b_home), pg_catalog.abs(n.a_draw - n.b_draw),
                        pg_catalog.abs(n.a_away - n.b_away)) AS gap,
               (CASE WHEN n.b_home >= GREATEST(n.b_draw, n.b_away) THEN 0 WHEN n.b_draw >= n.b_away THEN 1 ELSE 2 END)
                 <> (CASE WHEN n.a_home >= GREATEST(n.a_draw, n.a_away) THEN 0 WHEN n.a_draw >= n.a_away THEN 1 ELSE 2 END) AS differ
        FROM next n
    ), top AS (
        SELECT * FROM gaps ORDER BY gap DESC, kickoff LIMIT 20
    ), top_priced AS (
        SELECT b.fixture_id,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Home') AS p_home,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Draw') AS p_draw,
               pg_catalog.avg(b.p) FILTER (WHERE b.sel = 'Away') AS p_away
        FROM (SELECT o.fixture_id, o.selection AS sel,
                     (1 / o.odd::float8) / pg_catalog.sum(1 / o.odd::float8) OVER w AS p,
                     pg_catalog.count(*) OVER w AS k
              FROM public.odds o
              WHERE o.bet_id = 1 AND o.odd > 1 AND o.selection IN ('Home', 'Draw', 'Away')
                AND o.fixture_id IN (SELECT t.fixture_id FROM top t)
              WINDOW w AS (PARTITION BY o.fixture_id, o.bookmaker_id)) b
        WHERE b.k = 3
        GROUP BY b.fixture_id
    )
    SELECT pg_catalog.jsonb_build_object(
               'n', pg_catalog.count(*),
               'different_favourite', pg_catalog.count(*) FILTER (WHERE g.differ),
               'mean_gap', pg_catalog.jsonb_build_object(
                   'home', pg_catalog.avg(pg_catalog.abs(g.a_home - g.b_home)),
                   'draw', pg_catalog.avg(pg_catalog.abs(g.a_draw - g.b_draw)),
                   'away', pg_catalog.avg(pg_catalog.abs(g.a_away - g.b_away))),
               'a18_home_higher', pg_catalog.count(*) FILTER (WHERE g.a_home > g.b_home)),
           (SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                       'fixture', t.fixture_id, 'kickoff', t.kickoff, 'league', t.league, 'home', t.home, 'away', t.away,
                       'differ', t.differ, 'gap', t.gap,
                       'base', pg_catalog.jsonb_build_array(t.b_home, t.b_draw, t.b_away, t.b_hxg, t.b_axg),
                       'a18', pg_catalog.jsonb_build_array(t.a_home, t.a_draw, t.a_away, t.a_hxg, t.a_axg),
                       'market', CASE WHEN m.fixture_id IS NULL THEN NULL
                                      ELSE pg_catalog.jsonb_build_array(m.p_home, m.p_draw, m.p_away) END)
                   ORDER BY t.gap DESC, t.kickoff), '[]'::jsonb)
            FROM top t LEFT JOIN top_priced m ON m.fixture_id = t.fixture_id)
    INTO upcoming, apart
    FROM gaps g;

    RETURN pg_catalog.jsonb_build_object('ok', true, 'start', '2026-10-15',
        'finished', finished, 'upcoming', upcoming, 'apart', apart);
END;
$$;

REVOKE ALL ON FUNCTION public.admin_match_model_compare() FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.admin_match_model_compare() FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.admin_match_model_compare() TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Check afterwards, signed in as the owner for a moment and undone:
--   begin;
--   select set_config('request.jwt.claims', json_build_object('role', 'authenticated',
--     'sub', (select id from auth.users where lower(email) = 'timdenby161@gmail.com'))::text, true);
--   set local role authenticated;
--   select public.admin_match_model_compare() -> 'finished';   -- base, a18, market, base_priced, a18_priced
--   rollback;
--   select has_function_privilege('anon', 'public.admin_match_model_compare()', 'execute');   -- f

-- Repeatable. Applied 2026-10-21, to staging and to production.
-- Skill ranks (owner, 2026-10-21, MC-0030, experiments/skill_ranks): every listed outfield player
-- has a 0 to 100 score in seven skills (finishing, creating, passing, dribbling, ball-winning,
-- duels, defensive solidity), and the Players tab can list players by any of them.
--   players.skills         {skill: 0-100}, written by the player ratings
--                          (player_ratings.skill_scores) once this column is there
--   site.players.skills    the same, written by the export, for sorting; the player's row
--                          (data) carries them as its last field, blanked outside the free slice
--                          like his ranks (export.PLAYER_PAID_FIELDS)
--   site_players(...)      the live function with one change: p_sort 'k_<skill>' lists players
--                          by that skill, highest first, blanks last
-- The model and the export skip the columns until they are there, so this can be applied before
-- or after their code reaches main; the scores appear from the first nightly run after both.
-- Adds about 150 bytes a listed player to each table (about 1 MB each). Also in db/schema.sql.
BEGIN;

ALTER TABLE public.players ADD COLUMN IF NOT EXISTS skills jsonb;
ALTER TABLE site.players ADD COLUMN IF NOT EXISTS skills jsonb;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos', 'k_finishing', 'k_creating', 'k_passing', 'k_dribbling',
                                          'k_ball_winning', 'k_duels', 'k_solidity')
                               OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, in
                   -- the place the sort gives him (the order is a subscriber's, the ranks are hidden)
                   p.ord,
                   CASE WHEN whole OR p.free THEN p.data ELSE p.data_free END AS data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 2) = 'k_' THEN (p.skills->>pg_catalog.substr(sort_key, 3))::double precision
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards (after the next nightly run):
--   select count(skills), count(*) from site.players;                                    -- most outfield players, about 7,500
--   select public.site_players(p_sort => 'k_finishing', p_limit => 3)::json->'rows';     -- three of the best finishers

-- Repeatable. Applied 2026-10-21.
-- Every prediction on record (owner, 2026-10-21, T-058: transparency before marketing): every
-- finished club match's prediction as it was locked before kick-off, beside what happened, for
-- anyone to check, filtered by competition, club and dates.
--   site.prediction_record   one row per finished match with a prospective snapshot: the last
--                            one stored before kick-off (match_prediction_snapshots, which the
--                            database keeps append-only), its chances, likely score, when it was
--                            stored and its fingerprint (content_hash), and the score after 90
--                            minutes. Written by the export from the rows the methodology record
--                            already scores (site_record.store_prediction_record), only the rows
--                            that changed. In the site schema, which the Data API doesn't expose.
--   site_prediction_record(...)   for a date range (UTC days, either end open), competitions and
--                            a club: how many, how many right, the average log loss, the first
--                            match on record, the matches per competition in the range (for the
--                            menu), and a page of
--                            rows newest first (at most 500), with the names of the clubs in them.
-- Fixed SQL, definer's rights with an empty search path. About 300 bytes a match with its
-- indexes (30,000 made-up rows on staging, in a transaction rolled back: 9 MB; a page in 27 to
-- 77 ms, about 24 KB): about 7 MB a season at today's rate. The nightly writes only the day's new
-- matches. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS site.prediction_record (
    fixture_id integer PRIMARY KEY,
    kickoff timestamptz NOT NULL,
    league_id integer NOT NULL,
    home_id integer NOT NULL,
    away_id integer NOT NULL,
    p_home real NOT NULL,
    p_draw real NOT NULL,
    p_away real NOT NULL,
    likely text,                             -- the single most likely score
    home_xg real NOT NULL,
    away_xg real NOT NULL,
    hg smallint NOT NULL,                    -- the score after 90 minutes
    ag smallint NOT NULL,
    outcome smallint NOT NULL,               -- 0 home win, 1 draw, 2 away win
    right_call boolean NOT NULL,             -- the outcome given the highest chance happened
    log_loss real NOT NULL,                  -- minus the log of the chance given to what happened
    captured_at timestamptz NOT NULL,        -- when the prediction was stored
    version text NOT NULL,                   -- the model version that made it
    hash text NOT NULL                       -- the snapshot's content_hash
);
CREATE INDEX IF NOT EXISTS prediction_record_kickoff_idx ON site.prediction_record (kickoff);
CREATE INDEX IF NOT EXISTS prediction_record_home_idx ON site.prediction_record (home_id, kickoff);
CREATE INDEX IF NOT EXISTS prediction_record_away_idx ON site.prediction_record (away_id, kickoff);
ALTER TABLE site.prediction_record ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON site.prediction_record FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_prediction_record(p_from date DEFAULT NULL, p_to date DEFAULT NULL,
    p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH scope AS MATERIALIZED (
            SELECT * FROM site.prediction_record r
            WHERE (p_from IS NULL OR r.kickoff >= p_from::timestamp AT TIME ZONE 'UTC')
              AND (p_to IS NULL OR r.kickoff < (p_to + 1)::timestamp AT TIME ZONE 'UTC')
              AND (p_team IS NULL OR r.home_id = p_team OR r.away_id = p_team)),
        list AS MATERIALIZED (SELECT * FROM scope s WHERE p_leagues IS NULL OR s.league_id = ANY (p_leagues)),
        shown AS (SELECT * FROM list l ORDER BY l.kickoff DESC, l.fixture_id DESC
                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 500) OFFSET greatest(coalesce(p_offset, 0), 0))
        SELECT pg_catalog.json_build_object(
            'any', EXISTS (SELECT 1 FROM site.prediction_record),
            'since', (SELECT min(r.kickoff) FROM site.prediction_record r),      -- where the month menu starts
            'total', (SELECT count(*) FROM list),
            'right', (SELECT count(*) FILTER (WHERE l.right_call) FROM list l),
            'log_loss', (SELECT pg_catalog.round(avg(l.log_loss)::numeric, 4) FROM list l),
            'first', (SELECT min(l.kickoff) FROM list l),
            'last', (SELECT max(l.kickoff) FROM list l),
            -- matches per competition in the range and for the club, before the competition filter
            'comps', (SELECT coalesce(pg_catalog.json_object_agg(x.league_id, x.n), '{}'::json)
                      FROM (SELECT s.league_id, count(*) AS n FROM scope s GROUP BY s.league_id) x),
            -- [fixture, kickoff, competition, home, away, p_home, p_draw, p_away, likely, home_xg,
            --  away_xg, home goals, away goals, outcome, right, log loss, stored at, version, hash]
            'rows', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(s.fixture_id, s.kickoff, s.league_id, s.home_id, s.away_id,
                                                                                    s.p_home, s.p_draw, s.p_away, s.likely, s.home_xg, s.away_xg,
                                                                                    s.hg, s.ag, s.outcome, s.right_call, s.log_loss,
                                                                                    s.captured_at, s.version, s.hash)
                                                         ORDER BY s.kickoff DESC, s.fixture_id DESC), '[]'::json) FROM shown s),
            -- names for the clubs above, and no others
            'teams', (SELECT coalesce(pg_catalog.json_object_agg(t.team_id, t.name), '{}'::json) FROM public.teams t
                      WHERE t.team_id IN (SELECT s.home_id FROM shown s UNION SELECT s.away_id FROM shown s UNION SELECT p_team)))
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_prediction_record(date, date, integer[], integer, integer, integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON site.prediction_record FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_prediction_record(date, date, integer[], integer, integer, integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards (after the next nightly run):
--   select count(*), min(kickoff), max(kickoff) from site.prediction_record;    -- every scored match since 26 September
--   select public.site_prediction_record(p_limit => 3)::json->'rows';           -- the three latest

-- Repeatable. Applied 2026-10-22.
-- Player names as API-Football sent them, garbled (T-049, 2026-10-22): UTF-8 read as Latin-1,
-- "M. CvetkoviÄ\u0087" for M. Cvetković, "O. SÃ¸e" for O. Søe. Seen in production on 2026-10-22:
-- 75 names, 3 first names, 9 last names in players, nothing in any other table. The jobs repair
-- such text as it arrives from now on (pipeline/api.py repair_text); this puts back the rows
-- already stored, the same way: a value changes only if it reads back as valid UTF-8 (anything
-- else stays as it is), so a real name that merely looks odd is left alone. The site's tables
-- (site.players and the player pages) follow at the next nightly export. About 90 rows.
-- Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION pg_temp.unmangle(t text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
    IF t IS NULL OR t !~ '[Â-ß][\u0080-¿]|[à-ï][\u0080-¿]{2}' THEN
        RETURN t;
    END IF;
    RETURN convert_from(convert_to(t, 'LATIN1'), 'UTF8');
EXCEPTION WHEN others THEN
    RETURN t;
END; $$;

UPDATE public.players
SET name = pg_temp.unmangle(name), firstname = pg_temp.unmangle(firstname), lastname = pg_temp.unmangle(lastname)
WHERE name IS DISTINCT FROM pg_temp.unmangle(name)
   OR firstname IS DISTINCT FROM pg_temp.unmangle(firstname)
   OR lastname IS DISTINCT FROM pg_temp.unmangle(lastname);

COMMIT;

-- Check afterwards (should be 0):
--   select count(*) from players where name ~ '[Â-ß][\u0080-¿]|[à-ï][\u0080-¿]{2}';
--   select name from players where player_id = 398190;     -- M. Cvetković

-- Repeatable. Applied 2026-10-22.
-- The player names 20261022_repair_player_names.sql left garbled (T-049, 2026-10-22): three that
-- are garbled only in part ("A. Ã\u0096ztürk", "O. Ã\u0087akıroÄ\u009flu") or in the Windows-1252
-- form ("QarÉ™hmÉ™dov"), which a whole-string repair can't put back. Each garbled character is
-- put back on its own, as the jobs now do as names arrive (pipeline/api.py repair_text): a match
-- changes only if it reads back as one valid UTF-8 character. Needs nothing else. Also in
-- db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION pg_temp.unmangle_each(t text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    m text;
    fixed text;
    out text := t;
BEGIN
    IF t IS NULL THEN
        RETURN t;
    END IF;
    FOR m IN SELECT (regexp_matches(t, '[Â-ß][\u0080-¿ŒœŠšŸŽžƒˆ˜–—‘-„†-•…‰‹›€™]|[à-ï][\u0080-¿€™ŒœŠš]{2}', 'g'))[1] LOOP
        fixed := NULL;
        BEGIN
            fixed := convert_from(convert_to(m, 'LATIN1'), 'UTF8');
        EXCEPTION WHEN others THEN
            BEGIN
                fixed := convert_from(convert_to(m, 'WIN1252'), 'UTF8');
            EXCEPTION WHEN others THEN
                fixed := NULL;
            END;
        END;
        IF fixed IS NOT NULL THEN
            out := replace(out, m, fixed);
        END IF;
    END LOOP;
    RETURN out;
END; $$;

UPDATE public.players
SET name = pg_temp.unmangle_each(name), firstname = pg_temp.unmangle_each(firstname), lastname = pg_temp.unmangle_each(lastname)
WHERE name IS DISTINCT FROM pg_temp.unmangle_each(name)
   OR firstname IS DISTINCT FROM pg_temp.unmangle_each(firstname)
   OR lastname IS DISTINCT FROM pg_temp.unmangle_each(lastname);

COMMIT;

-- Check afterwards (should be 0, and A. Öztürk):
--   select count(*) from players where name ~ '[Â-ß][\u0080-¿]|[à-ï][\u0080-¿]{2}';
--   select name from players where player_id = 493965;

-- Repeatable. Applied 2026-10-22.
-- Keeper skills (owner, 2026-10-22, MC-0037, experiments/keeper_skills): the Players tab can list
-- keepers by shot-stopping, goals prevented and distribution. site_players(...) is the function of
-- 20261021_player_skills.sql with one change: p_sort also takes 'k_shot_stopping',
-- 'k_goals_prevented' and 'k_distribution' (the scores are in site.players.skills already, written
-- by the export once the model has them; players without one come last, as for every skill).
-- Fixed SQL, definer's rights with an empty search path, grants unchanged. Nothing is stored.
-- Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos', 'k_finishing', 'k_creating', 'k_passing', 'k_dribbling',
                                          'k_ball_winning', 'k_duels', 'k_solidity',
                                          'k_shot_stopping', 'k_goals_prevented', 'k_distribution')
                               OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, in
                   -- the place the sort gives him (the order is a subscriber's, the ranks are hidden)
                   p.ord,
                   CASE WHEN whole OR p.free THEN p.data ELSE p.data_free END AS data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 2) = 'k_' THEN (p.skills->>pg_catalog.substr(sort_key, 3))::double precision
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards (after the next nightly run):
--   select public.site_players(p_sort => 'k_shot_stopping', p_limit => 3)::json->'rows';     -- three of the best shot-stoppers

-- Repeatable. Applied 2026-10-23.
-- Skill scores are for subscribers (owner, 2026-10-23, for the launch): every player's, the free
-- slice included. site_players(...) is the function of 20261022_keeper_skill_sorts.sql with one
-- change: for anyone not entitled, a player in the free slice comes with his row's last field, his
-- skill scores, blanked (players outside it were blanked already, as data_free). Sorting by a skill
-- keeps the subscriber's order with the scores hidden, as every list behind the paywall does.
-- Fixed SQL, definer's rights with an empty search path, grants unchanged. Nothing is stored.
-- Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos', 'k_finishing', 'k_creating', 'k_passing', 'k_dribbling',
                                          'k_ball_winning', 'k_duels', 'k_solidity',
                                          'k_shot_stopping', 'k_goals_prevented', 'k_distribution')
                               OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, in
                   -- the place the sort gives him (the order is a subscriber's, the ranks are hidden)
                   p.ord,
                   -- a player in the free slice, for anyone not entitled: his whole row but his skill
                   -- scores, the row's last field (export.SITE_PLAYER_FIELDS), which are for subscribers
                   CASE WHEN whole THEN p.data
                        WHEN p.free THEN ((p.data::jsonb - (pg_catalog.jsonb_array_length(p.data::jsonb) - 1)) || 'null'::jsonb)::json
                        ELSE p.data_free END AS data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 2) = 'k_' THEN (p.skills->>pg_catalog.substr(sort_key, 3))::double precision
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Check afterwards, signed out (should be null): the last field of the first free player's row
--   select (public.site_players(p_limit => 1)::json->'rows'->0->-1);

-- Repeatable. Applied 2026-10-30, to staging and to production.
-- Match events: goals, cards, substitutions and VAR decisions with their minute (owner's decision
-- 2026-10-30, T-074). The /fixtures?ids= responses the jobs already fetch for player-data
-- fixtures (sync_fixture_players) carry them and they were thrown away; keeping them costs no API
-- calls. They are what plus-minus player ratings need: who was on the pitch when each goal went in.
--
--   fixture_events   one row per event, in the order the feed lists them (seq from 0). A
--                    fixture's rows are replaced whole whenever it is fetched again.
--                    player_id is the event's player (the scorer, the player booked, the player
--                    going off); assist_id the other (the assist, the player coming on). A
--                    suppressed player is stored as null in either.
--
-- About 20 rows a match, ~110,000 a season in the 13 player-data leagues: 10 to 15 MB a season.
-- Nothing here is reachable by the public key. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.fixture_events (
    fixture_id integer NOT NULL REFERENCES public.fixtures(fixture_id) ON DELETE CASCADE,
    seq smallint NOT NULL,
    team_id integer,
    player_id integer,
    assist_id integer,
    elapsed smallint,
    extra smallint,
    type text,
    detail text,
    PRIMARY KEY (fixture_id, seq)
);
ALTER TABLE public.fixture_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.fixture_events FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON public.fixture_events FROM %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

-- db/migrations/20261123_fantasy_points_public.sql
-- Repeatable. Applied 2026-11-23, to staging and to production.
-- The Fantasy points page for every signed-in account (T-104, owner's decision 2026-11-23: free
-- with an account, with prices and injury flags, not for subscribers only; partly supersedes the
-- owner-only rule of 2026-10-02 for this one document). Only the 'fpl_predictions' document is
-- opened: the owner's team, the lock-ins and the Fantasy EFL predictions stay behind
-- fpl_owner_data. Signed-out visitors (the public key alone) and anonymous sign-ins get nothing.
--
--   fantasy_points_stamp()   {ok, updated_at} for a signed-in caller, else {ok: false, error}.
--                            About 100 bytes: the site asks it on every view, as the visitor,
--                            and keeps the document in memory until the stamp changes.
--   fantasy_points_doc()     {ok, updated_at, doc} for a signed-in caller, else {ok: false, error}.
--                            About 1 MB: fetched once a night after the export, and after a restart.
--
-- No table changes, nothing stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.fantasy_points_stamp() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF auth.uid() IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to see this');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'updated_at', (SELECT d.updated_at FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'));
END; $$;

CREATE OR REPLACE FUNCTION public.fantasy_points_doc() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF auth.uid() IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to see this');
    END IF;
    RETURN coalesce((SELECT pg_catalog.jsonb_build_object('ok', true, 'updated_at', d.updated_at, 'doc', d.doc)
                     FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'),
                    pg_catalog.jsonb_build_object('ok', true, 'updated_at', null, 'doc', null));
END; $$;

REVOKE ALL ON FUNCTION public.fantasy_points_stamp() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.fantasy_points_doc() FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.fantasy_points_stamp() FROM anon;
        REVOKE ALL ON FUNCTION public.fantasy_points_doc() FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.fantasy_points_stamp() TO authenticated;
        GRANT EXECUTE ON FUNCTION public.fantasy_points_doc() TO authenticated;
    END IF;
END; $$;

COMMIT;

-- db/migrations/20261123_beat_the_model.sql
-- Repeatable. Applied 2026-11-23, to staging and to production.
-- Beat the Model (T-095, owner's decisions 2026-11-23): signed-in accounts predict the score of
-- every match of each Premier League round before kick-off; 3 points for the exact score, 1 for
-- the right result. The model plays too, with its most likely score. A player sees the model's
-- score for a match once they have picked it, so a pick is final once made; everyone sees it at
-- kick-off. One overall table, by round and by season, under a display name the player chooses
-- (never the email). No mini-leagues.
--
--   btm_players     a player's display name (3 to 20 letters, digits, spaces, . _ -), unique
--                   whatever the case. A player without one is scored but not in the table.
--   btm_picks       one row per player and match, final once written. points stays null until
--                   btm_score() marks the match.
--   btm_model       the model's score for a match, frozen by btm_score() at the first run after
--                   kick-off from site.matches (the 'likely' field), and its points.
--   btm_rounds      each player's points, exact scores, right results and picks in a round.
--   btm_seasons     the same for the season. Both are added to as matches finish, never rebuilt.
--
--   btm_round(p_round)    a round's matches with the caller's picks and points, the model's score
--                         where the caller has picked or the match has kicked off, and the
--                         caller's display name. p_round null: the round being played or next.
--   btm_pick(p_fixture, p_home, p_away)   saves a pick before kick-off; answers the model's score.
--   btm_set_name(p_name)  sets or changes the caller's display name.
--   btm_table(p_round)    the top 50 of the season (p_round null) or of a round, the caller's own
--                         row and the model's, by points then exact scores.
--   btm_score()           for the jobs only (every match-day run): freezes the model's score of
--                         each Premier League match that has kicked off, then marks the picks of
--                         finished matches and adds them to btm_rounds and btm_seasons. With
--                         nothing to do it is three small reads: the last 30 days of Premier
--                         League matches, btm_model (about 380 rows a season) and the unscored
--                         picks' partial index. A rerun adds nothing twice.
--
-- A season is named by the year it starts (August 2026 to May 2027 is 2026); a round is the number
-- at the end of the match's round label ('Regular Season - 13'). Premier League is league 39.
-- Size: about 150 bytes a pick, 380 picks a player a season: about 57 MB a season at 1,000
-- players. Leaving the site (deleting the account) removes a player's rows (ON DELETE CASCADE).
-- Nothing here is reachable by the public key alone, and an anonymous sign-in (no email) counts
-- as signed out. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_players (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    display_name text NOT NULL CHECK (display_name ~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$'),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS btm_players_name_idx ON public.btm_players (lower(display_name));

CREATE TABLE IF NOT EXISTS public.btm_picks (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    fixture_id integer NOT NULL,
    home smallint NOT NULL CHECK (home BETWEEN 0 AND 20),
    away smallint NOT NULL CHECK (away BETWEEN 0 AND 20),
    picked_at timestamptz NOT NULL DEFAULT now(),
    points smallint,
    PRIMARY KEY (user_id, fixture_id)
);
CREATE INDEX IF NOT EXISTS btm_picks_unscored_idx ON public.btm_picks (fixture_id) WHERE points IS NULL;

CREATE TABLE IF NOT EXISTS public.btm_model (
    fixture_id integer PRIMARY KEY,
    season smallint NOT NULL,
    round smallint NOT NULL,
    home smallint,
    away smallint,
    taken_at timestamptz NOT NULL DEFAULT now(),
    points smallint
);
CREATE INDEX IF NOT EXISTS btm_model_round_idx ON public.btm_model (season, round);

CREATE TABLE IF NOT EXISTS public.btm_rounds (
    season smallint NOT NULL,
    round smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    points integer NOT NULL DEFAULT 0,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, round, user_id)
);

CREATE TABLE IF NOT EXISTS public.btm_seasons (
    season smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    points integer NOT NULL DEFAULT 0,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, user_id)
);

ALTER TABLE public.btm_players ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_picks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_model ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_seasons ENABLE ROW LEVEL SECURITY;

-- The season a kick-off belongs to: August 2026 to May 2027 is 2026
CREATE OR REPLACE FUNCTION public.btm_season_of(p_at timestamptz) RETURNS smallint
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT pg_catalog.date_part('year', (p_at AT TIME ZONE 'UTC') - interval '6 months')::smallint;
$$;

-- Points for a pick against a full-time score: 3 exact, 1 the right result, else 0
CREATE OR REPLACE FUNCTION public.btm_points(p_home integer, p_away integer, p_hg integer, p_ag integer) RETURNS smallint
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT CASE WHEN p_home IS NULL OR p_away IS NULL OR p_hg IS NULL OR p_ag IS NULL THEN NULL
                WHEN p_home = p_hg AND p_away = p_ag THEN 3
                WHEN pg_catalog.sign(p_home - p_away) = pg_catalog.sign(p_hg - p_ag) THEN 1
                ELSE 0 END::smallint;
$$;

CREATE OR REPLACE FUNCTION public.btm_round(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_round IS NULL THEN
        -- the round being played or next: the one holding the earliest unfinished match, among
        -- rounds with at least 5 matches listed (so a single rearranged game doesn't take over)
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'home', m.home_id, 'away', m.away_id,
                'status', m.status, 'hg', m.data->7, 'ag', m.data->8,
                'pick', CASE WHEN k.fixture_id IS NULL THEN NULL ELSE pg_catalog.jsonb_build_array(k.home, k.away) END,
                'points', k.points,
                'model', CASE WHEN b.fixture_id IS NOT NULL THEN pg_catalog.to_jsonb(b.home::text || '-' || b.away::text)
                              WHEN k.fixture_id IS NOT NULL OR m.kickoff <= pg_catalog.now() THEN (m.data->16)::jsonb
                              ELSE NULL END,
                'model_points', b.points)
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            LEFT JOIN public.btm_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id
            LEFT JOIN public.btm_model b ON b.fixture_id = m.fixture_id
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_pick(p_fixture integer, p_home integer, p_away integer) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF p_home IS NULL OR p_away IS NULL OR p_home NOT BETWEEN 0 AND 20 OR p_away NOT BETWEEN 0 AND 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a valid score');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id = 39;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff <= pg_catalog.now() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'This match has kicked off');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    INSERT INTO public.btm_picks (user_id, fixture_id, home, away) VALUES (v_me, p_fixture, p_home, p_away)
    ON CONFLICT (user_id, fixture_id) DO NOTHING;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You have already picked this match');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', pg_catalog.jsonb_build_array(p_home, p_away),
                                         'model', m.data->16);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_set_name(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_name text := pg_catalog.btrim(p_name);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_name IS NULL OR v_name !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false,
            'error', '3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed)');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_players p WHERE pg_catalog.lower(p.display_name) = pg_catalog.lower(v_name)
               AND p.user_id <> v_me) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
    END IF;
    INSERT INTO public.btm_players (user_id, display_name) VALUES (v_me, v_name)
    ON CONFLICT (user_id) DO UPDATE SET display_name = EXCLUDED.display_name;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
EXCEPTION WHEN unique_violation THEN
    RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
END; $$;

CREATE OR REPLACE FUNCTION public.btm_table(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH entries AS (
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.points DESC, r.exact DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id),
        model AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0) AS points,
                   pg_catalog.count(*) FILTER (WHERE b.points = 3) AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1) AS results,
                   pg_catalog.count(b.points) AS played
            FROM public.btm_model b
            WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round))
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points,
                                                                                       n.exact, n.results, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points, n.exact, n.results, n.played, true)
                   FROM named n WHERE n.user_id = v_me),
            'model', (SELECT pg_catalog.jsonb_build_array(m.points, m.exact, m.results, m.played) FROM model m)));
END; $$;

-- For the jobs (every match-day run). Returns how many picks it marked.
CREATE OR REPLACE FUNCTION public.btm_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    marked integer := 0;
BEGIN
    -- 1. Freeze the model's score of each Premier League match that has kicked off
    INSERT INTO public.btm_model (fixture_id, season, round, home, away)
    SELECT m.fixture_id, public.btm_season_of(m.kickoff),
           pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint,
           pg_catalog.split_part(m.data->>16, '-', 1)::smallint,
           pg_catalog.split_part(m.data->>16, '-', 2)::smallint
    FROM site.matches m
    WHERE m.league_id = 39 AND m.kickoff <= pg_catalog.now() AND m.kickoff > pg_catalog.now() - interval '30 days'
      AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
      AND (m.data->>16) ~ '^\d+-\d+$'
    ON CONFLICT (fixture_id) DO NOTHING;

    -- 2. Mark the model's points for finished matches
    UPDATE public.btm_model b
    SET points = public.btm_points(b.home, b.away, (m.data->>7)::integer, (m.data->>8)::integer)
    FROM site.matches m
    WHERE b.points IS NULL AND m.fixture_id = b.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
      AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL;

    -- 3. Mark the players' picks for finished matches and add them to the round and season
    WITH scored AS (
        UPDATE public.btm_picks k
        SET points = public.btm_points(k.home, k.away, (m.data->>7)::integer, (m.data->>8)::integer)
        FROM site.matches m
        WHERE k.points IS NULL AND m.fixture_id = k.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
          AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
        RETURNING k.user_id, k.points, public.btm_season_of(m.kickoff) AS season,
                  pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round),
    by_round AS (
        SELECT s.season, s.round, s.user_id, pg_catalog.sum(s.points)::integer AS points,
               pg_catalog.count(*) FILTER (WHERE s.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE s.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played
        FROM scored s GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_rounds AS t (season, round, user_id, points, exact, results, played)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_seasons AS t (season, user_id, points, exact, results, played)
        SELECT r.season, r.user_id, pg_catalog.sum(r.points), pg_catalog.sum(r.exact), pg_catalog.sum(r.results),
               pg_catalog.sum(r.played)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO marked FROM scored;
    RETURN marked;
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the four functions
-- players use (btm_score is for the jobs, which connect as the database owner)
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_players, public.btm_picks, public.btm_model, public.btm_rounds, public.btm_seasons FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_score() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_season_of(timestamptz), public.btm_points(integer, integer, integer, integer) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_season_of(timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_points(integer, integer, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_round(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_pick(integer, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_set_name(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_table(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_round(integer), public.btm_pick(integer, integer, integer),
                               public.btm_set_name(text), public.btm_table(integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_round(integer), public.btm_pick(integer, integer, integer),
                                  public.btm_set_name(text), public.btm_table(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-25, to staging and to production.
-- A league's next round is free even when it is more than 7 days away (T-102, owner's decision
-- 2026-11-25): in an international break the Premier League's next round was over a week off,
-- so a free visitor saw no chances at all on its Matches tab. The 7-day line stays (the owner's
-- rule of 2026-10-06); on top of it, for a league with nothing in the next 7 days, its matches
-- kicking off within 4 days of its next kick-off (a round, Friday to Monday) are free too.
-- The export cuts each league's own file the same way (site_clubs.cut_league_fixtures,
-- NEXT_ROUND_DAYS). Only site_matches changes: the same arguments, grants and answer shape.
-- The next kick-off is one look-up on matches_league_idx (league_id, kickoff), made only for a
-- row more than 7 days away and only for a visitor who isn't entitled. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_matches(p_from timestamptz DEFAULT NULL, p_to timestamptz DEFAULT NULL,
                                               p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL,
                                               p_ids integer[] DEFAULT NULL) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    whole boolean := site.entitled();
    soon timestamptz := pg_catalog.now() + interval '7 days';
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'matches', coalesce(pg_catalog.json_agg(x.data ORDER BY x.kickoff, x.fixture_id), '[]'::json),
            'reasons', coalesce(pg_catalog.json_object_agg(x.fixture_id, x.reasons) FILTER (WHERE x.reasons IS NOT NULL), '{}'::json),
            'paywall', NOT whole)
        FROM (SELECT m.fixture_id, m.kickoff,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.data
                          WHEN m.kickoff <= soon THEN coalesce(m.data_free, m.data_locked)
                          -- a league with nothing in the next 7 days: its next round is free
                          WHEN (SELECT n.kickoff FROM site.matches n
                                WHERE n.league_id = m.league_id AND n.kickoff > pg_catalog.now()
                                ORDER BY n.kickoff LIMIT 1) > soon
                               AND m.kickoff <= (SELECT n.kickoff FROM site.matches n
                                                WHERE n.league_id = m.league_id AND n.kickoff > pg_catalog.now()
                                                ORDER BY n.kickoff LIMIT 1) + interval '4 days'
                               THEN coalesce(m.data_free, m.data_locked)
                          ELSE m.data_locked END AS data,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.reasons END AS reasons
              FROM site.matches m
              WHERE (p_from IS NOT NULL OR p_to IS NOT NULL OR p_leagues IS NOT NULL OR p_team IS NOT NULL OR p_ids IS NOT NULL)
                AND (p_from IS NULL OR m.kickoff >= p_from) AND (p_to IS NULL OR m.kickoff < p_to)
                AND (p_leagues IS NULL OR m.league_id = ANY (p_leagues))
                AND (p_team IS NULL OR m.home_id = p_team OR m.away_id = p_team)
                AND (p_ids IS NULL OR m.fixture_id = ANY (p_ids))
                -- a row the export hasn't given its blanked copies yet is left out for the
                -- unentitled, not shown whole
                AND (whole OR m.kickoff <= pg_catalog.now() OR m.data_locked IS NOT NULL)
              ORDER BY m.kickoff, m.fixture_id LIMIT 2000) x
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_matches(timestamptz, timestamptz, integer[], integer, integer[]) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-25, to staging and to production.
-- The four public site functions that take lists answer nothing when a list is far longer than
-- any page sends (T-098, owner's go-ahead 2026-11-25): anyone holding the public key can call
-- them straight at Supabase, past the site's kept answers, and a huge list makes every row's
-- check expensive until the role's statement timeout (anon 3 s, authenticated 8 s, read
-- 2026-11-25). Limits: 2,000 player or club ids (the site sends at most 1,000 players, and the
-- cup filter every club still in a cup), 500 leagues, nations, positions or groups, 40 search
-- words (the site cuts a search to 80 characters) of 100,000 bytes in all, 200 characters of
-- search text, 10 values in a range.
-- Each function is otherwise word for word the version live on 2026-11-25 (checked against
-- staging and production), the check added as the first statement of its body. CREATE OR
-- REPLACE keeps each function's owner and grants. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_players(
    p_ids integer[] DEFAULT NULL, p_leagues integer[] DEFAULT NULL, p_teams integer[] DEFAULT NULL,
    p_nats text[] DEFAULT NULL, p_not_leagues integer[] DEFAULT NULL, p_positions text[] DEFAULT NULL,
    p_age integer[] DEFAULT NULL, p_ab integer[] DEFAULT NULL, p_crank integer[] DEFAULT NULL,
    p_mins integer[] DEFAULT NULL, p_q text DEFAULT NULL, p_words text[] DEFAULT NULL,
    p_sort text DEFAULT 's0', p_groups text[] DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0, p_count boolean DEFAULT false) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    sort_key text := CASE WHEN p_sort IN ('age', 'ga', 'pos', 'k_finishing', 'k_creating', 'k_passing', 'k_dribbling',
                                          'k_ball_winning', 'k_duels', 'k_solidity',
                                          'k_shot_stopping', 'k_goals_prevented', 'k_distribution')
                               OR p_sort ~ '^[sf][0-9]{1,2}$' THEN p_sort ELSE 's0' END;
    sort_at integer := CASE WHEN sort_key ~ '^[sf][0-9]' THEN pg_catalog.substr(sort_key, 2)::integer + 1 END;
    whole boolean := site.entitled();
BEGIN
    -- T-098: lists past any real page's size are answered with nothing (the site sends at most 1,000 ids)
    IF coalesce(pg_catalog.cardinality(p_ids), 0) > 2000
       OR coalesce(pg_catalog.cardinality(p_leagues), 0) > 500 OR coalesce(pg_catalog.cardinality(p_teams), 0) > 2000
       OR coalesce(pg_catalog.cardinality(p_nats), 0) > 500 OR coalesce(pg_catalog.cardinality(p_not_leagues), 0) > 500
       OR coalesce(pg_catalog.cardinality(p_positions), 0) > 500 OR coalesce(pg_catalog.cardinality(p_groups), 0) > 500
       OR coalesce(pg_catalog.cardinality(p_words), 0) > 40 OR coalesce(pg_catalog.octet_length(p_words::text), 0) > 100000
       OR coalesce(pg_catalog.length(p_q), 0) > 200
       OR coalesce(pg_catalog.cardinality(p_age), 0) > 10 OR coalesce(pg_catalog.cardinality(p_ab), 0) > 10
       OR coalesce(pg_catalog.cardinality(p_crank), 0) > 10 OR coalesce(pg_catalog.cardinality(p_mins), 0) > 10 THEN
        RETURN NULL;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH fit AS MATERIALIZED (
            SELECT p.league_id, p.team_id, p.name_lc,
                   -- a player outside the free slice, for anyone not entitled: his blanked row, in
                   -- the place the sort gives him (the order is a subscriber's, the ranks are hidden)
                   p.ord,
                   -- a player in the free slice, for anyone not entitled: his whole row but his skill
                   -- scores, the row's last field (export.SITE_PLAYER_FIELDS), which are for subscribers
                   CASE WHEN whole THEN p.data
                        WHEN p.free THEN ((p.data::jsonb - (pg_catalog.jsonb_array_length(p.data::jsonb) - 1)) || 'null'::jsonb)::json
                        ELSE p.data_free END AS data,
                   CASE WHEN sort_key = 'age' THEN -p.age::double precision
                        WHEN sort_key = 'ga' THEN p.ga
                        WHEN sort_key = 'pos' THEN (SELECT max((p.pos_ranks->>g.g)::double precision) FROM pg_catalog.unnest(p_groups) g(g))
                        WHEN pg_catalog.left(sort_key, 2) = 'k_' THEN (p.skills->>pg_catalog.substr(sort_key, 3))::double precision
                        WHEN pg_catalog.left(sort_key, 1) = 's' THEN p.seasons[sort_at]
                        ELSE p.future[sort_at] END AS v
            FROM site.players p
            WHERE (whole OR p.free OR p.data_free IS NOT NULL)      -- never the whole row for want of a blanked one
              AND (p_ids IS NULL OR p.player_id = ANY (p_ids))
              AND (p_leagues IS NULL OR p.league_id = ANY (p_leagues))
              AND (p_teams IS NULL OR p.team_id = ANY (p_teams))
              AND (p_nats IS NULL OR p.nationality = ANY (p_nats))
              AND (p_not_leagues IS NULL OR p.league_id IS NULL OR p.league_id <> ALL (p_not_leagues))
              AND (p_positions IS NULL OR p.plays && p_positions)
              AND (p_age IS NULL OR (p_age[1] IS NULL AND p_age[2] IS NULL)
                   OR (p.age IS NOT NULL AND (p_age[1] IS NULL OR p.age >= p_age[1]) AND (p_age[2] IS NULL OR p.age <= p_age[2])))
              AND (p_ab IS NULL OR (p_ab[1] IS NULL AND p_ab[2] IS NULL)
                   OR ((whole OR p.free) AND p.ability IS NOT NULL AND (p_ab[1] IS NULL OR p.ability >= p_ab[1]) AND (p_ab[2] IS NULL OR p.ability <= p_ab[2])))
              AND (p_crank IS NULL OR (p_crank[1] IS NULL AND p_crank[2] IS NULL)
                   OR (p.club_world IS NOT NULL AND (p_crank[1] IS NULL OR p.club_world >= p_crank[1]) AND (p_crank[2] IS NULL OR p.club_world <= p_crank[2])))
              AND (p_mins IS NULL OR (p_mins[1] IS NULL AND p_mins[2] IS NULL)
                   OR (p.minutes IS NOT NULL AND (p_mins[1] IS NULL OR p.minutes >= p_mins[1]) AND (p_mins[2] IS NULL OR p.minutes <= p_mins[2])))
              AND (p_q IS NULL OR pg_catalog.strpos(p.name_lc, p_q) > 0
                   OR (coalesce(pg_catalog.cardinality(p_words), 0) > 0 AND NOT EXISTS (
                           SELECT 1 FROM pg_catalog.unnest(p_words) w(w)
                           WHERE NOT (pg_catalog.strpos(' ' || p.name_fold, ' ' || pg_catalog.split_part(w.w, '|', 1)) > 0
                                      OR CASE WHEN p.team_id IS NULL THEN pg_catalog.split_part(w.w, '|', 2) = '1'
                                              ELSE p.team_id::text = ANY (pg_catalog.string_to_array(pg_catalog.split_part(w.w, '|', 3), ',')) END))))
        )
        SELECT CASE WHEN p_count THEN pg_catalog.json_build_object(
                   'counts', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.league_id, c.team_id, c.n)), '[]'::json)
                              FROM (SELECT f.league_id, f.team_id, count(*) AS n FROM fit f GROUP BY 1, 2) c))
               ELSE pg_catalog.json_build_object(
                   'total', (SELECT count(*) FROM fit),
                   'paywall', NOT whole,
                   'rows', (SELECT coalesce(pg_catalog.json_agg(r.data ORDER BY r.v DESC NULLS LAST, r.ord, r.name_lc), '[]'::json)
                            FROM (SELECT f.data, f.v, f.ord, f.name_lc FROM fit f ORDER BY f.v DESC NULLS LAST, f.ord, f.name_lc
                                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 2000) OFFSET greatest(coalesce(p_offset, 0), 0)) r))
               END
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_matches(p_from timestamptz DEFAULT NULL, p_to timestamptz DEFAULT NULL,
                                               p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL,
                                               p_ids integer[] DEFAULT NULL) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    whole boolean := site.entitled();
    soon timestamptz := pg_catalog.now() + interval '7 days';
BEGIN
    -- T-098: lists past any real page's size are answered with nothing
    IF coalesce(pg_catalog.cardinality(p_ids), 0) > 2000 OR coalesce(pg_catalog.cardinality(p_leagues), 0) > 500 THEN
        RETURN NULL;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'matches', coalesce(pg_catalog.json_agg(x.data ORDER BY x.kickoff, x.fixture_id), '[]'::json),
            'reasons', coalesce(pg_catalog.json_object_agg(x.fixture_id, x.reasons) FILTER (WHERE x.reasons IS NOT NULL), '{}'::json),
            'paywall', NOT whole)
        FROM (SELECT m.fixture_id, m.kickoff,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.data
                          WHEN m.kickoff <= soon THEN coalesce(m.data_free, m.data_locked)
                          -- a league with nothing in the next 7 days: its next round is free
                          WHEN (SELECT n.kickoff FROM site.matches n
                                WHERE n.league_id = m.league_id AND n.kickoff > pg_catalog.now()
                                ORDER BY n.kickoff LIMIT 1) > soon
                               AND m.kickoff <= (SELECT n.kickoff FROM site.matches n
                                                WHERE n.league_id = m.league_id AND n.kickoff > pg_catalog.now()
                                                ORDER BY n.kickoff LIMIT 1) + interval '4 days'
                               THEN coalesce(m.data_free, m.data_locked)
                          ELSE m.data_locked END AS data,
                     CASE WHEN whole OR m.kickoff <= pg_catalog.now() THEN m.reasons END AS reasons
              FROM site.matches m
              WHERE (p_from IS NOT NULL OR p_to IS NOT NULL OR p_leagues IS NOT NULL OR p_team IS NOT NULL OR p_ids IS NOT NULL)
                AND (p_from IS NULL OR m.kickoff >= p_from) AND (p_to IS NULL OR m.kickoff < p_to)
                AND (p_leagues IS NULL OR m.league_id = ANY (p_leagues))
                AND (p_team IS NULL OR m.home_id = p_team OR m.away_id = p_team)
                AND (p_ids IS NULL OR m.fixture_id = ANY (p_ids))
                -- a row the export hasn't given its blanked copies yet is left out for the
                -- unentitled, not shown whole
                AND (whole OR m.kickoff <= pg_catalog.now() OR m.data_locked IS NOT NULL)
              ORDER BY m.kickoff, m.fixture_id LIMIT 2000) x
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_prediction_record(p_from date DEFAULT NULL, p_to date DEFAULT NULL,
    p_leagues integer[] DEFAULT NULL, p_team integer DEFAULT NULL, p_limit integer DEFAULT 100,
    p_offset integer DEFAULT 0) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    -- T-098: lists past any real page's size are answered with nothing
    IF coalesce(pg_catalog.cardinality(p_leagues), 0) > 500 THEN
        RETURN NULL;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH scope AS MATERIALIZED (
            SELECT * FROM site.prediction_record r
            WHERE (p_from IS NULL OR r.kickoff >= p_from::timestamp AT TIME ZONE 'UTC')
              AND (p_to IS NULL OR r.kickoff < (p_to + 1)::timestamp AT TIME ZONE 'UTC')
              AND (p_team IS NULL OR r.home_id = p_team OR r.away_id = p_team)),
        list AS MATERIALIZED (SELECT * FROM scope s WHERE p_leagues IS NULL OR s.league_id = ANY (p_leagues)),
        shown AS (SELECT * FROM list l ORDER BY l.kickoff DESC, l.fixture_id DESC
                  LIMIT least(greatest(coalesce(p_limit, 100), 0), 500) OFFSET greatest(coalesce(p_offset, 0), 0))
        SELECT pg_catalog.json_build_object(
            'any', EXISTS (SELECT 1 FROM site.prediction_record),
            'since', (SELECT min(r.kickoff) FROM site.prediction_record r),      -- where the month menu starts
            'total', (SELECT count(*) FROM list),
            'right', (SELECT count(*) FILTER (WHERE l.right_call) FROM list l),
            'log_loss', (SELECT pg_catalog.round(avg(l.log_loss)::numeric, 4) FROM list l),
            'first', (SELECT min(l.kickoff) FROM list l),
            'last', (SELECT max(l.kickoff) FROM list l),
            -- matches per competition in the range and for the club, before the competition filter
            'comps', (SELECT coalesce(pg_catalog.json_object_agg(x.league_id, x.n), '{}'::json)
                      FROM (SELECT s.league_id, count(*) AS n FROM scope s GROUP BY s.league_id) x),
            -- [fixture, kickoff, competition, home, away, p_home, p_draw, p_away, likely, home_xg,
            --  away_xg, home goals, away goals, outcome, right, log loss, stored at, version, hash]
            'rows', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(s.fixture_id, s.kickoff, s.league_id, s.home_id, s.away_id,
                                                                                    s.p_home, s.p_draw, s.p_away, s.likely, s.home_xg, s.away_xg,
                                                                                    s.hg, s.ag, s.outcome, s.right_call, s.log_loss,
                                                                                    s.captured_at, s.version, s.hash)
                                                         ORDER BY s.kickoff DESC, s.fixture_id DESC), '[]'::json) FROM shown s),
            -- names for the clubs above, and no others
            'teams', (SELECT coalesce(pg_catalog.json_object_agg(t.team_id, t.name), '{}'::json) FROM public.teams t
                      WHERE t.team_id IN (SELECT s.home_id FROM shown s UNION SELECT s.away_id FROM shown s UNION SELECT p_team)))
    );
END; $$;

CREATE OR REPLACE FUNCTION public.site_lineup_history(p_days integer DEFAULT NULL, p_leagues integer[] DEFAULT NULL,
                                                      p_limit integer DEFAULT 50) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    -- T-098: lists past any real page's size are answered with nothing
    IF coalesce(pg_catalog.cardinality(p_leagues), 0) > 500 THEN
        RETURN NULL;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        WITH since AS (-- the first match date in the range: a match counts from noon on its day
                       SELECT ((pg_catalog.now() AT TIME ZONE 'UTC') - pg_catalog.make_interval(days => p_days) + interval '12 hours'
                               - interval '1 microsecond')::date AS day),
        -- The range's line-ups added up per competition and club, and per competition and match
        -- date: read ready-counted for the whole history, counted from the rows for a range (a
        -- year is under 10,000 of them). Everything below is summed from these, so the whole
        -- history costs no more than a week. pos: a group's first line-up, as an array that sorts
        -- oldest first.
        teams AS (SELECT a.league_id, a.team_id, a.n, a.correct, a.perfect, a.roles_right, a.roles_known, a.counts, a.lines, a.pos
                  FROM site.lineup_history_teams a WHERE p_days IS NULL
                  UNION ALL
                  SELECT h.league_id, h.team_id, count(*)::int, sum(h.correct)::int, (count(*) FILTER (WHERE h.correct = 11))::int,
                         sum(h.roles_right)::int, sum(h.roles_known)::int,
                         ARRAY[count(*) FILTER (WHERE h.correct = 0), count(*) FILTER (WHERE h.correct = 1), count(*) FILTER (WHERE h.correct = 2),
                               count(*) FILTER (WHERE h.correct = 3), count(*) FILTER (WHERE h.correct = 4), count(*) FILTER (WHERE h.correct = 5),
                               count(*) FILTER (WHERE h.correct = 6), count(*) FILTER (WHERE h.correct = 7), count(*) FILTER (WHERE h.correct = 8),
                               count(*) FILTER (WHERE h.correct = 9), count(*) FILTER (WHERE h.correct = 10), count(*) FILTER (WHERE h.correct = 11)]::int[],
                         ARRAY[sum(h.lines[1]), sum(h.lines[2]), sum(h.lines[3]), sum(h.lines[4]), sum(h.lines[5]), sum(h.lines[6]), sum(h.lines[7]), sum(h.lines[8])]::int[],
                         min(ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id])
                  FROM site.lineup_history h, since WHERE p_days IS NOT NULL AND h.day >= since.day GROUP BY h.league_id, h.team_id),
        days AS (SELECT a.league_id, a.day, a.n, a.correct, a.perfect, a.matches FROM site.lineup_history_days a WHERE p_days IS NULL
                 UNION ALL
                 SELECT h.league_id, h.day, count(*)::int, sum(h.correct)::int, (count(*) FILTER (WHERE h.correct = 11))::int, (count(DISTINCT h.fixture_id))::int
                 FROM site.lineup_history h, since WHERE p_days IS NOT NULL AND h.day >= since.day GROUP BY h.league_id, h.day),
        -- ... and for the chosen competitions (teams itself is the range before the menu, for the menu's counts)
        lt AS (SELECT * FROM teams WHERE p_leagues IS NULL OR teams.league_id = ANY (p_leagues)),
        ld AS (SELECT * FROM days WHERE p_leagues IS NULL OR days.league_id = ANY (p_leagues)),
        t AS (SELECT a.n, a.correct, a.perfect, a.roles_right, a.roles_known, b.matches, b.first, b.last
              FROM (SELECT coalesce(sum(n), 0) AS n, coalesce(sum(correct), 0) AS correct, coalesce(sum(perfect), 0) AS perfect,
                           coalesce(sum(roles_right), 0) AS roles_right, coalesce(sum(roles_known), 0) AS roles_known FROM lt) a,
                   (SELECT coalesce(sum(matches), 0) AS matches, min(day) AS first, max(day) AS last FROM ld) b),
        -- average per day; per week past four weeks, per month past six months
        step AS (SELECT CASE WHEN t.last - t.first > 183 THEN 'month' WHEN t.last - t.first > 28 THEN 'week' ELSE 'day' END AS unit FROM t),
        -- the line-ups listed, newest first
        shown AS (SELECT h.* FROM site.lineup_history h, since
                  WHERE (p_days IS NULL OR h.day >= since.day) AND (p_leagues IS NULL OR h.league_id = ANY (p_leagues))
                  ORDER BY h.kickoff DESC, h.fixture_id DESC, h.team_id DESC
                  LIMIT least(greatest(coalesce(p_limit, 50), 1), 1000)),
        -- the players it got wrong, by competition: ready-counted for the whole history, from the rows for a range
        tally AS (SELECT o.kind, o.player, o.n, o.pos FROM site.lineup_history_often o
                  WHERE p_days IS NULL AND (p_leagues IS NULL OR o.league_id = ANY (p_leagues))
                  UNION ALL
                  SELECT u.kind, u.player, 1, ARRAY[pg_catalog.date_part('epoch', h.kickoff)::bigint, h.fixture_id, h.team_id]
                  FROM site.lineup_history h, since,
                       LATERAL (SELECT 'missed' AS kind, pg_catalog.unnest(h.missed) AS player
                                UNION ALL SELECT 'wrong', pg_catalog.unnest(h.wrong)) u
                  WHERE p_days IS NOT NULL AND h.day >= since.day AND (p_leagues IS NULL OR h.league_id = ANY (p_leagues))),
        -- the ones it got wrong most often (twice or more), each with the club of his first row: the top
        -- 15 by times, with everyone level with the 15th (the page puts those in name order and cuts)
        often AS (SELECT x.kind, x.player, x.n, x.team_id FROM (
                      SELECT g.kind, g.player, g.n, g.team_id, pg_catalog.rank() OVER (PARTITION BY g.kind ORDER BY g.n DESC) AS place
                      FROM (SELECT kind, player, sum(n) AS n, (min(pos))[3]::int AS team_id
                            FROM tally GROUP BY kind, player HAVING sum(n) >= 2) g) x
                  WHERE x.place <= 15),
        club AS (SELECT team_id, sum(n) AS n, sum(correct) AS correct, sum(perfect) AS perfect, min(pos) AS pos FROM lt GROUP BY team_id)
        SELECT pg_catalog.json_build_object(
            'available', true,
            'any', EXISTS (SELECT 1 FROM site.lineup_history),
            'leagues', (SELECT coalesce(pg_catalog.json_agg(x.league_id ORDER BY x.league_id), '[]'::json) FROM (SELECT league_id FROM site.lineup_history_teams GROUP BY league_id) x),
            'scope', (SELECT coalesce(pg_catalog.json_object_agg(x.league_id, x.n), '{}'::json)
                      FROM (SELECT league_id, sum(n) AS n FROM teams GROUP BY league_id) x),
            'total', t.n, 'correct', t.correct, 'perfect', t.perfect, 'roles_right', t.roles_right, 'roles_known', t.roles_known,
            'matches', t.matches, 'first', t.first, 'last', t.last,
            'counts', (SELECT coalesce(pg_catalog.json_object_agg(x.k, x.n), '{}'::json)
                       FROM (SELECT u.i - 1 AS k, sum(u.v) AS n FROM lt, pg_catalog.unnest(lt.counts) WITH ORDINALITY u(v, i)
                             GROUP BY u.i HAVING sum(u.v) > 0) x),
            'step', step.unit,
            'trend', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.k, x.n, x.correct, x.perfect) ORDER BY x.k DESC), '[]'::json)
                      FROM (SELECT pg_catalog.date_trunc(step.unit, l.day::timestamp)::date AS k, sum(l.n) AS n, sum(l.correct) AS correct,
                                   sum(l.perfect) AS perfect
                            FROM ld l GROUP BY 1) x),
            'lines', (SELECT coalesce(pg_catalog.json_agg(x.s ORDER BY x.i), '[null,null,null,null,null,null,null,null]'::json)
                      FROM (SELECT u.i, sum(u.v) AS s FROM lt, pg_catalog.unnest(lt.lines) WITH ORDINALITY u(v, i) GROUP BY u.i) x),
            'comps', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(x.league_id, x.n, x.correct, x.perfect, x.roles_right, x.roles_known) ORDER BY x.pos), '[]'::json)
                      FROM (SELECT league_id, sum(n) AS n, sum(correct) AS correct, sum(perfect) AS perfect,
                                   sum(roles_right) AS roles_right, sum(roles_known) AS roles_known, min(pos) AS pos FROM lt GROUP BY league_id) x),
            'clubs', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(c.team_id, c.n, c.correct, c.perfect) ORDER BY c.pos), '[]'::json) FROM club c),
            'missed', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                       FROM often o WHERE o.kind = 'missed'),
            'wrong', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(o.player, o.team_id, o.n) ORDER BY o.n DESC, o.player), '[]'::json)
                      FROM often o WHERE o.kind = 'wrong'),
            'missed_total', (SELECT coalesce(sum(n), 0) FROM tally WHERE kind = 'missed'),
            -- the line-ups on screen, newest first: [date, team, opponent, home, competition, right, missed]
            'rows', (SELECT coalesce(pg_catalog.json_agg(pg_catalog.json_build_array(s.day, s.team_id, s.opponent_id, s.home::int, s.league_id, s.correct,
                                                                                    pg_catalog.to_json(s.missed))
                                                         ORDER BY s.kickoff DESC, s.fixture_id DESC, s.team_id DESC), '[]'::json) FROM shown s),
            -- names for the ids above, and no others
            'teams', (SELECT coalesce(pg_catalog.json_object_agg(tm.team_id, tm.name), '{}'::json) FROM public.teams tm
                      WHERE tm.team_id IN (SELECT team_id FROM club UNION SELECT opponent_id FROM shown UNION SELECT team_id FROM often)),
            'players', (SELECT coalesce(pg_catalog.json_object_agg(pp.player_id, pp.name), '{}'::json) FROM public.players pp
                        WHERE pp.player_id IN (SELECT player FROM often UNION SELECT pg_catalog.unnest(missed) FROM shown)))
        FROM t, step
    );
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Beat the Model line-ups (T-117, owner's decisions 2026-11-30): signed-in accounts predict the
-- starting XI of as many of a Premier League round's teams as they like, 11 players each, from the
-- club's squad. Picks can be changed until they close, 90 minutes before kick-off (before the clubs
-- name their teams). The model plays too, with its predicted XI, which every player sees once picks
-- close (subscribers see it all week on the club pages, as before). Each XI scores 1 point per
-- correct starter; the table ranks players by starters beaten the model by: the sum, over their XIs,
-- of their correct starters minus the model's for the same team. Display names are Beat the Model's
-- (btm_players): one name for both games.
--
--   btm_xi_picks    one row per player, match and team: the 11 player ids. Never marked: a pick's
--                   points are worked out when read, from the frozen XIs below.
--   btm_xi_model    per match and team, frozen by btm_xi_score() at the first run after picks close:
--                   the model's XI (its last prospective capture before the close, else the current
--                   predicted XI; fewer than 11 when the model named fewer, and scored as it stands), then, once the match is finished, the XI that started and the
--                   model's points. scored marks it added to the totals.
--   btm_xi_rounds   each player's starters beaten the model by, correct starters, the model's
--                   correct starters on the same XIs, and XIs played, in a round.
--   btm_xi_seasons  the same for the season. Both are added to as XIs are scored, never rebuilt.
--
--   btm_xi_round(p_round)   a round's matches, each side with the caller's XI, the model's XI once
--                           picks have closed, and the XI that started once the match is finished.
--   btm_xi_squad(p_team)    a club's current squad (team_squads), each player with his position
--                           group, by group then name. Public: the club pages show squads already,
--                           and nothing in it is paid (no ranks, no model order). The site keeps one
--                           copy per club.
--   btm_xi_pick(p_fixture, p_team, p_players)   saves or replaces the caller's XI before the close.
--   btm_xi_table(p_round)   the top 50 of the season (p_round null) or of a round, and the caller's
--                           own row, by starters beaten the model by, then correct starters.
--   btm_xi_score()          for the jobs only (every match-day run, after btm_score): freezes the
--                           model's XI of each team whose picks have closed, then scores each frozen
--                           team whose match is finished and whose starting XI is known: one update
--                           of that team's row and one addition per player who picked it. With
--                           nothing to do it is three small reads. A rerun adds nothing twice.
--
-- The XI that started is the latest official line-up captured (official_lineup_snapshots, its
-- starters), else the match's player rows (fixture_players.started). A team needs 11 to be scored.
-- Size: about 200 bytes a pick; a player who picks every XI makes 760 a season (about 150 KB).
-- Leaving the site removes a player's rows (ON DELETE CASCADE). Nothing here is reachable by the
-- public key except btm_xi_squad, and an anonymous sign-in counts as signed out. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_xi_picks (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    players integer[] NOT NULL CHECK (pg_catalog.cardinality(players) = 11),
    picked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, fixture_id, team_id)
);
CREATE INDEX IF NOT EXISTS btm_xi_picks_team_idx ON public.btm_xi_picks (fixture_id, team_id);

CREATE TABLE IF NOT EXISTS public.btm_xi_model (
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    season smallint NOT NULL,
    round smallint NOT NULL,
    players integer[] NOT NULL,
    taken_at timestamptz NOT NULL DEFAULT now(),
    started integer[],
    points smallint,
    scored boolean NOT NULL DEFAULT false,
    PRIMARY KEY (fixture_id, team_id)
);
CREATE INDEX IF NOT EXISTS btm_xi_model_unscored_idx ON public.btm_xi_model (fixture_id) WHERE NOT scored;
CREATE INDEX IF NOT EXISTS btm_xi_model_round_idx ON public.btm_xi_model (season, round);

CREATE TABLE IF NOT EXISTS public.btm_xi_rounds (
    season smallint NOT NULL,
    round smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    margin integer NOT NULL DEFAULT 0,
    correct integer NOT NULL DEFAULT 0,
    model integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, round, user_id)
);

CREATE TABLE IF NOT EXISTS public.btm_xi_seasons (
    season smallint NOT NULL,
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    margin integer NOT NULL DEFAULT 0,
    correct integer NOT NULL DEFAULT 0,
    model integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    PRIMARY KEY (season, user_id)
);

ALTER TABLE public.btm_xi_picks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_model ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_xi_seasons ENABLE ROW LEVEL SECURITY;

-- When picks for a match close: 90 minutes before kick-off
CREATE OR REPLACE FUNCTION public.btm_xi_close(p_kickoff timestamptz) RETURNS timestamptz
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_kickoff - interval '90 minutes';
$$;

-- How many of a pick's players are in an XI
CREATE OR REPLACE FUNCTION public.btm_xi_hits(p_pick integer[], p_xi integer[]) RETURNS smallint
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT CASE WHEN p_pick IS NULL OR p_xi IS NULL THEN NULL
                ELSE (SELECT pg_catalog.count(DISTINCT x)::smallint FROM pg_catalog.unnest(p_pick) x WHERE x = ANY (p_xi)) END;
$$;

-- The XI that started a match for a team: its latest official line-up's starters, else the match's
-- player rows, whichever first has 11. Null when neither does.
CREATE OR REPLACE FUNCTION public.btm_xi_started(p_fixture integer, p_team integer) RETURNS integer[]
LANGUAGE sql STABLE SET search_path = '' AS $$
    -- (each source counts only with 11: a short official list falls back to the player rows)
    SELECT coalesce(
        (SELECT CASE WHEN pg_catalog.cardinality(o.ids) = 11 THEN o.ids END FROM (
            SELECT pg_catalog.array_agg((e.v->>'player')::integer ORDER BY (e.v->>'player')::integer) AS ids
            FROM (SELECT l.players FROM public.official_lineup_snapshots l
                  WHERE l.fixture_id = p_fixture AND l.team_id = p_team
                  ORDER BY l.captured_at DESC, l.snapshot_id DESC LIMIT 1) l,
                 pg_catalog.jsonb_array_elements(l.players) e(v)
            WHERE (e.v->>'starter')::boolean) o),
        (SELECT CASE WHEN pg_catalog.cardinality(f.ids) = 11 THEN f.ids END FROM (
            SELECT pg_catalog.array_agg(fp.player_id ORDER BY fp.player_id) AS ids FROM public.fixture_players fp
            WHERE fp.fixture_id = p_fixture AND fp.team_id = p_team AND fp.started) f));
$$;

-- The model's XI for a team as picks close: its last prospective capture before the close, else
-- the current predicted XI
CREATE OR REPLACE FUNCTION public.btm_xi_model_now(p_fixture integer, p_team integer, p_close timestamptz) RETURNS integer[]
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce(
        (SELECT pg_catalog.array_agg((e.v->>'player')::integer ORDER BY (e.v->>'player')::integer)
         FROM (SELECT s.players FROM public.lineup_prediction_snapshots s
               WHERE s.fixture_id = p_fixture AND s.team_id = p_team AND s.source = 'prospective'
                 AND s.captured_at < p_close
               ORDER BY s.captured_at DESC, s.snapshot_id DESC LIMIT 1) l,
              pg_catalog.jsonb_array_elements(l.players) e(v)
         WHERE (e.v->>'predicted_starter')::boolean),
        (SELECT pg_catalog.array_agg(pl.player_id ORDER BY pl.player_id) FROM public.predicted_lineups pl
         WHERE pl.fixture_id = p_fixture AND pl.team_id = p_team));
$$;

-- Player ids as [[id, name], ...] in the order given
CREATE OR REPLACE FUNCTION public.btm_xi_named(p_ids integer[]) RETURNS jsonb
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT CASE WHEN p_ids IS NULL THEN NULL ELSE coalesce(
        (SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(i.id, coalesce(p.name, '')) ORDER BY i.n)
         FROM pg_catalog.unnest(p_ids) WITH ORDINALITY i(id, n) LEFT JOIN public.players p ON p.player_id = i.id),
        '[]'::jsonb) END;
$$;

CREATE OR REPLACE FUNCTION public.btm_xi_round(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_round IS NULL THEN
        -- as btm_round: the round holding the earliest unfinished match, among rounds of 5 or more
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'close', public.btm_xi_close(m.kickoff),
                'home', m.home_id, 'away', m.away_id, 'status', m.status,
                'sides', (SELECT pg_catalog.jsonb_object_agg(t.team_id::text, pg_catalog.jsonb_build_object(
                    'pick', public.btm_xi_named(k.players),
                    -- the model's XI only once picks have closed: frozen if the jobs have, else as it stands
                    'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()
                                  THEN public.btm_xi_named(coalesce(b.players,
                                       public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)))) END,
                    'started', b.started,
                    'mine', public.btm_xi_hits(k.players, b.started),
                    'model_points', b.points))
                    FROM (VALUES (m.home_id), (m.away_id)) t(team_id)
                    LEFT JOIN public.btm_xi_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id AND k.team_id = t.team_id
                    LEFT JOIN public.btm_xi_model b ON b.fixture_id = m.fixture_id AND b.team_id = t.team_id))
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_squad(p_team integer) RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    -- [[id, name, group], ...]: group G, D, M or F from the player's latest season's position
    SELECT coalesce(pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(q.player_id, q.name, q.grp)
                                         ORDER BY pg_catalog.strpos('GDMF', q.grp), q.name), '[]'::jsonb)
    FROM (SELECT s.player_id, p.name,
                 coalesce((SELECT CASE pg_catalog.left(ps.position, 1) WHEN 'G' THEN 'G' WHEN 'D' THEN 'D'
                                                                       WHEN 'A' THEN 'F' WHEN 'F' THEN 'F' ELSE 'M' END
                           FROM public.player_seasons ps WHERE ps.player_id = s.player_id AND ps.position IS NOT NULL
                           ORDER BY ps.season DESC, (ps.team_id = p_team) DESC, ps.minutes DESC NULLS LAST LIMIT 1), 'M') AS grp
          FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
          WHERE s.team_id = p_team) q;
$$;

CREATE OR REPLACE FUNCTION public.btm_xi_pick(p_fixture integer, p_team integer, p_players integer[]) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
    v_ids integer[];
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id = 39;
    IF NOT FOUND OR p_team IS NULL OR p_team NOT IN (m.home_id, m.away_id) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a team in the game');
    END IF;
    -- closed at the close, and for good once the model's XI has been frozen and shown (a match moved
    -- after its close doesn't reopen)
    IF public.btm_xi_close(m.kickoff) <= pg_catalog.now()
       OR EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = p_fixture AND b.team_id = p_team) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks for this match have closed');
    END IF;
    -- (a match with no round number is never scored, so it isn't offered)
    IF pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    SELECT pg_catalog.array_agg(DISTINCT x ORDER BY x) INTO v_ids FROM pg_catalog.unnest(p_players) x WHERE x IS NOT NULL;
    IF pg_catalog.cardinality(v_ids) IS DISTINCT FROM 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick 11 different players');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.team_squads s WHERE s.team_id = p_team AND s.player_id = ANY (v_ids)) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick players from the club''s squad');
    END IF;
    INSERT INTO public.btm_xi_picks AS k (user_id, fixture_id, team_id, players) VALUES (v_me, p_fixture, p_team, v_ids)
    ON CONFLICT (user_id, fixture_id, team_id) DO UPDATE SET players = EXCLUDED.players, picked_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', public.btm_xi_named(v_ids));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_table(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH entries AS (
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.margin DESC, r.correct DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, beaten the model by, correct starters, the model's, XIs, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin,
                                                                                       n.correct, n.model, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin, n.correct, n.model, n.played, true)
                   FROM named n WHERE n.user_id = v_me)));
END; $$;

-- For the jobs (every match-day run, after btm_score). Returns how many XIs it added to the totals.
CREATE OR REPLACE FUNCTION public.btm_xi_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    added integer := 0;
BEGIN
    -- 1. Freeze the model's XI of each Premier League team whose picks have closed
    INSERT INTO public.btm_xi_model (fixture_id, team_id, season, round, players)
    SELECT x.fixture_id, x.team_id, x.season, x.round, x.players FROM (
        SELECT m.fixture_id, t.team_id, public.btm_season_of(m.kickoff) AS season,
               pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round,
               public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)) AS players
        FROM site.matches m CROSS JOIN LATERAL (VALUES (m.home_id), (m.away_id)) t(team_id)
        WHERE m.league_id = 39 AND public.btm_xi_close(m.kickoff) <= pg_catalog.now()
          AND m.kickoff > pg_catalog.now() - interval '30 days'
          AND (m.status IS NULL OR m.status NOT IN ('PST', 'TBD', 'CANC', 'ABD', 'AWD', 'WO'))
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = m.fixture_id AND b.team_id = t.team_id)) x
    WHERE x.players IS NOT NULL
    ON CONFLICT (fixture_id, team_id) DO NOTHING;

    -- 2. Record the XI that started each frozen team of a finished match and the model's points,
    -- and add each pick of those teams to its player's round and season: one statement, so a team
    -- is marked and its picks added together, and a rerun finds nothing new
    WITH ready AS (
        SELECT b.fixture_id, b.team_id, public.btm_xi_started(b.fixture_id, b.team_id) AS ids
        FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE NOT b.scored AND m.status IN ('FT', 'AET', 'PEN')),
    marked AS (
        UPDATE public.btm_xi_model b
        SET started = r.ids, points = public.btm_xi_hits(b.players, r.ids), scored = true
        FROM ready r
        WHERE b.fixture_id = r.fixture_id AND b.team_id = r.team_id AND NOT b.scored AND r.ids IS NOT NULL
        RETURNING b.fixture_id, b.team_id, b.season, b.round, b.started, b.points),
    picks AS (
        SELECT k.user_id, f.season, f.round, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played
        FROM picks p GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, round, user_id, margin, correct, model, played)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_xi_seasons AS t (season, user_id, margin, correct, model, played)
        SELECT r.season, r.user_id, pg_catalog.sum(r.margin), pg_catalog.sum(r.correct), pg_catalog.sum(r.model),
               pg_catalog.sum(r.played)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO added FROM marked;
    RETURN added;
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the functions players
-- use (btm_xi_score is for the jobs, which connect as the database owner); the squad list is public
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_xi_picks, public.btm_xi_model, public.btm_xi_rounds, public.btm_xi_seasons FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_xi_score() FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_xi_close(timestamptz), public.btm_xi_hits(integer[], integer[]), public.btm_xi_started(integer, integer), public.btm_xi_model_now(integer, integer, timestamptz), public.btm_xi_named(integer[]) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_xi_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_close(timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_hits(integer[], integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_started(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_model_now(integer, integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_named(integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_squad(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_pick(integer, integer, integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_table(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[]),
                               public.btm_xi_table(integer) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_xi_squad(integer) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[]),
                                  public.btm_xi_table(integer), public.btm_xi_squad(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- The round email (T-116, owner's decision 2026-11-30): an email before each Premier League round to
-- the accounts that asked for it: the round is open in Beat the Model, how they did in the last one
-- against the model, and where they are in the table. Opt-in only (UK email law): an unticked box
-- when creating an account (kept in the account's sign-up details until first read here), a question
-- on Beat the Model and the Account page until answered, and a switch on the Account page. Every
-- email has a one-click unsubscribe link with the account's own token.
--
--   email_prefs   one row per account that has answered: weekly (true: send it), when it answered,
--                 and the unsubscribe token (random, never shown on a page).
--   email_sends   one row per account and round emailed: the job sends each account one email a
--                 round, at most a fixed number a day (Resend's free plan, shared with the site's
--                 other emails), and carries on the next morning.
--
--   email_prefs_get()           {asked, weekly} for the caller. An account that ticked the box
--                               when signing up is recorded here on first read.
--   email_prefs_set(p_weekly)   the caller's answer or switch.
--   email_unsubscribe(p_token)  turns the email off for the account holding the token; answers ok
--                               whatever the token, so it tells nobody whether one exists. Callable
--                               signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/round_email.py, in the daily report's workflow) reads these tables
-- and auth.users as the database owner. Size: about 100 bytes an account, 40 bytes a send. Leaving
-- the site removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_prefs (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    weekly boolean NOT NULL DEFAULT false,
    answered_at timestamptz NOT NULL DEFAULT now(),
    token uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);
CREATE INDEX IF NOT EXISTS email_prefs_weekly_idx ON public.email_prefs (user_id) WHERE weekly;

CREATE TABLE IF NOT EXISTS public.email_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    season smallint NOT NULL,
    round smallint NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, season, round)
);
CREATE INDEX IF NOT EXISTS email_sends_day_idx ON public.email_sends (sent_at);

ALTER TABLE public.email_prefs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_prefs_get() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_weekly boolean;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    SELECT e.weekly INTO v_weekly FROM public.email_prefs e WHERE e.user_id = v_me;
    IF NOT FOUND THEN
        -- the box ticked when creating the account, kept in its sign-up details
        -- (answered when the account was created, which is when the box was ticked)
        IF (SELECT (u.raw_user_meta_data->>'weekly_email') = 'true' FROM auth.users u WHERE u.id = v_me) THEN
            INSERT INTO public.email_prefs (user_id, weekly, answered_at)
            SELECT v_me, true, u.created_at FROM auth.users u WHERE u.id = v_me
            ON CONFLICT (user_id) DO NOTHING;
            RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', true);
        END IF;
        RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', false, 'weekly', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', v_weekly);
END; $$;

CREATE OR REPLACE FUNCTION public.email_prefs_set(p_weekly boolean) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    IF p_weekly IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Say yes or no');
    END IF;
    INSERT INTO public.email_prefs AS e (user_id, weekly) VALUES (v_me, p_weekly)
    ON CONFLICT (user_id) DO UPDATE SET weekly = EXCLUDED.weekly, answered_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'weekly', p_weekly);
END; $$;

CREATE OR REPLACE FUNCTION public.email_unsubscribe(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_prefs e SET weekly = false, answered_at = pg_catalog.now()
        WHERE e.token = p_token AND e.weekly;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the three functions
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_prefs, public.email_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_prefs_get() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_prefs_set(boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_unsubscribe(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.email_prefs_get(), public.email_prefs_set(boolean) FROM anon;
        GRANT EXECUTE ON FUNCTION public.email_unsubscribe(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_prefs_get(), public.email_prefs_set(boolean),
                                  public.email_unsubscribe(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Beat the Model's one leaderboard (owner's decisions 2026-11-30): the most accurate guesser, not the
-- one who guesses most. It replaces the separate scores and line-ups tables on the page.
--
-- Shown for the season or a round, for each player and for the model on the same picks:
-- correct starters out of 11 a XI, exact scores and right results out of the matches picked. The
-- ranking is a rating out of 100:
--   - three accuracies: starters (correct / 11 a XI), results (right results / picks), exact scores
--     (exact / picks), each pulled toward everyone's average while there are few picks: as if the
--     player also had 3 average XIs (33 starters) and 10 average score picks. One lucky guess can't
--     top the table; more accurate picks bring a player's own accuracy through. A part never played
--     counts as average.
--   - the rating is their mean x 100, times a variety bonus: +1% for each different team a player
--     has picked an XI for, after the first, up to +10%.
--   - quantity alone never adds: more picks only make the accuracy more the player's own.
-- Ties are split by correct starters, then right results.
--
-- For the totals this adds: btm_rounds and btm_seasons get the model's exact scores and right
-- results on the matches each player picked (model_exact, model_results); btm_xi_rounds and
-- btm_xi_seasons get the teams each player picked an XI for (teams). Both are filled in for what is
-- already scored (worked out again from the picks, so running this twice gives the same), and
-- btm_score() and btm_xi_score() now add them as they score.
--
--   btm_board_rows(p_season, p_round)  every player's figures and rating (no names): for the board
--                                     and the round email (thecornerfc/pipeline/round_email.py).
--                                     Not callable by any API role.
--   btm_board(p_round)                the board for a signed-in player: the top 50 with a display
--                                     name, the caller's own row, and the model's row. p_round null:
--                                     the season.
-- Size: two integers and a short array a row of the totals. Reads: the season's totals (one row a
-- player) and the model's frozen rows, each time a player opens the board. Also in db/schema.sql.
BEGIN;

ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS model_exact integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS model_results integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_seasons ADD COLUMN IF NOT EXISTS model_exact integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_seasons ADD COLUMN IF NOT EXISTS model_results integer NOT NULL DEFAULT 0;
ALTER TABLE public.btm_xi_rounds ADD COLUMN IF NOT EXISTS teams integer[] NOT NULL DEFAULT '{}';
ALTER TABLE public.btm_xi_seasons ADD COLUMN IF NOT EXISTS teams integer[] NOT NULL DEFAULT '{}';

-- Fill in what is already scored, worked out from the picks (the same however often it runs)
UPDATE public.btm_rounds t SET model_exact = x.e, model_results = x.r
FROM (SELECT k.user_id, b.season, b.round, pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS e,
             pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS r
      FROM public.btm_picks k JOIN public.btm_model b ON b.fixture_id = k.fixture_id
      WHERE k.points IS NOT NULL AND b.points IS NOT NULL GROUP BY 1, 2, 3) x
WHERE t.user_id = x.user_id AND t.season = x.season AND t.round = x.round;
UPDATE public.btm_seasons t SET model_exact = x.e, model_results = x.r
FROM (SELECT r.user_id, r.season, pg_catalog.sum(r.model_exact)::integer AS e, pg_catalog.sum(r.model_results)::integer AS r
      FROM public.btm_rounds r GROUP BY 1, 2) x
WHERE t.user_id = x.user_id AND t.season = x.season;
UPDATE public.btm_xi_rounds t SET teams = x.teams
FROM (SELECT k.user_id, b.season, b.round, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
      FROM public.btm_xi_picks k JOIN public.btm_xi_model b ON b.fixture_id = k.fixture_id AND b.team_id = k.team_id
      WHERE b.scored GROUP BY 1, 2, 3) x
WHERE t.user_id = x.user_id AND t.season = x.season AND t.round = x.round;
UPDATE public.btm_xi_seasons t SET teams = x.teams
FROM (SELECT k.user_id, b.season, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
      FROM public.btm_xi_picks k JOIN public.btm_xi_model b ON b.fixture_id = k.fixture_id AND b.team_id = k.team_id
      WHERE b.scored GROUP BY 1, 2) x
WHERE t.user_id = x.user_id AND t.season = x.season;

-- Two sets of team ids as one, each once, in order
CREATE OR REPLACE FUNCTION public.btm_team_union(p_a integer[], p_b integer[]) RETURNS integer[]
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT coalesce(pg_catalog.array_agg(DISTINCT x ORDER BY x), '{}'::integer[])
    FROM pg_catalog.unnest(coalesce(p_a, '{}'::integer[]) || coalesce(p_b, '{}'::integer[])) x;
$$;

-- The score game's scoring (as in 20261123_beat_the_model.sql), now also adding the model's exact
-- scores and right results on the matches each player picked
CREATE OR REPLACE FUNCTION public.btm_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    marked integer := 0;
BEGIN
    -- 1. Freeze the model's score of each Premier League match that has kicked off
    INSERT INTO public.btm_model (fixture_id, season, round, home, away)
    SELECT m.fixture_id, public.btm_season_of(m.kickoff),
           pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint,
           pg_catalog.split_part(m.data->>16, '-', 1)::smallint,
           pg_catalog.split_part(m.data->>16, '-', 2)::smallint
    FROM site.matches m
    WHERE m.league_id = 39 AND m.kickoff <= pg_catalog.now() AND m.kickoff > pg_catalog.now() - interval '30 days'
      AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
      AND (m.data->>16) ~ '^\d+-\d+$'
    ON CONFLICT (fixture_id) DO NOTHING;

    -- 2. Mark the model's points for finished matches
    UPDATE public.btm_model b
    SET points = public.btm_points(b.home, b.away, (m.data->>7)::integer, (m.data->>8)::integer)
    FROM site.matches m
    WHERE b.points IS NULL AND m.fixture_id = b.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
      AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL;

    -- 3. Mark the players' picks for finished matches and add them, and the model's on the same
    -- matches, to the round and season
    WITH scored AS (
        UPDATE public.btm_picks k
        SET points = public.btm_points(k.home, k.away, (m.data->>7)::integer, (m.data->>8)::integer)
        FROM site.matches m
        WHERE k.points IS NULL AND m.fixture_id = k.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
          AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
        RETURNING k.user_id, k.fixture_id, k.points, public.btm_season_of(m.kickoff) AS season,
                  pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round),
    by_round AS (
        SELECT s.season, s.round, s.user_id, pg_catalog.sum(s.points)::integer AS points,
               pg_catalog.count(*) FILTER (WHERE s.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE s.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS model_results
        FROM scored s LEFT JOIN public.btm_model b ON b.fixture_id = s.fixture_id
        GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_rounds AS t (season, round, user_id, points, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_seasons AS t (season, user_id, points, exact, results, played, model_exact, model_results)
        SELECT r.season, r.user_id, pg_catalog.sum(r.points), pg_catalog.sum(r.exact), pg_catalog.sum(r.results),
               pg_catalog.sum(r.played), pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO marked FROM scored;
    RETURN marked;
END; $$;

-- The line-ups' scoring (as in 20261130_btm_lineups.sql), now also adding the teams picked
CREATE OR REPLACE FUNCTION public.btm_xi_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    added integer := 0;
BEGIN
    -- 1. Freeze the model's XI of each Premier League team whose picks have closed
    INSERT INTO public.btm_xi_model (fixture_id, team_id, season, round, players)
    SELECT x.fixture_id, x.team_id, x.season, x.round, x.players FROM (
        SELECT m.fixture_id, t.team_id, public.btm_season_of(m.kickoff) AS season,
               pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round,
               public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)) AS players
        FROM site.matches m CROSS JOIN LATERAL (VALUES (m.home_id), (m.away_id)) t(team_id)
        WHERE m.league_id = 39 AND public.btm_xi_close(m.kickoff) <= pg_catalog.now()
          AND m.kickoff > pg_catalog.now() - interval '30 days'
          AND (m.status IS NULL OR m.status NOT IN ('PST', 'TBD', 'CANC', 'ABD', 'AWD', 'WO'))
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = m.fixture_id AND b.team_id = t.team_id)) x
    WHERE x.players IS NOT NULL
    ON CONFLICT (fixture_id, team_id) DO NOTHING;

    -- 2. Score each frozen team of a finished match and add its picks to the round and season:
    -- one statement, so a rerun finds nothing new
    WITH ready AS (
        SELECT b.fixture_id, b.team_id, public.btm_xi_started(b.fixture_id, b.team_id) AS ids
        FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE NOT b.scored AND m.status IN ('FT', 'AET', 'PEN')),
    marked AS (
        UPDATE public.btm_xi_model b
        SET started = r.ids, points = public.btm_xi_hits(b.players, r.ids), scored = true
        FROM ready r
        WHERE b.fixture_id = r.fixture_id AND b.team_id = r.team_id AND NOT b.scored AND r.ids IS NOT NULL
        RETURNING b.fixture_id, b.team_id, b.season, b.round, b.started, b.points),
    picks AS (
        SELECT k.user_id, f.season, f.round, f.team_id, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.array_agg(DISTINCT p.team_id ORDER BY p.team_id) AS teams
        FROM picks p GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, round, user_id, margin, correct, model, played, teams)
        SELECT * FROM by_round
        ON CONFLICT (season, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_xi_seasons AS t (season, user_id, margin, correct, model, played, teams)
        SELECT r.season, r.user_id, pg_catalog.sum(r.margin), pg_catalog.sum(r.correct), pg_catalog.sum(r.model),
               pg_catalog.sum(r.played),
               (SELECT coalesce(pg_catalog.array_agg(DISTINCT x ORDER BY x), '{}'::integer[])
                FROM by_round b2, pg_catalog.unnest(b2.teams) x WHERE b2.season = r.season AND b2.user_id = r.user_id)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO added FROM marked;
    RETURN added;
END; $$;

-- Every player's figures and rating for a season (p_round null) or one round. The averages the
-- accuracies are pulled toward are everyone's in the same season or round (the model's starting
-- figures before anyone has played).
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    sc AS (
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    avg AS (
        SELECT coalesce((SELECT pg_catalog.sum(x.correct)::numeric / NULLIF(11 * pg_catalog.sum(x.played), 0) FROM xi x), 0.70) AS px,
               coalesce((SELECT pg_catalog.sum(s.results)::numeric / NULLIF(pg_catalog.sum(s.played), 0) FROM sc s), 0.50) AS pr,
               coalesce((SELECT pg_catalog.sum(s.exact)::numeric / NULLIF(pg_catalog.sum(s.played), 0) FROM sc s), 0.10) AS pe),
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           pg_catalog.round(100 * (
               (coalesce(x.correct, 0) + 33 * a.px) / (11 * coalesce(x.played, 0) + 33)
             + (coalesce(s.results, 0) + 10 * a.pr) / (coalesce(s.played, 0) + 10)
             + (coalesce(s.exact, 0) + 10 * a.pe) / (coalesce(s.played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(pg_catalog.cardinality(x.teams), 0) - 1, 0))), 1),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0)
    FROM who w CROSS JOIN avg a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id;
$$;

CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round) r JOIN public.btm_players p ON p.user_id = r.user_id),
        -- the model on everything it played: every scored XI and every marked match
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round))
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams]
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams)
                      FROM mxi x, msc s)));
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from btm_board for players
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer), public.btm_team_union(integer[], integer[]) FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_score(), public.btm_xi_score() FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_team_union(integer[], integer[]) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_board(integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_board(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Beat the Model's bots (owner's decision 2026-11-30): three characters on the leaderboard, each
-- marked "bot" and said what it does, so nobody takes them for people. Each plays every Premier
-- League match and every XI by a fixed rule (results and line-ups from before kick-off only), and is
-- scored exactly as a player is (btm_rating, the same formula as the leaderboard's). They sit among
-- the players in rating order but take no place: a player's place counts players only.
--
--   Coin Flip Colin    scores: 1-0, 1-1 or 0-1 at random; XIs: 11 of the club's current squad
--                      (team_squads, refreshed nightly) at random. The "random" is fixed by the match
--                      (md5 of its id). The squad list holds no result, so nothing leaks.
--   Home Banker Hal    scores: 1-0 to the home side; XIs: the team's starting XI in its previous
--                      finished match (the latest of its last five with 11 starters known).
--   Draw Merchant Dee  scores: 1-1; XIs: the 11 who have started most for the team in the year
--                      before kick-off.
--
--   btm_bots              the three: key, name, the line shown under the name.
--   btm_bot_rounds        each bot's figures in a round, as a player's (scores and XIs together).
--   btm_bot_seasons       the same for the season. Both added to as matches are scored.
--   btm_bot_done          the matches whose scores the bots have been scored for.
--   btm_bot_xi_done       the teams whose XIs the bots have been scored for.
--
--   btm_rating(...)       the leaderboard's rating, from a row's figures and the averages (now one
--                         function; btm_board_rows is rewritten to use it, with the same answers).
--   btm_board_avg(...)    the averages a season's or round's ratings are pulled toward (players only).
--   btm_bot_pick(bot, fixture)                a bot's score for a match.
--   btm_bot_xi(bot, fixture, team, kickoff)   a bot's XI for a team.
--   btm_bot_score()       for the jobs (every match-day run, after btm_xi_score): scores every
--                         match the model's score has been marked for, and every XI scored, that the
--                         bots haven't had yet. The first run scores the season so far (round 12 on).
--   btm_board(p_round)    as before, now with 'bots': [name, line, rating, starters right, XIs,
--                         the model's starters on them, exact, results, matches, the model's exact,
--                         the model's results, teams].
--   btm_set_name(p_name)  as before; the bots' names can't be taken.
-- Size: a few rows a round. Reads per match-day run with nothing new: two small anti-joins.
-- Nothing here is reachable by the public key. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_bots (
    bot text PRIMARY KEY,
    name text NOT NULL UNIQUE,
    line text NOT NULL
);
INSERT INTO public.btm_bots (bot, name, line) VALUES
    ('coin', 'Coin Flip Colin', 'Picks every score at random, and 11 of the current squad at random.'),
    ('home', 'Home Banker Hal', 'Backs the home side 1-0 every time, and picks the team''s last starting XI.'),
    ('draw', 'Draw Merchant Dee', 'Calls 1-1 every time, and picks the 11 who''ve started most this year.')
ON CONFLICT (bot) DO UPDATE SET name = EXCLUDED.name, line = EXCLUDED.line;

CREATE TABLE IF NOT EXISTS public.btm_bot_rounds (
    bot text NOT NULL REFERENCES public.btm_bots (bot),
    season smallint NOT NULL,
    round smallint NOT NULL,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    model_exact integer NOT NULL DEFAULT 0,
    model_results integer NOT NULL DEFAULT 0,
    xi_correct integer NOT NULL DEFAULT 0,
    xi_played integer NOT NULL DEFAULT 0,
    xi_model integer NOT NULL DEFAULT 0,
    teams integer[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (bot, season, round)
);
CREATE TABLE IF NOT EXISTS public.btm_bot_seasons (
    bot text NOT NULL REFERENCES public.btm_bots (bot),
    season smallint NOT NULL,
    exact integer NOT NULL DEFAULT 0,
    results integer NOT NULL DEFAULT 0,
    played integer NOT NULL DEFAULT 0,
    model_exact integer NOT NULL DEFAULT 0,
    model_results integer NOT NULL DEFAULT 0,
    xi_correct integer NOT NULL DEFAULT 0,
    xi_played integer NOT NULL DEFAULT 0,
    xi_model integer NOT NULL DEFAULT 0,
    teams integer[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (bot, season)
);
CREATE TABLE IF NOT EXISTS public.btm_bot_done (
    fixture_id integer PRIMARY KEY,
    done_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.btm_bot_xi_done (
    fixture_id integer NOT NULL,
    team_id integer NOT NULL,
    done_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (fixture_id, team_id)
);

ALTER TABLE public.btm_bots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_seasons ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_done ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_bot_xi_done ENABLE ROW LEVEL SECURITY;

-- The leaderboard's rating (see 20261130_btm_board.sql): the mean of three accuracies, each pulled
-- toward the average as if there were also 3 average XIs and 10 average score picks, times up to
-- +10% for different teams picked an XI for
CREATE OR REPLACE FUNCTION public.btm_rating(p_xi_correct integer, p_xi_played integer, p_results integer, p_exact integer,
                                             p_played integer, p_teams integer, p_px numeric, p_pr numeric, p_pe numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT pg_catalog.round(100 * (
               (coalesce(p_xi_correct, 0) + 33 * p_px) / (11 * coalesce(p_xi_played, 0) + 33)
             + (coalesce(p_results, 0) + 10 * p_pr) / (coalesce(p_played, 0) + 10)
             + (coalesce(p_exact, 0) + 10 * p_pe) / (coalesce(p_played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(p_teams, 0) - 1, 0))), 1);
$$;

-- The averages a season's (p_round null) or round's ratings are pulled toward: the players' (the
-- model's starting figures before anyone has played)
CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce((SELECT pg_catalog.sum(x.correct)::numeric / NULLIF(11 * pg_catalog.sum(x.played), 0)
                     FROM (SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.correct, t.played FROM public.btm_xi_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) x), 0.70),
           coalesce((SELECT pg_catalog.sum(s.results)::numeric / NULLIF(pg_catalog.sum(s.played), 0)
                     FROM (SELECT t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.results, t.played FROM public.btm_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) s), 0.50),
           coalesce((SELECT pg_catalog.sum(s.exact)::numeric / NULLIF(pg_catalog.sum(s.played), 0)
                     FROM (SELECT t.exact, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
                           UNION ALL
                           SELECT t.exact, t.played FROM public.btm_rounds t
                           WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round) s), 0.10);
$$;

-- Every player's figures and rating (as in 20261130_btm_board.sql, now through btm_rating and
-- btm_board_avg: the same answers)
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    sc AS (
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, pg_catalog.cardinality(x.teams), a.px, a.pr, a.pe),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0)
    FROM who w CROSS JOIN public.btm_board_avg(p_season, p_round) a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id;
$$;

-- A bot's score for a match
CREATE OR REPLACE FUNCTION public.btm_bot_pick(p_bot text, p_fixture integer)
RETURNS TABLE (home integer, away integer) LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT CASE p_bot WHEN 'home' THEN 1 WHEN 'draw' THEN 1
                      ELSE (ARRAY[1, 1, 0])[1 + pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3] END,
           CASE p_bot WHEN 'home' THEN 0 WHEN 'draw' THEN 1
                      ELSE (ARRAY[0, 1, 1])[1 + pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3] END;
$$;

-- A bot's XI for a team: only what was known before kick-off (the squad is the club's list)
CREATE OR REPLACE FUNCTION public.btm_bot_xi(p_bot text, p_fixture integer, p_team integer, p_kickoff timestamptz)
RETURNS integer[] LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT CASE p_bot
        WHEN 'home' THEN (
            SELECT p.ids FROM (
                SELECT f.kickoff, public.btm_xi_started(f.fixture_id, p_team) AS ids
                FROM public.fixtures f
                WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                  AND f.status_short IN ('FT', 'AET', 'PEN')
                ORDER BY f.kickoff DESC LIMIT 5) p
            WHERE p.ids IS NOT NULL ORDER BY p.kickoff DESC LIMIT 1)
        WHEN 'draw' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND fp.started AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        ELSE (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s WHERE s.team_id = p_team
                ORDER BY pg_catalog.md5(p_fixture || '-' || s.player_id) LIMIT 11) q)
        END;
$$;

-- For the jobs (every match-day run, after btm_xi_score). Returns how many matches and XIs it scored.
CREATE OR REPLACE FUNCTION public.btm_bot_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    n_scores integer := 0;
    n_xis integer := 0;
BEGIN
    -- 1. Score picks: every match the model's score has been marked for and the bots haven't had
    WITH fresh AS (
        INSERT INTO public.btm_bot_done (fixture_id)
        SELECT b.fixture_id FROM public.btm_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.points IS NOT NULL AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_bot_done d WHERE d.fixture_id = b.fixture_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id),
    picks AS (
        SELECT bt.bot, b.season, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM fresh f JOIN public.btm_model b ON b.fixture_id = f.fixture_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, f.fixture_id) p),
    by_round AS (
        SELECT k.bot, k.season, k.round,
               pg_catalog.count(*) FILTER (WHERE k.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE k.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE k.model = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE k.model >= 1)::integer AS model_results
        FROM picks k WHERE k.points IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, exact, results, played, model_exact, model_results)
        SELECT r.bot, r.season, pg_catalog.sum(r.exact), pg_catalog.sum(r.results), pg_catalog.sum(r.played),
               pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (bot, season) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_scores FROM fresh;

    -- 2. XIs: every team scored in the line-ups and not had by the bots
    WITH fresh AS (
        INSERT INTO public.btm_bot_xi_done (fixture_id, team_id)
        SELECT b.fixture_id, b.team_id FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.scored AND NOT EXISTS (SELECT 1 FROM public.btm_bot_xi_done d WHERE d.fixture_id = b.fixture_id AND d.team_id = b.team_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id, team_id),
    picks AS (
        SELECT bt.bot, b.season, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, f.fixture_id, f.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM fresh f JOIN public.btm_xi_model b ON b.fixture_id = f.fixture_id AND b.team_id = f.team_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt),
    by_round AS (
        SELECT k.bot, k.season, k.round, pg_catalog.sum(k.correct)::integer AS xi_correct, pg_catalog.count(*)::integer AS xi_played,
               pg_catalog.sum(k.model)::integer AS xi_model, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
        FROM picks k WHERE k.correct IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, xi_correct, xi_played, xi_model, teams)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    by_season AS (
        SELECT r.bot, r.season, pg_catalog.sum(r.xi_correct)::integer AS xi_correct, pg_catalog.sum(r.xi_played)::integer AS xi_played,
               pg_catalog.sum(r.xi_model)::integer AS xi_model
        FROM by_round r GROUP BY 1, 2),
    season_teams AS (
        SELECT r.bot, r.season, pg_catalog.array_agg(DISTINCT x ORDER BY x) AS teams
        FROM by_round r, pg_catalog.unnest(r.teams) x GROUP BY 1, 2),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, xi_correct, xi_played, xi_model, teams)
        SELECT s.bot, s.season, s.xi_correct, s.xi_played, s.xi_model, coalesce(tt.teams, '{}'::integer[])
        FROM by_season s LEFT JOIN season_teams tt ON tt.bot = s.bot AND tt.season = s.season
        ON CONFLICT (bot, season) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_xis FROM fresh;
    RETURN n_scores + n_xis;
END; $$;

CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round) r JOIN public.btm_players p ON p.user_id = r.user_id),
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        bots AS (
            SELECT bt.name, bt.line, t.*
            FROM public.btm_bots bt JOIN (
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_seasons s WHERE p_round IS NULL AND s.season = v_season
                UNION ALL
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_rounds s WHERE p_round IS NOT NULL AND s.season = v_season AND s.round = p_round) t
              ON t.bot = bt.bot)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams]
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams)
                      FROM mxi x, msc s),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams)) ORDER BY b.name)
                    FROM bots b CROSS JOIN public.btm_board_avg(v_season, p_round) a), '[]'::jsonb)));
END; $$;

-- As in 20261123_beat_the_model.sql, and the bots' names can't be taken
CREATE OR REPLACE FUNCTION public.btm_set_name(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_name text := pg_catalog.btrim(p_name);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_name IS NULL OR v_name !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false,
            'error', '3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed)');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_players p WHERE pg_catalog.lower(p.display_name) = pg_catalog.lower(v_name)
               AND p.user_id <> v_me)
       OR EXISTS (SELECT 1 FROM public.btm_bots b WHERE pg_catalog.lower(b.name) = pg_catalog.lower(v_name)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
    END IF;
    INSERT INTO public.btm_players (user_id, display_name) VALUES (v_me, v_name)
    ON CONFLICT (user_id) DO UPDATE SET display_name = EXCLUDED.display_name;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
EXCEPTION WHEN unique_violation THEN
    RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
END; $$;

-- Shut to the public key, signed-in callers and the service key: the board and the name are reached
-- through btm_board and btm_set_name, granted as before
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_bots, public.btm_bot_rounds, public.btm_bot_seasons, public.btm_bot_done, public.btm_bot_xi_done FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric), public.btm_board_avg(smallint, integer), public.btm_board_rows(smallint, integer), public.btm_bot_pick(text, integer), public.btm_bot_xi(text, integer, integer, timestamptz), public.btm_bot_score() FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_pick(text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_xi(text, integer, integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_score() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_set_name(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_board(integer), public.btm_set_name(text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_board(integer), public.btm_set_name(text) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Beat the Model's leaderboard: the average a rating is pulled toward leans on the model while few
-- people have played (owner's yes 2026-11-30). Until now it was the players' own average, so with one
-- player it was that player's own figures: a single wrong pick pulled them toward 0%. Now each of the
-- three averages (starters, results, exact scores) is the players' figures blended with the model's
-- in the same season or round, the model counting as 10 XIs (110 starters) and 50 score picks: it
-- decides the average at first and fades as players make more picks. Without the model's figures
-- either, the starting figures stay 0.70, 0.50 and 0.10. Only btm_board_avg changes (same
-- signature), so the players' and the bots' ratings both follow; nothing is stored differently.
-- Reads: the model's frozen rows for the season or round (about 760 and 380 a season), each time a
-- player opens the board. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.correct, t.played FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    sc AS (
        SELECT t.exact, t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.exact, t.results, t.played FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.round = p_round),
    -- the model's own accuracy in the same season or round, or the starting figures without it
    m AS (
        SELECT coalesce((SELECT pg_catalog.sum(b.points)::numeric / NULLIF(11 * pg_catalog.count(*), 0)
                         FROM public.btm_xi_model b WHERE b.scored AND b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.70) AS mx,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points >= 1)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.50) AS mr,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season AND (p_round IS NULL OR b.round = p_round)), 0.10) AS me)
    -- the players' figures with the model's counted as 10 XIs and 50 score picks
    SELECT (coalesce((SELECT pg_catalog.sum(x.correct) FROM xi x), 0) + 110 * m.mx)
             / (11 * coalesce((SELECT pg_catalog.sum(x.played) FROM xi x), 0) + 110),
           (coalesce((SELECT pg_catalog.sum(s.results) FROM sc s), 0) + 50 * m.mr)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50),
           (coalesce((SELECT pg_catalog.sum(s.exact) FROM sc s), 0) + 50 * m.me)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50)
    FROM m;
$$;

DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM PUBLIC;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Beat the Model's leaderboard gives The Model a rating (owner, 2026-11-30: "Give The Model a
-- 'Rating'"): worked out by the same formula and averages as the players' and the bots'
-- (btm_rating, btm_board_avg), from everything it played in the season or round, and shown in its
-- row at the top of the table; it still takes no place. btm_board is as in 20261130_btm_bots.sql
-- apart from the 'model' entry, which gains the rating as its seventh item. Reads: the averages
-- (btm_board_avg) once more per board open, a few small cached aggregates. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round) r JOIN public.btm_players p ON p.user_id = r.user_id),
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season AND (p_round IS NULL OR b.round = p_round)),
        bots AS (
            SELECT bt.name, bt.line, t.*
            FROM public.btm_bots bt JOIN (
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_seasons s WHERE p_round IS NULL AND s.season = v_season
                UNION ALL
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_rounds s WHERE p_round IS NOT NULL AND s.season = v_season AND s.round = p_round) t
              ON t.bot = bt.bot)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams, rating]: the model is rated by
            -- the same formula and averages as everyone, and takes no place
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams,
                          public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, x.teams, a.px, a.pr, a.pe))
                      FROM mxi x, msc s, public.btm_board_avg(v_season, p_round) a),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams)) ORDER BY b.name)
                    FROM bots b CROSS JOIN public.btm_board_avg(v_season, p_round) a), '[]'::jsonb)));
END; $$;

REVOKE ALL ON FUNCTION public.btm_board(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_board(integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_board(integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-11-30, to staging and to production.
-- Six more labelled bots on Beat the Model's leaderboard (owner, 2026-11-30: "make 6 labeled bots").
-- Like Coin Flip Colin, Home Banker Hal and Draw Merchant Dee (20261130_btm_bots.sql), each is tagged
-- "bot" with a line saying its rule, plays every match and XI by that rule, is rated as players are
-- and takes no place. Their rules use results and line-ups from before kick-off only; Yasmin and Vic
-- pick from the club's current squad list (team_squads, refreshed nightly), which holds no result.
--
--   Form Frank       scores: backs the side with more points from its last five finished games 2-1
--                    (1-1 if level); XIs: the 11 who started most in those five games.
--   Big Six Barry    scores: backs Arsenal, Chelsea, Liverpool, Manchester City, Manchester United or
--                    Tottenham 2-0 against anyone else (1-1 when both or neither are); XIs: the 11
--                    who started most in the team's last ten games.
--   Goal-Fest Gary   scores: 2-2; XIs: the team's XI from two games ago.
--   Away Day Ali     scores: 0-1 (the away side 1-0); XIs: the 11 with the most minutes in the year
--                    before kick-off.
--   Youth Yasmin     scores: 2-1 to the home side; XIs: the 11 youngest in the current squad.
--   Veteran Vic      scores: 0-0; XIs: the 11 oldest in the current squad.
--
-- btm_bot_pick and btm_bot_xi are rewritten with the new rules (Colin's, Hal's and Dee's are
-- unchanged); btm_bot_pick now reads the match's clubs and kick-off, so it is STABLE rather than
-- IMMUTABLE. btm_bot_score() needs no change: it scores every bot in btm_bots. The six new bots are
-- scored here for the matches and XIs the first three already have (only when they have no figures
-- yet, so running this twice adds nothing). Nothing here is reachable by the public key. Also in
-- db/schema.sql.
BEGIN;

INSERT INTO public.btm_bots (bot, name, line) VALUES
    ('form', 'Form Frank', 'Backs the side with more points from its last five games, 2-1, and picks the 11 who started most in those five.'),
    ('big', 'Big Six Barry', 'Backs Arsenal, Chelsea, Liverpool, City, United or Spurs 2-0 against anyone else, and picks the 11 who started most in the last ten.'),
    ('goals', 'Goal-Fest Gary', 'Calls 2-2 every time, and picks the XI from two games ago.'),
    ('away', 'Away Day Ali', 'Backs the away side 1-0 every time, and picks the 11 with the most minutes this year.'),
    ('young', 'Youth Yasmin', 'Calls a 2-1 home win every time, and picks the 11 youngest in the current squad.'),
    ('old', 'Veteran Vic', 'Calls 0-0 every time, and picks the 11 oldest in the current squad.')
ON CONFLICT (bot) DO UPDATE SET name = EXCLUDED.name, line = EXCLUDED.line;

-- A team's points from its last five finished games before a kick-off (3 a win, 1 a draw)
CREATE OR REPLACE FUNCTION public.btm_bot_form(p_team integer, p_kickoff timestamptz) RETURNS integer
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT coalesce(pg_catalog.sum(CASE WHEN x.gf > x.ga THEN 3 WHEN x.gf = x.ga THEN 1 ELSE 0 END), 0)::integer
    FROM (SELECT CASE WHEN f.home_team_id = p_team THEN f.home_goals ELSE f.away_goals END AS gf,
                 CASE WHEN f.home_team_id = p_team THEN f.away_goals ELSE f.home_goals END AS ga
          FROM public.fixtures f
          WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
            AND f.status_short IN ('FT', 'AET', 'PEN') AND f.home_goals IS NOT NULL AND f.away_goals IS NOT NULL
          ORDER BY f.kickoff DESC LIMIT 5) x;
$$;

-- A bot's score for a match
CREATE OR REPLACE FUNCTION public.btm_bot_pick(p_bot text, p_fixture integer)
RETURNS TABLE (home integer, away integer) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH c AS (SELECT pg_catalog.get_byte(pg_catalog.decode(pg_catalog.md5('coin-' || p_fixture), 'hex'), 0) % 3 AS r),
    m AS (SELECT f.home_team_id AS h, f.away_team_id AS a, f.kickoff AS k FROM public.fixtures f WHERE f.fixture_id = p_fixture),
    x AS (
        SELECT CASE WHEN p_bot = 'form' THEN public.btm_bot_form(m.h, m.k) END AS fh,
               CASE WHEN p_bot = 'form' THEN public.btm_bot_form(m.a, m.k) END AS fa,
               m.h = ANY (ARRAY[33, 40, 42, 47, 49, 50]) AS bh,
               m.a = ANY (ARRAY[33, 40, 42, 47, 49, 50]) AS ba
        FROM m)
    SELECT CASE p_bot
               WHEN 'home' THEN 1 WHEN 'draw' THEN 1 WHEN 'goals' THEN 2 WHEN 'away' THEN 0
               WHEN 'young' THEN 2 WHEN 'old' THEN 0
               WHEN 'form' THEN CASE WHEN x.fh > x.fa THEN 2 ELSE 1 END
               WHEN 'big' THEN CASE WHEN x.bh AND NOT x.ba THEN 2 WHEN x.ba AND NOT x.bh THEN 0 ELSE 1 END
               ELSE (ARRAY[1, 1, 0])[1 + c.r] END,
           CASE p_bot
               WHEN 'home' THEN 0 WHEN 'draw' THEN 1 WHEN 'goals' THEN 2 WHEN 'away' THEN 1
               WHEN 'young' THEN 1 WHEN 'old' THEN 0
               WHEN 'form' THEN CASE WHEN x.fa > x.fh THEN 2 ELSE 1 END
               WHEN 'big' THEN CASE WHEN x.ba AND NOT x.bh THEN 2 WHEN x.bh AND NOT x.ba THEN 0 ELSE 1 END
               ELSE (ARRAY[0, 1, 1])[1 + c.r] END
    FROM c LEFT JOIN x ON true;
$$;

-- A bot's XI for a team: only line-ups from before kick-off, or the club's squad list
CREATE OR REPLACE FUNCTION public.btm_bot_xi(p_bot text, p_fixture integer, p_team integer, p_kickoff timestamptz)
RETURNS integer[] LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT CASE p_bot
        WHEN 'home' THEN (
            SELECT p.ids FROM (
                SELECT f.kickoff, public.btm_xi_started(f.fixture_id, p_team) AS ids
                FROM public.fixtures f
                WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                  AND f.status_short IN ('FT', 'AET', 'PEN')
                ORDER BY f.kickoff DESC LIMIT 5) p
            WHERE p.ids IS NOT NULL ORDER BY p.kickoff DESC LIMIT 1)
        WHEN 'goals' THEN (
            SELECT p.ids FROM (
                SELECT f.kickoff, public.btm_xi_started(f.fixture_id, p_team) AS ids
                FROM public.fixtures f
                WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                  AND f.status_short IN ('FT', 'AET', 'PEN')
                ORDER BY f.kickoff DESC LIMIT 6) p
            WHERE p.ids IS NOT NULL ORDER BY p.kickoff DESC OFFSET 1 LIMIT 1)
        WHEN 'draw' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND fp.started AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'away' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp JOIN public.fixtures f ON f.fixture_id = fp.fixture_id
                WHERE fp.team_id = p_team AND f.kickoff < p_kickoff AND f.kickoff > p_kickoff - interval '365 days'
                GROUP BY fp.player_id ORDER BY pg_catalog.sum(fp.minutes) DESC, fp.player_id LIMIT 11) q)
        WHEN 'form' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp
                WHERE fp.team_id = p_team AND fp.started AND fp.fixture_id IN (
                    SELECT f.fixture_id FROM public.fixtures f
                    WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                      AND f.status_short IN ('FT', 'AET', 'PEN')
                    ORDER BY f.kickoff DESC LIMIT 5)
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'big' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT fp.player_id FROM public.fixture_players fp
                WHERE fp.team_id = p_team AND fp.started AND fp.fixture_id IN (
                    SELECT f.fixture_id FROM public.fixtures f
                    WHERE (f.home_team_id = p_team OR f.away_team_id = p_team) AND f.kickoff < p_kickoff
                      AND f.status_short IN ('FT', 'AET', 'PEN')
                    ORDER BY f.kickoff DESC LIMIT 10)
                GROUP BY fp.player_id ORDER BY pg_catalog.count(*) DESC, fp.player_id LIMIT 11) q)
        WHEN 'young' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
                WHERE s.team_id = p_team AND p.birth_date IS NOT NULL
                ORDER BY p.birth_date DESC, s.player_id LIMIT 11) q)
        WHEN 'old' THEN (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s JOIN public.players p ON p.player_id = s.player_id
                WHERE s.team_id = p_team AND p.birth_date IS NOT NULL
                ORDER BY p.birth_date, s.player_id LIMIT 11) q)
        ELSE (
            SELECT pg_catalog.array_agg(q.player_id ORDER BY q.player_id) FROM (
                SELECT s.player_id FROM public.team_squads s WHERE s.team_id = p_team
                ORDER BY pg_catalog.md5(p_fixture || '-' || s.player_id) LIMIT 11) q)
        END;
$$;

-- Score the six new bots for what the first three already have (once: only while they have no figures)
DO $$
DECLARE
    v_new text[] := ARRAY['form', 'big', 'goals', 'away', 'young', 'old'];
BEGIN
    IF EXISTS (SELECT 1 FROM public.btm_bot_seasons s WHERE s.bot = ANY (v_new))
       OR EXISTS (SELECT 1 FROM public.btm_bot_rounds r WHERE r.bot = ANY (v_new)) THEN
        RETURN;
    END IF;

    -- score picks, for every match already done for the bots
    WITH picks AS (
        SELECT bt.bot, b.season, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM public.btm_bot_done d JOIN public.btm_model b ON b.fixture_id = d.fixture_id
        JOIN site.matches m ON m.fixture_id = d.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, d.fixture_id) p
        WHERE bt.bot = ANY (v_new)),
    by_round AS (
        SELECT k.bot, k.season, k.round,
               pg_catalog.count(*) FILTER (WHERE k.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE k.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE k.model = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE k.model >= 1)::integer AS model_results
        FROM picks k WHERE k.points IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    INSERT INTO public.btm_bot_seasons AS t (bot, season, exact, results, played, model_exact, model_results)
    SELECT r.bot, r.season, pg_catalog.sum(r.exact), pg_catalog.sum(r.results), pg_catalog.sum(r.played),
           pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
    FROM by_round r GROUP BY 1, 2
    ON CONFLICT (bot, season) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
        played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
        model_results = t.model_results + EXCLUDED.model_results;

    -- XIs, for every team already done for the bots
    WITH picks AS (
        SELECT bt.bot, b.season, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, d.fixture_id, d.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM public.btm_bot_xi_done d JOIN public.btm_xi_model b ON b.fixture_id = d.fixture_id AND b.team_id = d.team_id
        JOIN site.matches m ON m.fixture_id = d.fixture_id
        CROSS JOIN public.btm_bots bt
        WHERE bt.bot = ANY (v_new)),
    by_round AS (
        SELECT k.bot, k.season, k.round, pg_catalog.sum(k.correct)::integer AS xi_correct, pg_catalog.count(*)::integer AS xi_played,
               pg_catalog.sum(k.model)::integer AS xi_model, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
        FROM picks k WHERE k.correct IS NOT NULL GROUP BY 1, 2, 3),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, round, xi_correct, xi_played, xi_model, teams)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, round) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    by_season AS (
        SELECT r.bot, r.season, pg_catalog.sum(r.xi_correct)::integer AS xi_correct, pg_catalog.sum(r.xi_played)::integer AS xi_played,
               pg_catalog.sum(r.xi_model)::integer AS xi_model
        FROM by_round r GROUP BY 1, 2),
    season_teams AS (
        SELECT r.bot, r.season, pg_catalog.array_agg(DISTINCT x ORDER BY x) AS teams
        FROM by_round r, pg_catalog.unnest(r.teams) x GROUP BY 1, 2)
    INSERT INTO public.btm_bot_seasons AS t (bot, season, xi_correct, xi_played, xi_model, teams)
    SELECT s.bot, s.season, s.xi_correct, s.xi_played, s.xi_model, coalesce(tt.teams, '{}'::integer[])
    FROM by_season s LEFT JOIN season_teams tt ON tt.bot = s.bot AND tt.season = s.season
    ON CONFLICT (bot, season) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
        xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
        teams = public.btm_team_union(t.teams, EXCLUDED.teams);
END; $$;

DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_bot_form(integer, timestamptz), public.btm_bot_pick(text, integer), public.btm_bot_xi(text, integer, integer, timestamptz) FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_bot_form(integer, timestamptz) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_pick(text, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_bot_xi(text, integer, integer, timestamptz) FROM PUBLIC;

COMMIT;

-- Repeatable. Applied 2026-12-04, to staging and to production.
-- Beat the Model's private leagues (T-121, owner's decision 2026-12-04, "Leagues + share card"):
-- a player makes a league and shares its invite link (/beat-the-model?join=CODE), for a WhatsApp
-- group of friends; anyone with the link who has an account can join. A league's table is the main
-- leaderboard's rating (btm_board_rows) for its members only, so both rank the same way.
--
--   btm_leagues           a league: its name, its invite code (10 capital letters and numbers, random),
--                         who made it (left empty if that account is deleted; the league stays).
--   btm_league_members    who is in each league. Removed with the account or the league.
--   btm_league_create(p_name)       make a league (the maker joins it): {ok, league, code}
--   btm_league_peek(p_code)         an invite's league name and how many are in it, for the invite
--                                   page; the only function a signed-out visitor may call
--   btm_league_join(p_code)         join by the invite code: {ok, league, name}
--   btm_league_leave(p_league)      leave a league; the last one out removes it
--   btm_leagues_mine()              the caller's leagues: [id, name, code, members, made by me]
--   btm_league_table(p_league, p_round)  a league's table, for its members only: the board's row
--                                   for each member with a name, members without picks last
-- Limits: a name of 3 to 30 characters; 20 leagues a player; 500 members a league. Join and leave
-- lock the league's row, and create and join lock the player, so the limits hold under calls at once.
-- Size: about 100 bytes a league and 60 a membership: 1,000 players in 3 leagues each is about
-- 0.2 MB. Reads: a league's table reads the board's rows for the season (one row a player) and the
-- league's members, each time a member opens it. No job changes. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_leagues (
    league_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code       text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{10}$'),
    name       text NOT NULL CHECK (pg_catalog.char_length(name) BETWEEN 3 AND 30),
    made_by    uuid REFERENCES auth.users (id) ON DELETE SET NULL,
    made_at    timestamptz NOT NULL DEFAULT pg_catalog.now()
);
CREATE INDEX IF NOT EXISTS btm_leagues_made_by ON public.btm_leagues (made_by);

CREATE TABLE IF NOT EXISTS public.btm_league_members (
    league_id  bigint NOT NULL REFERENCES public.btm_leagues (league_id) ON DELETE CASCADE,
    user_id    uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    joined_at  timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (league_id, user_id)
);
CREATE INDEX IF NOT EXISTS btm_league_members_user ON public.btm_league_members (user_id);

ALTER TABLE public.btm_leagues ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_league_members ENABLE ROW LEVEL SECURITY;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_leagues, public.btm_league_members FROM %I', r);
        END IF;
    END LOOP;
END; $$;

-- A league name: 3 to 30 letters, numbers, spaces and a little punctuation, trimmed
CREATE OR REPLACE FUNCTION public.btm_league_name_ok(p_name text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_name IS NOT NULL AND pg_catalog.btrim(p_name) ~ '^[A-Za-z0-9][A-Za-z0-9 .''&!?_-]{1,28}[A-Za-z0-9.''!?_-]$';
$$;

CREATE OR REPLACE FUNCTION public.btm_league_create(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_code text;
    v_id bigint;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_league_name_ok(p_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'A name of 3 to 30 letters or numbers');
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.user_id = v_me) >= 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You can be in 20 leagues at most');
    END IF;
    LOOP
        -- 10 characters of A-Z and 0-9 from a random uuid's bytes (about 51 bits)
        SELECT pg_catalog.string_agg(pg_catalog.substr('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                   pg_catalog.get_byte(b.v, i) % 36 + 1, 1), '' ORDER BY i)
            INTO v_code
            FROM (SELECT pg_catalog.uuid_send(pg_catalog.gen_random_uuid()) AS v) b, pg_catalog.generate_series(0, 9) i;
        BEGIN
            INSERT INTO public.btm_leagues (code, name, made_by) VALUES (v_code, pg_catalog.btrim(p_name), v_me)
            RETURNING league_id INTO v_id;
            EXIT;
        EXCEPTION WHEN unique_violation THEN
            -- the same code drawn twice: draw again
        END;
    END LOOP;
    INSERT INTO public.btm_league_members (league_id, user_id) VALUES (v_id, v_me);
    RETURN pg_catalog.jsonb_build_object('ok', true, 'league', v_id, 'code', v_code);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_peek(p_code text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((
        SELECT pg_catalog.jsonb_build_object('ok', true, 'name', l.name,
                   'members', (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.league_id = l.league_id))
        FROM public.btm_leagues l WHERE l.code = pg_catalog.upper(pg_catalog.btrim(p_code))),
        pg_catalog.jsonb_build_object('ok', false, 'error', 'No league has that invite'));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_join(p_code text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    SELECT * INTO l FROM public.btm_leagues x WHERE x.code = pg_catalog.upper(pg_catalog.btrim(p_code)) FOR UPDATE;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'No league has that invite');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_league_members m WHERE m.league_id = l.league_id AND m.user_id = v_me) THEN
        RETURN pg_catalog.jsonb_build_object('ok', true, 'league', l.league_id, 'name', l.name);
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.user_id = v_me) >= 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You can be in 20 leagues at most');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.league_id = l.league_id) >= 500 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That league is full');
    END IF;
    INSERT INTO public.btm_league_members (league_id, user_id) VALUES (l.league_id, v_me) ON CONFLICT DO NOTHING;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'league', l.league_id, 'name', l.name);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_leave(p_league bigint) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    PERFORM 1 FROM public.btm_leagues x WHERE x.league_id = p_league FOR UPDATE;
    DELETE FROM public.btm_league_members m WHERE m.league_id = p_league AND m.user_id = v_me;
    DELETE FROM public.btm_leagues l WHERE l.league_id = p_league
        AND NOT EXISTS (SELECT 1 FROM public.btm_league_members m WHERE m.league_id = p_league);
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_leagues_mine() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true,
        -- [id, name, invite code, members, made by me]
        'leagues', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(l.league_id, l.name, l.code,
                       (SELECT pg_catalog.count(*) FROM public.btm_league_members c WHERE c.league_id = l.league_id),
                       l.made_by IS NOT DISTINCT FROM v_me) ORDER BY m.joined_at, l.league_id)
            FROM public.btm_league_members m JOIN public.btm_leagues l ON l.league_id = m.league_id
            WHERE m.user_id = v_me), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_table(p_league bigint, p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT x.* INTO l FROM public.btm_leagues x
        JOIN public.btm_league_members m ON m.league_id = x.league_id AND m.user_id = v_me
        WHERE x.league_id = p_league;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league you are in');
    END IF;
    RETURN (
        WITH members AS (
            SELECT m.user_id, p.display_name FROM public.btm_league_members m
            LEFT JOIN public.btm_players p ON p.user_id = m.user_id
            WHERE m.league_id = l.league_id),
        rows AS (
            SELECT r.* FROM public.btm_board_rows(v_season, p_round) r
            WHERE r.user_id IN (SELECT w.user_id FROM members w)),
        named AS (
            SELECT w.user_id, coalesce(w.display_name, 'New player') AS display_name, r.rating,
                   coalesce(r.xi_correct, 0) AS xi_correct, coalesce(r.xi_played, 0) AS xi_played, coalesce(r.xi_model, 0) AS xi_model,
                   coalesce(r.exact, 0) AS exact, coalesce(r.results, 0) AS results, coalesce(r.played, 0) AS played,
                   coalesce(r.model_exact, 0) AS model_exact, coalesce(r.model_results, 0) AS model_results, coalesce(r.teams, 0) AS teams,
                   CASE WHEN r.user_id IS NULL THEN NULL
                        ELSE pg_catalog.rank() OVER (ORDER BY r.user_id IS NULL, r.rating DESC, r.xi_correct DESC, r.results DESC) END AS pos
            FROM members w LEFT JOIN rows r ON r.user_id = w.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'league', l.league_id, 'name', l.name, 'code', l.code, 'mine', l.made_by IS NOT DISTINCT FROM v_me,
            'members', (SELECT pg_catalog.count(*) FROM named),
            -- as the board's rows: [position (null: no picks yet), name, rating, starters right, XIs,
            --  the model's starters on them, exact, right results, score picks, the model's exact,
            --  the model's results, teams, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me) ORDER BY n.pos NULLS LAST, n.display_name)
                    FROM named n), '[]'::jsonb)));
END; $$;

REVOKE ALL ON FUNCTION public.btm_league_name_ok(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_create(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_peek(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_join(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_leave(bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_leagues_mine() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_table(bigint, integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_league_name_ok(text), public.btm_league_create(text), public.btm_league_join(text),
                               public.btm_league_leave(bigint), public.btm_leagues_mine(), public.btm_league_table(bigint, integer) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_league_peek(text) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION public.btm_league_name_ok(text) FROM authenticated;
        GRANT EXECUTE ON FUNCTION public.btm_league_create(text), public.btm_league_peek(text), public.btm_league_join(text),
                                  public.btm_league_leave(bigint), public.btm_leagues_mine(), public.btm_league_table(bigint, integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-07, to staging and to production.
-- The results email (T-123, owner's decision 2026-12-07): once every match of a Premier League round
-- is finished, one email to each account that played that round in Beat the Model, with their own
-- results against the model and their place in the table. A service message about the player's own
-- game, so it needs no opt-in; players who asked for the round email are left out (it already gives
-- them the same figures). It carries no invitation to play, and every one has a one-click
-- unsubscribe with the account's own token.
--
--   email_results        one row per account the results email has been sent to: off (true: never
--                        again) and the unsubscribe token (random, never shown on a page). Written by
--                        the job before the first send.
--   email_results_sends  one row per account and round emailed: one results email a round each.
--
--   email_results_stop(p_token)  turns the results email off for the account holding the token;
--                                answers ok whatever the token, so it tells nobody whether one
--                                exists. Callable signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/results_email.py, in the daily report's workflow) reads these tables,
-- the game's round tables and auth.users as the database owner. Size: about 100 bytes an account and
-- 40 bytes a send. Leaving the site removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_results (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    off boolean NOT NULL DEFAULT false,
    changed_at timestamptz NOT NULL DEFAULT now(),
    token uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);

CREATE TABLE IF NOT EXISTS public.email_results_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    season smallint NOT NULL,
    round smallint NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, season, round)
);
CREATE INDEX IF NOT EXISTS email_results_sends_day_idx ON public.email_results_sends (sent_at);

ALTER TABLE public.email_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_results_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_results_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_results e SET off = true, changed_at = pg_catalog.now()
        WHERE e.token = p_token AND NOT e.off;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the one function
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_results, public.email_results_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_results_stop(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        GRANT EXECUTE ON FUNCTION public.email_results_stop(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_results_stop(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-07, to staging and to production.
-- Beat the Model's challenges and the game's news email (T-124, owner's decision 2026-12-07): a
-- player's challenge link carries their own code (/beat-the-model?vs=CODE); a friend who opens it and
-- saves a pick becomes their rival. Rivals see each other's round score in the results and round
-- emails, and a daily news email tells a player when someone took their challenge or joined one of
-- their private leagues. Both are service messages about the player's own game: no invitation to
-- play, and the unsubscribe is the results email's (email_results: one switch for the emails about
-- your games).
--
--   btm_challenge_codes   one row per player shown their challenge link (after their first pick):
--                         their code (10 capital letters and numbers, random). Removed with the account.
--   btm_rivals            one row per challenge taken: who sent it, who took it, when. Removed with
--                         either account.
--   email_news_sends      one row per news email sent: its time is also how far the next one looks
--                         back (at most 2 days).
--
--   btm_challenge_code()         the caller's code, made on the first call: {ok, code}
--   btm_challenge_peek(p_code)   the challenger's display name, for the page the link opens (null
--                                if they have none yet); the only function here a signed-out
--                                visitor may call
--   btm_challenge_take(p_code)   the caller takes the challenge: {ok, name}. Not their own, and once
--                                for each pair of players either way round; 50 taken at most.
--
-- Size: about 60 bytes a code, 60 a rival pair, 40 a news email. Reads: each function reads one row
-- by its key. The news email (thecornerfc/pipeline/game_news.py) reads the last 2 days of league
-- joins and rivals each morning. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.btm_challenge_codes (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    code    text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9]{10}$'),
    made_at timestamptz NOT NULL DEFAULT pg_catalog.now()
);

CREATE TABLE IF NOT EXISTS public.btm_rivals (
    challenger uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    taker      uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    taken_at   timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (challenger, taker),
    CHECK (challenger <> taker)
);
CREATE INDEX IF NOT EXISTS btm_rivals_taker ON public.btm_rivals (taker);
CREATE INDEX IF NOT EXISTS btm_rivals_taken_at ON public.btm_rivals (taken_at);
-- The news email looks for the last 2 days' joins
CREATE INDEX IF NOT EXISTS btm_league_members_joined_at ON public.btm_league_members (joined_at);

CREATE TABLE IF NOT EXISTS public.email_news_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (user_id, sent_at)
);
CREATE INDEX IF NOT EXISTS email_news_sends_day_idx ON public.email_news_sends (sent_at);

ALTER TABLE public.btm_challenge_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.btm_rivals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_news_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.btm_challenge_code() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_code text;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT c.code INTO v_code FROM public.btm_challenge_codes c WHERE c.user_id = v_me;
    WHILE v_code IS NULL LOOP
        -- 10 characters of A-Z and 0-9 from a random uuid's bytes, as a league's invite
        SELECT pg_catalog.string_agg(pg_catalog.substr('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                   pg_catalog.get_byte(b.v, i) % 36 + 1, 1), '' ORDER BY i)
            INTO v_code
            FROM (SELECT pg_catalog.uuid_send(pg_catalog.gen_random_uuid()) AS v) b, pg_catalog.generate_series(0, 9) i;
        BEGIN
            INSERT INTO public.btm_challenge_codes (user_id, code) VALUES (v_me, v_code);
        EXCEPTION WHEN unique_violation THEN
            -- the same code drawn twice, or a second call at once: read again, draw again if none
            SELECT c.code INTO v_code FROM public.btm_challenge_codes c WHERE c.user_id = v_me;
        END;
    END LOOP;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'code', v_code);
END; $$;

CREATE OR REPLACE FUNCTION public.btm_challenge_peek(p_code text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((
        SELECT pg_catalog.jsonb_build_object('ok', true, 'name', p.display_name)
        FROM public.btm_challenge_codes c LEFT JOIN public.btm_players p ON p.user_id = c.user_id
        WHERE c.code = pg_catalog.upper(pg_catalog.btrim(p_code))),
        pg_catalog.jsonb_build_object('ok', false, 'error', 'No challenge has that link'));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_challenge_take(p_code text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_them uuid;
    v_name text;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT c.user_id, p.display_name INTO v_them, v_name
        FROM public.btm_challenge_codes c LEFT JOIN public.btm_players p ON p.user_id = c.user_id
        WHERE c.code = pg_catalog.upper(pg_catalog.btrim(p_code));
    IF v_them IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'No challenge has that link');
    END IF;
    IF v_them = v_me THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That''s your own challenge');
    END IF;
    -- the taker (for the 50), then the pair in a fixed order (two players taking each other's at once)
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(
        LEAST(v_me, v_them)::text || GREATEST(v_me, v_them)::text, 0));
    IF EXISTS (SELECT 1 FROM public.btm_rivals r
               WHERE (r.challenger = v_them AND r.taker = v_me) OR (r.challenger = v_me AND r.taker = v_them)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.btm_rivals r WHERE r.taker = v_me) >= 50 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You have taken 50 challenges already');
    END IF;
    INSERT INTO public.btm_rivals (challenger, taker) VALUES (v_them, v_me) ON CONFLICT DO NOTHING;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
END; $$;

-- The tables: shut to the public key, signed-in callers and the service key. The functions: peek
-- signed out, all three signed in
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.btm_challenge_codes, public.btm_rivals, public.email_news_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.btm_challenge_code() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_challenge_peek(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_challenge_take(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_challenge_code(), public.btm_challenge_take(text) FROM anon;
        GRANT EXECUTE ON FUNCTION public.btm_challenge_peek(text) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_challenge_code(), public.btm_challenge_peek(text),
                                  public.btm_challenge_take(text) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-07.
-- The site-news email (T-127, owner's decision 2026-12-07): news of new features and tips, about once
-- a month, to the accounts that asked for it. Marketing, so opt-in only (UK email law): an unticked
-- box when creating an account (kept in the account's sign-up details until the job or the account
-- reads it) and a switch on the Account page. Separate from the round email's answer, so saying
-- yes or no to one never answers the other. Every email has a one-click unsubscribe with the
-- account's own token.
--
--   email_site_news         one row per account that has answered: subscribed (true: send it),
--                           when and where it last answered (signup, account, unsubscribe: the record of
--                           consent; the latest answer only, which is the one relied on; the wording
--                           agreed to is kept, dated, in guide/accounts.md), and the unsubscribe token
--                           (random, never shown on a page).
--   email_site_news_sends   one row per account and issue sent: each issue once each.
--
--   email_site_news_get()          {asked, news} for the caller. An account that ticked the box when
--                              signing up is recorded here on first read.
--   email_site_news_set(p_on)      the caller's switch.
--   email_site_news_stop(p_token)  turns it off for the account holding the token; answers ok whatever
--                              the token. Callable signed out: it is the link in the email.
--
-- The job (thecornerfc/pipeline/site_news.py, in the daily report's workflow) reads these tables and
-- auth.users as the database owner. Size: about 120 bytes an account and 60 a send. Leaving the site
-- removes both (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.email_site_news (
    user_id    uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    subscribed boolean NOT NULL DEFAULT false,
    changed_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    how        text NOT NULL CHECK (how IN ('signup', 'account', 'unsubscribe')),
    token      uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE
);

CREATE TABLE IF NOT EXISTS public.email_site_news_sends (
    user_id uuid NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    issue   text NOT NULL CHECK (issue ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9-]{1,60}$'),
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (user_id, issue)
);
CREATE INDEX IF NOT EXISTS email_site_news_sends_day_idx ON public.email_site_news_sends (sent_at);

ALTER TABLE public.email_site_news ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.email_site_news_sends ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.email_site_news_get() RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_on boolean;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    SELECT e.subscribed INTO v_on FROM public.email_site_news e WHERE e.user_id = v_me;
    IF NOT FOUND THEN
        -- the box ticked when creating the account, kept in its sign-up details: recorded as seen
        -- now (an account can change its own sign-up details later, so not as of its creation)
        IF (SELECT (u.raw_user_meta_data->>'news_email') = 'true' FROM auth.users u WHERE u.id = v_me) THEN
            INSERT INTO public.email_site_news (user_id, subscribed, changed_at, how)
            VALUES (v_me, true, pg_catalog.now(), 'signup')
            ON CONFLICT (user_id) DO NOTHING;
            RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', true);
        END IF;
        RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', false, 'news', false);
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', v_on);
END; $$;

CREATE OR REPLACE FUNCTION public.email_site_news_set(p_on boolean) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in first');
    END IF;
    IF p_on IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Say yes or no');
    END IF;
    INSERT INTO public.email_site_news AS e (user_id, subscribed, how) VALUES (v_me, p_on, 'account')
    ON CONFLICT (user_id) DO UPDATE SET subscribed = EXCLUDED.subscribed, changed_at = pg_catalog.now(), how = 'account';
    RETURN pg_catalog.jsonb_build_object('ok', true, 'asked', true, 'news', p_on);
END; $$;

CREATE OR REPLACE FUNCTION public.email_site_news_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.email_site_news e SET subscribed = false, changed_at = pg_catalog.now(), how = 'unsubscribe'
        WHERE e.token = p_token AND e.subscribed;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;

-- Shut to the public key, signed-in callers and the service key, apart from the three functions
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.email_site_news, public.email_site_news_sends FROM %I', r);
        END IF;
    END LOOP;
END; $$;
REVOKE ALL ON FUNCTION public.email_site_news_get() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_site_news_set(boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.email_site_news_stop(uuid) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.email_site_news_get(), public.email_site_news_set(boolean) FROM anon;
        GRANT EXECUTE ON FUNCTION public.email_site_news_stop(uuid) TO anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.email_site_news_get(), public.email_site_news_set(boolean),
                                  public.email_site_news_stop(uuid) TO authenticated;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-10, to staging and to production.
-- The figures for the Instagram and X posts (owner's decision 2026-12-10: the posts may show what
-- is behind the paywall, the ranks of every player in a top ten, a match's predicted line-ups and
-- likely score, and the fantasy points without FPL's name, logo or prices). The posts are made by
-- a scheduled cloud run that reads the site as a signed-out visitor, and the site's sign-in asks a
-- CAPTCHA, so the export leaves what they need in one private row instead, and the run reads it
-- with a secret word.
--
--   social_docs            one row, 'social', rewritten by each export (export.store_social_doc).
--                          Shut to the public key and to signed-in callers.
--   social_doc(key)        the row's document when key is the secret word, else null. Fixed SQL,
--                          one row by primary key. The public key may call it, by POST (the word
--                          in the body, never in an address).
--   site.settings          the secret word's SHA-256, hex, in the row 'social_key'. Set in the SQL
--                          editor, never here (the repository is public), and only the hash goes
--                          there, so the word is never in the editor's history or the database's
--                          logs. Make a long random word on the Mac and hash it there:
--                            python3 -c "import secrets; print(secrets.token_urlsafe(32))"
--                            python3 -c "import getpass,hashlib; print(hashlib.sha256(getpass.getpass().encode()).hexdigest())"
--                          then, with the hex:
--                            insert into site.settings (key, value) values ('social_key', to_jsonb('<hex>'::text))
--                            on conflict (key) do update set value = excluded.value;
--                          Staging and production each get their own. With no row, social_doc
--                          answers null to everyone.
-- The word is long and random, so a plain hash is enough: there is nothing to guess.
-- The fantasy lists in the doc are FPL-derived: the second exception to "fantasy game data is
-- owner-only" (owner 2026-12-10: posting fantasy points is allowed, without FPL's name, logo or
-- prices, and the doc carries no prices).
-- Also in db/schema.sql.
BEGIN;

CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;

CREATE TABLE IF NOT EXISTS public.social_docs (
    name text PRIMARY KEY CHECK (name = 'social'),
    doc jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.social_docs ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.social_doc(p_key text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    h text := (SELECT s.value #>> '{}' FROM site.settings s WHERE s.key = 'social_key');
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-store"}]', true);
    IF h IS NULL OR p_key IS NULL OR pg_catalog.length(p_key) < 20
       OR pg_catalog.encode(extensions.digest(p_key, 'sha256'), 'hex') <> h THEN
        RETURN NULL;
    END IF;
    RETURN (SELECT pg_catalog.jsonb_build_object('doc', d.doc, 'updated_at', d.updated_at)
            FROM public.social_docs d WHERE d.name = 'social');
END;
$$;

REVOKE ALL ON public.social_docs FROM PUBLIC;
REVOKE ALL ON FUNCTION public.social_doc(text) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON public.social_docs FROM %I', r);
            EXECUTE format('REVOKE ALL ON FUNCTION public.social_doc(text) FROM %I', r);
        END IF;
    END LOOP;
    -- the posting run calls it with the public key alone
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        GRANT EXECUTE ON FUNCTION public.social_doc(text) TO anon;
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-10, to staging and to production.
-- Beat the Model line-ups (T-135, owner's decision 2026-12-10: "save it with the XI"): a player
-- picks an XI on a pitch in a formation of their choice (the club's usual one first) and drags each
-- player into a position. The formation is saved with the XI ('4-3-3', back to front, the keeper
-- not counted), and the 11 ids are kept in the order given: the keeper, then each line from the
-- back, left to right, so the XI is drawn the same on every device and beside the model's after
-- the match. Scoring is unchanged (a point a correct starter, wherever he was placed): every reader
-- of btm_xi_picks.players uses it as a set (btm_xi_hits). An XI saved without a formation (before
-- this, or by the page before it sends one) is placed by the page by position group.
-- btm_xi_pick gains p_formation with a default, so the site's call with three arguments still
-- works until the new page is deployed. Size: a few bytes a pick. Also in db/schema.sql.
BEGIN;

ALTER TABLE public.btm_xi_picks ADD COLUMN IF NOT EXISTS formation text;
ALTER TABLE public.btm_xi_picks DROP CONSTRAINT IF EXISTS btm_xi_picks_formation_check;
ALTER TABLE public.btm_xi_picks ADD CONSTRAINT btm_xi_picks_formation_check
    CHECK (formation IS NULL OR formation ~ '^[1-6](-[1-6]){1,4}$');

DROP FUNCTION IF EXISTS public.btm_xi_pick(integer, integer, integer[]);
CREATE OR REPLACE FUNCTION public.btm_xi_pick(p_fixture integer, p_team integer, p_players integer[], p_formation text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id = 39;
    IF NOT FOUND OR p_team IS NULL OR p_team NOT IN (m.home_id, m.away_id) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a team in the game');
    END IF;
    -- closed at the close, and for good once the model's XI has been frozen and shown (a match moved
    -- after its close doesn't reopen)
    IF public.btm_xi_close(m.kickoff) <= pg_catalog.now()
       OR EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = p_fixture AND b.team_id = p_team) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks for this match have closed');
    END IF;
    -- (a match with no round number is never scored, so it isn't offered)
    IF pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    -- 11 different players, kept in the order given (their places in the formation)
    IF p_players IS NULL OR pg_catalog.cardinality(p_players) IS DISTINCT FROM 11
       OR pg_catalog.array_position(p_players, NULL) IS NOT NULL
       OR (SELECT pg_catalog.count(DISTINCT x) FROM pg_catalog.unnest(p_players) x) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick 11 different players');
    END IF;
    -- a formation: two to five lines of 1 to 6 players, 10 outfield players in all
    IF p_formation IS NOT NULL AND (p_formation !~ '^[1-6](-[1-6]){1,4}$'
       OR (SELECT pg_catalog.sum(x::integer) FROM pg_catalog.regexp_split_to_table(p_formation, '-') x) <> 10) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a formation');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.team_squads s WHERE s.team_id = p_team AND s.player_id = ANY (p_players)) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick players from the club''s squad');
    END IF;
    INSERT INTO public.btm_xi_picks AS k (user_id, fixture_id, team_id, players, formation)
    VALUES (v_me, p_fixture, p_team, p_players, p_formation)
    ON CONFLICT (user_id, fixture_id, team_id) DO UPDATE
        SET players = EXCLUDED.players, formation = EXCLUDED.formation, picked_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', public.btm_xi_named(p_players), 'formation', p_formation);
END; $$;

-- The round as before, with each XI's formation beside it
CREATE OR REPLACE FUNCTION public.btm_xi_round(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_round IS NULL THEN
        -- as btm_round: the round holding the earliest unfinished match, among rounds of 5 or more
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'close', public.btm_xi_close(m.kickoff),
                'home', m.home_id, 'away', m.away_id, 'status', m.status,
                'sides', (SELECT pg_catalog.jsonb_object_agg(t.team_id::text, pg_catalog.jsonb_build_object(
                    'pick', public.btm_xi_named(k.players),
                    'formation', k.formation,
                    -- the model's XI only once picks have closed: frozen if the jobs have, else as it stands
                    'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()
                                  THEN public.btm_xi_named(coalesce(b.players,
                                       public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)))) END,
                    'started', b.started,
                    'mine', public.btm_xi_hits(k.players, b.started),
                    'model_points', b.points))
                    FROM (VALUES (m.home_id), (m.away_id)) t(team_id)
                    LEFT JOIN public.btm_xi_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id AND k.team_id = t.team_id
                    LEFT JOIN public.btm_xi_model b ON b.fixture_id = m.fixture_id AND b.team_id = t.team_id))
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            WHERE m.league_id = 39 AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

REVOKE ALL ON FUNCTION public.btm_xi_pick(integer, integer, integer[], text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[], text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_xi_round(integer), public.btm_xi_pick(integer, integer, integer[], text) TO authenticated;
    END IF;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';      -- the Data API sees the new argument straight away

-- Repeatable. Applied 2026-12-10 to staging and production.
-- Beat the Model in the Championship, League One and League Two (T-136, owner's request
-- 2026-12-10: "now add the Championship to the game, League One and League Two!"). Scores and
-- line-ups are played in all four leagues (39 Premier League, 40 Championship, 41 League One, 42
-- League Two), each with its own rounds, and one leaderboard covers them all. A player needn't
-- play every league or match: the rating is accuracy only, with a bonus for breadth (owner,
-- 2026-12-10: "accuracy over a greater number of leagues and teams will get a higher score"):
-- +1% for each different team picked an XI for after the first (up to +10%, as before) and +2% for
-- each league played after the first (up to +6%). The three leagues count from 12 December 2026,
-- their first weekend in the game: nothing earlier is filled in, so the model is never scored on an
-- XI it could only have known afterwards.
--
-- Every round table gains comp (the league, 39 for what is there now) in its key, since round 15
-- of the Championship is not round 15 of the Premier League; the frozen model rows gain it too.
-- The season tables are unchanged: a season adds every league together. The functions the site
-- calls take p_comp, defaulting to 39, so today's site keeps working until the new page is
-- deployed; btm_board_rows(smallint, integer) stays as the Premier League's for the emails.
-- Size: about 1,650 more matches a season (≈1,650 model rows, ≈3,300 frozen XIs, a few thousand
-- round rows): well under 1 MB. No new data is fetched: the three leagues' matches, predictions,
-- squads and predicted XIs are already kept. Also in db/schema.sql.
BEGIN;

-- 1. The league in every round table and the frozen model rows -------------------------------------
ALTER TABLE public.btm_model ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_xi_model ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_xi_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;
ALTER TABLE public.btm_bot_rounds ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;

ALTER TABLE public.btm_rounds DROP CONSTRAINT IF EXISTS btm_rounds_pkey,
    ADD CONSTRAINT btm_rounds_pkey PRIMARY KEY (season, comp, round, user_id);
ALTER TABLE public.btm_xi_rounds DROP CONSTRAINT IF EXISTS btm_xi_rounds_pkey,
    ADD CONSTRAINT btm_xi_rounds_pkey PRIMARY KEY (season, comp, round, user_id);
ALTER TABLE public.btm_bot_rounds DROP CONSTRAINT IF EXISTS btm_bot_rounds_pkey,
    ADD CONSTRAINT btm_bot_rounds_pkey PRIMARY KEY (bot, season, comp, round);

DROP INDEX IF EXISTS public.btm_model_round_idx;
CREATE INDEX IF NOT EXISTS btm_model_comp_round_idx ON public.btm_model (season, comp, round);
DROP INDEX IF EXISTS public.btm_xi_model_round_idx;
CREATE INDEX IF NOT EXISTS btm_xi_model_comp_round_idx ON public.btm_xi_model (season, comp, round);

-- The leagues in the game
CREATE OR REPLACE FUNCTION public.btm_comp_ok(p_comp integer) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT p_comp IS NOT NULL AND p_comp IN (39, 40, 41, 42);
$$;

-- 2. Scores: the round, a pick, the scoring ---------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_round(integer);
CREATE OR REPLACE FUNCTION public.btm_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    IF v_round IS NULL THEN
        -- the round being played or next: the one holding the earliest unfinished match, among
        -- rounds with at least 5 matches listed (so a single rearranged game doesn't take over)
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round, 'comp', p_comp,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'home', m.home_id, 'away', m.away_id,
                'status', m.status, 'hg', m.data->7, 'ag', m.data->8,
                'pick', CASE WHEN k.fixture_id IS NULL THEN NULL ELSE pg_catalog.jsonb_build_array(k.home, k.away) END,
                'points', k.points,
                'model', CASE WHEN b.fixture_id IS NOT NULL THEN pg_catalog.to_jsonb(b.home::text || '-' || b.away::text)
                              WHEN k.fixture_id IS NOT NULL OR m.kickoff <= pg_catalog.now() THEN (m.data->16)::jsonb
                              ELSE NULL END,
                'model_points', b.points)
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            LEFT JOIN public.btm_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id
            LEFT JOIN public.btm_model b ON b.fixture_id = m.fixture_id
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_pick(p_fixture integer, p_home integer, p_away integer) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF p_home IS NULL OR p_away IS NULL OR p_home NOT BETWEEN 0 AND 20 OR p_away NOT BETWEEN 0 AND 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a valid score');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id IN (39, 40, 41, 42);
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff <= pg_catalog.now() THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'This match has kicked off');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    INSERT INTO public.btm_picks (user_id, fixture_id, home, away) VALUES (v_me, p_fixture, p_home, p_away)
    ON CONFLICT (user_id, fixture_id) DO NOTHING;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You have already picked this match');
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', pg_catalog.jsonb_build_array(p_home, p_away),
                                         'model', m.data->16);
END; $$;

-- The score game's own table (before the one leaderboard): the Premier League's rounds
CREATE OR REPLACE FUNCTION public.btm_table(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH entries AS (
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.points, t.exact, t.results, t.played
            FROM public.btm_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.comp = 39 AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.points DESC, r.exact DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id),
        model AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0) AS points,
                   pg_catalog.count(*) FILTER (WHERE b.points = 3) AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1) AS results,
                   pg_catalog.count(b.points) AS played
            FROM public.btm_model b
            WHERE b.season = v_season AND (p_round IS NULL OR (b.comp = 39 AND b.round = p_round)))
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points,
                                                                                       n.exact, n.results, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.points, n.exact, n.results, n.played, true)
                   FROM named n WHERE n.user_id = v_me),
            'model', (SELECT pg_catalog.jsonb_build_array(m.points, m.exact, m.results, m.played) FROM model m)));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    marked integer := 0;
BEGIN
    -- 1. Freeze the model's score of each match in the game that has kicked off
    INSERT INTO public.btm_model (fixture_id, season, comp, round, home, away)
    SELECT m.fixture_id, public.btm_season_of(m.kickoff), m.league_id,
           pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint,
           pg_catalog.split_part(m.data->>16, '-', 1)::smallint,
           pg_catalog.split_part(m.data->>16, '-', 2)::smallint
    FROM site.matches m
    WHERE m.league_id IN (39, 40, 41, 42) AND m.kickoff <= pg_catalog.now() AND m.kickoff > pg_catalog.now() - interval '30 days'
      -- the three new leagues from their first weekend in the game: nothing filled in afterwards
      AND (m.league_id = 39 OR m.kickoff >= '2026-12-12 00:00+00'::timestamptz)
      AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
      AND (m.data->>16) ~ '^\d+-\d+$'
    ON CONFLICT (fixture_id) DO NOTHING;

    -- 2. Mark the model's points for finished matches
    UPDATE public.btm_model b
    SET points = public.btm_points(b.home, b.away, (m.data->>7)::integer, (m.data->>8)::integer)
    FROM site.matches m
    WHERE b.points IS NULL AND m.fixture_id = b.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
      AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL;

    -- 3. Mark the players' picks for finished matches and add them, and the model's on the same
    -- matches, to the league's round and the season
    WITH scored AS (
        UPDATE public.btm_picks k
        SET points = public.btm_points(k.home, k.away, (m.data->>7)::integer, (m.data->>8)::integer)
        FROM site.matches m
        WHERE k.points IS NULL AND m.fixture_id = k.fixture_id AND m.status IN ('FT', 'AET', 'PEN')
          AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
        RETURNING k.user_id, k.fixture_id, k.points, public.btm_season_of(m.kickoff) AS season, m.league_id::smallint AS comp,
                  pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round),
    by_round AS (
        SELECT s.season, s.comp, s.round, s.user_id, pg_catalog.sum(s.points)::integer AS points,
               pg_catalog.count(*) FILTER (WHERE s.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE s.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS model_results
        FROM scored s LEFT JOIN public.btm_model b ON b.fixture_id = s.fixture_id
        GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_rounds AS t (season, comp, round, user_id, points, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (season, comp, round, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_seasons AS t (season, user_id, points, exact, results, played, model_exact, model_results)
        SELECT r.season, r.user_id, pg_catalog.sum(r.points), pg_catalog.sum(r.exact), pg_catalog.sum(r.results),
               pg_catalog.sum(r.played), pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET points = t.points + EXCLUDED.points,
            exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results, played = t.played + EXCLUDED.played,
            model_exact = t.model_exact + EXCLUDED.model_exact, model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO marked FROM scored;
    RETURN marked;
END; $$;

-- 3. Line-ups: the round, an XI, the scoring -------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_xi_round(integer);
CREATE OR REPLACE FUNCTION public.btm_xi_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    v_round integer := p_round;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    IF v_round IS NULL THEN
        -- as btm_round: the round holding the earliest unfinished match, among rounds of 5 or more
        SELECT r.round INTO v_round FROM (
            SELECT pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer AS round,
                   pg_catalog.count(*) AS n,
                   pg_catalog.min(m.kickoff) FILTER (WHERE (m.status IS NULL OR m.status NOT IN
                       ('FT', 'AET', 'PEN', 'PST', 'CANC', 'ABD', 'AWD', 'WO'))
                       AND m.kickoff > pg_catalog.now() - interval '1 day') AS first_open
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
            GROUP BY 1) r
        WHERE r.round IS NOT NULL AND r.n >= 5 AND r.first_open IS NOT NULL
        ORDER BY r.first_open LIMIT 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', v_round, 'comp', p_comp,
        'name', (SELECT p.display_name FROM public.btm_players p WHERE p.user_id = v_me),
        'matches', coalesce((
            SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
                'id', m.fixture_id, 'kickoff', m.kickoff, 'close', public.btm_xi_close(m.kickoff),
                'home', m.home_id, 'away', m.away_id, 'status', m.status,
                'sides', (SELECT pg_catalog.jsonb_object_agg(t.team_id::text, pg_catalog.jsonb_build_object(
                    'pick', public.btm_xi_named(k.players),
                    'formation', k.formation,
                    -- the model's XI only once picks have closed: frozen if the jobs have, else as it stands
                    'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()
                                  THEN public.btm_xi_named(coalesce(b.players,
                                       public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)))) END,
                    'started', b.started,
                    'mine', public.btm_xi_hits(k.players, b.started),
                    'model_points', b.points))
                    FROM (VALUES (m.home_id), (m.away_id)) t(team_id)
                    LEFT JOIN public.btm_xi_picks k ON k.user_id = v_me AND k.fixture_id = m.fixture_id AND k.team_id = t.team_id
                    LEFT JOIN public.btm_xi_model b ON b.fixture_id = m.fixture_id AND b.team_id = t.team_id))
                ORDER BY m.kickoff, m.fixture_id)
            FROM site.matches m
            WHERE m.league_id = p_comp AND public.btm_season_of(m.kickoff) = v_season
              AND pg_catalog.substring(m.data->>3, '(\d+)\s*$')::integer = v_round), '[]'::jsonb));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_pick(p_fixture integer, p_team integer, p_players integer[], p_formation text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    m site.matches;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    SELECT * INTO m FROM site.matches x WHERE x.fixture_id = p_fixture AND x.league_id IN (39, 40, 41, 42);
    IF NOT FOUND OR p_team IS NULL OR p_team NOT IN (m.home_id, m.away_id) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a team in the game');
    END IF;
    -- closed at the close, and for good once the model's XI has been frozen and shown (a match moved
    -- after its close doesn't reopen)
    IF public.btm_xi_close(m.kickoff) <= pg_catalog.now()
       OR EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = p_fixture AND b.team_id = p_team) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks for this match have closed');
    END IF;
    -- (a match with no round number is never scored, so it isn't offered)
    IF pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NULL THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a match in the game');
    END IF;
    IF m.kickoff > pg_catalog.now() + interval '14 days' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Picks open two weeks before kick-off');
    END IF;
    -- 11 different players, kept in the order given (their places in the formation)
    IF p_players IS NULL OR pg_catalog.cardinality(p_players) IS DISTINCT FROM 11
       OR pg_catalog.array_position(p_players, NULL) IS NOT NULL
       OR (SELECT pg_catalog.count(DISTINCT x) FROM pg_catalog.unnest(p_players) x) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick 11 different players');
    END IF;
    -- a formation: two to five lines of 1 to 6 players, 10 outfield players in all
    IF p_formation IS NOT NULL AND (p_formation !~ '^[1-6](-[1-6]){1,4}$'
       OR (SELECT pg_catalog.sum(x::integer) FROM pg_catalog.regexp_split_to_table(p_formation, '-') x) <> 10) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a formation');
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.team_squads s WHERE s.team_id = p_team AND s.player_id = ANY (p_players)) <> 11 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Pick players from the club''s squad');
    END IF;
    INSERT INTO public.btm_xi_picks AS k (user_id, fixture_id, team_id, players, formation)
    VALUES (v_me, p_fixture, p_team, p_players, p_formation)
    ON CONFLICT (user_id, fixture_id, team_id) DO UPDATE
        SET players = EXCLUDED.players, formation = EXCLUDED.formation, picked_at = pg_catalog.now();
    RETURN pg_catalog.jsonb_build_object('ok', true, 'pick', public.btm_xi_named(p_players), 'formation', p_formation);
END; $$;

-- The line-up game's own table (before the one leaderboard): the Premier League's rounds
CREATE OR REPLACE FUNCTION public.btm_xi_table(p_round integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    RETURN (
        WITH entries AS (
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = v_season
            UNION ALL
            SELECT t.user_id, t.margin, t.correct, t.model, t.played
            FROM public.btm_xi_rounds t WHERE p_round IS NOT NULL AND t.season = v_season AND t.comp = 39 AND t.round = p_round),
        named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.margin DESC, r.correct DESC) AS pos
            FROM entries r JOIN public.btm_players p ON p.user_id = r.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, beaten the model by, correct starters, the model's, XIs, is it me]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin,
                                                                                       n.correct, n.model, n.played, n.user_id = v_me)
                                                         ORDER BY n.pos, n.display_name)
                             FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.margin, n.correct, n.model, n.played, true)
                   FROM named n WHERE n.user_id = v_me)));
END; $$;

CREATE OR REPLACE FUNCTION public.btm_xi_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    added integer := 0;
BEGIN
    -- 1. Freeze the model's XI of each team in the game whose picks have closed
    INSERT INTO public.btm_xi_model (fixture_id, team_id, season, comp, round, players)
    SELECT x.fixture_id, x.team_id, x.season, x.comp, x.round, x.players FROM (
        SELECT m.fixture_id, t.team_id, public.btm_season_of(m.kickoff) AS season, m.league_id::smallint AS comp,
               pg_catalog.substring(m.data->>3, '(\d+)\s*$')::smallint AS round,
               public.btm_xi_model_now(m.fixture_id, t.team_id, public.btm_xi_close(m.kickoff)) AS players
        FROM site.matches m CROSS JOIN LATERAL (VALUES (m.home_id), (m.away_id)) t(team_id)
        WHERE m.league_id IN (39, 40, 41, 42) AND public.btm_xi_close(m.kickoff) <= pg_catalog.now()
          AND m.kickoff > pg_catalog.now() - interval '30 days'
          -- the three new leagues from their first weekend in the game: no XI from after the fact
          AND (m.league_id = 39 OR m.kickoff >= '2026-12-12 00:00+00'::timestamptz)
          AND (m.status IS NULL OR m.status NOT IN ('PST', 'TBD', 'CANC', 'ABD', 'AWD', 'WO'))
          AND pg_catalog.substring(m.data->>3, '(\d+)\s*$') IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_xi_model b WHERE b.fixture_id = m.fixture_id AND b.team_id = t.team_id)) x
    WHERE x.players IS NOT NULL
    ON CONFLICT (fixture_id, team_id) DO NOTHING;

    -- 2. Score each frozen team of a finished match and add its picks to the round and season:
    -- one statement, so a rerun finds nothing new
    WITH ready AS (
        SELECT b.fixture_id, b.team_id, public.btm_xi_started(b.fixture_id, b.team_id) AS ids
        FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE NOT b.scored AND m.status IN ('FT', 'AET', 'PEN')),
    marked AS (
        UPDATE public.btm_xi_model b
        SET started = r.ids, points = public.btm_xi_hits(b.players, r.ids), scored = true
        FROM ready r
        WHERE b.fixture_id = r.fixture_id AND b.team_id = r.team_id AND NOT b.scored AND r.ids IS NOT NULL
        RETURNING b.fixture_id, b.team_id, b.season, b.comp, b.round, b.started, b.points),
    picks AS (
        SELECT k.user_id, f.season, f.comp, f.round, f.team_id, public.btm_xi_hits(k.players, f.started) AS correct, f.points AS model
        FROM marked f JOIN public.btm_xi_picks k ON k.fixture_id = f.fixture_id AND k.team_id = f.team_id),
    by_round AS (
        SELECT p.season, p.comp, p.round, p.user_id, pg_catalog.sum(p.correct - p.model)::integer AS margin,
               pg_catalog.sum(p.correct)::integer AS correct, pg_catalog.sum(p.model)::integer AS model,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.array_agg(DISTINCT p.team_id ORDER BY p.team_id) AS teams
        FROM picks p GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_xi_rounds AS t (season, comp, round, user_id, margin, correct, model, played, teams)
        SELECT * FROM by_round
        ON CONFLICT (season, comp, round, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_xi_seasons AS t (season, user_id, margin, correct, model, played, teams)
        SELECT r.season, r.user_id, pg_catalog.sum(r.margin), pg_catalog.sum(r.correct), pg_catalog.sum(r.model),
               pg_catalog.sum(r.played),
               (SELECT coalesce(pg_catalog.array_agg(DISTINCT x ORDER BY x), '{}'::integer[])
                FROM by_round b2, pg_catalog.unnest(b2.teams) x WHERE b2.season = r.season AND b2.user_id = r.user_id)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (season, user_id) DO UPDATE SET margin = t.margin + EXCLUDED.margin,
            correct = t.correct + EXCLUDED.correct, model = t.model + EXCLUDED.model, played = t.played + EXCLUDED.played,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    -- (rounds and seasons run whether read or not: data-changing WITH parts always do)
    SELECT pg_catalog.count(*)::integer INTO added FROM marked;
    RETURN added;
END; $$;

-- 4. The bots play every league ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.btm_bot_score() RETURNS integer
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    n_scores integer := 0;
    n_xis integer := 0;
BEGIN
    -- 1. Score picks: every match the model's score has been marked for and the bots haven't had
    WITH fresh AS (
        INSERT INTO public.btm_bot_done (fixture_id)
        SELECT b.fixture_id FROM public.btm_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.points IS NOT NULL AND (m.data->>7) IS NOT NULL AND (m.data->>8) IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM public.btm_bot_done d WHERE d.fixture_id = b.fixture_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id),
    picks AS (
        SELECT bt.bot, b.season, b.comp, b.round,
               public.btm_points(p.home, p.away, (m.data->>7)::integer, (m.data->>8)::integer) AS points, b.points AS model
        FROM fresh f JOIN public.btm_model b ON b.fixture_id = f.fixture_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt CROSS JOIN LATERAL public.btm_bot_pick(bt.bot, f.fixture_id) p),
    by_round AS (
        SELECT k.bot, k.season, k.comp, k.round,
               pg_catalog.count(*) FILTER (WHERE k.points = 3)::integer AS exact,
               pg_catalog.count(*) FILTER (WHERE k.points >= 1)::integer AS results,
               pg_catalog.count(*)::integer AS played,
               pg_catalog.count(*) FILTER (WHERE k.model = 3)::integer AS model_exact,
               pg_catalog.count(*) FILTER (WHERE k.model >= 1)::integer AS model_results
        FROM picks k WHERE k.points IS NOT NULL GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, comp, round, exact, results, played, model_exact, model_results)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, comp, round) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, exact, results, played, model_exact, model_results)
        SELECT r.bot, r.season, pg_catalog.sum(r.exact), pg_catalog.sum(r.results), pg_catalog.sum(r.played),
               pg_catalog.sum(r.model_exact), pg_catalog.sum(r.model_results)
        FROM by_round r GROUP BY 1, 2
        ON CONFLICT (bot, season) DO UPDATE SET exact = t.exact + EXCLUDED.exact, results = t.results + EXCLUDED.results,
            played = t.played + EXCLUDED.played, model_exact = t.model_exact + EXCLUDED.model_exact,
            model_results = t.model_results + EXCLUDED.model_results
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_scores FROM fresh;

    -- 2. XIs: every team scored in the line-ups and not had by the bots
    WITH fresh AS (
        INSERT INTO public.btm_bot_xi_done (fixture_id, team_id)
        SELECT b.fixture_id, b.team_id FROM public.btm_xi_model b JOIN site.matches m ON m.fixture_id = b.fixture_id
        WHERE b.scored AND NOT EXISTS (SELECT 1 FROM public.btm_bot_xi_done d WHERE d.fixture_id = b.fixture_id AND d.team_id = b.team_id)
        ON CONFLICT DO NOTHING RETURNING fixture_id, team_id),
    picks AS (
        SELECT bt.bot, b.season, b.comp, b.round, b.team_id,
               public.btm_xi_hits(public.btm_bot_xi(bt.bot, f.fixture_id, f.team_id, m.kickoff), b.started) AS correct,
               b.points AS model
        FROM fresh f JOIN public.btm_xi_model b ON b.fixture_id = f.fixture_id AND b.team_id = f.team_id
        JOIN site.matches m ON m.fixture_id = f.fixture_id
        CROSS JOIN public.btm_bots bt),
    by_round AS (
        SELECT k.bot, k.season, k.comp, k.round, pg_catalog.sum(k.correct)::integer AS xi_correct, pg_catalog.count(*)::integer AS xi_played,
               pg_catalog.sum(k.model)::integer AS xi_model, pg_catalog.array_agg(DISTINCT k.team_id ORDER BY k.team_id) AS teams
        FROM picks k WHERE k.correct IS NOT NULL GROUP BY 1, 2, 3, 4),
    rounds AS (
        INSERT INTO public.btm_bot_rounds AS t (bot, season, comp, round, xi_correct, xi_played, xi_model, teams)
        SELECT * FROM by_round
        ON CONFLICT (bot, season, comp, round) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1),
    by_season AS (
        SELECT r.bot, r.season, pg_catalog.sum(r.xi_correct)::integer AS xi_correct, pg_catalog.sum(r.xi_played)::integer AS xi_played,
               pg_catalog.sum(r.xi_model)::integer AS xi_model
        FROM by_round r GROUP BY 1, 2),
    season_teams AS (
        SELECT r.bot, r.season, pg_catalog.array_agg(DISTINCT x ORDER BY x) AS teams
        FROM by_round r, pg_catalog.unnest(r.teams) x GROUP BY 1, 2),
    seasons AS (
        INSERT INTO public.btm_bot_seasons AS t (bot, season, xi_correct, xi_played, xi_model, teams)
        SELECT s.bot, s.season, s.xi_correct, s.xi_played, s.xi_model, coalesce(tt.teams, '{}'::integer[])
        FROM by_season s LEFT JOIN season_teams tt ON tt.bot = s.bot AND tt.season = s.season
        ON CONFLICT (bot, season) DO UPDATE SET xi_correct = t.xi_correct + EXCLUDED.xi_correct,
            xi_played = t.xi_played + EXCLUDED.xi_played, xi_model = t.xi_model + EXCLUDED.xi_model,
            teams = public.btm_team_union(t.teams, EXCLUDED.teams)
        RETURNING 1)
    SELECT pg_catalog.count(*)::integer INTO n_xis FROM fresh;
    RETURN n_scores + n_xis;
END; $$;

-- 5. The rating, with the bonus for leagues --------------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_rating(integer, integer, integer, integer, integer, integer, numeric, numeric, numeric);
CREATE OR REPLACE FUNCTION public.btm_rating(p_xi_correct integer, p_xi_played integer, p_results integer, p_exact integer,
                                             p_played integer, p_teams integer, p_leagues integer,
                                             p_px numeric, p_pr numeric, p_pe numeric)
RETURNS numeric LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    SELECT pg_catalog.round(100 * (
               (coalesce(p_xi_correct, 0) + 33 * p_px) / (11 * coalesce(p_xi_played, 0) + 33)
             + (coalesce(p_results, 0) + 10 * p_pr) / (coalesce(p_played, 0) + 10)
             + (coalesce(p_exact, 0) + 10 * p_pe) / (coalesce(p_played, 0) + 10)) / 3
             * (1 + LEAST(0.10, 0.01 * GREATEST(coalesce(p_teams, 0) - 1, 0))
                  + LEAST(0.06, 0.02 * GREATEST(coalesce(p_leagues, 0) - 1, 0))), 1);
$$;

-- The averages a season's (p_round null: every league) or a league's round's ratings are pulled
-- toward: the players' (the model's starting figures before anyone has played)
DROP FUNCTION IF EXISTS public.btm_board_avg(smallint, integer);
CREATE OR REPLACE FUNCTION public.btm_board_avg(p_season smallint, p_round integer, p_comp integer)
RETURNS TABLE (px numeric, pr numeric, pe numeric) LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.correct, t.played FROM public.btm_xi_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.correct, t.played FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    sc AS (
        SELECT t.exact, t.results, t.played FROM public.btm_seasons t WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.exact, t.results, t.played FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    -- the model's own accuracy in the same season or round, or the starting figures without it
    m AS (
        SELECT coalesce((SELECT pg_catalog.sum(b.points)::numeric / NULLIF(11 * pg_catalog.count(*), 0)
                         FROM public.btm_xi_model b WHERE b.scored AND b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.70) AS mx,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points >= 1)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.50) AS mr,
               coalesce((SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::numeric / NULLIF(pg_catalog.count(b.points), 0)
                         FROM public.btm_model b WHERE b.season = p_season
                           AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))), 0.10) AS me)
    -- the players' figures with the model's counted as 10 XIs and 50 score picks
    SELECT (coalesce((SELECT pg_catalog.sum(x.correct) FROM xi x), 0) + 110 * m.mx)
             / (11 * coalesce((SELECT pg_catalog.sum(x.played) FROM xi x), 0) + 110),
           (coalesce((SELECT pg_catalog.sum(s.results) FROM sc s), 0) + 50 * m.mr)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50),
           (coalesce((SELECT pg_catalog.sum(s.exact) FROM sc s), 0) + 50 * m.me)
             / (coalesce((SELECT pg_catalog.sum(s.played) FROM sc s), 0) + 50)
    FROM m;
$$;

-- Every player's figures and rating (no names): a season over every league (p_round null), or one
-- league's round. leagues: how many leagues the player has had a pick scored in
DROP FUNCTION IF EXISTS public.btm_board_rows(smallint, integer);
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer, p_comp integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer,
               leagues integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    WITH xi AS (
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.correct, t.model, t.played, t.teams FROM public.btm_xi_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    sc AS (
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_seasons t
        WHERE p_round IS NULL AND t.season = p_season
        UNION ALL
        SELECT t.user_id, t.exact, t.results, t.played, t.model_exact, t.model_results FROM public.btm_rounds t
        WHERE p_round IS NOT NULL AND t.season = p_season AND t.comp = p_comp AND t.round = p_round),
    lg AS (
        SELECT u.user_id, pg_catalog.count(DISTINCT u.comp)::integer AS n FROM (
            SELECT t.user_id, t.comp FROM public.btm_rounds t
            WHERE t.season = p_season AND t.played > 0 AND (p_round IS NULL OR (t.comp = p_comp AND t.round = p_round))
            UNION ALL
            SELECT t.user_id, t.comp FROM public.btm_xi_rounds t
            WHERE t.season = p_season AND t.played > 0 AND (p_round IS NULL OR (t.comp = p_comp AND t.round = p_round))) u
        GROUP BY 1),
    who AS (SELECT x.user_id FROM xi x UNION SELECT s.user_id FROM sc s)
    SELECT w.user_id,
           public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, pg_catalog.cardinality(x.teams),
                             coalesce(l.n, 1), a.px, a.pr, a.pe),
           coalesce(x.correct, 0), coalesce(x.played, 0), coalesce(x.model, 0),
           coalesce(s.exact, 0), coalesce(s.results, 0), coalesce(s.played, 0),
           coalesce(s.model_exact, 0), coalesce(s.model_results, 0),
           coalesce(pg_catalog.cardinality(x.teams), 0), coalesce(l.n, 1)
    FROM who w CROSS JOIN public.btm_board_avg(p_season, p_round, p_comp) a
    LEFT JOIN xi x ON x.user_id = w.user_id
    LEFT JOIN sc s ON s.user_id = w.user_id
    LEFT JOIN lg l ON l.user_id = w.user_id;
$$;

-- The Premier League's, as before, for the emails (a season is every league either way)
CREATE OR REPLACE FUNCTION public.btm_board_rows(p_season smallint, p_round integer)
RETURNS TABLE (user_id uuid, rating numeric, xi_correct integer, xi_played integer, xi_model integer,
               exact integer, results integer, played integer, model_exact integer, model_results integer, teams integer,
               leagues integer)
LANGUAGE sql STABLE SET search_path = '' AS $$
    SELECT * FROM public.btm_board_rows(p_season, p_round, 39);
$$;

-- 6. The leaderboard and the private leagues' tables -------------------------------------------------
DROP FUNCTION IF EXISTS public.btm_board(integer);
CREATE OR REPLACE FUNCTION public.btm_board(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    RETURN (
        WITH named AS (
            SELECT r.*, p.display_name,
                   pg_catalog.rank() OVER (ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC) AS pos
            FROM public.btm_board_rows(v_season, p_round, p_comp) r JOIN public.btm_players p ON p.user_id = r.user_id),
        mxi AS (
            SELECT coalesce(pg_catalog.sum(b.points), 0)::integer AS correct, pg_catalog.count(*)::integer AS played,
                   pg_catalog.count(DISTINCT b.team_id)::integer AS teams
            FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season
              AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))),
        msc AS (
            SELECT pg_catalog.count(*) FILTER (WHERE b.points = 3)::integer AS exact,
                   pg_catalog.count(*) FILTER (WHERE b.points >= 1)::integer AS results,
                   pg_catalog.count(b.points)::integer AS played
            FROM public.btm_model b WHERE b.season = v_season
              AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))),
        mlg AS (
            SELECT pg_catalog.count(DISTINCT u.comp)::integer AS n FROM (
                SELECT b.comp FROM public.btm_xi_model b WHERE b.scored AND b.season = v_season
                  AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))
                UNION ALL
                SELECT b.comp FROM public.btm_model b WHERE b.points IS NOT NULL AND b.season = v_season
                  AND (p_round IS NULL OR (b.comp = p_comp AND b.round = p_round))) u),
        bots AS (
            SELECT bt.name, bt.line, t.*
            FROM public.btm_bots bt JOIN (
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_seasons s WHERE p_round IS NULL AND s.season = v_season
                UNION ALL
                SELECT s.bot, s.exact, s.results, s.played, s.model_exact, s.model_results, s.xi_correct, s.xi_played, s.xi_model, s.teams
                FROM public.btm_bot_rounds s WHERE p_round IS NOT NULL AND s.season = v_season AND s.comp = p_comp AND s.round = p_round) t
              ON t.bot = bt.bot),
        blg AS (
            SELECT s.bot, pg_catalog.count(DISTINCT s.comp)::integer AS n FROM public.btm_bot_rounds s
            WHERE s.season = v_season AND (s.played > 0 OR s.xi_played > 0)
              AND (p_round IS NULL OR (s.comp = p_comp AND s.round = p_round))
            GROUP BY 1)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round, 'comp', p_comp,
            'players', (SELECT pg_catalog.count(*) FROM named),
            -- [position, name, rating, starters right, XIs, the model's starters on them, exact,
            --  right results, score picks, the model's exact, the model's results, teams, is it me, leagues]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me, n.leagues) ORDER BY n.pos, n.display_name)
                    FROM (SELECT * FROM named ORDER BY pos, display_name LIMIT 50) n), '[]'::jsonb),
            'me', (SELECT pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating, n.xi_correct, n.xi_played,
                        n.xi_model, n.exact, n.results, n.played, n.model_exact, n.model_results, n.teams, true, n.leagues)
                   FROM named n WHERE n.user_id = v_me),
            -- [starters right, XIs, exact, right results, matches, teams, rating, leagues]: the model is
            -- rated by the same formula and averages as everyone, and takes no place
            'model', (SELECT pg_catalog.jsonb_build_array(x.correct, x.played, s.exact, s.results, s.played, x.teams,
                          public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, x.teams, greatest(l.n, 1), a.px, a.pr, a.pe),
                          greatest(l.n, 1))
                      FROM mxi x, msc s, mlg l, public.btm_board_avg(v_season, p_round, p_comp) a),
            -- [name, line, rating, starters right, XIs, the model's starters on them, exact, right
            --  results, matches, the model's exact, the model's results, teams, leagues]: rated as players are
            'bots', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(b.name, b.line,
                        public.btm_rating(b.xi_correct, b.xi_played, b.results, b.exact, b.played, pg_catalog.cardinality(b.teams),
                                          coalesce(g.n, 1), a.px, a.pr, a.pe),
                        b.xi_correct, b.xi_played, b.xi_model, b.exact, b.results, b.played, b.model_exact, b.model_results,
                        pg_catalog.cardinality(b.teams), coalesce(g.n, 1)) ORDER BY b.name)
                    FROM bots b LEFT JOIN blg g ON g.bot = b.bot
                    CROSS JOIN public.btm_board_avg(v_season, p_round, p_comp) a), '[]'::jsonb)));
END; $$;

DROP FUNCTION IF EXISTS public.btm_league_table(bigint, integer);
CREATE OR REPLACE FUNCTION public.btm_league_table(p_league bigint, p_round integer DEFAULT NULL, p_comp integer DEFAULT 39) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_season smallint := public.btm_season_of(pg_catalog.now());
    l public.btm_leagues;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_comp_ok(p_comp) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league in the game');
    END IF;
    SELECT x.* INTO l FROM public.btm_leagues x
        JOIN public.btm_league_members m ON m.league_id = x.league_id AND m.user_id = v_me
        WHERE x.league_id = p_league;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Not a league you are in');
    END IF;
    RETURN (
        WITH members AS (
            SELECT m.user_id, p.display_name FROM public.btm_league_members m
            LEFT JOIN public.btm_players p ON p.user_id = m.user_id
            WHERE m.league_id = l.league_id),
        rows AS (
            SELECT r.* FROM public.btm_board_rows(v_season, p_round, p_comp) r
            WHERE r.user_id IN (SELECT w.user_id FROM members w)),
        named AS (
            SELECT w.user_id, coalesce(w.display_name, 'New player') AS display_name, r.rating,
                   coalesce(r.xi_correct, 0) AS xi_correct, coalesce(r.xi_played, 0) AS xi_played, coalesce(r.xi_model, 0) AS xi_model,
                   coalesce(r.exact, 0) AS exact, coalesce(r.results, 0) AS results, coalesce(r.played, 0) AS played,
                   coalesce(r.model_exact, 0) AS model_exact, coalesce(r.model_results, 0) AS model_results, coalesce(r.teams, 0) AS teams,
                   coalesce(r.leagues, 0) AS leagues,
                   CASE WHEN r.user_id IS NULL THEN NULL
                        ELSE pg_catalog.rank() OVER (ORDER BY r.user_id IS NULL, r.rating DESC, r.xi_correct DESC, r.results DESC) END AS pos
            FROM members w LEFT JOIN rows r ON r.user_id = w.user_id)
        SELECT pg_catalog.jsonb_build_object('ok', true, 'season', v_season, 'round', p_round, 'comp', p_comp,
            'league', l.league_id, 'name', l.name, 'code', l.code, 'mine', l.made_by IS NOT DISTINCT FROM v_me,
            'members', (SELECT pg_catalog.count(*) FROM named),
            -- as the board's rows: [position (null: no picks yet), name, rating, starters right, XIs,
            --  the model's starters on them, exact, right results, score picks, the model's exact,
            --  the model's results, teams, is it me, leagues]
            'top', coalesce((SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_array(n.pos, n.display_name, n.rating,
                        n.xi_correct, n.xi_played, n.xi_model, n.exact, n.results, n.played, n.model_exact,
                        n.model_results, n.teams, n.user_id = v_me, n.leagues) ORDER BY n.pos NULLS LAST, n.display_name)
                    FROM named n), '[]'::jsonb)));
END; $$;

-- 7. Who may call what --------------------------------------------------------------------------------
REVOKE ALL ON FUNCTION public.btm_comp_ok(integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_rating(integer, integer, integer, integer, integer, integer, integer, numeric, numeric, numeric) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board_rows(smallint, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_round(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_xi_round(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_board(integer, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_table(bigint, integer, integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION public.btm_comp_ok(integer), '
                'public.btm_rating(integer, integer, integer, integer, integer, integer, integer, numeric, numeric, numeric), '
                'public.btm_board_avg(smallint, integer, integer), public.btm_board_rows(smallint, integer, integer), '
                'public.btm_board_rows(smallint, integer) FROM %I', r);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_round(integer, integer), public.btm_xi_round(integer, integer),
            public.btm_board(integer, integer), public.btm_league_table(bigint, integer, integer) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.btm_round(integer, integer), public.btm_xi_round(integer, integer),
            public.btm_board(integer, integer), public.btm_league_table(bigint, integer, integer) TO authenticated;
    END IF;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';      -- the Data API sees the new arguments straight away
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
-- Repeatable. Applied 2026-12-14, to staging and to production.
-- A second pass of 20261214_snapshot_far_ahead_cleanup.sql (T-142, owner's yes 2026-12-14). The
-- first pass kept the earliest and one a week of the far-ahead snapshots for each model version,
-- and until 2026-11-25 every commit made a new version, so most fixtures' far-ahead rows were
-- spread over many versions and stayed. Nothing reads a far-ahead snapshot by version: P13 to
-- P19, the Model Change Tracker and the line-up record take the last snapshot before kickoff,
-- and P7 takes the earliest of each fixture whatever its version (experiments/prospective/
-- evaluate.py earliest_ahead). So this pass keeps, per fixture (and team) and kickoff time, the
-- earliest snapshot and the newest made in each week before kickoff, across versions.
--
-- As the first pass: only prospective rows made more than 14 days before kickoff are touched,
-- the guards are off inside this transaction only, a stop part way rolls everything back, and
-- the space is made reusable by autovacuum rather than given back to the disk. Run it when no
-- job is running, staging first. On production it deleted about 149k more match rows (856k to
-- 707k) and no line-up rows, whose versions had changed less often.
BEGIN;
SET LOCAL statement_timeout = 0;

ALTER TABLE match_prediction_snapshots DISABLE TRIGGER match_snapshots_guard;
DELETE FROM match_prediction_snapshots m
USING (
    SELECT snapshot_id FROM (
        SELECT snapshot_id,
               effective_at - greatest(created_at, captured_at) AS ahead,
               row_number() OVER (PARTITION BY fixture_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, effective_at,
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
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at
                                  ORDER BY greatest(created_at, captured_at), snapshot_id) AS first_n,
               row_number() OVER (PARTITION BY fixture_id, team_id, effective_at,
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

-- Repeatable. Applied 2026-12-17.
-- 2026-12-17: show each predicted starter's chance on Matches, including lower leagues.
-- The fifth XI field is the line-up model's probability (0..1), only for entitled
-- visitors before kickoff. Missing snapshots leave the predicted XI intact.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8,
                                      chances.probability)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       LEFT JOIN (
                           SELECT latest.team_id, (e.v->>'player')::integer AS player_id,
                                  (e.v->>'start_probability')::float8 AS probability
                           FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                                 FROM public.lineup_prediction_snapshots s
                                 JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                                 WHERE paid AND s.fixture_id = p_fixture AND s.source = 'prospective'
                                   AND f.kickoff > pg_catalog.now() AND s.effective_at = f.kickoff
                                 ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) latest
                           CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(latest.players) e(v)
                           WHERE (e.v->>'predicted_starter')::boolean
                       ) chances ON chances.team_id = pl.team_id AND chances.player_id = pl.player_id
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, CASE WHEN paid THEN coalesce(r.player_rank, p.current_rank)::float8 END)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', CASE WHEN paid THEN (e.v->>'player_rating')::float8 END)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Repeatable. Verified on staging and production 2026-12-18. One private plan per account and club.
BEGIN;

CREATE TABLE IF NOT EXISTS public.club_plans (
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    club_id integer NOT NULL CHECK (club_id > 0),
    plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object' AND octet_length(plan::text) <= 49152),
    revision uuid NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, club_id)
);
ALTER TABLE public.club_plans ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.club_plans FROM PUBLIC, anon, authenticated;

-- Without a club, return just the saved club IDs, most recently changed first.
CREATE OR REPLACE FUNCTION public.club_plan_get(p_club integer DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    me uuid := auth.uid();
BEGIN
    IF me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RAISE EXCEPTION 'Sign in first';
    END IF;
    IF p_club IS NULL THEN
        RETURN (SELECT coalesce(jsonb_agg(club_id ORDER BY changed_at DESC), '[]'::jsonb)
                FROM public.club_plans WHERE user_id = me AND plan <> '{}'::jsonb);
    END IF;
    RETURN coalesce((SELECT jsonb_build_object('plan', plan, 'revision', revision)
                     FROM public.club_plans WHERE user_id = me AND club_id = p_club),
                    '{"plan":{},"revision":null}'::jsonb);
END; $$;

-- Compare revisions so an old browser tab can't overwrite a newer edit. Repeating
-- the same request after a network failure is safe. Reset keeps just an empty plan.
CREATE OR REPLACE FUNCTION public.club_plan_save(p_club integer, p_plan jsonb, p_previous uuid, p_revision uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    me uuid := auth.uid();
    prior public.club_plans%ROWTYPE;
BEGIN
    IF me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RAISE EXCEPTION 'Sign in first';
    END IF;
    -- Planning is for subscribers (owner, 2026-12-22; applied 2026-12-22): the squad view stays free
    IF NOT site.entitled() THEN
        RAISE EXCEPTION 'Subscribers only';
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtext(me::text));
    SELECT * INTO prior FROM public.club_plans WHERE user_id = me AND club_id = p_club;
    IF FOUND THEN
        IF prior.revision = p_revision THEN RETURN prior.plan = p_plan; END IF;
        IF prior.revision IS DISTINCT FROM p_previous THEN RETURN false; END IF;
        UPDATE public.club_plans SET plan = p_plan, revision = p_revision, changed_at = now()
            WHERE user_id = me AND club_id = p_club;
    ELSE
        IF p_previous IS NOT NULL OR (SELECT count(*) FROM public.club_plans WHERE user_id = me) >= 500 THEN
            RETURN false;
        END IF;
        INSERT INTO public.club_plans(user_id, club_id, plan, revision) VALUES (me, p_club, p_plan, p_revision);
    END IF;
    RETURN true;
END; $$;

REVOKE ALL ON FUNCTION public.club_plan_get(integer), public.club_plan_save(integer,jsonb,uuid,uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.club_plan_get(integer), public.club_plan_save(integer,jsonb,uuid,uuid) TO authenticated;
COMMIT;
NOTIFY pgrst, 'reload schema';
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

-- Repeatable. Applied 2026-12-22.
-- Beat the Model: no rude names (owner's request, 2026-12-21). A rude display name had reached the
-- leaderboard: btm_set_name took any 3 to 20 letters or numbers. Now a name, or a private league's
-- name, is refused when it holds a rude word, and the display names already in use that do are
-- removed. A player's picks, XIs and totals belong to the account, not the name: removing the name
-- only takes the player off the tables until they choose another, and the page then asks for one.
-- Numbers on their own (69 and the like) are allowed.
--
--   btm_name_rude(p_name)   true when the name holds a rude word. The name is lowered, common
--                           letter swaps are undone (0 o, 1 i, 3 e, 4 a, 5 s, 7 t, @ a, $ s) and
--                           everything but letters dropped, then searched for the words below;
--                           short words that sit inside ordinary ones (Arsenal, Essex, Spice,
--                           Nazir, Shaggy) count only as a whole word of the name, and a few
--                           place names that hold a rude word (Scunthorpe, Penistone) are let through.
--   btm_set_name(p_name)    as before (20261130_btm_bots.sql), and refuses a rude name.
--   btm_league_create(p_name) as before (20261204_btm_leagues.sql), and refuses a rude name.
-- Cost: nothing stored; a few regular expressions on one short name a call.

CREATE OR REPLACE FUNCTION public.btm_name_rude(p_name text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    WITH n AS (
        SELECT pg_catalog.lower(coalesce(p_name, '')) AS raw),
    s AS (
        -- squashed: letter swaps undone, only letters kept, place names that hold a rude word taken out
        SELECT n.raw,
               pg_catalog.regexp_replace(
                   pg_catalog.regexp_replace(pg_catalog.translate(n.raw, '013457@$', 'oieastas'), '[^a-z]', '', 'g'),
                   'scunthorpe|penistone|clitheroe|fukushima|shiite|shiitake|cockermouth|shitterton|hancock|peacock|cockerel|cockburn|dickinson|dickson|dickens',
                   '', 'g') AS sq
        FROM n)
    SELECT s.sq ~ ('fu+c*k|fvck|fck|phuck|sh+i+t|cu+nt|kunt|twat|wank|bollock|bellend|nigger|nigga|faggot|fagot|retard|spastic|spaz'
                   || '|paedo|pedophil|paedophil|nonce|whore|slut|dildo|pussy|penis|vagina|minge|fanny|gash|muncher'
                   || '|jizz|spunk|cumshot|cumslut|knobhead|knobend|dickhead|cocksuck|cockhead|prick|bitch|bastard|arsehol|asshol'
                   || '|piss|bugger|tosser|slag|rapist|porn|hitler|rimjob|blowjob|handjob|titties|boobies|tranny|golliwog|gollywog')
        OR s.raw ~ ('(^|[^a-z])(paki|dick|cock|cum|tit|tits|ass|arse|sex|rape|anal|fag|fags|nob|knob|bum|shag|shagger'
                    || '|nazi|wog|chink|kike|spic|coon|dyke|homo|queer|lesbo|isis)([^a-z]|$)')
    FROM s;
$$;

CREATE OR REPLACE FUNCTION public.btm_set_name(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_name text := pg_catalog.btrim(p_name);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF v_name IS NULL OR v_name !~ '^[A-Za-z0-9][A-Za-z0-9 ._-]{1,18}[A-Za-z0-9._-]$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false,
            'error', '3 to 20 letters or numbers (spaces, dots, dashes and underscores allowed)');
    END IF;
    IF public.btm_name_rude(v_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name isn''t allowed: please choose another');
    END IF;
    IF EXISTS (SELECT 1 FROM public.btm_players p WHERE pg_catalog.lower(p.display_name) = pg_catalog.lower(v_name)
               AND p.user_id <> v_me)
       OR EXISTS (SELECT 1 FROM public.btm_bots b WHERE pg_catalog.lower(b.name) = pg_catalog.lower(v_name)) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
    END IF;
    INSERT INTO public.btm_players (user_id, display_name) VALUES (v_me, v_name)
    ON CONFLICT (user_id) DO UPDATE SET display_name = EXCLUDED.display_name;
    RETURN pg_catalog.jsonb_build_object('ok', true, 'name', v_name);
EXCEPTION WHEN unique_violation THEN
    RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name is taken');
END; $$;

CREATE OR REPLACE FUNCTION public.btm_league_create(p_name text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_code text;
    v_id bigint;
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'Sign in to play');
    END IF;
    IF NOT public.btm_league_name_ok(p_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'A name of 3 to 30 letters or numbers');
    END IF;
    IF public.btm_name_rude(p_name) THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'That name isn''t allowed: please choose another');
    END IF;
    PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(v_me::text, 0));
    IF (SELECT pg_catalog.count(*) FROM public.btm_league_members m WHERE m.user_id = v_me) >= 20 THEN
        RETURN pg_catalog.jsonb_build_object('ok', false, 'error', 'You can be in 20 leagues at most');
    END IF;
    LOOP
        -- 10 characters of A-Z and 0-9 from a random uuid's bytes (about 51 bits)
        SELECT pg_catalog.string_agg(pg_catalog.substr('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                   pg_catalog.get_byte(b.v, i) % 36 + 1, 1), '' ORDER BY i)
            INTO v_code
            FROM (SELECT pg_catalog.uuid_send(pg_catalog.gen_random_uuid()) AS v) b, pg_catalog.generate_series(0, 9) i;
        BEGIN
            INSERT INTO public.btm_leagues (code, name, made_by) VALUES (v_code, pg_catalog.btrim(p_name), v_me)
            RETURNING league_id INTO v_id;
            EXIT;
        EXCEPTION WHEN unique_violation THEN
            -- the same code drawn twice: draw again
        END;
    END LOOP;
    INSERT INTO public.btm_league_members (league_id, user_id) VALUES (v_id, v_me);
    RETURN pg_catalog.jsonb_build_object('ok', true, 'league', v_id, 'code', v_code);
END; $$;

-- The rude names already in use: removed, so those players choose again (their picks stay)
DELETE FROM public.btm_players p WHERE public.btm_name_rude(p.display_name);

REVOKE ALL ON FUNCTION public.btm_name_rude(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_set_name(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.btm_league_create(text) FROM PUBLIC;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.btm_name_rude(text), public.btm_set_name(text), public.btm_league_create(text) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION public.btm_name_rude(text) FROM authenticated;
        GRANT EXECUTE ON FUNCTION public.btm_set_name(text), public.btm_league_create(text) TO authenticated;
    END IF;
END; $$;

-- Repeatable. Applied to staging and production 2026-12-22.
-- Creator links (the owner's creator deal, 2026-12-10): a creator is paid only for results, so each
-- has a link of their own (thecornerfc.com/?ref=name) and the account that signs up from it keeps
-- that name. The site keeps the first creator's name a visitor arrives with in a cookie (fc_ref, 30
-- days); it goes with an email sign-up (raw_user_meta_data.ref, recorded here when the account is
-- made, whichever browser opens the confirmation link) and is claimed by a Google sign-up on its
-- first page back (referral_claim). Only a new account can take a name, and only once.
--
--   referrals       one row per account that signed up from a creator's link: the name, when it
--                   signed up, when its free trial started and when it first paid after the trial
--                   (filled from public.subscriptions as Stripe's webhook writes it).
--   referral_claim(p_ref)   the caller's account takes the name if it was made in the last hour and
--                   has none yet; true when it did. Signed-in callers only.
--   my_referral()   the caller's name or null, for Stripe's checkout metadata. Signed-in only.
--   creator_refs_report   per name: confirmed sign-ups, trials started, paid past the trial, still
--                   paying. For the owner, in the SQL editor: select * from creator_refs_report;
--                   Neither key can read it.
--
-- Size: about 80 bytes an account from a creator's link. Reads: each function reads one row by its
-- key; the trigger on subscriptions updates one row by its key. Leaving the site removes the row
-- (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.referrals (
    user_id uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    ref text NOT NULL CHECK (ref ~ '^[a-z0-9_-]{1,32}$'),
    signed_up_at timestamptz NOT NULL DEFAULT now(),
    trial_started_at timestamptz,
    paid_at timestamptz
);
CREATE INDEX IF NOT EXISTS referrals_ref_idx ON public.referrals (ref);
ALTER TABLE public.referrals ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.referrals FROM PUBLIC, anon, authenticated;

-- An email sign-up carries the name in its details: recorded as the account is made. Never stops a
-- sign-up: a name that isn't one is left out.
CREATE OR REPLACE FUNCTION public.referral_from_signup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_ref text := pg_catalog.lower(NEW.raw_user_meta_data->>'ref');
BEGIN
    IF v_ref ~ '^[a-z0-9_-]{1,32}$' THEN
        INSERT INTO public.referrals (user_id, ref, signed_up_at) VALUES (NEW.id, v_ref, NEW.created_at)
        ON CONFLICT (user_id) DO NOTHING;
    END IF;
    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    RETURN NEW;
END; $$;
REVOKE ALL ON FUNCTION public.referral_from_signup() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS referral_from_signup ON auth.users;
CREATE TRIGGER referral_from_signup AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.referral_from_signup();

-- A Google sign-up has no details of ours: the site claims the name on its first page back
CREATE OR REPLACE FUNCTION public.referral_claim(p_ref text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_ref text := pg_catalog.lower(p_ref);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false)
       OR v_ref IS NULL OR v_ref !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN false;
    END IF;
    INSERT INTO public.referrals (user_id, ref, signed_up_at)
    SELECT u.id, v_ref, u.created_at FROM auth.users u
    WHERE u.id = v_me AND u.created_at > pg_catalog.now() - interval '1 hour'
    ON CONFLICT (user_id) DO NOTHING;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.referral_claim(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.referral_claim(text) TO authenticated;

CREATE OR REPLACE FUNCTION public.my_referral() RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN (SELECT r.ref FROM public.referrals r WHERE r.user_id = auth.uid());
END; $$;
REVOKE ALL ON FUNCTION public.my_referral() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.my_referral() TO authenticated;

-- What Stripe's webhook writes to subscriptions moves the account on: 'trialing' is the free trial
-- started, and 'active' is the first payment after it taken (Stripe stays 'trialing' until then,
-- and a failed charge is 'past_due', not 'active')
CREATE OR REPLACE FUNCTION public.referral_progress() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NEW.status = 'trialing' THEN
        UPDATE public.referrals SET trial_started_at = coalesce(trial_started_at, pg_catalog.now())
        WHERE user_id = NEW.user_id AND trial_started_at IS NULL;
    ELSIF NEW.status = 'active' THEN
        UPDATE public.referrals SET trial_started_at = coalesce(trial_started_at, pg_catalog.now()),
                                    paid_at = coalesce(paid_at, pg_catalog.now())
        WHERE user_id = NEW.user_id AND paid_at IS NULL;
    END IF;
    RETURN NULL;
END; $$;
REVOKE ALL ON FUNCTION public.referral_progress() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS referral_progress ON public.subscriptions;
CREATE TRIGGER referral_progress AFTER INSERT OR UPDATE OF status ON public.subscriptions
    FOR EACH ROW EXECUTE FUNCTION public.referral_progress();

-- The owner's report: what each creator is owed is paid_past_trial (the deal: e.g. £10 each);
-- still_paying shows who has since cancelled or been refunded
CREATE OR REPLACE VIEW public.creator_refs_report WITH (security_invoker = true) AS
SELECT r.ref,
       pg_catalog.count(*) FILTER (WHERE u.email_confirmed_at IS NOT NULL) AS sign_ups,
       pg_catalog.count(r.trial_started_at) AS trials_started,
       pg_catalog.count(r.paid_at) AS paid_past_trial,
       pg_catalog.count(*) FILTER (WHERE r.paid_at IS NOT NULL AND s.status = 'active') AS still_paying,
       pg_catalog.min(r.signed_up_at) AS first_sign_up,
       pg_catalog.max(r.signed_up_at) AS last_sign_up
FROM public.referrals r
JOIN auth.users u ON u.id = r.user_id
LEFT JOIN public.subscriptions s ON s.user_id = r.user_id
GROUP BY r.ref;
REVOKE ALL ON public.creator_refs_report FROM PUBLIC, anon, authenticated;

COMMIT;
NOTIFY pgrst, 'reload schema';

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

-- Repeatable. Applied to staging and production 2026-12-22.
-- One predicted XI free each Premier League round (owner, 2026-12-22: give one XI away each round so
-- a visitor can try the line-ups before the trial). The free match is the round's biggest: of the
-- next Premier League round's matches still to kick off that have a predicted XI for both clubs, the
-- one whose two predicted elevens have the highest average player rank added together (ties: the
-- earlier kick-off, then the lower fixture id). It changes only as the predicted elevens change.
--   site.free_lineup_fixture()  that match's fixture id, or null (no round with predictions ahead)
--   site_free_xi()              {"fixture": id or null}, for the page to know which match is free
--   site_lineups(fixture)       as before, with "locked": false and the XI for that one match too
-- Cost: two small reads of fixtures and predicted_lineups (one round, about 220 rows), only when a
-- visitor who isn't entitled asks for a match not yet kicked off, and once per 10 minutes for the page.
-- site_lineups is 20261217's (each starter's chance) with the free match added. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION site.free_lineup_fixture() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    WITH nxt AS (
        SELECT f.season, f.round FROM public.fixtures f
        WHERE f.league_id = 39 AND f.kickoff > pg_catalog.now()
          AND EXISTS (SELECT 1 FROM public.predicted_lineups pl WHERE pl.fixture_id = f.fixture_id)
        ORDER BY f.kickoff, f.fixture_id LIMIT 1),
    round_matches AS (
        SELECT f.fixture_id, f.kickoff FROM public.fixtures f JOIN nxt ON f.season = nxt.season AND f.round IS NOT DISTINCT FROM nxt.round
        WHERE f.league_id = 39 AND f.kickoff > pg_catalog.now()),
    sides AS (
        SELECT pl.fixture_id, pl.team_id, pg_catalog.avg(pl.player_rank) AS strength
        FROM public.predicted_lineups pl JOIN round_matches rm ON rm.fixture_id = pl.fixture_id
        GROUP BY pl.fixture_id, pl.team_id)
    SELECT rm.fixture_id FROM round_matches rm JOIN sides s ON s.fixture_id = rm.fixture_id
    GROUP BY rm.fixture_id, rm.kickoff
    HAVING pg_catalog.count(*) = 2
    ORDER BY pg_catalog.sum(coalesce(s.strength, 0)) DESC, rm.kickoff, rm.fixture_id
    LIMIT 1
$$;
REVOKE ALL ON FUNCTION site.free_lineup_fixture() FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.site_free_xi() RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN pg_catalog.json_build_object('fixture', site.free_lineup_fixture());
END; $$;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
BEGIN
    -- ... and one match a Premier League round is free for everyone (site.free_lineup_fixture);
    -- the ranks in a played match's line-ups (paid) stay the entitled's
    IF NOT whole THEN
        whole := p_fixture IS NOT DISTINCT FROM site.free_lineup_fixture();
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8,
                                      chances.probability)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       LEFT JOIN (
                           SELECT latest.team_id, (e.v->>'player')::integer AS player_id,
                                  (e.v->>'start_probability')::float8 AS probability
                           FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                                 FROM public.lineup_prediction_snapshots s
                                 JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                                 WHERE paid AND s.fixture_id = p_fixture AND s.source = 'prospective'
                                   AND f.kickoff > pg_catalog.now() AND s.effective_at = f.kickoff
                                 ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) latest
                           CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(latest.players) e(v)
                           WHERE (e.v->>'predicted_starter')::boolean
                       ) chances ON chances.team_id = pl.team_id AND chances.player_id = pl.player_id
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, CASE WHEN paid THEN coalesce(r.player_rank, p.current_rank)::float8 END)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', CASE WHEN paid THEN (e.v->>'player_rating')::float8 END)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_free_xi() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('REVOKE ALL ON FUNCTION site.free_lineup_fixture() FROM %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_free_xi() TO %I', r);
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Repeatable. Applied to staging and production 2026-12-22.
-- Two things for the free marketing push (2026-12-22):
--
-- 1. The deadline-day email list: anyone, signed in or not, can leave an email address on the home
--    page, Predicted line-ups or Beat the Model to be sent two free predicted XIs about 24 hours
--    before each FPL deadline. Double opt-in (UK PECR/GDPR): an address gets nothing but one
--    confirmation email until its link is pressed, and every email carries an unsubscribe link.
--
--      xi_email_list    one row an address: its token (the confirm and unsubscribe links), where the
--                       visitor came from (src), when it joined, was sent its confirmation, confirmed
--                       and unsubscribed. An unsubscribed row is kept so the address isn't emailed
--                       again; it is deleted on a removal request (thecornerfc/privacy).
--      xi_email_sends   one row an email sent: the confirmation ('confirm') or a round's XIs
--                       ('2026-17'). The job counts these in the emails' shared daily cap.
--      xi_list_join(p_email, p_src)   signed out: puts an address on the list as waiting. Answers
--                       the same whatever happened, so the box can't tell anyone who is on it, and
--                       stops taking addresses past 30 an hour or 200 a day.
--      xi_list_confirm(p_token)   signed out: the confirmation link's button. True when confirmed.
--      xi_list_stop(p_token)      signed out: the unsubscribe button (/email/stop?k=xi).
--
-- 2. Where visitors come from (?src= on a link, beside the creator links' ?ref=): the site keeps the
--    first src a visitor arrives with in a cookie (fc_src, 30 days), counts the landing once, and the
--    account made from that browser keeps it.
--
--      site_src_visits  visits a day by src (only tagged landings; the rest are "direct").
--      src_landing(p_src)   signed out: counts one tagged landing for today.
--      account_sources  one row an account that arrived with a src: the src and when it signed up.
--                       Filled from an email sign-up's details (raw_user_meta_data.src) by a trigger,
--                       or claimed by a Google sign-up on its first page back (source_claim).
--      source_claim(p_src)  signed in: the caller's account takes the src if it was made in the last
--                       hour and has none yet.
--
-- The job (thecornerfc/pipeline/xi_email.py) and the owner's report read these as the database owner.
-- Size: about 150 bytes an address, 60 a send, 40 a src a day, 80 an account with a src. Reads: each
-- function touches one row by its key, or counts the last day's rows by an index. Leaving the site
-- removes the account's row (ON DELETE CASCADE). Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.xi_email_list (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email           text NOT NULL UNIQUE CHECK (email = pg_catalog.lower(email) AND pg_catalog.length(email) <= 254),
    token           uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    src             text CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    created_at      timestamptz NOT NULL DEFAULT pg_catalog.now(),
    confirm_sent_at timestamptz,
    confirmed_at    timestamptz,
    unsubscribed_at timestamptz
);
CREATE INDEX IF NOT EXISTS xi_email_list_created_idx ON public.xi_email_list (created_at);
ALTER TABLE public.xi_email_list ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.xi_email_list FROM PUBLIC, anon, authenticated;

CREATE TABLE IF NOT EXISTS public.xi_email_sends (
    list_id bigint NOT NULL REFERENCES public.xi_email_list (id) ON DELETE CASCADE,
    what    text NOT NULL CHECK (what = 'confirm' OR what ~ '^[0-9]{4}-[0-9]{1,2}$'),
    sent_at timestamptz NOT NULL DEFAULT pg_catalog.now(),
    PRIMARY KEY (list_id, what)
);
CREATE INDEX IF NOT EXISTS xi_email_sends_sent_idx ON public.xi_email_sends (sent_at);
ALTER TABLE public.xi_email_sends ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.xi_email_sends FROM PUBLIC, anon, authenticated;

-- A new address waits for its confirmation. One already confirmed is left alone; one that
-- unsubscribed over a day ago, or waited over a week without a confirmation, starts again (with a
-- new token, so an old link does nothing).
CREATE OR REPLACE FUNCTION public.xi_list_join(p_email text, p_src text DEFAULT NULL) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_email text := pg_catalog.lower(pg_catalog.btrim(p_email));
    v_src text := pg_catalog.lower(p_src);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_email IS NULL OR pg_catalog.length(v_email) > 254
       OR v_email !~ '^[^@[:space:]]+@[^@[:space:]]+\.[a-z]{2,}$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    IF v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        v_src := NULL;
    END IF;
    IF (SELECT pg_catalog.count(*) FROM public.xi_email_list l WHERE l.created_at > pg_catalog.now() - interval '1 hour') >= 30
       OR (SELECT pg_catalog.count(*) FROM public.xi_email_list l WHERE l.created_at > pg_catalog.now() - interval '1 day') >= 200 THEN
        RETURN pg_catalog.jsonb_build_object('ok', true);
    END IF;
    INSERT INTO public.xi_email_list AS l (email, src) VALUES (v_email, v_src)
    ON CONFLICT (email) DO UPDATE
        SET token = pg_catalog.gen_random_uuid(), created_at = pg_catalog.now(), confirm_sent_at = NULL,
            confirmed_at = NULL, unsubscribed_at = NULL, src = coalesce(EXCLUDED.src, l.src)
        WHERE (l.unsubscribed_at IS NOT NULL AND l.unsubscribed_at < pg_catalog.now() - interval '1 day')
           OR (l.confirmed_at IS NULL AND l.unsubscribed_at IS NULL AND l.created_at < pg_catalog.now() - interval '7 days');
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_join(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_join(text, text) TO anon, authenticated;

-- Only an address that was sent its confirmation can confirm, and not after unsubscribing
CREATE OR REPLACE FUNCTION public.xi_list_confirm(p_token uuid) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NULL THEN
        RETURN false;
    END IF;
    UPDATE public.xi_email_list l SET confirmed_at = coalesce(l.confirmed_at, pg_catalog.now())
    WHERE l.token = p_token AND l.confirm_sent_at IS NOT NULL AND l.unsubscribed_at IS NULL;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_confirm(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_confirm(uuid) TO anon, authenticated;

CREATE OR REPLACE FUNCTION public.xi_list_stop(p_token uuid) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF p_token IS NOT NULL THEN
        UPDATE public.xi_email_list l SET unsubscribed_at = pg_catalog.now()
        WHERE l.token = p_token AND l.unsubscribed_at IS NULL;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.xi_list_stop(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.xi_list_stop(uuid) TO anon, authenticated;

CREATE TABLE IF NOT EXISTS public.site_src_visits (
    day    date NOT NULL,
    src    text NOT NULL CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    visits integer NOT NULL DEFAULT 0,
    PRIMARY KEY (day, src)
);
ALTER TABLE public.site_src_visits ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.site_src_visits FROM PUBLIC, anon, authenticated;

-- One tagged landing (the site calls it once a browser, when it sets the cookie). At most 50
-- different srcs a day, so made-up values can't fill the table.
CREATE OR REPLACE FUNCTION public.src_landing(p_src text) RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_src text := pg_catalog.lower(p_src);
    v_day date := (pg_catalog.now() AT TIME ZONE 'UTC')::date;
BEGIN
    IF v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN pg_catalog.jsonb_build_object('ok', false);
    END IF;
    UPDATE public.site_src_visits s SET visits = s.visits + 1 WHERE s.day = v_day AND s.src = v_src;
    IF NOT FOUND AND (SELECT pg_catalog.count(*) FROM public.site_src_visits s WHERE s.day = v_day) < 50 THEN
        INSERT INTO public.site_src_visits AS s (day, src, visits) VALUES (v_day, v_src, 1)
        ON CONFLICT (day, src) DO UPDATE SET visits = s.visits + 1;
    END IF;
    RETURN pg_catalog.jsonb_build_object('ok', true);
END; $$;
REVOKE ALL ON FUNCTION public.src_landing(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.src_landing(text) TO anon, authenticated;

CREATE TABLE IF NOT EXISTS public.account_sources (
    user_id      uuid PRIMARY KEY REFERENCES auth.users (id) ON DELETE CASCADE,
    src          text NOT NULL CHECK (src ~ '^[a-z0-9_-]{1,32}$'),
    signed_up_at timestamptz NOT NULL DEFAULT pg_catalog.now()
);
CREATE INDEX IF NOT EXISTS account_sources_src_idx ON public.account_sources (src);
ALTER TABLE public.account_sources ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.account_sources FROM PUBLIC, anon, authenticated;

-- An email sign-up carries the src in its details. Never stops a sign-up.
CREATE OR REPLACE FUNCTION public.source_from_signup() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_src text := pg_catalog.lower(NEW.raw_user_meta_data->>'src');
BEGIN
    IF v_src ~ '^[a-z0-9_-]{1,32}$' THEN
        INSERT INTO public.account_sources (user_id, src, signed_up_at) VALUES (NEW.id, v_src, NEW.created_at)
        ON CONFLICT (user_id) DO NOTHING;
    END IF;
    RETURN NEW;
EXCEPTION WHEN OTHERS THEN
    RETURN NEW;
END; $$;
REVOKE ALL ON FUNCTION public.source_from_signup() FROM PUBLIC, anon, authenticated;
DROP TRIGGER IF EXISTS source_from_signup ON auth.users;
CREATE TRIGGER source_from_signup AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.source_from_signup();

CREATE OR REPLACE FUNCTION public.source_claim(p_src text) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    v_me uuid := auth.uid();
    v_src text := pg_catalog.lower(p_src);
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    IF v_me IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false)
       OR v_src IS NULL OR v_src !~ '^[a-z0-9_-]{1,32}$' THEN
        RETURN false;
    END IF;
    INSERT INTO public.account_sources (user_id, src, signed_up_at)
    SELECT u.id, v_src, u.created_at FROM auth.users u
    WHERE u.id = v_me AND u.created_at > pg_catalog.now() - interval '1 hour'
    ON CONFLICT (user_id) DO NOTHING;
    RETURN FOUND;
END; $$;
REVOKE ALL ON FUNCTION public.source_claim(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.source_claim(text) TO authenticated;

COMMIT;
NOTIFY pgrst, 'reload schema';

-- db/migrations/20261223_fantasy_points_signed_out.sql
-- Repeatable. NOT YET APPLIED (write the date here once it has been).
-- Fantasy points and the Transfer planner without an account (owner's decision 2026-12-23): the
-- 'fpl_predictions' document (each Premier League player's expected points) may now be read by a
-- signed-out visitor too, through the site's public key. It replaces the check in
-- 20261123_fantasy_points_public.sql, which let only signed-in accounts read it. Nothing else is
-- opened: the owner's team, the lock-ins and the Fantasy EFL predictions stay behind fpl_owner_data,
-- and the table (fpl_owner_docs) itself still can't be read by either role.
--
--   fantasy_points_stamp()   {ok, updated_at}. About 100 bytes: the site asks it at most once a
--                            minute for every signed-out visitor together, and per signed-in one.
--   fantasy_points_doc()     {ok, updated_at, doc}. About 1 MB: the site keeps one copy for
--                            everyone, asked for once a night after the export, and after a restart.
--
-- No table changes, nothing stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.fantasy_points_stamp() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN pg_catalog.jsonb_build_object('ok', true,
        'updated_at', (SELECT d.updated_at FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'));
END; $$;

CREATE OR REPLACE FUNCTION public.fantasy_points_doc() RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "private, no-store"}]', true);
    RETURN coalesce((SELECT pg_catalog.jsonb_build_object('ok', true, 'updated_at', d.updated_at, 'doc', d.doc)
                     FROM public.fpl_owner_docs d WHERE d.name = 'fpl_predictions'),
                    pg_catalog.jsonb_build_object('ok', true, 'updated_at', null, 'doc', null));
END; $$;

REVOKE ALL ON FUNCTION public.fantasy_points_stamp() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.fantasy_points_doc() FROM PUBLIC;
DO $$
DECLARE r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format('GRANT EXECUTE ON FUNCTION public.fantasy_points_stamp() TO %I', r);
            EXECUTE pg_catalog.format('GRANT EXECUTE ON FUNCTION public.fantasy_points_doc() TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;
NOTIFY pgrst, 'reload schema';

-- Repeatable. Applied to staging and production 2026-12-24.
-- The age each club's squad list gives a player (/players/squads, fetched every night already), kept
-- because API-Football has no usable birth date for many academy and non-league players: without one
-- the Club Planner can't tell whether he counts on a squad list (owner's decision 2026-12-24). Only
-- the export reads it (export_birth_years); no rating or prediction does. The jobs run with or
-- without the column, so it can be applied before or after the code that fills it. No new rows, no
-- API calls, about 2 bytes a player. The table stays shut to the public key (row level security on).
-- Also in db/schema.sql.
ALTER TABLE public.team_squads ADD COLUMN IF NOT EXISTS age smallint;

-- Repeatable. Applied to staging and production 2026-12-29.
-- The round's free match shows all 22 Abilities (owner, 2026-12-29: "open all 22 ratings in the free
-- match"). The page had shown visitors the rank over a player's last 20 games there, which isn't the
-- number on his own page (98 against 90); with that gone, anyone outside the free players had none.
--   site_lineups(fixture)  as 20261222's, with one more key, "ability": {player: number} for the one free
--                          match (site.free_lineup_fixture) when the visitor isn't entitled, else null.
--                          One number each, for the position he is picked in: his other ranks, his page
--                          and every other match stay the subscribers'.
-- The site works with or without it (without: a dash for each player outside the free ones), so it can
-- be applied before or after the site's release.
-- Cost: 22 rows of site.players by their key, only for the free match and a visitor who isn't entitled
-- (the page keeps the signed-out answer 10 minutes). Nothing stored. Also in db/schema.sql.
BEGIN;

CREATE OR REPLACE FUNCTION public.site_lineups(p_fixture integer) RETURNS public."application/json"
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = '' AS $$
DECLARE
    -- the predicted XI of a match that hasn't kicked off is for the entitled (whole), and so is
    -- each player's rank in the line-ups of one that has (paid)
    paid boolean := site.entitled();
    whole boolean := paid
        OR coalesce((SELECT f.kickoff <= pg_catalog.now() FROM public.fixtures f WHERE f.fixture_id = p_fixture), true);
    free boolean := false;
BEGIN
    -- ... and one match a Premier League round is free for everyone (site.free_lineup_fixture);
    -- the ranks in a played match's line-ups (paid) stay the entitled's
    IF NOT whole THEN
        free := p_fixture IS NOT DISTINCT FROM site.free_lineup_fixture();
        whole := free;
    END IF;
    PERFORM pg_catalog.set_config('response.headers', '[{"Cache-Control": "no-cache"}]', true);
    RETURN (
        -- each position's role group (models/positions.py GROUPS), and the group beside it
        WITH groups(role, grp, near) AS (VALUES
            ('GK','GK',NULL), ('CB','CB',NULL), ('LB','FB','WB'), ('RB','FB','WB'), ('LWB','WB','FB'), ('RWB','WB','FB'),
            ('DM','DM',NULL), ('CM','CM',NULL), ('AM','AM',NULL), ('LW','W',NULL), ('RW','W',NULL), ('LM','W',NULL), ('RM','W',NULL), ('ST','ST',NULL))
        SELECT pg_catalog.json_build_object(
            'id', p_fixture,
            -- the predicted XI, in team-sheet order: keeper, defence right to left, midfield, attack
            'locked', NOT whole,
            'xi', CASE WHEN whole THEN (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT pl.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(pl.player_id, p.name, pl.position, pl.player_rank::float8,
                                      chances.probability)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, pl.position), 99),
                                           coalesce(pl.player_rank, 0) DESC, pl.player_id) AS players
                       FROM public.predicted_lineups pl JOIN public.players p USING (player_id)
                       LEFT JOIN (
                           SELECT latest.team_id, (e.v->>'player')::integer AS player_id,
                                  (e.v->>'start_probability')::float8 AS probability
                           FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                                 FROM public.lineup_prediction_snapshots s
                                 JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                                 WHERE paid AND s.fixture_id = p_fixture AND s.source = 'prospective'
                                   AND f.kickoff > pg_catalog.now() AND s.effective_at = f.kickoff
                                 ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) latest
                           CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(latest.players) e(v)
                           WHERE (e.v->>'predicted_starter')::boolean
                       ) chances ON chances.team_id = pl.team_id AND chances.player_id = pl.player_id
                       WHERE pl.fixture_id = p_fixture GROUP BY pl.team_id) t) END,
            -- the free match, for a visitor who isn't entitled: each predicted starter's Ability in the
            -- position he is picked in, as a subscriber sees it (Lineups.RankIn on the site: his rank in
            -- that position or the full-back/wing-back one beside it when he plays there, else his Ability)
            'ability', CASE WHEN free THEN (SELECT pg_catalog.json_object_agg(pl.player_id, coalesce(
                           CASE WHEN EXISTS (SELECT 1 FROM groups g WHERE g.role = ANY (sp.plays) AND g.grp IN (slot.grp, slot.near))
                                THEN coalesce((sp.pos_ranks->>slot.grp)::float8, (sp.pos_ranks->>slot.near)::float8) END,
                           (sp.data->>3)::float8))
                       FROM public.predicted_lineups pl
                       JOIN site.players sp ON sp.player_id = pl.player_id
                       LEFT JOIN groups slot ON slot.role = pl.position
                       WHERE pl.fixture_id = p_fixture) END,
            -- the XI that started a finished match on the site, each player with his rank going into it
            'actual', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT x.team_id, pg_catalog.json_agg(
                                  pg_catalog.json_build_array(x.player_id, p.name, x.role, CASE WHEN paid THEN coalesce(r.player_rank, p.current_rank)::float8 END)
                                  ORDER BY coalesce(pg_catalog.array_position(roles.sheet, x.role), 99),
                                           coalesce(r.player_rank, p.current_rank, 0) DESC, x.player_id) AS players
                       FROM (SELECT DISTINCT ON (s.team_id, s.player_id) s.team_id, s.player_id, s.role
                             FROM (SELECT fp.team_id, fp.player_id,
                                          coalesce(fp.role, CASE fp.position WHEN 'G' THEN 'GK' WHEN 'D' THEN 'CB'
                                                                             WHEN 'M' THEN 'CM' WHEN 'F' THEN 'ST' END) AS role, 1 AS src
                                   FROM public.fixture_players fp WHERE fp.fixture_id = p_fixture AND fp.started
                                   UNION ALL
                                   SELECT fl.team_id, fl.player_id, fl.role, 2 FROM public.fixture_lineups fl WHERE fl.fixture_id = p_fixture) s
                             ORDER BY s.team_id, s.player_id, s.src) x
                       JOIN public.fixtures f ON f.fixture_id = p_fixture
                       JOIN public.players p ON p.player_id = x.player_id
                       LEFT JOIN public.fixture_player_ranks r ON r.fixture_id = p_fixture AND r.player_id = x.player_id
                       WHERE f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                       GROUP BY x.team_id) t),
            -- the XI the model predicted for it: its last capture before the team sheet was first seen
            'prematch', (SELECT pg_catalog.json_object_agg(t.team_id, t.players) FROM (
                       SELECT s.team_id, (SELECT pg_catalog.json_agg(pg_catalog.json_build_array(
                                                     (e.v->>'player')::int, coalesce(n.name, ''), e.v->>'role', CASE WHEN paid THEN (e.v->>'player_rating')::float8 END)
                                                 ORDER BY e.i)
                                          FROM pg_catalog.jsonb_array_elements(s.players) WITH ORDINALITY e(v, i)
                                          LEFT JOIN public.players n ON n.player_id = (e.v->>'player')::int
                                          WHERE (e.v->>'predicted_starter')::boolean) AS players
                       FROM (SELECT DISTINCT ON (s.team_id) s.team_id, s.players
                             FROM public.lineup_prediction_snapshots s JOIN public.fixtures f ON f.fixture_id = s.fixture_id
                             WHERE s.fixture_id = p_fixture AND s.source = 'prospective'
                               AND f.status_short IN ('FT', 'AET', 'PEN') AND f.kickoff > pg_catalog.now() - interval '21 days'
                               AND s.captured_at < coalesce((SELECT min(o.captured_at) FROM public.official_lineup_snapshots o
                                                             WHERE o.fixture_id = s.fixture_id AND o.team_id = s.team_id
                                                               AND o.effective_at = s.effective_at), 'infinity'::timestamptz)
                             ORDER BY s.team_id, s.captured_at DESC, s.snapshot_id DESC) s) t
                       WHERE t.players IS NOT NULL))
        FROM (SELECT ARRAY['GK','RB','RWB','CB','LB','LWB','DM','CM','RM','LM','AM','RW','LW','ST'] AS sheet) roles
    );
END; $$;

REVOKE ALL ON FUNCTION public.site_lineups(integer) FROM PUBLIC;
DO $$ DECLARE r text; BEGIN
    FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=r) THEN
            EXECUTE format('GRANT EXECUTE ON FUNCTION public.site_lineups(integer) TO %I', r);
        END IF;
    END LOOP;
END; $$;

COMMIT;

NOTIFY pgrst, 'reload schema';

-- Repeatable. Not yet applied.
-- Player match stats from 29 more leagues, kept apart from fixture_players (owner, 2026-12-29: "build the
-- 29 leagues download"). The ranks read every row of fixture_players, so these wait in a table of their
-- own, which no model and no page reads, until a test says they help.
--   other_fixture_players          the same columns as fixture_players
--   other_fixture_players_fetched  the matches asked for, so a run carries on where the last one stopped
--                                  and a match the feed has no players for isn't asked for again
-- Filled by the "Other leagues' players" workflow (python -m thecornerfc sync other_players), which has to
-- be on main first; without these tables it does nothing.
-- Cost: about 52,000 matches and 1.5 million rows, about 250 MB once (the database is at 4.9 GB of the
-- 8 GB in the plan), and about 2,600 API calls once, inside the plan. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.other_fixture_players (LIKE public.fixture_players INCLUDING DEFAULTS);
CREATE UNIQUE INDEX IF NOT EXISTS other_fixture_players_key ON public.other_fixture_players (fixture_id, player_id);
CREATE TABLE IF NOT EXISTS public.other_fixture_players_fetched (
    fixture_id integer PRIMARY KEY,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.other_fixture_players ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.other_fixture_players_fetched ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.other_fixture_players, public.other_fixture_players_fetched FROM anon, authenticated;

-- the owner's own read-only role, for testing on this data
DROP POLICY IF EXISTS other_fixture_players_local ON public.other_fixture_players;
DROP POLICY IF EXISTS other_fixture_players_fetched_local ON public.other_fixture_players_fetched;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.other_fixture_players, public.other_fixture_players_fetched TO local_readonly;
        CREATE POLICY other_fixture_players_local ON public.other_fixture_players FOR SELECT TO local_readonly USING (true);
        CREATE POLICY other_fixture_players_fetched_local ON public.other_fixture_players_fetched FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;

-- Repeatable. Applied 2026-12-31.
-- Each player's real expected goals in a match, from where his shots were taken (PitchAPI; the owner's
-- decision, 2026-12-31), for the Finishing score on the players list. No model and no page reads it: the
-- export does (publish/site_finishing.py), and without this table it keeps the scores it had.
--   players  {player_id: [expected goals, goals]}, penalties left out, for whoever had a shot;
--            a json null where the source has no shots for the match
-- Filled by the nightly run (python -m thecornerfc real-xg): this season and last in the 13 leagues with
-- per-match player stats.
-- Cost: one row a match, about 8,000 rows and 3 MB, and about 4,000 rows a season replaced as an old
-- season drops out. Also in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS public.fixture_real_xg (
    fixture_id integer PRIMARY KEY REFERENCES public.fixtures(fixture_id) ON DELETE CASCADE,
    players jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.fixture_real_xg ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.fixture_real_xg FROM PUBLIC, anon, authenticated;

-- the owner's own read-only role, for testing on this data
DROP POLICY IF EXISTS fixture_real_xg_local ON public.fixture_real_xg;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.fixture_real_xg TO local_readonly;
        CREATE POLICY fixture_real_xg_local ON public.fixture_real_xg FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;

-- db/migrations/20261231_fixture_events_local.sql
-- Repeatable. Applied 2026-12-31, to production (staging has no such login).
-- The match events can be read by the owner's own Mac, through its read-only login, so a model test
-- can take penalties out of a player's goals (idea I-003, 2026-12-31). Every other match table is
-- already open to that login. It can only read, and the public key still reaches nothing here.
--
-- One policy, nothing stored. Also in db/schema.sql.
BEGIN;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'local_readonly') THEN
        GRANT SELECT ON public.fixture_events TO local_readonly;
        DROP POLICY IF EXISTS fixture_events_local ON public.fixture_events;
        CREATE POLICY fixture_events_local ON public.fixture_events FOR SELECT TO local_readonly USING (true);
    END IF;
END; $$;

COMMIT;
