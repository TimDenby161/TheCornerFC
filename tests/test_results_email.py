"""The results email (T-123, thecornerfc/pipeline/results_email.py): which round is due, what each email
says, who gets it (players who didn't ask for the round email), the shared cap, the migration's
shape, and that the logs never hold an address."""
import io
import re
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.pipeline import results_email, round_email

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261207_results_email.sql"
NOW = datetime(2026, 12, 8, 6, 30, tzinfo=timezone.utc)
LAST = datetime(2026, 12, 7, 16, 30, tzinfo=timezone.utc)
TOKEN = "11111111-2222-3333-4444-555555555555"


def row(**k):
    base = dict(id="u1", email="fan@example.com", token=TOKEN, name="Fan",
                points=7, exact=1, results=5, played=10, model_exact=1, model_results=4,
                xi_correct=17, xi_model=15, xi_played=2, pos=4, players=12)
    base.update(k)
    return tuple(base.values())


class DueTest(unittest.TestCase):
    def test_a_round_is_due_once_scored_and_for_five_days(self):
        self.assertEqual(results_email.due((2026, 15, LAST), NOW), (2026, 15))
        self.assertIsNone(results_email.due((2026, 15, NOW - timedelta(hours=2)), NOW))      # not scored yet
        self.assertIsNone(results_email.due((2026, 15, NOW - timedelta(days=5, minutes=1)), NOW))
        self.assertIsNone(results_email.due(None, NOW))

    def test_only_a_round_all_played_counts(self):
        sql = results_email.LAST_ROUND
        self.assertIn("bool_and(coalesce(m.status, '') in ('FT', 'AET', 'PEN'))", sql)
        self.assertIn("not in ('PST', 'CANC', 'ABD', 'AWD', 'WO')", sql)


class ComposeTest(unittest.TestCase):
    def test_the_player_against_the_model_on_the_same_picks(self):
        subject, text, html, unsub = results_email.compose(row(), 2026, 15)
        self.assertEqual(subject, "Your round 15 results in Beat the Model")
        # the model: 1 exact (3) and 3 more right results (1 each) = 6
        self.assertIn("Scores: you 7 points from 10 matches you picked, the model 6 on the same matches.", text)
        self.assertIn("Line-ups: 17 of 22 starters right, the model 15.", text)
        self.assertIn("You beat the model.", text)
        self.assertIn("Season so far: 4th of 12.", text)
        self.assertEqual(unsub, f"https://thecornerfc.com/email/unsubscribe?t={TOKEN}&k=results")
        for part in (text, html):
            self.assertIn("unsubscribe", part.lower())
        self.assertIn("17/22", html)
        self.assertIn("Round 15: how you did", html)

    def test_it_is_a_service_message_not_an_invitation(self):
        _, text, html, _ = results_email.compose(row(), 2026, 15)
        for part in (text, html):
            self.assertNotIn("Make your picks", part)
            self.assertNotIn("is open", part)
        self.assertIn("beat-the-model?game=table", html)

    def test_line_ups_only_and_behind(self):
        _, text, _, _ = results_email.compose(row(played=None, points=None, xi_correct=8, xi_model=9, xi_played=1), 2026, 15)
        self.assertNotIn("Scores:", text)
        self.assertIn("The model beat you this time.", text)

    def test_no_name_yet(self):
        _, text, html, _ = results_email.compose(row(name=None, pos=None), 2026, 15)
        self.assertIn("Hi there,", text)
        self.assertIn("Choose a name", html)

    def test_a_name_cannot_add_markup(self):
        _, _, html, _ = results_email.compose(row(name='<a href="x">Fan</a>'), 2026, 15)
        self.assertNotIn('<a href="x">', html)
        self.assertNotIn("<img", html)


def fake_conn(last=(2026, 15, LAST), recipients=None, sent_today=0, results_today=0, ready="public.email_results_sends"):
    conn = MagicMock()
    answers = {"to_regclass": (ready,), "site.matches": last, "where weekly": (3,),
               "email_sends where sent_at": (sent_today,), "email_results_sends where sent_at": (results_today,),
               "to_regclass('public.email_news_sends')": (None,), "to_regclass('public.email_site_news_sends')": (None,),
               "to_regclass('public.xi_email_sends')": (None,)}

    def execute(sql, params=None):
        result = MagicMock()
        for key, value in answers.items():
            if key in sql:
                result.fetchone.return_value = value
        result.fetchall.return_value = (recipients or [])[: params.get("limit", 99)] if isinstance(params, dict) else []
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

    def test_sends_the_design_and_text_logs_each_and_prints_no_address(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(recipients=[row(), row(id="u2", email="other@example.com")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(results_email.run(now=NOW, conn=conn, post=post), 2)
        sent = post.call_args.kwargs
        self.assertIn("<!DOCTYPE html>", sent["json"]["html"])
        self.assertIn("Hi Fan,", sent["json"]["text"])
        self.assertEqual(sent["json"]["headers"]["List-Unsubscribe"], f"<https://thecornerfc.com/email/stop?t={TOKEN}&k=results>")
        self.assertEqual(sent["headers"]["Idempotency-Key"], "results-email/2026-15/u2")
        sql = [c.args[0] for c in conn.execute.call_args_list]
        self.assertEqual(sum("insert into public.email_results_sends" in q for q in sql), 2)
        self.assertEqual(sum("insert into public.email_results (user_id)" in q for q in sql), 1)
        self.assertNotIn("@", out.getvalue())
        self.assertNotIn(TOKEN, out.getvalue())

    def test_players_who_asked_for_the_round_email_are_left_out(self):
        for sql in (results_email.RECIPIENTS, results_email.TOKENS):
            self.assertIn("e.user_id = p.user_id and e.weekly", sql)
        self.assertIn("not er.off", results_email.RECIPIENTS)
        self.assertIn("email_confirmed_at is not null", results_email.RECIPIENTS)

    def test_it_shares_the_round_emails_daily_cap(self):
        conn = fake_conn(recipients=[row()] * 10, sent_today=round_email.DAILY_CAP - 6, results_today=2)
        post = MagicMock(return_value=MagicMock(status_code=200))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(results_email.run(now=NOW, conn=conn, post=post), 4)
        self.assertIn("free plan runs out", out.getvalue())     # a full day is the early warning

    def test_nothing_is_sent_when_no_round_finished(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(results_email.run(now=NOW, conn=fake_conn(last=None), post=post), 0)
        post.assert_not_called()

    def test_nothing_is_sent_before_the_migration(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(results_email.run(now=NOW, conn=fake_conn(ready=None), post=post), 0)
        post.assert_not_called()

    def test_a_dry_run_sends_and_writes_nothing(self):
        post = MagicMock()
        conn = fake_conn(recipients=[row()])
        out = io.StringIO()
        with redirect_stdout(out):
            results_email.run(dry_run=True, now=NOW, conn=conn, post=post)
        post.assert_not_called()
        self.assertFalse(any("insert" in c.args[0] for c in conn.execute.call_args_list))
        conn.commit.assert_not_called()
        self.assertNotIn(TOKEN, out.getvalue())
        self.assertNotIn("Fan", out.getvalue())

    def test_a_refused_address_is_not_logged_and_the_rest_go(self):
        post = MagicMock(side_effect=[MagicMock(status_code=422), MagicMock(status_code=200)])
        conn = fake_conn(recipients=[row(), row(id="u2")])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(results_email.run(now=NOW, conn=conn, post=post), 1)


class MigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_tables_are_shut_and_only_the_stop_is_open_signed_out(self):
        sql = MIGRATION.read_text()
        self.assertEqual(sql.count("ENABLE ROW LEVEL SECURITY"), 2)
        self.assertIn("REVOKE ALL ON public.email_results, public.email_results_sends FROM %I", sql)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.email_results_stop(uuid)"])

    def test_every_function_pins_its_search_path(self):
        sql = MIGRATION.read_text()
        self.assertEqual(sql.count("CREATE OR REPLACE FUNCTION"), sql.count("SET search_path = ''"))


if __name__ == "__main__":
    unittest.main()
