"""Read once, read-only, everything run.py needs, into .cache/recent_form_inputs.pickle (local,
gitignored, feed data: never committed). No API call, nothing written to the database.

    python scripts/environment.py production    # experiments read production
    python experiments/recent_form/extract.py
"""
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from thecornerfc.pipeline import db  # noqa: E402
from thecornerfc.pipeline.cache import CACHE_DIR, rank_history  # noqa: E402
from thecornerfc.models import player_ratings as pr  # noqa: E402

OUT = CACHE_DIR / "recent_form_inputs.pickle"


def main():
    conn = db.connect()
    conn.read_only = True                # whatever this machine is switched to, this run writes nothing
    environment = conn.execute("select site.environment()").fetchone()[0]
    appearances = pr._appearances(conn)
    retired = pr.retired_players(conn, appearances)
    team_rank = {(r[0], r[1]): r[8] for r in rank_history(conn)}

    call = {}

    def capture(*args, **kwargs):        # what the live model is given, without running it
        call.update(args=args, kwargs=kwargs)
        return []
    saved = pr.season_model
    pr.season_model = capture
    try:
        pr._season_ranks(conn, {}, appearances, team_rank, retired)
    finally:
        pr.season_model = saved
    kw = call["kwargs"]
    fixtures = conn.execute(
        """select fixture_id, kickoff, season, league_id, home_team_id, away_team_id
           from fixtures where status_short in ('FT', 'AET', 'PEN')""").fetchall()
    conn.rollback()
    data = {
        "environment": environment,
        "appearances": appearances, "retired": retired, "team_rank": team_rank,
        "born": kw["born"], "careers": kw["careers"], "other_seasons": kw["other_seasons"],
        "fixtures": fixtures,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "wb") as fh:
        pickle.dump(data, fh, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"environment {environment}: {len(appearances):,} appearances, {len(fixtures):,} fixtures -> {OUT}")


if __name__ == "__main__":
    main()
