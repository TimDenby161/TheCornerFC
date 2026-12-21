"""Attack, Defence and Baseline Strength for the Nations page, alongside the ranking in
models/nations.py (which this leaves unchanged: it only watches the same replay).

Attack and Defence are the club method (models/ranking.py, side_ratings) run over internationals:
each nation has a split s, Attack = rank + 2s and Defence = rank - 2s, so they average to Current
Strength. Before each rated match the expected goals per side are the international goal base +
((own rank - other rank) / 2 + both splits +/- half the home advantage) / 100; after it both sides'
splits move by ATTACK_K x (actual total goals - expected total) / 2, goals capped at GOAL_CAP a
side. A nation in high-scoring games drifts towards attack, one in low-scoring games towards defence.
The goal base is a running average of goals per side over about the last BASE_MEMORY internationals
(scoring has fallen a lot since the 1870s).

Checked on 2014-26 internationals (expected total goals before each match): error on total goals
(RMSE) 1.787 with no split, 1.758 with it at ATTACK_K 1.0; 0.5 to 1.5 and caps of 5 or 8 scored
about the same, so the club values are kept.

Baseline Strength is the clubs' LT ALGO (ranking.summarise) over the nation's rank history: mostly
the average of its last 100 internationals, so slow to move.
"""
from . import nations, ranking

ATTACK_K = 1.0
GOAL_CAP = 5
BASE_MEMORY = 2000
START_GOALS = 1.5


def replay(matches):
    """(rank history per nation as nations.replay gives it, {nation: split s} after every match)."""
    split = {}
    base = START_GOALS

    def on_match(m, h, a, _exp_diff):
        nonlocal base
        sh, sa = split.get(m.home, 0.0), split.get(m.away, 0.0)
        adv = 0 if m.neutral else nations.HOME_ADVANTAGE_POINTS
        mu_h = max(0.1, base + ((h - a) / 2 + sh + sa + adv / 2) / 100)
        mu_a = max(0.1, base + ((a - h) / 2 + sh + sa - adv / 2) / 100)
        yh, ya = min(m.home_goals, GOAL_CAP), min(m.away_goals, GOAL_CAP)
        step = ATTACK_K * ((yh + ya) - (mu_h + mu_a)) / 2
        split[m.home], split[m.away] = sh + step, sa + step
        base += ((yh + ya) / 2 - base) / BASE_MEMORY

    return nations.replay(matches, on_match=on_match), split


def add_sides(payload, matches):
    """Give each row of nations.build's payload its baseline, attack and defence (one decimal)."""
    history, split = replay(matches)
    for row in payload["nations"]:
        hist = history.get(row["name"])
        if not hist:
            continue
        s = split.get(row["name"], 0.0)
        now = hist[-1]
        row["baseline"] = round(ranking.summarise(hist)["lt_algo"], 1)
        row["attack"] = round(now + 2 * s, 1)
        row["defence"] = round(now - 2 * s, 1)
    return payload
