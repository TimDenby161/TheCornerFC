"""Read once, read-only, each league season's places from the stored standings (the feed's
description of each table position: promotion, relegation, European places, play-offs), into
inputs.json.gz here (gitignored). Prints coverage by season for the leagues in research_frame."""
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from thecornerfc.pipeline import db  # noqa: E402

OUT = Path(__file__).parent / 'inputs.json.gz'


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    with conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        conn.execute("SET LOCAL statement_timeout='120s'")
        env = conn.execute('select site.environment()').fetchone()[0]
        est = conn.execute("select reltuples from pg_class where relname='standings'").fetchone()[0]
        rows = conn.execute('''select league_id, season, group_name, rank, description, count(*) over
            (partition by league_id, season, group_name) as size
            from standings order by league_id, season, group_name, rank''').fetchall()
    data = {'environment': env, 'columns': ['league_id', 'season', 'group_name', 'rank', 'description', 'size'],
            'rows': [list(r) for r in rows]}
    encoded = json.dumps(data, default=str, separators=(',', ':')).encode()
    OUT.write_bytes(gzip.compress(encoded))
    tables, described = defaultdict(set), defaultdict(set)
    for lg, s, g, rank, desc, size in rows:
        tables[s].add((lg, g))
        if desc:
            described[s].add((lg, g))
    print(json.dumps({'environment': env, 'rows': len(rows), 'reltuples': est,
                      'sha256': hashlib.sha256(encoded).hexdigest()}))
    for s in sorted(tables):
        print(s, 'tables', len(tables[s]), 'with a description', len(described[s]))


if __name__ == '__main__':
    main()
