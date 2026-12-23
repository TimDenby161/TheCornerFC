"""Penalties from the match events (fixture_events): each taker's scored and missed and each
keeper's faced and kept out, season by season, for his page. League matches only.
"""
import logging
from collections import defaultdict

from .. import config

# the export's one log, whichever module writes to it
log = logging.getLogger("thecornerfc.publish.export")

COVERED = 0.98      # a league's season counts as fetched when this share of its matches has events


def tally(kicks, apps, covered):
    """{player: {"taken": [[season, scored, missed]], "faced": [[season, faced, kept out]]}}, newest
    season first. kicks: (fixture, team, taker or None, scored, minute). A player with a league
    season whose events aren't all in is left out: half a count would read as a whole one."""
    fixtures = {k[0] for k in kicks}
    sides, keepers, played, seasons = {}, defaultdict(list), defaultdict(set), {}
    for r in apps:
        if r[9] not in config.MATCH_PLAYER_LEAGUES or r[10] not in config.FINISHED_STATUSES or r[3] <= 0:
            continue
        played[r[2]].add((r[9], r[8]))
        if r[0] in fixtures:
            seasons[r[0]] = r[8]
            sides[r[0], r[2]] = r[1]
            if r[5] == "G":
                keepers[r[0]].append((not r[4], r[1], r[2], r[3]))      # the starter first
    taken, faced = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for fixture, team, taker, scored, minute in kicks:
        if fixture not in seasons:
            continue
        season = seasons[fixture]
        if taker is not None:
            taken[taker, season][0 if scored else 1] += 1
        side = sides.get((fixture, taker), team)
        against = sorted(k for k in keepers[fixture] if k[1] != side)
        if against:
            # the starter until he went off, then the one who came on
            _, _, keeper, minutes = against[0]
            if len(against) > 1 and (minute or 0) > minutes:
                keeper = against[1][2]
            faced[keeper, season][0] += 1
            faced[keeper, season][1] += not scored
    out = defaultdict(dict)
    for name, counts in (("taken", taken), ("faced", faced)):
        for player, season in sorted(counts, key=lambda k: -k[1]):
            if played[player] and played[player] <= covered:
                out[player].setdefault(name, []).append([season, *counts[player, season]])
    return dict(out)


def penalties(conn, apps):
    """tally() from the database; nothing before the events table is there."""
    if not conn.execute("select to_regclass('public.fixture_events')").fetchone()[0]:
        return {}
    covered = {(league, season) for league, season, n, held in conn.execute(
        """select f.league_id, f.season, count(*),
                  count(*) filter (where exists (select 1 from fixture_events e where e.fixture_id = f.fixture_id))
           from fixtures f where f.league_id = any(%s) and f.status_short = any(%s)
             and exists (select 1 from fixture_players p where p.fixture_id = f.fixture_id)
           group by 1, 2""", [list(config.MATCH_PLAYER_LEAGUES), list(config.FINISHED_STATUSES)]) if held >= COVERED * n}
    # a shoot-out's kicks are listed as penalties at 120 minutes: not part of the match
    kicks = conn.execute(
        """select e.fixture_id, e.team_id, e.player_id, e.detail = 'Penalty', e.elapsed
           from fixture_events e join fixtures f using (fixture_id)
           where e.type = 'Goal' and e.detail in ('Penalty', 'Missed Penalty') and f.league_id = any(%s)
             and not (f.status_short = 'PEN' and e.elapsed >= 120)""", [list(config.MATCH_PLAYER_LEAGUES)]).fetchall()
    out = tally(kicks, apps, covered)
    log.info("Penalties for %d players (%d league seasons with every match's events)", len(out), len(covered))
    return out
