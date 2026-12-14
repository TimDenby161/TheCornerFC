"""Match-day run (GitHub Actions every 30 minutes).

For matches kicking off in the next WINDOW_HOURS: refresh odds (so the last price before
kickoff is kept as the closing price) and injury lists, re-project, place 'late' paper bets,
re-pick predicted XIs whose injury lists changed, refresh results of matches that kicked off
recently, and settle finished bets. Official XIs
published shortly before kickoff are recorded as evidence only; projections do not use them.
National team matches (national_fixtures) get their results refreshed the same way; their
projections are the nightly run's (national_predictions.py: nothing they use changes on the day).
"""
import logging
from datetime import datetime, timedelta, timezone

from ..models import betting, match_trees, player_ratings, predictions
from .. import config
from ..fantasy_games import fantasy_snapshots
from .db import upsert
from .ingest import (_national_rows, _store_fixtures, player_clubs, sync_injuries_fixtures,
                     sync_odds_fixtures)
from ..evidence.lineup_snapshots import capture_official
from ..publish.export import refresh_match_states
from .beat_the_model import score_bots_safely as score_beat_the_model_bots
from .beat_the_model import score_lineups_safely as score_beat_the_model_lineups
from .beat_the_model import score_safely as score_beat_the_model

log = logging.getLogger(__name__)

WINDOW_HOURS = 3
REARRANGED_HOURS = 3          # a game still marked postponed this close to its kick-off is looked up again
MAX_ODDS_CALLS = 250
LINEUP_WINDOW_MINUTES = 70   # XIs are published about an hour before kickoff; runs are 30 minutes apart
MAX_LINEUP_CALLS = 10        # 20 fixtures per call
PLAYER_CLUB_DAYS = 400       # a club counts as a player-data club if it played in one of those leagues this recently
CUP_INJURY_MINUTES = (60, 90)  # a cup tie's injury list is refreshed once, in the run this far before kickoff


def run_matchday(api, conn):
    now = datetime.now(timezone.utc)

    # Results for matches that kicked off in the last few hours, and any still marked postponed
    # that kick off in the next few (a rearranged game API-Football hasn't marked on yet)
    recent = [r[0] for r in conn.execute(
        """select fixture_id from fixtures
           where (kickoff between %s and %s and status_short not in ('FT', 'AET', 'PEN', 'CANC'))
              or (kickoff between %s and %s and status_short = 'PST')""",
        [now - timedelta(hours=5), now, now, now + timedelta(hours=REARRANGED_HOURS)])]
    for i in range(0, len(recent), 20):
        _store_fixtures(conn, api.get("fixtures", ids="-".join(map(str, recent[i:i + 20]))))
        conn.commit()
    refresh_match_states(conn, recent)      # the site's rows, between nightly exports
    score_beat_the_model(conn)              # the game's picks of matches that have finished
    score_beat_the_model_lineups(conn)      # its line-ups: the model's XI frozen at the close, then scored
    score_beat_the_model_bots(conn)         # its bots, after the players
    refresh_national_results(api, conn, now)

    # Leagues where bookmaker odds are actually available (seen in the last 30 days)
    odds_leagues = [r[0] for r in conn.execute(
        """select distinct f.league_id from odds o join fixtures f using (fixture_id)
           where f.kickoff > %s""", [now - timedelta(days=30)])]
    upcoming = conn.execute(
        """select fixture_id, league_id from fixtures
           where status_short in ('NS', 'TBD') and kickoff > %s and kickoff <= %s
           order by kickoff""", [now, now + timedelta(hours=WINDOW_HOURS)]).fetchall()
    national = national_with_odds(conn, now)
    with_odds = ([f for f, l in upcoming if l in odds_leagues] + national)[:MAX_ODDS_CALLS]
    injury_fixtures = [f for f, l in upcoming if l in config.INJURY_MODEL_LEAGUES]
    cup_injury_fixtures = cup_injury_due(conn, now) if any(
        l in config.CUP_INJURY_LEAGUES for _, l in upcoming) else []
    log.info("Match day: %d upcoming in %dh (%d with odds, %d with injury lists, %d cup), %d recent results",
             len(upcoming), WINDOW_HOURS, len(with_odds), len(injury_fixtures),
             len(cup_injury_fixtures), len(recent))

    capture_prekickoff_lineups(api, conn, now)
    if with_odds:
        sync_odds_fixtures(api, conn, with_odds)
    if injury_fixtures:
        sync_injuries_fixtures(api, conn, injury_fixtures)
    if cup_injury_fixtures:
        # the opponents' list is kept only if they are a player-data club too
        sync_injuries_fixtures(api, conn, cup_injury_fixtures, player_clubs(conn))
    if upcoming:
        # late team news: a player newly on (or off) an injury list changes the predicted XI
        # before the projections below read its line ratings (no API call, no player history)
        repick_safely(conn, [f for f, _ in upcoming])
        predictions.update_predictions(conn, [f for f, _ in upcoming])
        match_trees.update_safely(conn, [f for f, _ in upcoming])          # before anything reads them
        # evidence only, Premier League only: without one in the window it still read the league's
        # whole player history first, 48 runs a day (Supabase egress 0.5 to 4.3 GB a day, 2026-10-17)
        pl = [f for f, league in upcoming if league == fantasy_snapshots.PL]
        if pl:
            fantasy_snapshots.capture_safely(conn, pl)
    if upcoming or national:      # a national match keeps the nightly run's projection
        betting.place_late(conn)
    betting.settle_bets(conn)


def repick_safely(conn, fixture_ids):
    """player_ratings.repick_lineups, and the run goes on without it if it fails: the XI then
    stays the nightly one, as before (one failed step must not cost the run its bets)."""
    try:
        return player_ratings.repick_lineups(conn, fixture_ids)
    except Exception:
        log.exception("Predicted XIs not re-picked")
        conn.rollback()
        return None


def _player_club(side):
    """SQL: the fixture's side (home_team_id or away_team_id) played in a player-data league within
    PLAYER_CLUB_DAYS before now (two lookups, each on its own team index)."""
    return " or ".join(
        f"""exists (select 1 from fixtures p where p.{column} = f.{side} and p.league_id = any(%(leagues)s)
                   and p.kickoff < %(now)s and p.kickoff > %(since)s)"""
        for column in ("home_team_id", "away_team_id"))


def cup_injury_due(conn, now):
    """Cup and European fixtures (config.CUP_INJURY_LEAGUES) with a player-data club on either
    side, kicking off CUP_INJURY_MINUTES from now: one injury-list call each, in the one run that
    falls in that half hour (the nightly run fetched each competition's whole list already)."""
    return [f for (f,) in conn.execute(
        f"""select f.fixture_id from fixtures f
           where f.status_short in ('NS', 'TBD') and f.kickoff > %(from)s and f.kickoff <= %(until)s
             and f.league_id = any(%(cups)s)
             and (({_player_club("home_team_id")}) or ({_player_club("away_team_id")}))
           order by f.kickoff""",
        {"now": now, "from": now + timedelta(minutes=CUP_INJURY_MINUTES[0]),
         "until": now + timedelta(minutes=CUP_INJURY_MINUTES[1]),
         "since": now - timedelta(days=PLAYER_CLUB_DAYS), "leagues": config.MATCH_PLAYER_LEAGUES,
         "cups": config.CUP_INJURY_LEAGUES})]


def capture_prekickoff_lineups(api, conn, now):
    """Official XIs kicking off within LINEUP_WINDOW_MINUTES that don't yet have both teams' XI
    recorded before kickoff (experiments/prospective P3): every fixture in a player-data league,
    and cup and European ties between two clubs from those leagues (their players are ranked, so
    the line-up term and the rotation research can use them; owner's yes to the calls, 2026-10-30).
    Evidence only."""
    due = [f for (f,) in conn.execute(
        f"""select f.fixture_id from fixtures f
           where f.status_short in ('NS', 'TBD') and f.kickoff > %(now)s and f.kickoff <= %(until)s
             and (f.league_id = any(%(leagues)s)
                  or (({_player_club("home_team_id")}) and ({_player_club("away_team_id")})))
             and (select count(distinct o.team_id) from official_lineup_snapshots o
                  where o.fixture_id = f.fixture_id and o.captured_at < f.kickoff) < 2
           order by f.kickoff""",
        {"now": now, "until": now + timedelta(minutes=LINEUP_WINDOW_MINUTES),
         "since": now - timedelta(days=PLAYER_CLUB_DAYS), "leagues": config.MATCH_PLAYER_LEAGUES})]
    due = due[:20 * MAX_LINEUP_CALLS]
    for i in range(0, len(due), 20):
        for f in api.get("fixtures", ids="-".join(map(str, due[i:i + 20]))):
            capture_official(conn, f)
        conn.commit()
    if due:
        log.info("Pre-kickoff line-ups checked for %d fixtures", len(due))


def national_with_odds(conn, now):
    """Projected national team matches kicking off within WINDOW_HOURS that the nightly run found
    odds for (ingest.sync_national_odds), so their last price before kickoff is refreshed like a
    club's. One call each, so not the youth and unranked sides' matches, which nothing compares."""
    if not conn.execute("select to_regclass('public.national_fixture_predictions')").fetchone()[0]:
        return []
    return [r[0] for r in conn.execute(
        """select nf.fixture_id from national_fixtures nf
           where nf.status_short in ('NS', 'TBD') and nf.kickoff > %s and nf.kickoff <= %s
             and exists (select 1 from national_fixture_predictions p where p.fixture_id = nf.fixture_id)
             and exists (select 1 from odds o where o.fixture_id = nf.fixture_id)
           order by nf.kickoff""", [now, now + timedelta(hours=WINDOW_HOURS)])]


def refresh_national_results(api, conn, now):
    """Scores and statuses of national team matches that kicked off in the last few hours, as
    run_matchday does for club matches (20 per call). Nothing before the national_fixtures
    migration. Returns the number of matches asked for."""
    if not conn.execute("select to_regclass('public.national_fixtures')").fetchone()[0]:
        return 0
    recent = [r[0] for r in conn.execute(
        """select fixture_id from national_fixtures
           where kickoff between %s and %s and status_short not in ('FT', 'AET', 'PEN', 'CANC')""",
        [now - timedelta(hours=5), now])]
    for i in range(0, len(recent), 20):
        items = api.get("fixtures", ids="-".join(map(str, recent[i:i + 20])))
        upsert(conn, "national_fixtures", _national_rows(conn, items), ["fixture_id"])
        conn.commit()
    if recent:
        log.info("Match day: %d recent national team results", len(recent))
    return len(recent)
