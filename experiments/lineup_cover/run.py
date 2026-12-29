"""Line-up cover (DESIGN.md): the evaluator, written and committed before its results were read.

One run of player_ratings.compute_player_ratings with the writers stubbed; _pick_lineup and
start_features are wrapped to record what each eleven was picked from, and answer as production.

    python scripts/environment.py production
    python experiments/lineup_cover/run.py
"""
import inspect
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from thecornerfc import config  # noqa: E402
from thecornerfc.evidence import lineup_snapshots  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
TRAIN0, VAL0, TEST0 = (datetime(y, 7, 1, tzinfo=UTC) for y in (2021, 2023, 2024))
SEED, DRAWS = 20261229, 2000
HISTORIES = {"none": 0, "ban": 1, "any": 2}
ARMS = {"ban": ("ban", None), "any": ("any", None), "total": ("none", "total"),
        "cover": ("none", "cover"), "cover_ban": ("ban", "cover"), "cover_any": ("any", "cover")}
fit_of = lru_cache(maxsize=None)(pr.role_fit)

BANS, LISTED = set(), set()      # (kickoff, player): on that match's injury list for a card; for anything
OTHER = {}                       # (player, kickoff): (chance with history `ban`, with `any`), where either differs
RECORDS = {}                     # (kickoff, frozenset(production's eleven)) -> what it was picked from
_pick, _features = pr._pick_lineup, pr.start_features


def _wrapped_features(history, player, kickoff):
    got = _features(history, player, kickoff)
    if kickoff >= TRAIN0:
        alt = []
        for listed in (BANS, LISTED):
            kept = [h for h in history if player in h[1] or (h[0], player) not in listed]
            alt.append(_features(kept, player, kickoff) if kept and len(kept) < len(history) else got)
        if alt[0] != got or alt[1] != got:
            OTHER[(player, kickoff)] = tuple(pr.start_probability(a) for a in alt)
    return got


def _roles(roles_of, p, pos):
    r = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
    n = sum(r.values())
    return tuple(sorted((k, v / n) for k, v in r.items()))


def _wrapped_pick(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of=None):
    got = _pick(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of)
    _, scored, predicted = got
    if kickoff and kickoff >= TRAIN0 and len(predicted) == 11:
        def row(p, pos, w):
            alt = OTHER.get((p, kickoff), (w, w))
            return (p, pos, (w, *alt), _roles(roles_of, p, pos), dict(+roles_of(p)), last_role_of(p))
        gone = []
        for p in out & set(weight):
            s, pos, _ = raw_score(p, kickoff)
            if s is not None and pos != "GK" and weight[p] >= 0.02:
                gone.append(row(p, pos, weight[p]))
        RECORDS[(kickoff, frozenset(x[0] for x in predicted))] = (
            formation, [row(p, pos, w) for p, pos, _, w in scored], gone)
    return got


def replay(conn):
    got, names = {}, inspect.signature(pr._write)
    saved = pr._write, lineup_snapshots.capture_predictions
    pr._write = lambda *a, **k: got.update(names.bind(*a, **k).arguments)
    lineup_snapshots.capture_predictions = lambda *a, **k: None
    pr._pick_lineup, pr.start_features = _wrapped_pick, _wrapped_features
    try:
        pr.compute_player_ratings(conn)
    finally:
        pr._write, lineup_snapshots.capture_predictions = saved
        pr._pick_lineup, pr.start_features = _pick, _features
        conn.rollback()
    return got["history"]


def logit(p):
    p = min(max(p, 0.001), 0.999)
    return math.log(p / (1 - p))


def expit(z):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def inherited(cands, gone, h):
    """V for each available outfielder: the missing ones' chances, shared by fit x p(1 - p)."""
    v = [0.0] * len(cands)
    for _, _, ps, theirs, *_ in gone:
        share = [c[2][h] * (1 - c[2][h]) * sum(n * m * fit_of(r, s) for r, n in c[3] for s, m in theirs) for c in cands]
        total = sum(share)
        if total > 0:
            for i, s in enumerate(share):
                v[i] += ps[h] * s / total
    return v


def shifted(zs, target):
    """The chances from log-odds zs after one equal shift that makes them add up to target."""
    if not zs:
        return []
    target, d = min(target, 0.97 * len(zs)), 0.0
    for _ in range(30):
        ps = [expit(z + d) for z in zs]
        slope = sum(p * (1 - p) for p in ps)
        step = max(-2.0, min(2.0, (target - sum(ps)) / max(slope, 1e-9)))
        d += step
        if abs(step) < 1e-6:
            break
    return [expit(z + d) for z in zs]


def solve(a, b):
    n = len(b)
    m = [r[:] + [b[i]] for i, r in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit(rows):
    """a, b, c by Newton's method; rows: [((1, logit p, V), started)]."""
    w = [0.0, 1.0, 0.0]
    for _ in range(25):
        g, hess = [0.0] * 3, [[1e-9 * (i == j) for j in range(3)] for i in range(3)]
        for x, y in rows:
            p = expit(sum(a * b for a, b in zip(w, x)))
            for i in range(3):
                g[i] += (y - p) * x[i]
                for j in range(3):
                    hess[i][j] += p * (1 - p) * x[i] * x[j]
        step = solve(hess, g)
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-7:
            break
    return w


def chances(rec, arm, fitted):
    """{player: chance} for an arm; None is production."""
    _, cands, gone = rec
    if arm is None:
        return {c[0]: c[2][0] for c in cands}
    history, how = ARMS[arm]
    h = HISTORIES[history]
    if how is None:
        return {c[0]: c[2][h] for c in cands}
    outs, keepers = [c for c in cands if c[1] != "GK"], [c for c in cands if c[1] == "GK"]
    zs = [logit(c[2][h]) for c in outs]
    if how == "cover":
        a, b, k = fitted["abc"][history]
        zs = [a + b * z + k * v for z, v in zip(zs, inherited(outs, gone, h))]
    got = dict(zip((c[0] for c in outs), shifted(zs, fitted["outfield"])))
    got.update(zip((c[0] for c in keepers), shifted([logit(c[2][h]) for c in keepers], fitted["keeper"])))
    return got


def eleven(rec, chance):
    formation, cands, _ = rec
    by = {c[0]: c for c in cands}
    _, _, xi = _pick(Counter(chance), set(), lambda p, _: ((0.0, 0.0), by[p][1], 0), None, formation,
                     lambda p: Counter(by[p][4]), True, lambda p: by[p][5])
    return {x[0] for x in xi}


def loss(chance, sheet):
    return [-math.log(max(1e-12, p if q in sheet else 1 - p)) for q, p in chance.items()]


def bootstrap(rows):
    """rows: [(kickoff, summed difference, count)] -> mean difference and its interval over UTC weeks."""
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
    return {"mean": sum(r[1] for r in rows) / sum(r[2] for r in rows), "n": sum(r[2] for r in rows),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups)}


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    if environment != "production":
        raise SystemExit(f"reads production, not {environment}")
    for k, p, reason, kind in conn.execute(
            """select f.kickoff, i.player_id, coalesce(i.reason, ''), coalesce(i.type, '') from injuries i
               join fixtures f using (fixture_id) where f.kickoff >= %s""", [datetime(2020, 7, 1, tzinfo=UTC)]):
        LISTED.add((k, p))
        if "card" in (reason + kind).lower() or "suspen" in (reason + kind).lower():
            BANS.add((k, p))
    sheets, about = defaultdict(set), {}
    for p, f, t, k, league in conn.execute(
            """select fp.player_id, f.fixture_id, fp.team_id, f.kickoff, f.league_id
               from fixture_players fp join fixtures f using (fixture_id)
               where fp.started and f.status_short = any(%s) and f.league_id = any(%s) and f.kickoff >= %s""",
            [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), TRAIN0]):
        sheets[(f, t)].add(p)
        about[f] = (k, league)
    conn.rollback()
    data = {"train": [], "validation": [], "test": []}
    for f, t, xi in replay(conn):
        sheet = sheets.get((f, t))
        if not sheet or len(sheet) != 11:
            continue
        k, league = about[f]
        rec = RECORDS.get((k, frozenset(p for p, _ in xi)))
        if rec:
            data["train" if k < VAL0 else "validation" if k < TEST0 else "test"].append((k, league, rec, sheet))
    conn.close()

    train = data["train"]
    starters = [(sum(1 for c in r[1] if c[1] != "GK" and c[0] in s), sum(1 for c in r[1] if c[1] == "GK" and c[0] in s))
                for _, _, r, s in train]
    fitted = {"outfield": sum(a for a, _ in starters) / len(train), "keeper": sum(b for _, b in starters) / len(train), "abc": {}}
    for history, h in HISTORIES.items():
        rows = []
        for _, _, (_, cands, gone), sheet in train:
            outs = [c for c in cands if c[1] != "GK"]
            rows.extend(((1.0, logit(c[2][h]), v), 1.0 if c[0] in sheet else 0.0) for c, v in zip(outs, inherited(outs, gone, h)))
        fitted["abc"][history] = fit(rows)

    def mean_loss(period, arm):
        got = [x for _, _, r, s in data[period] for x in loss(chances(r, arm, fitted), s)]
        return sum(got) / len(got)

    validation = {str(a or "production"): mean_loss("validation", a) for a in (None, *ARMS)}
    chosen = min(ARMS, key=lambda a: validation[a])
    test = data["test"]
    rows, bins, back = [], {m: defaultdict(lambda: [0, 0.0, 0]) for m in ("production", chosen)}, []
    same = 0
    for k, league, rec, sheet in test:
        old, new = chances(rec, None, fitted), chances(rec, chosen, fitted)
        lo, ln = loss(old, sheet), loss(new, sheet)
        xo, xn = eleven(rec, old), eleven(rec, new)
        same += xo == xn
        rows.append((k, league, sum(ln) - sum(lo), len(lo), len(xn & sheet) - len(xo & sheet), len(xo & sheet), len(xn & sheet),
                     sum(c[2][0] for c in rec[2]), sum(new[p] for p in xn), sum(old[p] for p in xo)))
        for name, ch in (("production", old), (chosen, new)):
            for p, v in ch.items():
                b = bins[name][min(9, int(v * 10))]
                b[0] += 1
                b[1] += v
                b[2] += p in sheet
        back.extend((old[c[0]], new[c[0]], c[0] in sheet) for c in rec[1] if abs(c[2][1] - c[2][0]) > 0.1)

    def group(rr):
        return {"team_matches": len(rr), "log_loss": bootstrap([(r[0], r[2], r[3]) for r in rr]),
                "correct_starters": {"production": sum(r[5] for r in rr) / len(rr), chosen: sum(r[6] for r in rr) / len(rr),
                                     **bootstrap([(r[0], r[4], 1) for r in rr])},
                "chance_sum_of_eleven": {"production": sum(r[9] for r in rr) / len(rr), chosen: sum(r[8] for r in rr) / len(rr)}}

    everyone = group(rows)
    ll, cs = everyone["log_loss"], everyone["correct_starters"]
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(), "code": "experiments/lineup_cover/run.py",
           "team_matches": {k: len(v) for k, v in data.items()}, "fitted": fitted, "validation_log_loss": validation,
           "chosen_on_validation": chosen, "test_log_loss": {str(a or "production"): mean_loss("test", a) for a in (None, *ARMS)},
           "test": everyone, "same_eleven": same,
           "passes": ll["ci95"][1] < 0 and cs["mean"] >= 0,
           "two_or_more_missing": group([r for r in rows if r[7] >= 2]), "premier_league": group([r for r in rows if r[1] == 39]),
           "back_from_ban": {"n": len(back), "production": sum(b[0] for b in back) / len(back),
                             chosen: sum(b[1] for b in back) / len(back), "started": sum(b[2] for b in back) / len(back)},
           "calibration": {m: [[n, s / n, y / n] for _, (n, s, y) in sorted(b.items())] for m, b in bins.items()}}
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
