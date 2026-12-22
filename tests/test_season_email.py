"""The season email (T-126, thecornerfc/pipeline/season_email.py): when it is due, what it says, who
gets it, its caps and logs, and the season's rival record (game_lines.season_lines)."""
import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.pipeline import game_lines, game_news, round_email, season_email

LAST = datetime(2027, 5, 23, 15, 0, tzinfo=timezone.utc)
NOW = LAST + timedelta(hours=39, minutes=30)
TOKEN = "11111111-2222-3333-4444-555555555555"


def row(**k):
    base = dict(id="u1", email="fan@example.com", token=TOKEN, name="Fan", rounds=30, points=120, model_points=110,
                beaten=17, best=14, best_round=22, xis=12, correct=101, model=98, pos=4, players=250)
    base.update(k)
    return tuple(base.values())


class DueTest(unittest.TestCase):
    def test_only_after_the_last_round_and_for_ten_days(self):
        self.assertEqual(season_email.due((2026, 38, LAST), NOW), 2026)
        self.assertIsNone(season_email.due((2026, 38, LAST), LAST + timedelta(hours=20)))   # its results email first
        self.assertIsNone(season_email.due((2026, 38, LAST), LAST + timedelta(hours=32) + timedelta(days=10, minutes=1)))
        self.assertIsNone(season_email.due((2026, 37, LAST), NOW))
        self.assertIsNone(season_email.due(None, NOW))

    def test_the_season_name(self):
        self.assertEqual(season_email.season_name(2026), "2026/27")
        self.assertEqual(season_email.season_name(2099), "2099/00")


class ComposeTest(unittest.TestCase):
    def test_the_season_against_the_model(self):
        subject, text, html, unsub = season_email.compose(row(), 2026, ["Your leagues: Pub Lads 1st of 6."])
        self.assertEqual(subject, "Your 2026/27 season in Beat the Model")
        self.assertIn("Scores: 120 points from 30 rounds, the model 110 on the same picks.", text)
        self.assertIn("You beat the model in 17 of your 30 rounds. Your best round: 14 points in round 22.", text)
        self.assertIn("Line-ups: 101 of 132 starters right, the model 98.", text)
        self.assertIn("Over the season, you beat the model.", text)
        self.assertIn("Final place: 4th of 250.", text)
        self.assertIn("Your leagues: Pub Lads 1st of 6.", text)
        self.assertIn("101/132", html)
        self.assertIn("Your leagues: Pub Lads 1st of 6.", html)
        self.assertEqual(unsub, f"https://thecornerfc.com/email/unsubscribe?t={TOKEN}&k=results")
        for part in (text, html):
            self.assertIn("unsubscribe", part.lower())

    def test_it_is_a_summary_not_an_invitation(self):
        _, text, html, _ = season_email.compose(row(), 2026)
        for part in (text, html):
            self.assertNotIn("next season", part.lower())
            self.assertNotIn("Make your picks", part)

    def test_line_ups_only_and_no_place(self):
        _, text, _, _ = season_email.compose(row(rounds=0, points=None, xis=3, correct=20, model=25, pos=None), 2026)
        self.assertNotIn("Scores:", text)
        self.assertIn("Over the season, the model beat you.", text)
        self.assertNotIn("Final place", text)

    def test_a_name_cannot_add_markup(self):
        _, _, html, _ = season_email.compose(row(name='<a href="x">Fan</a>'), 2026, ['<img src=x>'])
        self.assertNotIn('<a href="x">', html)
        self.assertNotIn("<img", html)


class RivalsTest(unittest.TestCase):
    def test_the_seasons_record_against_each_rival(self):
        self.assertEqual(game_lines.season_rival_line([("Sam", 12, 3, 10), ("Jo", 0, 1, 2)]),
                         "Against your rivals this season (rounds you both played): Sam: won 12, drew 3, lost 10; Jo: won 0, drew 1, lost 2.")
        self.assertIsNone(game_lines.season_rival_line(None))
        self.assertIn("theirs.round = mine.round", game_lines.RIVALS_SEASON)

    def test_one_query_each_for_every_recipient(self):
        conn = MagicMock()

        def execute(sql, params=None):
            result = MagicMock()
            result.fetchone.return_value = ("x",)
            result.fetchall.return_value = ([("u1", "Sam", 2, 1, 0)] if "count(*) filter" in sql else
                                            [("u1", "Pub Lads", 1, 6)] if "btm_board_rows" in sql else [])
            return result
        conn.execute.side_effect = execute
        self.assertEqual(game_lines.season_lines(conn, ["u1", "u2"], 2026),
                         {"u1": ["Against your rivals this season (rounds you both played): Sam: won 2, drew 1, lost 0.",
                                 "Your leagues: Pub Lads 1st of 6."]})
        self.assertEqual(len(conn.execute.call_args_list), 4)     # two checks, two queries


def fake_conn(recipients=None, last=(2026, 38, LAST), ready="public.email_news_sends", today=0, month=0):
    conn = MagicMock()

    def execute(sql, params=None):
        result = MagicMock()
        if "to_regclass" in sql:
            result.fetchone.return_value = (ready,)
        elif "site.matches" in sql:
            result.fetchone.return_value = last
        elif "email_sends where sent_at >= %(start)s" in sql and "xi_" not in sql:
            result.fetchone.return_value = (month,)
        elif "where sent_at >=" in sql:
            result.fetchone.return_value = (today if "email_sends" in sql and "results" not in sql and "news" not in sql and "xi_" not in sql else 0,)
        result.fetchall.return_value = ((recipients or [])[: params["limit"]] if isinstance(params, dict) and "limit" in params else [])
        return result
    conn.execute.side_effect = execute
    return conn


class RunTest(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"RESEND_API_KEY": "re_test"})
        self.env.start()
        self.write = patch.object(config, "require_db_write")
        self.write.start()

    def tearDown(self):
        self.env.stop()
        self.write.stop()

    def test_sends_logs_the_season_row_and_prints_no_address(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn([row(), row(id="u2")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(season_email.run(now=NOW, conn=conn, post=post), 2)
        self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], "season-email/2026/u2")
        logged = [c.args[1] for c in conn.execute.call_args_list if "insert into public.email_results_sends" in c.args[0]]
        self.assertEqual(logged, [["u1", 2026, 0], ["u2", 2026, 0]])
        self.assertNotIn("@", out.getvalue())
        self.assertNotIn(TOKEN, out.getvalue())

    def test_everyone_who_played_gets_a_token_even_with_the_round_email(self):
        self.assertNotIn("weekly", season_email.TOKENS)
        self.assertNotIn("weekly", season_email.RECIPIENTS)
        self.assertIn("not er.off", season_email.RECIPIENTS)
        self.assertIn("e.round <> 0 and e.sent_at >= %(start)s", season_email.RECIPIENTS)   # not the morning of a results email

    def test_the_daily_and_monthly_caps(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(season_email.run(now=NOW, conn=fake_conn([row()] * 10, today=round_email.DAILY_CAP - 3), post=post), 3)
            self.assertEqual(season_email.run(now=NOW, conn=fake_conn([row()] * 10, month=game_news.MONTH_CAP - 2), post=post), 2)
        self.assertIn("free plan runs short", out.getvalue())

    def test_nothing_out_of_season(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(season_email.run(now=NOW, conn=fake_conn(last=(2026, 20, LAST)), post=post), 0)
            self.assertEqual(season_email.run(now=NOW, conn=fake_conn(ready=None), post=post), 0)
        post.assert_not_called()

    def test_a_dry_run_sends_and_writes_nothing(self):
        post = MagicMock()
        conn = fake_conn([row()])
        with redirect_stdout(io.StringIO()):
            season_email.run(dry_run=True, now=NOW, conn=conn, post=post)
        post.assert_not_called()
        self.assertFalse(any("insert" in c.args[0] for c in conn.execute.call_args_list))
        conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
