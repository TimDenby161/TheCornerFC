"""The inputs of the red card experiment: one read-only read, frozen in inputs.json.gz (gitignored).

    python scripts/environment.py production            # read-only
    python experiments/red_card_rank/extract.py

The research frame's own fixtures, predictions and leagues queries (experiments/research_frame/
extract.py), taken to a later cut, and each sent-off player's minutes where the feed has them.
"""
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research_frame"))
import extract as shared  # noqa: E402  (also puts the repository on the path)

OUT = HERE / "inputs.json.gz"
CUT = "2026-12-31"
QUERIES = {name: shared.QUERIES[name] for name in ("fixtures", "predictions", "leagues")}
QUERIES["sent_off"] = """
    select p.fixture_id, p.team_id = f.home_team_id, p.minutes, p.started, p.yellow_cards, p.red_cards
    from fixture_players p join fixtures f using (fixture_id)
    where (p.red_cards > 0 or p.yellow_cards > 1) and f.status_short in ('FT', 'AET', 'PEN') and f.kickoff < %(cut)s"""
QUERIES["with_players"] = """
    select distinct p.fixture_id from fixture_players p join fixtures f using (fixture_id) where f.kickoff < %(cut)s"""


def main():
    from thecornerfc.pipeline import db
    doc = {"cut": CUT, "formations": {"columns": [], "rows": []}}
    with db.connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("set local statement_timeout = '120s'")
        for name, sql in QUERIES.items():
            cur = conn.execute(sql, {"cut": CUT})
            doc[name] = {"columns": [d.name for d in cur.description],
                         "rows": [[shared.plain(v) for v in row] for row in cur.fetchall()]}
            print(name, len(doc[name]["rows"]), flush=True)
    doc["extracted_at"] = datetime.now(timezone.utc).isoformat()
    with gzip.open(OUT, "wt", encoding="utf-8") as fh:
        json.dump(doc, fh)


if __name__ == "__main__":
    main()
