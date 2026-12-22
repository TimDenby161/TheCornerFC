"""The site-news email (T-127, thecornerfc/pipeline/site_news.py): the issue file, when one is due,
who gets it (only accounts that asked), its caps and log, and the migration."""
import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.pipeline import game_news, round_email, site_news

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261207_site_news.sql"
NOW = datetime(2026, 12, 20, 6, 50, tzinfo=timezone.utc)
TOKEN = "11111111-2222-3333-4444-555555555555"
ISSUE = """Subject: Private leagues are here
Headline: Play your mates in a league of your own
Button: Make a league | https://thecornerfc.com/beat-the-model?game=leagues

Beat the Model now has private leagues.

Share the link in your group chat
and see who beats the model.
"""


def folder(files):
    d = tempfile.TemporaryDirectory()
    for name, text in files.items():
        (Path(d.name) / name).write_text(text)
    return d


class IssueTest(unittest.TestCase):
    def test_an_issue_file(self):
        issue = site_news.parse(ISSUE)
        self.assertEqual(issue["subject"], "Private leagues are here")
        self.assertEqual(issue["headline"], "Play your mates in a league of your own")
        self.assertEqual(issue["button"], ("Make a league", "https://thecornerfc.com/beat-the-model?game=leagues"))
        self.assertEqual(issue["paragraphs"], ["Beat the Model now has private leagues.",
                                               "Share the link in your group chat and see who beats the model."])

    def test_a_badly_written_issue_is_refused(self):
        for text in ("Headline: x\n\nBody", "Subject: x\n\n", "Subject: x\nButton: Go | https://example.com\n\nBody",
                     "Subject: x\nFrom: me\n\nBody"):
            with self.assertRaises(site_news.IssueError, msg=text):
                site_news.parse(text)

    def test_the_newest_issue_from_today_back_two_weeks(self):
        with folder({"2026-12-01-old.txt": ISSUE, "2026-12-10-leagues.txt": ISSUE, "2026-12-25-later.txt": ISSUE}) as d:
            self.assertEqual(site_news.due(date(2026, 12, 20), Path(d))[0], "2026-12-10-leagues")
            self.assertEqual(site_news.due(date(2026, 12, 12), Path(d))[0], "2026-12-10-leagues")
            self.assertIsNone(site_news.due(date(2026, 12, 9), Path(d) / "none"))
            self.assertEqual(site_news.due(date(2026, 12, 3), Path(d))[0], "2026-12-01-old")
            self.assertIsNone(site_news.due(date(2026, 11, 30), Path(d)))
        with folder({"leagues.txt": ISSUE}) as d, self.assertRaises(site_news.IssueError):
            site_news.due(date(2026, 12, 20), Path(d))

    def test_the_email_says_why_and_how_to_stop(self):
        subject, text, html, unsub = site_news.compose(site_news.parse(ISSUE), TOKEN)
        self.assertEqual(subject, "Private leagues are here")
        self.assertEqual(unsub, f"https://thecornerfc.com/email/unsubscribe?t={TOKEN}&k=news")
        for part in (text, html):
            self.assertIn("you asked for news from TheCorner FC", part)
            self.assertIn("unsubscribe", part.lower())
        self.assertIn("Make a league", html)

    def test_text_cannot_add_markup(self):
        _, _, html, _ = site_news.compose(site_news.parse("Subject: <b>x</b>\n\n<img src=x> hello"), TOKEN)
        self.assertNotIn("<img", html)
        self.assertNotIn("<b>x</b>", html)


def fake_conn(recipients=None, ready="public.email_site_news_sends", today=0, month=0):
    conn = MagicMock()

    def execute(sql, params=None):
        result = MagicMock()
        if "to_regclass" in sql:
            result.fetchone.return_value = (ready,)
        elif "email_sends where sent_at >= %(start)s" in sql and "xi_" not in sql:
            result.fetchone.return_value = (month,)
        elif "where sent_at >=" in sql:
            result.fetchone.return_value = (today if "email_sends" in sql and "results" not in sql and "news" not in sql and "xi_" not in sql else 0,)
        elif "where subscribed" in sql:
            result.fetchone.return_value = (len(recipients or []),)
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
        self.dir = folder({"2026-12-10-leagues.txt": ISSUE})
        self.folder = Path(self.dir.name)

    def tearDown(self):
        self.env.stop()
        self.write.stop()
        self.dir.cleanup()

    def test_sends_each_once_and_prints_no_address(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn([("u1", "a@example.com", TOKEN), ("u2", "b@example.com", TOKEN)])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(site_news.run(now=NOW, conn=conn, post=post, folder=self.folder), 2)
        self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], "site-news/2026-12-10-leagues/u2")
        self.assertEqual(post.call_args.kwargs["json"]["headers"]["List-Unsubscribe"], f"<https://thecornerfc.com/email/stop?t={TOKEN}&k=news>")
        logged = [c.args[1] for c in conn.execute.call_args_list if "insert into public.email_site_news_sends" in c.args[0]]
        self.assertEqual(logged, [["u1", "2026-12-10-leagues"], ["u2", "2026-12-10-leagues"]])
        self.assertNotIn("@", out.getvalue())

    def test_only_accounts_that_asked(self):
        self.assertIn("e.subscribed", site_news.RECIPIENTS)
        self.assertIn("'news_email') = 'true'", site_news.TOKENS)
        self.assertIn("email_confirmed_at is not null", site_news.RECIPIENTS)

    def test_the_caps_and_the_warning_on_the_last_day(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        many = [("u", "x@example.com", TOKEN)] * 10
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(site_news.run(now=NOW, conn=fake_conn(many, today=round_email.DAILY_CAP - 3), post=post, folder=self.folder), 3)
            self.assertEqual(site_news.run(now=NOW, conn=fake_conn(many, month=game_news.MONTH_CAP - 1), post=post, folder=self.folder), 1)
            self.assertNotIn("paid plan", out.getvalue())
            last = datetime(2026, 12, 24, 6, 50, tzinfo=timezone.utc)
            site_news.run(now=last, conn=fake_conn(many, today=round_email.DAILY_CAP - 3), post=post, folder=self.folder)
        self.assertIn("paid plan", out.getvalue())

    def test_no_issue_no_database(self):
        post, conn = MagicMock(), MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(site_news.run(now=datetime(2026, 12, 9, tzinfo=timezone.utc), conn=conn, post=post, folder=self.folder), 0)
        conn.execute.assert_not_called()
        post.assert_not_called()

    def test_a_dry_run_sends_and_writes_nothing(self):
        post = MagicMock()
        conn = fake_conn([("u1", "a@example.com", TOKEN)])
        with redirect_stdout(io.StringIO()):
            site_news.run(dry_run=True, now=NOW, conn=conn, post=post, folder=self.folder)
        post.assert_not_called()
        self.assertFalse(any("insert" in c.args[0] for c in conn.execute.call_args_list))

    def test_the_issues_in_the_repository_are_well_formed(self):
        site_news.due(date(2100, 1, 1))      # raises if any file in site-news/ is misnamed
        for path in site_news.ISSUES.glob("*.txt") if site_news.ISSUES.is_dir() else []:
            site_news.parse(path.read_text())


class MigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_shut_apart_from_the_stop(self):
        sql = MIGRATION.read_text()
        self.assertEqual(sql.count("ENABLE ROW LEVEL SECURITY"), 2)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.email_site_news_stop(uuid)"])
        self.assertEqual(sql.count("CREATE OR REPLACE FUNCTION"), sql.count("SET search_path = ''"))

    def test_the_drafts_cleanup_only_drops_an_empty_draft(self):
        sql = (ROOT / "db/migrations/20261207_site_news_draft_cleanup.sql").read_text()
        self.assertIn("has rows: stop and ask", sql)
        self.assertEqual(sorted(re.findall(r"DROP (?:TABLE|FUNCTION|INDEX) IF EXISTS public\.(\w+)", sql)),
                         ["email_news", "email_news_get", "email_news_set", "email_news_stop", "email_site_news_sends_sent_at"])

    def test_consent_is_recorded_with_when_and_how(self):
        sql = MIGRATION.read_text()
        self.assertIn("how        text NOT NULL CHECK (how IN ('signup', 'account', 'unsubscribe'))", sql)
        self.assertIn("subscribed boolean NOT NULL DEFAULT false", sql)


if __name__ == "__main__":
    unittest.main()
