"""The Finishing score on the players list, from real shot positions (the owner's decision,
2026-12-31; guide/player-ranks.md). Shown on the site only: Ability, line-ups, match chances and
the bets read the players' own ratings (models/player_ratings.py), which have never seen it.

A player's expected goals per 90 without penalties, this season's in full and last season's at
LAST_SEASON, plus a small part of the goals he scores above them, each match divided by how much
easier its league is to score in. EVEN_MINUTES of the average for his position are then added, so
someone who has hardly played sits near an ordinary player there until his own matches say more.
Everyone who has a Finishing score keeps one.
"""
import logging
from bisect import bisect_left
from collections import defaultdict

from .. import config
from ..models.player_ratings import STATS, player_xg
from ..models.positions import GROUPS

# the export's one log, whichever module writes to it
log = logging.getLogger("thecornerfc.publish.export")

LAST_SEASON = 0.7           # what a match last season counts beside one this season (experiments/real_xg_finishing)
EVEN_MINUTES = 1000         # 700 fits a little closer; this orders players as well and trusts few minutes less
ABOVE_K = 40                # expected goals after which half of his goals above them count
SAMPLE_MINUTES = 900        # the score is his place among players with this many minutes over the two seasons
# How many more expected goals the same attacker gets in each league than in the average of England,
# Spain, Italy, Germany and France's top ones: his seasons since 2020 set against each other
LEAGUE_EASE = {39: 0.89, 135: 0.95, 140: 0.97, 40: 1.08, 61: 1.09, 78: 1.10, 307: 1.15, 253: 1.19, 203: 1.21,
               41: 1.31, 88: 1.34, 42: 1.38, 103: 1.49}
_ON, _GOALS = (11 + STATS.index(k) - 3 for k in ("shots_on", "goals"))


def real_xg(conn):
    """{fixture: {player: [expected goals, goals]}}; nothing before the table is there or filled."""
    if conn.execute("select to_regclass('public.fixture_real_xg')").fetchone()[0] is None:
        return {}
    return {f: {int(p): v for p, v in players.items()}
            for f, players in conn.execute("select fixture_id, players from fixture_real_xg") if players is not None}


def two_seasons(apps, real):
    """{player: [weighted minutes, expected goals, goals, minutes]} over this season and last in each
    league. A match without real shots, or where his weren't placed, has the ranks' estimate (MC-0084)."""
    apps = [r for r in apps if r[9] in LEAGUE_EASE and r[10] in config.FINISHED_STATUSES and r[3] > 0]
    latest = defaultdict(int)
    for r in apps:
        latest[r[9]] = max(latest[r[9]], r[8])
    out = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
    for r in player_xg([r for r in apps if r[8] >= latest[r[9]] - 1]):
        shots = real.get(r[0])
        if shots is not None and (r[2] in shots or not r[_ON]):
            xg, goals = shots.get(r[2], (0.0, 0))
        else:
            xg, goals = r[-2], r[_GOALS] or 0
        weight = 1 if r[8] == latest[r[9]] else LAST_SEASON
        entry = out[r[2]]
        entry[0] += weight * r[3]
        entry[1] += weight * xg / LEAGUE_EASE[r[9]]
        entry[2] += weight * goals / LEAGUE_EASE[r[9]]
        entry[3] += r[3]
    return dict(out)


def finishing_scores(positions, apps, real):
    """{player: 0-100} for the players in positions {player: main position}."""
    totals = {p: t for p, t in two_seasons(apps, real).items() if GROUPS.get(positions.get(p)) not in (None, "GK")}
    average = defaultdict(lambda: [0.0, 0.0])
    for p, (minutes, xg, _, _) in totals.items():
        average[GROUPS[positions[p]]][0] += minutes
        average[GROUPS[positions[p]]][1] += xg
    rate = {}
    for p, (minutes, xg, goals, _) in totals.items():
        everyone = average[GROUPS[positions[p]]]
        above = (goals - xg) * xg / (xg + ABOVE_K)
        rate[p] = (xg + above + EVEN_MINUTES * everyone[1] / everyone[0]) / (minutes + EVEN_MINUTES)
    sample = sorted(v for p, v in rate.items() if totals[p][3] >= SAMPLE_MINUTES)
    return {p: round(100 * bisect_left(sample, v) / len(sample), 3) for p, v in rate.items()} if sample else {}


def with_real_finishing(conn, skills, positions, apps):
    """skills {player: {skill: 0-100}} with each Finishing score there worked out from real shots. As
    they were while there are none; a player with no match in either season keeps the score he had."""
    real = real_xg(conn)
    if not real:
        return skills
    listed = {p for p, s in skills.items() if s and "finishing" in s}
    scores = finishing_scores({p: positions.get(p) for p in listed}, apps, real)
    log.info("Finishing from real shots for %d of %d players (%d matches)", len(scores), len(listed), len(real))
    return {p: {**s, "finishing": scores[p]} if p in scores else s for p, s in skills.items()}
