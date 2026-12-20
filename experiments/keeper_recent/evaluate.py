"""MC-0070: keepers rated on the manager's current choice (DESIGN.md). Written before any result.

Replays the season model every Monday from START on the data known then, once as today and
once with the recent-share rule, and scores whether the higher-rated keeper started each
club's next league matches. Read-only; summary numbers only.

    python -m experiments.keeper_recent.evaluate > experiments/keeper_recent/results.json
"""
import json
import random
import sys
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from statistics import mean

import psycopg

from thecornerfc import config
from thecornerfc.models import player_ratings as pr
from thecornerfc.models import predictions
from thecornerfc.pipeline.cache import rank_history

START = datetime(2024, 7, 1, tzinfo=timezone.utc)     # a Monday
CANDIDATE_MATCHES = 20
MIN_SCORED = 1000
RESAMPLES = 2000
CHESTERFIELD, BOOT, HEMMING = 1345, 18090, 129724
DONE = ("FT", "AET", "PEN")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def load(conn):
    q = lambda sql, p=None: conn.execute(sql, p).fetchall()
    apps = pr.possession_adjusted(pr._appearances(conn))
    fixtures = {f: (k, y, lg, h, a) for f, k, y, lg, h, a in q(
        """select fixture_id, kickoff, season, league_id, home_team_id, away_team_id from fixtures
           where status_short in ('FT', 'AET', 'PEN')""")}
    apps = sorted((r for r in apps if r[0] in fixtures and r[10] in DONE), key=lambda r: (fixtures[r[0]][0], r[0]))
    keepers = {r[2] for r in apps if r[6] == "GK" or r[5] == "G"}
    other = pr._other_seasons(conn)
    keepers |= {o[0] for o in other if o[4] == "G"}
    return dict(
        apps=apps, fixtures=fixtures, keepers=keepers, other=other,
        norms=pr._norms(apps),
        team_rank={(r[0], r[1]): r[8] for r in rank_history(conn)},
        levels=sorted(((r[3], r[1], fixtures[r[0]][1], r[8]) for r in rank_history(conn)
                       if r[0] in fixtures and r[8] is not None), key=lambda x: x[0]),
        born=q("select player_id, birth_date from players where birth_date is not null"),
        careers=q("select player_id, season, team_id from player_career_teams where season > 0"),
        injured={(f, t, p) for f, t, p in q("select fixture_id, team_id, player_id from injuries")})


def inputs_at(d, cut, subset):
    """season_model's inputs as known at cutoff `cut` (rows before it)."""
    apps, fixtures = d["apps"], d["fixtures"]
    n = bisect_left(d["kicks"], cut)
    rows = [r for r in apps[:n] if subset is None or r[2] in subset]
    season = max(fixtures[r[0]][1] for r in apps[:n])
    games = Counter()
    for f, (k, y, lg, h, a) in fixtures.items():
        if k < cut and lg in config.PLAYER_LEAGUES:
            games[(h, y)] += 1
            games[(a, y)] += 1
    level = defaultdict(lambda: [0.0, 0])
    for k, team, y, lt in d["levels"]:
        if k >= cut:
            break
        level[(team, y)][0] += lt
        level[(team, y)][1] += 1
    return season, apps[:n], dict(
        norms=d["norms"], apps=rows, team_rank=d["team_rank"], born=d["born"],
        team_level=[(t, y, s / c, c) for (t, y), (s, c) in level.items()],
        careers=[c for c in d["careers"] if c[1] <= season],
        covered={(r[1], r[8]) for r in apps[:n]},
        team_games=[(t, y, c) for (t, y), c in games.items()],
        other_seasons=[o for o in d["other"] if o[4] < season])


def club_state(d, known, cut, season):
    """Per club: its league matches this season before the cutoff (oldest first, {player: minutes}),
    its last CANDIDATE_MATCHES league matches' keepers, and each player's latest club."""
    fixtures = d["fixtures"]
    by_fixture = defaultdict(list)
    for r in known:
        if fixtures[r[0]][2] in config.MATCH_PLAYER_LEAGUES:
            by_fixture[r[0]].append(r)
    this = defaultdict(list)
    recent = defaultdict(lambda: deque(maxlen=CANDIDATE_MATCHES))
    for f in sorted(by_fixture, key=lambda f: (fixtures[f][0], f)):
        teams = defaultdict(dict)
        gks = defaultdict(set)
        for r in by_fixture[f]:
            teams[r[1]][r[2]] = r[3] or 0
            if r[6] == "GK" or r[5] == "G":
                gks[r[1]].add(r[2])
        for t, mins in teams.items():
            if fixtures[f][1] == season:
                this[t].append(mins)
            recent[t].append(gks[t])
    latest = {}
    for r in known:
        if (r[3] or 0) > 0:
            latest[r[2]] = r[1]
    return this, recent, latest


def arms(d, cut, subset, eligible_of):
    """(season, {player: rank today}, {player: rank with the change}, eligible, recent shares)."""
    season, known, inputs = inputs_at(d, cut, subset)
    this, recent, latest = club_state(d, known, cut, season)
    upcoming = {}
    for f, (k, y, lg, h, a) in sorted(d["fixtures"].items(), key=lambda x: x[1][0]):
        if k >= cut and lg in config.MATCH_PLAYER_LEAGUES:
            upcoming.setdefault(h, f)
            upcoming.setdefault(a, f)
    hurt = {p for f, t, p in d["injured"] if upcoming.get(t) == f}
    keepers = {p for p in d["keepers"] if p in latest}
    season_mins = defaultdict(float)
    for r in known:
        if d["fixtures"][r[0]][1] == season:
            season_mins[r[2]] += r[3] or 0
    share = {}
    for p in keepers:
        club = latest[p]
        if len(this[club]) >= pr.BACKUP_GAMES and p not in hurt:
            share[p] = pr.recent_share(this[club][-pr.RECENT_KEEPER_MATCHES:], p)
    old_rows = pr.season_model(**inputs)
    new_rows = pr.season_model(**inputs, keeper_share={(p, season): 1.0 for p in share})
    top = max(y for _, y, _, _, _ in old_rows)
    old = {p: r for p, y, r, _, _ in old_rows if y == top}
    new = {p: r for p, y, r, _, _ in new_rows if y == top}
    for p in keepers:                                       # today's backup rule
        if p in old and season_mins[p] == 0 and len(this[latest[p]]) >= pr.BACKUP_GAMES and p not in hurt:
            old[p] = pr.squad_scale(old[p], 0.0)
    for p, s in share.items():                              # the change
        if p in new and top == season:
            new[p] = pr.squad_scale(new[p], s)
    season_share = {p: min(season_mins[p] / (90 * len(this[latest[p]])), 1.0)
                    for p in share if this[latest[p]]}
    return season, old, new, recent, latest, share, season_share, old_rows, new_rows


def score(ranks, keepers, starter):
    rated = [(ranks[p], p) for p in keepers if p in ranks]
    best = max(r for r, _ in rated)
    tied = [p for r, p in rated if r == best]
    return 1 / len(tied) if starter in tied else 0.0


def evaluate(conn):
    d = load(conn)
    d["kicks"] = [d["fixtures"][r[0]][0] for r in d["apps"]]
    out = defaultdict(set)
    for f, t, p in d["injured"]:
        out[(f, t)].add(p)
    log("loaded", len(d["apps"]), "appearances,", len(d["keepers"]), "keepers")
    last_kick = d["kicks"][-1]
    cut = START
    cutoffs = []
    while cut <= last_kick:
        cutoffs.append(cut)
        cut += timedelta(days=7)
    starters = {}
    for r in d["apps"]:
        if r[4] and (r[6] == "GK" or r[5] == "G"):
            starters[(r[0], r[1])] = r[2]
    pairs, by_league = [], defaultdict(list)
    for i, cut in enumerate(cutoffs):
        season, old, new, recent, latest, *_ = arms(d, cut, d["keepers"], None)
        end = cut + timedelta(days=7)
        for f, (k, y, lg, h, a) in d["fixtures"].items():
            if not (cut <= k < end) or lg not in config.MATCH_PLAYER_LEAGUES:
                continue
            for team in (h, a):
                starter = starters.get((f, team))
                pool = {p for gks in recent[team] for p in gks if latest.get(p) == team}
                pool -= out[(f, team)]
                pool = {p for p in pool if p in old and p in new}
                if starter is None or starter not in pool or len(pool) < 2:
                    continue
                o, n = score(old, pool, starter), score(new, pool, starter)
                pairs.append((team, o, n))
                by_league[lg].append((o, n))
        if i % 10 == 0:
            log(f"cutoff {cut.date()} ({i + 1}/{len(cutoffs)}): {len(pairs)} club-matches")

    diffs = defaultdict(list)
    for team, o, n in pairs:
        diffs[team].append(n - o)
    clubs = list(diffs)
    rng = random.Random(0)
    boots = []
    for _ in range(RESAMPLES):
        pick = [diffs[rng.choice(clubs)] for _ in clubs]
        boots.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boots.sort()
    lo, hi = boots[int(0.025 * RESAMPLES)], boots[int(0.975 * RESAMPLES) - 1]
    main = dict(club_matches=len(pairs), clubs=len(clubs),
                today=round(mean(o for _, o, _ in pairs), 4), change=round(mean(n for _, _, n in pairs), 4),
                difference=round(mean(n - o for _, o, n in pairs), 4), interval_95=[round(lo, 4), round(hi, 4)])

    # Checks at the last cutoff, with every player
    final = cutoffs[-1] + timedelta(days=7)
    season, old, new, recent, latest, share, season_share, old_rows, new_rows = arms(d, final, None, None)
    _, old_k, new_k, *_ = arms(d, final, d["keepers"], None)
    outfield_same = all(a == b for a, b in zip(sorted(old_rows), sorted(new_rows))
                        if a[0] not in d["keepers"]) and len(old_rows) == len(new_rows)
    regulars = [p for p, s in share.items() if s >= 0.8 and season_share.get(p, 0) >= 0.8 and p in old and p in new]
    regular_move = max((abs(new[p] - old[p]) for p in regulars), default=0.0)
    subset_gap = max((abs(old_k[p] - old[p]) for p in old_k if p in old and p in d["keepers"]), default=0.0)
    moved = [new[p] - old[p] for p in d["keepers"] if p in old and p in new and new[p] != old[p]]
    checks = dict(outfield_identical=outfield_same, regular_keepers=len(regulars),
                  regular_max_move=round(regular_move, 3), keeper_line_weight=predictions.XI_LINE_WEIGHTS[0],
                  keepers_only_max_gap=round(subset_gap, 3))
    passed = (main["club_matches"] >= MIN_SCORED and main["difference"] > 0 and lo > 0)
    checks_hold = outfield_same and regular_move <= 0.05 and predictions.XI_LINE_WEIGHTS[0] == 0 and subset_gap <= 0.05
    return dict(
        design="experiments/keeper_recent/DESIGN.md", cutoffs=[str(cutoffs[0].date()), str(cutoffs[-1].date())],
        main=main, passed=passed, checks=checks, checks_hold=checks_hold,
        reported=dict(
            keepers_moved=len(moved), mean_move=round(mean(moved), 2) if moved else 0.0,
            mean_abs_move=round(mean(map(abs, moved)), 2) if moved else 0.0,
            by_league={str(lg): dict(n=len(v), today=round(mean(o for o, _ in v), 3), change=round(mean(n for _, n in v), 3))
                       for lg, v in sorted(by_league.items())},
            chesterfield={name: dict(today=old.get(p), change=new.get(p), recent_share=share.get(p))
                          for name, p in (("Boot", BOOT), ("Hemming", HEMMING))}))


if __name__ == "__main__":
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        print(json.dumps(evaluate(conn), indent=2, default=str))
