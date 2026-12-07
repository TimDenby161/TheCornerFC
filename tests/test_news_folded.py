"""The news of a player's games folded into the round and results emails (T-129, owner's decision
2026-12-07: nobody gets more than one email a round): thecornerfc/pipeline/game_lines.py news_sql and
news_lines, and the news email (game_news.py) going on its own only when news has waited a week."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from thecornerfc.pipeline import game_lines, game_news, results_email, round_email

NOW = datetime(2026, 12, 20, 6, 50, tzinfo=timezone.utc)


def conn_with(news_rows, ready="public.email_news_sends"):
    conn = MagicMock()

    def execute(sql, params=None):
        result = MagicMock()
        result.fetchone.return_value = (ready,) if "to_regclass" in sql else (None,)
        result.fetchall.return_value = news_rows if "unnest(%(ids)s" in sql else []
        return result
    conn.execute.side_effect = execute
    return conn


class NewsLinesTest(unittest.TestCase):
    def test_the_news_comes_first_in_the_emails_lines(self):
        conn = conn_with([("u1", "league", "Work Chat", "Sam"), ("u1", "rival", None, None)])
        lines = game_lines.lines_for(conn, ["u1", "u2"], 2026, 14, NOW)
        self.assertEqual(lines["u1"][:2], ["Sam joined your league Work Chat.",
                                           "A friend took your challenge. You'll see how you did against each other after each round."])
        self.assertNotIn("u2", lines)

    def test_no_news_without_the_runs_time_or_before_the_migration(self):
        rows = [("u1", "league", "Work Chat", "Sam")]
        self.assertEqual(game_lines.lines_for(conn_with(rows), ["u1"], 2026, 14), {})
        self.assertEqual(game_lines.lines_for(conn_with(rows, ready=None), ["u1"], 2026, 14, NOW), {})

    def test_any_email_about_their_games_marks_the_news_before_it_told(self):
        sql = game_lines.news_sql("select 1 as id")
        for table in ("email_sends", "email_results_sends", "email_news_sends"):
            self.assertIn(f"from public.{table} s where s.user_id = p.id", sql)
        self.assertIn("s.round > 0", sql)          # the season email (round 0) tells no news
        self.assertIn("%(now)s - %(news_for)s", sql)
        self.assertEqual(game_lines.NEWS_FOR, timedelta(days=14))


class OnItsOwnTest(unittest.TestCase):
    def test_the_news_email_waits_a_week_for_another_email(self):
        self.assertEqual(game_news.HOLD, timedelta(days=7))
        self.assertIn("having min(at) <= %(now)s - %(hold)s", game_news.EVENTS)
        self.assertTrue(game_news.EVENTS.lstrip().startswith("with people as"))


class LoggedAtTheRunsTimeTest(unittest.TestCase):
    """The round and results emails log their sends at the run's time, the time the news they told
    runs up to, so news in between is told next time rather than lost."""

    def test_both_insert_the_runs_time(self):
        import inspect
        for module, table in ((round_email, "email_sends"), (results_email, "email_results_sends")):
            src = inspect.getsource(module.run)
            self.assertIn(f"insert into public.{table} (user_id, season, round, sent_at)", src)
            self.assertIn("lines_for(conn, [row[0] for row in rows], season,", src)
            self.assertRegex(src, r"lines_for\([^)]*, now\)")


if __name__ == "__main__":
    unittest.main()
