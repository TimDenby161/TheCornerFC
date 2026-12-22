"""The round email (T-116, thecornerfc/pipeline/round_email.py): when a round is due, what each email
says, the daily cap, the opt-in migration's shape, and that the logs never hold an address."""
import io
import re
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.pipeline import round_email

ROOT = Path(__file__).resolve().parents[1]
EMAIL = ROOT / "db/migrations/20261130_round_email.sql"
NOW = datetime(2026, 12, 3, 6, 30, tzinfo=timezone.utc)
FIRST = datetime(2026, 12, 5, 12, 30, tzinfo=timezone.utc)
TOKEN = "11111111-2222-3333-4444-555555555555"


def row(**k):
    base = dict(id="u1", email="fan@example.com", token=TOKEN, name="Fan", points=7, model=6, margin=3, xis=2,
                pos=4, players=12)
    base.update(k)
    return tuple(base.values())


class DueTest(unittest.TestCase):
    def test_a_round_is_due_inside_three_days_only(self):
        self.assertEqual(round_email.due((2026, 14, FIRST), NOW), (2026, 14, FIRST))
        self.assertIsNone(round_email.due((2026, 14, NOW + timedelta(days=3, minutes=1)), NOW))
        self.assertIsNone(round_email.due(None, NOW))

    def test_kick_off_is_told_in_uk_time(self):
        self.assertEqual(round_email.when(FIRST), "Saturday 5 December at 12:30")
        self.assertEqual(round_email.when(datetime(2026, 8, 15, 11, 30, tzinfo=timezone.utc)), "Saturday 15 August at 12:30")


class ComposeTest(unittest.TestCase):
    def test_last_round_against_the_model_and_the_table(self):
        subject, text, unsub = round_email.compose(row(), 2026, 14, FIRST)
        self.assertEqual(subject, "Round 14 is open: can you beat the model?")
        self.assertIn("Hi Fan,", text)
        self.assertIn("Round 13 scores: you 7 points, the model 6: you beat the model.", text)
        self.assertIn("Round 13 line-ups: 2 XIs, 3 starters better than the model.", text)
        self.assertIn("Season so far: 4th of 12.", text)
        self.assertEqual(unsub, f"https://thecornerfc.com/email/unsubscribe?t={TOKEN}")
        self.assertIn(unsub, text)

    def test_a_player_who_missed_the_last_round(self):
        _, text, _ = round_email.compose(row(name=None, points=None, margin=None, xis=None, pos=None), 2026, 14, FIRST)
        self.assertIn("Hi there,", text)
        self.assertIn("You didn't play round 13. The model scored 6 points.", text)
        self.assertIn("Choose a name", text)

    def test_behind_and_level(self):
        _, text, _ = round_email.compose(row(points=6, margin=-1, xis=1), 2026, 14, FIRST)
        self.assertIn("level with the model.", text)
        self.assertIn("1 XI, 1 starter behind the model.", text)


def fake_conn(next_round=(2026, 14, FIRST), recipients=None, sent_today=0, opted=3, ready="public.email_sends",
              results_today=None, news_today=None):
    conn = MagicMock()
    # later keys win: the results email's log is there only when results_today is given
    answers = {"to_regclass": (ready,), "to_regprocedure": ("btm_board_rows",), "site.matches": next_round,
               "where weekly": (opted,), "sent_at >=": (sent_today,),
               "to_regclass('public.email_results_sends')": (None if results_today is None else "public.email_results_sends",),
               "email_results_sends where sent_at": (results_today,),
               "to_regclass('public.email_news_sends')": (None if news_today is None else "public.email_news_sends",),
               "email_news_sends where sent_at": (news_today,),
               "to_regclass('public.email_site_news_sends')": (None,),
               "to_regclass('public.xi_email_sends')": (None,)}

    def execute(sql, params=None):
        result = MagicMock()
        for key, value in answers.items():
            if key in sql:
                result.fetchone.return_value = value
        result.fetchall.return_value = (recipients or [])[: params["limit"]] if isinstance(params, dict) and "limit" in params else []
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

    def test_sends_logs_each_and_prints_no_address(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(recipients=[row(), row(id="u2", email="other@example.com")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 2)
        self.assertEqual(post.call_count, 2)
        sent = post.call_args.kwargs
        self.assertEqual(sent["json"]["headers"]["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertEqual(sent["json"]["headers"]["List-Unsubscribe"], f"<https://thecornerfc.com/email/stop?t={TOKEN}>")
        self.assertEqual(sent["headers"]["Idempotency-Key"], "round-email/2026-14/u2")
        inserts = [c for c in conn.execute.call_args_list if "insert into public.email_sends" in c.args[0]]
        self.assertEqual(len(inserts), 2)
        self.assertEqual(conn.commit.call_count, 2)
        self.assertNotIn("@", out.getvalue())
        self.assertNotIn(TOKEN, out.getvalue())

    def test_the_daily_cap_leaves_the_rest_for_tomorrow(self):
        conn = fake_conn(recipients=[row()] * 10, sent_today=round_email.DAILY_CAP - 3)
        post = MagicMock(return_value=MagicMock(status_code=200))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 3)

    def test_the_results_emails_sends_count_against_the_same_cap(self):
        conn = fake_conn(recipients=[row()] * 10, sent_today=round_email.DAILY_CAP - 5, results_today=3)
        post = MagicMock(return_value=MagicMock(status_code=200))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 2)

    def test_the_news_emails_sends_count_against_the_same_cap(self):
        conn = fake_conn(recipients=[row()] * 10, sent_today=round_email.DAILY_CAP - 5, results_today=1, news_today=2)
        post = MagicMock(return_value=MagicMock(status_code=200))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 2)

    def test_the_email_goes_as_the_design_with_the_same_words_as_text(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        with redirect_stdout(io.StringIO()):
            round_email.run(now=NOW, conn=fake_conn(recipients=[row(name="<b>Fan</b>")]), post=post)
        body = post.call_args.kwargs["json"]
        self.assertIn("Hi &lt;b&gt;Fan&lt;/b&gt;,", body["html"])     # a name can't add markup
        self.assertIn("Hi <b>Fan</b>,", body["text"])
        self.assertIn("Make your picks", body["html"])
        self.assertIn("You beat the model.", body["html"])
        self.assertIn(f"/email/unsubscribe?t={TOKEN}", body["html"])
        self.assertNotIn("<img", body["html"])

    def test_nothing_is_sent_when_no_round_is_due(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(round_email.run(now=NOW, conn=fake_conn(next_round=(2026, 15, NOW + timedelta(days=6))), post=post), 0)
        post.assert_not_called()

    def test_nothing_is_sent_before_the_migration(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(round_email.run(now=NOW, conn=fake_conn(ready=None), post=post), 0)
        post.assert_not_called()

    def test_a_refused_address_is_not_logged_as_sent_and_the_rest_go(self):
        post = MagicMock(side_effect=[MagicMock(status_code=422), MagicMock(status_code=200)])
        conn = fake_conn(recipients=[row(), row(id="u2")])
        with redirect_stdout(io.StringIO()), self.assertLogs(round_email.log, "WARNING") as logs:
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 1)
        self.assertNotIn("@", "".join(logs.output))

    def test_a_dry_run_sends_and_writes_nothing(self):
        post = MagicMock()
        conn = fake_conn(recipients=[row()])
        out = io.StringIO()
        with redirect_stdout(out):
            round_email.run(dry_run=True, now=NOW, conn=conn, post=post)
        post.assert_not_called()
        conn.commit.assert_not_called()
        self.assertNotIn(TOKEN, out.getvalue())
        self.assertNotIn("Hi Fan", out.getvalue())

    def test_a_send_that_cannot_be_logged_still_counts_and_prints_no_id(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(recipients=[row()])
        inner = conn.execute.side_effect

        def execute(sql, params=None):
            if "insert into public.email_sends" in sql:
                raise RuntimeError("Key (user_id)=(u1) is not present")
            return inner(sql, params)
        conn.execute.side_effect = execute
        with redirect_stdout(io.StringIO()) as out, self.assertLogs(round_email.log, "WARNING") as logs:
            self.assertEqual(round_email.run(now=NOW, conn=conn, post=post), 1)
        conn.rollback.assert_called_once()
        self.assertNotIn("u1", "".join(logs.output) + out.getvalue())


class PlaceTest(unittest.TestCase):
    def test_the_season_place_is_the_leaderboards_once_it_exists(self):
        conn = fake_conn(recipients=[row()])
        with patch.dict("os.environ", {"RESEND_API_KEY": "re_test"}), patch.object(config, "require_db_write"), \
                redirect_stdout(io.StringIO()):
            round_email.run(dry_run=True, now=NOW, conn=conn)
        sent = [c.args[0] for c in conn.execute.call_args_list if "with named as" in c.args[0]]
        self.assertTrue(sent and "btm_board_rows" in sent[0])
        self.assertNotIn("{named}", sent[0])


class MigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(EMAIL.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_tables_are_shut_and_only_unsubscribe_is_open_signed_out(self):
        sql = EMAIL.read_text()
        for table in ("email_prefs", "email_sends"):
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
        self.assertRegex(sql, r"REVOKE ALL ON public\.email_prefs, public\.email_sends FROM %I")
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.email_unsubscribe(uuid)"])

    def test_every_function_pins_its_search_path(self):
        sql = EMAIL.read_text()
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))


if __name__ == "__main__":
    unittest.main()
