"""Pi-ratings as an extra feature for A18's trees (DESIGN.md, MC-0098).

Builds Constantinou and Fenton's pi-ratings in kickoff order, chooses λ and γ by how well the
ratings predict goal difference on 2021/22 (before any tree is fitted), then refits A18's trees
walk-forward twice on identical matches: with A18's 44 features (the baseline) and with three
pi-rating features added (the candidate). Scored on the development selection window and once on
the final period. Writes results.json with the register's summary.

Offline: reads experiments/research_frame/inputs.json.gz only, and A18's recipe and measures from
experiments/architectures and experiments/gap_ratings (imported, not changed).

    python experiments/pi_ratings/run.py
"""
import hashlib
import importlib.util
import itertools
import json
import math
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
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


arch = _load("architectures_run", ROOT / "experiments" / "architectures" / "run.py")
gapr = _load("gap_ratings_run", ROOT / "experiments" / "gap_ratings" / "run.py")

HERE = Path(__file__).parent
OUT = HERE / "results.json"

C = 3.0
LAMBDAS = (0.02, 0.035, 0.05, 0.07, 0.1)
GAMMAS = (0.3, 0.5, 0.7, 0.9)
TUNE = ("2021-07-01", "2022-07-01")
MIN_UPDATES = 3
SELECTION_START = "2022-07-01"
LEVEL = 0.99
A18_FINAL = -0.0027992457882088906          # experiments/architectures/results.json, gb
REPRODUCE_WITHIN = 0.0002


def expected(r):
    return math.copysign(10 ** (abs(r) / C) - 1, r)


def pi(data, lam, gamma):
    """(home side's home rating, away side's away rating, predicted goal difference) before every
    match, NaN until both sides have MIN_UPDATES updates. data's fixtures are in kickoff order."""
    n = data.n
    rh, ra, gd = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
    H, A = defaultdict(float), defaultdict(float)
    updates = defaultdict(int)
    for k in range(n):
        i, j = data.home[k], data.away[k]
        pred = expected(H[i]) - expected(A[j])
        if updates[i] >= MIN_UPDATES and updates[j] >= MIN_UPDATES:
            rh[k], ra[k], gd[k] = H[i], A[j], pred
        if np.isnan(data.ft_home[k]) or np.isnan(data.ft_away[k]):
            continue
        d = data.ft_home[k] - data.ft_away[k]
        psi = C * math.log10(1 + abs(d - pred))
        psi_i = psi if d > pred else -psi
        H[i] += lam * psi_i
        A[i] += gamma * lam * psi_i
        A[j] -= lam * psi_i
        H[j] -= gamma * lam * psi_i
        updates[i] += 1
        updates[j] += 1
    return rh, ra, gd


def tune(data):
    """λ, γ: the lowest squared error of the predicted goal difference on TUNE."""
    d = data.ft_home - data.ft_away
    window = (data.day >= TUNE[0]) & (data.day < TUNE[1]) & ~np.isnan(d)
    grid = []
    for lam, gamma in itertools.product(LAMBDAS, GAMMAS):
        _, _, gd = pi(data, lam, gamma)
        rows = window & ~np.isnan(gd)
        grid.append({"lambda": lam, "gamma": gamma, "mse": float(((gd - d)[rows] ** 2).mean()), "n": int(rows.sum())})
    best = min(grid, key=lambda g: (round(g["mse"], 12), g["lambda"], g["gamma"]))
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
    best, grid = tune(data)
    report["pi"] = {"chosen": best, "grid": grid}
    print("pi", best, flush=True)
    feats["pi_h"], feats["pi_a"], feats["pi_gd"] = pi(data, best["lambda"], best["gamma"])
    pi_names = ["pi_h", "pi_a", "pi_gd"]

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
           for label, names in (("a18", base_names), ("a18_pi", base_names + pi_names))}
    d_dev = gapr.diff(data, select, dev["a18"][2], dev["a18_pi"][2])
    report["development"] = {"n": int(select.sum()), "log_loss": frame.paired_interval(d_dev, data.week[select], 0.95)}
    print("development", report["development"], flush=True)

    rows = data.final
    fin = {label: trees(names, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
           for label, names in (("a18", base_names), ("a18_pi", base_names + pi_names))}
    p_a18, p_pi = fin["a18"][2], fin["a18_pi"][2]

    reproduced = frame.compare(data, rows, base[rows], p_a18[rows], 0.95)["log_loss"][0]
    valid = abs(reproduced - A18_FINAL) <= REPRODUCE_WITHIN
    report["reproduction"] = {"a18_vs_production": reproduced, "registered": A18_FINAL, "valid": valid}
    print("reproduction", report["reproduction"], flush=True)

    primary = frame.compare(data, rows, p_a18[rows], p_pi[rows], LEVEL)
    d_fin = gapr.diff(data, rows, p_a18, p_pi)
    primary["log_loss_95"] = frame.paired_interval(d_fin, data.week[rows], 0.95)
    goals = gapr.goal_markets(data, rows, fin["a18"][:2], fin["a18_pi"][:2])
    primary["goal_markets"] = goals
    report["final"] = primary
    verdict = gapr.verdict(primary, report["development"]["log_loss"][0], goals)
    if not valid:
        verdict["label"] = "invalid: the baseline did not reproduce A18"
    report["verdict"] = verdict
    report["vs_production"] = {
        "a18": frame.compare(data, rows, base[rows], p_a18[rows], 0.95),
        "a18_pi": frame.compare(data, rows, base[rows], p_pi[rows], 0.95)}

    baseline_ll = float(frame.log_loss(p_a18[rows], data.result[rows]).mean())
    after_ll = baseline_ll + float(d_fin.mean())
    mean, lo, hi = primary["log_loss_95"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": "A18 + pi-ratings against A18, final 2024-07-01 to 2026-10-11, identical matches; "
                 "ratings tuned on 2021/22 goal difference, trees as A18; verdict: " + verdict["label"],
        "n": int(rows.sum()), "baseline": baseline_ll, "after": after_ll, "delta": after_ll - baseline_ll,
        "interval": [lo, hi], "passes": bool(valid and verdict["label"] == "passes the screen")}
    report["seconds"] = time.time() - t0
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
