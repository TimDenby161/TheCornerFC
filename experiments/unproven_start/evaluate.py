"""MC-0071: unproven players start from their club's level (DESIGN.md). Written before any result.

Replays the season model at 1 July of each season from 2022 on the data known then, once as
today and once with unproven_start, and scores each arm's pre-season projection for players
with under 450 earlier minutes against the season they then played (900+ minutes).
Read-only; summary numbers only.

    python -m experiments.unproven_start.evaluate > experiments/unproven_start/results.json
"""
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, median

import psycopg

from thecornerfc import config
from thecornerfc.models import player_ratings as pr
from experiments.keeper_recent.evaluate import load, inputs_at, log
from experiments.keeper_ability.evaluate import before_season

YEARS = (2022, 2023, 2024, 2025)
UNPROVEN_MINUTES = 450
OUTCOME_MINUTES = 900
MIN_SCORED = 500
RESAMPLES = 2000
CHESTERFIELD = dict(Cook=402633, Anisjko=557398, Lamptey=524516, Dyer=365660, Duffy=199854, Sotiriou=82432)


def run(inputs, unproven, detail=None):
    proj = {}
    rows = pr.season_model(**inputs, projections=proj, detail=detail, unproven_start=unproven)
    return rows, proj


def bootstrap(pairs):
    """pairs: [(club, difference)] -> 95% interval of the mean, resampling clubs."""
    by = defaultdict(list)
    for c, x in pairs:
        by[c].append(x)
    clubs = list(by)
    rng = random.Random(0)
    boots = []
    for _ in range(RESAMPLES):
        pick = [by[rng.choice(clubs)] for _ in clubs]
        boots.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boots.sort()
    return boots[int(0.025 * RESAMPLES)], boots[int(0.975 * RESAMPLES) - 1]


def evaluate(conn):
    d = load(conn)
    d["kicks"] = [d["fixtures"][r[0]][0] for r in d["apps"]]
    fx = d["fixtures"]
    log("loaded", len(d["apps"]), "appearances")

    # Outcome: each season's evidence from a final run as today with all the data
    final_cut = d["kicks"][-1] + timedelta(days=1)
    season_now, known, inputs = inputs_at(d, final_cut, None)
    detail = {}
    old_rows, _ = run(inputs, False, detail)
    new_rows, _ = run(inputs, True)
    log("final runs done")
    outcome = {k: ev for k, (ev, w, _, _) in detail.items() if ev is not None and w >= OUTCOME_MINUTES}
    club_of = defaultdict(Counter)       # (player, season) -> {team: minutes}
    league_of = defaultdict(Counter)
    for r in d["apps"]:
        if fx[r[0]][2] in config.MATCH_PLAYER_LEAGUES:
            club_of[(r[2], fx[r[0]][1])][r[1]] += r[3] or 0
            league_of[(r[2], fx[r[0]][1])][fx[r[0]][2]] += r[3] or 0

    pairs, by_league = [], defaultdict(list)
    for year in YEARS:
        cut = datetime(year, 7, 1, tzinfo=timezone.utc)
        _, known_y, inputs_y = inputs_at(d, cut, None)
        known_y, inputs_y, _ = before_season(d, known_y, inputs_y, year)   # amended 2026-12-20, DESIGN.md
        before = Counter()
        for r in known_y:
            if fx[r[0]][2] in config.MATCH_PLAYER_LEAGUES:
                before[r[2]] += r[3] or 0
        _, old_p = run(inputs_y, False)
        _, new_p = run(inputs_y, True)
        n0 = len(pairs)
        for p in set(old_p) & set(new_p):
            if before[p] >= UNPROVEN_MINUTES or (p, year) not in outcome:
                continue
            o, n = old_p[p].get(year), new_p[p].get(year)
            if o is None or n is None:
                continue
            y = outcome[(p, year)]
            diff = abs(o - y) - abs(n - y)
            club = club_of[(p, year)].most_common(1)[0][0] if club_of[(p, year)] else 0
            pairs.append((club, diff, abs(o - y), abs(n - y)))
            lg = league_of[(p, year)].most_common(1)[0][0] if league_of[(p, year)] else 0
            by_league[lg].append(diff)
        log(f"{year}: {len(pairs) - n0} player-seasons")

    lo, hi = bootstrap([(c, x) for c, x, _, _ in pairs]) if pairs else (0.0, 0.0)
    main = dict(player_seasons=len(pairs), clubs=len({c for c, *_ in pairs}),
                error_today=round(mean(a for *_, a, _ in pairs), 3) if pairs else None,
                error_change=round(mean(b for *_, b in pairs), 3) if pairs else None,
                difference=round(mean(x for _, x, _, _ in pairs), 3) if pairs else None,
                interval_95=[round(lo, 3), round(hi, 3)])
    passed = bool(pairs) and len(pairs) >= MIN_SCORED and main["difference"] > 0 and lo > 0

    # Check and reports at the final run
    top = max(y for _, y, _, _, _ in old_rows)
    old = {p: r for p, y, r, _, _ in old_rows if y == top}
    new = {p: r for p, y, r, _, _ in new_rows if y == top}
    born = {p for p, _ in d["born"]}
    mins_now = Counter()
    latest = {}
    for r in known:
        if fx[r[0]][1] == top and fx[r[0]][2] in config.MATCH_PLAYER_LEAGUES:
            mins_now[r[2]] += r[3] or 0
        if (r[3] or 0) > 0:
            latest[r[2]] = r[1]
    regulars = [abs(new[p] - old[p]) for p in old if p in new and p in born and mins_now[p] >= 1500]
    regular_move = median(regulars) if regulars else 0.0
    moved = [new[p] - old[p] for p in old if p in new and new[p] != old[p]]

    def above_median(ranks):
        squad = defaultdict(list)
        for p, t in latest.items():
            if p in ranks:
                squad[t].append(p)
        n = 0
        for t, ps in squad.items():
            regs = [ranks[p] for p in ps if mins_now[p] >= 600]
            if len(regs) < 8:
                continue
            m = median(regs)
            n += sum(1 for p in ps if mins_now[p] < 90 and ranks[p] > m)
        return n

    return dict(
        design="experiments/unproven_start/DESIGN.md", years=list(YEARS),
        main=main, passed=passed,
        check=dict(regulars=len(regulars), regular_median_move=round(regular_move, 3)),
        check_holds=regular_move <= 0.5,
        reported=dict(
            players_moved=len(moved), mean_move=round(mean(moved), 2) if moved else 0.0,
            mean_abs_move=round(mean(map(abs, moved)), 2) if moved else 0.0,
            by_league={str(lg): dict(n=len(v), difference=round(mean(v), 3)) for lg, v in sorted(by_league.items())},
            thin_above_club_median=dict(today=above_median(old), change=above_median(new)),
            chesterfield={name: dict(today=old.get(p), change=new.get(p)) for name, p in CHESTERFIELD.items()},
            limits="Only players who went on to play 900+ minutes are scored (leans against the change); "
                   "the outcome rank starts from club level, as the change does."))


if __name__ == "__main__":
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        print(json.dumps(evaluate(conn), indent=2, default=str))
