"""Line-up red cards (DESIGN.md): the evaluator, written and committed before its results were read.

experiments/lineup_cover/run.py's replay and scoring, with more ways of reading a player's history.

    python scripts/environment.py production
    python experiments/lineup_red_card/run.py
"""
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
spec = importlib.util.spec_from_file_location("lineup_cover_run", HERE.parent / "lineup_cover" / "run.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
pr.COVER = False            # production's own pick, whatever this checkout holds
RED, KEEPERS = set(), set()      # (kickoff, player) sent off; players who are keepers
ARMS = ("full", "drop", "keepers")
base.HISTORIES = {"none": 0, "ban": 1, "full": 2, "drop": 3, "keepers": 4}
base.ARMS = {"cover_ban": ("ban", "cover"), **{a: (a, "cover") for a in ARMS}}


class Alternatives(dict):
    """base.OTHER: a player no history changes has his own chance in every one."""
    def get(self, key, default=None):
        return dict.get(self, key) or (default[0],) * 4


base.OTHER = Alternatives()


def stand_in(history, i, player):
    """A keeper other than player missed match i through a ban, having started his last free match."""
    k, _, out = history[i]
    for q in out:
        if q != player and q in KEEPERS and (k, q) in base.BANS:
            free = next((h for h in reversed(history[:i]) if (h[0], q) not in base.BANS), None)
            if free and free[1].get(q, (0, False))[1]:
                return True
    return False


def readings(history, player):
    """[ban, full, drop, keepers]: the history as each reads it (the same object where unchanged)."""
    ban = history
    if any(player not in h[1] and (h[0], player) in base.BANS for h in history):
        ban = [h for h in history if player in h[1] or (h[0], player) not in base.BANS] or history
    full = drop = ban
    if any((h[0], player) in RED for h in ban):
        full = [(h[0], {player: (90, True)}, h[2]) if (h[0], player) in RED and h[1].get(player, (0, False))[1] else h for h in ban]
        drop = [h for h in ban if (h[0], player) not in RED] or ban
    keepers = full
    if player in KEEPERS:
        gone = {history[i][0] for i in range(len(history)) if stand_in(history, i, player)}
        if gone:
            keepers = [h for h in full if h[0] not in gone] or full
    return ban, full, drop, keepers


def features(history, player, kickoff):
    got = base._features(history, player, kickoff)
    if kickoff >= base.TRAIN0:
        seen, ps = {id(history): pr.start_probability(got)}, []
        for h in readings(history, player):
            if id(h) not in seen:
                seen[id(h)] = pr.start_probability(base._features(h, player, kickoff))
            ps.append(seen[id(h)])
        if any(p != seen[id(history)] for p in ps):
            base.OTHER[(player, kickoff)] = tuple(ps)
    return got


base._wrapped_features = features


def fit(rows):
    """base.fit, the same Newton steps with numpy."""
    x, y = np.array([r[0] for r in rows]), np.array([r[1] for r in rows])
    w = np.array([0.0, 1.0, 0.0])
    for _ in range(25):
        p = 1 / (1 + np.exp(-np.clip(x @ w, -30, 30)))
        step = np.linalg.solve(x.T @ (x * (p * (1 - p))[:, None]) + 1e-9 * np.eye(3), x.T @ (y - p))
        w += step
        if np.abs(step).max() < 1e-7:
            break
    return [float(v) for v in w]


def main():
    conn = db.connect()
    conn.read_only = True
    environment = conn.execute("select site.environment()").fetchone()[0]
    if environment != "production":
        raise SystemExit(f"reads production, not {environment}")
    for k, p, words in conn.execute(
            """select f.kickoff, i.player_id, concat(i.reason, i.type) from injuries i
               join fixtures f using (fixture_id) where f.kickoff >= %s""", [datetime(2020, 7, 1, tzinfo=UTC)]):
        if "card" in words.lower() or "suspen" in words.lower():
            base.BANS.add((k, p))
    RED.update(conn.execute("""select f.kickoff, fp.player_id from fixture_players fp join fixtures f using (fixture_id)
                               where (fp.red_cards > 0 or fp.yellow_cards > 1) and f.kickoff >= %s""",
                            [datetime(2020, 7, 1, tzinfo=UTC)]).fetchall())
    KEEPERS.update(r[0] for r in conn.execute(
        "select player_id from fixture_players where position = 'G' and minutes > 0 group by player_id having count(*) > 0"))
    sheets, about = defaultdict(set), {}
    for p, f, t, k in conn.execute(
            """select fp.player_id, f.fixture_id, fp.team_id, f.kickoff from fixture_players fp join fixtures f using (fixture_id)
               where fp.started and f.status_short = any(%s) and f.league_id = any(%s) and f.kickoff >= %s""",
            [list(config.FINISHED_STATUSES), list(config.MATCH_PLAYER_LEAGUES), base.TRAIN0]):
        sheets[(f, t)].add(p)
        about[f] = k
    conn.rollback()
    data = {"train": [], "validation": [], "test": []}
    missed = defaultdict(list)            # team -> [(kickoff, fixture)] in order, to find the first match after a ban
    for f, t, xi in base.replay(conn):
        k, sheet = about.get(f), sheets.get((f, t))
        rec = k and base.RECORDS.get((k, frozenset(p for p, _ in xi)))
        if rec and sheet and len(sheet) == 11:
            data["train" if k < base.VAL0 else "validation" if k < base.TEST0 else "test"].append((k, t, rec, sheet))
            missed[t].append(k)
    conn.close()

    train = data["train"]
    fitted = {"abc": {}, "outfield": sum(sum(c[1] != "GK" and c[0] in s for c in r[1]) for *_, r, s in train) / len(train),
              "keeper": sum(sum(c[1] == "GK" and c[0] in s for c in r[1]) for *_, r, s in train) / len(train)}
    for history in ("ban", *ARMS):
        h, rows = base.HISTORIES[history], []
        for *_, (_, cands, gone), sheet in train:
            outs = [c for c in cands if c[1] != "GK"]
            rows.extend(((1.0, base.logit(c[2][h]), v), float(c[0] in sheet)) for c, v in zip(outs, base.inherited(outs, gone, h)))
        fitted["abc"][history] = fit(rows)

    names = (None, "cover_ban", *ARMS)

    def scored(period):
        """[(kickoff, team, record, sheet, {arm: chances}, touched players)]"""
        return [(k, t, r, s, {a: base.chances(r, a, fitted) for a in names},
                 {c[0] for c in r[1] if any(abs(c[2][h] - c[2][1]) > 0.01 for h in (2, 3, 4))}) for k, t, r, s in data[period]]

    def compare(rows, new, old, who):
        out = []
        for k, _, _, sheet, ch, touched in rows:
            ps = [p for p in ch[None] if who != "touched" or p in touched]
            if ps:
                out.append((k, sum(base.loss({p: ch[new][p] for p in ps}, sheet)) - sum(base.loss({p: ch[old][p] for p in ps}, sheet)), len(ps)))
        return base.bootstrap(out)

    def level(rows, arm, who):
        got = [x for _, _, _, sheet, ch, touched in rows
               for x in base.loss({p: v for p, v in ch[arm].items() if who != "touched" or p in touched}, sheet)]
        return sum(got) / len(got)

    val = scored("validation")
    validation = {str(a or "production"): level(val, a, "touched") for a in names}
    chosen = min(ARMS, key=lambda a: validation[a])
    test = scored("test")
    right = [(k, len(base.eleven(r, ch[chosen]) & s), len(base.eleven(r, ch[None]) & s)) for k, _, r, s, ch, _ in test]
    starters = {"production": sum(r[2] for r in right) / len(right), chosen: sum(r[1] for r in right) / len(right),
                **base.bootstrap([(r[0], r[1] - r[2], 1) for r in right])}
    back = {"all": [], "keepers": []}
    for k, t, r, s, ch, _ in test:
        before = [x for x in missed[t] if x < k][-1:]
        for c in r[1]:
            if before and (before[0], c[0]) in base.BANS:
                row = ([ch[a][c[0]] for a in names], c[0] in s)
                back["all"].append(row)
                if c[1] == "GK":
                    back["keepers"].append(row)
    t1, t2 = compare(test, chosen, "cover_ban", "touched"), compare(test, chosen, None, "touched")
    t3 = compare(test, chosen, None, "all")
    rules = {"1_touched_below_cover_ban": t1["ci95"][1] < 0, "2_touched_no_higher_than_production": t2["mean"] <= 0,
             "3_everyone_below_production": t3["ci95"][1] < 0, "4_starters_no_lower": starters["mean"] >= 0}
    out = {"environment": environment, "extracted_at": datetime.now(UTC).isoformat(), "code": "experiments/lineup_red_card/run.py",
           "team_matches": {k: len(v) for k, v in data.items()}, "fitted": fitted,
           "validation_touched_log_loss": validation, "chosen_on_validation": chosen,
           "test_touched_log_loss": {str(a or "production"): level(test, a, "touched") for a in names},
           "test_log_loss": {str(a or "production"): level(test, a, "all") for a in names},
           "touched_against_cover_ban": t1, "touched_against_production": t2, "everyone_against_production": t3,
           "correct_starters": starters, "rules": rules, "passes": all(rules.values()),
           "first_match_after_a_ban": {w: {"n": len(rr), **{str(a or "production"): sum(r[0][i] for r in rr) / len(rr) for i, a in enumerate(names)},
                                           "started": sum(r[1] for r in rr) / len(rr)} for w, rr in back.items() if rr}}
    (HERE / "results.json").write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
