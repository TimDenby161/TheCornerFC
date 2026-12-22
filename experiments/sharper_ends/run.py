"""Sharper chances at the ends (DESIGN.md, I-004, MC-0099): A18's result chances raised to a power
chosen on development, against A18 on the final period.

    python experiments/sharper_ends/run.py

Offline: reads experiments/research_frame/inputs.json.gz only, writes results.json beside it.
"""
import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
EXPERIMENTS = HERE.parent
sys.path.insert(0, str(EXPERIMENTS / "research_frame"))
import frame  # noqa: E402
import features  # noqa: E402

OUT = HERE / "results.json"
ARCH, SHOTS, RATING = EXPERIMENTS / "architectures", EXPERIMENTS / "shots_proxy", EXPERIMENTS / "rating_dynamics"
SHOTS_SETTING = {"goals_weight": 0.5, "k": 10.0}
MOVEMENT = {"pull": 0.5, "boost": 0.5, "tau": 40.0}
STATUSES = ("FT", "AET", "PEN")
GRID = np.round(np.arange(0.80, 1.30 + 1e-9, 0.005), 3)
DEV_START = "2022-07-01"  # the first development block (GB_BLOCKS_DEV)
LEVEL = 0.95


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sharpen(p, a):
    q = np.power(np.clip(p, 1e-12, 1.0), a)
    return q / q.sum(axis=1, keepdims=True)


def a18(data, arch, shots, chosen, beta):
    """A18's walk-forward chances over the blocks (a18_on_release's recipe)."""
    rep = shots.replay(data, beta, SHOTS_SETTING, MOVEMENT)
    hx, ax = frame.reprojected(data, rep)
    ok = ~np.isnan(hx)
    lam, mu = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END, verbose=False)
    feats = features.build(data, rep, hx, ax)
    feats["dc_margin"], feats["dc_total"] = lam - mu - (hx - ax), lam + mu - (hx + ax)
    out = {}
    for name, (bl, stop, usable) in {"development": (arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, data.scored & ok & data.development),
                                     "final": (arch.GB_BLOCKS_FINAL, frame.FINAL_END, data.scored & ok)}.items():
        dm, dt = arch.gb_fit_predict(data, feats, chosen["gb"]["features"], hx, ax, bl, stop, chosen["gb"]["params"], usable)
        gh, ga = arch.gb_apply(hx, ax, dm, dt, chosen["gb"]["shrink"])
        p = np.full((data.n, 3), np.nan)
        p[ok] = frame.outcome_probabilities(gh[ok], ga[ok])
        out[name] = p
    return out, ok


def main():
    arch = load("architectures", ARCH / "run.py")
    shots = load("shots_proxy", SHOTS / "run.py")
    chosen = json.loads((ARCH / "chosen.json").read_text())
    assert json.loads((RATING / "chosen.json").read_text())["chosen"]["combined"]["change"] == MOVEMENT
    beta = np.array(json.loads((SHOTS / "chosen.json").read_text())["beta"])
    data = frame.Data()

    probs, ok = a18(data, arch, shots, chosen, beta)

    # choose a on development only
    dev = data.development & (data.day >= DEV_START) & ok & ~np.isnan(probs["development"][:, 0])
    pd, rd = probs["development"][dev], data.result[dev]
    trail = [(float(a), float(frame.log_loss(sharpen(pd, a), rd).mean())) for a in GRID]
    power = min(trail, key=lambda t: t[1])[0]
    print(f"development: {int(dev.sum())} matches, a = {power} (log loss {dict(trail)[1.0]:.5f} -> {min(t[1] for t in trail):.5f})", flush=True)

    # score once on the final period
    pf = probs["final"]
    period = (data.day >= frame.DEVELOPMENT_END) & (data.day < frame.FINAL_END) & ok & ~np.isnan(pf[:, 0])
    populations = {
        "finished_in_90_minutes": period & data.scored,
        "every_90_minute_score": period & np.isin(data.status, STATUSES) & ~np.isnan(data.ft_home) & ~np.isnan(data.ft_away),
    }
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "code_sha256": digest(__file__),
              "input_sha256": digest(frame.INPUTS), "inputs_extracted_at": data.doc["extracted_at"],
              "frame_sha256": digest(frame.__file__), "features_sha256": digest(features.__file__),
              "architectures_sha256": digest(ARCH / "run.py"), "chosen_sha256": digest(ARCH / "chosen.json"),
              "power": power, "development": {"n": int(dev.sum()), "grid": trail}, "level": LEVEL, "populations": {}}
    for name, rows in populations.items():
        base = pf[rows]
        c = frame.compare(data, rows, base, sharpen(base, power), LEVEL)
        report["populations"][name] = c
    c = report["populations"]["finished_in_90_minutes"]
    rows = populations["finished_in_90_minutes"]
    b, a = c["baseline"]["log_loss"], c["candidate"]["log_loss"]
    delta, lo, hi = c["log_loss"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": f"A18's result chances raised to the power {power} (chosen on 2022-07 to 2024-06) against A18, "
                 f"final 2024-07-01 to 2026-10-11, matches finished in 90 minutes, same rows",
        "n": int(rows.sum()), "baseline": b, "after": a, "delta": a - b, "interval": [lo, hi],
        "period": [frame.DEVELOPMENT_END, "2026-10-11"],
        "passes": bool(hi < 0 and lo < 0),
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
