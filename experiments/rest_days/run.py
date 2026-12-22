"""Rest days as a feature in A18's trees (DESIGN.md, I-009, MC-0097): A18 replayed against A18 with
three rest features added, on identical matches, scored once on the final period.

    python experiments/rest_days/run.py

Offline: reads experiments/research_frame/inputs.json.gz only, writes results.json beside it.
Needs numpy, scipy, scikit-learn.
"""
import hashlib
import importlib.util
import json
import sys
from collections import Counter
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
CAP, BREAK, SHORT = 14.0, 60.0, 4.0
REST = ["rest_home", "rest_away", "rest_diff"]
LEVEL = 0.95


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rest(data):
    """Days since each side's previous finished fixture in the extract, capped; NaN when none
    within BREAK days. The extract's fixtures are in kickoff order."""
    hours = np.array([datetime.fromisoformat(k).timestamp() / 3600 for k in data.kickoff])
    last = {}
    rh, ra = np.full(data.n, np.nan), np.full(data.n, np.nan)
    for k in range(data.n):
        for team, out in ((data.home[k], rh), (data.away[k], ra)):
            if team in last:
                days = (hours[k] - last[team]) / 24
                if days <= BREAK:
                    out[k] = min(days, CAP)
        last[data.home[k]] = last[data.away[k]] = hours[k]
    return rh, ra


def probabilities(data, arch, feats, names, chosen, hx, ax, ok):
    out = {}
    for name, (bl, stop, usable) in {"development": (arch.GB_BLOCKS_DEV, frame.DEVELOPMENT_END, data.scored & ok & data.development),
                                     "final": (arch.GB_BLOCKS_FINAL, frame.FINAL_END, data.scored & ok)}.items():
        dm, dt = arch.gb_fit_predict(data, feats, names, hx, ax, bl, stop, chosen["gb"]["params"], usable)
        gh, ga = arch.gb_apply(hx, ax, dm, dt, chosen["gb"]["shrink"])
        p = np.full((data.n, 3), np.nan)
        p[ok] = frame.outcome_probabilities(gh[ok], ga[ok])
        out[name] = p
    return out


def main():
    arch = load("architectures", ARCH / "run.py")
    shots = load("shots_proxy", SHOTS / "run.py")
    chosen = json.loads((ARCH / "chosen.json").read_text())
    assert json.loads((RATING / "chosen.json").read_text())["chosen"]["combined"]["change"] == MOVEMENT
    beta = np.array(json.loads((SHOTS / "chosen.json").read_text())["beta"])
    data = frame.Data()

    rep = shots.replay(data, beta, SHOTS_SETTING, MOVEMENT)
    hx, ax = frame.reprojected(data, rep)
    ok = ~np.isnan(hx)
    lam, mu = arch.DC(data, **chosen["dc"]["setting"]).run(frame.BURN_IN_END, frame.FINAL_END, verbose=False)
    feats = features.build(data, rep, hx, ax)
    feats["dc_margin"], feats["dc_total"] = lam - mu - (hx - ax), lam + mu - (hx + ax)
    rh, ra = rest(data)
    feats["rest_home"], feats["rest_away"], feats["rest_diff"] = rh, ra, rh - ra

    names = list(chosen["gb"]["features"])
    base = probabilities(data, arch, feats, names, chosen, hx, ax, ok)
    cand = probabilities(data, arch, feats, names + REST, chosen, hx, ax, ok)

    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "code_sha256": digest(__file__),
              "input_sha256": digest(frame.INPUTS), "inputs_extracted_at": data.doc["extracted_at"],
              "frame_sha256": digest(frame.__file__), "features_sha256": digest(features.__file__),
              "architectures_sha256": digest(ARCH / "run.py"), "chosen_sha256": digest(ARCH / "chosen.json"),
              "level": LEVEL, "rest": {"cap": CAP, "break": BREAK, "filled_home": float(np.mean(~np.isnan(rh))),
                                        "filled_away": float(np.mean(~np.isnan(ra))),
                                        "days_histogram": dict(sorted(Counter(np.floor(rh[~np.isnan(rh)]).astype(int).tolist()).items()))},
              "populations": {}}

    dev = data.development & (data.day >= arch.GB_BLOCKS_DEV[0]) & ok & ~np.isnan(base["development"][:, 0])
    report["development"] = frame.compare(data, dev, base["development"][dev], cand["development"][dev], LEVEL)

    pb, pc = base["final"], cand["final"]
    period = (data.day >= frame.DEVELOPMENT_END) & (data.day < frame.FINAL_END) & ok & ~np.isnan(pb[:, 0])
    short = ((rh <= SHORT) | (ra <= SHORT))
    populations = {
        "finished_in_90_minutes": period & data.scored,
        "every_90_minute_score": period & np.isin(data.status, STATUSES) & ~np.isnan(data.ft_home) & ~np.isnan(data.ft_away),
        "either_side_four_days_or_fewer": period & data.scored & short,
    }
    for name, rows in populations.items():
        report["populations"][name] = frame.compare(data, rows, pb[rows], pc[rows], LEVEL)
    c = report["populations"]["finished_in_90_minutes"]
    rows = populations["finished_in_90_minutes"]
    b, a = c["baseline"]["log_loss"], c["candidate"]["log_loss"]
    _, lo, hi = c["log_loss"]
    report["summary"] = {
        "metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
        "label": "A18 with three rest-day features in its trees against A18, final 2024-07-01 to 2026-10-11, "
                 "matches finished in 90 minutes, same rows",
        "n": int(rows.sum()), "baseline": b, "after": a, "delta": a - b, "interval": [lo, hi],
        "period": [frame.DEVELOPMENT_END, "2026-10-11"],
        "passes": bool(hi < 0 and lo < 0),
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["summary"], indent=1))


if __name__ == "__main__":
    main()
