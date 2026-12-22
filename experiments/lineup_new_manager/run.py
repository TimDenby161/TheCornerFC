"""Line-ups after a manager change (DESIGN.md): the evaluator, written before any result was read.

1. Reads, read-only: league appearances since 2023-07-01, the injury lists and the coach on each
   line-up. Saves them to inputs.json.gz (gitignored).
2. Replays production's start model (released weights, as experiments/lineup_rotation) and, in
   a new manager's first ten matches, the same with the features worked out from his matches
   only once he has had K of them (K = 1, 3, 5).
3. Chooses K on 2024/25 windows, reads 2025-07 onwards once, writes results.json with the
   summary experiments/research_record.py records.

    python experiments/lineup_new_manager/run.py
"""
import gzip
import hashlib
import json
import random
import sys
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
READ_FROM = datetime(2023, 7, 1, tzinfo=UTC)
VALIDATION = (datetime(2024, 7, 1, tzinfo=UTC), datetime(2025, 7, 1, tzinfo=UTC))
TEST = (datetime(2025, 7, 1, tzinfo=UTC), datetime(2026, 12, 22, tzinfo=UTC))
KS = (5, 3, 1)                  # smallest change first: a later K must beat the choice by more than TIE
WINDOW = 10                     # the new manager's matches 1 to 10
TIE = 0.005
MIN_GAIN = 0.05                 # correct starters a team-match
SEED = 20261222
DRAWS = 2000


def extract(conn):
    apps = conn.execute(
        """select f.fixture_id, f.kickoff, fp.team_id, fp.player_id, fp.minutes, fp.started, fp.position
           from fixture_players fp join fixtures f using (fixture_id)
           where f.league_id = any(%s) and f.status_short in ('FT', 'AET', 'PEN')
             and f.kickoff >= %s and f.kickoff < %s
           order by f.kickoff, f.fixture_id""", [config.MATCH_PLAYER_LEAGUES, READ_FROM, TEST[1]]).fetchall()
    ids = sorted({r[0] for r in apps})
    coaches = conn.execute(
        "select fixture_id, team_id, coach_id from fixture_formations where fixture_id = any(%s)", [ids]).fetchall()
    injuries = conn.execute(
        "select fixture_id, team_id, player_id from injuries where fixture_id = any(%s)", [ids]).fetchall()
    return {"apps": [[f, k.isoformat(), t, p, m, s, pos] for f, k, t, p, m, s, pos in apps],
            "coaches": [list(r) for r in coaches], "injuries": [list(r) for r in injuries],
            "environment": conn.execute("select site.environment()").fetchone()[0],
            "extracted_at": datetime.now(UTC).isoformat()}


def build(data):
    """[(fixture, team, kickoff, run, [(player, line, {arm: features})], starters)] for league
    team-matches in a manager-change window, with 11 recorded starters and some history. run is
    how many earlier matches the new manager has had (0 to 9)."""
    injured, coach = defaultdict(set), {}
    for f, t, p in data["injuries"]:
        injured[(f, t)].add(p)
    for f, t, c in data["coaches"]:
        coach[(f, t)] = c
    games = {}
    for f, k, t, p, m, s, pos in data["apps"]:
        games.setdefault((f, t), [datetime.fromisoformat(k), {}])[1][p] = (m or 0, bool(s), pos)
    by_kickoff = defaultdict(list)
    for (f, t), (k, xi) in games.items():
        by_kickoff[(k, f)].append((t, xi))
    log, last_team, out = defaultdict(lambda: deque(maxlen=pr.START_HISTORY)), {}, []
    for (k, f), sides in sorted(by_kickoff.items()):
        for t, xi in sides:
            hist = list(log[t])
            starters = {p for p, v in xi.items() if v[1]}
            c = coach.get((f, t))
            if hist and len(starters) == 11 and c is not None:
                run = 0
                while run < len(hist) and hist[-1 - run][3] == c:
                    run += 1
                before = hist[-1 - run][3] if run < len(hist) else None
                if before is not None and before != c and run < WINDOW:
                    plain = [(hk, {q: v[:2] for q, v in x.items()}, ho) for hk, x, ho, _ in hist]
                    rows = []
                    for p in {p for _, x, _, _ in hist for p in x}:
                        if last_team.get(p) != t or p in injured[(f, t)]:
                            continue
                        base = pr.start_features(plain, p, k)
                        feats = {"production": base}
                        for K in KS:
                            feats[K] = pr.start_features(plain[-run:], p, k) if run >= K else base
                        lines = [x[p][2] for _, x, _, _ in hist if p in x and x[p][2]]
                        line = max(set(lines), key=lines.count) if lines else "M"
                        rows.append((p, line, feats))
                    out.append((f, t, k, run, rows, starters))
        for t, xi in sides:
            log[t].append((k, {p: v for p, v in xi.items() if v[0] or v[1]}, frozenset(injured[(f, t)]),
                           coach.get((f, t))))
            for p, (m, _, _) in xi.items():
                if m:
                    last_team[p] = t
    return out


def correct(matches, arm):
    """{(fixture, team): (kickoff, correct starters, run, the eleven)} with the released pick."""
    out = {}
    for f, t, k, run, rows, starters in matches:
        if not rows:
            continue
        chance = [pr.start_probability(r[2][arm]) for r in rows]
        order = sorted(range(len(rows)), key=lambda i: -chance[i])
        picked = [rows[i] for i in order if rows[i][1] == "G"][:1] + [rows[i] for i in order if rows[i][1] != "G"][:10]
        out[(f, t)] = (k, sum(r[0] in starters for r in picked), run, frozenset(r[0] for r in picked))
    return out


def mean(scores, keys):
    return float(np.mean([scores[x][1] for x in keys])) if keys else None


def bootstrap(a, b, keys):
    weeks = defaultdict(list)
    for x in keys:
        weeks[tuple(a[x][0].isocalendar()[:2])].append(b[x][1] - a[x][1])
    groups = list(weeks.values())
    rng = random.Random(SEED)
    draws = sorted(sum(sum(g) for g in pick) / sum(len(g) for g in pick)
                   for pick in ([groups[rng.randrange(len(groups))] for _ in groups] for _ in range(DRAWS)))
    return {"difference": mean(b, keys) - mean(a, keys), "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]],
            "weeks": len(groups), "n": len(keys)}


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute("set local statement_timeout = '300s'")
        data = extract(conn)
    encoded = json.dumps(data, separators=(",", ":")).encode()
    with gzip.open(HERE / "inputs.json.gz", "wb") as fh:
        fh.write(encoded)
    matches = build(data)
    scores = {arm: correct(matches, arm) for arm in ("production",) + KS}
    common = set.intersection(*(set(s) for s in scores.values()))

    def keys(period):
        return sorted(x for x in common if period[0] <= scores["production"][x][0] < period[1])
    val, test = keys(VALIDATION), keys(TEST)
    validation = {str(arm): mean(s, val) for arm, s in scores.items()}
    chosen = KS[0]
    for K in KS[1:]:
        if validation[str(K)] > validation[str(chosen)] + TIE:
            chosen = K
    prod, new = scores["production"], scores[chosen]
    paired = bootstrap(prod, new, test)
    baseline, after = mean(prod, test) / 11, mean(new, test) / 11
    lo, hi = paired["ci95"][0] / 11, paired["ci95"][1] / 11
    by_run = {}
    for name, (a, b) in {"matches 1": (0, 0), "matches 2-4": (1, 3), "matches 5-10": (4, 9)}.items():
        ks = [x for x in test if a <= prod[x][2] <= b]
        by_run[name] = {"n": len(ks), "production": mean(prod, ks), str(chosen): mean(new, ks)}
    summary = {
        "metric": "accuracy", "evaluation": "backtest", "unseen": "yes",
        "label": f"Share of the predicted XI who started, a new manager's first ten league matches, "
                 f"{TEST[0]:%Y-%m-%d} to {TEST[1]:%Y-%m-%d}: features from his own matches once he has had {chosen} "
                 f"(chosen on 2024/25) against production, identical team-matches",
        "n": len(test), "baseline": baseline, "after": after, "delta": after - baseline,
        "interval": [lo, hi], "passes": bool(paired["difference"] >= MIN_GAIN and paired["ci95"][0] > 0),
    }
    results = {
        "generated_at": datetime.now(UTC).isoformat(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": hashlib.sha256(encoded).hexdigest(),
        "environment": data["environment"], "extracted_at": data["extracted_at"],
        "windows": {"validation": len(val), "test": len(test)},
        "validation": validation, "chosen": chosen,
        "test": {"correct_starters": {"production": mean(prod, test), str(chosen): mean(new, test)}, "paired": paired,
                 "changed_elevens": sum(prod[x][3] != new[x][3] for x in test), "by_match_number": by_run},
        "summary": summary,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
