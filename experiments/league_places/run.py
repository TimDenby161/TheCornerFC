"""Late-season stakes from each league's real places in A18's trees (DESIGN.md, I-016, MC-0112):
MC-0105's run (experiments/late_season_stakes/run.py) unchanged except the zones, which come from
the feed's stored description of each table position instead of the top and bottom three.

    python experiments/league_places/run.py

Offline: reads experiments/research_frame/inputs.json.gz and this folder's inputs.json.gz (written
by extract.py, read-only), and A18's recipe from experiments/architectures (imported, not changed).
Needs numpy, scipy, scikit-learn.
Writes results.json beside it.
"""
import gzip
import hashlib
import importlib.util
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "research_frame"))
import features  # noqa: E402
import frame  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arch = _load("architectures_run", ROOT / "experiments" / "architectures" / "run.py")
gapr = _load("gap_ratings_run", ROOT / "experiments" / "gap_ratings" / "run.py")

HERE = Path(__file__).parent
OUT = HERE / "results.json"

ZONE = 3                 # MC-0105's proxy, kept only where a league season has no stored places
PLACES = HERE / "inputs.json.gz"
MIN_TEAMS = 10           # smaller league tables are left without stakes features
LATE = 8                 # "the last eight rounds": both sides have at most eight matches left
SELECTION_START = "2022-07-01"
LEVEL = 0.95
A18_FINAL = -0.0027992457882088906          # experiments/architectures/results.json, gb
REPRODUCE_WITHIN = 0.0002
NAMES = ["st_left", "st_h_reach_top", "st_a_reach_top", "st_h_safe", "st_a_safe",
         "st_h_settled", "st_a_settled", "st_settled_diff"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def season_lengths(data, regular):
    """{(league, season): matches each team plays}. A season with a later season of the same league
    in the frame is complete and uses its own largest per-team count; the last season of a league
    (possibly still running at the frame's cut) uses the previous season's, else its own."""
    counts = defaultdict(lambda: defaultdict(int))
    for i in np.where(regular)[0]:
        key = (data.league[i], data.season_field[i])
        counts[key][data.home[i]] += 1
        counts[key][data.away[i]] += 1
    by_league = defaultdict(list)
    for league, season in counts:
        by_league[league].append(season)
    lengths = {}
    for league, seasons in by_league.items():
        seasons.sort()
        for k, season in enumerate(seasons):
            own = max(counts[(league, season)].values())
            if k == len(seasons) - 1 and k > 0:
                lengths[(league, season)] = max(own, max(counts[(league, seasons[k - 1])].values()))
            else:
                lengths[(league, season)] = own
    teams = {key: len(c) for key, c in counts.items()}
    return lengths, teams


def places():
    """{(league, season): (top, bottom)} from the stored standings: top = the leading positions with
    a description that does not mention relegation (titles, promotion, play-offs, Europe, a
    championship round); bottom = the trailing positions whose description mentions relegation,
    except a "relegation round" (a split, not a drop). The largest group of each league season."""
    doc = json.loads(gzip.decompress(PLACES.read_bytes()))
    groups = defaultdict(list)
    for league, season, group, rank, desc, size in doc["rows"]:
        groups[(league, season, group)].append((rank or 0, (desc or "").lower()))
    best = {}
    for (league, season, group), rows in groups.items():
        if len(rows) > len(best.get((league, season), [])):
            best[(league, season)] = sorted(rows)
    out = {}
    for key, rows in best.items():
        descs = [d for _, d in rows]
        top = 0
        while top < len(descs) and descs[top] and "relegation" not in descs[top]:
            top += 1
        bottom = 0
        while (bottom < len(descs) and "relegation" in descs[-1 - bottom]
               and "relegation round" not in descs[-1 - bottom]):
            bottom += 1
        out[key] = (top, bottom)
    return out


def stakes(data):
    """The stakes features for every league regular-season match, from the table as it stood
    before kickoff (matches at the same kickoff time do not see each other). NaN elsewhere."""
    n = data.n
    regular = data.is_league & np.array([str(r).startswith("Regular Season") for r in data.round])
    lengths, teams = season_lengths(data, regular)
    out = {name: np.full(n, np.nan) for name in NAMES}
    zones = places()
    used = {"real_top": 0, "proxy_top": 0, "real_bottom": 0, "no_relegation": 0, "proxy_bottom": 0}
    left_h, left_a = np.full(n, np.nan), np.full(n, np.nan)
    points = defaultdict(lambda: defaultdict(float))
    played = defaultdict(lambda: defaultdict(int))
    order = np.where(regular)[0]
    k = 0
    while k < len(order):
        group = [order[k]]
        while k + len(group) < len(order) and data.kickoff[order[k + len(group)]] == data.kickoff[order[k]]:
            group.append(order[k + len(group)])
        for i in group:
            key = (data.league[i], data.season_field[i])
            if teams[key] < MIN_TEAMS:
                continue
            total = lengths[key]
            pts, pl = points[key], played[key]
            for t in (data.home[i], data.away[i]):
                pts.setdefault(t, 0.0)
            table = sorted(pts.items(), key=lambda kv: -kv[1])
            top_k, bottom_k = zones.get((data.league[i], int(data.season_field[i])), (0, 0))
            known = (data.league[i], int(data.season_field[i])) in zones and (top_k or bottom_k)
            no_drop = bool(known and top_k and not bottom_k)   # places stored, none of them relegation
            used["real_top" if top_k else "proxy_top"] += 1
            used["no_relegation" if no_drop else "real_bottom" if bottom_k else "proxy_bottom"] += 1
            top_k = top_k or ZONE
            bottom_k = bottom_k or (0 if no_drop else ZONE)
            if len(table) < top_k + bottom_k + 2:
                continue
            third = table[top_k - 1][1]
            if no_drop:
                bottom_team, bottom, g_bottom = None, -np.inf, 0
            else:
                bottom_team, bottom = table[-bottom_k]
                g_bottom = max(total - pl[bottom_team], 0)
            feats = {}
            for side, t in (("h", data.home[i]), ("a", data.away[i])):
                g = max(total - pl[t], 1)          # matches left, this one included
                reach = (third - pts[t]) / (3 * g)
                safe = (pts[t] - bottom) / (3 * g_bottom) if g_bottom else (np.inf if pts[t] > bottom else 0.0)
                feats[side] = (g, float(np.clip(reach, -2, 2)), float(np.clip(safe, -2, 2)),
                               float(reach > 1 and safe > 1))
            (gh, rh, sh, dh), (ga, ra, sa, da) = feats["h"], feats["a"]
            left_h[i], left_a[i] = gh, ga
            vals = (min(gh, ga) / total, rh, ra, sh, sa, dh, da, dh - da)
            for name, v in zip(NAMES, vals):
                out[name][i] = v
        for i in group:
            key = (data.league[i], data.season_field[i])
            h, a = data.home_goals[i], data.away_goals[i]
            if np.isnan(h) or np.isnan(a):
                continue
            pts = points[key]
            pts[data.home[i]] += 3.0 if h > a else 1.0 if h == a else 0.0
            pts[data.away[i]] += 3.0 if a > h else 1.0 if h == a else 0.0
            played[key][data.home[i]] += 1
            played[key][data.away[i]] += 1
        k += len(group)
    late = (left_h <= LATE) & (left_a <= LATE)
    settled = late & ((out["st_h_settled"] == 1) | (out["st_a_settled"] == 1))
    return out, late, settled, regular, used


def main():
    t0 = time.time()
    chosen = json.loads(arch.CHOSEN.read_text())
    data = frame.Data()
    rep, hx, ax, base = arch.baseline(data)
    report = {"generated_at": None, "code_sha256": digest(__file__),
              "input_sha256": hashlib.sha256((digest(frame.INPUTS) + digest(PLACES)).encode()).hexdigest(),
              "research_frame_sha256": digest(frame.INPUTS), "places_sha256": digest(PLACES),
              "late_season_stakes_sha256": digest(ROOT / "experiments" / "late_season_stakes" / "run.py"),
              "inputs_extracted_at": data.doc["extracted_at"],
              "frame_sha256": digest(frame.__file__), "features_sha256": digest(features.__file__),
              "architectures_sha256": digest(arch.__file__), "gap_ratings_sha256": digest(gapr.__file__),
              "chosen_sha256": digest(arch.CHOSEN), "level": LEVEL,
              "settings": {"zone": ZONE, "min_teams": MIN_TEAMS, "late": LATE}}

    feats = features.build(data, rep, hx, ax)
    st, late, settled, regular, used = stakes(data)
    feats.update(st)
    covered = ~np.isnan(st["st_left"])
    report["coverage"] = {"regular_season_matches": int(regular.sum()), "with_stakes": int(covered.sum()),
                          "last_eight": int(late.sum()), "last_eight_a_side_settled": int(settled.sum()), "zones": used}
    print("coverage", report["coverage"], flush=True)

    lam, mu = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END, verbose=False)
    feats["dc_margin"], feats["dc_total"] = lam - mu - (hx - ax), lam + mu - (hx + ax)
    base_names = chosen["gb"]["features"]
    params, shrink = chosen["gb"]["params"], chosen["gb"]["shrink"]
    usable = data.scored & ~np.isnan(hx)

    def trees(names, blocks, end, train_rows, rows):
        dm, dt = arch.gb_fit_predict(data, feats, names, hx, ax, blocks, end, params, train_rows)
        gh, ga = arch.gb_apply(hx, ax, dm, dt, shrink)
        return gh, ga, gapr.probabilities(gh, ga, rows)

    select = data.development & (data.day >= SELECTION_START)
    dev = {label: trees(names, arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, usable & data.development, select)
           for label, names in (("a18", base_names), ("a18_stakes", base_names + NAMES))}
    d_dev = gapr.diff(data, select, dev["a18"][2], dev["a18_stakes"][2])
    report["development"] = {"n": int(select.sum()), "log_loss": frame.paired_interval(d_dev, data.week[select], LEVEL),
                             "last_eight": gapr.segment(data, select, late, dev["a18"][2], dev["a18_stakes"][2])}
    print("development", report["development"], flush=True)

    rows = data.final
    fin = {label: trees(names, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
           for label, names in (("a18", base_names), ("a18_stakes", base_names + NAMES))}
    p_a18, p_st = fin["a18"][2], fin["a18_stakes"][2]

    reproduced = frame.compare(data, rows, base[rows], p_a18[rows], 0.95)["log_loss"][0]
    valid = abs(reproduced - A18_FINAL) <= REPRODUCE_WITHIN
    report["reproduction"] = {"a18_vs_production": reproduced, "registered": A18_FINAL, "valid": valid}
    print("reproduction", report["reproduction"], flush=True)

    primary = frame.compare(data, rows, p_a18[rows], p_st[rows], LEVEL)
    d_fin = gapr.diff(data, rows, p_a18, p_st)
    primary["goal_markets"] = gapr.goal_markets(data, rows, fin["a18"][:2], fin["a18_stakes"][:2])
    report["final"] = primary
    report["segments"] = {
        "last_eight_rounds": gapr.segment(data, rows, late, p_a18, p_st),
        "last_eight_a_side_settled": gapr.segment(data, rows, settled, p_a18, p_st),
        "league_regular_season_other": gapr.segment(data, rows, regular & ~late, p_a18, p_st),
        "everything_else": gapr.segment(data, rows, ~regular, p_a18, p_st),
    }
    mean, lo, hi = frame.paired_interval(d_fin, data.week[rows], LEVEL)
    late_mean = report["segments"]["last_eight_rounds"].get("log_loss", [np.nan])[0]
    checks = {"baseline_reproduces_a18": bool(valid),
              "final_95_interval_below_zero": bool(hi < 0),
              "development_better": bool(report["development"]["log_loss"][0] < 0),
              "last_eight_rounds_better": bool(late_mean < 0)}
    report["checks"] = checks

    baseline_ll = float(frame.log_loss(p_a18[rows], data.result[rows]).mean())
    after_ll = baseline_ll + float(d_fin.mean())
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": "A18 + late-season stakes from each league's real places against A18, final 2024-07-01 to 2026-10-11, "
                 "identical matches finished in 90 minutes; trees as A18",
        "n": int(rows.sum()), "baseline": baseline_ll, "after": after_ll, "delta": after_ll - baseline_ll,
        "interval": [lo, hi], "passes": all(checks.values())}
    report["seconds"] = time.time() - t0
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, indent=1, default=float) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
