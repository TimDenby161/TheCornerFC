"""Beat the Model (T-095, db/migrations/20261123_beat_the_model.sql): after each match-day run has
refreshed the site's match rows, the database freezes the model's score of every Premier League
match that has kicked off and marks the picks of the ones that have finished (public.btm_score).
It adds only what is new, so running it every half hour costs a few small reads when nothing has
finished. A failure is logged and never stops the run."""
import logging

from .. import config

log = logging.getLogger(__name__)


def score_safely(conn):
    """How many picks were marked; None when it didn't run (read-only, not applied yet, or failed)."""
    try:
        config.require_db_write("score Beat the Model")
    except config.SafetyError as exc:
        log.info("Beat the Model not scored: %s", exc)
        return None
    try:
        (ready,) = conn.execute("select to_regprocedure('public.btm_score()')").fetchone()
        if ready is None:
            log.info("Beat the Model not scored: db/migrations/20261123_beat_the_model.sql isn't applied")
            return None
        (marked,) = conn.execute("select public.btm_score()").fetchone()
        conn.commit()
        log.info("Beat the Model: %d picks marked", marked)
        return marked
    except Exception:
        conn.rollback()
        log.exception("Beat the Model not scored")
        return None


def score_lineups_safely(conn):
    """Beat the Model line-ups (T-117, db/migrations/20261130_btm_lineups.sql): freezes the model's XI
    of each Premier League team whose picks have closed (90 minutes before kick-off) and scores the
    teams whose match has finished against the XI that started (public.btm_xi_score). How many XIs it
    added to the totals; None when it didn't run. A failure is logged and never stops the run."""
    try:
        config.require_db_write("score Beat the Model line-ups")
    except config.SafetyError as exc:
        log.info("Beat the Model line-ups not scored: %s", exc)
        return None
    try:
        (ready,) = conn.execute("select to_regprocedure('public.btm_xi_score()')").fetchone()
        if ready is None:
            log.info("Beat the Model line-ups not scored: db/migrations/20261130_btm_lineups.sql isn't applied")
            return None
        (added,) = conn.execute("select public.btm_xi_score()").fetchone()
        conn.commit()
        log.info("Beat the Model line-ups: %d XIs scored", added)
        return added
    except Exception:
        conn.rollback()
        log.exception("Beat the Model line-ups not scored")
        return None


def score_bots_safely(conn):
    """Beat the Model's bots (db/migrations/20261130_btm_bots.sql): Coin Flip Colin, Home Banker Hal and
    Draw Merchant Dee pick every match and XI by fixed rules and are scored as players are, after the
    players (public.btm_bot_score). How many matches and XIs it scored; None when it didn't run. A
    failure is logged and never stops the run."""
    try:
        config.require_db_write("score Beat the Model's bots")
    except config.SafetyError as exc:
        log.info("Beat the Model bots not scored: %s", exc)
        return None
    try:
        (ready,) = conn.execute("select to_regprocedure('public.btm_bot_score()')").fetchone()
        if ready is None:
            log.info("Beat the Model bots not scored: db/migrations/20261130_btm_bots.sql isn't applied")
            return None
        (scored,) = conn.execute("select public.btm_bot_score()").fetchone()
        conn.commit()
        log.info("Beat the Model bots: %d matches and XIs scored", scored)
        return scored
    except Exception:
        conn.rollback()
        log.exception("Beat the Model bots not scored")
        return None
