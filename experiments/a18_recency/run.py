"""A18's trees refitted with recent matches weighted more (DESIGN.md, I-020, MC-0104).

Refits A18's trees walk-forward with each training match weighted by 0.5 ** (age / H), for three
half-lives H, chooses H on the development blocks only, then scores the chosen arm once against A18
on the final period, on identical matches. Writes results.json with the register's summary.

Offline: reads experiments/research_frame/inputs.json.gz only, and A18's recipe and measures from
experiments/architectures and experiments/gap_ratings (imported, not changed).

    python experiments/a18_recency/run.py
"""
import hashlib
import importlib.util
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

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

HALF_LIVES = (365, 730, 1460)
SELECTION_START = "2022-07-01"
LEVEL = 0.99
A18_FINAL = -0.0027992457882088906          # experiments/architectures/results.json, gb
REPRODUCE_WITHIN = 0.0002


def fit_predict(data, feats, names, base_hx, base_ax, blocks, end, params, usable, half_life):
    """arch.gb_fit_predict with a sample weight 0.5 ** (age / half_life) on each training match,
    age in days to the start of the block; half_life None is A18 unchanged (no weights)."""
    X = arch.gb_matrix(feats, names)
    margin_res = (data.ft_home - data.ft_away) - (base_hx - base_ax)
    total_res = (data.ft_home + data.ft_away) - (base_hx + base_ax)
    d_margin, d_total = np.zeros(data.n), np.zeros(data.n)
    edges = list(blocks) + [end]
    for start, stop in zip(edges, edges[1:]):
        train = usable & (data.day < start)
        test = (data.day >= start) & (data.day < stop) & ~np.isnan(base_hx)
        live = ~np.all(np.isnan(X[train]), axis=0)
        weight = None
        if half_life is not None:
            age = date.fromisoformat(start).toordinal() - data.ordinal[train]
            weight = 0.5 ** (age / half_life)
        for target, out in ((margin_res, d_margin), (total_res, d_total)):
            model = HistGradientBoostingRegressor(
                learning_rate=0.03, min_samples_leaf=200, l2_regularization=1.0, random_state=frame.SEED, **params)
            model.fit(X[train][:, live], target[train], sample_weight=weight)
            out[test] = model.predict(X[test][:, live])
    return d_margin, d_total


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
              "chosen_sha256": digest(arch.CHOSEN), "level": LEVEL, "half_lives": list(HALF_LIVES)}

    feats = features.build(data, rep, hx, ax)
    lam, mu = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END)
    feats["dc_margin"], feats["dc_total"] = lam - mu - (hx - ax), lam + mu - (hx + ax)
    names = chosen["gb"]["features"]
    params, shrink = chosen["gb"]["params"], chosen["gb"]["shrink"]
    usable = data.scored & ~np.isnan(hx)

    def trees(half_life, blocks, end, train_rows, rows):
        dm, dt = fit_predict(data, feats, names, hx, ax, blocks, end, params, train_rows, half_life)
        gh, ga = arch.gb_apply(hx, ax, dm, dt, shrink)
        return gh, ga, gapr.probabilities(gh, ga, rows)

    # development: every arm against A18; the arm with the lowest mean is chosen here, before the final
    select = data.development & (data.day >= SELECTION_START)
    a18_dev = trees(None, arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, usable & data.development, select)
    arms = {}
    for h in HALF_LIVES:
        dev = trees(h, arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, usable & data.development, select)
        d = gapr.diff(data, select, a18_dev[2], dev[2])
        arms[h] = {"n": int(select.sum()), "log_loss": frame.paired_interval(d, data.week[select], 0.95)}
        print("development", h, arms[h], flush=True)
    pick = min(HALF_LIVES, key=lambda h: (arms[h]["log_loss"][0], h))
    report["development"] = {"arms": {str(h): v for h, v in arms.items()}, "chosen_half_life": pick,
                             "log_loss": arms[pick]["log_loss"]}

    # final, scored once: the chosen arm against A18 on identical matches
    rows = data.final
    a18 = trees(None, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
    cand = trees(pick, arch.GB_BLOCKS_FINAL, frame.FINAL_END, usable, rows)
    p_a18, p_c = a18[2], cand[2]

    reproduced = frame.compare(data, rows, base[rows], p_a18[rows], 0.95)["log_loss"][0]
    valid = abs(reproduced - A18_FINAL) <= REPRODUCE_WITHIN
    report["reproduction"] = {"a18_vs_production": reproduced, "registered": A18_FINAL, "valid": valid}
    print("reproduction", report["reproduction"], flush=True)

    primary = frame.compare(data, rows, p_a18[rows], p_c[rows], LEVEL)
    d_fin = gapr.diff(data, rows, p_a18, p_c)
    primary["log_loss_95"] = frame.paired_interval(d_fin, data.week[rows], 0.95)
    goals = gapr.goal_markets(data, rows, a18[:2], cand[:2])
    primary["goal_markets"] = goals
    report["final"] = primary
    verdict = gapr.verdict(primary, report["development"]["log_loss"][0], goals)
    if not valid:
        verdict["label"] = "invalid: the baseline did not reproduce A18"
    report["verdict"] = verdict

    baseline_ll = float(frame.log_loss(p_a18[rows], data.result[rows]).mean())
    after_ll = baseline_ll + float(d_fin.mean())
    mean, lo, hi = primary["log_loss_95"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": f"A18 refitted with training matches weighted by age (half-life {pick} days, chosen on "
                 "development) against A18, final 2024-07-01 to 2026-10-11, identical matches; verdict: "
                 + verdict["label"],
        "n": int(rows.sum()), "baseline": baseline_ll, "after": after_ll, "delta": after_ll - baseline_ll,
        "interval": [lo, hi], "passes": bool(valid and verdict["label"] == "passes the screen")}
    report["seconds"] = time.time() - t0
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
