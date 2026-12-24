"""Line-up striker (DESIGN.md): the evaluator, written and committed before its results were read.

One read-only extract of recorded starters, one run of player_ratings.compute_player_ratings with
the writers stubbed and _pick_lineup wrapped: it returns production's answer unchanged and also
works out each arm's eleven. Names of upcoming elevens are printed, never saved.

    python scripts/environment.py production
    python experiments/lineup_striker/run.py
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
VALIDATION = (datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST_START = datetime(2024, 7, 1, tzinfo=UTC)
SEED, DRAWS = 20261224, 2000
STRIKER_MIN_CHANCE = 0.05
ARMS = ("swap_slot", "swap_least")


def is_striker(p, pos, roles_of, last_role_of):
    roles = +roles_of(p)
    last = last_role_of(p) if last_role_of else None
    return roles["ST"] > 0 or last == "ST" or (not roles and not last and pos == "ST")


def place(eleven, slots, roles_of, last_role_of):
    """(placed eleven, total fit), as _place_best but with strikers first in the striker slots;
    None if anyone is left in a slot he doesn't fit."""
    fit, cost = [], []
    for p, pos, s, m, _ in eleven:
        played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
        last = last_role_of(p) if last_role_of else None
        if last:
            played = played + Counter({last: sum(played.values())})
        total = sum(played.values())
        row = [sum(n * pr.role_fit(r, slot) for r, n in played.items()) / total for slot in slots]
        striker = is_striker(p, pos, roles_of, last_role_of)
        fit.append(row)
        cost.append([-(f + 1e-3 * m * f) + (100 if slot == "ST" and not striker else 0)
                     for f, slot in zip(row, slots)])
    col = pr._assign(cost)
    if any(fit[i][j] <= 0 for i, j in enumerate(col)):
        return None
    return [(*x[:4], slots[j]) for x, j in zip(eleven, col)], sum(fit[i][j] for i, j in enumerate(col))


def with_striker(predicted, scored, roles_of, last_role_of, drop_least):
    """The placed eleven with strikers in the striker slots where the club has any."""
    striker = lambda x: is_striker(x[0], x[1], roles_of, last_role_of)
    if all(striker(x) for x in predicted if x[4] == "ST"):
        return predicted
    slots, out = [x[4] for x in predicted], list(predicted)
    picked = {x[0] for x in out}
    spare = [c for c in scored if c[0] not in picked and c[1] != "GK" and c[3] >= STRIKER_MIN_CHANCE and striker(c)]
    while sum(map(striker, out)) < slots.count("ST") and spare:
        new = (*spare.pop(0), "ST")
        leave = [i for i, x in enumerate(out) if x[4] != "GK" and not striker(x)
                 and (drop_least or x[4] == "ST")]
        options = []
        for i in leave:
            eleven = out[:i] + [new] + out[i + 1:]
            got = place(eleven, slots, roles_of, last_role_of)
            if got:
                chance = sum(x[3] for x in eleven)
                options.append((got[1] + chance if drop_least else chance, -i, got[0]))
        if not options:
            break
        out = max(options)[2]
    got = place(out, slots, roles_of, last_role_of)
    return got[0] if got else predicted


ALT = {}                   # (kickoff, frozenset(production's eleven)) -> {arm: {player: slot}}
_original = pr._pick_lineup


def _wrapped(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of=None):
    got = _original(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of)
    _, scored, predicted = got
    if len(predicted) == 11 and all(x[4] for x in predicted):
        before = {x[0]: x[4] for x in predicted}
        alt = {arm: {x[0]: x[4] for x in with_striker(predicted, scored, roles_of, last_role_of,
                                                      arm == "swap_least")} for arm in ARMS}
        if any(a != before for a in alt.values()):
            ALT[(kickoff, frozenset(before))] = {"production": before, **alt}
    return got


def replay(conn):
    got = {}
    names = inspect.signature(pr._write)
    saved = (pr._write, lineup_snapshots.capture_predictions, pr._pick_lineup)
    pr._write = lambda *a, **k: got.update(names.bind(*a, **k).arguments)
    lineup_snapshots.capture_predictions = lambda *a, **k: None
    pr._pick_lineup = _wrapped
    try:
        pr.compute_player_ratings(conn)
    finally:
        pr._write, lineup_snapshots.capture_predictions, pr._pick_lineup = saved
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
            [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), VALIDATION[0]]):
        actual[(f, t)][p] = role
        kickoff_of[f] = k
    conn.rollback()
    history = replay(conn)
    group = lambda r: pr.role_group(r) or r

    def score(roles, sheet):
        at_st = [p for p, r in roles.items() if r == "ST"]
        return (sum(1 for p, r in roles.items() if p in sheet and group(r) == group(sheet[p])),
                sum(1 for p in roles if p in sheet),
                sum(1 for p in at_st if sheet.get(p) == "ST") / len(at_st))

    total, rows = Counter(), []
    for f, t, xi in history:
        sheet = actual.get((f, t))
        if not sheet or len(sheet) != 11:
            continue
        k = kickoff_of[f]
        period = "validation" if k < VALIDATION[1] else "test"
        total[period] += 1
        alt = ALT.get((k, frozenset(p for p, _ in xi)))
        if alt:
            rows.append((k, period, {a: score(r, sheet) for a, r in alt.items()},
                         {a for a in ARMS if alt[a] != alt["production"]}))
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(),
           "code": "experiments/lineup_striker/run.py", "team_matches": dict(total)}
    for period in ("validation", "test"):
        out[period] = {}
        for arm in ARMS:
            rr = [r for r in rows if r[1] == period and arm in r[3]]
            out[period][arm] = {"changed": len(rr), **{
                name: {"production": sum(r[2]["production"][i] for r in rr) / len(rr),
                       **bootstrap([(r[0], r[2][arm][i] - r[2]["production"][i]) for r in rr])}
                for i, name in enumerate(("right_place", "right_starters", "striker_right"))}} if rr else {"changed": 0}
    v = out["validation"]
    fine = [a for a in ARMS if v[a]["right_starters"]["mean"] >= 0] or list(ARMS)
    chosen = max(fine, key=lambda a: v[a]["right_place"]["mean"])
    t = out["test"][chosen]
    out["chosen_on_validation"] = chosen
    out["passes"] = (t["right_place"]["mean"] > 0 and t["right_place"]["ci95"][0] > 0
                     and t["right_starters"]["mean"] >= 0)
    now = datetime.now(UTC)
    coming = [(k, a) for (k, _), a in ALT.items() if k > now and a[chosen] != a["production"]]
    out["upcoming_changed"] = len(coming)
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))
    ids = {p for _, a in coming for p in {*a["production"], *a[chosen]}}
    names = dict(conn.execute("select player_id, name from players where player_id = any(%s)", [list(ids)]).fetchall())
    for k, a in sorted(coming, key=lambda x: x[0])[:60]:
        was, new = a["production"], a[chosen]
        print(k.date(), "ST", [names[p] for p, r in was.items() if r == "ST"], "->",
              [names[p] for p, r in new.items() if r == "ST"], "| out", [names[p] for p in was.keys() - new.keys()],
              "in", [names[p] for p in new.keys() - was.keys()])
    conn.rollback()


if __name__ == "__main__":
    main()
