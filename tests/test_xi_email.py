import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from thecornerfc.pipeline import owner_report, round_email, xi_email

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261222_xi_email_and_sources.sql"
NOW = datetime(2026, 12, 25, 6, 30, tzinfo=timezone.utc)
FIRST = datetime(2026, 12, 26, 12, 30, tzinfo=timezone.utc)      # deadline 11:00 the next day: 28.5 hours away


class Result:
    def __init__(self, rows=(), rowcount=0):
        self.rows, self.rowcount = list(rows), rowcount

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class Conn:
    """Answers each statement by the first matching piece of its SQL."""

    def __init__(self, answers):
        self.answers, self.statements, self.commits = answers, [], 0

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        for piece, rows in self.answers:
            if piece in sql:
                return Result(rows)
        return Result()

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


def xi(prefix):
    positions = ["GK", "RB", "CB", "CB", "LB", "DM", "CM", "AM", "RW", "LW", "ST"]
    return [(f"{prefix}{i}", pos, 50 - i) for i, pos in enumerate(positions)]


def answers(pending=(), recipients=(), next_round=(2026, 18, FIRST), confirms=0):
    matches = [(1, FIRST, "Arsenal", "Chelsea", 150), (2, FIRST, "Liverpool", "Spurs", 140),
               (3, FIRST, "Fulham", "Brentford", 90)]
    lineup = [(1, True, *p) for p in xi("A")] + [(1, False, *p) for p in xi("C")] + \
             [(2, True, *p) for p in xi("L")] + [(2, False, *p) for p in xi("S")]
    return [("to_regclass('public.xi_email_list')", [("xi_email_list",)]),
            ("to_regclass", [(None,)]),
            ("from public.email_sends", [(0,)]),
            ("what = 'confirm' and sent_at", [(confirms,)]),
            ("l.confirm_sent_at is null", list(pending)),
            ("min(m.kickoff)", [next_round]),
            ("fixture_team_ratings", matches),
            ("predicted_lineups", lineup),
            ("count(*) from public.xi_email_list", [(len(recipients),)]),
            ("l.confirmed_at is not null", list(recipients))]


class Posted:
    def __init__(self):
        self.bodies = []

    def __call__(self, url, json, headers, timeout):
        self.bodies.append((json, headers))
        return mock.Mock(status_code=200)


class XiEmailTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict("os.environ", {"RESEND_API_KEY": "k"})
        patcher.start()
        self.addCleanup(patcher.stop)
        guard = mock.patch.object(xi_email.config, "require_db_write")
        guard.start()
        self.addCleanup(guard.stop)

    def test_migration_in_schema(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_migration_keeps_the_public_key_out(self):
        sql = MIGRATION.read_text()
        self.assertTrue(sql.startswith("-- Repeatable."))
        for table in ("xi_email_list", "xi_email_sends", "site_src_visits", "account_sources"):
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
            self.assertIn(f"REVOKE ALL ON public.{table} FROM PUBLIC, anon, authenticated;", sql)
        self.assertEqual(sql.count("SECURITY DEFINER SET search_path = ''"), 6)

    def test_the_deadline_is_due_once_a_day_before(self):
        self.assertEqual(xi_email.due((2026, 18, FIRST), NOW)[2], FIRST - timedelta(minutes=90))
        self.assertIsNone(xi_email.due((2026, 18, FIRST), NOW - timedelta(days=1)))
        self.assertIsNone(xi_email.due((2026, 18, FIRST), NOW + timedelta(days=1)))
        self.assertIsNone(xi_email.due(None, NOW))

    def test_a_new_address_gets_only_its_confirmation(self):
        post, conn = Posted(), Conn(answers(pending=[(7, "a@example.com", "tok")]))
        xi_email.run(confirm_only=True, now=NOW, conn=conn, post=post)
        self.assertEqual(len(post.bodies), 1)
        body, headers = post.bodies[0]
        self.assertIn("https://thecornerfc.com/email/xi?t=tok", body["text"])
        self.assertIn("/email/stop?t=tok&k=xi", body["headers"]["List-Unsubscribe"])
        self.assertEqual(headers["Idempotency-Key"], "xi-email/confirm/7")
        self.assertTrue(any("confirm_sent_at = now()" in sql for sql, _ in conn.statements))
        self.assertTrue(any("delete from public.xi_email_list" in sql for sql, _ in conn.statements))

    def test_confirmations_stop_at_their_own_cap(self):
        conn = Conn(answers(pending=[(7, "a@example.com", "tok")], confirms=xi_email.CONFIRM_CAP))
        xi_email.run(confirm_only=True, now=NOW, conn=conn, post=Posted())
        limits = [p for sql, p in conn.statements if "l.confirm_sent_at is null" in sql]
        self.assertEqual(limits, [{"limit": 0}])

    def test_the_round_email_has_two_free_xis_the_rest_locked_and_an_unsubscribe(self):
        post = Posted()
        xi_email.run(now=NOW, conn=Conn(answers(recipients=[(9, "b@example.com", "t9")])), post=post)
        self.assertEqual(len(post.bodies), 1)
        body, headers = post.bodies[0]
        self.assertEqual(body["subject"], "Round 18 predicted XIs: Arsenal v Chelsea and Liverpool v Spurs")
        self.assertIn("Arsenal: A0; A1, A2, A3, A4; A5, A6, A7; A8, A9, A10", body["text"])
        self.assertIn("Locked: Fulham v Brentford.", body["text"])
        self.assertIn("view=subscribe&src=email", body["text"])
        self.assertIn("/email/unsubscribe?t=t9&k=xi", body["text"])
        self.assertIn("/email/unsubscribe?t=t9&amp;k=xi", body["html"])
        self.assertEqual(headers["Idempotency-Key"], "xi-email/2026-18/9")

    def test_nothing_before_the_migration(self):
        post = Posted()
        conn = Conn([("to_regclass", [(None,)])])
        xi_email.run(now=NOW, conn=conn, post=post)
        self.assertEqual(post.bodies, [])

    def test_the_shared_cap_counts_these_emails(self):
        conn = Conn([("to_regclass", [("x",)]), ("count(*)", [(2,)])])
        self.assertEqual(round_email.sent_today(conn, NOW), 10)
        self.assertTrue(any("xi_email_sends" in sql for sql, _ in conn.statements))


class SourcesReportTests(unittest.TestCase):
    def test_sources_are_read_only_and_listed_with_direct_last(self):
        class Tx(Conn):
            def transaction(self):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        conn = Tx([("to_regclass", [(True,)]), ("site_src_visits", [("x-post", 40), ("ig-bio", 5)]),
                   ("account_sources", [("x-post", 3, 1), ("direct", 2, 0)]),
                   ("xi_email_list", [("x-post", 4, 2)])])
        sources = owner_report.source_figures(conn, datetime(2026, 12, 22, tzinfo=timezone.utc))
        self.assertEqual(conn.statements[0][0], "SET TRANSACTION READ ONLY")
        self.assertEqual(sources["x-post"], [40, 3, 4, 2, 1])
        week = {"visits": 100, "page_views": 300, "prev_visits": 90, "prev_page_views": 250, "refs": []}
        lines = owner_report._source_lines(sources, week)
        self.assertIn("x-post: 40 / 3 / 4 (2) / 1", lines)
        self.assertIn("direct: 55 / 2 / 0 (0) / 0", lines)
        self.assertEqual(lines[-2], "direct: 55 / 2 / 0 (0) / 0")
        self.assertIn("LIKE 'timdenby161%%'", owner_report.SOURCE_ACCOUNTS_SQL)

    def test_headless_browsers_are_taken_out_of_the_figures(self):
        def group(name, views, visits):
            return {"count": views, "sum": {"visits": visits}, "dimensions": {"userAgentBrowser": name}}

        def post(url, json, headers, timeout):
            week = [group("HeadlessChrome", 8000, 10), group("Chrome", 900, 300)]
            return mock.Mock(raise_for_status=lambda: None, json=lambda: {"data": {"viewer": {"accounts": [{
                "day": [group("HeadlessChrome", 1000, 1), group("Safari", 100, 40)], "week": week,
                "prev": [group("Chrome", 1000, 290)],
                "paths": [{"count": 5000, "sum": {"visits": 5}, "dimensions": {"requestPath": "/"}}]}]}}})

        start, end = datetime(2026, 12, 21, tzinfo=timezone.utc), datetime(2026, 12, 22, tzinfo=timezone.utc)
        bots = owner_report.browser_views(start, end, token="t", account="a", site="s", post=post)
        self.assertEqual(bots["week"], (8000, 10))
        self.assertEqual(bots["day"], (1000, 1))
        web, week = owner_report.without_robots({"visits": 41, "page_views": 1100},
                                                {"visits": 310, "page_views": 8900, "prev_visits": 290,
                                                 "prev_page_views": 1000, "refs": []}, bots)
        self.assertEqual(web, {"visits": 40, "page_views": 100})
        self.assertEqual((week["visits"], week["page_views"]), (300, 900))
        refused = lambda *a, **k: mock.Mock(raise_for_status=lambda: None, json=lambda: {"errors": [{}], "data": None})
        self.assertIsNone(owner_report.browser_views(start, end, token="t", account="a", site="s", post=refused))
        subject, text = owner_report.compose(date(2026, 12, 21), {"new_accounts": 0, "new_confirmed": 0, "accounts": 1,
                                             "yours": 0, "paid": 0, "monthly": 0, "yearly": 0, "cancelling": 0,
                                             "paid_changed": 0}, {"visits": 41, "page_views": 1100}, bots=bots)
        self.assertIn("Page views: 100", text)
        self.assertIn("HeadlessChrome 8,000", text)


if __name__ == "__main__":
    unittest.main()
