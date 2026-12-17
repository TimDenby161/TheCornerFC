"""Offline diagnostic using trusted local pipeline caches. Never opens a database."""
from collections import Counter, defaultdict
from datetime import date
from itertools import groupby
from pathlib import Path
import pickle
from statistics import correlation, mean
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from thecornerfc.models.positions import GROUPS
from thecornerfc.models.player_ratings import STATS
from thecornerfc import config


def rows(folder, name):
    with (folder / (name + ".pickle")).open("rb") as f:
        for _, part in pickle.load(f)["parts"].values():
            yield from part


def sample(apps):
    """Independent non-overlapping windows on the two sides of a change of club."""
    minutes = sum(r[3] for r in apps)
    roles = Counter()
    for r in apps:
        if r[6] in GROUPS:
            roles[GROUPS[r[6]]] += r[3]
    if minutes < 900 or not roles:
        return None, {}
    role = roles.most_common(1)[0][0]
    totals = {k: sum(r[i] or 0 for r in apps) for i, k in enumerate(STATS[3:], 11)
              if any(r[i] is not None for r in apps)}
    rates = {k: totals[k] * 90 / minutes for k in ("goals", "shots_on", "key_passes", "assists",
             "passes", "dribbles_won", "tackles", "interceptions") if k in totals}
    for key, numerator, denominator, floor in (("duel win %", "duels_won", "duels", 50),
                                               ("completion %", "passes_accurate", "passes", 100)):
        if totals.get(denominator, 0) >= floor and numerator in totals and totals[numerator] <= totals[denominator]:
            rates[key] = totals[numerator] / totals[denominator]
    return role, rates


def main(folder):
    dates = {r[0]: r[3].date() for r in rows(folder, "rank_history") if r[11] in config.MATCH_PLAYER_LEAGUES}
    by_player = defaultdict(list)
    for r in rows(folder, "appearances"):
        if r[0] in dates and r[10] in config.FINISHED_STATUSES and r[3] > 0:
            by_player[r[2]].append(r)
    pairs = defaultdict(lambda: defaultdict(list))
    count = 0
    for apps in by_player.values():
        apps.sort(key=lambda r: (dates[r[0]], r[0]))
        spells = [list(group) for _, group in groupby(apps, lambda r: r[1])]
        for old, new in zip(spells, spells[1:]):
            move = dates[new[0][0]]
            if move < date(2024, 7, 1) or (move - dates[old[-1][0]]).days > 365:
                continue
            a, before = sample([r for r in old[-20:] if (move - dates[r[0]]).days <= 540])
            b, after = sample([r for r in new[:20] if (dates[r[0]] - move).days <= 540])
            if not a or a != b or a == "GK":
                continue
            for k in before.keys() & after.keys():
                pairs[k][a].append((before[k], after[k]))
            count += 1
            break  # one qualifying move per player
    print("Through", max(dates.values()), "players", count)
    for key, groups in sorted(pairs.items()):
        # Remove each role's average on each side to avoid simply measuring position.
        x, y = [], []
        for group in groups.values():
            left, right = zip(*group)
            l, r = mean(left), mean(right)
            x.extend(v - l for v in left)
            y.extend(v - r for v in right)
        if len(x) >= 20 and len(set(x)) > 1 and len(set(y)) > 1:
            print(key, len(x), round(correlation(x, y), 3))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
