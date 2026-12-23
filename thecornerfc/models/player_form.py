"""Three calendar months of observed league form. An overlay on the scouting list only."""
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import fmean, pstdev

from .. import config
from .player_ratings import STATS, WEIGHTS, metrics
from .positions import GROUPS

MIN_MINUTES = 270
MIN_GROUP = 10
MAX_CHANGE = 6
# A good three months lifts a player less the nearer he is to the top (the owner, 2026-12-23: "97 is the
# highest"): in full up to FULL_LIFT, none at TOP. A drop always counts in full.
TOP, FULL_LIFT = 97, 85


def window_start(end):
    """Inclusive date after the same day three months earlier, clipping month ends."""
    year, month = divmod(end.year * 12 + end.month - 4, 12)
    month += 1
    return end.replace(year=year, month=month, day=min(end.day, monthrange(year, month)[1])) + timedelta(days=1)


def _adjustments(group, players):
    """Within a league and role, compare each player's weighted output to nearby Ability peers."""
    if len(players) < MIN_GROUP:
        return {}
    terms = defaultdict(dict)
    for key, weight in WEIGHTS[group].items():
        values = [m[key] for _, _, m in players.values() if m[key] is not None]
        if len(values) < MIN_GROUP:
            continue
        centre, spread = fmean(values), pstdev(values)
        for pid, (_, _, m) in players.items():
            if m[key] is not None:
                z = (m[key] - centre) / spread if spread else 0
                terms[pid][key] = weight * max(-2.5, min(2.5, z))
    output = {pid: sum(parts.values()) for pid, parts in terms.items()
              if sum(abs(WEIGHTS[group][key]) for key in parts) >= .60}
    if len(output) < MIN_GROUP:
        return {}
    # Keeper output has fewer components and naturally spreads out more. Express
    # the gap in role-specific standard deviations before shrinking small samples.
    spread = max(.25, pstdev(output.values()))
    results = {}
    for pid, score in output.items():
        ability, mins, _ = players[pid]
        # Include ties at the boundary so a player's ID cannot affect his comparison.
        gaps = {p: abs(players[p][0] - ability) for p in output if p != pid}
        ordered = sorted(gaps.values())
        cutoff = max(ordered[4], min(12, ordered[min(11, len(ordered) - 1)]))
        peers = [p for p, gap in gaps.items() if gap <= cutoff]
        surplus = score - fmean(output[p] for p in peers)
        change = 3 * (surplus / spread) * mins / (mins + 450)
        change = max(-MAX_CHANGE, min(MAX_CHANGE, change))
        if change > 0:
            change *= max(0, min(1, (TOP - ability) / (TOP - FULL_LIFT)))
        rating = round(max(0, ability + change), 1)
        results[pid] = (rating, round(rating - ability, 1), len(peers))
    return results


def current_form(roster, apps, fixtures, now):
    """Roster maps IDs to (listed role, Ability). All completed appearances count, including subs."""
    dates = {f[0]: f[1].date() for f in fixtures if f[1] <= now and f[2] in config.MATCH_PLAYER_LEAGUES}
    end = max((dates[r[0]] for r in apps if r[0] in dates and r[10] in config.FINISHED_STATUSES and r[3] > 0),
              default=None)
    if not end:
        return None, {}
    start = window_start(end)
    samples = defaultdict(list)
    for r in apps:
        if (r[2] in roster and r[0] in dates and dates[r[0]] >= start and r[3] > 0
                and r[10] in config.FINISHED_STATUSES):
            samples[r[2]].append(r)
    pools = defaultdict(dict)
    forms = {}
    for pid, rows in samples.items():
        position, ability = roster[pid]
        group = GROUPS.get(position)
        mins = sum(r[3] for r in rows)
        if (group not in WEIGHTS or ability is None or mins < MIN_MINUTES or len(rows) < 3
                or (end - max(dates[r[0]] for r in rows)).days > 45):
            continue
        leagues = Counter()
        for r in rows:
            leagues[r[9]] += r[3]
        league = leagues.most_common(1)[0][0]
        totals = {k: sum(r[i] or 0 for r in rows) for i, k in enumerate(STATS[3:], 11)}
        totals["minutes"] = mins
        m = metrics(totals)
        # No post-shot xG or player xG is inferred. Missing ratios cannot earn points.
        if not totals["passes"] or (group == "GK" and totals["saves"] + totals["goals_conceded"] < 10):
            continue
        if m["pass_acc"] is not None and m["pass_acc"] > 1:
            m["pass_acc"] = None
        if m["duels_pct"] is not None and (totals["duels"] < 10 or m["duels_pct"] > 1):
            m["duels_pct"] = None
        pools[league, group][pid] = (ability, mins, m)
    for (_, group), players in pools.items():
        for pid, (score, change, peers) in _adjustments(group, players).items():
            forms[pid] = [score, change, players[pid][1], len(samples[pid]), peers]
    return [start.isoformat(), end.isoformat()], forms
