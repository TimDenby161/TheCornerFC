"""MC-0074: keepers rated on ability, with a small penalty for being dropped when fit (DESIGN.md).
Written before any result. Read-only; summary numbers only.

    python -m experiments.keeper_ability.evaluate > experiments/keeper_ability/results.json
"""
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

import psycopg

from thecornerfc import config
from thecornerfc.models import player_ratings as pr
from thecornerfc.models import predictions
from experiments.keeper_recent import evaluate as base

CHOOSE, TEST = (2022, 2023), (2024, 2025)
SIZES = (0.0, 1.0, 2.0, 3.0)
OUTCOME_MINUTES, OUTCOME_SHARE = 900, 0.8
MIN_SCORED, MARGIN = 200, -0.25


def bench_rows(conn):
    """{(player, season): [starts, bench]} from the league season totals, keepers only."""
    out = defaultdict(lambda: [0, 0])
    for p, y, starts, bench in conn.execute(
            """select player_id, season, coalesce(starts, 0), coalesce(bench, 0) from player_seasons
               where position = 'Goalkeeper'"""):
        out[(p, y)][0] += starts
        out[(p, y)][1] += bench
    return out


def before_season(d, known, inputs, year):
    """Only seasons before Y: calendar-year leagues (MLS, ...) have begun season Y by 1 July, which
    would make Y the current season for every keeper (amended before any result, DESIGN.md)."""
    fx = d["fixtures"]
    known = [r for r in known if fx[r[0]][1] < year]
    inputs = dict(inputs, apps=[r for r in inputs["apps"] if fx[r[0]][1] < year],
                  team_level=[x for x in inputs["team_level"] if x[1] < year],
                  team_games=[x for x in inputs["team_games"] if x[1] < year],
                  covered={x for x in inputs["covered"] if x[1] < year},
                  careers=[x for x in inputs["careers"] if x[1] < year],
                  other_seasons=[o for o in inputs["other_seasons"] if o[3] < year])
    return known, inputs, year - 1


def today(inputs, d, known, season):
    """Live model: season ranks and projections, with the backup rule as it runs now."""
    proj = {}
    rows = pr.season_model(**inputs, projections=proj)
    top = max(y for _, y, _, _, _ in rows)
    this, _, latest = base.club_state(d, known, datetime.max.replace(tzinfo=timezone.utc), season)
    mins = Counter()
    for r in known:
        if d["fixtures"][r[0]][1] == top:
            mins[r[2]] += r[3] or 0
    now = {p: r for p, y, r, _, _ in rows if y == top}
    for p in d["keepers"]:
        if p in now and mins[p] == 0 and p in latest and len(this[latest[p]]) >= pr.BACKUP_GAMES:
            back = lambda r: pr.published_rank(round(r + pr.GK_RANK_REDUCTION, 1) * (1 - pr.SQUAD_MARKDOWN), "GK")
            now[p] = back(now[p])
            proj[p] = {y: back(r) for y, r in proj.get(p, {}).items()}
    return rows, now, proj, top


def change(inputs, d, benches, top, sizes):
    """The change: no keeper markdowns, then the dropped penalty at each size."""
    proj = {}
    rows = pr.season_model(**inputs, projections=proj, keeper_share_markdown=False)
    now = {p: r for p, y, r, _, _ in rows if y == top}
    f = {p: pr.first_choice_share(benches, p, (top, top - 1)) for p in d["keepers"]}
    out = {}
    for size in sizes:
        out[size] = ({p: pr.dropped_penalty(r, f[p], size) if p in d["keepers"] else r for p, r in now.items()},
                     {p: {y: pr.dropped_penalty(r, f[p], size) for y, r in v.items()} if p in d["keepers"] else v
                      for p, v in proj.items()})
    return rows, out, f


def evaluate(conn):
    d = base.load(conn)
    d["kicks"] = [d["fixtures"][r[0]][0] for r in d["apps"]]
    benches = bench_rows(conn)
    fx = d["fixtures"]
    base.log("loaded", len(d["apps"]), "appearances")

    final_cut = d["kicks"][-1] + timedelta(days=1)
    season_now, known, inputs = base.inputs_at(d, final_cut, None)
    detail = {}
    pr.season_model(**inputs, detail=detail)
    mins, games, club_of = Counter(), {}, defaultdict(Counter)
    this_all = defaultdict(Counter)
    for r in d["apps"]:
        if fx[r[0]][2] in config.MATCH_PLAYER_LEAGUES:
            mins[(r[2], fx[r[0]][1])] += r[3] or 0
            club_of[(r[2], fx[r[0]][1])][r[1]] += r[3] or 0
    for f, (k, y, lg, h, a) in fx.items():
        if lg in config.MATCH_PLAYER_LEAGUES:
            this_all[y][h] += 1
            this_all[y][a] += 1
    outcome = {}
    for (p, y), (ev, w, _, _) in detail.items():
        if p not in d["keepers"] or ev is None or mins[(p, y)] < OUTCOME_MINUTES or not club_of[(p, y)]:
            continue
        club = club_of[(p, y)].most_common(1)[0][0]
        if mins[(p, y)] / (90 * max(this_all[y][club], 1)) >= OUTCOME_SHARE:
            outcome[(p, y)] = (pr.published_rank(ev, "GK"), club)
    base.log("outcomes", len(outcome))

    scored = {size: [] for size in SIZES}         # (year, club, |today - y|, |change - y|)
    for year in CHOOSE + TEST:
        cut = datetime(year, 7, 1, tzinfo=timezone.utc)
        season, known_y, inputs_y = base.inputs_at(d, cut, None)
        known_y, inputs_y, season = before_season(d, known_y, inputs_y, year)
        _, _, old_p, top = today(inputs_y, d, known_y, season)
        _, arms, _ = change(inputs_y, d, benches, top, SIZES)
        for size, (_, new_p) in arms.items():
            for p in d["keepers"]:
                if (p, year) not in outcome or year not in old_p.get(p, {}) or year not in new_p.get(p, {}):
                    continue
                y, club = outcome[(p, year)]
                scored[size].append((year, club, abs(old_p[p][year] - y), abs(new_p[p][year] - y)))
        base.log(f"{year}: {len(scored[SIZES[0]])} keeper-seasons so far")

    choose = {size: round(mean(n for yr, _, _, n in v if yr in CHOOSE), 4) for size, v in scored.items()}
    best = min(SIZES, key=lambda s: (choose[s], s))
    test = [(club, o - n) for yr, club, o, n in scored[best] if yr in TEST]
    by_club = defaultdict(list)
    for club, x in test:
        by_club[club].append(x)
    clubs, rng, boots = list(by_club), random.Random(0), []
    for _ in range(2000):
        pick = [by_club[rng.choice(clubs)] for _ in clubs]
        boots.append(sum(map(sum, pick)) / sum(map(len, pick)))
    boots.sort()
    lo, hi = boots[50], boots[1949]
    main = dict(keeper_seasons=len(test), clubs=len(clubs), size=best,
                error_today=round(mean(o for yr, _, o, _ in scored[best] if yr in TEST), 3),
                error_change=round(mean(n for yr, _, _, n in scored[best] if yr in TEST), 3),
                difference=round(mean(x for _, x in test), 3), interval_95=[round(lo, 3), round(hi, 3)])

    rows_old, now_old, _, top = today(inputs, d, known, season_now)
    rows_new, arms, f = change(inputs, d, benches, top, (best,))
    now_new = arms[best][0]
    outfield_same = sorted(r for r in rows_old if r[0] not in d["keepers"]) == \
        sorted(r for r in rows_new if r[0] not in d["keepers"])
    this, recent, latest = base.club_state(d, known, final_cut, season_now)
    gaps = {"today": [], "change": []}
    for team in this:
        pool = {p for gks in recent[team] for p in gks if latest.get(p) == team}
        for name, now in (("today", now_old), ("change", now_new)):
            vals = sorted((now[p] for p in pool if p in now), reverse=True)
            if len(vals) >= 2:
                gaps[name].append(vals[0] - vals[1])
    return dict(
        design="experiments/keeper_ability/DESIGN.md", choose_years=CHOOSE, test_years=TEST,
        choose_error_by_size=choose, main=main,
        passed=len(test) >= MIN_SCORED and lo > MARGIN, improvement=lo > 0,
        checks=dict(outfield_identical=outfield_same, keeper_line_weight=predictions.XI_LINE_WEIGHTS[0]),
        checks_hold=outfield_same and predictions.XI_LINE_WEIGHTS[0] == 0,
        reported=dict(
            mean_gap_top_two={k: round(mean(v), 2) for k, v in gaps.items() if v},
            chesterfield={name: dict(today=now_old.get(p), change=now_new.get(p), first_choice_share=None if f.get(p) is None else round(f[p], 3))
                          for name, p in (("Boot", base.BOOT), ("Hemming", base.HEMMING))}))


if __name__ == "__main__":
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        print(json.dumps(evaluate(conn), indent=2, default=str))
