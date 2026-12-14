"""Line-up rotation (DESIGN.md): the evaluator, written before any data was read for it.

1. Reads, read-only: finished league appearances with the listed position, the injury lists and
   every finished fixture of those teams since 2020-07-01 (the calendar). Saves them to
   inputs.json.gz (gitignored).
2. Builds every candidate row as the released start model does (player_ratings.start_features)
   and adds the busy-week and position features of DESIGN.md.
3. Fits base, A, B and C on TRAIN (logistic regression, Newton's method, no penalty), picks the
   XI as released (best keeper + best ten outfielders by chance), scores correct starters,
   chooses on VALIDATION and reads TEST once. Writes results.json.

    python experiments/lineup_rotation/run.py
"""
import gzip
import json
import random
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
TRAIN = (datetime(2021, 7, 1, tzinfo=UTC), datetime(2023, 7, 1, tzinfo=UTC))
VALIDATION = (datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST = (datetime(2024, 7, 1, tzinfo=UTC), datetime(2026, 12, 14, tzinfo=UTC))
CALENDAR_FROM = datetime(2020, 7, 1, tzinfo=UTC)
NEAR = timedelta(days=4)
SEED = 20261214
DRAWS = 2000
BUSY = ("short_rest_x_started", "busy_next_x_started", "cup_near_x_started")
POSITION = ("gk_x_started", "gk_x_starts5", "def_x_started", "def_x_starts5", "fwd_x_started", "fwd_x_starts5")
CANDIDATES = {"base": (), "A": BUSY, "B": POSITION, "C": BUSY + POSITION}   # simplest first
TIE = 0.005
MIN_GAIN = 0.05


def extract(conn):
    apps = conn.execute(
        """select f.fixture_id, f.kickoff, fp.team_id, fp.player_id, fp.minutes, fp.started, fp.position
           from fixture_players fp join fixtures f using (fixture_id)
           where f.league_id = any(%s) and f.status_short in ('FT', 'AET', 'PEN') and f.kickoff < %s
           order by f.kickoff, f.fixture_id""", [config.MATCH_PLAYER_LEAGUES, TEST[1]]).fetchall()
    teams = sorted({r[2] for r in apps})
    calendar = conn.execute(
        """select fixture_id, kickoff, home_team_id, away_team_id, league_id = any(%s)
           from fixtures where status_short in ('FT', 'AET', 'PEN') and kickoff >= %s and kickoff < %s
             and (home_team_id = any(%s) or away_team_id = any(%s))""",
        [config.MATCH_PLAYER_LEAGUES, CALENDAR_FROM, TEST[1] + timedelta(days=7), teams, teams]).fetchall()
    injuries = conn.execute("select fixture_id, team_id, player_id from injuries").fetchall()
    data = {"apps": [[f, k.isoformat(), t, p, m, s, pos] for f, k, t, p, m, s, pos in apps],
            "calendar": [[f, k.isoformat(), h, a, lg] for f, k, h, a, lg in calendar],
            "injuries": [list(r) for r in injuries], "environment": config.ENV or "unknown",
            "extracted_at": datetime.now(UTC).isoformat()}
    with gzip.open(HERE / "inputs.json.gz", "wt") as fh:
        json.dump(data, fh)
    return data


def calendars(data):
    """{team: (sorted kickoffs, sorted non-league kickoffs)} and {(fixture, team)}: kickoff."""
    allk, cups = defaultdict(set), defaultdict(set)
    for f, k, h, a, lg in data["calendar"]:
        k = datetime.fromisoformat(k)
        for t in (h, a):
            allk[t].add(k)
            if not lg:
                cups[t].add(k)
    return {t: (sorted(allk[t]), sorted(cups[t])) for t in allk}


def busy(cal, kickoff):
    """(short_rest, busy_next, cup_near) for a team's match at kickoff."""
    if cal is None:
        return 0.0, 0.0, 0.0
    ks, cups = cal
    i = bisect_left(ks, kickoff)
    prev = ks[i - 1] if i > 0 else None
    j = bisect_right(ks, kickoff)
    nxt = ks[j] if j < len(ks) else None
    lo, hi = bisect_left(cups, kickoff - NEAR), bisect_right(cups, kickoff + NEAR)
    near = any(c != kickoff for c in cups[lo:hi])
    return (float(prev is not None and kickoff - prev < NEAR), float(nxt is not None and nxt - kickoff < NEAR),
            float(near))


def extra(base, line, rest):
    """The A and B features from the base features, the player's line (G/D/M/F) and busy()."""
    started, starts5 = base[0], base[2]
    a = tuple(r * started for r in rest)
    b = (float(line == "G") * started, float(line == "G") * starts5, float(line == "D") * started,
         float(line == "D") * starts5, float(line == "F") * started, float(line == "F") * starts5)
    return a, b


def build(data):
    """[(fixture, team, kickoff, [(player, line, base, A, B)], starters)] for league team-matches
    with 11 recorded starters and some history, in kickoff order."""
    injured = defaultdict(set)
    for f, t, p in data["injuries"]:
        injured[(f, t)].add(p)
    cal = calendars(data)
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
            if hist and len(starters) == 11:
                excluded = injured[(f, t)]
                rest = busy(cal.get(t), k)
                rows = []
                plain = [(hk, {q: v[:2] for q, v in x.items()}, ho) for hk, x, ho in hist]
                for p in {p for _, x, _ in hist for p in x}:
                    if last_team.get(p) != t or p in excluded:
                        continue
                    base = pr.start_features(plain, p, k)
                    lines = Counter(x[p][2] for _, x, _ in hist if p in x and x[p][2])
                    line = lines.most_common(1)[0][0] if lines else "M"
                    a, b = extra(base, line, rest)
                    rows.append((p, line, base, a, b))
                out.append((f, t, k, rows, starters, rest))
        for t, xi in sides:
            log[t].append((k, {p: v for p, v in xi.items() if v[0] or v[1]}, frozenset(injured[(f, t)])))
            for p, (m, _, _) in xi.items():
                if m:
                    last_team[p] = t
    return out


def design(rows, name):
    cols = CANDIDATES[name]
    use_a, use_b = any(c in BUSY for c in cols), any(c in POSITION for c in cols)
    return np.array([(1.0,) + r[2] + (r[3] if use_a else ()) + (r[4] if use_b else ()) for r in rows])


def fit(x, y, iterations=30):
    w = np.zeros(x.shape[1])
    for _ in range(iterations):
        p = 1 / (1 + np.exp(-np.clip(x @ w, -30, 30)))
        step = np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + 1e-9 * np.eye(len(w)), x.T @ (y - p))
        w += step
        if np.abs(step).max() < 1e-9:
            break
    return w


def correct(matches, name, w):
    """{(fixture, team): (kickoff, correct starters, by line {line: (right, picked)}, busy)}"""
    out = {}
    for f, t, k, rows, starters, rest in matches:
        if not rows:
            continue
        chance = design(rows, name) @ w
        order = np.argsort(-chance, kind="stable")
        keepers = [rows[i] for i in order if rows[i][1] == "G"][:1]
        outfield = [rows[i] for i in order if rows[i][1] != "G"][:10]
        picked = keepers + outfield
        lines = defaultdict(lambda: [0, 0])
        for r in picked:
            lines[r[1]][1] += 1
            lines[r[1]][0] += r[0] in starters
        out[(f, t)] = (k, sum(r[0] in starters for r in picked), dict(lines), bool(rest[0] or rest[1]))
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


def by_line(scores, keys):
    tot = defaultdict(lambda: [0, 0])
    for x in keys:
        for line, (right, n) in scores[x][2].items():
            tot[line][0] += right
            tot[line][1] += n
    return {line: right / n for line, (right, n) in sorted(tot.items()) if n}


def main():
    conn = db.connect()
    data = extract(conn)
    conn.rollback()
    matches = build(data)
    train = [m for m in matches if TRAIN[0] <= m[2] < TRAIN[1]]
    rows = [r for m in train for r in m[3]]
    y = np.array([float(r[0] in m[4]) for m in train for r in m[3]])
    weights = {name: fit(design(rows, name), y) for name in CANDIDATES}
    released = np.array((pr.START_INTERCEPT,) + pr.START_WEIGHTS)
    base_check = float(np.abs(weights["base"] - released).max())
    scores = {name: correct(matches, name, w) for name, w in weights.items()}
    common = set.intersection(*(set(s) for s in scores.values()))

    def keys(period):
        return sorted(x for x in common if period[0] <= scores["base"][x][0] < period[1])
    val, test = keys(VALIDATION), keys(TEST)
    validation = {name: mean(s, val) for name, s in scores.items()}
    chosen = "base"
    for name in CANDIDATES:          # simplest first: a later one must beat the choice by more than TIE
        if validation[name] > validation[chosen] + TIE:
            chosen = name
    results = {
        "environment": data["environment"], "extracted_at": data["extracted_at"],
        "rows_train": len(rows), "base_refit_max_difference_from_released": base_check,
        "weights": {name: [float(v) for v in w] for name, w in weights.items()},
        "validation": validation, "chosen": chosen,
    }
    if chosen != "base":
        busy_keys = [x for x in test if scores["base"][x][3]]
        calm_keys = [x for x in test if not scores["base"][x][3]]
        paired = bootstrap(scores["base"], scores[chosen], test)
        results["test"] = {
            "base": mean(scores["base"], test), chosen: mean(scores[chosen], test), "paired": paired,
            "passes": paired["difference"] >= MIN_GAIN and paired["ci95"][0] > 0,
            "busy": {"n": len(busy_keys), "base": mean(scores["base"], busy_keys), chosen: mean(scores[chosen], busy_keys)},
            "not_busy": {"n": len(calm_keys), "base": mean(scores["base"], calm_keys), chosen: mean(scores[chosen], calm_keys)},
            "by_line": {"base": by_line(scores["base"], test), chosen: by_line(scores[chosen], test)}}
    else:
        results["test"] = "not read: base chosen on validation, nothing changes"
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps({k: results[k] for k in ("base_refit_max_difference_from_released", "validation", "chosen", "test")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
