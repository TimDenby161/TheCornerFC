"""Rotation when a club has nothing to play for (DESIGN.md, I-013, MC-0106): the evaluator,
written before any result was read.

1. Reads, read-only: the finished matches of the leagues with player data from 2021-01-01 (round,
   season, score), their appearances and injury lists, and players' birth dates. Saves them to
   inputs.json.gz (gitignored).
2. Builds MC-0105's stakes (experiments/late_season_stakes, imported unchanged) and replays
   production's start model (as experiments/lineup_new_manager). On late matches of a settled
   team, each arm shifts young and older players' start logits.
3. Chooses the arm on 2022-07 to 2024-06, reads 2024-07 onwards once, writes results.json with
   the summary experiments/research_record.py records.

    python experiments/lineup_dead_rubbers/run.py
"""
import gzip
import hashlib
import importlib.util
import json
import random
import sys
from collections import defaultdict, deque
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

UTC = timezone.utc
READ_FROM = datetime(2021, 1, 1, tzinfo=UTC)
VALIDATION = (datetime(2022, 7, 1, tzinfo=UTC), datetime(2024, 7, 1, tzinfo=UTC))
TEST = (datetime(2024, 7, 1, tzinfo=UTC), datetime(2026, 12, 22, tzinfo=UTC))
YOUNG, OLD = 22, 30
ARMS = sorted(((dy, do) for dy in (0, 0.5, 1, 2) for do in (0, -0.5, -1) if (dy, do) != (0, 0)),
              key=lambda a: (abs(a[0]) + abs(a[1]), a[0], -a[1]))
TIE = 0.005
MIN_GAIN = 0.05                 # correct starters a team-match
SEED = 20261222
DRAWS = 2000


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def extract(conn):
    fixtures = conn.execute(
        """select f.fixture_id, f.kickoff, f.league_id, f.season, f.round, f.home_team_id, f.away_team_id,
                  f.home_goals, f.away_goals, l.type
           from fixtures f join leagues l using (league_id)
           where f.league_id = any(%s) and f.status_short in ('FT', 'AET', 'PEN')
             and f.kickoff >= %s and f.kickoff < %s
           order by f.kickoff, f.fixture_id""", [config.MATCH_PLAYER_LEAGUES, READ_FROM, TEST[1]]).fetchall()
    ids = [r[0] for r in fixtures]
    apps = conn.execute(
        """select fixture_id, team_id, player_id, minutes, started, position from fixture_players
           where fixture_id = any(%s)""", [ids]).fetchall()
    injuries = conn.execute(
        "select fixture_id, team_id, player_id from injuries where fixture_id = any(%s)", [ids]).fetchall()
    players = sorted({r[2] for r in apps})
    born = conn.execute("select player_id, birth_date from players where player_id = any(%s) and birth_date is not null",
                        [players]).fetchall()
    return {"fixtures": [[f, k.isoformat(), lg, s, r, h, a, hg, ag, t] for f, k, lg, s, r, h, a, hg, ag, t in fixtures],
            "apps": [list(r) for r in apps], "injuries": [list(r) for r in injuries],
            "born": [[p, b.isoformat()] for p, b in born],
            "environment": conn.execute("select site.environment()").fetchone()[0],
            "extracted_at": datetime.now(UTC).isoformat()}


def stake_flags(data):
    """{(fixture, team): (late, settled)} from MC-0105's stakes(), on the league fixtures read."""
    lss = _load("late_season_stakes_run", ROOT / "experiments" / "late_season_stakes" / "run.py")
    fx = data["fixtures"]
    nan = float("nan")
    frame = SimpleNamespace(
        n=len(fx),
        is_league=np.array([t == "League" for *_, t in fx]),
        round=np.array([r or "" for _, _, _, _, r, *_ in fx], dtype=object),
        league=np.array([lg for _, _, lg, *_ in fx]),
        season_field=np.array([s for _, _, _, s, *_ in fx]),
        home=np.array([h for *_, h, _, _, _, _ in fx]),
        away=np.array([a for *_, a, _, _, _ in fx]),
        kickoff=np.array([k for _, k, *_ in fx], dtype=object),
        home_goals=np.array([nan if hg is None else float(hg) for *_, hg, _, _ in fx]),
        away_goals=np.array([nan if ag is None else float(ag) for *_, ag, _ in fx]))
    out, late, _, regular = lss.stakes(frame)
    flags = {}
    for i, (f, *_rest) in enumerate(fx):
        h, a = frame.home[i], frame.away[i]
        flags[(f, h)] = (bool(late[i]), out["st_h_settled"][i] == 1)
        flags[(f, a)] = (bool(late[i]), out["st_a_settled"][i] == 1)
    return flags, {"regular_league_fixtures": int(regular.sum()), "late_fixtures": int(late.sum())}


def build(data, flags):
    """All league team-matches with 11 recorded starters and some history: [(fixture, team, kickoff,
    kind, rows, starters)], kind 'target' (late, team settled), 'late' (other late), 'early', or
    'league' (a league match outside a regular season). rows are [(player, line, z, age)] for the
    target and late kinds only (the rest are counted, not replayed)."""
    injured = defaultdict(set)
    for f, t, p in data["injuries"]:
        injured[(f, t)].add(p)
    born = {p: date.fromisoformat(b) for p, b in data["born"]}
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
                late, settled = flags.get((f, t), (False, False))
                kind = "target" if late and settled else "late" if late else "early" if (f, t) in flags else "league"
                rows = []
                if kind in ("target", "late"):
                    plain = [(hk, {q: v[:2] for q, v in x.items()}, ho) for hk, x, ho in hist]
                    for p in {p for _, x, _ in hist for p in x}:
                        if last_team.get(p) != t or p in injured[(f, t)]:
                            continue
                        feats = pr.start_features(plain, p, k)
                        z = pr.START_INTERCEPT + sum(w * x for w, x in zip(pr.START_WEIGHTS, feats))
                        lines = [x[p][2] for _, x, _ in hist if p in x and x[p][2]]
                        line = max(set(lines), key=lines.count) if lines else "M"
                        age = (k.date() - born[p]).days / 365.25 if p in born else None
                        rows.append((p, line, z, age))
                out.append((f, t, k, kind, rows, starters))
        for t, xi in sides:
            log[t].append((k, {p: v for p, v in xi.items() if v[0] or v[1]}, frozenset(injured[(f, t)])))
            for p, (m, _, _) in xi.items():
                if m:
                    last_team[p] = t
    return out


def shift(age, arm):
    if age is None:
        return 0.0
    return (arm[0] if age < YOUNG else 0.0) + (arm[1] if age >= OLD else 0.0)


def pick(rows, arm):
    z = [r[2] + (shift(r[3], arm) if arm else 0.0) for r in rows]
    order = sorted(range(len(rows)), key=lambda i: -z[i])
    eleven = [rows[i] for i in order if rows[i][1] == "G"][:1] + [rows[i] for i in order if rows[i][1] != "G"][:10]
    return frozenset(r[0] for r in eleven)


def score(matches, arm):
    """{(fixture, team): (kickoff, correct starters, eleven)} on replayed rows; arm None is production."""
    out = {}
    for f, t, k, kind, rows, starters in matches:
        if rows:
            eleven = pick(rows, arm if kind == "target" else None)
            out[(f, t)] = (k, sum(p in starters for p in eleven), eleven)
    return out


def mean(scores, keys):
    return float(np.mean([scores[x][1] for x in keys])) if keys else None


def bootstrap(diffs):
    """diffs: [(kickoff, difference)]. Mean difference and its 95% interval, resampling ISO weeks."""
    weeks = defaultdict(list)
    for k, d in diffs:
        weeks[tuple(k.isocalendar()[:2])].append(d)
    groups = list(weeks.values())
    rng = random.Random(SEED)
    draws = sorted(sum(sum(g) for g in pk) / sum(len(g) for g in pk)
                   for pk in ([groups[rng.randrange(len(groups))] for _ in groups] for _ in range(DRAWS)))
    return {"difference": float(np.mean([d for _, d in diffs])),
            "ci95": [draws[int(.025 * DRAWS)], draws[int(.975 * DRAWS) - 1]], "weeks": len(groups), "n": len(diffs)}


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute("set local statement_timeout = '300s'")
        data = extract(conn)
    encoded = json.dumps(data, separators=(",", ":")).encode()
    with gzip.open(HERE / "inputs.json.gz", "wb") as fh:
        fh.write(encoded)
    flags, counts = stake_flags(data)
    matches = build(data, flags)
    kinds = {(f, t): kind for f, t, _, kind, _, _ in matches}
    prod = score(matches, None)
    arms = {arm: score(matches, arm) for arm in ARMS}

    def keys(period, kind):
        return sorted(x for x in prod if kinds[x] == kind and period[0] <= prod[x][0] < period[1])
    val, test = keys(VALIDATION, "target"), keys(TEST, "target")
    validation = {"production": mean(prod, val), **{str(a): mean(s, val) for a, s in arms.items()}}
    chosen = ARMS[0]
    for arm in ARMS[1:]:
        if validation[str(arm)] > validation[str(chosen)] + TIE:
            chosen = arm
    new = arms[chosen]
    paired = bootstrap([(prod[x][0], new[x][1] - prod[x][1]) for x in test])
    all_test = [(k, (new[(f, t)][1] - prod[(f, t)][1]) if kind == "target" else 0)
                for f, t, k, kind, _, _ in matches if TEST[0] <= k < TEST[1] and kind != "league"]
    baseline, after = mean(prod, test) / 11, mean(new, test) / 11
    lo, hi = paired["ci95"][0] / 11, paired["ci95"][1] / 11

    def young_share(kind):
        born = {p: date.fromisoformat(b) for p, b in data["born"]}
        n = y = 0
        for f, t, k, kd, _, starters in matches:
            if kd == kind and TEST[0] <= k < TEST[1]:
                for p in starters:
                    if p in born:
                        n += 1
                        y += (k.date() - born[p]).days / 365.25 < YOUNG
        return y / n if n else None
    late_test = keys(TEST, "late")
    summary = {
        "metric": "accuracy", "evaluation": "backtest", "unseen": "yes",
        "label": f"Share of the predicted XI who started, settled teams in the last eight league rounds "
                 f"(top/bottom three as the zones), {TEST[0]:%Y-%m-%d} to {TEST[1]:%Y-%m-%d}: start logits shifted "
                 f"by age (under 22 {chosen[0]:+g}, 30 and over {chosen[1]:+g}, chosen on 2022-07 to 2024-06) "
                 f"against production, identical team-matches",
        "n": len(test), "baseline": baseline, "after": after, "delta": after - baseline,
        "interval": [lo, hi], "passes": bool(paired["difference"] >= MIN_GAIN and paired["ci95"][0] > 0),
    }
    results = {
        "generated_at": datetime.now(UTC).isoformat(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": hashlib.sha256(encoded).hexdigest(),
        "environment": data["environment"], "extracted_at": data["extracted_at"],
        "stakes": counts,
        "rows": {"validation_target": len(val), "test_target": len(test), "test_other_late": len(late_test),
                 "test_all_league_team_matches": len(all_test)},
        "validation": validation, "chosen": list(chosen),
        "test": {
            "correct_starters": {"production": mean(prod, test), "chosen": mean(new, test)},
            "paired": paired,
            "all_league_team_matches": {k: v / 11 if isinstance(v, float) else v
                                        for k, v in bootstrap(all_test).items() if k != "ci95"}
            | {"ci95": [c / 11 for c in bootstrap(all_test)["ci95"]]},
            "production_by_kind": {"target": mean(prod, test), "other_late": mean(prod, late_test)},
            "young_share_of_starters": {"target": young_share("target"), "other_late": young_share("late")},
            "changed_elevens": sum(prod[x][2] != new[x][2] for x in test),
        },
        "summary": summary,
    }
    (HERE / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
