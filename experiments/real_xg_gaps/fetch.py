"""PitchAPI's shots for the matches our feed has no xG for, into .cache/pitchapi/raw.sqlite. Free:
one request a match, leaving KEEP of the day's allowance for the nightly. Run again to go on."""
import json
import os
import sqlite3
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(REPO / "experiments/research_frame")]
import frame  # noqa: E402
from thecornerfc.pipeline import real_xg  # noqa: E402

STORE = REPO / ".cache/pitchapi/raw.sqlite"
KEEP = 1000
SEASONS = ("2025", "2026")       # as their seasons start; the free plan has this one and the last
# ours: theirs, the same competition in both (checked by name and country)
LEAGUES = {**real_xg.LEAGUES, 2: "l_0bfbkO", 3: "l_38d9HA", 848: "l_2WZ2tt", 62: "l_0275VP", 141: "l_3kyHLd",
           136: "l_0jy5yE", 79: "l_3hvsne", 94: "l_4QexZg", 144: "l_2L6d1F", 179: "l_1LMdEO", 218: "l_3zsMpo",
           207: "l_4d6Bwl", 119: "l_49Zmno", 113: "l_1XsMdH", 244: "l_3Ci5Cg", 365: "l_45xKXM", 106: "l_214sqK",
           345: "l_0F4I4F", 332: "l_4MU9Yh", 283: "l_0kSJLz", 286: "l_2xBPKk", 210: "l_2tFk9k", 197: "l_3xwVF2",
           383: "l_16Sq13", 235: "l_2Mh0jT", 233: "l_46aZMC", 71: "l_1D8Xrl", 128: "l_45VZuL", 262: "l_3v84VE",
           188: "l_4MPd7x"}


def store():
    con = sqlite3.connect(STORE)
    con.execute("create table if not exists r(path text primary key, body blob)")
    return con


def held(con, path):
    row = con.execute("select body from r where path = ?", [path]).fetchone()
    return None if row is None else read(row[0])


def read(body):
    return json.loads(body if isinstance(body, str) else zlib.decompress(body))


def pairs(con, data):
    """{our fixture: (their match, home is their home)} over the lists held."""
    ours = {}
    for i in range(data.n):
        if data.league[i] in LEAGUES and data.day[i] >= "2024-07-01":
            ours.setdefault(int(data.league[i]), []).append(
                (int(data.fixture_id[i]), real_xg.datetime.fromisoformat(data.kickoff[i]), int(data.home[i]), int(data.away[i]),
                 int(data.home_goals[i]), int(data.away_goals[i])))
    out = {}
    for league, fixtures in ours.items():
        for (body,) in con.execute("select body from r where path like ?", [f"/leagues/{LEAGUES[league]}/matches?%"]):
            theirs = [m for m in read(body) if m.get("status") == "finished" and m.get("score_home") is not None]
            for match, (fixture, teams) in real_xg.pair_matches(theirs, fixtures).items():
                out[fixture] = (match, teams)
    return out


def wanted(con, data):
    """The gaps (no xG on both sides) with a match of theirs, newest season first, then all others already held."""
    got = {p for (p,) in con.execute("select path from r where path like '/matches/%/shots'")}
    out = []
    for fixture, (match, _) in pairs(con, data).items():
        i = data.index[fixture]
        if (frame.np.isnan(data.home_xg[i]) or frame.np.isnan(data.away_xg[i])) and f"/matches/{match}/shots" not in got:
            out.append((data.kickoff[i], match))
    return [m for _, m in sorted(out, reverse=True)]


def main():
    con, data = store(), frame.Data()
    api = real_xg.PitchApi(os.environ["PITCHAPI_KEY"])
    listed = {x["id"]: x["seasons"] for x in real_xg._rows(api.get("/leagues"), "leagues")}
    for league in LEAGUES.values():
        for season in listed.get(league, []):
            path = f"/leagues/{league}/matches?season={season}"
            if season[:4] in SEASONS and held(con, path) is None:
                con.execute("insert or replace into r values (?, ?)", [path, json.dumps(real_xg._rows(api.get(path), "matches"))])
                con.commit()
    todo = wanted(con, data)
    print(len(todo), "gaps to fetch;", api.left, "requests left today", flush=True)
    for n, match in enumerate(todo):
        if api.left is not None and api.left <= KEEP:
            break
        con.execute("insert or replace into r values (?, ?)", [f"/matches/{match}/shots", json.dumps(api.get(f"/matches/{match}/shots"))])
        if n % 50 == 0:
            con.commit()
    con.commit()
    print(len(wanted(con, data)), "still to fetch;", api.left, "requests left today")


if __name__ == "__main__":
    main()
