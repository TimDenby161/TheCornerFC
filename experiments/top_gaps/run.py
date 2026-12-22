"""The very top keeps its own gaps: above each group's 99th-percentile regular, a player's matched
rank is all regulars' 99th percentile plus his distance above his group's, scaled so the
furthest-clear group's best reaches the top, against production's (every group's best at the
top). See DESIGN.md. Written before any result was read; never edited after. Reads
experiments/recent_form's saved inputs (production, read-only).

    python experiments/top_gaps/run.py
"""
import bisect
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location("rf_run", ROOT / "experiments/recent_form/run.py")
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

SEASONS = (2021, 2022, 2023, 2024, 2025)
SEED, DRAWS = 20260927, 2000
REGULAR = 900
TOP_Q = 0.99
GROUP = {}                       # {(player, season): spread group} from the last run
TOP = {}                         # {(player, season): True} in his group's top 1% before matching
_orig_match = pr._match_spreads


def quantile(sorted_v, q):
    x = q * (len(sorted_v) - 1)
    j = min(int(x), len(sorted_v) - 2)
    return sorted_v[j] + (sorted_v[j + 1] - sorted_v[j]) * (x - j)


def note(rows, group_of, marks):
    """Fill GROUP and TOP from the rows before matching."""
    bg = {k: pr.SPREAD_GROUPS.get(g, g) for k, g in group_of.items()}
    GROUP.clear(); GROUP.update(bg); TOP.clear()
    maps = pr._spread_maps(rows, bg, marks)
    for p, y, r, *_ in rows:
        m = maps.get(y, {}).get(bg.get((p, y)))
        if m and r >= quantile(m[0], TOP_Q):
            TOP[(p, y)] = True
    return bg, maps


def match_four(rows, group_of, last_season, projections=None, position_ranks=None, marks=None):
    note(rows, group_of, marks)
    return _orig_match(rows, group_of, last_season, None, None, marks)


def match_gaps(rows, group_of, last_season, projections=None, position_ranks=None, marks=None):
    bg, maps = note(rows, group_of, marks)
    tops = {}
    for y, groups in maps.items():
        pooled = next(iter(groups.values()))[1]
        p99, pmax = quantile(pooled, TOP_Q), pooled[-1]
        g = {grp: (quantile(mine, TOP_Q), mine[-1]) for grp, (mine, _) in groups.items()}
        G = max((gmax - g99 for g99, gmax in g.values()), default=0.0)
        tops[y] = (p99, pmax, G, g)

    def remap(p, y, r):
        grp = bg.get((p, y))
        m = maps.get(y, {}).get(grp)
        if not m:
            return r
        p99, pmax, G, g = tops[y]
        g99 = g[grp][0]
        if r <= g99 or G <= 0:
            return pr.spread_rank(r, *m)
        return round(min(p99 + (r - g99) * (pmax - p99) / G, pmax), 1)
    return [(p, y, remap(p, y, r), m, t) for p, y, r, m, t in rows]


def model(season, arm, upto=None):
    upto = upto if upto is not None else [r for r in rf.D["apps"] if r[8] <= season]
    end = datetime(season + 1, 7, 1, tzinfo=timezone.utc)
    rf.D["norms"] = rf.norms_at(upto)
    pr._match_spreads = {"four": match_four, "gaps": match_gaps}[arm]
    try:
        out = pr.season_model(
            rf.D["norms"], upto, rf.D["team_rank"], born=rf.D["born"], team_level=rf.team_level(end),
            careers=[c for c in rf.D["careers"] if c[1] <= season], covered={(r[1], r[8]) for r in upto},
            team_games=rf.team_games([f for f in rf.D["league_fixtures"] if f[2] <= season]),
            other_seasons=[o for o in rf.D["other_seasons"] if o[3] <= season],
            retired={p: y for p, y in rf.D["retired"].items() if y <= season},
            squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=True, match_spreads=True)
    finally:
        pr._match_spreads = _orig_match
    ranks = {p: (r, m) for p, y, r, m, _ in out if y == season}
    return ranks, {p for (p, y) in TOP if y == season}, {p: g for (p, y), g in GROUP.items() if y == season}


def main():
    rf.load()
    D = rf.D
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest(),
           "spread_groups": pr.SPREAD_GROUPS}
    ranks, top, groups = {}, defaultdict(set), {}
    for season in SEASONS:
        for arm in ("four", "gaps"):
            ranks[(arm, season)], t, g = model(season, arm)
            top[season] |= t
            groups[season] = g
        print(season, "done", flush=True)
    rows = []
    for y in SEASONS[:-1]:
        for p in ranks[("four", y)]:
            if all(p in ranks[(a, s)] and ranks[(a, s)][p][1] >= REGULAR for a in ("four", "gaps") for s in (y, y + 1)):
                rows.append({"y": y, "player": p, "top": p in top[y],
                             **{f"{a}_{k}": ranks[(a, s)][p][0] for a in ("four", "gaps") for k, s in (("a", y), ("b", y + 1))}})
    players = sorted({r["player"] for r in rows})
    by_player = defaultdict(list)
    for i, r in enumerate(rows):
        by_player[r["player"]].append(i)

    def corr(idx, arm):
        if len(idx) < 3:
            return None
        a = np.array([rows[i][f"{arm}_a"] for i in idx]); b = np.array([rows[i][f"{arm}_b"] for i in idx])
        return float(np.corrcoef(a, b)[0, 1])
    allidx = list(range(len(rows)))
    rf_, rg = corr(allidx, "four"), corr(allidx, "gaps")
    rng = np.random.default_rng(SEED)
    draws = []
    for _ in range(DRAWS):
        pick = rng.integers(0, len(players), len(players))
        idx = [i for k in pick for i in by_player[players[k]]]
        draws.append(corr(idx, "gaps") - corr(idx, "four"))
    ci = np.quantile(draws, [.025, .975]).tolist()
    out["primary"] = {"rows": len(rows), "players": len(players), "four_r": rf_, "gaps_r": rg,
                      "delta": rg - rf_, "ci95": ci, "passes": bool(ci[0] > -0.005)}
    topidx = [i for i, r in enumerate(rows) if r["top"]]
    out["top_rows"] = {"n": len(topidx), "four_r": corr(topidx, "four"), "gaps_r": corr(topidx, "gaps")}
    out["sharing_top_rank"] = {}
    for y in SEASONS:
        s = {}
        for arm in ("four", "gaps"):
            reg = [r for r, m in ranks[(arm, y)].values() if m >= REGULAR]
            best = max(reg)
            s[arm] = sum(abs(r - best) < 1e-9 for r in reg)
        out["sharing_top_rank"][str(y)] = s
    # the current season, for reading only
    cur = {}
    for arm in ("four", "gaps"):
        r, _, g = model(2026, arm, [x for x in D["apps"]])
        best = sorted(r.items(), key=lambda kv: -kv[1][0])[:20]
        cur[arm] = [[p, g.get(p), v[0], v[1]] for p, v in best]
    out["current_top20"] = cur
    (HERE / "results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(out["primary"], indent=1))


if __name__ == "__main__":
    main()
