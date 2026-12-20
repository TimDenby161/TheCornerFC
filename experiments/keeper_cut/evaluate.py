"""MC-0073: a 5% keeper markdown against MC-0070's 20% (DESIGN.md). Written before any result.

Reuses MC-0070's replay; the season model runs once per cutoff and the two arms differ only
in the final scaling. Read-only; summary numbers only.

    python -m experiments.keeper_cut.evaluate > experiments/keeper_cut/results.json
"""
import json
import random
from collections import defaultdict
from datetime import timedelta
from statistics import mean

import psycopg

from thecornerfc import config
from thecornerfc.models import player_ratings as pr
from thecornerfc.models import predictions
from experiments.keeper_recent import evaluate as base

LIVE, CANDIDATE = 0.20, 0.05
MARGIN = -0.01


def ranks_at(d, cut):
    """(season, {player: rank at 20%}, {player: rank at 5%}, recent, latest, shares)."""
    season, known, inputs = base.inputs_at(d, cut, None)
    this, recent, latest = base.club_state(d, known, cut, season)
    upcoming = {}
    for f, (k, y, lg, h, a) in sorted(d["fixtures"].items(), key=lambda x: x[1][0]):
        if k >= cut and lg in config.MATCH_PLAYER_LEAGUES:
            upcoming.setdefault(h, f)
            upcoming.setdefault(a, f)
    hurt = {p for f, t, p in d["injured"] if upcoming.get(t) == f}
    share = {p: pr.recent_share(this[latest[p]][-pr.RECENT_KEEPER_MATCHES:], p)
             for p in d["keepers"] if p in latest and len(this[latest[p]]) >= pr.BACKUP_GAMES and p not in hurt}
    rows = pr.season_model(**inputs, keeper_share={(p, season): 1.0 for p in share})
    top = max(y for _, y, _, _, _ in rows)
    now = {p: r for p, y, r, _, _ in rows if y == top}
    live, cand = dict(now), dict(now)
    if top == season:
        for p, s in share.items():
            if p in now:
                live[p] = pr.squad_scale(now[p], s, LIVE)
                cand[p] = pr.squad_scale(now[p], s, CANDIDATE)
    return season, live, cand, recent, latest, share


def evaluate(conn):
    d = base.load(conn)
    d["kicks"] = [d["fixtures"][r[0]][0] for r in d["apps"]]
    out = defaultdict(set)
    for f, t, p in d["injured"]:
        out[(f, t)].add(p)
    starters = {(r[0], r[1]): r[2] for r in d["apps"] if r[4] and (r[6] == "GK" or r[5] == "G")}
    cutoffs, cut = [], base.START
    while cut <= d["kicks"][-1]:
        cutoffs.append(cut)
        cut += timedelta(days=7)
    pairs, gaps = [], {"live": [], "candidate": []}
    for i, cut in enumerate(cutoffs):
        season, live, cand, recent, latest, _ = ranks_at(d, cut)
        for f, (k, y, lg, h, a) in d["fixtures"].items():
            if not (cut <= k < cut + timedelta(days=7)) or lg not in config.MATCH_PLAYER_LEAGUES:
                continue
            for team in (h, a):
                starter = starters.get((f, team))
                pool = {p for gks in recent[team] for p in gks if latest.get(p) == team} - out[(f, team)]
                pool = {p for p in pool if p in live and p in cand}
                if starter is None or starter not in pool or len(pool) < 2:
                    continue
                pairs.append((team, base.score(live, pool, starter), base.score(cand, pool, starter)))
                for name, r in (("live", live), ("candidate", cand)):
                    top2 = sorted((r[p] for p in pool), reverse=True)[:2]
                    gaps[name].append(top2[0] - top2[1])
        if i % 10 == 0:
            base.log(f"cutoff {cut.date()} ({i + 1}/{len(cutoffs)}): {len(pairs)} club-matches")

    diffs = defaultdict(list)
    for team, o, n in pairs:
        diffs[team].append(n - o)
    clubs, rng, boots = list(diffs), random.Random(0), []
    for _ in range(base.RESAMPLES):
        pick = [diffs[rng.choice(clubs)] for _ in clubs]
        boots.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boots.sort()
    lo, hi = boots[int(0.025 * base.RESAMPLES)], boots[int(0.975 * base.RESAMPLES) - 1]

    final = cutoffs[-1] + timedelta(days=7)
    _, live, cand, _, _, share = ranks_at(d, final)
    regulars = [p for p, s in share.items() if s >= 0.8 and p in live]
    regulars_same = all(live[p] == cand[p] for p in regulars)
    main = dict(club_matches=len(pairs), clubs=len(clubs), live_20=round(mean(o for _, o, _ in pairs), 4),
                candidate_5=round(mean(n for _, _, n in pairs), 4),
                difference=round(mean(n - o for _, o, n in pairs), 4), interval_95=[round(lo, 4), round(hi, 4)])
    return dict(
        design="experiments/keeper_cut/DESIGN.md", cutoffs=[str(cutoffs[0].date()), str(cutoffs[-1].date())],
        main=main, passed=len(pairs) >= base.MIN_SCORED and lo > MARGIN,
        checks=dict(regular_keepers=len(regulars), regulars_identical=regulars_same,
                    keeper_line_weight=predictions.XI_LINE_WEIGHTS[0]),
        checks_hold=regulars_same and predictions.XI_LINE_WEIGHTS[0] == 0,
        reported=dict(
            mean_gap_top_two={k: round(mean(v), 2) for k, v in gaps.items()},
            chesterfield={name: dict(live_20=live.get(p), candidate_5=cand.get(p), recent_share=share.get(p))
                          for name, p in (("Boot", base.BOOT), ("Hemming", base.HEMMING))}))


if __name__ == "__main__":
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        print(json.dumps(evaluate(conn), indent=2, default=str))
