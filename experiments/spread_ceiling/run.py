"""No rank above the best regular's (MC-0087): production's spread_rank against one that holds a
rank above the group's best regular at the ceiling. See DESIGN.md. Written before any result was
read; never edited after. Reads experiments/recent_form's saved inputs (production, read-only).

    python experiments/spread_ceiling/run.py
"""
import importlib.util
import json
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location("ms_run", ROOT / "experiments/match_spreads/run.py")
ms = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ms)          # its season_model run, unchanged
rf = ms.rf

REGULAR = 900
MIN_ROWS = 20
NAMED = {502: "Kimmich", 1100: "Haaland", 278: "Mbappe", 386828: "Lamine Yamal", 2937: "Rice", 133609: "Pedri"}
_production = pr.spread_rank


def ceiling(r, mine, pooled):
    """As spread_rank, but a rank above mine's best is held at pooled's best."""
    return _production(min(r, mine[-1]), mine, pooled)


def main():
    rf.load()
    D = rf.D
    D["norms"] = rf.norms_at(D["apps"])
    season = max(r[8] for r in D["apps"])
    mins = Counter()
    for r in D["apps"]:
        mins[(r[2], r[8])] += r[3] or 0
    names = {p[0]: p[1] for p in D.get("players", [])} if isinstance(D.get("players"), list) else {}
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"), "season": season,
           "code_sha256": __import__("hashlib").sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": __import__("hashlib").sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest()}
    arms = {}
    for name, fn in (("production", _production), ("ceiling", ceiling)):
        pr.spread_rank = fn
        rows = ms.run(True)
        arms[name] = {(p, y): r for p, y, r, _, _ in rows}
    pr.spread_rank = _production
    prod, ceil = arms["production"], arms["ceiling"]
    tops = {}
    for (p, y), r in prod.items():
        if mins[(p, y)] >= REGULAR:
            tops[y] = max(tops.get(y, 0.0), r)
    above = [(p, y) for (p, y), r in prod.items() if r > tops.get(y, 100.0) + 1e-9]
    rows = [(p, y) for p, y in above if (p, y + 1) in prod and mins[(p, y + 1)] >= REGULAR]
    err = {a: [abs(arms[a][(p, y)] - arms[a][(p, y + 1)]) for p, y in rows] for a in arms}
    out["primary"] = {"rows": len(rows), "above_ceiling_all_seasons": len(above),
                      **{f"{a}_mean_abs": round(statistics.mean(v), 3) if v else None for a, v in err.items()}}
    out["primary"]["decided"] = len(rows) >= MIN_ROWS
    out["primary"]["passes"] = bool(out["primary"]["decided"] and statistics.mean(err["ceiling"]) < statistics.mean(err["production"]))
    out["ceilings"] = {str(y): round(v, 1) for y, v in sorted(tops.items())}
    for a in arms:
        cur = sorted(((r, p) for (p, y), r in arms[a].items() if y == season), reverse=True)
        out[a] = {"above_ceiling_now": sum(r > tops.get(season, 100.0) + 1e-9 for r, _ in cur),
                  "top25": [[p, names.get(p), round(r, 1), mins[(p, season)]] for r, p in cur[:25]],
                  "named": {n: {"rank": arms[a].get((p, season)),
                                "place": next((i + 1 for i, (_, q) in enumerate(cur) if q == p), None),
                                "minutes": mins[(p, season)]} for p, n in NAMED.items()}}
        by = {(p, y): r for (p, y), r in arms[a].items()}
        pairs = [(r, by[(p, y + 1)]) for (p, y), r in by.items()
                 if (p, y + 1) in by and mins[(p, y)] >= REGULAR and mins[(p, y + 1)] >= REGULAR]
        out[a]["repeat"] = {"pairs": len(pairs), "pearson": round(statistics.correlation(*zip(*pairs)), 4)}
    moved = [abs(ceil[k] - prod[k]) for k in prod if k in ceil and ceil[k] != prod[k]]
    out["moved"] = {"player_seasons": len(moved), "mean_abs": round(statistics.mean(moved), 2) if moved else 0,
                    "max_abs": round(max(moved), 2) if moved else 0}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out["primary"], indent=1))


if __name__ == "__main__":
    main()
