"""The players list timed from the last finished match, against the live code (DESIGN.md, MC-0150).

    python experiments/list_window/run.py now|new|ahead     # one replay each, read-only, kept in runs/
    python experiments/list_window/run.py judge             # the pass rule, into results.json
"""
import datetime as dt
import json
import pickle
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from thecornerfc import config  # noqa: E402
from thecornerfc.models import player_ratings as live  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

HERE = Path(__file__).parent
RUNS = HERE / "runs"

# the change, as (old, new) text; each old piece is in the file once
CHANGE = [
    ("""    def expire(self, now):
""", """    def copy(self):
        w = Window()
        w.apps, w.sums, w.roles, w.broad = self.apps.copy(), self.sums.copy(), self.roles.copy(), self.broad.copy()
        return w

    def expire(self, now):
"""),
    ("""    for fid, kickoff, home, away, upcoming, season in sorted(fixtures + cups, key=lambda f: (f[1], f[0])):
        for team in (home, away):
            if fid in cup_ids""", """    played_to = max((f[1] for f in fixtures if not f[4]), default=None)
    today = None               # MC-0150: every window as it stood after the last finished match
    for fid, kickoff, home, away, upcoming, season in sorted(fixtures + cups, key=lambda f: (f[1], f[0])):
        if upcoming and today is None:
            today = {p: w.copy() for p, w in windows.items()}
        for team in (home, away):
            if fid in cup_ids"""),
    ("""    cdf = {pos: sorted(v) for pos, v in sample.items()}
    pooled =""", """    if today is not None:      # predicting a match months away shortened its players' windows
        windows.clear()
        windows.update(today)

    cdf = {pos: sorted(v) for pos, v in sample.items()}
    pooled ="""),
    ("raw_score(player, fixtures[-1][1] if fixtures else None)", "raw_score(player, played_to)"),
]
AHEAD = ("""    cup_ids = {f[0] for f in cups}
""", """    cup_ids = {f[0] for f in cups}
    fixtures.append((-1, fixtures[-1][1] + timedelta(days=730), fixtures[-1][2], fixtures[-1][3], True, fixtures[-1][5]))
""")


def replay(which):
    source = (ROOT / "thecornerfc/models/player_ratings.py").read_text()
    for old, new in {"now": [], "new": CHANGE, "ahead": [*CHANGE, AHEAD]}[which]:
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    m = types.ModuleType("thecornerfc.models.player_ratings_replay")
    m.__package__, m.__file__ = "thecornerfc.models", live.__file__
    exec(compile(source, live.__file__, "exec"), m.__dict__)
    got = {}

    def keep(conn, appearance_scores, to_rank, team_out, lineups, current, season_rows, *rest):
        got.update(scores=[(f, p, to_rank(s, pos)) for f, p, s, pos in appearance_scores], teams=team_out,
                   lineups=lineups, current=current, season=[r[:3] for r in season_rows])
    m._write = keep
    m.lineup_snapshots = types.SimpleNamespace(capture_predictions=lambda *a, **k: None)
    compute = getattr(m.compute_player_ratings, "__wrapped__", m.compute_player_ratings)
    with db.connect() as conn:
        assert conn.execute("select current_setting('transaction_read_only')").fetchone()[0] == "on"
        compute(conn)
        if which == "now":
            rows = m._appearances(conn)
            got["retired"] = set(m.retired_players(conn, rows))
            got["played"] = {}
            when = dict(conn.execute("select fixture_id, kickoff from fixtures where status_short = any(%s)",
                                     [list(config.FINISHED_STATUSES)]).fetchall())
            for r in rows:
                if r[3] and r[0] in when:
                    got["played"][r[2]] = max(when[r[0]], got["played"].get(r[2], when[r[0]]))
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{which}.pickle").write_bytes(pickle.dumps(got))
    print(which, len(got["current"]), "on the list")


def judge():
    now, new, ahead = (pickle.loads((RUNS / f"{w}.pickle").read_bytes()) for w in ("now", "new", "ahead"))
    a, b = ({r[0]: r for r in x["current"]} for x in (now, new))
    last = max(now["played"].values())
    this_season = max(y for _, y, _ in now["season"])
    ranked = {p for p, y, _ in now["season"] if y == this_season}
    added = set(b) - set(a)
    rule = {
        "nobody drops off": not set(a) - set(b),
        "everyone added played in the window and hasn't retired":
            all(now["played"][p] >= last - dt.timedelta(days=live.WINDOW_DAYS) and p not in now["retired"] for p in added),
        "elevens, team ratings and match ranks identical":
            all(now[k] == new[k] for k in ("scores", "teams")) and
            [r for r in now["lineups"] if r[0] != -1] == [r for r in new["lineups"] if r[0] != -1],
        "outfield ranks this season identical": all(a[p][1] == b[p][1] for p in a if p in b and p in ranked
                                                   and "GK" not in (a[p][2], b[p][2])),
        "a fixture two years ahead changes nothing": new["current"] == ahead["current"],
    }
    ages = sorted((last - now["played"][p]).days for p in added)
    out = {"rule": rule, "passed": all(rule.values()), "listed_now": len(a), "listed_new": len(b), "added": len(added),
           "days_since_the_added_last_played": {"least": ages[0], "median": ages[len(ages) // 2], "most": ages[-1]} if ages else None,
           "minutes_changed": sum(a[p][3] != b[p][3] for p in a if p in b), "role_changed": sum(a[p][2] != b[p][2] for p in a if p in b)}
    (HERE / "results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


judge() if sys.argv[1] == "judge" else replay(sys.argv[1])
