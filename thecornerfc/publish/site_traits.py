"""What a player is like: the qualities that matter in his position, each set against players of the
same position in his own league, from the counted stats already fetched. Descriptive only: nothing
in the ranks or predictions reads it. guide/player-qualities.md has the evidence for each quality.

Not in the feed, so never shown or guessed: pace, distance run, crosses, where a shot was taken
from, and errors leading to goals.
"""
import logging
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import timedelta
from math import sqrt

from .. import config
from ..models.player_ratings import FINISHING_K, GOALS_PER_SHOT_ON, STATS, WINDOW_APPS, WINDOW_DAYS, XG_SCALE
from ..models.positions import GROUPS

# the export's one log, whichever module writes to it
log = logging.getLogger("thecornerfc.publish.export")

MIN_MINUTES = 900
MIN_PEERS = 20
RECENT_MATCHES = 8          # "lately": his last this-many league appearances ...
BEFORE_MATCHES = 20         # ... against the ones before them, at least MIN_BEFORE
MIN_BEFORE = 10
MIN_RECENT_MINUTES = 360
CHANGE_T = 2.0              # a change smaller than this many standard errors isn't mentioned; the site calls
                            # one of 3 or more clear, the rest possibly chance (guide/player-qualities.md)

FIELD = {name: i for i, name in enumerate(STATS[3:], 11)}
POOL = {**{g: g for g in set(GROUPS.values())}, "WB": "FB"}      # full-backs and wing-backs together
WIDER = {"DM": ("DM", "CM"), "CM": ("DM", "CM"), "AM": ("AM", "W"), "W": ("AM", "W")}   # when his own pool is short


def _per90(*keys):
    return lambda s: sum(s[k] for k in keys) * 90 / s["minutes"]


def _share(won, of, least):
    return lambda s: s[won] / s[of] if s[of] >= least and s[won] <= s[of] else None


def _security(s):
    tries = s["passes"] + s["dribbles"]
    lost = tries - s["passes_accurate"] - s["dribbles_won"]
    return -lost / tries if tries >= 100 and lost >= 0 else None


def _forward(s):
    front = s["shots_on"] + s["key_passes"] + s["dribbles"]
    back = s["tackles"] + s["interceptions"] + s["blocks"]
    return front / (front + back) if front + back >= 20 else None


# quality -> its value from his summed stats, higher = more of it
QUALITIES = {
    "threat": lambda s: s["xg"] * 90 / s["minutes"],
    # goals above expected, counted by the part that repeats (MC-0084's constant)
    "finishing": lambda s: (s["goals"] - s["xg"]) / (s["shots_on"] + FINISHING_K) if s["shots_on"] >= 10 else None,
    "creating": _per90("key_passes"),
    "dribbling": _per90("dribbles_won"),
    "on_ball": _per90("passes"),
    "security": _security,
    "tackling": _per90("tackles"),
    "reading": _per90("interceptions"),
    "blocking": _per90("blocks"),
    "duels": _share("duels_won", "duels", 50),
    "hard_to_pass": lambda s: -s["dribbled_past"] * 90 / s["minutes"],
    "def_work": _per90("tackles", "interceptions", "blocks"),
    "discipline": lambda s: -s["fouls_committed"] * 90 / s["minutes"],
    "lasts": lambda s: s["full"] / s["starts"] if s["starts"] >= 8 else None,
    "forward": _forward,
    "saving": lambda s: s["saves"] / (s["saves"] + s["goals_conceded"]) if s["saves"] + s["goals_conceded"] >= 30 else None,
    "prevented": lambda s: (s["xga"] - s["xga_goals"]) * 90 / s["xga_mins"] if s["xga_mins"] >= MIN_MINUTES else None,
    "distribution": _share("passes_accurate", "passes", 100),
}
# the qualities shown for each position, the most telling first
SHOWN = {
    "GK": ("saving", "prevented", "distribution"),
    "CB": ("hard_to_pass", "duels", "tackling", "reading", "blocking", "security", "on_ball", "discipline", "lasts", "forward"),
    "FB": ("hard_to_pass", "tackling", "reading", "duels", "creating", "dribbling", "security", "discipline", "lasts", "forward"),
    "DM": ("tackling", "reading", "security", "on_ball", "duels", "hard_to_pass", "creating", "discipline", "lasts", "forward"),
    "CM": ("security", "on_ball", "creating", "tackling", "reading", "duels", "threat", "dribbling", "lasts", "forward"),
    "AM": ("creating", "threat", "finishing", "dribbling", "security", "def_work", "duels", "lasts", "forward"),
    "W": ("dribbling", "creating", "threat", "finishing", "security", "def_work", "duels", "lasts", "forward"),
    "ST": ("threat", "finishing", "creating", "duels", "dribbling", "security", "def_work", "lasts"),
}
SHOWN["WB"] = SHOWN["FB"]
# what "lately" looks at: things he does in a match, not rates that need a season
CHANGES = {"threat": "xg", "creating": "key_passes", "dribbling": "dribbles_won", "on_ball": "passes",
           "tackling": "tackles", "reading": "interceptions", "service": "side_shots"}


def match_rows(positions, apps, fixtures, now):
    """{player: his league appearances in the rating window, newest first, as dicts of his stats}"""
    since = now - timedelta(days=WINDOW_DAYS)
    dates = {f[0]: f for f in fixtures if since <= f[1] <= now and f[2] in config.MATCH_PLAYER_LEAGUES}
    side_shots = defaultdict(int)
    for r in apps:
        if r[0] in dates:
            side_shots[r[0], r[1]] += r[FIELD["shots_on"]] or 0
    out = defaultdict(list)
    for r in apps:
        f = dates.get(r[0])
        if f is None or r[2] not in positions or r[3] <= 0 or r[10] not in config.FINISHED_STATUSES:
            continue
        s = {k: r[i] or 0 for k, i in FIELD.items()}
        own, other = (f[9], f[10]) if r[1] == f[4] else (f[10], f[9])
        shots, side = s["shots_on"], side_shots[r[0], r[1]]
        # his share of his side's expected goals, by shots on target, as the ranks have it (MC-0084)
        s["xg"] = XG_SCALE * own * shots / side if own is not None and side else GOALS_PER_SHOT_ON * shots
        s["side_shots"] = side * r[3] / 90      # his side's shots on target, for the time he was on
        known = other is not None
        s.update(minutes=r[3], starts=int(bool(r[4])), full=int(bool(r[4]) and r[3] >= 85), league=f[2],
                 when=(f[1], r[0]), xga=other * r[3] / 90 if known else 0, xga_mins=r[3] if known else 0,
                 xga_goals=s["goals_conceded"] if known else 0)
        out[r[2]].append(s)
    for rows in out.values():
        rows.sort(key=lambda s: s["when"], reverse=True)
    return out


def _sum(rows):
    total = defaultdict(float)
    for s in rows:
        for k, v in s.items():
            if k not in ("league", "when"):
                total[k] += v
    return total


def _midrank(sample, x):
    """The share of the others below him, half of those level with him counted."""
    lo, hi = bisect_left(sample, x), bisect_right(sample, x)
    return round(100 * (lo + (hi - lo - 1) / 2) / (len(sample) - 1))


def change(rows, key):
    """How his last matches compare with the ones before: (per 90 lately, per 90 before, t). The
    spread is his own from match to match, so a streaky player needs a bigger change."""
    late, early = rows[:RECENT_MATCHES], rows[RECENT_MATCHES:RECENT_MATCHES + BEFORE_MATCHES]
    if len(late) < RECENT_MATCHES or len(early) < MIN_BEFORE:
        return None
    m1, m0 = sum(s["minutes"] for s in late), sum(s["minutes"] for s in early)
    if m1 < MIN_RECENT_MINUTES or m0 < MIN_RECENT_MINUTES:
        return None
    a, b = sum(s[key] for s in late) / m1, sum(s[key] for s in early) / m0
    pooled = (a * m1 + b * m0) / (m1 + m0)
    spread = sum((s[key] - pooled * s["minutes"]) ** 2 for s in late + early) / (m1 + m0)
    error = sqrt(spread * (1 / m1 + 1 / m0))
    return (90 * a, 90 * b, (a - b) / error) if error else None


def player_traits(positions, apps, fixtures, now):
    """{player: {"q_<quality>": percentile, "q_peers", "q_league", "q_wide", "d_<quality>": change
    lately, in tenths of a standard error}} for listed players with MIN_MINUTES in their last WINDOW_APPS appearances."""
    windows, values, pools = match_rows(positions, apps, fixtures, now), {}, defaultdict(list)
    for player, rows in windows.items():
        group = GROUPS.get(positions[player])
        s = _sum(rows[:WINDOW_APPS])
        if group is None or s["minutes"] < MIN_MINUTES:
            continue
        minutes = Counter()
        for r in rows[:WINDOW_APPS]:
            minutes[r["league"]] += r["minutes"]
        league = minutes.most_common(1)[0][0]
        got = {q: v for q, f in QUALITIES.items() for v in [f(s)] if v is not None}
        values[player] = (group, league, got)
        pools[POOL[group], league].append(got)
    out, samples = {}, {}
    for player, (group, league, got) in values.items():
        wide = len(pools[POOL[group], league]) < MIN_PEERS and group in WIDER
        members = WIDER[group] if wide else (POOL[group],)
        key = (members, league)
        if key not in samples:
            everyone = [g for m in members for g in pools[m, league]]
            samples[key] = {q: sorted(g[q] for g in everyone if q in g) for q in QUALITIES}, len(everyone)
        sample, n = samples[key]
        if n < MIN_PEERS:
            continue
        marks = {"q_" + q: _midrank(sample[q], got[q]) for q in SHOWN[group] if q in got and len(sample[q]) >= MIN_PEERS}
        if not marks:
            continue
        marks.update(q_peers=n - 1, q_league=league, q_wide=int(wide))
        for q, stat in CHANGES.items():
            if q in SHOWN[group] or (q == "service" and "threat" in SHOWN[group]):
                c = change(windows[player], stat)
                # his side's shots on target only as the background to a change in his own chances
                if c and abs(c[2]) >= (1 if q == "service" else CHANGE_T) and (q != "service" or "d_threat" in marks):
                    marks["d_" + q] = round(10 * c[2])
        out[player] = marks
    log.info("Player qualities for %d of %d listed players", len(out), len(positions))
    return out
