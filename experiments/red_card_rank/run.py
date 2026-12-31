"""A red card moves a club's rank less (DESIGN.md, MC-0146).

    python experiments/red_card_rank/extract.py     # once, production read-only
    python experiments/red_card_rank/run.py         # chooses on 2022-07 to 2024-06, scores 2024-07 on once

Replays every fixture through production's own ranking.run and side_ratings, with the result a match
gives the rank changed for red cards by each arm, and swaps the ranks and home edges into the stored
projections. Offline: reads inputs.json.gz beside it, writes results.json. Needs numpy.
"""
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE.parent / "research_frame")]
import frame  # noqa: E402
from thecornerfc.models import predictions, ranking  # noqa: E402

INPUTS, OUT = HERE / "inputs.json.gz", HERE / "results.json"
SELECT, TEST, END = "2022-07-01", "2024-07-01", "2026-12-31"
NEXT = 5                    # each club's next matches after a red-card match
AVERAGE_LEFT = 25           # minutes left at a red with no known minute (mean before 2024-07)
SUB_ON = 65                 # a sent-off substitute is taken to have come on at this minute
# arm: (goals of result per 90 minutes a man down, share of the step taken off per 90 minutes)
ARMS = {"step": (0.0, 1.0), "shift": (1.0, 0.0), "both": (1.0, 1.0), "shift_all": (1.5, 0.0)}


def men_down(data):
    """Net 90-minute shares of a man down, + when the away side is short (home side favoured), and
    whether every red in the match has a starter's minute."""
    listed = defaultdict(list)
    for fid, home, minutes, started, _, red in data.doc["sent_off"]["rows"]:
        if red:
            listed[(fid, bool(home))].append((minutes, started))
    net, known = np.zeros(data.n), np.ones(data.n, dtype=bool)
    reds = np.zeros((data.n, 2), dtype=int)
    for i in range(data.n):
        for side, count, sign in ((0, data.home_reds[i], -1), (1, data.away_reds[i], 1)):
            men = listed.get((data.fixture_id[i], side == 0), [])
            left = [max(0, (90 if started else 90 - SUB_ON) - minutes) for minutes, started in men]
            extra = max(0, (0 if np.isnan(count) else int(count)) - len(men))
            reds[i, side] = len(men) + extra
            known[i] &= extra == 0 and all(s for _, s in men)
            net[i] += sign * (sum(left) + extra * AVERAGE_LEFT) / 90
    return net, reds, known


def matches(data):
    value = lambda v: None if np.isnan(v) else float(v)
    out = []
    for i in range(data.n):
        shots = (data.home_box[i], data.home_shots[i], data.home_sot[i],
                 data.away_box[i], data.away_shots[i], data.away_sot[i])
        lg = data.league[i]
        out.append(ranking.Match(
            i, data.home[i], data.away[i], int(data.home_goals[i]), int(data.away_goals[i]),
            value(data.home_xg[i]), value(data.away_xg[i]), ranking.COMPETITION_WEIGHT.get(int(lg), 1.0),
            lg, bool(data.is_league[i]), data.leagues[lg]["country"], int(data.ordinal[i]),
            None if np.isnan(shots).any() else tuple(map(float, shots))))
    return out


def replay(data, games, start, net, arm=(0.0, 0.0)):
    """(home match rank, away match rank, home edges of both added, rows) before each match, from
    production's functions with actual_diff changed for red cards."""
    goals, scale = arm
    production = ranking.actual_diff

    def adjusted(m, shots=True):
        result, k = production(m, shots)
        return result - goals * net[m.key], k * max(0.0, 1 - scale * abs(net[m.key]))

    ranking.actual_diff = adjusted
    try:
        rows, history = ranking.run(games, start.get)
        sides, _ = ranking.side_ratings(rows)
    finally:
        ranking.actual_diff = production
    edges = np.array([pre[2] + pre[3] for pre, _, _ in sides])
    appearances = defaultdict(list)
    for i, step in enumerate(rows):
        appearances[data.home[i]].append((i, 0, step[1], step.shift_home))
        appearances[data.away[i]].append((i, 1, step[2], step.shift_away))
    rank = np.zeros((data.n, 2))
    for team, seen in appearances.items():
        # `history` ends with every later division move added to its past: take those back off
        h = np.array(history[team])
        sums = np.concatenate([[0.0], np.cumsum(h)])
        n = np.arange(1, len(seen) + 1)                      # history values before each match
        mean = lambda k: (sums[n] - sums[np.maximum(n - k, 0)]) / np.minimum(n, k)
        r30, r100, now = mean(30), mean(100), h[:-1]
        lt = 0.1 * (0.6 * now + 0.2 * mean(3) + 0.1 * r30 + 0.1 * r100) + 0.3 * r30 + 0.6 * r100
        moves = np.array([s[3] for s in seen])
        later = moves.sum() - np.cumsum(moves)
        before = np.array([s[2] for s in seen])
        assert np.abs(now - later - before).max() < 1e-6
        for (i, side, _, _), b, l in zip(seen, before, lt - later):
            rank[i, side] = predictions.match_rank(b, l)
    return rank[:, 0], rank[:, 1], edges, rows


def probabilities(data, rep, base):
    """Stored projections with the rank term from this replay, and home edges moved by as much as
    they differ from production's replay."""
    old = (data.pred["home_rank"] - data.pred["away_rank"]) / 100
    by = (rep[0] - rep[1]) / 100 - old + predictions.HOME_EDGE_WEIGHT * (rep[2] - base[2]) / 100
    hx, ax = frame.moved(data.pred["home_xg"], data.pred["away_xg"], by)
    p = np.full((data.n, 3), np.nan)
    ok = ~np.isnan(hx)
    p[ok] = frame.outcome_probabilities(hx[ok], ax[ok])
    return p


def following(data, trigger, count):
    """The matches among the next `count` of either club after a trigger match."""
    left, out = defaultdict(int), np.zeros(data.n, dtype=bool)
    for i in range(data.n):
        for team in (data.home[i], data.away[i]):
            if left[team]:
                out[i] = True
                left[team] -= 1
        if trigger[i]:
            left[data.home[i]] = left[data.away[i]] = count
    return out


def main():
    frame.INPUTS, frame.FINAL_END = INPUTS, END
    data = frame.Data()
    net, reds, known = men_down(data)
    one_sided = reds[:, 0] != reds[:, 1]
    games, (start, _, _) = matches(data), frame.starting_ranks(data)
    base = replay(data, games, start, net)
    p0 = probabilities(data, base, base)
    probs = {name: probabilities(data, replay(data, games, start, net, arm), base) for name, arm in ARMS.items()}
    after = following(data, one_sided, NEXT)
    windows = {"validation": data.scored & (data.day >= SELECT) & (data.day < TEST),
               "test": data.scored & (data.day >= TEST)}

    def score(p, rows):
        result = data.result[rows]
        b, c = frame.log_loss(p0[rows], result), frame.log_loss(p[rows], result)
        _, lo, hi = frame.paired_interval(c - b, data.week[rows])
        return {"n": int(rows.sum()), "baseline": float(b.mean()), "after": float(c.mean()),
                "delta": float(c.mean() - b.mean()), "interval": [lo, hi]}

    period = windows["validation"]
    validation = {name: {"after_reds": score(p, period & after), "all": score(p, period)} for name, p in probs.items()}
    chosen = min(ARMS, key=lambda name: validation[name]["after_reds"]["after"])
    period, p = windows["test"], probs[chosen]
    main_, everything = score(p, period & after), score(p, period)
    early = one_sided & known & (np.abs(net) >= 0.5)
    timed = one_sided & known
    detail = {"next_match_only": score(p, period & following(data, one_sided, 1)),
              "after_reds_with_known_minute": score(p, period & following(data, timed, NEXT)),
              "after_reds_in_first_half": score(p, period & following(data, early, NEXT)),
              "after_reds_by_season": {data.season_label(s): score(p, period & after & (data.season == s))
                                       for s in np.unique(data.season[period])}}
    passes = bool(validation[chosen]["after_reds"]["delta"] < 0 and main_["interval"][1] < 0 and everything["delta"] <= 0)
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_sha256": hashlib.sha256(INPUTS.read_bytes()).hexdigest(),
        "red_card_matches": {name: int((one_sided & rows).sum()) for name, rows in windows.items()},
        "validation": validation, "chosen": chosen, "test_all_matches": everything, "test_detail": detail,
        "summary": {"metric": "log_loss", "evaluation": "backtest", "unseen": "partly",
                    "label": f"Win, draw, loss: the next {NEXT} matches of both clubs after a match with more reds on one "
                             f"side, 2024-07-01 to 2026-12-30, arm '{chosen}' against production",
                    **main_, "passes": passes}}
    OUT.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: results[k] for k in ("red_card_matches", "chosen", "test_all_matches", "summary")}, indent=1))


if __name__ == "__main__":
    main()
