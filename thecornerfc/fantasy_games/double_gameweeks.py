"""Likely blank and double gameweeks: league matches a cup tie would push out of their weekend, and
the midweek each would most likely move to, with the chance of it (guide/fantasy-expected-points.md).

A League Cup final or an FA Cup semi-final takes a weekend of the league. A match is off when either
of its clubs is still in that cup, so the rest of each cup is played out SIMS times from the clubs'
ranks. A match that is off goes to a midweek both clubs have free: usually one before the clash, if
there are about two weeks' notice, else the next one after it. That is what happened to the matches moved
in 2024/25 and 2025/26. FPL counts a midweek match in the gameweek before it.

Our own estimate, from our own fixtures and ranks: FPL's list always wins, so a match it has already
moved is left where FPL put it. Judgment, not fitted: EARLY, NOTICE and the calendar's free midweeks.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
import math
import random

from ..models import predictions

PL, FA_CUP, LEAGUE_CUP = 39, 45, 48
SIMS = 4000
MIN_CHANCE = 0.05                  # a less likely move than this is left out
EARLY = 0.75                       # how often a match goes before the clash when it could go either side
NOTICE = timedelta(days=12)        # from knowing who is in the cup tie to playing the moved match
NEAR = timedelta(days=3)           # a league match this close to a cup weekend clashes with it
BUSY = timedelta(days=1)           # a club playing this close to a free midweek can't use it
SETTLED = timedelta(days=7)        # this close to a clash FPL has already moved what is moving
KNOCKOUT_FROM = ('Round of 64', '3rd Round')     # the FA Cup round the top clubs come in at, as API-Football names it
DIRECT, IN_PLAYOFF = 8, 24         # a European league stage: 1-8 through, 9-24 play off
LEAGUE_CUP_FROM = ('Semi-finals',)
UNRANKED = 30.0                    # a club without a rank: a small one

# Each season's cup weekends and free midweeks, from the FA's, the EFL's and UEFA's published dates.
# clashes: (cup, round, clubs in it, when it is played, when those clubs are known). midweeks: (day,
# whether clubs in a European play-off are busy). A season not here gets no predicted moves.
CALENDAR = {
    2026: {
        'clashes': [(LEAGUE_CUP, 'Final', 2, date(2027, 3, 21), date(2027, 2, 3)),
                    (FA_CUP, 'Semi-finals', 4, date(2027, 4, 24), date(2027, 4, 4))],
        'midweeks': [(date(2027, 2, 17), True), (date(2027, 4, 21), False),
                     (date(2027, 5, 12), False), (date(2027, 5, 19), False)],
    },
}


def _poisson(rng, lam):
    limit, k, p = math.exp(-lam), 0, rng.random()
    while p > limit:
        k, p = k + 1, p * rng.random()
    return k


class Ties:
    """Chances of a match between any two clubs, from their ranks, worked out once per pair."""

    def __init__(self, ranks, known=None):
        self.ranks, self.known, self.win = ranks, known or {}, {}

    def goals(self, home, away):
        """(home xG, away xG): the stored prediction where the match has one."""
        if (home, away) in self.known:
            return self.known[(home, away)]
        diff = sum(v for _, v in predictions.margin_terms(self.ranks.get(home, UNRANKED), self.ranks.get(away, UNRANKED)))
        return predictions.project(predictions.DEFAULT_HOME_GOALS, predictions.DEFAULT_AWAY_GOALS, diff)

    def through(self, home, away):
        """The chance the home side goes through a single tie; a draw is settled evenly."""
        if (home, away) not in self.win:
            p_home, p_draw, *_ = predictions.outcome_probabilities(*self.goals(home, away))
            self.win[(home, away)] = p_home + p_draw / 2
        return self.win[(home, away)]


def cup_survivors(rng, ties, rounds, size):
    """One play-out of a cup: the set of clubs left when `size` remain. rounds: [[tie, ...], ...] in
    order, a tie being ({leg: (home, away, (home goals, away goals) or None)}, winner or None). A
    round not drawn yet is drawn at random from the clubs left."""
    alive = {c for legs, _ in rounds[0] for c in legs[0][:2]} if rounds else set()
    listed = list(rounds)
    while len(alive) > size:
        current = listed.pop(0) if listed else []
        won, seen = set(), set()
        for legs, winner in current:
            a, b = legs[0][:2]
            if a not in alive or b not in alive:
                continue
            seen |= {a, b}
            if winner is None and len(legs) > 1:
                score = Counter()
                for home, away, result in legs:
                    hg, ag = result or (_poisson(rng, g) for g in ties.goals(home, away))
                    score[home] += hg
                    score[away] += ag
                winner = max((a, b), key=lambda c: (score[c], rng.random()))
            won.add(winner if winner is not None else a if rng.random() < ties.through(a, b) else b)
        rest = sorted(alive - seen)
        rng.shuffle(rest)
        for a, b in zip(rest[::2], rest[1::2]):
            won.add(a if rng.random() < ties.through(a, b) else b)
        if len(rest) % 2:
            won.add(rest[-1])
        alive = won
    return alive


def play_off_clubs(rng, ties, matches):
    """One play-out of a European league stage: the clubs finishing 9th to 24th, who play off in
    February. matches: [(home, away, (goals) or None)]."""
    table = defaultdict(lambda: [0, 0, 0])
    for home, away, result in matches:
        hg, ag = result or (_poisson(rng, g) for g in ties.goals(home, away))
        for club, f, a in ((home, hg, ag), (away, ag, hg)):
            row = table[club]
            row[0] += 3 if f > a else f == a
            row[1] += f - a
            row[2] += f
    order = sorted(table, key=lambda c: (table[c], c), reverse=True)
    return set(order[DIRECT:IN_PLAYOFF])


def gameweek_of(day, starts):
    """The gameweek a midweek match counts in: the last to have started by then."""
    before = [g for g, start in starts.items() if start <= day]
    return max(before, key=lambda g: starts[g]) if before else None


def likely_moves(matches, starts, calendar, cups, europe, ties, today, busy=None, sims=SIMS, seed=1):
    """{fixture: (chance it leaves its gameweek, {gameweek: chance it lands there})}.

    matches: {fixture: (gameweek or None, home, away, day)}, the league's matches to come (None: FPL
    has taken it out and not placed it yet); starts: {gameweek: first day}; cups: {cup: rounds} for
    cup_survivors; europe: [matches] of each league stage still deciding who plays off; busy:
    {club: [days]} of every match a club already has."""
    busy, rng = busy or {}, random.Random(seed)
    clashes = [c for c in calendar['clashes'] if c[3] > today + SETTLED and cups.get(c[0])]
    off, landed = Counter(), defaultdict(Counter)
    loose = [f for f, m in matches.items() if m[0] is None]
    if not clashes and not loose:
        return {}
    weekend = {c: [f for f, (gw, _, _, day) in matches.items() if gw is not None and abs(day - c[3]) <= NEAR] for c in clashes}
    free = {f: [(day, euro) for day, euro in calendar['midweeks']
                if not any(abs(day - d) <= BUSY for club in matches[f][1:3] for d in busy.get(club, []))]
            for f in {*loose, *(f for fs in weekend.values() for f in fs)}}
    for _ in range(sims):
        playing_off = set().union(*(play_off_clubs(rng, ties, stage) for stage in europe))
        taken = set()

        def place(f, clash, known):
            home, away = matches[f][1:3]
            days = [d for d, euro in free[f] if d >= max(today, known) + NOTICE
                    and (home, d) not in taken and (away, d) not in taken
                    and not (euro and {home, away} & playing_off)]
            before, after = [d for d in days if d < clash], [d for d in days if d >= clash]
            if not days:
                return
            day = (before if before and (not after or rng.random() < EARLY) else after)[0]
            taken.update({(home, day), (away, day)})
            landed[f][gameweek_of(day, starts)] += 1

        for f in loose:
            off[f] += 1
            place(f, today, today)
        for clash in sorted(clashes, key=lambda c: c[4]):
            cup, _, size, day, known = clash
            left = cup_survivors(rng, ties, cups[cup], size)
            for f in weekend[clash]:
                if left & set(matches[f][1:3]):
                    off[f] += 1
                    place(f, day, known)
    out = {}
    for f, n in off.items():
        if n / sims < MIN_CHANCE:
            continue
        to = {g: k / sims for g, k in landed[f].items() if g is not None}
        kept = {g: p for g, p in to.items() if p >= MIN_CHANCE} or dict([max(to.items(), key=lambda t: t[1])] if to else [])
        if kept:                                 # the slivers go with the likeliest midweek
            kept[max(kept, key=kept.get)] += sum(to.values()) - sum(kept.values())
        out[f] = (n / sims, kept)
    return out


# ---- from the database

def _cup_rounds(rows, first):
    """[(round, home, away, day, status, home goals, away goals, winner)] in date order as rounds of ties."""
    rounds, started = {}, False
    for name, home, away, _, done, hg, ag, winner in rows:
        started = started or name in first
        if started and 'Replay' not in name:
            legs = rounds.setdefault(name, {}).setdefault(frozenset((home, away)), [])
            legs.append((home, away, (hg, ag) if done else None, winner))
    out = []
    for name, ties in rounds.items():
        two = 'Semi' in name and first == LEAGUE_CUP_FROM          # the League Cup's semi-finals have two legs
        out.append([([leg[:3] for leg in legs], legs[0][3] if legs[0][2] and not two else None)
                    for legs in ties.values()])
    return out


def load(conn, season, matches, starts, now):
    """likely_moves() for the season from the database (SELECT only); {} for a season with no calendar."""
    calendar = CALENDAR.get(season)
    if not calendar:
        return {}
    finished = "f.status_short in ('FT', 'AET', 'PEN')"
    rows = lambda league: conn.execute(
        f"""select f.round, f.home_team_id, f.away_team_id, f.kickoff::date, {finished}, f.home_goals, f.away_goals,
                   case when f.home_winner then f.home_team_id when f.away_winner then f.away_team_id end
            from fixtures f where f.league_id = %s and f.season = %s and f.status_short not in ('CANC', 'ABD', 'AWD', 'WO')
            order by f.kickoff, f.fixture_id""", [league, season]).fetchall()
    cups = {FA_CUP: _cup_rounds(rows(FA_CUP), KNOCKOUT_FROM), LEAGUE_CUP: _cup_rounds(rows(LEAGUE_CUP), LEAGUE_CUP_FROM)}
    europe = []
    for league in sorted(predictions.EUROPE_COMPS):
        stage = [(h, a, (hg, ag) if done else None) for name, h, a, _, done, hg, ag, _ in rows(league)
                 if name.startswith('League Stage')]
        if stage:
            europe.append(stage)
    ranks = {t: predictions.match_rank(now_rank, lt) for t, now_rank, lt in conn.execute(
        'select team_id, current_rank, lt_algo from team_rankings where current_rank is not null')}
    known, busy = {}, defaultdict(list)
    for home, away, day, hx, ax in conn.execute(
            """select f.home_team_id, f.away_team_id, f.kickoff::date, p.home_xg::float8, p.away_xg::float8
               from fixtures f left join fixture_predictions p using (fixture_id)
               where f.season = %s and f.kickoff > %s and f.status_short = any(%s)""",
            [season, now, list(predictions.UPCOMING_STATUSES)]):
        busy[home].append(day)
        busy[away].append(day)
        if hx is not None and ax is not None:
            known[(home, away)] = (hx, ax)
    loose = {m[i] for m in matches.values() if m[0] is None for i in (1, 2)}
    if loose:                # a match FPL has taken out still shows its old day: that day is not a tie
        for gw, home, away, day in matches.values():
            if gw is None:
                for club in (home, away):
                    busy[club] = [d for d in busy[club] if d != day]
    return likely_moves(matches, starts, calendar, cups, europe, Ties(ranks, known), now.date(), busy)
