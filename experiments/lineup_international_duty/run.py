"""Players back from international duty start less (DESIGN.md, I-019, MC-0111): the evaluator,
written before any result was read.

1. Reads, read-only, MC-0106's extract (experiments/lineup_dead_rubbers/run.py, imported
   unchanged) and every national-team appearance, and saves them to inputs.json.gz here
   (gitignored).
2. Replays production's start model on league team-matches; on a club's first match after its
   players' national duty, each arm lowers the start logits of players who played for their
   country.
3. Chooses the arm on 2023-03-23 to 2024-06-30, reads 2024-07 onwards once, writes results.json
   with the summary experiments/research_record.py records.

    python experiments/lineup_international_duty/run.py
"""
import bisect
import gzip
import hashlib
import importlib.util
import json
import sys
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

BASE_PATH = ROOT / "experiments" / "lineup_dead_rubbers" / "run.py"
UTC = timezone.utc
VALIDATION = (datetime(2023, 3, 23, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
WINDOW = timedelta(days=14)
CAP = 3.0
ARMS = [("any", b) for b in (-0.25, -0.5, -1.0, -2.0)] + [("per90", b) for b in (-0.1, -0.25, -0.5)]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load("lineup_dead_rubbers_run", BASE_PATH)
TEST = base.TEST


def extract(conn):
    data = base.extract(conn)
    data["national"] = [[p, k.isoformat(), m] for p, k, m in conn.execute(
        """select nfp.player_id, nf.kickoff, nfp.minutes
           from national_fixture_players nfp join national_fixtures nf using (fixture_id)
           where nfp.minutes > 0 and nf.kickoff < %s
           order by nf.kickoff, nfp.player_id""", [TEST[1]]).fetchall()]
    return data


def national_index(data):
    """{player: (sorted kickoffs, prefix sums of national minutes)}."""
    per = defaultdict(list)
    for p, k, m in data["national"]:
        per[p].append((datetime.fromisoformat(k), m))
    index = {}
    for p, xs in per.items():
        xs.sort()
        sums = [0]
        for _, m in xs:
            sums.append(sums[-1] + m)
        index[p] = ([k for k, _ in xs], sums)
    return index


def duty(index, p, start, k):
    """National-team minutes in matches kicking off from start up to (not including) k."""
    if p not in index:
        return 0
    ks, sums = index[p]
    lo, hi = bisect.bisect_left(ks, start), bisect.bisect_left(ks, k)
    return sums[hi] - sums[lo]


def build(data, index):
    """League team-matches with 11 recorded starters and some history: [(fixture, team, kickoff,
    kind, rows, starters)], kind 'target' (a candidate played for his country since the team's last
    match, within 14 days) or 'other'. rows are [(player, line, z, national minutes)] for targets
    only (the rest are counted, not replayed); the replay is MC-0106's build."""
    injured = defaultdict(set)
    for f, t, p in data["injuries"]:
        injured[(f, t)].add(p)
    meta = {f: (datetime.fromisoformat(k), t == "League") for f, k, *_, t in data["fixtures"]}
    games = {}
    for f, t, p, m, s, pos in data["apps"]:
        games.setdefault((f, t), {})[p] = (m or 0, bool(s), pos)
    by_kickoff = defaultdict(list)
    for (f, t), xi in games.items():
        by_kickoff[(meta[f][0], f)].append((t, xi))
    log, last_team, out = defaultdict(lambda: deque(maxlen=pr.START_HISTORY)), {}, []
    for (k, f), sides in sorted(by_kickoff.items()):
        for t, xi in sides:
            hist = list(log[t])
            starters = {p for p, v in xi.items() if v[1]}
            if meta[f][1] and hist and len(starters) == 11:
                start = max(hist[-1][0], k - WINDOW)
                cands = [p for p in {p for _, x, _ in hist for p in x}
                         if last_team.get(p) == t and p not in injured[(f, t)]]
                mins = {p: duty(index, p, start, k) for p in cands}
                kind = "target" if any(v > 0 for v in mins.values()) else "other"
                rows = []
                if kind == "target":
                    plain = [(hk, {q: v[:2] for q, v in x.items()}, ho) for hk, x, ho in hist]
                    for p in cands:
                        feats = pr.start_features(plain, p, k)
                        z = pr.START_INTERCEPT + sum(w * x for w, x in zip(pr.START_WEIGHTS, feats))
                        lines = [x[p][2] for _, x, _ in hist if p in x and x[p][2]]
                        line = max(set(lines), key=lines.count) if lines else "M"
                        rows.append((p, line, z, mins[p]))
                out.append((f, t, k, kind, rows, starters))
        for t, xi in sides:
            log[t].append((k, {p: v for p, v in xi.items() if v[0] or v[1]}, frozenset(injured[(f, t)])))
            for p, (m, _, _) in xi.items():
                if m:
                    last_team[p] = t
    return out


def shift(minutes, arm):
    if not minutes:
        return 0.0
    kind, b = arm
    return b if kind == "any" else b * min(minutes / 90, CAP)


def pick(rows, arm):
    z = [r[2] + (shift(r[3], arm) if arm else 0.0) for r in rows]
    order = sorted(range(len(rows)), key=lambda i: -z[i])
    eleven = [rows[i] for i in order if rows[i][1] == "G"][:1] + [rows[i] for i in order if rows[i][1] != "G"][:10]
    return frozenset(r[0] for r in eleven)


def score(matches, arm):
    """{(fixture, team): (kickoff, correct starters, eleven)} on target rows; arm None is production."""
    out = {}
    for f, t, k, kind, rows, starters in matches:
        if kind == "target" and rows:
            eleven = pick(rows, arm)
            out[(f, t)] = (k, sum(p in starters for p in eleven), eleven)
    return out


def mean(scores, keys):
    return float(np.mean([scores[x][1] for x in keys])) if keys else None


def label(arm):
    return f"{arm[0]} {arm[1]:+g}"


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute("set local statement_timeout = '300s'")
        data = extract(conn)
    encoded = json.dumps(data, separators=(",", ":")).encode()
    with gzip.open(HERE / "inputs.json.gz", "wb") as fh:
        fh.write(encoded)
    index = national_index(data)
    matches = build(data, index)
    environment, extracted_at, national_rows = data["environment"], data["extracted_at"], len(data["national"])
    del data
    prod = score(matches, None)
    arms = {arm: score(matches, arm) for arm in ARMS}

    def keys(period):
        return sorted(x for x in prod if period[0] <= prod[x][0] < period[1])
    val, test = keys(VALIDATION), keys(TEST)
    validation = {"production": mean(prod, val), **{label(a): mean(s, val) for a, s in arms.items()}}
    chosen = ARMS[0]
    for arm in ARMS[1:]:
        if mean(arms[arm], val) > mean(arms[chosen], val) + base.TIE:
            chosen = arm
    new = arms[chosen]
    paired = base.bootstrap([(prod[x][0], new[x][1] - prod[x][1]) for x in test])
    all_test = [(k, (new[(f, t)][1] - prod[(f, t)][1]) if (f, t) in new else 0)
                for f, t, k, kind, _, _ in matches if TEST[0] <= k < TEST[1]]
    all_paired = base.bootstrap(all_test)
    baseline, after = mean(prod, test) / 11, mean(new, test) / 11
    lo, hi = paired["ci95"][0] / 11, paired["ci95"][1] / 11

    def duty_rates():
        """On test targets: of players with national minutes, the share production picks and the
        share who really started; the same for the rest."""
        c = {"duty": [0, 0, 0], "rest": [0, 0, 0]}
        for f, t, k, kind, rows, starters in matches:
            if (f, t) in prod and TEST[0] <= k < TEST[1]:
                eleven = prod[(f, t)][2]
                for p, _line, _z, m in rows:
                    g = c["duty" if m else "rest"]
                    g[0] += 1
                    g[1] += p in eleven
                    g[2] += p in starters
        return {g: {"candidates": n, "picked_by_production": a / n if n else None,
                    "really_started": b / n if n else None} for g, (n, a, b) in c.items()}
    summary = {
        "metric": "accuracy", "evaluation": "backtest", "unseen": "yes",
        "label": f"Share of the predicted XI who started, a club's league matches straight after its players' "
                 f"national-team duty (within 14 days), {TEST[0]:%Y-%m-%d} to {TEST[1]:%Y-%m-%d}: start logits of "
                 f"players who played for their country lowered ({label(chosen)}, chosen on 2023-03-23 to "
                 f"2024-06-30) against production, identical team-matches",
        "n": len(test), "baseline": baseline, "after": after, "delta": after - baseline,
        "interval": [lo, hi], "passes": bool(paired["difference"] >= base.MIN_GAIN and paired["ci95"][0] > 0),
    }
    results = {
        "generated_at": datetime.now(UTC).isoformat(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "base_sha256": hashlib.sha256(BASE_PATH.read_bytes()).hexdigest(),
        "input_sha256": hashlib.sha256(encoded).hexdigest(),
        "environment": environment, "extracted_at": extracted_at,
        "national_appearances": national_rows,
        "rows": {"validation_target": len(val), "test_target": len(test),
                 "test_all_league_team_matches": len(all_test)},
        "validation": validation, "chosen": list(chosen),
        "test": {
            "correct_starters": {"production": mean(prod, test), "chosen": mean(new, test)},
            "paired": paired,
            "all_league_team_matches": {"difference": all_paired["difference"] / 11,
                                        "ci95": [c / 11 for c in all_paired["ci95"]], "n": all_paired["n"]},
            "duty_rates": duty_rates(),
            "changed_elevens": sum(prod[x][2] != new[x][2] for x in test),
        },
        "summary": summary,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
