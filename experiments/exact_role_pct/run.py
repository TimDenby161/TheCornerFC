"""Exact-role percentiles (MC-0081, the owner's decision): before and after.

Runs season_model on every season once with exact_role_pct off (as before) and once on, from
experiments/recent_form's saved inputs (.cache/recent_form_inputs.pickle, production,
read-only). Reports, for current-season regulars (900+ minutes this season) by the exact role
they started most minutes in this season: how many there are, the share at 90+, 80+, 70+ and
60+, and the median; how far ranks moved; and, as a guard, how well a season's evidence repeats
the next season (players with 900+ minutes in both). No database, no API.

    python experiments/exact_role_pct/run.py
"""
import importlib.util
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.models.positions import GROUPS  # noqa: E402

_spec = importlib.util.spec_from_file_location("rf_run", ROOT / "experiments/recent_form/run.py")
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

REGULAR = 900
BANDS = (90, 80, 70, 60)


def run(flag):
    D = rf.D
    detail = {}
    rows = pr.season_model(D["norms"], D["apps"], D["team_rank"], born=D["born"],
                           team_level=rf.team_level(datetime.max.replace(tzinfo=timezone.utc)),
                           careers=D["careers"], covered={(r[1], r[8]) for r in D["apps"]},
                           team_games=rf.team_games(D["league_fixtures"]), other_seasons=D["other_seasons"],
                           retired=D["retired"], detail=detail, squad_absence=pr.SQUAD_ABSENCE,
                           exact_role_pct=flag)
    return rows, detail


def table(ranks, role, regs):
    by = defaultdict(list)
    for p in regs:
        if p in ranks:
            by[role[p]].append(ranks[p])
    out = {}
    for r in GROUPS:
        v = by.get(r)
        if v:
            out[r] = {"n": len(v), **{f"{b}+": round(100 * sum(x >= b for x in v) / len(v), 1) for b in BANDS},
                      "median": round(statistics.median(v), 1)}
    return out


def repeat(detail, mins):
    pairs = [(detail[(p, s)][0], detail[(p, s + 1)][0]) for (p, s) in detail
             if (p, s + 1) in detail and mins.get((p, s), 0) >= REGULAR and mins.get((p, s + 1), 0) >= REGULAR
             and detail[(p, s)][0] is not None and detail[(p, s + 1)][0] is not None]
    return {"pairs": len(pairs), "pearson": round(statistics.correlation(*zip(*pairs)), 4)}


def main():
    rf.load()
    D = rf.D
    D["norms"] = rf.norms_at(D["apps"])
    season = max(r[8] for r in D["apps"])
    mins, starts = Counter(), defaultdict(Counter)
    for r in D["apps"]:
        mins[(r[2], r[8])] += r[3] or 0
        if r[8] == season and r[4] and r[6]:
            starts[r[2]][r[6]] += r[3] or 0
    role = {p: c.most_common(1)[0][0] for p, c in starts.items()}
    regs = [p for p in role if mins[(p, season)] >= REGULAR]
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"), "season": season,
           "regulars": len(regs)}
    ranks = {}
    for name, flag in (("before", False), ("after", True)):
        rows, detail = run(flag)
        ranks[name] = {p: r for p, y, r, _, _ in rows if y == season}   # published ranks
        out[name] = {"by_role": table(ranks[name], role, regs), "repeat": repeat(detail, mins)}
    moved = [abs(ranks["after"][p] - ranks["before"][p]) for p in ranks["before"] if p in ranks["after"]]
    by_role = defaultdict(list)
    for p in regs:
        if p in ranks["before"] and p in ranks["after"]:
            by_role[role[p]].append(ranks["after"][p] - ranks["before"][p])
    out["moved"] = {"players": len(moved), "mean_abs": round(statistics.mean(moved), 3),
                    "max_abs": round(max(moved), 2), "share_unchanged": round(sum(m < 1e-9 for m in moved) / len(moved), 3),
                    "mean_change_by_role": {r: round(statistics.mean(v), 2) for r, v in sorted(by_role.items())}}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
