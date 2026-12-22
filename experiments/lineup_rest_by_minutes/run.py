"""Rotation by recent minutes for clubs with nothing to play for (DESIGN.md, I-017, MC-0110): the
evaluator, written before any result was read.

1. Reads, read-only, MC-0106's extract (experiments/lineup_dead_rubbers/run.py, imported unchanged)
   and saves it to inputs.json.gz here (gitignored).
2. Builds MC-0106's settled flags and production's start-model replay. On late matches of a
   settled team, each arm lowers the start logits of players with many minutes in the previous 21
   days.
3. Chooses the arm on 2022-07 to 2024-06, reads 2024-07 onwards once, writes results.json with the
   summary experiments/research_record.py records.

    python experiments/lineup_rest_by_minutes/run.py
"""
import bisect
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from thecornerfc.pipeline import db  # noqa: E402

BASE_PATH = ROOT / "experiments" / "lineup_dead_rubbers" / "run.py"
UTC = timezone.utc
WINDOW = timedelta(days=21)
CAP, HEAVY = 4.0, 3.0
ARMS = [("linear", b) for b in (-0.1, -0.25, -0.5, -1.0)] + [("heavy", c) for c in (-0.5, -1.0, -2.0)]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load("lineup_dead_rubbers_run", BASE_PATH)


def load_index(data):
    """{player: (sorted kickoffs, prefix sums of minutes)} over every appearance in the extract."""
    kick = {f: datetime.fromisoformat(k) for f, k, *_ in data["fixtures"]}
    per = defaultdict(list)
    for f, _t, p, m, _s, _pos in data["apps"]:
        if m:
            per[p].append((kick[f], m))
    index = {}
    for p, xs in per.items():
        xs.sort()
        ks = [k for k, _ in xs]
        sums = [0]
        for _, m in xs:
            sums.append(sums[-1] + m)
        index[p] = (ks, sums)
    return index


def load(index, p, k):
    """Minutes in matches that kicked off in the 21 days before k, divided by 90."""
    if p not in index:
        return 0.0
    ks, sums = index[p]
    lo, hi = bisect.bisect_left(ks, k - WINDOW), bisect.bisect_left(ks, k)
    return (sums[hi] - sums[lo]) / 90


def shift(L, arm):
    kind, v = arm
    return v * min(L, CAP) if kind == "linear" else (v if L >= HEAVY else 0.0)


def pick(rows, loads, arm):
    z = [r[2] + (shift(loads[r[0]], arm) if arm else 0.0) for r in rows]
    order = sorted(range(len(rows)), key=lambda i: -z[i])
    eleven = [rows[i] for i in order if rows[i][1] == "G"][:1] + [rows[i] for i in order if rows[i][1] != "G"][:10]
    return frozenset(r[0] for r in eleven)


def score(matches, loads, arm):
    """{(fixture, team): (kickoff, correct starters, eleven)} on target rows; arm None is production."""
    out = {}
    for f, t, k, kind, rows, starters in matches:
        if kind == "target" and rows:
            eleven = pick(rows, loads[(f, t)], arm)
            out[(f, t)] = (k, sum(p in starters for p in eleven), eleven)
    return out


def mean(scores, keys):
    return float(np.mean([scores[x][1] for x in keys])) if keys else None


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute("set local statement_timeout = '300s'")
        data = base.extract(conn)
    encoded = json.dumps(data, separators=(",", ":")).encode()
    with gzip.open(HERE / "inputs.json.gz", "wb") as fh:
        fh.write(encoded)
    flags, counts = base.stake_flags(data)
    matches = base.build(data, flags)
    index = load_index(data)
    del data["apps"]
    loads = {(f, t): {r[0]: load(index, r[0], k) for r in rows}
             for f, t, k, kind, rows, _ in matches if kind == "target" and rows}
    prod = score(matches, loads, None)
    arms = {arm: score(matches, loads, arm) for arm in ARMS}

    def keys(period):
        return sorted(x for x in prod if period[0] <= prod[x][0] < period[1])
    val, test = keys(base.VALIDATION), keys(base.TEST)
    validation = {"production": mean(prod, val), **{f"{a[0]} {a[1]:+g}": mean(s, val) for a, s in arms.items()}}
    chosen = ARMS[0]
    for arm in ARMS[1:]:
        if mean(arms[arm], val) > mean(arms[chosen], val) + base.TIE:
            chosen = arm
    new = arms[chosen]
    paired = base.bootstrap([(prod[x][0], new[x][1] - prod[x][1]) for x in test])
    all_test = [(k, (new[(f, t)][1] - prod[(f, t)][1]) if (f, t) in new else 0)
                for f, t, k, kind, _, _ in matches if base.TEST[0] <= k < base.TEST[1] and kind != "league"]
    all_paired = base.bootstrap(all_test)
    baseline, after = mean(prod, test) / 11, mean(new, test) / 11
    lo, hi = paired["ci95"][0] / 11, paired["ci95"][1] / 11

    def mean_load(which):
        xs = []
        for f, t, k, kind, rows, starters in matches:
            if (f, t) in prod and base.TEST[0] <= k < base.TEST[1]:
                group = starters if which == "real" else prod[(f, t)][2]
                xs += [loads[(f, t)].get(p, 0.0) for p in group if p in loads[(f, t)]]
        return float(np.mean(xs)) if xs else None
    summary = {
        "metric": "accuracy", "evaluation": "backtest", "unseen": "yes",
        "label": f"Share of the predicted XI who started, settled teams in the last eight league rounds "
                 f"(top/bottom three as the zones), {base.TEST[0]:%Y-%m-%d} to {base.TEST[1]:%Y-%m-%d}: start logits "
                 f"lowered by minutes in the previous 21 days ({chosen[0]} {chosen[1]:+g}, chosen on 2022-07 to "
                 f"2024-06) against production, identical team-matches",
        "n": len(test), "baseline": baseline, "after": after, "delta": after - baseline,
        "interval": [lo, hi], "passes": bool(paired["difference"] >= base.MIN_GAIN and paired["ci95"][0] > 0),
    }
    results = {
        "generated_at": datetime.now(UTC).isoformat(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "base_sha256": hashlib.sha256(BASE_PATH.read_bytes()).hexdigest(),
        "input_sha256": hashlib.sha256(encoded).hexdigest(),
        "environment": data["environment"], "extracted_at": data["extracted_at"],
        "stakes": counts,
        "rows": {"validation_target": len(val), "test_target": len(test),
                 "test_all_league_team_matches": len(all_test)},
        "validation": validation, "chosen": list(chosen),
        "test": {
            "correct_starters": {"production": mean(prod, test), "chosen": mean(new, test)},
            "paired": paired,
            "all_league_team_matches": {"difference": all_paired["difference"] / 11,
                                        "ci95": [c / 11 for c in all_paired["ci95"]], "n": all_paired["n"]},
            "mean_load_90s": {"real_starters": mean_load("real"), "predicted_starters": mean_load("predicted")},
            "changed_elevens": sum(prod[x][2] != new[x][2] for x in test),
        },
        "summary": summary,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
