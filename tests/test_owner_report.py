import base64
import json
import struct
import unittest
from datetime import date, datetime, timezone

import requests

from thecornerfc.pipeline import owner_report


class Response:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._body


class Connection:
    def __init__(self):
        self.statements = []
        self.answers = [(9, 9, 9, 3), (2, 1, 40, 0), (3, 2, 1, 1, 1, 2, 1), (6, 4), (6, 5, 3, 1, 2, 0), (2, 4, 1, 3), (4, 6, 1, 3)]

    def transaction(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        return self

    def fetchone(self):
        return self.answers.pop(0)


FIGURES = {"new_accounts": 2, "new_confirmed": 1, "accounts": 40, "yours": 3, "paid": 3, "monthly": 2,
           "yearly": 1, "cancelling": 1, "paid_changed": 1, "week_accounts": 6, "prev_accounts": 4,
           "funnel": (6, 5, 3, 1, 2, 0), "play": (2, 4, 1, 3), "planner": (4, 6, 1, 3), "trials": 2, "trials_changed": 1}


class OwnerReportTests(unittest.TestCase):
    def test_yesterday_is_a_uk_day_in_winter_and_in_summer(self):
        day, start, end = owner_report.yesterday(datetime(2026, 11, 24, 6, 30, tzinfo=timezone.utc))
        self.assertEqual(day, date(2026, 11, 23))
        self.assertEqual((start, end), (datetime(2026, 11, 23, tzinfo=timezone.utc),
                                        datetime(2026, 11, 24, tzinfo=timezone.utc)))
        day, start, end = owner_report.yesterday(datetime(2026, 7, 2, 5, 30, tzinfo=timezone.utc))
        self.assertEqual(day, date(2026, 7, 1))
        self.assertEqual(start, datetime(2026, 6, 30, 23, tzinfo=timezone.utc))

    def test_the_database_is_only_read(self):
        conn = Connection()
        end = datetime(2026, 11, 24, tzinfo=timezone.utc)
        figures = owner_report.database_figures(conn, "s", end)
        self.assertEqual(figures, FIGURES)
        self.assertEqual(conn.statements[0][0], "SET TRANSACTION READ ONLY")
        for sql, _ in conn.statements[1:]:
            self.assertTrue(sql.strip().startswith("SELECT"))

    def test_the_owners_accounts_are_left_out(self):
        for sql in (owner_report.ACCOUNTS_SQL, owner_report.SUBSCRIBERS_SQL, owner_report.FUNNEL_SQL, owner_report.PLAY_SQL,
                    owner_report.PLANNER_SQL):
            self.assertIn("LIKE 'timdenby161%%'", sql)
            self.assertIn("site_admins", sql)
            self.assertIn("fpl_team_owners", sql)

    def test_paid_means_what_the_site_means(self):
        self.assertIn("'active', 'trialing', 'past_due'", owner_report.SUBSCRIBERS_SQL)
        self.assertIn("interval '3 days'", owner_report.SUBSCRIBERS_SQL)

    def test_visits_come_from_web_analytics(self):
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(url=url, variables=json["variables"], auth=headers["Authorization"])
            return Response(body={"data": {"viewer": {"accounts": [{"rumPageloadEventsAdaptiveGroups": [
                {"count": 120, "sum": {"visits": 17}}]}]}}})

        start, end = datetime(2026, 11, 23, tzinfo=timezone.utc), datetime(2026, 11, 24, tzinfo=timezone.utc)
        web = owner_report.visits(start, end, token="t", account="a", site="s", post=post)
        self.assertEqual(web, {"visits": 17, "page_views": 120})
        self.assertEqual(sent["variables"]["start"], "2026-11-23T00:00:00Z")
        self.assertEqual(sent["auth"], "Bearer t")

    def test_no_visits_when_cloudflare_cannot_be_read(self):
        def failing(*a, **k):
            raise requests.ConnectionError("down")

        self.assertIsNone(owner_report.visits(None, None, token="", account="a", site="s"))
        now = datetime(2026, 11, 23, tzinfo=timezone.utc)
        self.assertIsNone(owner_report.visits(now, now, token="t", account="a", site="s", post=failing))
        errors = lambda *a, **k: Response(body={"errors": [{"message": "no"}], "data": None})
        self.assertIsNone(owner_report.visits(now, now, token="t", account="a", site="s", post=errors))

    def test_the_email_says_each_figure(self):
        subject, text = owner_report.compose(date(2026, 11, 23), FIGURES, {"visits": 17, "page_views": 120})
        self.assertEqual(subject, "TheCorner FC, 23 Nov: 17 visits, 2 new accounts, 3 paid")
        self.assertIn("Monday 23 November 2026", text)
        self.assertIn("Visits: 17", text)
        self.assertIn("New accounts: 2 (1 confirmed their email)", text)
        self.assertIn("Paid subscribers now: 3 (2 monthly, 1 yearly)", text)
        self.assertIn("On a free trial now: 2 (started or changed yesterday: 1)", text)
        self.assertIn("All accounts: 40 (your own 3 left out)", text)
        subject, text = owner_report.compose(date(2026, 11, 23), FIGURES, None)
        self.assertIn("visits unknown", subject)
        self.assertIn("Cloudflare couldn't be read", text)

    def test_the_club_planner_says_how_much_it_is_used(self):
        sent = {}

        def post(url, json=None, headers=None, timeout=None):
            sent.update(json)
            return Response(body={"data": {"viewer": {"accounts": [{"clubs": [{"count": 57}], "picker": [{"count": 12}]}]}}})
        end = datetime(2026, 11, 24, tzinfo=timezone.utc)
        views = owner_report.planner_views(end, token="t", account="a", site="s", post=post)
        self.assertEqual(views, {"clubs": 57, "picker": 12})
        self.assertIn('requestPath_like: "/club/%/planner"', sent["query"])
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, planner=views)
        self.assertIn("Club Planner", text)
        self.assertIn("club planners 57, choose a club 12", text)
        self.assertIn("Accounts with a saved plan: 4 (6 plans); changed a plan yesterday 1, in the last 7 days 3", text)
        errors = lambda *a, **k: Response(body={"errors": [{"message": "no"}], "data": None})
        self.assertIsNone(owner_report.planner_views(end, token="t", account="a", site="s", post=errors))
        self.assertIsNone(owner_report.planner_views(end, token="", account="a", site="s", post=post))
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, planner=None)
        self.assertIn("Club Planner\nPages viewed (last 7 days): Cloudflare couldn't be read", text)

    def test_the_week_against_the_week_before_and_where_visits_came_from(self):
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(json["variables"])
            return Response(body={"data": {"viewer": {"accounts": [{
                "week": [{"count": 300, "sum": {"visits": 120}}], "prev": [{"count": 200, "sum": {"visits": 80}}],
                "refs": [{"sum": {"visits": 60}, "dimensions": {"refererHost": "www.google.com"}},
                         {"sum": {"visits": 30}, "dimensions": {"refererHost": ""}},
                         {"sum": {"visits": 12}, "dimensions": {"refererHost": "example.org"}}]}]}}})

        end = datetime(2026, 11, 24, tzinfo=timezone.utc)
        week = owner_report.week_visits(end, token="t", account="a", site="s", post=post)
        self.assertEqual((sent["weekStart"], sent["prevStart"], sent["end"]),
                         ("2026-11-17T00:00:00Z", "2026-11-10T00:00:00Z", "2026-11-24T00:00:00Z"))
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, {"visits": 17, "page_views": 120}, week)
        self.assertIn("Visits: 120, up 50% on the week before (80)", text)
        self.assertIn("Page views: 300, up 50% on the week before (200)", text)
        self.assertIn("New accounts: 6, up 50% on the week before (4)", text)
        self.assertIn("Where the last 7 days' visits came from: google.com 60, direct or unknown 30, example.org 12", text)
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, None)
        self.assertIn("The last 7 days, against the 7 before\nVisits: Cloudflare couldn't be read", text)

    def test_the_way_in_follows_the_weeks_new_accounts_and_yesterdays_play(self):
        self.assertIn("'active', 'trialing', 'past_due'", owner_report.FUNNEL_SQL)
        # a free trial is not a payer (T-134)
        self.assertIn("b.status <> 'trialing'", owner_report.PAID)
        self.assertIn("b.status = 'trialing'", owner_report.TRIAL)
        self.assertIn("m.user_id IS DISTINCT FROM l.made_by", owner_report.PLAY_SQL)
        # the owner is left out of each of its four counts
        self.assertEqual(owner_report.PLAY_SQL.count("LIKE 'timdenby161%%'"), 4)
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(json["variables"])
            return Response(body={"data": {"viewer": {"accounts": [{"pages": [
                {"count": 40, "dimensions": {"requestPath": "/beat-the-model"}},
                {"count": 2, "dimensions": {"requestPath": "/beat-the-model/"}},
                {"count": 9, "dimensions": {"requestPath": "/predicted-lineups"}},
                {"count": 5, "dimensions": {"requestPath": "/account"}}]}]}}})

        end = datetime(2026, 11, 24, tzinfo=timezone.utc)
        pages = owner_report.page_views(end, token="t", account="a", site="s", post=post)
        self.assertEqual(sent["weekStart"], "2026-11-17T00:00:00Z")
        self.assertEqual(pages, {"/beat-the-model": 42, "/predicted-lineups": 9, "/account": 5, "/fantasy-points": 0})
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, {"visits": 17, "page_views": 120}, None, pages)
        self.assertIn("Last 7 days' new accounts: 6 > confirmed email 5 > made a pick 3 > in a league 1 > on a free trial 2 > paying 0", text)
        self.assertIn("Beat the Model yesterday: 4 players picked (2 for the first time), 1 league made, 3 joins by invite", text)
        # the sign-up page counted (T-132): the step between playing signed out and an account
        self.assertIn("Pages viewed (last 7 days): Beat the Model 42, Predicted line-ups 9, Account pages (sign-up, sign-in, Subscribe) 5, Fantasy points 0", text)
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, None, None)
        self.assertIn("Pages viewed (last 7 days): Cloudflare couldn't be read", text)
        errors = lambda *a, **k: Response(body={"errors": [{"message": "unknown field requestPath"}], "data": None})
        self.assertIsNone(owner_report.page_views(end, token="t", account="a", site="s", post=errors))

    def test_checkouts_come_from_stripe_with_the_owners_left_out(self):
        calls = []
        start, end = datetime(2026, 11, 23, tzinfo=timezone.utc), datetime(2026, 11, 24, tzinfo=timezone.utc)
        day, before = int(start.timestamp()) + 60, int(start.timestamp()) - 86400
        pages = [
            {"data": [{"id": "cs_1", "created": day, "status": "complete", "client_reference_id": "u1"},
                      {"id": "cs_2", "created": day, "status": "open", "client_reference_id": "u2"},
                      {"id": "cs_3", "created": day, "status": "complete", "client_reference_id": "owner"}],
             "has_more": True},
            {"data": [{"id": "cs_4", "created": before, "status": "expired", "client_reference_id": "u3"},
                      {"id": "cs_5", "created": before, "status": "complete", "client_reference_id": "u4"}],
             "has_more": False}]

        def get(url, params, headers, timeout):
            calls.append((url, dict(params), headers["Authorization"]))
            return Response(body=pages[len(calls) - 1])

        carts = owner_report.checkouts(start, end, key="rk", owners={"owner"}, get=get)
        self.assertEqual(carts, {"day": (2, 1), "week": (4, 2, 1, 1)})
        self.assertEqual(calls[0][0], "https://api.stripe.com/v1/checkout/sessions")
        self.assertEqual(calls[0][1]["created[gte]"], int(end.timestamp()) - 7 * 86400)
        self.assertEqual(calls[0][1]["created[lt]"], int(end.timestamp()))
        self.assertEqual(calls[1][1]["starting_after"], "cs_3")
        self.assertEqual(calls[0][2], "Bearer rk")
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, None, None, carts)
        self.assertIn("Checkouts opened yesterday: 2 (1 finished)", text)
        self.assertIn("Checkouts in the last 7 days: 4 opened > 2 finished (trial or payment started),"
                      " 1 left without finishing, 1 still open", text)

    def test_no_checkouts_without_a_key_or_when_stripe_cannot_be_read(self):
        def failing(*a, **k):
            raise requests.ConnectionError("down")

        now = datetime(2026, 11, 24, tzinfo=timezone.utc)
        self.assertIsNone(owner_report.checkouts(now, now, key="", owners=set(), get=failing))
        self.assertIsNone(owner_report.checkouts(now, now, key="rk", owners=set(), get=failing))
        refused = lambda *a, **k: Response(status=401, body={"error": {}})
        self.assertIsNone(owner_report.checkouts(now, now, key="rk", owners=set(), get=refused))
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, stripe=False)
        self.assertIn("Checkouts: not counted yet (the report has no Stripe key).", text)
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None)
        self.assertIn("Checkouts: Stripe couldn't be read this morning.", text)

    def test_the_owners_ids_are_only_read(self):
        class Ids(Connection):
            def fetchall(self):
                return [("a",), ("b",)]

        conn = Ids()
        self.assertEqual(owner_report.owner_ids(conn), {"a", "b"})
        self.assertEqual(conn.statements[0][0], "SET TRANSACTION READ ONLY")
        self.assertIn("LIKE 'timdenby161%%'", owner_report.OWNER_IDS_SQL)
        self.assertTrue(conn.statements[1][0].strip().startswith("SELECT"))

    def test_a_refused_email_fails_the_run(self):
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(json)
            return Response(status=422)

        with self.assertRaises(RuntimeError):
            owner_report.send("s", "t", api_key="k", to="owner@example.com", post=post)
        self.assertEqual(sent["to"], ["owner@example.com"])
        self.assertTrue(sent["from"].endswith("@thecornerfc.com>"))

    def test_the_html_part_goes_with_the_text(self):
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(json)
            return Response(status=200)

        owner_report.send("s", "t", api_key="k", to="owner@example.com", html="<p>h</p>", post=post)
        self.assertEqual((sent["text"], sent["html"]), ("t", "<p>h</p>"))


STATS = {"month_columns": ["month", "n", "correct", "log_loss", "brier", "market_n", "model_ll", "market_ll",
                           "model_correct", "market_correct"],
         "monthly": {"all": [["2026-08", 900, 0.5, 1.0, 0.6, 0, None, None, None, None],
                             ["2026-10", 900, 0.5, 0.99, 0.6, 800, 0.99, 0.97, 0.5, 0.52],
                             ["2026-11", 900, 0.5, 0.96, 0.6, 850, 0.96, 0.945, 0.51, 0.53]]}}
LINEUPS = {"fields": ["fixture", "kickoff", "league", "team", "opponent", "home", "correct"],
           "leagues": {"39": {"country": "England"}, "10": {"country": "World"}},
           "rows": [[1, "2026-11-03T15:00:00+00:00", 39, 1, 2, 1, 8], [1, "2026-11-03T15:00:00+00:00", 39, 2, 1, 0, 9],
                    [2, "2026-11-12T15:00:00+00:00", 140, 3, 4, 1, 7], [3, "2026-11-12T15:00:00+00:00", 10, 5, 6, 1, 2],
                    [4, "2026-11-17T15:00:00+00:00", 39, 1, 7, 1, 10]]}
RECORD = {"model": "v1", "weeks": [
    {"gw": 16, "final": True, "rows": [[1, "A", "FWD", 6.0, 90, 2, 90], [2, "B", "MID", 3.0, 90, 3, 90],
                                       [3, "C", "DEF", 1.0, 10, None, None]]},
    {"gw": 17, "final": True, "rows": [[1, "A", "FWD", 6.0, 90, 5, 90], [2, "B", "MID", 3.0, 90, 4, 90]]},
    {"gw": 18, "final": False, "rows": [[1, "A", "FWD", 6.0, 90, 1, 30]]}]}


class ModelReportTests(unittest.TestCase):
    def models(self):
        return {"scores": owner_report.score_months(STATS), "lineups": owner_report.lineup_weeks(LINEUPS),
                "fantasy": owner_report.fantasy_weeks(RECORD)}

    def test_scores_keep_only_months_with_bookmakers_prices(self):
        self.assertEqual([m[0] for m in owner_report.score_months(STATS)], ["2026-10", "2026-11"])

    def test_lineups_by_week_leave_national_teams_out(self):
        weeks = owner_report.lineup_weeks(LINEUPS)
        self.assertEqual([(m.isoformat(), n, a) for m, n, a in weeks["pl"]],
                         [("2026-11-02", 2, 8.5), ("2026-11-16", 1, 10.0)])
        self.assertEqual(weeks["all_n"], 4)
        self.assertAlmostEqual(weeks["all_avg"], 8.5)

    def test_fantasy_scores_final_gameweeks_only(self):
        f = owner_report.fantasy_weeks(RECORD)
        self.assertEqual([w[0] for w in f["weeks"]], [16, 17])
        self.assertAlmostEqual(f["weeks"][0][2], (4 + 0) / 2)    # misses of 4 and 0 for players expected 2+
        self.assertEqual(f["last"][0], 17)
        self.assertEqual(f["last"][1][0], ("A", "FWD", 6.0, 5))

    def test_the_email_says_whether_each_model_is_getting_better(self):
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, models=self.models())
        self.assertIn("behind the bookmakers by 0.0150 log loss", text)
        self.assertIn("closer than October 2026", text)
        self.assertIn("Line-ups, Premier League:", text)
        self.assertIn("players we expected to play missed by 1.00 points on average, getting better", text)
        html = owner_report.compose_html(text, self.models())
        self.assertIn("Scores model against the bookmakers, by month", html)
        self.assertIn("Our top 10 for gameweek 17", html)
        self.assertLess(html.index("Our top 10"), html.index("Visits and page views"))

    def test_each_model_is_a_line_chart_attached_inline(self):
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None, models=self.models())
        images = []
        html = owner_report.compose_html(text, self.models(), images)
        self.assertEqual([cid for cid, _ in images], ["scores", "lineups_pl", "lineups_all", "fantasy"])
        for cid, png in images:
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(struct.unpack(">II", png[16:24]), (1040, 300))
            self.assertIn(f'src="cid:{cid}"', html)
        self.assertNotIn("<div style=\"background:", html)     # no bars left
        sent = {}

        def post(url, json, headers, timeout):
            sent.update(json)
            return Response(status=200)

        owner_report.send("s", "t", api_key="k", to="owner@example.com", html=html, images=images, post=post)
        self.assertEqual([(a["content_id"], a["content_type"]) for a in sent["attachments"]],
                         [(cid, "image/png") for cid, _ in images])
        self.assertEqual(base64.b64decode(sent["attachments"][0]["content"]), images[0][1])

    def test_nothing_read_still_says_so(self):
        _, text = owner_report.compose(date(2026, 11, 23), FIGURES, None,
                                       models={"scores": None, "lineups": None, "fantasy": None})
        self.assertIn("Fantasy: no gameweek scored yet", text)
        self.assertNotIn("How the models", owner_report.compose(date(2026, 11, 23), FIGURES, None)[1])

    def test_the_models_are_only_read(self):
        class Docs(Connection):
            def fetchall(self):
                return [("stats", STATS), ("lineups", json.dumps(LINEUPS))]

            def fetchone(self):
                return (None,)

        conn = Docs()
        models = owner_report.model_figures(conn)
        self.assertEqual(conn.statements[0][0], "SET TRANSACTION READ ONLY")
        self.assertTrue(all(s.strip().lower().startswith(("select", "set transaction read only")) for s, _ in conn.statements))
        self.assertEqual(len(models["scores"]), 2)
        self.assertIsNone(models["fantasy"])


LUCK = [("Hull City", 17, 17, 31.3, 23, 19.2), ("Leeds", 17, 14, 21.3, 22, 23.2), ("Fulham", 17, 27, 26.0, 15, 25.5)]


class LuckTests(unittest.TestCase):
    def test_the_clubs_are_only_read_and_the_luckiest_defence_is_first(self):
        class Rows(Connection):
            def fetchall(self):
                return [*LUCK[::-1], ("New", 2, 0, 4.0, 1, 1.0)]

        conn = Rows()
        self.assertEqual(owner_report.luck_figures(conn), LUCK)      # too few games: left out
        self.assertEqual(conn.statements[0][0], "SET TRANSACTION READ ONLY")
        sql, params = conn.statements[1]
        self.assertTrue(sql.strip().startswith("select"))
        self.assertEqual(sql.count("%s"), len(params))

    def test_the_email_names_both_ends_and_lists_every_club(self):
        _, text = owner_report.compose(date(2026, 12, 29), FIGURES, None, luck=LUCK)
        self.assertIn("Lucky at the back, likely to concede more: Hull City (17 from 31.3 xG), Leeds (14 from 21.3 xG)\n", text)
        self.assertIn("Unlucky at the back, likely to concede fewer: Fulham (27 from 26.0 xG)\n", text)
        self.assertIn("Lucky in front of goal, likely to score fewer: Hull City (23 from 19.2 xG)\n", text)
        self.assertIn("Unlucky in front of goal, likely to score more: Fulham (15 from 25.5 xG), Leeds (22 from 23.2 xG)\n", text)
        self.assertIn("Hull City (17 games): conceded 17, xG 31.3 (-14.3); scored 23, xG 19.2 (+3.8)", text)
        html = owner_report.compose_html(text, None, luck=LUCK)
        self.assertEqual(html.count("<tr>"), 4)
        self.assertNotIn("(17 games)", html)                          # the table stands in for the rows
        self.assertIn("Visits and page views are", html)

    def test_unread_early_or_left_out(self):
        say = lambda **k: owner_report.compose(date(2026, 12, 29), FIGURES, None, **k)[1]
        self.assertIn("couldn't be read this morning.", say(luck=None).split(owner_report.LUCK_TITLE)[1])
        self.assertIn("No club has played 5 games", say(luck=[]))
        self.assertNotIn(owner_report.LUCK_TITLE, say())


if __name__ == "__main__":
    unittest.main()
