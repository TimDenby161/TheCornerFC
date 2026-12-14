"""Does weighting a player's recent matches more within the current season make his Ability a
better forecast of how he plays for the rest of that season? (DESIGN.md, MC-0045.)

For each cut-off date it gives season_model (thecornerfc/models/player_ratings.py, as committed)
only what was known before that date, once as it is (base) and once per half-life, where the
current season's appearances are weighted 0.5 ^ (days before the cut-off / half-life) and
rescaled so the season's minutes are unchanged. The target is the same model's evidence for the
rest of that season, scored the same way. Nothing is written to the database and no API is
called: it reads .cache/recent_form_inputs.pickle (extract.py).

    python experiments/recent_form/run.py          # development, then test if a half-life is chosen
    python experiments/recent_form/run.py --time   # one base run timed, no score read
"""
import hashlib
import json
import multiprocessing
import pickle
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402

HERE = Path(__file__).parent
INPUTS = ROOT / ".cache" / "recent_form_inputs.pickle"   # extract.py, run while switched to production
OUT = HERE / "results.json"

HALF_LIVES = (30, 60, 120, 240)          # days; base is no weighting
DEV_SEASONS = (2022, 2023)              # 2021/22 dropped: amendment 2, DESIGN.md
TEST_SEASONS = (2024, 2025)
CUTOFF_MONTHS = (10, 11, 12, 1, 2, 3)    # the 1st of each, in the season starting in July of S
BEFORE_MINUTES = 450                     # his minutes in the season before the cut-off
AFTER_MINUTES = 900                      # and after it, for the target
TIE = 0.05                               # development: a half-life must beat base by this much
PASS = 0.10                              # test: base MAE - chosen MAE at least this, interval above 0
BOOT = 2000
WORKERS = 3

D = {}                                   # the inputs, loaded once before the workers fork


def norms_at(rows):
    """pr._norms as known from rows; a stat with no 900+ minute seasons yet (team xG conceded
    before xG began) takes its norm from all the data (amendment 2026-12-14, DESIGN.md)."""
    seasons = defaultdict(lambda: {"sums": dict.fromkeys(pr.SUMS, 0.0), "roles": Counter(), "broad": Counter()})
    for row in rows:
        if row[9] in pr.REFERENCE:
            pr._add_season(seasons[(row[2], row[8])], row)
    groups = defaultdict(list)
    for entry in seasons.values():
        if entry["sums"]["minutes"] < 900:
            continue
        pos = pr.season_group(entry)
        m = pr.metrics(entry["sums"])
        if pos in pr.WEIGHTS and m:
            groups[pos].append(m)
    norms = {}
    for pos, ms in groups.items():
        norms[pos] = {}
        for k in pr.WEIGHTS[pos]:
            vals = [r[k] for r in ms if r[k] is not None]
            if not vals:
                norms[pos][k] = D["norms_all"][pos][k]
                continue
            mean = sum(vals) / len(vals)
            sd = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** .5 or 1
            norms[pos][k] = (mean, sd)
    return norms


def cutoffs(seasons):
    return [(s, datetime(s + (m < 7), m, 1, tzinfo=timezone.utc)) for s in seasons for m in CUTOFF_MONTHS]


def load():
    with open(INPUTS, "rb") as fh:
        data = pickle.load(fh)
    fx = {f[0]: f for f in data["fixtures"]}
    data["kickoff"] = {f[0]: f[1] for f in data["fixtures"]}
    data["apps"] = sorted((r for r in data["appearances"] if r[0] in fx and r[10] in ("FT", "AET", "PEN")),
                          key=lambda r: (data["kickoff"][r[0]], r[0], r[1], r[2]))
    del data["appearances"]
    player_leagues = set(config.PLAYER_LEAGUES)
    data["league_fixtures"] = [f for f in data["fixtures"] if f[3] in player_leagues]
    data["rank_rows"] = [(fx[f][1], fx[f][2], t, lt) for (f, t), lt in data["team_rank"].items()
                         if f in fx and lt is not None]
    D.update(data)
    D["norms_all"] = pr._norms(D["apps"])


def team_games(fixtures):
    n = Counter()
    for _, _, season, _, home, away in fixtures:
        n[(home, season)] += 1
        n[(away, season)] += 1
    return [(t, y, c) for (t, y), c in n.items()]


def team_level(before):
    sums = defaultdict(lambda: [0.0, 0])
    for kickoff, season, team, lt in D["rank_rows"]:
        if kickoff < before:
            sums[(team, season)][0] += float(lt)
            sums[(team, season)][1] += 1
    return [(t, y, s / n, n) for (t, y), (s, n) in sums.items()]


def weighted(rows, season, cutoff, half_life):
    """rows with season `season` weighted 0.5 ^ (days before cutoff / half_life), rescaled per
    player so his minutes that season are unchanged; other rows as they are."""
    if half_life is None:
        return rows
    k = {}
    totals = defaultdict(lambda: [0.0, 0.0])
    for i, r in enumerate(rows):
        if r[8] == season and r[3]:
            days = (cutoff - D["kickoff"][r[0]]).total_seconds() / 86400
            k[i] = 0.5 ** (days / half_life)
            totals[r[2]][0] += r[3]
            totals[r[2]][1] += r[3] * k[i]
    out = []
    for i, r in enumerate(rows):
        if i in k:
            f = k[i] * totals[r[2]][0] / totals[r[2]][1]
            out.append(r[:3] + (r[3] * f,) + r[4:11] + tuple(None if v is None else v * f for v in r[11:-1])
                       + (r[-1],))
        else:
            out.append(r)
    return out


def model(rows, season, before, fixtures, detail=None):
    retired = {p: y for p, y in D["retired"].items() if y < season}
    return pr.season_model(
        D["norms"], rows, D["team_rank"], born=D["born"],
        team_level=team_level(before), careers=[c for c in D["careers"] if c[1] <= season],
        covered={(r[1], r[8]) for r in rows}, team_games=team_games(fixtures),
        other_seasons=[o for o in D["other_seasons"] if o[3] < season], retired=retired, detail=detail)


def one_cutoff(args):
    """{(player): {"before": minutes, "after": minutes, "target": evidence, "base": rank, H: rank}}
    for the players in the population at this cut-off, and their keeper flag."""
    season, cutoff, arms = args
    before = [r for r in D["apps"] if D["kickoff"][r[0]] < cutoff]
    D["norms"] = norms_at(before)        # stat norms as known at the cut-off, unweighted, for every run
    fx_before = [f for f in D["league_fixtures"] if f[1] < cutoff]
    mins_before = Counter()
    keeper = {}
    for r in before:
        if r[8] == season and r[3]:
            mins_before[r[2]] += r[3]
            keeper[r[2]] = keeper.get(r[2], False) or r[5] == "G"
    # target: earlier seasons in full, plus this season from the cut-off on
    after = [r for r in D["apps"] if r[8] < season or (r[8] == season and D["kickoff"][r[0]] >= cutoff)]
    fx_after = [f for f in D["league_fixtures"] if f[2] < season or (f[2] == season and f[1] >= cutoff)]
    detail = {}
    model(after, season, datetime.max.replace(tzinfo=timezone.utc), fx_after, detail=detail)
    pop = {}
    for p, m in mins_before.items():
        t = detail.get((p, season))
        if m >= BEFORE_MINUTES and t and t[0] is not None and t[1] >= AFTER_MINUTES:
            pop[p] = {"before": m, "after": t[1], "target": t[0], "keeper": keeper[p]}
    for arm in arms:
        rows = model(weighted(before, season, cutoff, arm), season, cutoff, fx_before)
        got = {p: r for p, y, r, _, _ in rows if y == season}
        for p in pop:
            pop[p]["base" if arm is None else str(arm)] = got.get(p)
    return season, cutoff.date().isoformat(), pop


def run(cuts, arms):
    if WORKERS > 1:
        with multiprocessing.get_context("fork").Pool(WORKERS) as pool:
            return pool.map(one_cutoff, [(s, c, arms) for s, c in cuts], chunksize=1)
    return [one_cutoff((s, c, arms)) for s, c in cuts]


def rows_of(results, arm):
    """(player, base error, arm error, keeper) for every player-cutoff both ranked."""
    out = []
    for season, cutoff, pop in results:
        for p, v in pop.items():
            if v.get("base") is not None and v.get(arm) is not None:
                out.append((p, abs(v["base"] - v["target"]), abs(v[arm] - v["target"]), v["keeper"],
                            v["base"] - v["target"], v[arm] - v["target"]))
    return out


def summary(rows):
    n = len(rows)
    if not n:
        return {"n": 0}
    mae_b = sum(r[1] for r in rows) / n
    mae_a = sum(r[2] for r in rows) / n
    return {"n": n, "players": len({r[0] for r in rows}), "mae_base": round(mae_b, 4), "mae_arm": round(mae_a, 4),
            "gain": round(mae_b - mae_a, 4),
            "rmse_base": round((sum(r[4] ** 2 for r in rows) / n) ** .5, 4),
            "rmse_arm": round((sum(r[5] ** 2 for r in rows) / n) ** .5, 4),
            "bias_base": round(sum(r[4] for r in rows) / n, 4), "bias_arm": round(sum(r[5] for r in rows) / n, 4)}


def bootstrap(rows, seed=45):
    """95% interval of the MAE gain, resampling players (all their cut-offs together)."""
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r[1] - r[2])
    groups = [(sum(v), len(v)) for v in by.values()]
    rng = random.Random(seed)
    gains = []
    for _ in range(BOOT):
        s = n = 0
        for _ in groups:
            g = groups[rng.randrange(len(groups))]
            s += g[0]
            n += g[1]
        gains.append(s / n)
    gains.sort()
    return [round(gains[int(.025 * BOOT)], 4), round(gains[int(.975 * BOOT) - 1], 4)]


def report(results, arm):
    rows = rows_of(results, arm)
    return {"all": summary(rows), "outfield": summary([r for r in rows if not r[3]]),
            "keepers": summary([r for r in rows if r[3]]), "interval": bootstrap(rows)}


def main():
    load()
    source = (ROOT / "thecornerfc/models/player_ratings.py").read_bytes()
    head = {"model_sha256": hashlib.sha256(source).hexdigest(), "environment": D["environment"],
            "half_lives": HALF_LIVES, "dev_seasons": DEV_SEASONS, "test_seasons": TEST_SEASONS,
            "cutoff_months": CUTOFF_MONTHS}
    if "--time" in sys.argv:
        s, c = cutoffs(TEST_SEASONS[-1:])[0]
        t = time.time()
        one_cutoff((s, c, [None]))
        print(f"one cut-off, target + base: {time.time() - t:.0f}s (no score read)")
        return
    t = time.time()
    dev = run(cutoffs(DEV_SEASONS), [None, *HALF_LIVES])
    out = dict(head, development={str(h): report(dev, str(h)) for h in HALF_LIVES})
    best = min(HALF_LIVES, key=lambda h: out["development"][str(h)]["all"]["mae_arm"])
    gain = out["development"][str(best)]["all"]["gain"]
    out["chosen"] = best if gain >= TIE else None
    out["development_seconds"] = round(time.time() - t)
    if out["chosen"] is None:
        out["test"] = "not read: no half-life beat base by the tie margin on development"
        out["verdict"] = "base kept"
    else:
        test = run(cutoffs(TEST_SEASONS), [None, best])
        out["test"] = report(test, str(best))
        g, lo = out["test"]["all"]["gain"], out["test"]["interval"][0]
        out["verdict"] = "pass" if g >= PASS and lo > 0 else "fail"
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("chosen", "verdict")}), "->", OUT)


if __name__ == "__main__":
    main()
