"""Matched spreads in four broad groups (MC-0094): season ranks matched in GK/D/M/F against the
nine role groups, judged by how well a season's ranks repeat the next season. See DESIGN.md.
Written before any result was read; never edited after. Reads experiments/recent_form's saved
inputs (production, read-only).

    python experiments/broad_spreads/run.py
"""
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc.models import player_ratings as pr  # noqa: E402

_spec = importlib.util.spec_from_file_location("rf_run", ROOT / "experiments/recent_form/run.py")
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

SEASONS = (2021, 2022, 2023, 2024, 2025)   # amended 2026-12-22 before any result: 2020 alone cannot fit the age curve
SEED, DRAWS = 20260927, 2000
REGULAR = 900
BROAD = {"GK": "GK", "CB": "D", "FB": "D", "WB": "D", "DM": "M", "CM": "M", "AM": "M", "W": "F", "ST": "F"}
GROUP = {}                       # {(player, season): role group} from the last run
_orig_match = pr._match_spreads


def match_nine(rows, group_of, last_season, projections=None, position_ranks=None, marks=None):
    GROUP.clear(); GROUP.update(group_of)
    return _orig_match(rows, group_of, last_season, projections, position_ranks, marks)


def match_four(rows, group_of, last_season, projections=None, position_ranks=None, marks=None):
    GROUP.clear(); GROUP.update(group_of)
    return _orig_match(rows, {k: BROAD.get(g, g) for k, g in group_of.items()}, last_season, None, None, marks)


def model(season, arm):
    upto = [r for r in rf.D["apps"] if r[8] <= season]
    end = datetime(season + 1, 7, 1, tzinfo=timezone.utc)
    rf.D["norms"] = rf.norms_at(upto)
    pr._match_spreads = {"nine": match_nine, "four": match_four, "off": match_nine}[arm]
    try:
        out = pr.season_model(
            rf.D["norms"], upto, rf.D["team_rank"], born=rf.D["born"], team_level=rf.team_level(end),
            careers=[c for c in rf.D["careers"] if c[1] <= season], covered={(r[1], r[8]) for r in upto},
            team_games=rf.team_games([f for f in rf.D["league_fixtures"] if f[2] <= season]),
            other_seasons=[o for o in rf.D["other_seasons"] if o[3] <= season],
            retired={p: y for p, y in rf.D["retired"].items() if y <= season},
            squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=True, match_spreads=(arm != "off"))
    finally:
        pr._match_spreads = _orig_match
    return {p: (r, m) for p, y, r, m, _ in out if y == season}, {p: g for (p, y), g in GROUP.items() if y == season}


def main():
    rf.load()
    D = rf.D
    clubs = defaultdict(lambda: defaultdict(int))          # {(player, season): {team: minutes}}
    for r in D["apps"]:
        clubs[(r[2], r[8])][r[1]] += r[3] or 0
    ranks, groups = {}, {}
    for season in SEASONS:
        for arm in ("off", "nine", "four"):
            ranks[(arm, season)], g = model(season, arm)
            if arm == "nine":
                groups[season] = g
        print(season, "done", flush=True)
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest()}
    rows = []
    for y in SEASONS[:-1]:
        for p in ranks[("nine", y)]:
            ok = all(p in ranks[(a, s)] and ranks[(a, s)][p][1] >= REGULAR for a in ("nine", "four") for s in (y, y + 1))
            if ok:
                rows.append({"y": y, "player": p, "group": groups[y].get(p),
                             **{f"{a}_{k}": ranks[(a, s)][p][0] for a in ("nine", "four") for k, s in (("a", y), ("b", y + 1))}})
    players = sorted({r["player"] for r in rows})
    by_player = defaultdict(list)
    for i, r in enumerate(rows):
        by_player[r["player"]].append(i)

    def corr(idx, arm):
        a = np.array([rows[i][f"{arm}_a"] for i in idx]); b = np.array([rows[i][f"{arm}_b"] for i in idx])
        return float(np.corrcoef(a, b)[0, 1]) if len(idx) > 2 else None
    allidx = list(range(len(rows)))
    r9, r4 = corr(allidx, "nine"), corr(allidx, "four")
    rng = np.random.default_rng(SEED)
    draws = []
    for _ in range(DRAWS):
        pick = rng.integers(0, len(players), len(players))
        idx = [i for k in pick for i in by_player[players[k]]]
        draws.append(corr(idx, "four") - corr(idx, "nine"))
    ci = np.quantile(draws, [.025, .975]).tolist()
    out["primary"] = {"rows": len(rows), "players": len(players), "nine_r": r9, "four_r": r4,
                      "delta": r4 - r9, "ci95": ci, "passes": bool(ci[0] > -0.005)}
    out["by_pair"] = {str(y): {a: corr([i for i, r in enumerate(rows) if r["y"] == y], a) for a in ("nine", "four")}
                      for y in SEASONS[:-1]}
    out["by_group"] = {g: {a: corr([i for i, r in enumerate(rows) if r["group"] == g], a) for a in ("nine", "four")}
                       for g in sorted({r["group"] for r in rows if r["group"]})}
    # 2025's regulars: shares at 90+ and 80+ by broad and role group, each arm
    bands = {}
    for arm in ("off", "nine", "four"):
        by = defaultdict(list)
        for p, (r, m) in ranks[(arm, 2025)].items():
            g = groups[2025].get(p)
            if m >= REGULAR and g:
                by["broad " + BROAD[g]].append(r); by[g].append(r)
        bands[arm] = {g: {"n": len(v), "90+": round(100 * sum(x >= 90 for x in v) / len(v), 1),
                          "80+": round(100 * sum(x >= 80 for x in v) / len(v), 1)} for g, v in sorted(by.items())}
    out["bands_2025"] = bands
    # teammates (same club, same season, both regulars there) whose order differs from 'off'
    swaps = {}
    for arm in ("nine", "four"):
        n = s = 0
        for y in SEASONS:
            team_of = defaultdict(list)
            for p, (r, m) in ranks[("off", y)].items():
                if m >= REGULAR and p in ranks[(arm, y)] and clubs[(p, y)]:
                    team, mins = max(clubs[(p, y)].items(), key=lambda kv: kv[1])
                    if mins >= REGULAR:
                        team_of[team].append(p)
            for ps in team_of.values():
                for a, b in combinations(ps, 2):
                    d0 = ranks[("off", y)][a][0] - ranks[("off", y)][b][0]
                    d1 = ranks[(arm, y)][a][0] - ranks[(arm, y)][b][0]
                    if d0 and d1:
                        n += 1; s += (d0 > 0) != (d1 > 0)
        swaps[arm] = {"pairs": n, "swapped": s, "share": round(s / n, 4) if n else None}
    out["teammate_swaps_vs_off"] = swaps
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out["primary"], indent=1))


if __name__ == "__main__":
    main()
