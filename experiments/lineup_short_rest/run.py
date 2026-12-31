"""Line-ups on short rest (DESIGN.md, MC-0147): the evaluator, committed before any test result.

    python scripts/environment.py production
    python experiments/lineup_short_rest/run.py extract     # one small read-only extract
    python experiments/lineup_short_rest/run.py             # fits, chooses, reads the test once

The appearances, injury lists and calendar come from experiments/lineup_rotation's saved extract
and the starting roles from experiments/club_level_speed's; `extract` adds what neither holds: cup
and European starting elevens, formations, birth dates and which absences were bans. All are gitignored feed data.
LINEUP_DATA names the folder the two saved extracts are under, when it isn't this repository.

Everything between the two RELEASE lines is plain Python with no numpy, written as it would go
into thecornerfc/models/player_ratings.py.
"""
import gzip
import hashlib
import json
import math
import os
import random
import re
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402

UTC = timezone.utc
START = datetime(2021, 7, 1, tzinfo=UTC)
VAL0 = datetime(2023, 7, 1, tzinfo=UTC)
TEST0 = datetime(2024, 7, 1, tzinfo=UTC)
END = datetime(2026, 12, 14, tzinfo=UTC)
SEED, DRAWS = 20261231, 2000
SHORT_DAYS = 4.5           # "4 or fewer days' rest": kickoff to kickoff, whatever the hour
ENGLAND = {39: "Premier League", 40: "Championship", 41: "League One", 42: "League Two"}
DATA = Path(os.environ.get("LINEUP_DATA", ROOT))

# ---- RELEASE: features (plain Python) ----------------------------------------------------------
CUP_DAYS = 30              # cup and European elevens looked back at
CUP_START_MINUTES = 75     # what a cup start counts as in his recent load (no cup minutes are stored)
HABIT_CHANGES, HABIT_WEIGHT = 3.0, 2.0    # a club's changes on short rest, before any are seen
ROLE_CODE = {"GK": 0, "CB": 1, "FB": 2, "WB": 2, "DM": 3, "CM": 3, "AM": 4, "W": 4, "ST": 5}
PLAYER = ("chance", "started1", "started2", "started3", "started4", "started5", "minutes1", "minutes2",
          "minutes3", "starts5", "starts10", "starts20", "minutes5", "subs5", "squad1", "squad3", "out1", "out5",
          "fit_starts5", "fit_starts10", "known", "run", "days_since_start", "load7", "load14", "age", "role")
RIVAL = ("rank", "places", "role_rank", "role_rivals", "best_rival", "role_total")
TEAM = ("rest", "next", "gap2", "span5", "changes1", "changes", "short_changes")
CUP = ("cup_before", "cup_next", "cup_known", "cup_started", "cup_share", "cup_regulars", "any_started1", "any_started2",
       "any_run")
FEATURES = PLAYER + RIVAL + TEAM + CUP


def _days(a, b):
    return (a - b).total_seconds() / 86400


def rest_features(history, squads, cups, calendar, kickoff, chance, role, born, places):
    """{player: FEATURES} for everyone in chance, before a team's match.

    history   the team's last START_HISTORY league matches, as start_features takes them
    squads    who was in the squad (played or on the bench) for each match of history
    cups      its cup and European matches, oldest first: [(kickoff, the eleven, or None if not held)]
    calendar  (its match before in any competition, whether a cup, its next, whether a cup); None if none
    chance    {player: start_probability over clear_history}, for everyone who may be picked if fit
    role      {player: role group}
    born      {player: birth date}
    places    {role code: slots in the usual formation}

    Nobody's availability for this match is read, so a missing man's place is shared out afterwards."""
    before, before_cup, after, after_cup = calendar
    elevens = [frozenset(p for p, v in xi.items() if v[1]) for _, xi, _ in history]
    n = len(history)
    changes = [len(b - a) for a, b in zip(elevens, elevens[1:])]
    short = [c for c, (a, *_), (b, *_) in zip(changes, history, history[1:]) if _days(b, a) < 4.5]
    rest = min(_days(kickoff, before), 15.0) if before else 15.0
    team = (rest, min(_days(after, kickoff), 15.0) if after else 15.0,
            min(_days(history[-1][0], history[-2][0]), 15.0) if n > 1 else 15.0,
            min(_days(kickoff, history[-5:][0][0]), 90.0), changes[-1] if changes else HABIT_CHANGES,
            sum(changes) / len(changes) if changes else HABIT_CHANGES,
            (sum(short) + HABIT_CHANGES * HABIT_WEIGHT) / (len(short) + HABIT_WEIGHT))
    recent = [(k, xi) for k, xi in cups if xi and _days(kickoff, k) <= CUP_DAYS]
    lately = sorted([(k, xi) for k, xi in recent] + [(h[0], xi) for h, xi in zip(history, elevens)], key=lambda x: x[0])
    last_cup = recent[-1][1] if recent and recent[-1][0] > history[-1][0] else None
    cup_team = (float(bool(before_cup)), float(bool(after_cup)), float(last_cup is not None))
    regulars = len(elevens[-1] & last_cup) if last_cup else -1.0
    order = sorted(chance, key=lambda p: (-chance[p], p))
    code = {p: ROLE_CODE.get(role.get(p), 3) for p in chance}
    ranks, seen, by_role = {}, 0, defaultdict(list)
    for p in order:
        if code[p]:
            seen += 1
        ranks[p] = seen if code[p] else 0
        by_role[code[p]].append(p)
    totals = {c: sum(chance[p] for p in ps) for c, ps in by_role.items()}
    out = {}
    for p in order:
        line = [xi.get(p, (0, False)) for _, xi, _ in history]
        starts = [1.0 if v[1] else 0.0 for v in line]
        mins = [v[0] or 0 for v in line]
        gone = [p in o for _, _, o in history]

        def back(xs, i):
            return xs[-i] if n >= i else 0.0
        fit5 = [s for s, g in zip(starts[-5:], gone[-5:]) if not g or s]
        fit10 = [s for s, g in zip(starts[-10:], gone[-10:]) if not g or s]
        first = next(i for i, (_, xi, _) in enumerate(history) if p in xi)
        run = 0
        for s in reversed(starts):
            if not s:
                break
            run += 1
        last_start = next((h[0] for h, s in zip(reversed(history), reversed(starts)) if s), None)
        ago = [(_days(kickoff, h[0]), m) for h, m in zip(history[-6:], mins[-6:])]
        ago += [(_days(kickoff, k), CUP_START_MINUTES) for k, xi in recent if p in xi]
        birth = born.get(p)
        c, mine = code[p], chance[p]
        others = [q for q in by_role[c] if q != p]
        anywhere = [p in xi for _, xi in lately]
        any_run = 0
        for s in reversed(anywhere):
            if not s:
                break
            any_run += 1
        out[p] = (
            mine, starts[-1], back(starts, 2), back(starts, 3), back(starts, 4), back(starts, 5),
            mins[-1] / 90, back(mins, 2) / 90, back(mins, 3) / 90,
            sum(starts[-5:]) / len(starts[-5:]), sum(starts[-10:]) / len(starts[-10:]), sum(starts) / n,
            sum(mins[-5:]) / (90 * len(mins[-5:])),
            sum(1 for s, m in zip(starts[-5:], mins[-5:]) if m and not s) / len(starts[-5:]),
            float(p in squads[-1]), sum(p in q for q in squads[-3:]) / len(squads[-3:]),
            float(gone[-1]), sum(gone[-5:]) / len(gone[-5:]),
            (sum(fit5) + 0.5) / (len(fit5) + 1), (sum(fit10) + 0.5) / (len(fit10) + 1), (n - first) / n,
            float(min(run, 10)), min(_days(kickoff, last_start), 60.0) if last_start else 60.0,
            sum(m for d, m in ago if d <= 7.5) / 90, sum(m for d, m in ago if d <= 14.5) / 90,
            min(max((kickoff.date() - birth).days / 365.25, 15.0), 42.0) if birth else 26.0, float(c),
            float(ranks[p]), float(places.get(c, 1)), float(by_role[c].index(p) + 1),
            float(sum(chance[q] >= 0.3 for q in others)), max((chance[q] for q in others), default=0.0), totals[c] - mine,
            *team, *cup_team,
            0.5 if last_cup is None else float(p in last_cup),
            sum(p in xi for _, xi in recent[-3:]) / len(recent[-3:]) if recent else 0.5, float(regulars),
            float(anywhere[-1]), float(anywhere[-2]) if len(anywhere) > 1 else 0.0, float(min(any_run, 10)))
    return out


def tree_logit(model, x):
    """The log-odds of starting from the trees: each is its features and cuts in level order, then
    its leaves; a value at or under the cut goes left."""
    z = model["base"]
    depth, inner = model["depth"], 2 ** model["depth"] - 1
    for features, cuts, leaves in model["trees"]:
        i = 0
        for _ in range(depth):
            i = 2 * i + (2 if x[features[i]] > cuts[i] else 1)
        z += leaves[i - inner]
    return z


REST_AT, ROLE_AT = FEATURES.index("rest"), FEATURES.index("role")


def terms(x, use):
    """The richer logistic's inputs: the features it uses, scaled; the same again times how short
    the rest is (1 at 3 days or less, 0 from 6), and roles as flags."""
    chance = min(max(x[0], 0.001), 0.999)
    row = [math.log(chance / (1 - chance))] + [x[i] * s for i, s in use]
    tight = min(max((6.0 - x[REST_AT]) / 3.0, 0.0), 1.0)
    roles = [float(x[ROLE_AT] == c) for c in (0, 1, 2, 4, 5)]
    return row + [tight] + [tight * v for v in row] + roles + [tight * v for v in roles]


SCALE = {"run": .1, "days_since_start": 1 / 60, "age": 1 / 30, "rank": 1 / 11, "places": .5, "role_rank": .25,
         "role_rivals": .25, "role_total": .25, "rest": .1, "next": .1, "gap2": .1, "span5": 1 / 60, "changes1": .2,
         "changes": .2, "short_changes": .2, "cup_regulars": .1, "any_run": .1}
# ---- RELEASE ends ------------------------------------------------------------------------------


def used(names):
    return [(FEATURES.index(f), SCALE.get(f, 1.0)) for f in names if f not in ("chance", "role")]


NO_CUP = PLAYER + RIVAL + TEAM
# arm: (kind, features); the simplest first
ARMS = {"logistic": ("logistic", FEATURES), "trees_league": ("trees", NO_CUP), "trees": ("trees", FEATURES)}
TIE = 0.005
TREES = {"depth": 5, "rounds": 300, "rate": 0.1, "bins": 64, "min_hessian": 60.0, "l2": 20.0, "columns": 0.5, "rows": 0.7}


# ---- data

def extract():
    from thecornerfc.pipeline import db
    conn = db.connect()
    conn.read_only = True
    with conn:
        conn.execute("set local statement_timeout = '180s'")
        env = conn.execute("select site.environment()").fetchone()[0]
        if env != "production":
            raise SystemExit(f"reads production, not {env}")
        leagues = list(config.MATCH_PLAYER_LEAGUES)
        elevens = defaultdict(list)
        for f, t, p in conn.execute(
                """select l.fixture_id, l.team_id, l.player_id from fixture_lineups l join fixtures f using (fixture_id)
                   where not (f.league_id = any(%s)) and f.kickoff < %s order by 1, 2, 3""", [leagues, END]):
            elevens[(f, t)].append(p)
        shapes = conn.execute(
            """select s.fixture_id, s.team_id, s.formation from fixture_formations s join fixtures f using (fixture_id)
               where s.formation is not null and f.league_id = any(%s) and f.kickoff < %s order by 1, 2""", [leagues, END]).fetchall()
        league = conn.execute("select fixture_id, league_id from fixtures where league_id = any(%s) and kickoff < %s order by 1",
                              [leagues, END]).fetchall()
        born = conn.execute("""select player_id, birth_date::text from players where birth_date is not null
                               order by 1""").fetchall()
        banned = conn.execute("""select i.fixture_id, i.player_id from injuries i join fixtures f using (fixture_id)
                                 where concat(i.reason, i.type) ilike any(%s) and f.kickoff < %s order by 1, 2""",
                              [["%card%", "%suspen%"], END]).fetchall()
    data = {"environment": env, "extracted_at": datetime.now(UTC).isoformat(),
            "elevens": [[f, t, ps] for (f, t), ps in elevens.items()], "formations": [list(r) for r in shapes],
            "league": [list(r) for r in league], "born": [list(r) for r in born],
            "banned": [list(r) for r in banned]}
    (HERE / "inputs.json.gz").write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode()))
    print({k: len(v) for k, v in data.items() if isinstance(v, list)})


ROW = re.compile(rb'\[(\d+),\s*"([^"]+)",\s*(\d+),\s*(\d+),\s*(\w+),\s*(\w+),\s*(?:"(\w)"|null)\]')
ROLE = re.compile(rb'\[(\d+),(\d+),(\d+),(\d+),(true|false),(?:"\w"|null),(?:"(\w+)"|null),')


def load():
    """The three extracts, streamed so that no copy of the million rows is held as JSON."""
    digest = hashlib.sha256()

    def read(path):
        raw = gzip.decompress(path.read_bytes())
        digest.update(raw)
        return raw
    d = json.loads(read(HERE / "inputs.json.gz"))
    raw = read(DATA / "experiments/lineup_rotation/inputs.json.gz")
    end = raw.index(b'"calendar"')
    kicks, games = {}, {}
    lines = {b"G": "G", b"D": "D", b"M": "M", b"F": "F"}
    for m in ROW.finditer(raw, 0, end):
        f, k, t, p, mins, started, pos = m.groups()
        when = kicks.get(k) or kicks.setdefault(k, datetime.fromisoformat(k.decode()))
        games.setdefault((when, int(f)), {}).setdefault(int(t), {})[int(p)] = [
            0 if mins == b"null" else int(mins), started == b"true", lines.get(pos), None]
    rest = json.loads(b"{" + raw[end:])
    del raw
    by_id = {f: g for (_, f), g in games.items()}
    raw = read(DATA / "experiments/club_level_speed/inputs.json.gz")
    a = raw.index(b'"apps"')
    for m in ROLE.finditer(raw, a, raw.index(b'"players"', a)):
        f, t, p, _, started, role = m.groups()
        if role and started == b"true":
            row = by_id.get(int(f), {}).get(int(t), {}).get(int(p))
            if row:
                row[3] = sys.intern(role.decode())
    del raw
    injured = defaultdict(set)
    for f, t, p in rest["injuries"]:
        injured[(f, t)].add(p)
    calendar, cups = defaultdict(list), defaultdict(list)
    eleven_of = {(f, t): frozenset(ps) for f, t, ps in d["elevens"] if len(ps) == 11}
    for f, k, h, aw, lg in rest["calendar"]:
        k = datetime.fromisoformat(k)
        for t in (h, aw):
            calendar[t].append((k, not lg))
            if not lg:
                cups[t].append((k, eleven_of.get((f, t))))
    for t in calendar:
        calendar[t].sort()
        cups[t].sort(key=lambda x: x[0])
    kick = {f: k for k, f in games}
    born = {p: date.fromisoformat(b) for p, b in d["born"]}
    return {"games": dict(sorted(games.items())), "injured": injured, "calendar": calendar, "cups": cups,
            "formations": {(f, t): s for f, t, s in d["formations"]}, "league": dict(d["league"]),
            "born": {p: b for p, b in born.items() if b.year > 1970},
            "banned": {(kick[f], p) for f, p in d["banned"] if f in kick},
            "environment": d["environment"], "extracted_at": d["extracted_at"], "sha256": digest.hexdigest()}


class Seen:
    """His last WINDOW_APPS appearances as player_ratings.Window keeps them, without the stats."""
    __slots__ = ("apps", "roles", "broad")

    def __init__(self):
        self.apps, self.roles, self.broad = deque(), Counter(), Counter()

    def add(self, k, role, broad):
        self.apps.append((k, role, broad))
        self.broad[broad] += 1
        if role:
            self.roles[role] += 1
        if len(self.apps) > pr.WINDOW_APPS:
            self.pop()

    def pop(self):
        _, role, broad = self.apps.popleft()
        self.broad[broad] -= 1
        if role:
            self.roles[role] -= 1

    def expire(self, now):
        while self.apps and self.apps[0][0] < now - timedelta(days=pr.WINDOW_DAYS):
            self.pop()

    label = pr.Window.label
    position = pr.Window.position


def replay(data, start, end):
    """Production's candidate pool before every league team-match with 11 recorded starters from
    start to end, in kickoff order: a dict with each candidate's features. Read each before asking
    for the next: the roles it points at move on."""
    log = defaultdict(lambda: deque(maxlen=pr.START_HISTORY))
    squads = defaultdict(lambda: deque(maxlen=pr.START_HISTORY))
    shapes = defaultdict(lambda: deque(maxlen=pr.PREDICT_MATCHES))
    seen, last_team, last_start = defaultdict(Seen), {}, {}
    for (k, f), sides in data["games"].items():
        if k >= end:
            break
        for t, xi in sides.items():
            starters = frozenset(p for p, v in xi.items() if v[1])
            hist = list(log[t])
            if k < start or len(starters) != 11 or not hist:
                continue
            pool = [p for p in {p for _, x, _ in hist for p in x} if last_team.get(p) == t]
            role = {}
            for p in pool:
                seen[p].expire(k)
                role[p] = seen[p].position()
            raw = {p: pr.start_probability(pr.start_features(hist, p, k)) for p in pool if role[p]}
            chance = dict(raw)         # production's: without the matches missed through a ban (MC-0142)
            for p in raw:
                kept = pr.clear_history(hist, p, data["banned"])
                if len(kept) < len(hist):
                    chance[p] = pr.start_probability(pr.start_features(kept, p, k))
            if not chance:
                continue
            shape = pr.likely_formation(list(shapes[t]))
            places = Counter(ROLE_CODE[pr.role_group(s)] for s in pr.formation_slots(shape) or ())
            cal = data["calendar"].get(t, [])
            i, j = bisect_left(cal, (k, False)), bisect_right(cal, (k, True))
            before, after = cal[i - 1] if i else (None, False), cal[j] if j < len(cal) else (None, False)
            ks = data["cups"].get(t, [])
            c = bisect_left(ks, k, key=lambda x: x[0])
            rows = rest_features(hist, list(squads[t]), ks[max(0, c - 8):c], (*before, *after), k, chance, role,
                                 data["born"], places)
            out = data["injured"].get((f, t), ())
            yield {"fixture": f, "team": t, "kickoff": k, "starters": starters, "shape": shape, "chance": chance,
                   "raw": raw, "role": role, "rows": rows, "free": [p for p in chance if p not in out],
                   "gone": [p for p in chance if p in out], "seen": seen, "last_start": last_start,
                   "rest": next(iter(rows.values()))[REST_AT]}
        for t, xi in sides.items():
            for p, (m, s, broad, role) in xi.items():
                if m:
                    seen[p].add(k, role, broad)
                    last_team[p] = t
                if s and role:
                    last_start[p] = role
            log[t].append((k, {p: (v[0], v[1]) for p, v in xi.items() if v[0] or v[1]},
                           frozenset(data["injured"].get((f, t), ()))))
            squads[t].append(frozenset(xi))
            if (f, t) in data["formations"]:
                shapes[t].append(data["formations"][(f, t)])


def table(data, start, end):
    """(X, y, match number, kickoff) over the available candidates."""
    xs, ys, gs, ks = [], [], [], []
    for g, m in enumerate(replay(data, start, end)):
        if not m["free"]:
            continue
        xs.append(np.array([m["rows"][p] for p in m["free"]], dtype=np.float32))
        ys += [p in m["starters"] for p in m["free"]]
        gs += [g] * len(m["free"])
        ks += [m["kickoff"].timestamp()] * len(m["free"])
    return np.concatenate(xs), np.array(ys, dtype=np.float32), np.array(gs), np.array(ks)


# ---- models

def fit_trees(x, y, columns, settings=TREES, seed=SEED, progress=None):
    """Boosted trees of a fixed depth for the log loss, on binned features: plain lists out."""
    s, rng = settings, np.random.default_rng(seed)
    cuts = []
    binned = np.empty((len(columns), len(y)), dtype=np.uint8)
    for i, c in enumerate(columns):
        v = np.unique(x[:, c]).astype(np.float64)
        cut = (v[:-1] + v[1:]) / 2 if len(v) > 1 else v
        if len(cut) > s["bins"]:
            q = np.unique(np.quantile(x[:, c], np.linspace(0, 1, s["bins"] + 1)[1:-1], method="nearest"))
            cut = cut[np.unique(np.minimum(np.searchsorted(v, q), len(cut) - 1))]
        cuts.append(cut)
        binned[i] = np.searchsorted(cut, x[:, c], side="left")
    size, depth = s["bins"] + 1, s["depth"]
    base = float(np.log(y.mean() / (1 - y.mean())))
    z, trees, everyone_ = np.full(len(y), base), [], np.arange(len(y))
    for r in range(s["rounds"]):
        p = 1 / (1 + np.exp(-z))
        keep = np.flatnonzero(rng.random(len(y)) < s["rows"])
        g, h = (y - p)[keep], (p * (1 - p))[keep]
        cols = np.sort(rng.choice(len(columns), max(1, int(len(columns) * s["columns"])), replace=False))
        node = np.zeros(len(keep), dtype=np.int64)
        feature, cut, at = [0] * (2 ** depth - 1), [1e9] * (2 ** depth - 1), [(0, 255)] * (2 ** depth - 1)
        sub = {int(i): binned[i][keep] for i in cols}
        for level in range(depth):
            n = 2 ** level
            best, pick = [0.0] * n, [None] * n
            for i, bins in sub.items():
                key = node * size + bins
                gl = np.bincount(key, g, n * size).reshape(n, size).cumsum(1)
                hl = np.bincount(key, h, n * size).reshape(n, size).cumsum(1)
                gt, ht = gl[:, -1:], hl[:, -1:]
                gr, hr = gt - gl, ht - hl
                gain = gl ** 2 / (hl + s["l2"]) + gr ** 2 / (hr + s["l2"]) - gt ** 2 / (ht + s["l2"])
                gain[(hl < s["min_hessian"]) | (hr < s["min_hessian"])] = 0
                for q, b in enumerate(gain.argmax(1)):
                    if gain[q, b] > best[q] + 1e-9:
                        best[q], pick[q] = float(gain[q, b]), (i, int(b))
            go = np.zeros(len(keep), dtype=np.int64)
            for q in range(n):
                if pick[q]:
                    i, b = pick[q]
                    spot = n - 1 + q
                    feature[spot], cut[spot], at[spot] = int(columns[i]), float(cuts[i][b]), pick[q]
                    mine = node == q
                    go[mine] = sub[i][mine] > b
            node = 2 * node + go
        gs, hs = np.bincount(node, g, 2 ** depth), np.bincount(node, h, 2 ** depth)
        leaves = s["rate"] * gs / (hs + s["l2"])
        full = np.zeros(len(y), dtype=np.int64)
        which, bins = np.array([a for a, _ in at]), np.array([b for _, b in at])
        for _ in range(depth):
            full = 2 * full + 1 + (binned[which[full], everyone_] > bins[full])
        z += leaves[full - (2 ** depth - 1)]
        trees.append([feature, cut, [float(v) for v in leaves]])
        if progress:
            progress(r, trees, base)
    return {"kind": "trees", "base": base, "depth": depth, "trees": trees}


def trees_many(model, x):
    """tree_logit over the rows of x."""
    z, inner = np.full(len(x), model["base"]), 2 ** model["depth"] - 1
    x, rows = np.asarray(x, dtype=np.float64), np.arange(len(x))
    for f, c, leaves in model.setdefault("_a", [tuple(map(np.array, t)) for t in model["trees"]]):
        i = np.zeros(len(x), dtype=np.int64)
        for _ in range(model["depth"]):
            i = 2 * i + 1 + (x[rows, f[i]] > c[i])
        z += leaves[i - inner]
    return z


def terms_many(x, use):
    x = np.asarray(x, dtype=np.float64)
    chance = np.clip(x[:, 0], 0.001, 0.999)
    rows = np.column_stack([np.log(chance / (1 - chance))] + [x[:, i] * s for i, s in use])
    tight = np.clip((6.0 - x[:, REST_AT]) / 3.0, 0, 1)[:, None]
    roles = np.column_stack([x[:, ROLE_AT] == c for c in (0, 1, 2, 4, 5)]).astype(float)
    return np.hstack([rows, tight, tight * rows, roles, tight * roles])


def fit_logistic(x, y, names):
    use = used(names)
    f = np.hstack([np.ones((len(x), 1)), terms_many(x, use)])
    w = np.zeros(f.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(f @ w, -30, 30)))
        step = np.linalg.solve((f * (p * (1 - p))[:, None]).T @ f + 10 * np.eye(len(w)), f.T @ (y - p) - 10 * w)
        w += step
        if np.abs(step).max() < 1e-7:
            break
    return {"kind": "logistic", "use": use, "weights": [float(v) for v in w]}


def fit_arm(arm, x, y):
    kind, names = ARMS[arm]
    return fit_logistic(x, y, names) if kind == "logistic" else fit_trees(x, y, [FEATURES.index(n) for n in names])


def chances(model, x):
    x = np.asarray(x, dtype=np.float64).reshape(-1, len(FEATURES))
    if model is None:
        return x[:, 0]
    z = trees_many(model, x) if model["kind"] == "trees" else np.hstack(
        [np.ones((len(x), 1)), terms_many(x, model["use"])]) @ np.array(model["weights"])
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


# ---- scoring

def picked(m, chance, cover):
    """Production's own pick from every candidate's own chance, missing players included: (available
    candidates, eleven), each with the chance picked by. cover: the constants of its step that shares
    out missing players' places (pr.cover_chances), or None to leave the step out."""
    saved = pr.COVER, pr.COVER_FIT, pr.COVER_TOTAL
    pr.COVER = cover is not None
    if cover:
        pr.COVER_FIT, pr.COVER_TOTAL = tuple(cover["fit"]), {"OUT": cover["OUT"], "GK": cover["GK"]}
    try:
        _, scored, xi = pr._pick_lineup(
            Counter(chance), set(m["gone"]), lambda p, _: ((0.0, 0.0), m["role"][p], 0), m["kickoff"], m["shape"],
            lambda p: m["seen"][p].roles, True, m["last_start"].get)
    finally:
        pr.COVER, pr.COVER_FIT, pr.COVER_TOTAL = saved
    return scored, xi


def score(m, chance, cover):
    """(correct starters, summed log loss, keeper right, correct starters its own chances expect)."""
    scored, xi = picked(m, chance, cover)
    keeper = next((x[0] for x in xi if x[1] == "GK"), None)
    if len(xi) != 11 or keeper is None:
        return None
    s, final = m["starters"], {x[0]: x[3] for x in scored}
    loss = -sum(math.log(max(1e-12, c if p in s else 1 - c)) for p, c in final.items())
    return sum(x[0] in s for x in xi), loss, float(keeper in s), sum(final[x[0]] for x in xi)


RELEASED = {"fit": list(pr.COVER_FIT), **pr.COVER_TOTAL}


def cover_rows(m, chance):
    """{available outfielder: what he inherits from the missing}, as pr.cover_chances works it out."""
    def shares(p):
        r = +m["seen"][p].roles or Counter({m["role"][p]: 1})
        n = sum(r.values())
        return [(a, b / n) for a, b in r.items()]
    outs = [p for p in m["free"] if m["role"][p] != "GK"]
    v = dict.fromkeys(outs, 0.0)
    gone = [q for q in m["gone"] if m["role"][q] != "GK" and chance[q] >= 0.02]
    mine = {p: shares(p) for p in outs} if gone else {}
    for q in gone:
        theirs = shares(q)
        part = {p: chance[p] * (1 - chance[p]) * sum(a * b * pr.role_fit(r, t) for r, a in mine[p] for t, b in theirs)
                for p in outs}
        total = sum(part.values())
        if total > 0:
            for p in outs:
                v[p] += chance[q] * part[p] / total
    return v


def logit(p):
    p = min(max(p, 0.001), 0.999)
    return math.log(p / (1 - p))


def fit_cover(parts):
    """a, b, c and the two totals of the cover step, on training rows."""
    f = np.array([r for x, _, _, _ in parts for r in x])
    y = np.array([v for _, ys, _, _ in parts for v in ys], dtype=float)
    w = np.array([0.0, 1.0, 0.0])
    for _ in range(25):
        p = 1 / (1 + np.exp(-np.clip(f @ w, -30, 30)))
        step = np.linalg.solve((f * (p * (1 - p))[:, None]).T @ f + 1e-9 * np.eye(3), f.T @ (y - p))
        w += step
        if np.abs(step).max() < 1e-8:
            break
    return {"fit": w.tolist(), "OUT": float(np.mean([a for _, _, a, _ in parts])),
            "GK": float(np.mean([b for _, _, _, b in parts]))}


def everyone(m, model):
    """{player: chance} for the whole pool, missing players included."""
    if model is None:
        return dict(m["chance"])
    ps = list(m["chance"])
    return dict(zip(ps, chances(model, [m["rows"][p] for p in ps]).tolist()))


def bootstrap(rows):
    """[(kickoff, difference, count)] -> its mean and 95% interval over whole UTC ISO weeks."""
    weeks = defaultdict(lambda: [0.0, 0])
    for k, d, n in rows:
        w = weeks[tuple(k.astimezone(UTC).isocalendar()[:2])]
        w[0] += d
        w[1] += n
    groups, rng, draws = list(weeks.values()), random.Random(SEED), []
    for _ in range(DRAWS):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        draws.append(sum(g[0] for g in pick) / sum(g[1] for g in pick))
    draws.sort()
    return {"mean": sum(r[1] for r in rows) / sum(r[2] for r in rows),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups)}


def compare(rows, a="production", b="new"):
    """rows: [{kickoff, rest, league, n, name: score}] -> the measures of DESIGN.md."""
    if not rows:
        return {"team_matches": 0}

    def both(value, per=lambda r: 1):
        n = sum(map(per, rows))
        return {a: sum(value(r[a]) for r in rows) / n, b: sum(value(r[b]) for r in rows) / n,
                **bootstrap([(r["kickoff"], value(r[b]) - value(r[a]), per(r)) for r in rows])}
    return {"team_matches": len(rows), "correct": both(lambda s: s[0]), "log_loss": both(lambda s: s[1], lambda r: r["n"]),
            "keeper": both(lambda s: s[2]), "six_or_fewer": both(lambda s: float(s[0] <= 6)),
            "expected_by_its_own_chances": both(lambda s: s[3])}


def fit_covers(data, models):
    """The cover step's constants for each model, fitted on the training period."""
    parts = {name: [] for name in models}
    for m in replay(data, START, VAL0):
        keepers = sum(p in m["starters"] for p in m["free"] if m["role"][p] == "GK")
        for name, model in models.items():
            whole = everyone(m, model)
            v = cover_rows(m, whole)
            right = [p in m["starters"] for p in v]
            parts[name].append(([(1.0, logit(whole[p]), v[p]) for p in v], right, sum(right), keepers))
    return {name: fit_cover(ps) for name, ps in parts.items()}


def evaluate(data, start, end, models, covers, bare=False):
    """One replay of the period: every model's score on each team-match they all fill an eleven for.
    bare adds each without the cover step; production's is then the model before MC-0142."""
    rows = []
    for m in replay(data, start, end):
        row = {"kickoff": m["kickoff"], "rest": m["rest"], "league": data["league"].get(m["fixture"]), "n": len(m["free"])}
        got = {}
        for name, model in models.items():
            whole = everyone(m, model)
            got[name] = score(m, whole, covers[name])
            if bare:
                got["bare_" + name] = score(m, whole if model else m["raw"], None)
        if all(got.values()):
            rows.append({**row, **got})
    return rows


def main():
    generated = datetime.now(UTC).isoformat()
    data = load()
    x, y, *_ = table(data, START, VAL0)
    models = {arm: fit_arm(arm, x, y) for arm in ARMS}
    train_rows = len(y)
    del x, y
    covers = {"production": RELEASED, **fit_covers(data, models)}
    val = evaluate(data, VAL0, TEST0, {"production": None, **models}, covers)
    validation = {name: {"correct": float(np.mean([r[name][0] for r in val])),
                         "short_rest": float(np.mean([r[name][0] for r in val if r["rest"] <= SHORT_DAYS])),
                         "log_loss": sum(r[name][1] for r in val) / sum(r["n"] for r in val)}
                  for name in ("production", *ARMS)}
    chosen = next(iter(ARMS))
    for arm in ARMS:
        if validation[arm]["correct"] > validation[chosen]["correct"] + TIE:
            chosen = arm
    (HERE / "model.json").write_text(json.dumps(
        {"arm": chosen, "features": FEATURES, "model": {k: v for k, v in models[chosen].items() if k != "_a"},
         "cover": covers[chosen]}, separators=(",", ":")) + "\n")
    test = evaluate(data, TEST0, END, {"production": None, "new": models[chosen]},
                    {"production": RELEASED, "new": covers[chosen]}, bare=True)
    short = [r for r in test if r["rest"] <= SHORT_DAYS]
    whole_test = compare(test)
    c = whole_test["correct"]
    out = {
        "generated_at": generated, "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": data["sha256"], "environment": data["environment"], "extracted_at": data["extracted_at"],
        "rows_train": train_rows, "validation": {"team_matches": len(val), **validation}, "chosen": chosen, "covers": covers,
        "test": {
            "all": whole_test, "short_rest": compare(short),
            "longer_rest": compare([r for r in test if r["rest"] > SHORT_DAYS]),
            "england": {name: compare([r for r in test if r["league"] == lg]) for lg, name in ENGLAND.items()},
            "england_short_rest": {name: compare([r for r in short if r["league"] == lg]) for lg, name in ENGLAND.items()},
            "christmas": compare([r for r in test if (r["kickoff"].month, r["kickoff"].day) >= (12, 20)
                                  or (r["kickoff"].month, r["kickoff"].day) <= (1, 6)]),
            "without_cover": {"all": compare(test, "bare_production", "bare_new"),
                              "short_rest": compare(short, "bare_production", "bare_new")}},
        "summary": {
            "metric": "accuracy", "evaluation": "backtest", "unseen": "partly",
            "label": f"Share of the predicted XI who started, all league team-matches, {TEST0:%Y-%m-%d} to {END:%Y-%m-%d}: "
                     f"chance of starting from {chosen} (chosen on 2023/24) against production, identical team-matches",
            "n": len(test), "baseline": c["production"] / 11, "after": c["new"] / 11,
            "delta": c["new"] / 11 - c["production"] / 11, "interval": [v / 11 for v in c["ci95"]],
            "passes": c["ci95"][0] > 0}}
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    extract() if sys.argv[1:] == ["extract"] else main()
