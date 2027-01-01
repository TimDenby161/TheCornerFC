"""Each player's expected goals from where his shots were taken (PitchAPI; the owner's decision,
2026-12-31), into fixture_real_xg. By the owner's decision it is for the Finishing score on the
players list only (publish/site_finishing.py): nothing in models/ reads the table (tests/test_real_xg.py).

One request a match, once, for this season and last in the 13 leagues with per-match player stats.
Its matches are paired with ours by kick-off and score, which gives its teams' ids; its players
with ours by name, within the side that played.
"""
import html
import json
import logging
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

import requests

from .. import config
from ..privacy.suppression import load as suppressed

log = logging.getLogger(__name__)

BASE_URL = "https://api.pitchapi.dev/v1"
LEAGUES = {39: "l_4WFCIZ", 40: "l_4DWyTT", 41: "l_0ahLw8", 42: "l_1W6idJ", 140: "l_0ErfuF", 135: "l_0ALvwF",
           78: "l_1Isor4", 61: "l_3FJFUl", 203: "l_0S1uaf", 88: "l_4H43wr", 253: "l_0eg6C9", 103: "l_0uqFK8",
           307: "l_0Lpz1f"}       # ours: theirs
MATCHES_A_RUN = 2000              # so the first runs, with two seasons to fetch, stay short,
SECONDS_A_RUN = 600               # and inside the step's 15 minutes however slow the night is
GIVE_UP = timedelta(days=14)      # a match still without shots this long after kick-off isn't asked for again
FAILURES = 5                      # this many failures in a row end the run
QUOTA_LEFT = 1000                 # stop with this many of the day's 15,000 requests left
GAP = 0.13                        # seconds between requests (their limit is 10 a second)
KICKOFF_SLACK = timedelta(hours=2)
_LETTERS = str.maketrans({"ı": "i", "ø": "o", "Ø": "o", "ł": "l", "Ł": "l", "đ": "d", "Đ": "d", "ß": "ss", "æ": "ae", "Æ": "ae",
                          "þ": "th", "Þ": "th", "ð": "d", "Ð": "d", "'": None, "’": None, "\u00ad": None})
SAME_SPELLING = 0.75              # how alike two surnames must be to be one name spelt two ways (Tsigankov, Tsygankov)
PARTICLES = {"al", "el", "de", "da", "do", "dos", "das", "di", "del", "della", "la", "le", "van", "von", "der", "den", "ben",
             "bin", "abu", "ibn", "st", "jr", "junior", "filho", "neto"}


class Refused(RuntimeError):
    """The key isn't accepted: nothing else will be answered either."""


class PitchApi:
    def __init__(self, key):
        self.session = requests.Session()
        self.session.headers.update({"X-API-KEY": key.strip(), "User-Agent": "football-data/1.0"})
        self.left, self.last = None, 0.0

    def get(self, path):
        """The data of one request, or None where it has none. Three tries; the key is in a header, so
        an error's address never carries it."""
        for attempt in range(3):
            time.sleep(max(0.0, self.last + GAP - time.monotonic()))
            self.last = time.monotonic()
            try:
                answer = self.session.get(BASE_URL + path, timeout=20)
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(3)
                continue
            left = answer.headers.get("x-quota-remaining")
            self.left = int(left) if left and left.isdigit() else self.left
            if answer.status_code == 404:
                return None
            if answer.status_code == 403 and "PLAN_UPGRADE_REQUIRED" in answer.text:
                log.info("PitchAPI: not on the free plan: %s", path)      # a season it no longer gives away
                return None
            if answer.status_code in (401, 403):
                raise Refused(f"PitchAPI refused the key ({answer.status_code})")
            if answer.status_code == 429 or answer.status_code >= 500:
                time.sleep(5)
                continue
            answer.raise_for_status()
            return answer.json().get("data")
        raise RuntimeError("PitchAPI didn't answer after three tries")

    def spent(self):
        return self.left is not None and self.left <= QUOTA_LEFT


def words(name):
    folded = unicodedata.normalize("NFKD", html.unescape(name or "").translate(_LETTERS))
    return "".join(c if c.isalnum() else " " for c in folded if not unicodedata.combining(c)).lower().split()


def _surname(parts):
    return next((w for w in reversed(parts) if w not in PARTICLES), parts[-1])


def likeness(theirs, name, full):
    """How well their name fits our player's (name as listed, "E. Haaland", and his full names). 0
    unless they share a surname: one's last word is somewhere in the other, "al" and the like not counting,
    or the two surnames are nearly the same and so is the first letter."""
    his, listed = words(theirs), words(name)
    every = set(listed) | set(words(full))
    if not his or not listed:
        return 0
    if his != listed and not (({his[-1]} & every | {listed[-1]} & set(his)) - PARTICLES):
        surname, ours = _surname(his), _surname(listed)
        if len(his) > 1 and len(listed) > 1 and his[0][0] == listed[0][0] and min(len(surname), len(ours)) > 3:
            alike = SequenceMatcher(None, surname, ours, autojunk=False).ratio()
            return alike / 2 if alike >= SAME_SPELLING else 0       # below any name that agrees
        return 0
    shared = len(set(his) & every)
    return (shared / len(set(his)) + (0.5 if listed and listed[-1] == his[-1] else 0)
            + (0.25 if listed and listed[0][0] == his[0][0] else 0))


def pair_matches(theirs, ours):
    """{their match id: (our fixture, {their team: ours})}. ours: (fixture, kickoff, home, away, home
    goals, away goals). Matches at the same time with the same score vote for which team is which."""
    kickoff = {m["id"]: datetime.fromisoformat(m["time_utc"].replace("Z", "+00:00")) for m in theirs}
    votes = defaultdict(Counter)
    for m in theirs:
        for f in ours:
            if abs(f[1] - kickoff[m["id"]]) < KICKOFF_SLACK and (f[4], f[5]) == (m["score_home"], m["score_away"]):
                votes[m["home_team"]["id"]][f[2]] += 1
                votes[m["away_team"]["id"]][f[3]] += 1
    # a team is known once one of ours leads its votes outright (two games level at the same time tie)
    team = {}
    for t, v in votes.items():
        (first, n), *rest = v.most_common(2)
        if not rest or rest[0][1] < n:
            team[t] = first
    out = {}
    for m in theirs:
        home, away = m["home_team"]["id"], m["away_team"]["id"]
        same = [f for f in ours if (f[2], f[3]) == (team.get(home), team.get(away))
                and abs(f[1] - kickoff[m["id"]]) < timedelta(days=3)]
        if len(same) == 1:
            out[m["id"]] = (same[0][0], {home: same[0][2], away: same[0][3]})
    claims = Counter(fixture for fixture, _ in out.values())
    return {m: pair for m, pair in out.items() if claims[pair[0]] == 1}


def match_players(shots, teams, sides):
    """({our player: [expected goals, goals]}, how many shooters weren't placed) for a match,
    penalties and shoot-outs left out (someone with only a penalty is there, at nothing). sides: {our team: [(player, name, full names)]}."""
    his = {}
    for period in shots.get("periods") or []:
        if period.get("period") == "PenaltyShootout":
            continue
        for shot in period.get("shots") or []:
            if not shot.get("player"):
                continue
            entry = his.setdefault(shot["player"]["id"], [shot["player"]["name"], teams.get(shot.get("team_id")), 0.0, 0])
            if shot.get("situation") == "Penalty" or shot.get("expected_goals") is None:
                continue
            entry[2] += shot["expected_goals"]
            entry[3] += shot.get("event_type") == "Goal"
    fits = sorted(((likeness(name, listed, full), them, player) for them, (name, side, _, _) in his.items()
                   for player, listed, full in sides.get(side, ())), key=lambda f: (-f[0], f[1], f[2]))
    placed, taken = {}, set()
    for fit, them, player in fits:
        if fit and them not in placed and player not in taken:
            placed[them] = player
            taken.add(player)
    return ({player: [round(his[them][2], 3), his[them][3]] for them, player in placed.items()}, len(his) - len(placed))


def sync(conn, api):
    """Fetch the matches not held yet, newest first. True if the table is there."""
    if conn.execute("select to_regclass('public.fixture_real_xg')").fetchone()[0] is None:
        log.warning("fixture_real_xg isn't there yet (db/migrations/20261231_fixture_real_xg.sql): nothing fetched")
        return False
    fixtures = defaultdict(list)
    seasons = defaultdict(set)
    for league, season, *row in conn.execute(
            """select f.league_id, f.season, f.fixture_id, f.kickoff, f.home_team_id, f.away_team_id, f.home_goals, f.away_goals
               from fixtures f join (select league_id, max(season) latest from fixtures
                                     where league_id = any(%s) and status_short = any(%s) group by 1) l using (league_id)
               where f.season >= l.latest - 1 and f.status_short = any(%s) and f.home_goals is not null""",
            [list(LEAGUES), list(config.FINISHED_STATUSES), list(config.FINISHED_STATUSES)]):
        fixtures[league].append(tuple(row))
        seasons[league].add(season)
    held = {r[0] for r in conn.execute("select fixture_id from fixture_real_xg")}
    listed = {entry["id"]: entry["seasons"] for entry in _rows(api.get("/leagues"), "leagues")}
    wanted, unpaired = [], 0
    for league, ours in fixtures.items():
        if all(f[0] in held for f in ours):
            continue
        for season in [s for s in listed.get(LEAGUES[league], []) if int(s[:4]) in seasons[league]]:
            theirs = [m for m in _rows(api.get(f"/leagues/{LEAGUES[league]}/matches?season={season}"), "matches")
                      if m.get("status") == "finished"]
            pairs = pair_matches(theirs, ours)
            unpaired += len(theirs) - len(pairs)
            wanted += [(m["time_utc"], m["id"], *pairs[m["id"]]) for m in theirs
                       if m["id"] in pairs and pairs[m["id"]][0] not in held]
    wanted.sort(key=lambda w: w[0], reverse=True)
    out = suppressed()["players"]
    too_old = (datetime.now(timezone.utc) - GIVE_UP).isoformat()
    stored = missed = failed = 0
    started = time.monotonic()
    for kickoff, match, fixture, teams in wanted[:MATCHES_A_RUN]:
        if api.spent() or time.monotonic() - started > SECONDS_A_RUN:
            log.info("PitchAPI: this run's time or the day's allowance is used; the rest wait for the next run")
            break
        sides = defaultdict(list)
        for team, player, name, full in conn.execute(
                """select fp.team_id, fp.player_id, p.name, concat_ws(' ', p.firstname, p.lastname)
                   from fixture_players fp join players p using (player_id) where fp.fixture_id = %s""", [fixture]):
            sides[team].append((player, name, full))
        if len(sides) < 2:
            continue                                       # our own player stats aren't all in yet
        try:
            shots = api.get(f"/matches/{match}/shots")
        except Refused:
            conn.commit()
            raise
        except (requests.RequestException, RuntimeError) as err:
            failed += 1
            log.warning("PitchAPI match %s: %s", match, type(err).__name__)
            if failed == FAILURES:
                break
            continue
        failed = 0
        if shots and shots.get("periods"):
            players, lost = match_players(shots, teams, sides)
        elif kickoff < too_old:
            players, lost = None, 0                        # it has none: kept as null, so the estimate stands
        else:
            continue                                       # not there yet: asked for again next time
        missed += lost
        conn.execute("""insert into fixture_real_xg (fixture_id, players) values (%s, %s)
                        on conflict (fixture_id) do update set players = excluded.players, fetched_at = now()""",
                     [fixture, json.dumps(players and {p: v for p, v in players.items() if p not in out}, separators=(",", ":"))])
        stored += 1
        if stored % 100 == 0:
            conn.commit()
    # seasons the score no longer reads
    conn.execute("""delete from fixture_real_xg x using fixtures f,
                        (select league_id, max(season) latest from fixtures where status_short = any(%s) group by 1) l
                    where f.fixture_id = x.fixture_id and l.league_id = f.league_id and f.season < l.latest - 1""",
                 [list(config.FINISHED_STATUSES)])
    conn.commit()
    log.info("Real expected goals for %d more matches (%d still to fetch, %d without a match of ours, %d shooters not placed)",
             stored, len(wanted) - stored, unpaired, missed)
    return True


def _rows(data, name):
    return (data if isinstance(data, list) else (data or {}).get(name)) or []
