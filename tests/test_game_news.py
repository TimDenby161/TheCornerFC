"""The league and challenge emails (T-124): the news email (thecornerfc/pipeline/game_news.py), the
league and head-to-head lines the results and round emails add (game_lines.py), and the migration
(db/migrations/20261207_btm_challenges.sql)."""
import io
import re
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from thecornerfc import config
from thecornerfc.pipeline import game_lines, game_news, results_email, round_email

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261207_btm_challenges.sql"
NOW = datetime(2026, 12, 8, 6, 45, tzinfo=timezone.utc)
TOKEN = "11111111-2222-3333-4444-555555555555"


class LinesTest(unittest.TestCase):
    def test_league_places_and_head_to_heads_as_sentences(self):
        self.assertEqual(game_lines.league_line([("Pub Lads", 2, 6), ("Work", 1, 4)]),
                         "Your leagues: Pub Lads 2nd of 6, Work 1st of 4.")
        self.assertEqual(game_lines.rival_line(15, [("Sam", 7, 5), ("Jo", 7, 9), ("Al", 4, 4)]),
                         "Your challenges in round 15: you beat Sam 7-5, Jo beat you 9-7, level with Al 4-4.")
        self.assertIsNone(game_lines.league_line([]))
        self.assertIsNone(game_lines.rival_line(15, None))

    def test_who_won_the_round_in_each_league(self):
        line = game_lines.winners_line("u1", 15, {"Pub Lads": [("u1", "Fan", 9)], "Work": [("u2", "Sam", 7), ("u3", None, 7)]})
        self.assertEqual(line, "Round 15 in your leagues: You won Pub Lads with 9 points; Sam and a new player won Work with 7 points.")
        self.assertEqual(game_lines.winners_line("u1", 15, {"L": [("u1", "Fan", 1), ("u2", "Sam", 1)]}),
                         "Round 15 in your leagues: You shared the top spot in L with 1 point.")
        self.assertIsNone(game_lines.winners_line("u1", 15, {"L": [("u2", "Sam", 0)]}))     # nobody scored
        self.assertIsNone(game_lines.winners_line("u1", 15, None))
        self.assertIn("s.players > 1", game_lines.WINNERS)

    def test_milestones(self):
        beat = [(12, 5, 3), (13, 6, 4), (14, 7, 5), (15, 9, 6)]
        self.assertEqual(game_lines.milestones(15, beat),
                         ["Milestone: you've beaten the model 4 rounds running.", "Milestone: 9 points is your best round yet."])
        # a round missed or lost ends the run; one round is no run; not the best when level with it
        self.assertEqual(game_lines.milestones(15, [(12, 5, 3), (14, 7, 5), (15, 8, 6)]), ["Milestone: you've beaten the model 2 rounds running."])
        self.assertEqual(game_lines.milestones(15, [(13, 9, 4), (14, 2, 5), (15, 8, 6)]), [])
        self.assertEqual(game_lines.milestones(15, [(11, 9, 9), (12, 2, 5), (13, 4, 5), (14, 3, 5), (15, 9, 9)]), [])
        self.assertEqual(game_lines.milestones(15, [(14, 9, 2)]), [])        # didn't play this round
        self.assertEqual(game_lines.milestones(15, None), [])

    def test_one_query_each_for_every_recipient_together(self):
        conn = MagicMock()
        answers = {"to_regclass": ("x",), }

        def execute(sql, params=None):
            result = MagicMock()
            result.fetchone.return_value = answers["to_regclass"]
            if "btm_board_rows" in sql:
                result.fetchall.return_value = [("u1", "Pub Lads", 2, 6)]
            elif "btm_rivals" in sql:
                result.fetchall.return_value = [("u2", "Sam", 3, 5)]
            elif "rank() over (partition by m.league_id order by r.points desc)" in sql:
                result.fetchall.return_value = [("u1", "Pub Lads", "u1", "Fan", 9)]
            elif "2 * r.model_exact" in sql:
                result.fetchall.return_value = [("u2", 14, 6, 2), ("u2", 15, 3, 5)]
            else:
                result.fetchall.return_value = []
            return result
        conn.execute.side_effect = execute
        out = game_lines.lines_for(conn, ["u1", "u2", "u3"], 2026, 15)
        self.assertEqual(out, {"u1": ["Round 15 in your leagues: You won Pub Lads with 9 points.", "Your leagues: Pub Lads 2nd of 6."],
                               "u2": ["Your challenges in round 15: Sam beat you 5-3."]})
        sql = [c.args[0] for c in conn.execute.call_args_list]
        self.assertEqual(sum("btm_board_rows" in q for q in sql), 1)
        self.assertEqual(sum("from public.btm_rivals" in q for q in sql), 1)
        self.assertEqual(sum("order by r.points desc" in q for q in sql), 1)
        self.assertEqual(sum("2 * r.model_exact" in q for q in sql), 1)

    def test_nothing_before_the_migrations(self):
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (None,)
        self.assertEqual(game_lines.lines_for(conn, ["u1"], 2026, 15), {})
        self.assertEqual(game_lines.lines_for(conn, [], 2026, 15), {})

    def test_only_named_rivals_who_both_played(self):
        sql = game_lines.RIVALS
        self.assertIn("bp.display_name is not null", sql)
        self.assertEqual(sql.count("played > 0"), 2)

    def test_the_results_and_round_emails_carry_the_lines(self):
        extra = ["Your leagues: Pub Lads 2nd of 6."]
        row = ("u1", "fan@example.com", TOKEN, "Fan", 7, 1, 5, 10, 1, 4, None, None, None, 4, 12)
        _, text, html, _ = results_email.compose(row, 2026, 15, extra)
        self.assertIn(extra[0], text)
        self.assertIn(extra[0], html)
        first = datetime(2026, 12, 12, 12, 30, tzinfo=timezone.utc)
        rrow = ("u1", "fan@example.com", TOKEN, "Fan", 7, 6, 1, 1, 4, 12)
        self.assertIn(extra[0], round_email.compose(rrow, 2026, 16, first, extra)[1])
        self.assertIn(extra[0], round_email.compose_html(rrow, 2026, 16, first, extra))


class ComposeTest(unittest.TestCase):
    def test_one_event(self):
        subject, text, html, unsub = game_news.compose("Fan", TOKEN, [("league", "Pub Lads", "Sam")])
        self.assertEqual(subject, "Sam joined Pub Lads")
        self.assertIn("Sam joined your league Pub Lads.", text)
        self.assertEqual(unsub, f"https://thecornerfc.com/email/unsubscribe?t={TOKEN}&k=results")
        self.assertIn("beat-the-model?game=leagues", html)
        for part in (text, html):
            self.assertIn("unsubscribe", part.lower())

    def test_several_and_unnamed(self):
        subject, text, _, _ = game_news.compose(None, TOKEN, [("league", "Pub Lads", None), ("rival", None, None)])
        self.assertEqual(subject, "News from your Beat the Model games")
        self.assertIn("Hi there,", text)
        self.assertIn("A new player joined your league Pub Lads.", text)
        self.assertIn("A friend took your challenge.", text)

    def test_it_is_news_not_an_invitation(self):
        _, text, html, _ = game_news.compose("Fan", TOKEN, [("rival", None, "Jo")])
        for part in (text, html):
            self.assertNotIn("Make your picks", part)
            self.assertNotIn("is open", part)

    def test_a_name_cannot_add_markup(self):
        _, _, html, _ = game_news.compose("Fan", TOKEN, [("league", '<a href="x">L</a>', '<img src=x>')])
        self.assertNotIn('<a href="x">', html)
        self.assertNotIn("<img", html)

    def test_events_grouped_by_player_in_order(self):
        rows = [("u1", "a@x", TOKEN, "A", "league", "L", "Sam"), ("u1", "a@x", TOKEN, "A", "rival", None, "Jo"),
                ("u2", "b@x", TOKEN, None, "rival", None, None)]
        self.assertEqual(game_news.group(rows),
                         [("u1", "a@x", TOKEN, "A", [("league", "L", "Sam"), ("rival", None, "Jo")]),
                          ("u2", "b@x", TOKEN, None, [("rival", None, None)])])


def fake_conn(events=None, ready="public.email_news_sends", today=0, month=0):
    conn = MagicMock()

    def execute(sql, params=None):
        result = MagicMock()
        if "to_regclass" in sql:
            result.fetchone.return_value = (ready,)
        elif "email_sends where sent_at >= %(start)s" in sql and "xi_" not in sql:
            result.fetchone.return_value = (month,)
        elif "where sent_at >=" in sql:
            result.fetchone.return_value = (today if "email_sends" in sql and "results" not in sql and "news" not in sql and "xi_" not in sql else 0,)
        result.fetchall.return_value = events or []
        return result
    conn.execute.side_effect = execute
    return conn


def events(n):
    return [(f"u{i}", f"p{i}@example.com", TOKEN, "Fan", "league", "Pub Lads", "Sam") for i in range(n)]


class RunTest(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"RESEND_API_KEY": "re_test"})
        self.env.start()
        self.write = patch.object(config, "require_db_write")
        self.write.start()

    def tearDown(self):
        self.env.stop()
        self.write.stop()

    def test_sends_one_email_a_player_logs_the_runs_time_and_prints_no_address(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(events(2) + [("u1", "p1@example.com", TOKEN, "Fan", "rival", None, "Jo")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(game_news.run(now=NOW, conn=conn, post=post), 2)
        self.assertEqual(post.call_count, 2)
        sent = post.call_args.kwargs
        self.assertEqual(sent["headers"]["Idempotency-Key"], "game-news/u1/2026-12-08")
        self.assertEqual(sent["json"]["headers"]["List-Unsubscribe"], f"<https://thecornerfc.com/email/stop?t={TOKEN}&k=results>")
        logged = [c.args[1] for c in conn.execute.call_args_list if "insert into public.email_news_sends" in c.args[0]]
        self.assertEqual(logged, [["u0", NOW], ["u1", NOW]])
        self.assertNotIn("@", out.getvalue())

    def test_the_daily_cap_is_shared(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(events(10), today=round_email.DAILY_CAP - 3)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(game_news.run(now=NOW, conn=conn, post=post), 3)
        self.assertIn("7 held back", out.getvalue())

    def test_the_monthly_cap_holds_resends_free_plan(self):
        post = MagicMock(return_value=MagicMock(status_code=200))
        conn = fake_conn(events(10), month=game_news.MONTH_CAP - 4)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(game_news.run(now=NOW, conn=conn, post=post), 4)
        month = [c.args[1] for c in conn.execute.call_args_list if "email_news_sends where sent_at >= %(start)s" in c.args[0]]
        self.assertEqual(month, [{"start": datetime(2026, 12, 1, tzinfo=timezone.utc)}])

    def test_nothing_before_the_migration(self):
        post = MagicMock()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(game_news.run(now=NOW, conn=fake_conn(ready=None), post=post), 0)
        post.assert_not_called()

    def test_a_dry_run_sends_and_writes_nothing(self):
        post = MagicMock()
        conn = fake_conn(events(2))
        with redirect_stdout(io.StringIO()):
            game_news.run(dry_run=True, now=NOW, conn=conn, post=post)
        post.assert_not_called()
        self.assertFalse(any("insert" in c.args[0] for c in conn.execute.call_args_list))
        conn.commit.assert_not_called()

    def test_who_hears_of_what(self):
        sql = game_news.EVENTS
        self.assertIn("j.joined_at > m.joined_at", sql)          # not those who were there first
        self.assertIn("j.user_id <> s.user_id", sql)             # not their own joining
        self.assertIn("having min(at) <= %(now)s - %(hold)s", sql)   # only news that waited a week
        self.assertEqual(game_news.HOLD.days, 7)
        self.assertIn("not er.off", sql)                         # the results email's switch
        self.assertIn("email_confirmed_at is not null", game_news.CANDIDATES)


class MigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_tables_are_shut_and_only_the_peek_is_open_signed_out(self):
        sql = MIGRATION.read_text()
        self.assertEqual(sql.count("ENABLE ROW LEVEL SECURITY"), 3)
        self.assertIn("REVOKE ALL ON public.btm_challenge_codes, public.btm_rivals, public.email_news_sends FROM %I", sql)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.btm_challenge_peek(text)"])

    def test_every_function_pins_its_search_path(self):
        sql = MIGRATION.read_text()
        self.assertEqual(sql.count("CREATE OR REPLACE FUNCTION"), sql.count("SET search_path = ''"))

    def test_no_own_challenge_and_a_limit(self):
        sql = MIGRATION.read_text()
        self.assertIn("CHECK (challenger <> taker)", sql)
        self.assertIn(">= 50", sql)


if __name__ == "__main__":
    unittest.main()
