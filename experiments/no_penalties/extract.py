"""Read-only extracts for the player tests, kept in .cache (not in git).

    python experiments/no_penalties/extract.py production    # scored penalties: {fixture: {player: n}}
    python experiments/no_penalties/extract.py shots         # PitchAPI's non-penalty xG and goals of each player, from the
                                                             # answers kept in .cache/pitchapi (real_xg_gaps/fetch.py)
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from thecornerfc.pipeline import db  # noqa: E402

CACHE = REPO / ".cache/experiments"


def shots(conn):
    """{fixture: {player: [xG, goals]}}, paired and placed by the nightly's own code (pipeline/real_xg.py)."""
    sys.path.insert(0, str(REPO / "experiments/real_xg_gaps"))
    import fetch
    con, out = fetch.store(), {}
    for league, theirs in fetch.real_xg.LEAGUES.items():
        ours = conn.execute("""select fixture_id, kickoff, home_team_id, away_team_id, home_goals, away_goals from fixtures
                               where league_id = %s and kickoff >= '2024-07-01' and home_goals is not null
                                 and status_short in ('FT', 'AET', 'PEN')""", [league]).fetchall()
        sides = defaultdict(lambda: defaultdict(list))
        for fixture, team, *who in conn.execute(
                """select fp.fixture_id, fp.team_id, fp.player_id, p.name, concat_ws(' ', p.firstname, p.lastname)
                   from fixture_players fp join players p using (player_id) where fp.fixture_id = any(%s)""", [[f[0] for f in ours]]):
            sides[fixture][team].append(tuple(who))
        for (body,) in con.execute("select body from r where path like ?", [f"/leagues/{theirs}/matches?%"]).fetchall():
            listed = [m for m in fetch.read(body) if m.get("status") == "finished" and m.get("score_home") is not None]
            for match, (fixture, teams) in fetch.real_xg.pair_matches(listed, ours).items():
                answer = fetch.held(con, f"/matches/{match}/shots")
                if answer and answer.get("periods") and len(sides[fixture]) == 2:
                    out[fixture] = fetch.real_xg.match_players(answer, teams, sides[fixture])[0]
    return out


def main(which):
    CACHE.mkdir(parents=True, exist_ok=True)
    with db.connect() as conn:
        if which == "production":
            out = defaultdict(dict)
            for fixture, player, n in conn.execute(
                    """select e.fixture_id, e.player_id, count(*) from fixture_events e join fixtures f using (fixture_id)
                       where e.type = 'Goal' and e.detail = 'Penalty' and e.player_id is not null
                         and not (f.status_short = 'PEN' and e.elapsed >= 120) group by 1, 2 order by 1, 2"""):
                out[fixture][player] = n
        else:
            out = shots(conn)
    name = {"production": "penalties.json", "shots": "real_shots.json"}[which]
    (CACHE / name).write_text(json.dumps(out, sort_keys=True))
    print(name, len(out), "matches")


if __name__ == "__main__":
    main(sys.argv[1])
