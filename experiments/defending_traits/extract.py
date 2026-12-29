"""Read once, read-only, what the defending traits need beyond club_level_speed's extract, for the same
league matches, into inputs.json.gz here (gitignored): fouls won by each player, and each side's
possession and shots. Join on fixture_id, team_id, player_id."""
import gzip
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from thecornerfc import config  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

OUT = Path(__file__).parent / 'inputs.json.gz'


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute("SET LOCAL statement_timeout='120s'")
        data = {'extracted_at': str(conn.execute('select now()').fetchone()[0]),
                'environment': conn.execute('select site.environment()').fetchone()[0],
                'team_columns': ['fixture_id', 'team_id', 'possession_pct', 'total_shots', 'shots_inside_box',
                                 'shots_on_goal', 'expected_goals']}
        where = "f.league_id=any(%s) and f.status_short='FT' and f.kickoff>='2020-01-01' and f.kickoff<now()"
        # only the appearances with a foul won: the rest are none
        data['fouls_drawn'] = conn.execute(f'''select fp.fixture_id,fp.player_id,fp.fouls_drawn
            from fixture_players fp join fixtures f on f.fixture_id=fp.fixture_id
            where {where} and fp.fouls_drawn>0''', [config.MATCH_PLAYER_LEAGUES]).fetchall()
        data['teams'] = conn.execute(f'''select s.fixture_id,s.team_id,s.possession_pct::float8,s.total_shots,
            s.shots_inside_box,s.shots_on_goal,s.expected_goals::float8
            from fixture_team_stats s join fixtures f on f.fixture_id=s.fixture_id
            where {where}''', [config.MATCH_PLAYER_LEAGUES]).fetchall()
    encoded = json.dumps(data, default=str, separators=(',', ':')).encode()
    OUT.write_bytes(gzip.compress(encoded))
    print(json.dumps({'environment': data['environment'], 'fouls_drawn_rows': len(data['fouls_drawn']),
                      'team_rows': len(data['teams']), 'sha256': hashlib.sha256(encoded).hexdigest()}))


if __name__ == '__main__':
    main()
