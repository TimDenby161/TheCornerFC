"""Line-up swap (DESIGN.md): the evaluator, written and committed before its results were read.

One run of player_ratings.compute_player_ratings with the writers stubbed. Where MC-0066's swap acts,
the eleven is picked a second time with the arm's swap in its place; production's answer is returned.

    python scripts/environment.py production
    python experiments/lineup_swap/run.py
"""
import inspect
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from thecornerfc import config  # noqa: E402
from thecornerfc.evidence import lineup_snapshots  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
START, TEST_START = datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC)
SEED, DRAWS = 20261229, 2000


# arm: what fit counts beside chance when choosing who makes way
ARMS = {"least": 1.0, "some_fit": 0.3, "chance": 1e-3}
weight_of_fit = ARMS["least"]


def swap_least_needed(predicted, scored, roles_of, last_role_of):
    """_swap_misfits, with the least needed outfielder making way (DESIGN.md)."""
    def fit(x):
        return pr._fit(x[0], x[1], x[4], roles_of)

    def wrong(eleven):
        return [x[4] for x in eleven if x[4] != "GK" and fit(x) < pr.MISFIT_MIN]
    slots, best = [x[4] for x in predicted], list(predicted)
    while wrong(best):
        picked, options = {x[0] for x in best}, []
        for slot in dict.fromkeys(wrong(best)):
            new = next((c for c in scored if c[0] not in picked and c[1] != "GK"
                        and pr._fit(c[0], c[1], slot, roles_of) >= pr.MISFIT_MIN), None)
            if not new:
                continue
            for i, x in enumerate(best):
                if x[4] == "GK":
                    continue
                got = pr._place_best(best[:i] + [(*new, x[4])] + best[i + 1:], slots, roles_of, last_role_of)
                if got and len(wrong(got)) < len(wrong(best)):
                    options.append((-len(wrong(got)), sum(y[3] + weight_of_fit * fit(y) for y in got), -len(options), got))
        if not options:
            break
        best = max(options, key=lambda o: o[:3])[3]
    return best


ALT = {}                   # (kickoff, frozenset(production's eleven)) -> {arm or production: {player: slot}}
_pick, _swap = pr._pick_lineup, pr._swap_misfits
_acted = []


def _watched(predicted, scored, roles_of, last_role_of):
    got = _swap(predicted, scored, roles_of, last_role_of)
    if {x[0] for x in got} != {x[0] for x in predicted}:
        _acted.append(True)
    return got


def _wrapped(*a, **k):
    global weight_of_fit
    _acted.clear()
    got = _pick(*a, **k)
    if _acted:
        alt = {"production": {x[0]: x[4] for x in got[2]}}
        pr._swap_misfits = swap_least_needed
        try:
            for arm, w in ARMS.items():
                weight_of_fit = w
                alt[arm] = {x[0]: x[4] for x in _pick(*a, **k)[2]}
        finally:
            pr._swap_misfits = _watched
        if any(alt[arm] != alt["production"] for arm in ARMS):
            ALT[(a[3], frozenset(alt["production"]))] = alt
    return got


def replay(conn):
    got, names = {}, inspect.signature(pr._write)
    saved = pr._write, lineup_snapshots.capture_predictions
    pr._write = lambda *a, **k: got.update(names.bind(*a, **k).arguments)
    lineup_snapshots.capture_predictions = lambda *a, **k: None
    pr._pick_lineup, pr._swap_misfits = _wrapped, _watched
    try:
        pr.compute_player_ratings(conn)
    finally:
        pr._write, lineup_snapshots.capture_predictions = saved
        pr._pick_lineup, pr._swap_misfits = _pick, _swap
        conn.rollback()
    return got["history"]


def bootstrap(diffs):
    weeks = defaultdict(list)
    for k, d in diffs:
        weeks[tuple(k.astimezone(UTC).isocalendar()[:2])].append(d)
    groups, rng, draws = list(weeks.values()), random.Random(SEED), []
    for _ in range(DRAWS):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        draws.append(sum(map(sum, pick)) / sum(map(len, pick)))
    draws.sort()
    return {"mean": sum(d for _, d in diffs) / len(diffs), "n": len(diffs),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups)}


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    if environment != "production":
        raise SystemExit(f"reads production, not {environment}")
    actual, kickoff_of = defaultdict(dict), {}
    for p, k, role, f, t in conn.execute(
            """select fp.player_id, f.kickoff, fp.role, f.fixture_id, fp.team_id
               from fixture_players fp join fixtures f using (fixture_id)
               where fp.started and fp.role is not null and f.status_short = any(%s)
                 and f.league_id = any(%s) and f.kickoff >= %s""",
            [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), START]):
        actual[(f, t)][p] = role
        kickoff_of[f] = k
    conn.rollback()
    history = replay(conn)

    def group(r):
        return pr.role_group(r) or r

    def score(xi, sheet):
        return (sum(1 for p in xi if p in sheet),
                sum(1 for p, r in xi.items() if p in sheet and group(r) == group(sheet[p])))
    total, rows = Counter(), defaultdict(list)
    for f, t, xi in history:
        sheet = actual.get((f, t))
        if not sheet or len(sheet) != 11:
            continue
        k = kickoff_of[f]
        period = "validation" if k < TEST_START else "test"
        total[period] += 1
        alt = ALT.get((k, frozenset(p for p, _ in xi)))
        if alt:
            rows[period].append((k, {a: score(x, sheet) for a, x in alt.items()}, {a for a in ARMS if alt[a] != alt["production"]}))
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(),
           "code": "experiments/lineup_swap/run.py", "team_matches": dict(total)}
    for period in ("validation", "test"):
        out[period] = {}
        for arm in ARMS:
            rr = [r for r in rows[period] if arm in r[2]]
            out[period][arm] = {"changed": len(rr), **{
                name: {"production": sum(r[1]["production"][i] for r in rr) / len(rr), arm: sum(r[1][arm][i] for r in rr) / len(rr),
                       **bootstrap([(r[0], r[1][arm][i] - r[1]["production"][i]) for r in rr])}
                for i, name in enumerate(("right_starters", "right_place"))}} if rr else {"changed": 0}
    # the extra right starters in all, as the arms change different elevens
    chosen = max(ARMS, key=lambda a: sum(r[1][a][0] - r[1]["production"][0] for r in rows["validation"]))
    out["chosen_on_validation"] = chosen
    t = out["test"][chosen]
    out["passes"] = bool(t["changed"]) and t["right_starters"]["ci95"][0] > 0 and t["right_place"]["mean"] >= 0
    now = datetime.now(UTC)
    coming = [(k, (a["production"], a[chosen])) for (k, _), a in ALT.items() if k and k > now and a[chosen] != a["production"]]
    out["upcoming_changed"] = len(coming)
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))
    ids = {p for _, a in coming for xi in a for p in xi}
    names = dict(conn.execute("select player_id, name from players where player_id = any(%s)", [list(ids)]).fetchall())
    for k, (was, new) in sorted(coming, key=lambda x: x[0])[:40]:
        print(k.date(), "| out", [f"{names[p]} {was[p]}" for p in was.keys() - new.keys()],
              "in", [f"{names[p]} {new[p]}" for p in new.keys() - was.keys()],
              "moved", [f"{names[p]} {was[p]}>{new[p]}" for p in was.keys() & new.keys() if was[p] != new[p]])
    conn.rollback()


if __name__ == "__main__":
    main()
