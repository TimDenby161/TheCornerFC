"""A regular's minutes in proportion to the season played (MC-0091): December ranks with the
900-minute regular mark against 900 x the share of the season played, judged by how close they
are to the end-of-season ranks. See DESIGN.md. Written before any result was read; never edited
after. Reads experiments/recent_form's saved inputs (production, read-only).

    python experiments/regular_mark/run.py
"""
import hashlib
import importlib.util
import json
import sys
from collections import Counter, defaultdict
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
MARK = {}                      # {season: regular minutes} for the run in progress (default SPREAD_MINUTES)
GROUP = {}                     # {(player, season): role group} from the last run
_orig_maps, _orig_match = pr._spread_maps, pr._match_spreads


def spread_maps(rows, group_of):
    """pr._spread_maps with the regular mark from MARK for a season, else SPREAD_MINUTES."""
    by = defaultdict(lambda: defaultdict(list))
    for p, y, r, m, _ in rows:
        if m >= MARK.get(y, pr.SPREAD_MINUTES) and group_of.get((p, y)):
            by[y][group_of[(p, y)]].append(r)
            by[y]["*"].append(r)
    maps = {}
    for y, groups in by.items():
        pooled = sorted(groups.pop("*"))
        maps[y] = {g: (sorted(v), pooled) for g, v in groups.items() if len(v) >= pr.SPREAD_MIN_PLAYERS}
    return maps


def match(rows, group_of, last_season, projections=None, position_ranks=None):
    GROUP.clear(); GROUP.update(group_of)
    return _orig_match(rows, group_of, last_season, projections, position_ranks)


def model(rows, season, before, fixtures):
    retired = {p: y for p, y in rf.D["retired"].items() if y < season}
    out = pr.season_model(
        rf.D["norms"], rows, rf.D["team_rank"], born=rf.D["born"], team_level=rf.team_level(before),
        careers=[c for c in rf.D["careers"] if c[1] <= season], covered={(r[1], r[8]) for r in rows},
        team_games=rf.team_games(fixtures), other_seasons=[o for o in rf.D["other_seasons"] if o[3] < season],
        retired=retired, squad_absence=pr.SQUAD_ABSENCE, exact_role_pct=True, match_spreads=True)
    return {p: r for p, y, r, _, _ in out if y == season}


def main():
    rf.load()
    D = rf.D
    pr._spread_maps, pr._match_spreads = spread_maps, match
    out = {"inputs": "recent_form_inputs.pickle", "environment": D.get("environment"),
           "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           "model_source_sha256": hashlib.sha256((ROOT / "thecornerfc/models/player_ratings.py").read_bytes()).hexdigest(),
           "seasons": {}}
    rows = []
    for season in SEASONS:
        cut = datetime(season, 12, 21, tzinfo=timezone.utc)
        end = datetime(season + 1, 7, 1, tzinfo=timezone.utc)
        all_fx = [f for f in D["league_fixtures"] if f[2] == season]
        s = sum(f[1] < cut for f in all_fx) / len(all_fx)
        # target: the whole season, as production
        upto = [r for r in D["apps"] if r[8] <= season]
        D["norms"] = rf.norms_at(upto)
        MARK.clear()
        target = model(upto, season, end, [f for f in D["league_fixtures"] if f[2] <= season])
        full_mins = Counter()
        for r in upto:
            if r[8] == season:
                full_mins[r[2]] += r[3] or 0
        before = [r for r in D["apps"] if D["kickoff"][r[0]] < cut]
        fx_before = [f for f in D["league_fixtures"] if f[1] < cut]
        D["norms"] = rf.norms_at(before)
        dec = {}
        for arm, mark in (("production", None), ("scaled", REGULAR * s)):
            MARK.clear()
            if mark is not None:
                MARK[season] = mark
            dec[arm] = model(before, season, cut, fx_before)
            if arm == "production":
                group = {p: g for (p, y), g in GROUP.items() if y == season}
        ceiling = {a: max(v.values()) for a, v in dec.items()}
        n_rows = 0
        for p, t in target.items():
            if full_mins[p] >= REGULAR and p in dec["production"] and p in dec["scaled"]:
                rows.append({"season": season, "player": p, "group": group.get(p), "target": t,
                             "production": dec["production"][p], "scaled": dec["scaled"][p],
                             "at_ceiling": dec["production"][p] >= ceiling["production"] - 1e-9})
                n_rows += 1
        out["seasons"][str(season)] = {"share_played": round(s, 3), "scaled_mark": round(REGULAR * s),
                                       "rows": n_rows,
                                       "at_ceiling": {a: sum(abs(r - ceiling[a]) < 1e-9 for r in v.values())
                                                      for a, v in dec.items()}}
        print(season, out["seasons"][str(season)], flush=True)
    pr._spread_maps, pr._match_spreads = _orig_maps, _orig_match
    err = {a: np.array([abs(r[a] - r["target"]) for r in rows]) for a in ("production", "scaled")}
    d = err["scaled"] - err["production"]
    rng = np.random.default_rng(SEED)
    draws = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(DRAWS)]
    ci = np.quantile(draws, [.025, .975]).tolist()
    out["primary"] = {"rows": len(rows), "production_mae": float(err["production"].mean()),
                      "scaled_mae": float(err["scaled"].mean()), "delta": float(d.mean()), "ci95": ci,
                      "passes": bool(d.mean() < 0 and ci[1] < 0)}
    def part(sel):
        idx = [i for i, r in enumerate(rows) if sel(r)]
        return {"n": len(idx), "production_mae": float(err["production"][idx].mean()) if idx else None,
                "scaled_mae": float(err["scaled"][idx].mean()) if idx else None}
    out["by_season"] = {str(y): part(lambda r, y=y: r["season"] == y) for y in SEASONS}
    out["by_group"] = {g: part(lambda r, g=g: r["group"] == g) for g in sorted({r["group"] for r in rows if r["group"]})}
    out["at_ceiling_in_december"] = part(lambda r: r["at_ceiling"])
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out["primary"], indent=1))


if __name__ == "__main__":
    main()
