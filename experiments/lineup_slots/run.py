"""Line-up slots (DESIGN.md): the evaluator, written and committed before its results were read.

Who is picked doesn't change in any arm: the start model's eleven (production). Only how those
eleven are placed into the team's usual formation does.

1. One read-only extract: every recorded starter's role (fixture_players.role) with kickoff.
2. One run of player_ratings.compute_player_ratings on the read-only connection, writers stubbed
   (as experiments/lineup_accuracy), production settings. _pick_lineup is wrapped: it returns
   production's answer unchanged and, for the same eleven, also works out each arm's placement.
3. Scores every finished league team-match with 11 recorded starters: of the predicted eleven,
   how many started in the role group they were placed in (primary), and in the exact role.

    python scripts/environment.py production
    python experiments/lineup_slots/run.py
"""
import bisect
import inspect
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402
from scipy.optimize import linear_sum_assignment  # noqa: E402
from thecornerfc import config  # noqa: E402
from thecornerfc.evidence import lineup_snapshots  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
VALIDATION = (datetime(2023, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST_START = datetime(2024, 7, 1, tzinfo=UTC)
SEED, DRAWS = 20261214, 2000
MIN_GAIN = 0.05            # more players per team-match in the right role group
ARMS = ("production", "best_fit", "recent_role")
LAST_STARTS = {}           # player -> ([kickoff], [role]) of his starts, oldest first


def last_role(player, kickoff):
    ks, roles = LAST_STARTS.get(player, ((), ()))
    i = bisect.bisect_left(ks, kickoff)
    return roles[i - 1] if i else None


def place(eleven, slots, roles_of, kickoff, recent):
    """{player: slot} maximising the sum of role fit (chance x fit breaks ties), or None."""
    fit = np.zeros((len(eleven), len(slots)))
    for i, (p, pos, s, m, _) in enumerate(eleven):
        played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
        if recent and (r := last_role(p, kickoff)):
            played = played + Counter({r: sum(played.values())})    # his last start counts as much as the rest
        total = sum(played.values())
        for j, slot in enumerate(slots):
            fit[i, j] = sum(n * pr.role_fit(r, slot) for r, n in played.items()) / total
    weight = np.array([x[3] for x in eleven])[:, None]
    rows, cols = linear_sum_assignment(-(fit + 1e-3 * weight * fit))
    if (fit[rows, cols] <= 0).any():
        return None
    return {eleven[i][0]: slots[j] for i, j in zip(rows, cols)}


MATCHED = Counter()        # team-matches scored with an alternative placement, by period
ALT = {}                   # (kickoff, frozenset(eleven)) -> {arm: {player: slot}}
_original = pr._pick_lineup


def _wrapped(weight, out, raw_score, kickoff, formation, roles_of, start_model):
    got = _original(weight, out, raw_score, kickoff, formation, roles_of, start_model)
    predicted = got[2]
    slots = pr.formation_slots(formation) if formation else None
    if slots and len(predicted) == 11 and all(x[4] for x in predicted):
        ALT[(kickoff, frozenset(x[0] for x in predicted))] = {
            "best_fit": place(predicted, slots, roles_of, kickoff, False),
            "recent_role": place(predicted, slots, roles_of, kickoff, True)}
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


def week(k):
    return tuple(k.astimezone(UTC).isocalendar()[:2])


def bootstrap(diffs):
    weeks = defaultdict(list)
    for k, d in diffs:
        weeks[week(k)].append(d)
    groups = list(weeks.values())
    rng = random.Random(SEED)
    draws = []
    for _ in range(DRAWS):
        pick = [groups[rng.randrange(len(groups))] for _ in groups]
        draws.append(sum(sum(g) for g in pick) / sum(len(g) for g in pick))
    draws.sort()
    return {"mean": sum(d for _, d in diffs) / len(diffs),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups)}


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    starts = conn.execute(
        """select fp.player_id, f.kickoff, fp.role, f.fixture_id, fp.team_id, f.league_id
           from fixture_players fp join fixtures f using (fixture_id)
           where fp.started and fp.role is not null and f.status_short = any(%s)
           order by fp.player_id, f.kickoff""", [list(config.FINISHED_STATUSES)]).fetchall()
    conn.rollback()
    actual = defaultdict(dict)                 # (fixture, team) -> {player: role}
    kickoff_of = {}
    for p, k, role, f, t, lg in starts:
        LAST_STARTS.setdefault(p, ([], []))
        LAST_STARTS[p][0].append(k); LAST_STARTS[p][1].append(role)
        if lg in config.MATCH_PLAYER_LEAGUES:
            actual[(f, t)][p] = role; kickoff_of[f] = k
    history = replay(conn)
    group = lambda r: pr.role_group(r) or r
    rows = []                                  # (kickoff, period, {arm: (group right, role right)})
    for f, t, xi in history:
        sheet = actual.get((f, t))
        if f not in kickoff_of or not sheet or len(sheet) != 11:
            continue
        k = kickoff_of[f]
        period = "validation" if VALIDATION[0] <= k < VALIDATION[1] else "test" if k >= TEST_START else None
        if period is None:
            continue
        alt = ALT.get((k, frozenset(p for p, _ in xi)), {})
        MATCHED[period] += bool(alt)
        res = {}
        for arm in ARMS:
            roles = dict(xi)
            if arm != "production" and alt.get(arm):
                roles.update(alt[arm])
            res[arm] = (sum(1 for p, r in roles.items() if p in sheet and group(r) == group(sheet[p])),
                        sum(1 for p, r in roles.items() if p in sheet and r == sheet[p]))
        rows.append((k, period, res, sum(1 for p, _ in xi if p in sheet)))
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(),
           "code": "experiments/lineup_slots/run.py", "placed_alternatives": len(ALT), "matched": dict(MATCHED)}
    for period in ("validation", "test"):
        rr = [r for r in rows if r[1] == period]
        out[period] = {"team_matches": len(rr), "correct_starters_mean": sum(r[3] for r in rr) / len(rr),
                       **{arm: {"right_group_mean": sum(r[2][arm][0] for r in rr) / len(rr),
                                "right_role_mean": sum(r[2][arm][1] for r in rr) / len(rr)} for arm in ARMS}}
    chosen = max(ARMS[1:], key=lambda a: out["validation"][a]["right_group_mean"])
    test = [r for r in rows if r[1] == "test"]
    paired = bootstrap([(r[0], r[2][chosen][0] - r[2]["production"][0]) for r in test])
    out["chosen_on_validation"] = chosen
    out["test_paired_group"] = paired
    out["test_paired_role"] = bootstrap([(r[0], r[2][chosen][1] - r[2]["production"][1]) for r in test])
    out["other_arm_test_paired_group"] = bootstrap(
        [(r[0], r[2][a][0] - r[2]["production"][0]) for r in test for a in ARMS[1:] if a != chosen])
    out["passes"] = paired["mean"] >= MIN_GAIN and paired["ci95"][0] > 0
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps({k: out[k] for k in ("validation", "test", "chosen_on_validation", "test_paired_group", "passes")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
