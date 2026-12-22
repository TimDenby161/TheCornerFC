"""Read once, read-only, the per-appearance columns the player extract leaves out (total shots,
penalties scored and missed), for the same fixtures as club_level_speed/extract.py, into
inputs.json.gz here (gitignored). Join on (fixture_id, team_id, player_id). Prints how often each
column is filled, season by season, so an idea is only registered where the data exists."""
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from thecornerfc import config  # noqa: E402
from thecornerfc.pipeline import db  # noqa: E402

OUT = Path(__file__).parent / 'inputs.json.gz'
COLS = ('shots', 'penalties_scored', 'penalties_missed')


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        conn.execute("SET LOCAL statement_timeout='180s'")
        data = {'extracted_at': str(conn.execute('select now()').fetchone()[0]),
                'environment': conn.execute('select site.environment()').fetchone()[0],
                'columns': ['fixture_id', 'team_id', 'player_id', *COLS]}
        data['apps'] = conn.execute(f'''select fp.fixture_id,fp.team_id,fp.player_id,
            {','.join('fp.' + c for c in COLS)}
            from fixture_players fp join fixtures f on f.fixture_id=fp.fixture_id
            where f.league_id=any(%s) and f.status_short='FT'
            and f.kickoff>='2020-01-01' and f.kickoff<now() and fp.minutes>0
            order by fp.fixture_id,fp.team_id,fp.player_id''', [config.MATCH_PLAYER_LEAGUES]).fetchall()
        seasons = dict(conn.execute('''select fixture_id, season from fixtures
            where league_id=any(%s) and kickoff>='2020-01-01' ''', [config.MATCH_PLAYER_LEAGUES]).fetchall())
    encoded = json.dumps(data, default=str, separators=(',', ':')).encode()
    OUT.write_bytes(gzip.compress(encoded))
    fill = defaultdict(lambda: [0] * (len(COLS) + 1))
    for row in data['apps']:
        f = fill[seasons.get(row[0])]
        f[0] += 1
        for i, v in enumerate(row[3:], 1):
            f[i] += v is not None and v > 0
    print(json.dumps({'environment': data['environment'], 'appearances': len(data['apps']),
                      'sha256': hashlib.sha256(encoded).hexdigest()}))
    print('season appearances ' + ' '.join(f'{c}>0' for c in COLS))
    for s in sorted(fill, key=str):
        n, *k = fill[s]
        print(s, n, ' '.join(f'{x / n:.1%}' for x in k))


if __name__ == '__main__':
    main()
