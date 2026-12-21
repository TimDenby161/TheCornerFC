"""Breaking the ties at the top (MC-0089): which order of the players at a season's ceiling says
how they rank the next season. See DESIGN.md. Written before any result was read; never edited
after. Reads experiments/recent_form's saved inputs (production, read-only).

    python experiments/ceiling_ties/run.py
"""
import hashlib
import importlib.util
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location("ms_run", ROOT / "experiments/match_spreads/run.py")
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)          # its season_model run, unchanged
rf = ms.rf

REGULAR = 900
SEED, DRAWS = 20260927, 2000
KEYS = ("raw", "lead", "pool")
KIMMICH = 502


def pooled(rows, key):
    """Rows-weighted mean over seasons of Spearman(key, next rank) within each season (3+ rows)."""
    by = defaultdict(list)
    for r in rows:
        by[r["season"]].append(r)
    total = weight = 0.0
    for v in by.values():
        if len(v) < 3:
            continue
        x, y = [r[key] for r in v], [r["next"] for r in v]
        if len(set(x)) < 2 or len(set(y)) < 2:
            continue
        rho = spearmanr(x, y).statistic
        total += rho * len(v)
        weight += len(v)
    return total / weight if weight else None


def main():
    rf.load()
    D = rf.D
    D["norms"] = rf.norms_at(D["apps"])
    season = max(r[8] for r in D["apps"])
    mins = Counter()
    for r in D["apps"]:
        mins[(r[2], r[8])] += r[3] or 0
    seen = {}
    _orig = pr._match_spreads

    def capture(rows, group_of, last_season, projections=None, position_ranks=None):
        seen["raw"] = {(p, y): r for p, y, r, _, _ in rows}
        seen["group"] = dict(group_of)
        seen["maps"] = pr._spread_maps(rows, group_of)
        return _orig(rows, group_of, last_season, projections, position_ranks)
    pr._match_spreads = capture
    out_rows = ms.run(True)
    pr._match_spreads = _orig
    final = {(p, y): r for p, y, r, _, _ in out_rows}
    raw, group, maps = seen["raw"], seen["group"], seen["maps"]
    top = {}
    for (p, y), r in final.items():
        if mins[(p, y)] >= REGULAR:
            top[y] = max(top.get(y, 0.0), r)
    at = []
    for (p, y), r in final.items():
        g = group.get((p, y))
        if y not in top or abs(r - top[y]) > 1e-9 or g not in maps.get(y, {}):
            continue
        mine = maps[y][g][0]
        second = mine[-2] if len(mine) > 1 else mine[-1]
        at.append({"player": p, "season": y, "group": g, "raw": raw[(p, y)], "lead": raw[(p, y)] - second,
                   "pool": len(mine), "regular": mins[(p, y)] >= REGULAR,
                   "next": final.get((p, y + 1)) if mins[(p, y + 1)] >= REGULAR else None})
    rows = [r for r in at if r["regular"] and r["next"] is not None]
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"), "season": season,
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest(),
           "at_ceiling": Counter(str(r["season"]) for r in at), "rows": len(rows),
           "rows_by_season": Counter(str(r["season"]) for r in rows), "keys": {}}
    rng = np.random.default_rng(SEED)
    for k in KEYS:
        est = pooled(rows, k)
        draws = []
        for _ in range(DRAWS):
            sample = [rows[i] for i in rng.integers(0, len(rows), len(rows))]
            v = pooled(sample, k)
            if v is not None:
                draws.append(v)
        out["keys"][k] = {"spearman": est, "ci95": np.quantile(draws, [.025, .975]).tolist() if draws else None}
    chosen = max(KEYS, key=lambda k: out["keys"][k]["spearman"] if out["keys"][k]["spearman"] is not None else -2)
    ci = out["keys"][chosen]["ci95"]
    out["primary"] = {"chosen": chosen, "spearman": out["keys"][chosen]["spearman"], "ci95": ci,
                      "passes": bool(ci is not None and ci[0] > 0)}
    now = [r for r in at if r["season"] == season]
    out["current"] = {k: [[r["player"], r["group"], round(r[k], 2)] for r in sorted(now, key=lambda r: -r[k])]
                      for k in KEYS}
    out["current_kimmich_place"] = {k: next((i + 1 for i, r in enumerate(sorted(now, key=lambda r: -r[k]))
                                             if r["player"] == KIMMICH), None) for k in KEYS}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out["primary"], indent=1))


if __name__ == "__main__":
    main()
