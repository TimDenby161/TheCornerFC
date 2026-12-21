"""Matched spreads (MC-0082, the owner's decision): before and after.

Runs season_model on every season twice from experiments/recent_form's saved inputs
(.cache/recent_form_inputs.pickle, production, read-only), both with MC-0081's exact-role
percentiles: "before" with match_spreads off, "after" with it on. Reports, for current-season
regulars (900+ minutes this season), by the exact role they started most minutes in and by
role group: how many there are, the share at 90+, 80+, 70+ and 60+, and the median; how far ranks
moved; and how well a season's rank repeats the next (players with 900+ minutes in both).
No database, no API.

    python experiments/match_spreads/run.py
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
from thecornerfc.models.positions import GROUPS, GROUP_LABELS  # noqa: E402

_spec = importlib.util.spec_from_file_location("rf_run", ROOT / "experiments/recent_form/run.py")
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

REGULAR = 900
BANDS = (90, 80, 70, 60)


def run(flag):
    D = rf.D
    return pr.season_model(D["norms"], D["apps"], D["team_rank"], born=D["born"],
                           team_level=rf.team_level(datetime.max.replace(tzinfo=timezone.utc)),
                           careers=D["careers"], covered={(r[1], r[8]) for r in D["apps"]},
                           team_games=rf.team_games(D["league_fixtures"]), other_seasons=D["other_seasons"],
                           retired=D["retired"], squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=True,
                           match_spreads=flag)


def table(ranks, key, regs, order):
    by = defaultdict(list)
    for p in regs:
        if p in ranks:
            by[key[p]].append(ranks[p])
    return {k: {"n": len(v), **{f"{b}+": round(100 * sum(x >= b for x in v) / len(v), 1) for b in BANDS},
                "median": round(statistics.median(v), 1)} for k in order for v in [by.get(k)] if v}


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
    group = {p: GROUPS[r] for p, r in role.items()}
    regs = [p for p in role if mins[(p, season)] >= REGULAR]
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"), "season": season,
           "regulars": len(regs)}
    ranks = {}
    for name, flag in (("before", False), ("after", True)):
        rows = run(flag)
        ranks[name] = {p: r for p, y, r, _, _ in rows if y == season}
        by_season = {(p, y): r for p, y, r, _, _ in rows}
        pairs = [(r, by_season[(p, y + 1)]) for (p, y), r in by_season.items()
                 if (p, y + 1) in by_season and mins[(p, y)] >= REGULAR and mins[(p, y + 1)] >= REGULAR]
        out[name] = {"by_role": table(ranks[name], role, regs, GROUPS),
                     "by_group": table(ranks[name], group, regs, GROUP_LABELS),
                     "repeat": {"pairs": len(pairs), "pearson": round(statistics.correlation(*zip(*pairs)), 4)}}
    moved = [abs(ranks["after"][p] - ranks["before"][p]) for p in ranks["before"] if p in ranks["after"]]
    out["moved"] = {"players": len(moved), "mean_abs": round(statistics.mean(moved), 3), "max_abs": round(max(moved), 2)}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    for part in ("by_group", "by_role"):
        print(f"{'':5}{'n':>5} | {'90+':>11} | {'80+':>11} | {'70+':>11} | {'60+':>11} | {'median':>11}")
        for r, b in out["before"][part].items():
            a = out["after"][part][r]
            print(f"{r:5}{b['n']:>5} | " + " | ".join(f"{b[k]:>5}{a[k]:>6}" for k in ("90+", "80+", "70+", "60+", "median")))
    print(out["before"]["repeat"], out["after"]["repeat"], out["moved"])


if __name__ == "__main__":
    main()
