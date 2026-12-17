"""Paired check of a five-point change on the current goalkeeper scale."""
import json
from collections import defaultdict
from statistics import mean

import psycopg

from thecornerfc import config
from thecornerfc.models import predictions


def adjusted(rank, role):
    return max(0, round(rank - 5, 1)) if role == "GK" else rank


def compare(teams, regulars):
    pairs = []
    for xi in teams:
        _, rank, minutes = next(p for p in xi if p[0] == "GK")
        others = [r for role, r, m in xi if role != "GK" and
                  (not regulars or (min(m, minutes) >= 900 and abs(m - minutes) <= 180))]
        if others:
            pairs.append((rank - mean(others), adjusted(rank, "GK") - mean(others)))
    return dict(teams=len(pairs), before=round(mean(a for a, _ in pairs), 3),
                after=round(mean(b for _, b in pairs), 3)) if pairs else None


def replay(conn):
    rows = conn.execute("""
        select f.league_id, last.inputs from fixtures f
        cross join lateral (
            select s.inputs from match_prediction_snapshots s
            where s.fixture_id=f.fixture_id and s.source='prospective' and s.effective_at=f.kickoff
            order by s.captured_at desc, s.snapshot_id desc limit 1
        ) last where f.league_id=any(%s) and f.status_short='NS'
        and f.kickoff between now() and now() + interval '14 days'""", [config.MATCH_PLAYER_LEAGUES])
    n = changed = 0
    for league, d in rows:
        lines = d.get("predicted_lines")
        if not lines or any(None in side for side in lines):
            continue
        args = (d["home_match_rank"], d["away_match_rank"], d["home_records"], d["away_records"],
                d["league_home_goals"], d["league_away_goals"], league,
                d["home_missing"] or 0, d["away_missing"] or 0, d["sides"])
        old = predictions.predict_match(*args, lines)
        new = [[adjusted(side[0], "GK"), *side[1:]] for side in lines]
        changed += any(predictions.predict_match(*args, pair) != old
                       for pair in (new, [new[0], lines[1]], [lines[0], new[1]]))
        n += 1
    return dict(fixtures=n, changed=changed)


def evaluate(conn):
    rows = conn.execute("""
        with upcoming as (
            select distinct on (p.team_id) p.team_id,f.fixture_id,f.league_id
            from predicted_lineups p join fixtures f using(fixture_id)
            where f.status_short='NS' and f.kickoff>now() and f.league_id=any(%s)
            order by p.team_id,f.kickoff,f.fixture_id)
        select u.league_id,u.team_id,l.position,p.season_rank::float8,p.minutes
        from upcoming u join predicted_lineups l using(team_id,fixture_id)
        join player_season_ranks p on p.player_id=l.player_id and p.season=2026
        where p.season_rank is not null""", [config.MATCH_PLAYER_LEAGUES])
    teams = defaultdict(list)
    for league, team, role, rank, mins in rows:
        teams[league, team].append((role, rank, mins))
    full = {k: xi for k, xi in teams.items() if len(xi) == 11 and sum(p[0] == "GK" for p in xi) == 1}
    scores = [(r, adjusted(r, role), role) for xi in full.values() for role, r, _ in xi]
    keepers = sorted({(a, b) for a, b, role in scores if role == "GK"})
    matched = compare(full.values(), True)
    matches = replay(conn)
    assert matched["teams"] >= 100 and abs(matched["after"]) < abs(matched["before"])
    assert all(x[1] < y[1] for x, y in zip(keepers, keepers[1:]))
    assert all(a == b for a, b, role in scores if role != "GK")
    assert matches["fixtures"] >= 20 and matches["changed"] == 0
    return dict(all_teams=compare(full.values(), False), matched=matched, matches=matches,
                top_ten_keepers=[sum(p[2] == "GK" for p in sorted(scores, key=lambda p: -p[i])[:10])
                                 for i in (0, 1)],
                matched_by_league={lg: compare([xi for (l, _), xi in full.items() if l == lg], True)
                                   for lg in config.MATCH_PLAYER_LEAGUES})


if __name__ == "__main__":
    with psycopg.connect(config.READ_ONLY_DATABASE_URL) as conn:
        conn.read_only = True
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        print(json.dumps(evaluate(conn), indent=2))
