"""Midfielders' matched season ranks held at their group's best rank before matching, against
production. See DESIGN.md. Written before any result was read; never edited after. Reads
experiments/recent_form's saved inputs (production, read-only)."""
import hashlib
import importlib.util
import json
import multiprocessing
import sys
import time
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

SEASONS, CURRENT, CURRENT_MARK = (2021, 2022, 2023, 2024, 2025), 2026, 410
REGULAR, SEED, DRAWS, WORKERS = 900, 20260927, 2000, 2
ARMS = ("now", "limit")


def matched(rows, group_of, marks, limit):
    """_match_spreads for season rows as on staging (MC-0108), with midfielders' top at their own
    best regular's unmatched rank when limit is set."""
    group_of = {k: pr.SPREAD_GROUPS.get(g, g) for k, g in group_of.items()}
    maps = pr._spread_maps(rows, group_of, marks)
    out = {}
    for p, y, r, *_ in rows:
        g = group_of.get((p, y))
        m = maps.get(y, {}).get(g)
        if not m:
            out[p] = r
            continue
        lines = {k: (pr._quantile(mine, pr.TOP_GAPS_Q), mine[-1]) for k, (mine, _) in maps[y].items()}
        p99, best = pr._quantile(m[1], pr.TOP_GAPS_Q), m[1][-1]
        widest = max(b - a for a, b in lines.values())
        top = min(pr.TOP_CAP.get(g, best), best)
        if limit and g == "M":
            top = min(top, lines[g][1])
        line = lines[g][0]
        if r <= line or widest <= 0 or p99 >= top:
            out[p] = min(pr.spread_rank(r, *m), top)
        else:
            out[p] = round(min(p99 + (r - line) * (top - p99) / widest, top), 1)
    return out


def season(y):
    """{player: (now, limit, minutes, group, unmatched)} for season y from data up to y."""
    started, kept = time.time(), {}
    D = rf.D
    upto = [r for r in D["apps"] if r[8] <= y]
    end = datetime(y + 1, 7, 1, tzinfo=timezone.utc)

    def capture(rows, group_of, last, projections=None, position_ranks=None, marks=None):
        mine = [r for r in rows if r[1] == y]
        groups = {k: g for k, g in group_of.items() if k[1] == y}
        marks = {CURRENT: CURRENT_MARK} if y == CURRENT else None
        arms = [matched(mine, groups, marks, flag) for flag in (False, True)]
        kept.update({p: (arms[0][p], arms[1][p], m, groups.get((p, y)), r) for p, _, r, m, _ in mine})
        return rows
    original, pr._match_spreads = pr._match_spreads, capture
    try:
        pr.season_model(
            rf.norms_at(upto), upto, D["team_rank"], born=D["born"], team_level=rf.team_level(end),
            careers=[c for c in D["careers"] if c[1] <= y], covered={(r[1], r[8]) for r in upto},
            team_games=rf.team_games([f for f in D["league_fixtures"] if f[2] <= y]),
            other_seasons=[o for o in D["other_seasons"] if o[3] <= y],
            retired={p: s for p, s in D["retired"].items() if s <= y},
            squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=True, match_spreads=True)
    finally:
        pr._match_spreads = original
    print(y, "done", round(time.time() - started), "s", flush=True)
    return y, kept


def moments(a, b, idx, n):
    return np.column_stack([np.bincount(idx, w, n) for w in (np.ones(len(a)), a, b, a * a, b * b, a * b)])


def r_of(s):
    n, a, b, aa, bb, ab = np.moveaxis(np.asarray(s), -1, 0)
    return (n * ab - a * b) / np.sqrt((n * aa - a * a) * (n * bb - b * b))


def compare(rows):
    ids, idx = np.unique([r[0] for r in rows], return_inverse=True)
    v = np.array([r[1:5] for r in rows], float)
    mom = [moments(v[:, 2 * i] - 70, v[:, 2 * i + 1] - 70, idx, len(ids)) for i in (0, 1)]
    r = [float(r_of(m.sum(0))) for m in mom]
    rng, draws = np.random.default_rng(SEED), []
    for _ in range(DRAWS):
        t = np.bincount(rng.integers(0, len(ids), len(ids)), minlength=len(ids))
        draws.append(r_of(t @ mom[1]) - r_of(t @ mom[0]))
    return {"rows": len(rows), "players": len(ids), "now_r": r[0], "limit_r": r[1], "delta": r[1] - r[0],
            "ci95": np.quantile(draws, [.025, .975]).tolist()}


def main():
    rf.load()
    apps = pr.player_xg(pr.possession_adjusted(rf.D["apps"]))
    rf.D["apps"] = apps
    rf.D["norms_all"] = pr._norms(apps)
    print("loaded", flush=True)
    with multiprocessing.get_context("fork").Pool(WORKERS, maxtasksperchild=1) as pool:
        got = dict(pool.imap_unordered(season, (CURRENT, *reversed(SEASONS))))
    rows, mids = [], []
    for y in SEASONS[:-1]:
        for p, a in got[y].items():
            b = got[y + 1].get(p)
            if b and a[2] >= REGULAR and b[2] >= REGULAR:
                rows.append((p, a[0], b[0], a[1], b[1]))
                if pr.SPREAD_GROUPS.get(a[3]) == "M":
                    mids.append(rows[-1])
    primary = compare(rows)
    primary["passes"] = bool(primary["ci95"][0] > -0.005)
    top = {}
    for y, g in got.items():
        mine = [v for v in g.values() if pr.SPREAD_GROUPS.get(v[3]) == "M" and v[2] >= (CURRENT_MARK if y == CURRENT else REGULAR)]
        gap = [v[0] - v[1] for v in mine]
        top[str(y)] = {"best_midfielder_unmatched": max(v[4] for v in mine), "now": max(v[0] for v in mine),
                       "limit": max(v[1] for v in mine), "moved": sum(d > 0 for d in gap), "most_moved": round(max(gap), 1)}
    current = {arm: [[p, v[3], v[i], v[2]] for p, v in sorted(got[CURRENT].items(), key=lambda kv: -kv[1][i])[:15]]
               for i, arm in enumerate(ARMS)}
    out = {"generated_at": datetime.now(timezone.utc).isoformat(), "inputs": "recent_form_inputs.pickle", "environment": rf.D.get("environment"),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256(Path(pr.__file__).read_bytes()).hexdigest(),
           "primary": primary, "midfielders": compare(mids), "midfield_top": top, "current_top15": current}
    (HERE / "results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
