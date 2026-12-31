"""Read-only extracts for the player tests, kept in .cache (not in git).

    python experiments/no_penalties/extract.py production    # scored penalties: {fixture: {player: n}}
    python experiments/no_penalties/extract.py staging       # PitchAPI's non-penalty xG and goals, as stored
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from thecornerfc.pipeline import db  # noqa: E402

CACHE = REPO / ".cache/experiments"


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
            out = {f: p for f, p in conn.execute("select fixture_id, players from fixture_real_xg order by 1") if p}
    name = {"production": "penalties.json", "staging": "real_shots.json"}[which]
    (CACHE / name).write_text(json.dumps(out, sort_keys=True))
    print(name, len(out), "matches")


if __name__ == "__main__":
    main(sys.argv[1])
