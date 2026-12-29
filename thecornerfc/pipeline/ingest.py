"""Pull data from API-Football and upsert it into Postgres."""
import logging
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from ..evidence.lineup_snapshots import capture_official
from .health import monitored, CURRENT
from ..models import national_lineups, national_predictions, positions
from .. import config
from ..fantasy_games import fantasy_gameweek, fantasy_snapshots
from ..evidence import squad_evidence
from ..privacy import suppression
from .api import QuotaExhausted
from .db import upsert
from ..models.player_ratings import compute_player_ratings
from ..models import match_trees
from ..models.predictions import backfill_predictions, update_predictions
from ..models.ranking import update_rankings
from ..models.rating import rate_fixtures

log = logging.getLogger(__name__)

STAT_COLUMNS = {
    "Shots on Goal": "shots_on_goal",
    "Shots off Goal": "shots_off_goal",
    "Total Shots": "total_shots",
    "Blocked Shots": "blocked_shots",
    "Shots insidebox": "shots_inside_box",
    "Shots outsidebox": "shots_outside_box",
    "Fouls": "fouls",
    "Corner Kicks": "corners",
    "Offsides": "offsides",
    "Ball Possession": "possession_pct",
    "Yellow Cards": "yellow_cards",
    "Red Cards": "red_cards",
    "Goalkeeper Saves": "goalkeeper_saves",
    "Total passes": "passes_total",
    "Passes accurate": "passes_accurate",
    "Passes %": "passes_pct",
    "expected_goals": "expected_goals",
    "goals_prevented": "goals_prevented",
}

# Finished fixtures with no stats yet are retried until this old, then marked as done.
STATS_RETRY_WINDOW = timedelta(days=3)


# --------------------------------------------------------------------------- leagues

def sync_leagues(api, conn, league_ids):
    for league_id in league_ids:
        resp = api.get("leagues", id=league_id)
        if not resp:
            log.warning("League %s not found", league_id)
            continue
        item = resp[0]
        lg, country = item["league"], item["country"]
        upsert(conn, "leagues", [{
            "league_id": lg["id"],
            "name": lg["name"],
            "type": lg.get("type"),
            "country": country.get("name"),
            "country_code": country.get("code"),
            "logo": lg.get("logo"),
        }], ["league_id"])
        upsert(conn, "league_seasons", [{
            "league_id": lg["id"],
            "season": s["year"],
            "start_date": s.get("start"),
            "end_date": s.get("end"),
            "is_current": s.get("current"),
            "coverage": Jsonb(s.get("coverage")),
        } for s in item.get("seasons", [])], ["league_id", "season"])
        conn.commit()
        log.info("League %s %s: %d seasons", lg["id"], lg["name"], len(item.get("seasons", [])))


# --------------------------------------------------------------------------- teams

@monitored("teams", conn_index=1)
def sync_teams(api, conn, league_ids, seasons):
    for league_id in league_ids:
        for season in seasons:
            resp = api.get("teams", league=league_id, season=season)
            venues = [_venue_row(r["venue"]) for r in resp if r.get("venue", {}).get("id")]
            upsert(conn, "venues", _dedupe(venues, "venue_id"), ["venue_id"])
            upsert(conn, "teams", [_team_row(r["team"], r.get("venue")) for r in resp], ["team_id"])
            upsert(conn, "team_seasons", [{
                "team_id": r["team"]["id"], "league_id": league_id, "season": season,
            } for r in resp], ["team_id", "league_id", "season"], update_cols=[])
            conn.commit()
            log.info("Teams league=%s season=%s: %d", league_id, season, len(resp))


def _venue_row(v):
    return {
        "venue_id": v["id"],
        "name": v.get("name"),
        "address": v.get("address"),
        "city": v.get("city"),
        "capacity": v.get("capacity"),
        "surface": v.get("surface"),
        "image": v.get("image"),
    }


def _team_row(t, venue=None):
    return {
        "team_id": t["id"],
        "name": t["name"],
        "code": t.get("code"),
        "country": t.get("country"),
        "founded": t.get("founded"),
        "national": t.get("national"),
        "logo": t.get("logo"),
        "venue_id": (venue or {}).get("id"),
    }


# --------------------------------------------------------------------------- fixtures

@monitored("fixtures", conn_index=1)
def sync_fixtures(api, conn, league_ids, seasons):
    for league_id in league_ids:
        for season in seasons:
            resp = api.get("fixtures", league=league_id, season=season)
            _store_fixtures(conn, resp)
            conn.commit()
            log.info("Fixtures league=%s season=%s: %d", league_id, season, len(resp))


def _store_fixtures(conn, items):
    # Make sure every referenced team exists, without overwriting richer /teams data.
    teams = {}
    for f in items:
        capture_official(conn, f)
        for side in ("home", "away"):
            t = f["teams"][side]
            teams[t["id"]] = {"team_id": t["id"], "name": t["name"], "logo": t.get("logo")}
    upsert(conn, "teams", list(teams.values()), ["team_id"], update_cols=[])
    upsert(conn, "fixtures", [_fixture_row(f) for f in items], ["fixture_id"])


# Rearranged games API-Football still has on their old date, set by hand (owner's request
# 2026-12-17): fixture id -> new kick-off (UTC). Used only while API-Football says postponed.
REARRANGED = {
    1564324: "2026-12-22T19:45:00+00:00",   # Mansfield v Leyton Orient, from 26 Sep
}


def _fixture_row(f):
    fx, lg, teams, goals, score = f["fixture"], f["league"], f["teams"], f["goals"], f["score"]
    venue, status = fx.get("venue") or {}, fx.get("status") or {}
    if fx["id"] in REARRANGED and status.get("short") == "PST":
        fx = {**fx, "date": REARRANGED[fx["id"]]}
        status = {**status, "short": "NS", "long": "Not Started"}
    return {
        "fixture_id": fx["id"],
        "league_id": lg["id"],
        "season": lg["season"],
        "round": lg.get("round"),
        "kickoff": fx.get("date"),
        "referee": fx.get("referee"),
        "venue_id": venue.get("id"),
        "venue_name": venue.get("name"),
        "venue_city": venue.get("city"),
        "status_short": status.get("short"),
        "status_long": status.get("long"),
        "elapsed": status.get("elapsed"),
        "home_team_id": teams["home"]["id"],
        "away_team_id": teams["away"]["id"],
        "home_goals": goals.get("home"),
        "away_goals": goals.get("away"),
        "ht_home": score["halftime"]["home"],
        "ht_away": score["halftime"]["away"],
        "ft_home": score["fulltime"]["home"],
        "ft_away": score["fulltime"]["away"],
        "et_home": score["extratime"]["home"],
        "et_away": score["extratime"]["away"],
        "pen_home": score["penalty"]["home"],
        "pen_away": score["penalty"]["away"],
        "home_winner": teams["home"].get("winner"),
        "away_winner": teams["away"].get("winner"),
    }


# --------------------------------------------------------------------------- national teams

def sync_national_fixtures(api, conn, league_ids=None, seasons=None):
    """National team matches into national_fixtures (never fixtures; see config.NATIONAL_TEAM_LEAGUES).
    Seasons default to each competition's current one, from /leagues (one call per competition)."""
    for league_id in league_ids or config.NATIONAL_TEAM_LEAGUES:
        league_seasons = seasons
        if not league_seasons:
            resp = api.get("leagues", id=league_id)
            if not resp:
                log.warning("National competition %s not found", league_id)
                continue
            league_seasons = [s["year"] for s in resp[0].get("seasons", []) if s.get("current")]
        for season in league_seasons:
            resp = api.get("fixtures", league=league_id, season=season)
            rows = _national_rows(conn, resp)
            upsert(conn, "national_fixtures", rows, ["fixture_id"])
            conn.commit()
            name = resp[0]["league"]["name"] if resp else config.NATIONAL_TEAM_LEAGUES.get(league_id)
            log.info("National fixtures league=%s (%s) season=%s: %d", league_id, name, season, len(rows))


ODDS_DAYS_AHEAD = 14     # API-Football has odds from about this long before kickoff (sync_odds)


def sync_national_odds(api, conn):
    """Bookmakers' odds for the national team competitions with a match in the next
    ODDS_DAYS_AHEAD days (sync_odds, one call or more per competition; none outside an
    international window). They go in odds with the clubs': a fixture id is one or the other."""
    now = datetime.now(timezone.utc)
    pairs = [tuple(r) for r in conn.execute(
        """select distinct league_id, season from national_fixtures
           where status_short in ('NS', 'TBD') and kickoff > %s and kickoff <= %s
           order by league_id, season""", [now, now + timedelta(days=ODDS_DAYS_AHEAD)])]
    log.info("National competitions with matches in the next %d days: %d", ODDS_DAYS_AHEAD, len(pairs))
    if pairs:
        sync_odds(api, conn, pairs)


def sync_national_lineups(api, conn, batch_size=20):
    """Starting XIs, formations, coaches and each player's stat line for the finished matches in
    national_fixtures, as sync_cup_lineups and sync_fixture_players do for clubs (/fixtures?ids=,
    20 per call), into their own tables (national_fixture_lineups, national_fixture_formations,
    national_fixture_players) so no club model reads them. national_fixtures.players_fetched_at
    marks them done: once both line-ups and stat lines arrive, or after the retry window."""
    pending = [r[0] for r in conn.execute(
        """select fixture_id from national_fixtures
           where players_fetched_at is null and status_short = any(%s) order by kickoff""",
        [list(config.FINISHED_STATUSES)])]
    log.info("National matches needing line-ups: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    now = datetime.now(timezone.utc)
    for i in range(0, len(pending), batch_size):
        formations, lineups, players, done = [], [], [], []
        for f in api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size]))):
            capture_official(conn, f)      # what the predicted XI is scored against (national_lineups.py)
            start = len(lineups)
            _starting_xis(f, formations, lineups, names=True)
            grids, xi = {}, {}
            for r in lineups[start:]:
                grids[r["player_id"]] = (r["grid"], r["role"])
                xi.setdefault(r["team_id"], set()).add(r["player_id"])
            players += _player_lines(f, grids, xi, names=True)
            if (f.get("lineups") and f.get("players")) \
                    or now - datetime.fromisoformat(f["fixture"]["date"]) > STATS_RETRY_WINDOW:
                done.append(f["fixture"]["id"])
        upsert(conn, "national_fixture_formations", _dedupe(formations, ("fixture_id", "team_id")),
               ["fixture_id", "team_id"], touch_updated_at=False)
        upsert(conn, "national_fixture_lineups", _dedupe(lineups, ("fixture_id", "player_id")),
               ["fixture_id", "player_id"], touch_updated_at=False)
        upsert(conn, "national_fixture_players", _dedupe(players, ("fixture_id", "player_id")),
               ["fixture_id", "player_id"], touch_updated_at=False)
        if done:
            conn.execute("update national_fixtures set players_fetched_at = now() where fixture_id = any(%s)", [done])
        conn.commit()
        if (i // batch_size) % 50 == 0:
            log.info("National line-ups %d/%d", i + batch_size, len(pending))


def _national_row(f):
    fx, lg, teams, goals = f["fixture"], f["league"], f["teams"], f["goals"]
    venue, status = fx.get("venue") or {}, fx.get("status") or {}
    return {
        "fixture_id": fx["id"], "league_id": lg["id"], "season": lg["season"], "tournament": lg.get("name"),
        "round": lg.get("round"), "kickoff": fx.get("date"), "venue_name": venue.get("name"),
        "venue_city": venue.get("city"), "status_short": status.get("short"),
        "home_team_id": teams["home"]["id"], "away_team_id": teams["away"]["id"],
        "home_name": teams["home"]["name"], "away_name": teams["away"]["name"],
        "home_goals": goals.get("home"), "away_goals": goals.get("away"),
        "ft_home": ((f.get("score") or {}).get("fulltime") or {}).get("home"),
        "ft_away": ((f.get("score") or {}).get("fulltime") or {}).get("away"),
    }


def _national_rows(conn, items):
    """national_fixtures rows for /fixtures items. The 90-minute score (ft_home, ft_away) is left
    out until its columns exist (db/migrations/20261007_national_ft_scores.sql)."""
    rows = [_national_row(f) for f in items]
    if rows and not conn.execute(
            """select 1 from information_schema.columns
               where table_schema = 'public' and table_name = 'national_fixtures' and column_name = 'ft_home'""").fetchone():
        rows = [{k: v for k, v in r.items() if k not in ("ft_home", "ft_away")} for r in rows]
    return rows


# --------------------------------------------------------------------------- match statistics

XG_RETRY_DAYS = 14


def sync_fixture_stats(api, conn, league_ids, seasons=None, limit=None, batch_size=20):
    """Fetch stats for finished fixtures that don't have them yet.

    Uses /fixtures?ids= (max 20 per call), which embeds statistics, so each
    request covers up to 20 matches. Progress is committed per batch, so the
    job can be stopped and resumed at any time. seasons=None means all seasons.

    API-Football often adds a match's xG days after its other stats (Brighton v Arsenal,
    19 September 2026: stats on the 23rd, xG later), so matches from the last XG_RETRY_DAYS whose
    stats came without xG are fetched again, in league seasons that have xG for other matches.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            select fixture_id from fixtures
            join league_seasons ls using (league_id, season)
            where (stats_fetched_at is null
                   or (kickoff > now() - %s * interval '1 day'
                       and exists (select 1 from fixture_team_stats t
                                   where t.fixture_id = fixtures.fixture_id and t.expected_goals is null)
                       and exists (select 1 from fixture_team_stats t join fixtures f2 using (fixture_id)
                                   where f2.league_id = fixtures.league_id and f2.season = fixtures.season
                                     and t.expected_goals is not null)))
              and status_short = any(%s)
              and league_id = any(%s)
              and (%s::int[] is null or season = any(%s::int[]))
              -- skip league seasons where API-Football has no match statistics
              and coalesce((ls.coverage->'fixtures'->>'statistics_fixtures')::boolean, true)
            order by kickoff
            """ + (" limit %s" if limit else ""),
            [XG_RETRY_DAYS, list(config.FINISHED_STATUSES), list(league_ids), seasons, seasons]
            + ([limit] if limit else []),
        )
        pending = [r[0] for r in cur.fetchall()]

    log.info("Fixtures needing stats: %d (~%d API calls)",
             len(pending), -(-len(pending) // batch_size))
    now = datetime.now(timezone.utc)
    done = 0

    for i in range(0, len(pending), batch_size):
        batch = pending[i:i + batch_size]
        resp = api.get("fixtures", ids="-".join(map(str, batch)))
        _store_fixtures(conn, resp)

        stat_rows, fetched_ids = [], []
        for f in resp:
            fx_id = f["fixture"]["id"]
            home_id = f["teams"]["home"]["id"]
            for team_stats in f.get("statistics") or []:
                stat_rows.append(_stats_row(fx_id, home_id, team_stats))
            kickoff = datetime.fromisoformat(f["fixture"]["date"])
            if f.get("statistics") or now - kickoff > STATS_RETRY_WINDOW:
                fetched_ids.append(fx_id)

        upsert(conn, "fixture_team_stats", stat_rows, ["fixture_id", "team_id"])
        if fetched_ids:
            conn.execute("update fixtures set stats_fetched_at = now() where fixture_id = any(%s)",
                         [fetched_ids])
        conn.commit()
        done += len(batch)
        log.info("Stats %d/%d (daily quota left: %s)", done, len(pending), api.daily_remaining)


def _stats_row(fixture_id, home_id, team_stats):
    row = {col: None for col in STAT_COLUMNS.values()}
    unmapped = {}
    for s in team_stats.get("statistics") or []:
        col = STAT_COLUMNS.get(s["type"])
        if col:
            row[col] = _parse_stat(s["value"])
        else:
            unmapped[s["type"]] = s["value"]
    team_id = team_stats["team"]["id"]
    return {
        "fixture_id": fixture_id,
        "team_id": team_id,
        "is_home": team_id == home_id,
        **row,
        # Only stat types without a column, to keep the table small.
        "raw": Jsonb(unmapped) if unmapped else None,
    }


def _parse_stat(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    value = str(value).strip().rstrip("%")
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return None


# --------------------------------------------------------------------------- standings

@monitored("standings", conn_index=1)
def sync_standings(api, conn, league_ids, seasons):
    for league_id in league_ids:
        for season in seasons:
            resp = api.get("standings", league=league_id, season=season)
            rows = []
            teams = []
            skipped = 0
            for item in resp:
                for group in item["league"]["standings"]:
                    for standing in group:
                        team = standing.get("team") or {}
                        if team.get("id") is None:
                            skipped += 1
                            continue
                        rows.append(_standing_row(league_id, season, standing))
                        teams.append({"team_id": team["id"], "name": team["name"],
                                      "logo": team.get("logo")})
            if skipped:
                log.warning("Standings league=%s season=%s: skipped %d entries without team IDs",
                            league_id, season, skipped)
            upsert(conn, "teams", _dedupe(teams, "team_id"), ["team_id"], update_cols=[])
            key = ("league_id", "season", "group_name", "team_id")
            upsert(conn, "standings", _dedupe(rows, key), list(key))
            conn.commit()
            log.info("Standings league=%s season=%s: %d rows", league_id, season, len(rows))


def _standing_row(league_id, season, s):
    row = {
        "league_id": league_id,
        "season": season,
        "group_name": s.get("group") or "",
        "team_id": s["team"]["id"],
        "rank": s.get("rank"),
        "points": s.get("points"),
        "goal_diff": s.get("goalsDiff"),
        "form": s.get("form"),
        "status": s.get("status"),
        "description": s.get("description"),
        "api_updated_at": s.get("update"),
    }
    for prefix, key in (("", "all"), ("home_", "home"), ("away_", "away")):
        rec = s.get(key) or {}
        goals = rec.get("goals") or {}
        row.update({
            f"{prefix}played": rec.get("played"),
            f"{prefix}win": rec.get("win"),
            f"{prefix}draw": rec.get("draw"),
            f"{prefix}lose": rec.get("lose"),
            f"{prefix}goals_for": goals.get("for"),
            f"{prefix}goals_against": goals.get("against"),
        })
    return row


# --------------------------------------------------------------------------- odds

@monitored("odds", conn_index=1)
def sync_odds(api, conn, league_seasons, bet_ids=None):
    """Pull pre-match odds for upcoming fixtures, for (league_id, season) pairs.

    API-Football only keeps odds from ~14 days before kickoff until shortly
    after, so this has to run regularly to build up history.
    """
    for league_id, season in league_seasons:
        resp = api.get_all_pages("odds", league=league_id, season=season)
        n = _store_odds(conn, resp, bet_ids)
        log.info("Odds league=%s season=%s: %d fixtures, %d prices", league_id, season, len(resp), n)


@monitored("odds", conn_index=1)
def sync_odds_fixtures(api, conn, fixture_ids, bet_ids=None):
    """Refresh odds for specific fixtures (one call each) - used close to kickoff."""
    total = 0
    for fid, resp in _each_fixture(api, "odds", fixture_ids):
        total += _store_odds(conn, resp, bet_ids)
    log.info("Odds for %d fixtures: %d prices", len(fixture_ids), total)


def _each_fixture(api, endpoint, fixture_ids):
    """(fixture_id, response) for one call per fixture, skipping a fixture whose call fails, so one
    bad answer (API-Football's own "5xEr" bug on one fixture's odds, 2026-10-17 at 3 pm) doesn't
    stop a match-day run before its line-ups, injuries and bets. The next run asks again. Fails
    only when every call does, or the quota runs out."""
    skipped = 0
    for fid in fixture_ids:
        try:
            resp = api.get(endpoint, fixture=fid)
        except QuotaExhausted:
            raise
        except RuntimeError as exc:
            skipped += 1
            log.warning("Skipped %s for fixture %s: %s", endpoint, fid, exc)
            continue
        yield fid, resp
    if fixture_ids and skipped == len(fixture_ids):
        raise RuntimeError(f"Every {endpoint} call failed ({skipped} fixtures)")


def _store_odds(conn, resp, bet_ids=None):
    """Upsert odds items. Only fixtures that haven't kicked off are written, so after kickoff
    the stored price is the closing price; first_odd/first_seen_at keep the opening price. That
    pair is all the model-against-the-bookmakers comparison reads (Stats); every price change,
    kept in odds_observations until 2026-12-14, is no longer recorded (owner's decision)."""
    bet_ids = set(bet_ids or config.ODDS_BET_IDS)
    now = datetime.now(timezone.utc)
    bookmakers, bets, rows = {}, {}, []
    for item in resp:
        fixture_id = item["fixture"]["id"]
        kickoff = item["fixture"].get("date")
        if kickoff and datetime.fromisoformat(kickoff) <= now:
            continue
        updated = item.get("update")
        for bm in item.get("bookmakers", []):
            bookmakers[bm["id"]] = {"bookmaker_id": bm["id"], "name": bm["name"]}
            for bet in bm.get("bets", []):
                if bet["id"] not in bet_ids:
                    continue
                bets[bet["id"]] = {"bet_id": bet["id"], "name": bet["name"]}
                for v in bet.get("values", []):
                    if bet["id"] == 5 and str(v["value"]).split(" ")[-1] not in config.ODDS_GOAL_LINES:
                        continue
                    odd = _parse_stat(v.get("odd"))
                    rows.append({
                        "fixture_id": fixture_id,
                        "bookmaker_id": bm["id"],
                        "bet_id": bet["id"],
                        "selection": str(v["value"]),
                        "odd": odd,
                        "api_updated_at": updated,
                        "first_odd": odd,
                        "first_seen_at": now,
                    })
    upsert(conn, "bookmakers", list(bookmakers.values()), ["bookmaker_id"], touch_updated_at=False)
    upsert(conn, "bet_types", list(bets.values()), ["bet_id"], touch_updated_at=False)
    upsert(conn, "odds", _dedupe(rows, ("fixture_id", "bookmaker_id", "bet_id", "selection")),
           ["fixture_id", "bookmaker_id", "bet_id", "selection"],
           update_cols=["odd", "api_updated_at"])       # opening price is never overwritten
    conn.commit()
    return len(rows)


# --------------------------------------------------------------------------- nightly

# Keep refreshing a season for this long after it ends (late fixes, play-offs).
SEASON_GRACE_DAYS = 14


def active_seasons(conn, league_ids):
    """(league_id, season) pairs that are current or finished within the grace period.

    Relies on league_seasons being fresh, so run sync_leagues first.
    """
    rows = conn.execute(
        """
        select league_id, season from league_seasons
        where league_id = any(%s)
          and (is_current or end_date >= current_date - %s)
        order by league_id, season
        """,
        [list(league_ids), SEASON_GRACE_DAYS],
    ).fetchall()
    return [tuple(r) for r in rows]


def sync_nightly(api, conn, league_ids):
    """Refresh everything that changes day to day. Returns the number of failed steps."""
    sync_leagues(api, conn, league_ids)
    pairs = active_seasons(conn, league_ids)
    log.info("Active league seasons: %d", len(pairs))
    # A newly added league has no fixtures yet: pull every season once, not just the current one
    have = {r[0] for r in conn.execute(
        "select distinct league_id from fixtures where league_id = any(%s)", [list(league_ids)])}
    new = [l for l in league_ids if l not in have]
    if new:
        log.info("New leagues, pulling all seasons: %s", new)
        pairs = sorted(set(pairs) | {(l, s) for l in new for s in config.DEFAULT_SEASONS})

    failures = 0

    def step(name, fn, *args):
        nonlocal failures
        try:
            fn(api, conn, *args)
        except QuotaExhausted:
            raise
        except Exception:
            # One bad league shouldn't stop the rest of the night's run.
            conn.rollback()
            failures += 1
            if CURRENT.get() is not None:
                CURRENT.get()["failed"].append(name)
            log.exception("Failed: %s %s", name, args)

    for league_id, season in pairs:
        step("teams", sync_teams, [league_id], [season])
        step("fixtures", sync_fixtures, [league_id], [season])
        step("standings", sync_standings, [league_id], [season])
    # All seasons, so earlier gaps and retries get picked up too.
    step("stats", sync_fixture_stats, league_ids)
    step("player minutes", sync_fixture_players,
         [l for l in league_ids if l in config.MATCH_PLAYER_LEAGUES])
    step("cup line-ups", sync_cup_lineups)
    for pair in pairs:
        step("odds", sync_odds, [pair])
    for league_id, season in pairs:
        if league_id in config.PLAYER_LEAGUES:
            step("players", sync_players, [league_id], [season])
            step("injuries", sync_injuries, [league_id], [season])
    cup_pairs = [(l, s) for l, s in pairs if l in config.CUP_INJURY_LEAGUES]
    if cup_pairs:
        clubs = player_clubs(conn)
        for league_id, season in cup_pairs:
            step("cup injuries", sync_injuries, [league_id], [season], clubs)
    if config.NATIONAL_SYNC:
        step("national fixtures", sync_national_fixtures)
        step("national line-ups", sync_national_lineups)
        step("national coaches", sync_national_coaches)
        step("national odds", sync_national_odds)
    step("rankings", lambda api, conn: update_rankings(conn))
    step("retirement checks", check_retired)
    step("squads", sync_squads)
    step("transfers", lambda api, conn: squad_evidence.sync_transfers(api, conn, _current_player_league_teams(conn)))
    step("line-up coaches", sync_lineup_coaches)
    step("coaches", sync_coaches)
    step("kit colours", sync_team_colors)
    step("player ratings", lambda api, conn: compute_player_ratings(conn))
    step("player careers", sync_player_careers)
    step("predictions", lambda api, conn: update_predictions(conn))
    # A18 beside the base model, before anything reads the predictions (the switch may make it live)
    step("match trees", lambda api, conn: match_trees.update(conn))
    if config.NATIONAL_SYNC:
        national_predictions.update_safely(conn)     # never counts as a failure
        national_lineups.update_safely(conn)         # nor this
    fantasy_snapshots.capture_safely(conn)       # evidence only: never counts as a failure
    fantasy_gameweek.capture_safely(conn)        # from those, per FPL gameweek, for evaluate fantasy
    step("prediction backfill", lambda api, conn: backfill_predictions(conn))
    step("prediction ratings", lambda api, conn: rate_fixtures(conn))
    # (the paper bets, settled and placed here until 2026-12-14, are stopped: owner's decision)
    return failures


def sync_player_careers(api, conn, player_ids=None):
    """Clubs by season for players with gap seasons (/players/teams, one call per player).

    A gap season is a season with no minutes in the player-data leagues between a player's first
    and last seasons there (player_season_ranks.minutes = 0). Fetched once per player; players
    already in player_career_teams are skipped.
    """
    if player_ids is None:
        player_ids = [p for (p,) in conn.execute(
            """select distinct r.player_id from player_season_ranks r
               where r.minutes = 0
                 and not exists (select 1 from player_career_teams c where c.player_id = r.player_id)""")]
    log.info("Player careers to fetch: %d", len(player_ids))
    _fetch_careers(api, conn, player_ids)


def _current_player_league_teams(conn):
    """Every club in this season's per-match player leagues."""
    return [t for (t,) in conn.execute(
        """select distinct t from (
               select f.home_team_id t from fixtures f join league_seasons ls using (league_id, season)
               where f.league_id = any(%(l)s) and ls.is_current
               union select f.away_team_id from fixtures f join league_seasons ls using (league_id, season)
               where f.league_id = any(%(l)s) and ls.is_current) x""", {"l": config.MATCH_PLAYER_LEAGUES})]


def sync_squads(api, conn):
    """Current squad of every club in this season's per-match player leagues (/players/squads,
    one call per club) into team_squads, replacing each club's list: the club a player is shown
    at, and the players listed even with few minutes (a new signing). With each player's age, which
    the list has for some players without a birth date (export_birth_years)."""
    teams = _current_player_league_teams(conn)
    # (the column waits for db/migrations/20261224_squad_ages.sql)
    ages_kept = conn.execute("""select 1 from information_schema.columns where table_schema = 'public'
                                and table_name = 'team_squads' and column_name = 'age'""").fetchone()
    log.info("Squads to fetch: %d clubs", len(teams))
    known = {p for (p,) in conn.execute("select player_id from players")}
    for n, team in enumerate(teams, 1):
        resp = api.get("players/squads", team=team)
        items = resp["response"] if isinstance(resp, dict) else resp
        if not items:                    # no answer: keep the last list rather than empty it
            continue
        # API-Football sometimes lists a player under a second id (Chesterfield's F. Bryden is
        # 535484 in the squad, 350623 in match data): an unknown id takes the id of a player with
        # the same name who has played for the club in the last 12 months
        by_name = dict(conn.execute(
            """select p.name, max(p.player_id) from fixture_players fp join fixtures f using (fixture_id)
               join players p using (player_id)
               where fp.team_id = %s and f.kickoff > now() - interval '365 days' group by 1""", [team]).fetchall())
        ids, mapped, ages = set(), {}, {}
        for item in items:
            for pl in item.get("players") or []:
                pid = pl.get("id") if pl.get("id") in known else by_name.get(pl.get("name"))
                if pid:
                    ids.add(pid)
                    if isinstance(pl.get("age"), int) and 14 <= pl["age"] <= 50:   # (0 stands for unknown)
                        ages[pid] = pl["age"]
                    mapped[pl.get("id")] = pid
        # Dated history of the list (evaluation only; team_squads above stays the live copy)
        squad_evidence.capture_squad(conn, team, squad_evidence.squad_players(items, mapped))
        conn.execute("delete from team_squads where team_id = %s", [team])
        if ids and ages_kept:
            conn.execute("insert into team_squads (team_id, player_id, age) select %s, * from unnest(%s::int[], %s::int[])",
                         [team, list(ids), [ages.get(p) for p in ids]])
        elif ids:
            conn.execute("insert into team_squads (team_id, player_id) select %s, unnest(%s::int[])", [team, list(ids)])
        if n % 50 == 0:
            conn.commit()
            log.info("Squads: %d/%d", n, len(teams))
    conn.commit()


COACH_RECHECK_DAYS = 7
COACH_SAVE_EVERY = 20        # teams fetched between saves, so a run stopped by its budget keeps its work
# careers were first stored from this time: a team last checked before it is due once (after
# its check it waits the week, as any team)
CAREERS_FROM = datetime(2026, 12, 21, 11, 0, tzinfo=timezone.utc)
LINEUP_COACH_DAYS = 550      # how far back line-ups are checked for who picked the team


def sync_lineup_coaches(api, conn, batch_size=20):
    """The manager on each line-up (fixture_formations.coach_id) for matches in the last
    LINEUP_COACH_DAYS that were fetched before it was stored (/fixtures?ids=, 20 per call).
    New matches get it from sync_fixture_players."""
    pending = [r[0] for r in conn.execute(
        """select distinct ff.fixture_id from fixture_formations ff join fixtures f using (fixture_id)
           where ff.coach_id is null and ff.formation is not null and f.kickoff > now() - %s * interval '1 day'
           order by 1""", [LINEUP_COACH_DAYS])]
    log.info("Line-ups needing their coach: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    for i in range(0, len(pending), batch_size):
        rows = []
        for f in api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size]))):
            capture_official(conn, f)
            for lu in f.get("lineups") or []:
                coach, team = (lu.get("coach") or {}).get("id"), (lu.get("team") or {}).get("id")
                if coach and team and coach not in suppression.load()["coaches"]:
                    rows.append((coach, f["fixture"]["id"], team))
        if rows:
            with conn.cursor() as cur:
                cur.executemany("update fixture_formations set coach_id = %s where fixture_id = %s and team_id = %s", rows)
        conn.commit()


def _person(name):
    """(surname, first initial) of a coach's name, so "P. Cook" and "Paul Cook" match."""
    parts = (name or "").lower().replace(".", " ").split()
    return (parts[-1], parts[0][0]) if parts else None


def sync_coaches(api, conn, only=None):
    """Current manager of every club in this season's per-match player leagues (/coachs?team=,
    one call per club) into team_coaches, with the date he started there (for the club page's
    formations since he took over).

    The API keeps old managers listed with no end date (Guardiola still "at" City after Maresca
    took over), so: the coach on the club's latest line-up if the API lists him at the club,
    else the one who started there last. Its start dates can be wrong too (Carrick "since
    August 2025" at United, who played under Amorim until January), so when the line-ups show a
    different coach before him, he starts the day after that coach's last match (or the API's
    date, if later). Re-checked weekly, or the next night when a line-up names a different coach.
    """
    teams = _current_player_league_teams(conn)
    lineups = conn.execute(
        """select ff.team_id, f.kickoff, ff.coach_id from fixture_formations ff join fixtures f using (fixture_id)
           where ff.coach_id is not null and ff.team_id = any(%s) order by ff.team_id, f.kickoff desc""", [teams])
    _sync_team_coaches(api, conn, teams, lineups, "clubs", only)


def sync_national_coaches(api, conn, only=None):
    """Current head coach of every national team with a finished match in national_fixtures in the
    last year, and the date he started, into team_coaches (national teams have their own team
    ids), as sync_coaches does for clubs, with their line-ups (national_fixture_formations). For
    the nation page's spell under him."""
    teams = [t for (t,) in conn.execute(
        """select distinct unnest(array[home_team_id, away_team_id]) from national_fixtures
           where status_short = any(%s) and kickoff > now() - interval '1 year'""",
        [list(config.FINISHED_STATUSES)])]
    lineups = conn.execute(
        """select ff.team_id, f.kickoff, ff.coach_id from national_fixture_formations ff
           join national_fixtures f using (fixture_id)
           where ff.coach_id is not null and ff.team_id = any(%s) order by ff.team_id, f.kickoff desc""", [teams])
    _sync_team_coaches(api, conn, teams, lineups, "national teams", only)


def _sync_team_coaches(api, conn, teams, lineup_rows, label, only=None):
    """sync_coaches for the given teams; lineup_rows: (team, kickoff, coach), newest first per team.
    only: fetch just these of the teams, due or not (a by-hand run for one team)."""
    known = {t: (c, f) for t, c, f in conn.execute("select team_id, coach_id, fetched_at from team_coaches")}
    lineups = {}                         # team -> [(kickoff, coach)], newest first
    for team, kickoff, coach in lineup_rows:
        lineups.setdefault(team, []).append((kickoff, coach))
    lineup_coach = {t: rows[0][1] for t, rows in lineups.items()}
    now = datetime.now(timezone.utc)
    # a team whose own answer hasn't been fetched since careers were first stored is due once (a
    # job stored at the team proves nothing: it can come from another team's answer, as Germany's
    # did from the clubs' coaches who once managed it)
    has_careers = conn.execute("select to_regclass('public.coach_careers')").fetchone()[0]
    # when each team was last asked, whatever its answer: a team whose answer names no current
    # coach (most youth sides) has no team_coaches row, and waits the week from this instead
    # (until coach_checks' migration is applied: asked every run, as before)
    has_checks = conn.execute("select to_regclass('public.coach_checks')").fetchone()[0]
    checked = dict(conn.execute("select team_id, checked_at from coach_checks where team_id = any(%s)", [teams])) \
        if has_checks else {}
    # each coach's nationality, for the flag on the Managers page (until its migration: skipped)
    has_nats = conn.execute("select to_regclass('public.coach_nationalities')").fetchone()[0]
    week = timedelta(days=COACH_RECHECK_DAYS)

    def is_due(t):
        if t not in known:            # no current coach on record: asked once a week
            return t not in checked or now - checked[t] > week
        coach, fetched = known[t]
        last = max(fetched, checked.get(t, fetched))   # (an answer naming no one leaves the row's date)
        return (now - last > week or (lineup_coach.get(t) and lineup_coach[t] != coach)
                or (has_careers and fetched < CAREERS_FROM))
    due = [t for t in teams if is_due(t)]
    if only:
        due = [t for t in teams if t in set(only)]
    log.info("Coaches to fetch: %d of %d %s", len(due), len(teams), label)
    rows, careers, asked, nats = [], {}, [], {}
    hidden = suppression.load()["coaches"]

    def save():
        upsert(conn, "team_coaches", rows, ["team_id"], touch_updated_at=False)
        if asked and has_checks:
            upsert(conn, "coach_checks", [{"team_id": t, "checked_at": now} for t in asked], ["team_id"],
                   touch_updated_at=False)
        # every job of every coach the answers list, for the Managers page's career ratings (the
        # table arrives with its migration: until then, skipped)
        if careers and has_careers:
            upsert(conn, "coach_careers", list(careers.values()), ["coach_id", "team_id", "start"],
                   touch_updated_at=False)
        if nats and has_nats:
            upsert(conn, "coach_nationalities", list(nats.values()), ["coach_id"], touch_updated_at=False)
        conn.commit()
        rows.clear()
        careers.clear()
        asked.clear()
        nats.clear()

    for n, team in enumerate(due, 1):
        if n % COACH_SAVE_EVERY == 0:
            save()
        spells = []                      # (start, coach) for each coach listed at the club, still there
        answer = api.get("coachs", team=team) or []
        asked.append(team)
        for c in answer:
            if c.get("id") and c.get("id") not in hidden:
                careers.update(_career_rows(c, now))
                if c.get("nationality"):
                    nats[c["id"]] = {"coach_id": c["id"], "nationality": c["nationality"], "fetched_at": now}
            for job in c.get("career") or []:
                if (job.get("team") or {}).get("id") == team and not job.get("end"):
                    spells.append((job.get("start") or "", c))
        if not spells:
            continue
        mine = [s for s in spells if s[1].get("id") == lineup_coach.get(team)]
        start, c = max(mine or spells, key=lambda s: s[0])
        # the API can list one man twice at a club (Chesterfield's Paul Cook as "P. Cook" since
        # 2022 and "Paul Cook" since 2025): his spell starts at the first of them
        same = [s for s in spells if _person(s[1].get("name")) == _person(c.get("name"))]
        start = min((s[0] for s in same if s[0]), default=start)
        ids = {s[1].get("id") for s in same}
        before = next((k for k, coach in lineups.get(team, []) if coach not in ids), None)
        if mine and before is not None:
            took_over = (before + timedelta(days=1)).date().isoformat()
            start = max(start, took_over) if start else took_over
        rows.append({"team_id": team, "coach_id": c.get("id"), "name": c.get("name"),
                     "since": start or None, "fetched_at": now})
    save()


def _career_rows(coach, now):
    """{(coach, team, start): coach_careers row} for each dated club job in a /coachs answer."""
    out = {}
    for job in coach.get("career") or []:
        team, start = (job.get("team") or {}).get("id"), job.get("start")
        if not team or not start:
            continue
        out[(coach["id"], team, start)] = {
            "coach_id": coach["id"], "team_id": team, "start": start, "end": job.get("end") or None,
            "coach_name": coach.get("name"), "team_name": (job.get("team") or {}).get("name"), "fetched_at": now}
    return out


RETIRED_RECHECK_DAYS = 7
# At most this many checks a night, the longest unchecked first: about 3,850 players fell due on
# the same night each week, and spread out they keep a night's API-Football calls well under
# 7,500 a day (guide/costs.md). Above a seventh of the players due, so no backlog builds.
RETIRED_CHECKS_PER_NIGHT = 600


def check_retired(api, conn):
    """Look up the current club (/players/squads) of players who played in the last 18 months
    but not yet this season, at most every RETIRED_RECHECK_DAYS and RETIRED_CHECKS_PER_NIGHT,
    into player_career_checks (team_id null: in no club squad; national and youth sides don't
    count). A check made after his last season that finds him in no squad marks him retired
    (player_ratings.retired_players), and he leaves the players list. /players/teams is no use
    for this: early in a season it often doesn't list the new season yet, even for regulars."""
    (current,) = conn.execute(
        "select max(season) from fixtures where league_id = any(%s) and status_short = any(%s)",
        [config.MATCH_PLAYER_LEAGUES, list(config.FINISHED_STATUSES)]).fetchone()
    player_ids = [p for (p,) in conn.execute(
        """select l.player_id from (
               select fp.player_id, max(f.season) as last_season, max(f.kickoff) as last_kickoff
               from fixture_players fp join fixtures f using (fixture_id)
               where fp.minutes > 0 group by 1) l
           left join player_career_checks c on c.player_id = l.player_id and c.season = %(s)s
           where l.last_season < %(s)s and l.last_kickoff > now() - interval '540 days'
             and (c.checked_at is null or c.checked_at <= now() - %(d)s * interval '1 day')
           order by c.checked_at nulls first, l.player_id
           limit %(n)s""",
        {"s": current, "d": RETIRED_RECHECK_DAYS, "n": RETIRED_CHECKS_PER_NIGHT})]
    countries = {c for (c,) in conn.execute(
        "select country from teams where country is not null union select nationality from players "
        "where nationality is not null")}
    log.info("Retirement checks: %d players", len(player_ids))
    for n, player in enumerate(player_ids, 1):
        resp = api.get("players/squads", player=player)
        found = [item["team"] for item in (resp["response"] if isinstance(resp, dict) else resp) or []
                 if not (item["team"].get("name") in countries
                         or any(tag in (item["team"].get("name") or "") for tag in (" U1", " U2", " U-")))]
        clubs = [t["id"] for t in found]
        for t in found:
            conn.execute("insert into teams (team_id, name, logo) values (%s, %s, %s) on conflict (team_id) do nothing",
                         [t["id"], t.get("name") or f"Team {t['id']}", t.get("logo")])
        conn.execute("""insert into player_career_checks (player_id, season, team_id) values (%s, %s, %s)
                        on conflict (player_id) do update
                        set season = excluded.season, team_id = excluded.team_id, checked_at = now()""",
                     [player, current, clubs[0] if clubs else None])
        if n % 50 == 0:
            conn.commit()
            log.info("Retirement checks: %d/%d", n, len(player_ids))
    conn.commit()


def _fetch_careers(api, conn, player_ids):
    """Fetch and store each player's clubs by season. Keeps national and youth sides out by
    storing only teams the API doesn't flag as national."""
    for n, player in enumerate(player_ids, 1):
        resp = api.get("players/teams", player=player)
        items = resp["response"] if isinstance(resp, dict) else resp
        rows, teams = [], []
        for item in items or []:
            t = item["team"]
            name = t.get("name") or ""
            if t.get("national") or " U1" in name or " U2" in name:
                continue
            teams.append({"team_id": t["id"], "name": name, "logo": t.get("logo")})
            rows.extend({"player_id": player, "season": int(y), "team_id": t["id"]}
                        for y in item.get("seasons") or [] if str(y).isdigit())   # the API has some blank seasons
        if teams:
            conn.execute("""insert into teams (team_id, name, logo) select * from unnest(%s::int[], %s::text[], %s::text[])
                            on conflict (team_id) do nothing""",
                         [[t["team_id"] for t in teams], [t["name"] for t in teams], [t["logo"] for t in teams]])
        if rows:
            upsert(conn, "player_career_teams", _dedupe(rows, ("player_id", "season", "team_id")),
                   ["player_id", "season", "team_id"])
        else:   # remember we looked, so the player isn't fetched every night
            conn.execute("insert into player_career_teams values (%s, 0, 0) on conflict do nothing", [player])
        if n % 50 == 0:
            conn.commit()
            log.info("Player careers: %d/%d", n, len(player_ids))
    conn.commit()


# --------------------------------------------------------------------------- helpers

def _dedupe(rows, key):
    """Postgres rejects an upsert batch that touches the same key twice; keep the last."""
    keys = key if isinstance(key, tuple) else (key,)
    return list({tuple(r[k] for k in keys): r for r in rows}.values())


# --------------------------------------------------------------------------- players

@monitored("players", conn_index=1)
def sync_players(api, conn, league_ids, seasons):
    """Player profiles and per-season stats (/players, 20 per page)."""
    for league_id in league_ids:
        for season in seasons:
            resp = api.get_all_pages("players", league=league_id, season=season)
            players, stats = {}, {}
            for item in resp:
                p = item["player"]
                players[p["id"]] = _player_row(p)
                for st in item.get("statistics", []):
                    if (st.get("league") or {}).get("id") != league_id or not (st.get("team") or {}).get("id"):
                        continue
                    row = _player_season_row(p["id"], league_id, season, st)
                    stats[(row["player_id"], row["team_id"])] = row
            upsert(conn, "players", list(players.values()), ["player_id"])
            upsert(conn, "player_seasons", list(stats.values()),
                   ["player_id", "team_id", "league_id", "season"])
            conn.commit()
            log.info("Players league=%s season=%s: %d players, %d season rows",
                     league_id, season, len(players), len(stats))


def _int(v):
    v = _parse_stat(v)
    return None if v is None else int(v)


# Where a player has his father's surname then his mother's and is known by the first
TWO_SURNAMES = {"Spain", "Argentina", "Bolivia", "Chile", "Colombia", "Costa Rica", "Cuba", "Dominican Republic", "Ecuador",
                "El Salvador", "Guatemala", "Honduras", "Mexico", "Nicaragua", "Panama", "Paraguay", "Peru", "Uruguay", "Venezuela"}


def known_name(name, firstname, lastname, nationality):
    """The feed's name without a second Spanish surname: "Pau Cubarsí" for "Pau Cubarsí Paredes". Only
    where the feed writes out his first names and exactly two plain surnames; any other name as it is."""
    first, last = (firstname or "").split(), (lastname or "").split()
    if (nationality not in TWO_SURNAMES or len(last) != 2 or not first or not all(w[:1].isupper() for w in last)
            or last[0].lower() in ("de", "del", "la", "le", "el", "san", "santa", "mac", "van", "von", "di", "da")
            or (name or "").split() != [*first, *last]):
        return name
    return " ".join([*first, last[0]])


def _player_row(p):
    birth = p.get("birth") or {}
    return {
        "player_id": p["id"],
        "name": known_name(p.get("name"), p.get("firstname"), p.get("lastname"), p.get("nationality")) or f"Player {p['id']}",
        "firstname": p.get("firstname"),
        "lastname": p.get("lastname"),
        "birth_date": birth.get("date"),
        "nationality": p.get("nationality"),
    }


def _player_season_row(player_id, league_id, season, st):
    g = lambda section, key: (st.get(section) or {}).get(key)
    return {
        "player_id": player_id, "team_id": st["team"]["id"], "league_id": league_id, "season": season,
        "position": g("games", "position"), "shirt_number": _int(g("games", "number")),
        "appearances": _int(g("games", "appearences")), "starts": _int(g("games", "lineups")),
        "minutes": _int(g("games", "minutes")), "rating": _parse_stat(g("games", "rating")),
        "captain": g("games", "captain"),
        "subbed_in": _int(g("substitutes", "in")), "subbed_out": _int(g("substitutes", "out")),
        "bench": _int(g("substitutes", "bench")),
        "goals": _int(g("goals", "total")), "assists": _int(g("goals", "assists")),
        "goals_conceded": _int(g("goals", "conceded")), "saves": _int(g("goals", "saves")),
        "shots": _int(g("shots", "total")), "shots_on": _int(g("shots", "on")),
        "passes": _int(g("passes", "total")), "key_passes": _int(g("passes", "key")),
        "pass_accuracy": _int(g("passes", "accuracy")),
        "tackles": _int(g("tackles", "total")), "blocks": _int(g("tackles", "blocks")),
        "interceptions": _int(g("tackles", "interceptions")),
        "duels": _int(g("duels", "total")), "duels_won": _int(g("duels", "won")),
        "dribbles": _int(g("dribbles", "attempts")), "dribbles_won": _int(g("dribbles", "success")),
        "dribbled_past": _int(g("dribbles", "past")),
        "fouls_drawn": _int(g("fouls", "drawn")), "fouls_committed": _int(g("fouls", "committed")),
        "yellow_cards": _int(g("cards", "yellow")), "yellow_red_cards": _int(g("cards", "yellowred")),
        "red_cards": _int(g("cards", "red")),
        "penalties_won": _int(g("penalty", "won")), "penalties_committed": _int(g("penalty", "commited")),
        "penalties_scored": _int(g("penalty", "scored")), "penalties_missed": _int(g("penalty", "missed")),
        "penalties_saved": _int(g("penalty", "saved")),
    }


PLAYER_CLUB_DAYS = 400       # a club counts as a player-data club if it played in one of those leagues this recently


def player_clubs(conn):
    """The clubs that played in config.PLAYER_LEAGUES in the last PLAYER_CLUB_DAYS: the ones
    whose players we rank, so the ones a cup's injury list is kept for."""
    return {t for (t,) in conn.execute(
        """select distinct t from fixtures, unnest(array[home_team_id, away_team_id]) t
           where league_id = any(%s) and kickoff > now() - make_interval(days => %s)""",
        [config.PLAYER_LEAGUES, PLAYER_CLUB_DAYS])}


@monitored("injuries", conn_index=1)
def sync_injuries(api, conn, league_ids, seasons, clubs=None):
    """Players listed as missing/doubtful per fixture (/injuries). clubs: keep only these
    teams' players (a cup's list also names clubs we hold no player data for)."""
    for league_id in league_ids:
        for season in seasons:
            resp = api.get("injuries", league=league_id, season=season)
            rows = {}
            for item in resp:
                p, fx = item.get("player") or {}, item.get("fixture") or {}
                if not p.get("id") or not fx.get("id"):
                    continue
                if clubs is not None and item["team"]["id"] not in clubs:
                    continue
                rows[(fx["id"], p["id"])] = {
                    "fixture_id": fx["id"], "player_id": p["id"], "team_id": item["team"]["id"],
                    "league_id": league_id, "season": season,
                    "type": p.get("type"), "reason": p.get("reason"),
                }
            upsert(conn, "injuries", list(rows.values()), ["fixture_id", "player_id"])
            conn.commit()
            log.info("Injuries league=%s season=%s: %d", league_id, season, len(rows))


def _home_colors(f):
    """[(team, fixture, kickoff, shirt, number)] for the home side's kit on a /fixtures line-up."""
    home = ((f.get("teams") or {}).get("home") or {}).get("id")
    for lu in f.get("lineups") or []:
        kit = ((lu.get("team") or {}).get("colors") or {}).get("player") or {}
        if (lu.get("team") or {}).get("id") == home and kit.get("primary"):
            return [(home, f["fixture"]["id"], f["fixture"]["date"], kit["primary"], kit.get("number"))]
    return []


def _store_colors(conn, colors):
    """Keep each club's kit colours from its latest home line-up (an older one never overwrites)."""
    if colors:
        with conn.cursor() as cur:
            cur.executemany(
                """insert into team_colors (team_id, fixture_id, kickoff, shirt, number) values (%s, %s, %s, %s, %s)
                   on conflict (team_id) do update set fixture_id = excluded.fixture_id, kickoff = excluded.kickoff,
                       shirt = excluded.shirt, number = excluded.number
                   where excluded.kickoff > team_colors.kickoff""", colors)


def sync_team_colors(api, conn, batch_size=20):
    """Home kit colours for clubs in the per-match player leagues that have none yet, from their
    latest home line-up (/fixtures?ids=, 20 per call). After that sync_fixture_players keeps
    them current."""
    fids = [r[0] for r in conn.execute(
        """select distinct on (f.home_team_id) f.fixture_id from fixtures f join fixture_formations ff
               on ff.fixture_id = f.fixture_id and ff.team_id = f.home_team_id
           where f.home_team_id = any(%s) and f.home_team_id not in (select team_id from team_colors)
           order by f.home_team_id, f.kickoff desc""", [_current_player_league_teams(conn)])]
    log.info("Clubs needing kit colours: %d (~%d API calls)", len(fids), -(-len(fids) // batch_size))
    for i in range(0, len(fids), batch_size):
        colors = []
        for f in api.get("fixtures", ids="-".join(map(str, fids[i:i + batch_size]))):
            capture_official(conn, f)
            colors += _home_colors(f)
        _store_colors(conn, colors)
        conn.commit()


CUP_LINEUPS_FROM = config.CUP_LINEUPS_FROM


def _starting_xis(f, formations, lineups, names=False):
    """Add a /fixtures response's formations (with the coach) and starting XIs to the two lists,
    with the coach's and players' names if names (the national tables keep them)."""
    fid = f["fixture"]["id"]
    for lu in f.get("lineups") or []:
        team, formation = (lu.get("team") or {}).get("id"), lu.get("formation")
        if not team:
            continue
        coach = lu.get("coach") or {}
        formations.append({"fixture_id": fid, "team_id": team, "formation": formation, "coach_id": coach.get("id"),
                           **({"coach_name": coach.get("name")} if names else {})})
        for st in lu.get("startXI") or []:
            pl = st.get("player") or {}
            if pl.get("id"):
                lineups.append({"fixture_id": fid, "team_id": team, "player_id": pl["id"], "grid": pl.get("grid"),
                                "role": positions.role(formation, pl.get("grid")),
                                **({"player_name": pl.get("name")} if names else {})})


def sync_cup_lineups(api, conn, batch_size=20):
    """Starting XIs, formations and coaches (fixture_lineups, fixture_formations) for the finished
    matches outside the per-match player leagues (cups, Europe) of the clubs in them, since
    CUP_LINEUPS_FROM (/fixtures?ids=, 20 per call). Their player stats aren't stored, so the player
    ratings stay league-only. fixtures.players_fetched_at marks them done."""
    pending = [r[0] for r in conn.execute(
        """select fixture_id from fixtures
           where players_fetched_at is null and status_short = any(%s) and not (league_id = any(%s))
             and kickoff >= %s and (home_team_id = any(%s) or away_team_id = any(%s))
           order by kickoff""",
        [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), CUP_LINEUPS_FROM,
         *[_current_player_league_teams(conn)] * 2])]
    log.info("Cup matches needing line-ups: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    now = datetime.now(timezone.utc)
    for i in range(0, len(pending), batch_size):
        formations, lineups, colors, done = [], [], [], []
        for f in api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size]))):
            capture_official(conn, f)
            fid = f["fixture"]["id"]
            colors += _home_colors(f)
            _starting_xis(f, formations, lineups)
            if f.get("lineups") or now - datetime.fromisoformat(f["fixture"]["date"]) > STATS_RETRY_WINDOW:
                done.append(fid)
        upsert(conn, "fixture_formations", _dedupe(formations, ("fixture_id", "team_id")),
               ["fixture_id", "team_id"], touch_updated_at=False)
        upsert(conn, "fixture_lineups", _dedupe(lineups, ("fixture_id", "player_id")),
               ["fixture_id", "player_id"], touch_updated_at=False)
        _store_colors(conn, colors)
        if done:
            conn.execute("update fixtures set players_fetched_at = now() where fixture_id = any(%s)", [done])
        conn.commit()
        if (i // batch_size) % 50 == 0:
            log.info("Cup line-ups %d/%d", i + batch_size, len(pending))


def _player_lines(f, grids, xi, names=False):
    """Each player's stat line in a /fixtures response (those with minutes), as fixture_players rows
    (with his name if names). grids: {player: (grid, role)} for starters; xi: {team: its official XI}."""
    fid, out = f["fixture"]["id"], []
    for team_block in f.get("players") or []:
        team_id = team_block["team"]["id"]
        for p in team_block.get("players") or []:
            games = (p.get("statistics") or [{}])[0].get("games") or {}
            minutes = _int(games.get("minutes"))
            if not minutes or not p["player"].get("id"):
                continue
            st = (p.get("statistics") or [{}])[0]
            g = lambda section, key: _int((st.get(section) or {}).get(key))
            out.append({"fixture_id": fid, "team_id": team_id, "player_id": p["player"]["id"],
                        # the official XI where there is one: the per-player substitute
                        # flag is sometimes false for subs too (11 + every sub "started")
                        "minutes": minutes,
                        "started": p["player"]["id"] in xi[team_id] if xi.get(team_id)
                        else games.get("substitute") is False,
                        "position": games.get("position"),
                        "rating": _parse_stat(games.get("rating")),
                        "goals": g("goals", "total"), "assists": g("goals", "assists"),
                        "shots": g("shots", "total"), "shots_on": g("shots", "on"),
                        "key_passes": g("passes", "key"), "passes": g("passes", "total"),
                        # per-match "accuracy" is the number of accurate passes
                        "passes_accurate": g("passes", "accuracy"),
                        "tackles": g("tackles", "total"), "interceptions": g("tackles", "interceptions"),
                        "blocks": g("tackles", "blocks"), "duels": g("duels", "total"),
                        "duels_won": g("duels", "won"), "dribbles": g("dribbles", "attempts"),
                        "dribbles_won": g("dribbles", "success"),
                        "fouls_committed": g("fouls", "committed"), "fouls_drawn": g("fouls", "drawn"),
                        "yellow_cards": g("cards", "yellow"), "red_cards": g("cards", "red"),
                        "saves": g("goals", "saves"), "goals_conceded": g("goals", "conceded"),
                        "penalties_saved": g("penalty", "saved"),
                        "dribbled_past": g("dribbles", "past"),
                        "penalties_committed": g("penalty", "commited"),   # sic (API spelling)
                        "penalties_won": g("penalty", "won"), "penalties_scored": g("penalty", "scored"),
                        "penalties_missed": g("penalty", "missed"),
                        "grid": grids.get(p["player"]["id"], (None, None))[0],
                        "role": grids.get(p["player"]["id"], (None, None))[1],
                        **({"player_name": p["player"].get("name")} if names else {})})
    return out


def _event_rows(f, suppressed):
    """fixture_events rows for one /fixtures?ids= item, in the feed's order; a suppressed player
    is stored as null."""
    fid, out = f["fixture"]["id"], []
    for seq, ev in enumerate(f.get("events") or []):
        time = ev.get("time") or {}
        who, other = (ev.get("player") or {}).get("id"), (ev.get("assist") or {}).get("id")
        out.append({"fixture_id": fid, "seq": seq, "team_id": (ev.get("team") or {}).get("id"),
                    "player_id": None if who in suppressed else who,
                    "assist_id": None if other in suppressed else other,
                    "elapsed": time.get("elapsed"), "extra": time.get("extra"),
                    "type": ev.get("type"), "detail": ev.get("detail")})
    return out


def _store_events(conn, fixture_ids, rows):
    """Replace the events of these fixtures (nothing until the 20261030 migration is applied)."""
    if not fixture_ids or not conn.execute("select to_regclass('public.fixture_events')").fetchone()[0]:
        return
    conn.execute("delete from fixture_events where fixture_id = any(%s)", [list(fixture_ids)])
    if rows:
        upsert(conn, "fixture_events", rows, ["fixture_id", "seq"], touch_updated_at=False)


def sync_match_events(api, conn, league_ids, batch_size=20):
    """The events of finished matches whose players were fetched before events were kept
    (/fixtures?ids=, 20 a call), newest first. Writes fixture_events only: the players' stats stay
    as they were. Saved call by call, so a run that stops is carried on by the next."""
    if not conn.execute("select to_regclass('public.fixture_events')").fetchone()[0]:
        return
    pending = [r[0] for r in conn.execute(
        """select f.fixture_id from fixtures f
           where f.players_fetched_at < now() - interval '1 day' and f.status_short = any(%s) and f.league_id = any(%s)
             and exists (select 1 from fixture_players p where p.fixture_id = f.fixture_id)
             and not exists (select 1 from fixture_events e where e.fixture_id = f.fixture_id)
           order by f.kickoff desc""", [list(config.FINISHED_STATUSES), list(league_ids)])]
    log.info("Matches needing events: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    suppressed, held = suppression.load()["players"], 0
    for i in range(0, len(pending), batch_size):
        found = [f for f in api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size]))) if f.get("events")]
        _store_events(conn, [f["fixture"]["id"] for f in found], [r for f in found for r in _event_rows(f, suppressed)])
        conn.commit()
        held += len(found)
        if (i // batch_size) % 50 == 0:
            log.info("Match events %d/%d", min(i + batch_size, len(pending)), len(pending))
    log.info("Match events stored for %d of %d matches", held, len(pending))


def sync_fixture_players(api, conn, league_ids, batch_size=20):
    """Per-match player minutes for finished fixtures not fetched yet (/fixtures?ids=), and the
    match events that come with them (fixture_events)."""
    pending = [r[0] for r in conn.execute(
        """select fixture_id from fixtures
           where players_fetched_at is null and status_short = any(%s) and league_id = any(%s)
           order by kickoff""", [list(config.FINISHED_STATUSES), list(league_ids)])]
    log.info("Fixtures needing player minutes: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    now = datetime.now(timezone.utc)
    for i in range(0, len(pending), batch_size):
        resp = api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size])))
        rows, done, formations, colors, events, with_events = [], [], [], [], [], []
        suppressed = suppression.load()["players"]
        for f in resp:
            capture_official(conn, f)
            fid = f["fixture"]["id"]
            if f.get("events"):
                with_events.append(fid)
                events += _event_rows(f, suppressed)
            colors += _home_colors(f)
            grids = {}                               # player -> (grid, role) for starters
            xi = {}                                  # team -> its official starting XI (player ids)
            for lu in f.get("lineups") or []:
                formation = lu.get("formation")
                if lu.get("team", {}).get("id"):
                    formations.append({"fixture_id": fid, "team_id": lu["team"]["id"], "formation": formation,
                                       "coach_id": (lu.get("coach") or {}).get("id")})
                for st in lu.get("startXI") or []:
                    pl = st.get("player") or {}
                    if pl.get("id"):
                        grids[pl["id"]] = (pl.get("grid"), positions.role(formation, pl.get("grid")))
                        xi.setdefault(lu.get("team", {}).get("id"), set()).add(pl["id"])
            rows += _player_lines(f, grids, xi)
            kickoff = datetime.fromisoformat(f["fixture"]["date"])
            if f.get("players") or now - kickoff > STATS_RETRY_WINDOW:
                done.append(fid)
        upsert(conn, "fixture_players", _dedupe(rows, ("fixture_id", "player_id")),
               ["fixture_id", "player_id"], touch_updated_at=False)
        upsert(conn, "fixture_formations", _dedupe(formations, ("fixture_id", "team_id")),
               ["fixture_id", "team_id"], touch_updated_at=False)
        _store_colors(conn, colors)
        _store_events(conn, with_events, events)
        if done:
            conn.execute("update fixtures set players_fetched_at = now() where fixture_id = any(%s)", [done])
        conn.commit()
        if (i // batch_size) % 50 == 0:
            log.info("Player minutes %d/%d", i + len(resp), len(pending))


def sync_other_players(api, conn, league_ids, batch_size=20):
    """Each player's stat line in the finished matches of config.OTHER_PLAYER_LEAGUES (/fixtures?ids=,
    20 a call), newest first, into other_fixture_players, which no model reads: the ranks read every
    row of fixture_players. Nothing else is written. other_fixture_players_fetched marks a match
    done; saved call by call, so a run that stops is carried on by the next."""
    if not conn.execute("select to_regclass('public.other_fixture_players_fetched')").fetchone()[0]:
        log.info("other_fixture_players isn't there yet (db/migrations/20261229_other_league_players.sql)")
        return
    pending = [r[0] for r in conn.execute(
        """select f.fixture_id from fixtures f
           where f.status_short = any(%s) and f.league_id = any(%s) and f.kickoff >= %s
             and not exists (select 1 from other_fixture_players_fetched d where d.fixture_id = f.fixture_id)
           order by f.kickoff desc""",
        [list(config.FINISHED_STATUSES), list(league_ids), config.OTHER_PLAYERS_FROM])]
    log.info("Other leagues' matches needing players: %d (~%d API calls)", len(pending), -(-len(pending) // batch_size))
    now, held = datetime.now(timezone.utc), 0
    for i in range(0, len(pending), batch_size):
        rows, done = [], []
        for f in api.get("fixtures", ids="-".join(map(str, pending[i:i + batch_size]))):
            grids, xi = {}, {}
            for lu in f.get("lineups") or []:
                for st in lu.get("startXI") or []:
                    pl = st.get("player") or {}
                    if pl.get("id"):
                        grids[pl["id"]] = (pl.get("grid"), positions.role(lu.get("formation"), pl.get("grid")))
                        xi.setdefault((lu.get("team") or {}).get("id"), set()).add(pl["id"])
            rows += _player_lines(f, grids, xi)
            if f.get("players") or now - datetime.fromisoformat(f["fixture"]["date"]) > STATS_RETRY_WINDOW:
                done.append({"fixture_id": f["fixture"]["id"]})
        upsert(conn, "other_fixture_players", _dedupe(rows, ("fixture_id", "player_id")),
               ["fixture_id", "player_id"], touch_updated_at=False)
        upsert(conn, "other_fixture_players_fetched", done, ["fixture_id"], touch_updated_at=False)
        conn.commit()
        held += len(done)
        if (i // batch_size) % 50 == 0:
            log.info("Other leagues' players %d/%d", min(i + batch_size, len(pending)), len(pending))
    log.info("Other leagues' players stored for %d of %d matches", held, len(pending))


@monitored("injuries", conn_index=1)
def sync_injuries_fixtures(api, conn, fixture_ids, clubs=None):
    """Refresh the injury list for specific fixtures (one call each) - used close to kickoff.
    clubs: keep only these teams' players, as in sync_injuries."""
    rows = {}
    for fid, resp in _each_fixture(api, "injuries", fixture_ids):
        for item in resp:
            p, lg = item.get("player") or {}, item.get("league") or {}
            if p.get("id") and (clubs is None or item["team"]["id"] in clubs):
                rows[(fid, p["id"])] = {
                    "fixture_id": fid, "player_id": p["id"], "team_id": item["team"]["id"],
                    "league_id": lg.get("id"), "season": lg.get("season"),
                    "type": p.get("type"), "reason": p.get("reason"),
                }
    upsert(conn, "injuries", list(rows.values()), ["fixture_id", "player_id"])
    conn.commit()
    log.info("Injuries for %d fixtures: %d players", len(fixture_ids), len(rows))
