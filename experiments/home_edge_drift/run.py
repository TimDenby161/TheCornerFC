"""Home advantage that drifts over time, as a feature in A18's trees (DESIGN.md, MC-0109).

Builds a running home edge per competition (the base model's margin error, and the raw home goal
difference, exponentially weighted by days and shrunk towards every competition's figure), chooses
the half-life on 2021/22 before any tree is fitted, then refits A18's trees walk-forward twice on
identical matches: with A18's 44 features (the baseline) and with the two home-edge features added
(the candidate). Scored on the development selection window and once on the final period. Writes
results.json with the register's summary.

Offline: reads experiments/research_frame/inputs.json.gz only, and A18's recipe and measures from
experiments/architectures and experiments/gap_ratings (imported, not changed).

    python experiments/home_edge_drift/run.py
"""
import hashlib
import importlib.util
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "research_frame"))
import features  # noqa: E402
import frame  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


arch = _load("architectures_run", ROOT / "experiments" / "architectures" / "run.py")
gapr = _load("gap_ratings_run", ROOT / "experiments" / "gap_ratings" / "run.py")

HERE = Path(__file__).parent
OUT = HERE / "results.json"

HALF_LIVES = (60, 120, 240, 480, 960)
SHRINK = 100.0
TUNE = ("2021-07-01", "2022-07-01")
SELECTION_START = "2022-07-01"
LEVEL = 0.99
A18_FINAL = -0.0027992457882088906          # experiments/architectures/results.json, gb
REPRODUCE_WITHIN = 0.0002
EDGE = ["comp_home_res", "comp_home_gd"]


def edge(data, margin, half_life):
    """(competition's running home residual, its running home goal difference) before every
    match: exponentially weighted by days with this half-life, each shrunk towards the same figure
    over every competition with SHRINK matches' weight. NaN before any match is scored.
    data's fixtures are in kickoff order; a match updates the figures only after it is read."""
    n = data.n
    gd = data.ft_home - data.ft_away
    res = gd - margin
    out_res, out_gd = np.full(n, np.nan), np.full(n, np.nan)
    comp = {}                                   # league -> [weight, sum_res, sum_gd, last_day]
    glob = [0.0, 0.0, 0.0, None]
    decay = lambda last, now: 0.5 ** ((now - last) / half_life) if last is not None else 1.0
    for k in range(n):
        now = data.ordinal[k]
        c = comp.setdefault(data.league[k], [0.0, 0.0, 0.0, None])
        for s in (c, glob):
            f = decay(s[3], now)
            s[0] *= f; s[1] *= f; s[2] *= f; s[3] = now
        if glob[0] > 0:
            gr, gg = glob[1] / glob[0], glob[2] / glob[0]
            out_res[k] = (c[1] + SHRINK * gr) / (c[0] + SHRINK)
            out_gd[k] = (c[2] + SHRINK * gg) / (c[0] + SHRINK)
        if np.isnan(res[k]):
            continue
        for s in (c, glob):
            s[0] += 1.0; s[1] += res[k]; s[2] += gd[k]
    return out_res, out_gd


def tune(data, margin):
    """h: the lowest squared error of comp_home_res against each match's margin error on TUNE."""
    r = (data.ft_home - data.ft_away) - margin
    window = (data.day >= TUNE[0]) & (data.day < TUNE[1]) & ~np.isnan(r)
    grid = []
    for h in HALF_LIVES:
        f, _ = edge(data, margin, h)
        rows = window & ~np.isnan(f)
        grid.append({"half_life": h, "mse": float(((r - f)[rows] ** 2).mean()), "n": int(rows.sum())})
    best = min(grid, key=lambda g: (round(g["mse"], 12), g["half_life"]))
    return best, grid


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    t0 = time.time()
    chosen = json.loads(arch.CHOSEN.read_text())
    data = frame.Data()
    rep, hx, ax, base = arch.baseline(data)
    report = {"generated_at": None, "code_sha256": digest(__file__), "input_sha256": digest(frame.INPUTS),
              "frame_sha256": digest(frame.__file__), "features_sha256": digest(features.__file__),
              "architectures_sha256": digest(arch.__file__), "gap_ratings_sha256": digest(gapr.__file__),
              "chosen_sha256": digest(arch.CHOSEN), "level": LEVEL}

    feats = features.build(data, rep, hx, ax)
    margin = hx - ax
    best, grid = tune(data, margin)
    report["edge"] = {"chosen": best, "grid": grid, "shrink": SHRINK}
    print("edge", best, flush=True)
    feats["comp_home_res"], feats["comp_home_gd"] = edge(data, margin, best["half_life"])
    report["edge"]["filled"] = float(np.mean(~np.isnan(feats["comp_home_res"])))
    pi_names = EDGE

    lam, mu = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END)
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
           for label, names in (("a18", base_names), ("a18_edge", base_names + pi_names))}
    d_dev = gapr.diff(data, select, dev["a18"][2], dev["a18_edge"][2])
    report["development"] = {"n": int(select.sum()), "log_loss": frame.paired_interval(d_dev, data.week[select], 0.95)}
    print("development", report["development"], flush=True)

    rows = data.final
    fin = {label: trees(names, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
           for label, names in (("a18", base_names), ("a18_edge", base_names + pi_names))}
    p_a18, p_pi = fin["a18"][2], fin["a18_edge"][2]

    reproduced = frame.compare(data, rows, base[rows], p_a18[rows], 0.95)["log_loss"][0]
    valid = abs(reproduced - A18_FINAL) <= REPRODUCE_WITHIN
    report["reproduction"] = {"a18_vs_production": reproduced, "registered": A18_FINAL, "valid": valid}
    print("reproduction", report["reproduction"], flush=True)

    primary = frame.compare(data, rows, p_a18[rows], p_pi[rows], LEVEL)
    d_fin = gapr.diff(data, rows, p_a18, p_pi)
    primary["log_loss_95"] = frame.paired_interval(d_fin, data.week[rows], 0.95)
    goals = gapr.goal_markets(data, rows, fin["a18"][:2], fin["a18_edge"][:2])
    primary["goal_markets"] = goals
    report["final"] = primary
    verdict = gapr.verdict(primary, report["development"]["log_loss"][0], goals)
    if not valid:
        verdict["label"] = "invalid: the baseline did not reproduce A18"
    report["verdict"] = verdict
    report["vs_production"] = {
        "a18": frame.compare(data, rows, base[rows], p_a18[rows], 0.95),
        "a18_edge": frame.compare(data, rows, base[rows], p_pi[rows], 0.95)}

    baseline_ll = float(frame.log_loss(p_a18[rows], data.result[rows]).mean())
    after_ll = baseline_ll + float(d_fin.mean())
    mean, lo, hi = primary["log_loss_95"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": "A18 + a running home edge per competition against A18, final 2024-07-01 to 2026-10-11, "
                 "identical matches; half-life chosen on 2021/22, trees as A18; verdict: " + verdict["label"],
        "n": int(rows.sum()), "baseline": baseline_ll, "after": after_ll, "delta": after_ll - baseline_ll,
        "interval": [lo, hi], "passes": bool(valid and verdict["label"] == "passes the screen")}
    report["seconds"] = time.time() - t0
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
