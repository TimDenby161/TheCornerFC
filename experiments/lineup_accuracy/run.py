"""Line-up accuracy (DESIGN.md): the evaluator, written before its results were read.

1. Reads finished league appearances and the injury lists, read-only, and saves them to
   inputs.json.gz (gitignored).
2. Fits START_WEIGHTS and START_INTERCEPT on TRAIN only: one row per candidate, as production
   builds them (player_ratings.start_features over the team's last START_HISTORY matches with
   data; anyone who played or started in them, still at the club, not on the fixture's injury
   list), labelled by whether he started. Logistic regression by Newton's method, no penalty.
3. Runs player_ratings.compute_player_ratings three times on the read-only connection with its
   writers stubbed, collecting the predicted XI of every finished match (`history`):
     current  LINEUP_RULE = "minutes"
     slots    LINEUP_RULE = "start-model", START_FORMATION = True, the fitted weights
     plain    LINEUP_RULE = "start-model", START_FORMATION = False, the fitted weights
4. Scores each against the recorded starting XI (fixture_players.started, exactly 11 recorded):
   correct starters out of 11, and whether the keeper is right. VALIDATION chooses slots or
   plain (higher mean; a tie goes to slots). TEST is then read once: chosen against current on
   the same team-matches, with a paired bootstrap over UTC ISO weeks (2,000 draws, SEED).

    python experiments/lineup_accuracy/run.py            # all of it; writes results.json
    python experiments/lineup_accuracy/run.py --fit-only # steps 1-2
"""
import argparse
import gzip
import inspect
import json
import math
import random
import sys
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from thecornerfc import config  # noqa: E402
from thecornerfc.evidence import lineup_snapshots  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
TRAIN = (datetime(2021, 7, 1, tzinfo=UTC), datetime(2023, 7, 1, tzinfo=UTC))
VALIDATION = (datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST = (datetime(2024, 7, 1, tzinfo=UTC), datetime(2026, 12, 13, tzinfo=UTC))
SEED = 20261213
DRAWS = 2000


def extract(conn):
    rows = conn.execute(
        """select f.fixture_id, f.kickoff, fp.team_id, fp.player_id, fp.minutes, fp.started
           from fixture_players fp join fixtures f using (fixture_id)
           where f.league_id = any(%s) and f.status_short in ('FT', 'AET', 'PEN') and f.kickoff < %s
           order by f.kickoff, f.fixture_id""", [config.MATCH_PLAYER_LEAGUES, TEST[1]]).fetchall()
    injuries = conn.execute("select fixture_id, team_id, player_id from injuries").fetchall()
    data = {"apps": [[f, k.isoformat(), t, p, m, s] for f, k, t, p, m, s in rows],
            "injuries": [list(r) for r in injuries], "environment": config.ENV or "unknown",
            "extracted_at": datetime.now(UTC).isoformat()}
    with gzip.open(HERE / "inputs.json.gz", "wt") as fh:
        json.dump(data, fh)
    return data


def team_matches(data):
    """[(fixture, kickoff, team, {player: (minutes, started)}, injured)] in kickoff order."""
    injured = defaultdict(set)
    for f, t, p in data["injuries"]:
        injured[(f, t)].add(p)
    games = {}
    for f, k, t, p, m, s in data["apps"]:
        games.setdefault((f, t), (datetime.fromisoformat(k), {}))[1][p] = (m or 0, bool(s))
    return [(f, k, t, xi, frozenset(injured[(f, t)])) for (f, t), (k, xi) in
            sorted(games.items(), key=lambda g: (g[1][0], g[0][0]))]


def training_rows(matches):
    """[(features, started)] for team-matches kicking off in TRAIN, built as production does."""
    log, last_team, rows = defaultdict(lambda: deque(maxlen=pr.START_HISTORY)), {}, []
    by_fixture = defaultdict(list)
    for m in matches:
        by_fixture[(m[1], m[0])].append(m)
    for (kickoff, _), sides in sorted(by_fixture.items()):
        for f, k, team, xi, out in sides:
            hist = list(log[team])
            starters = {p for p, (_, s) in xi.items() if s}
            if TRAIN[0] <= k < TRAIN[1] and hist and len(starters) == 11:
                for p in {p for _, x, _ in hist for p in x}:
                    if last_team.get(p) == team and p not in out:
                        rows.append((pr.start_features(hist, p, k), p in starters))
        for f, k, team, xi, out in sides:     # after the match, as production updates
            log[team].append((k, {p: v for p, v in xi.items() if v[0] or v[1]}, out))
            for p, (mins, _) in xi.items():
                if mins:
                    last_team[p] = team
    return rows


def solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c and m[c][c]:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit(rows, iterations=25):
    """Logistic regression (intercept first) by Newton's method."""
    xs = [(1.0,) + f for f, _ in rows]
    ys = [1.0 if y else 0.0 for _, y in rows]
    k = len(xs[0])
    w = [0.0] * k
    for _ in range(iterations):
        grad = [0.0] * k
        hess = [[1e-9 * (i == j) for j in range(k)] for i in range(k)]
        for x, y in zip(xs, ys):
            z = sum(a * b for a, b in zip(w, x))
            p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            for i in range(k):
                grad[i] += (y - p) * x[i]
                q = p * (1 - p) * x[i]
                for j in range(i, k):
                    hess[i][j] += q * x[j]
        for i in range(k):
            for j in range(i):
                hess[i][j] = hess[j][i]
        step = solve(hess, grad)
        w = [a + b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    loss = -sum(y * math.log(max(1e-12, p)) + (1 - y) * math.log(max(1e-12, 1 - p)) for x, y in zip(xs, ys)
                for p in [1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, x))))))]) / len(xs)
    return w[0], tuple(w[1:]), loss


def replay(conn, rule, formation, intercept, weights):
    """The predicted XI of every finished match, {(fixture, team): [player]}, from one run."""
    got = {}
    names = inspect.signature(pr._write)
    saved = (pr._write, lineup_snapshots.capture_predictions, pr.LINEUP_RULE, pr.START_FORMATION,
             pr.START_INTERCEPT, pr.START_WEIGHTS)
    pr._write = lambda *a, **k: got.update(names.bind(*a, **k).arguments)
    lineup_snapshots.capture_predictions = lambda *a, **k: None
    pr.LINEUP_RULE, pr.START_FORMATION, pr.START_INTERCEPT, pr.START_WEIGHTS = rule, formation, intercept, weights
    try:
        pr.compute_player_ratings(conn)
    finally:
        (pr._write, lineup_snapshots.capture_predictions, pr.LINEUP_RULE, pr.START_FORMATION,
         pr.START_INTERCEPT, pr.START_WEIGHTS) = saved
        conn.rollback()
    return {(f, t): [p for p, _ in xi] for f, t, xi in got["history"]}


def score(predicted, matches, keepers):
    """{(fixture, team): (kickoff, correct starters, keeper right)} where 11 starters are recorded."""
    out = {}
    for f, k, t, xi, _ in matches:
        starters = {p for p, (_, s) in xi.items() if s}
        if len(starters) == 11 and (f, t) in predicted:
            pred = predicted[(f, t)]
            gk = next((p for p in pred if keepers.get(p)), None)
            out[(f, t)] = (k, len(set(pred) & starters), gk in starters if gk else None)
    return out


def summary(scores, keys):
    vals = [scores[x][1] for x in keys]
    gks = [scores[x][2] for x in keys if scores[x][2] is not None]
    return {"n": len(vals), "correct_starters_mean": sum(vals) / len(vals) if vals else None,
            "keeper_right": sum(gks) / len(gks) if gks else None}


def bootstrap(a, b, keys):
    """Mean of b - a over keys, and its 95% interval from resampling UTC ISO weeks."""
    weeks = defaultdict(list)
    for x in keys:
        weeks[tuple(a[x][0].astimezone(UTC).isocalendar()[:2])].append(b[x][1] - a[x][1])
    groups = list(weeks.values())
    rng = random.Random(SEED)
    draws = []
    for _ in range(DRAWS):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        n = sum(len(g) for g in pick)
        draws.append(sum(sum(g) for g in pick) / n)
    draws.sort()
    diff = sum(b[x][1] - a[x][1] for x in keys) / len(keys)
    return {"difference": diff, "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]],
            "weeks": len(groups)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit-only", action="store_true")
    args = ap.parse_args()
    conn = db.connect()
    data = extract(conn)
    conn.rollback()
    matches = team_matches(data)
    rows = training_rows(matches)
    intercept, weights, loss = fit(rows)
    fitted = {"rows": len(rows), "intercept": intercept, "weights": dict(zip(pr.START_FEATURES, weights)),
              "log_loss": loss}
    print(json.dumps(fitted, indent=1))
    if args.fit_only:
        return
    keepers = {p for p, in conn.execute(
        "select distinct player_id from fixture_players where position = 'G'").fetchall()}
    keepers = dict.fromkeys(keepers, True)
    conn.rollback()
    runs = {"current": score(replay(conn, "minutes", True, 0.0, (0.0,) * len(weights)), matches, keepers),
            "slots": score(replay(conn, "start-model", True, intercept, weights), matches, keepers),
            "plain": score(replay(conn, "start-model", False, intercept, weights), matches, keepers)}
    common = set.intersection(*(set(r) for r in runs.values()))

    def keys(period):
        return sorted(x for x in common if period[0] <= runs["current"][x][0] < period[1])
    val, test = keys(VALIDATION), keys(TEST)
    validation = {name: summary(r, val) for name, r in runs.items()}
    chosen = "plain" if validation["plain"]["correct_starters_mean"] > validation["slots"]["correct_starters_mean"] \
        else "slots"
    results = {
        "environment": data["environment"], "extracted_at": data["extracted_at"],
        "periods": {"train": [str(d) for d in TRAIN], "validation": [str(d) for d in VALIDATION],
                    "test": [str(d) for d in TEST]},
        "fit": fitted, "validation": validation, "chosen": chosen,
        "train_in_sample": {name: summary(r, keys(TRAIN)) for name, r in runs.items()},
        "test": {"current": summary(runs["current"], test), chosen: summary(runs[chosen], test),
                 "paired": bootstrap(runs["current"], runs[chosen], test)},
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps({k: results[k] for k in ("validation", "chosen", "test")}, indent=1, default=str))


if __name__ == "__main__":
    main()
