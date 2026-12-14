"""Out-of-position penalty (DESIGN.md, MC-0051): is a player's rank in a position he rarely
starts in marked down too far? Written and committed before any result was read.

At each cut-off season_model (player_ratings.py as committed) is given only what was known
before it (experiments/recent_form's loader, unchanged) and fills position_ranks once per
FAMILIARITY_PENALTY arm. The target is how he then played in that position: the same model's
season evidence from his starts there after the cut-off only, with no playing-time markdown.
Reads .cache/recent_form_inputs.pickle (recent_form/extract.py, read-only). No database, no API.

    python experiments/position_penalty/run.py
"""
import hashlib
import importlib.util
import json
import multiprocessing
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location("rf_run", ROOT / "experiments/recent_form/run.py")
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

PENALTIES = (10.0, 6.0, 3.0, 0.0)        # rank points; 10.0 is production's FAMILIARITY_PENALTY
PRODUCTION = 10.0
DEV_SEASONS = (2022, 2023)
TEST_SEASONS = (2024, 2025)
BEFORE_MINUTES = 450                     # his minutes in the season before the cut-off
AFTER_MINUTES = 450                      # his starting minutes in the position after it
TIE = 0.25                               # development: an arm must beat production's MAE by this
PASS = 0.5                               # test: gain at least this, player interval above zero
BOOT, SEED = 2000, 51
WORKERS = 3


def position_ranks(rows, season, before, fixtures, penalty):
    pr.FAMILIARITY_PENALTY = penalty
    out = {}
    D = rf.D
    pr.season_model(D["norms"], rows, D["team_rank"], born=D["born"], team_level=rf.team_level(before),
                    careers=[c for c in D["careers"] if c[1] <= season], covered={(r[1], r[8]) for r in rows},
                    team_games=rf.team_games(fixtures),
                    other_seasons=[o for o in D["other_seasons"] if o[3] < season],
                    retired={p: y for p, y in D["retired"].items() if y < season}, position_ranks=out)
    pr.FAMILIARITY_PENALTY = PRODUCTION
    return out


def evidence(rows, season):
    """The model's season evidence from rows, with no playing-time markdown (no club games
    given): how well he played, not how much."""
    D = rf.D
    detail = {}
    pr.season_model(D["norms"], rows, D["team_rank"], born=D["born"],
                    team_level=rf.team_level(datetime.max.replace(tzinfo=timezone.utc)),
                    careers=[c for c in D["careers"] if c[1] <= season], covered={(r[1], r[8]) for r in rows},
                    team_games=(), other_seasons=[o for o in D["other_seasons"] if o[3] < season],
                    retired={p: y for p, y in D["retired"].items() if y < season}, detail=detail)
    return detail


def one_cutoff(args):
    season, cutoff = args
    D = rf.D
    before = [r for r in D["apps"] if D["kickoff"][r[0]] < cutoff]
    D["norms"] = rf.norms_at(before)
    fx_before = [f for f in D["league_fixtures"] if f[1] < cutoff]
    mins_before = Counter()
    for r in before:
        if r[8] == season and r[3]:
            mins_before[r[2]] += r[3]
    ranks = {pen: position_ranks(before, season, cutoff, fx_before, pen) for pen in PENALTIES}
    later = [r for r in D["apps"] if r[8] == season and D["kickoff"][r[0]] >= cutoff]
    started = defaultdict(Counter)       # player -> {group: starting minutes after the cut-off}
    for r in later:
        g = pr.role_group(r[6]) if r[4] and r[6] else None
        if g and g != "GK":
            started[r[2]][g] += r[3] or 0
    # each player once: a position the penalty touches (ranks differ between arms) if he started
    # there enough after the cut-off ("away"), else his most-started untouched one ("home")
    pick = {}
    for p, gs in started.items():
        if mins_before[p] < BEFORE_MINUTES or p not in ranks[PRODUCTION]:
            continue
        prod, free = ranks[PRODUCTION][p], ranks[0.0][p]
        away = [g for g, m in gs.items() if m >= AFTER_MINUTES and g in prod and abs(prod[g] - free[g]) > 1e-9]
        home = [g for g, m in gs.items() if m >= AFTER_MINUTES and g in prod and abs(prod[g] - free[g]) <= 1e-9]
        if away:
            pick[p] = ("away", max(away, key=gs.get))
        elif home:
            pick[p] = ("home", max(home, key=gs.get))
    # target rows: earlier seasons in full; this season only his starts in the picked position after the cut-off
    keep = [r for r in D["apps"] if r[8] < season or (
        r[8] == season and D["kickoff"][r[0]] >= cutoff and r[2] in pick and r[4] and r[6]
        and pr.role_group(r[6]) == pick[r[2]][1])]
    detail = evidence(keep, season)
    out = []
    for p, (kind, g) in pick.items():
        t = detail.get((p, season))
        if t and t[0] is not None:
            out.append({"player": p, "kind": kind, "group": g, "minutes": started[p][g], "target": t[0],
                        **{str(pen): ranks[pen][p][g] for pen in PENALTIES}})
    return season, cutoff.date().isoformat(), out


def run(seasons):
    cuts = rf.cutoffs(seasons)
    with multiprocessing.get_context("fork").Pool(WORKERS) as pool:
        got = pool.map(one_cutoff, cuts, chunksize=1)
    return [row for _, _, rows in got for row in rows]


def score(rows, pen):
    """Mean absolute error on 'away' rows after removing the 'home' rows' mean error at
    production (the target has no playing-time markdown; this takes out that level shift)."""
    home = [r for r in rows if r["kind"] == "home"]
    away = [r for r in rows if r["kind"] == "away"]
    bias = sum(r[str(PRODUCTION)] - r["target"] for r in home) / len(home)
    errs = [(r["player"], abs(r[str(pen)] - r["target"] - bias), r[str(pen)] - r["target"] - bias) for r in away]
    return bias, errs


def summary(rows, pen):
    bias, errs = score(rows, pen)
    n = len(errs)
    return {"n_away": n, "players": len({e[0] for e in errs}), "n_home": sum(r["kind"] == "home" for r in rows),
            "home_bias": round(bias, 4), "mae": round(sum(e[1] for e in errs) / n, 4),
            "mean_error": round(sum(e[2] for e in errs) / n, 4)}


def bootstrap(rows, pen):
    _, base = score(rows, PRODUCTION)
    _, arm = score(rows, pen)
    by = defaultdict(lambda: [0.0, 0])
    for (p, eb, _), (_, ea, _) in zip(base, arm):
        by[p][0] += eb - ea
        by[p][1] += 1
    groups = list(by.values())
    rng = random.Random(SEED)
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


def main():
    rf.load()
    out = {"model_sha256": hashlib.sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest(),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "environment": rf.D["environment"], "penalties": PENALTIES}
    dev = run(DEV_SEASONS)
    out["development"] = {str(p): summary(dev, p) for p in PENALTIES}
    base = out["development"][str(PRODUCTION)]["mae"]
    best = min(PENALTIES, key=lambda p: out["development"][str(p)]["mae"])
    out["chosen"] = best if best != PRODUCTION and base - out["development"][str(best)]["mae"] >= TIE else None
    if out["chosen"] is None:
        out["test"] = "not read: no penalty beat production by the tie margin on development"
        out["verdict"] = "production kept"
    else:
        test = run(TEST_SEASONS)
        out["test"] = {str(p): summary(test, p) for p in (PRODUCTION, best)}
        gain = out["test"][str(PRODUCTION)]["mae"] - out["test"][str(best)]["mae"]
        out["test"]["gain"] = round(gain, 4)
        out["test"]["interval"] = bootstrap(test, best)
        out["verdict"] = "pass" if gain >= PASS and out["test"]["interval"][0] > 0 else "fail"
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("chosen", "verdict")}))


if __name__ == "__main__":
    main()
