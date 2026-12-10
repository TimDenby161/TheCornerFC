import unittest
from datetime import datetime, timezone
from unittest import mock

from thecornerfc.pipeline import ft_posts
from thecornerfc.publish.site_matches import SITE_MATCH_FIELDS


def row(**kw):
    m = dict.fromkeys(SITE_MATCH_FIELDS)
    m.update(source="live", status="FT", hg=1, ag=1, p_home=0.264, p_draw=0.245)
    m.update(kw)
    return [m[f] for f in SITE_MATCH_FIELDS]


class Conn:
    def __init__(self, rows):
        self.rows, self.args = rows, None

    def execute(self, sql, args):
        self.args = args
        return self

    def fetchall(self):
        return self.rows


class Buffer:
    """Answers the GraphQL calls ft_posts makes, and records what it was asked and to post."""
    def __init__(self, recent=(), service="twitter", fail=False):
        self.recent, self.service, self.fail, self.created, self.calls = list(recent), service, fail, [], 0

    def __call__(self, url, json, headers, timeout):
        q, v = json["query"], json["variables"]
        self.calls += 1
        if self.fail:
            raise RuntimeError("429")
        if "organizations" in q:
            data = {"account": {"organizations": [{"id": "o"}]}}
        elif "channels(" in q:
            data = {"channels": [{"id": "w", "name": "TheCorner_World", "service": "twitter",
                                  "isDisconnected": False, "isQueuePaused": False},
                                 {"id": "c", "name": "TheCorner_FC", "service": self.service,
                                  "isDisconnected": False, "isQueuePaused": False}]}
        elif "posts(" in q:
            data = {"posts": {"edges": [{"node": {"channelId": "c", "channelService": "twitter", **p}}
                                        for p in self.recent]}}
        else:
            self.created.append(v["i"])
            data = {"createPost": {"post": {"id": "p"}}}
        r = mock.Mock()
        r.json.return_value = {"data": data}
        return r


NOW = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)


class Words(unittest.TestCase):
    def test_rounds_like_the_site(self):
        self.assertEqual(ft_posts.shown(0.264, 0.245), (26, 25, 49))
        self.assertEqual(ft_posts.shown(0.576, 0.2), (58, 20, 22))
        self.assertEqual(ft_posts.shown(0.565, 0.2), (56, 20, 24))   # 56.4999… in floats, as on the site

    def test_a_missed_call(self):
        t = ft_posts.text_for(row(), "Tottenham", "Arsenal")
        self.assertEqual(t, "Full Time\n\nSpurs 1–1 Arsenal\nWe had Arsenal at 49% ✗\n\nEvery result: https://thecornerfc.com/record")

    def test_a_hit(self):
        t = ft_posts.text_for(row(hg=0, ag=2), "Tottenham", "Arsenal")
        self.assertIn("Spurs 0–2 Arsenal\nWe had Arsenal at 49% ✓", t)

    def test_penalties_and_extra_time(self):
        t = ft_posts.text_for(row(status="PEN", hg=2, ag=2, pen_h=4, pen_a=3), "Liverpool", "Chelsea")
        self.assertIn("Liverpool 2–2 Chelsea\nLiverpool win 4–3 on pens", t)
        self.assertIn("(aet)", ft_posts.text_for(row(status="AET", hg=2, ag=1), "Inter", "Napoli"))

    def test_no_post_without_a_chance_made_before_kickoff(self):
        self.assertIsNone(ft_posts.text_for(row(source="backfill"), "Arsenal", "Chelsea"))
        self.assertIsNone(ft_posts.text_for(row(p_home=None), "Arsenal", "Chelsea"))


class Run(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict("os.environ", {"BUFFER_API_KEY": "k"})
        self.env.start()
        self.prod = mock.patch.object(ft_posts.config, "ENV", "production")
        self.prod.start()

    def tearDown(self):
        self.env.stop()
        self.prod.stop()

    def test_posts_a_result_at_once(self):
        buf = Buffer()
        conn = Conn([(row(), "Tottenham", "Arsenal")])
        ft_posts.run(now=NOW, conn=conn, post=buf)
        self.assertEqual(len(buf.created), 1)
        self.assertEqual(buf.created[0]["mode"], "shareNow")
        self.assertEqual(buf.created[0]["channelId"], "c")
        # only matches that kicked off 1h40 to 2h45 ago are looked at
        self.assertEqual(conn.args["since"], NOW - ft_posts.EARLIEST)
        self.assertEqual(conn.args["until"], NOW - ft_posts.LATEST)
        self.assertEqual(buf.calls, 4)   # organization, posts, channels, the post

    def test_never_posts_to_another_accounts_x(self):
        # World's X posts are the only recent ones: FC's result still goes to FC's channel
        buf = Buffer(recent=[{"text": "Where to go in January", "dueAt": "2026-12-06T08:30:00Z", "channelId": "w"},
                             {"text": "A reel", "dueAt": "2026-12-06T09:00:00Z", "channelId": "i",
                              "channelService": "instagram"}])
        ft_posts.run(now=NOW, conn=Conn([(row(), "Tottenham", "Arsenal")]), post=buf)
        self.assertEqual(buf.calls, 4)
        self.assertEqual(buf.created[0]["channelId"], "c")

    def test_a_refusal_keeps_the_run_green(self):
        buf = Buffer(fail=True)
        self.assertEqual(ft_posts.run(now=NOW, conn=Conn([(row(), "Tottenham", "Arsenal")]), post=buf), 0)
        self.assertEqual(buf.created, [])

    def test_nothing_due_asks_buffer_nothing(self):
        buf = Buffer()
        ft_posts.run(now=NOW, conn=Conn([]), post=buf)
        self.assertEqual(buf.calls, 0)

    def test_never_posts_the_same_result_twice(self):
        out = ft_posts.text_for(row(), "Tottenham", "Arsenal")
        buf = Buffer(recent=[{"text": out, "dueAt": "2026-12-06T18:30:00Z"}])
        ft_posts.run(now=NOW, conn=Conn([(row(), "Tottenham", "Arsenal")]), post=buf)
        self.assertEqual(buf.created, [])

    def test_holds_to_the_caps(self):
        rows = [(row(hg=i, ag=0), "Arsenal", f"Club {i}") for i in range(6)]
        buf = Buffer()
        ft_posts.run(now=NOW, conn=Conn(rows), post=buf)
        self.assertEqual(len(buf.created), ft_posts.PER_RUN)
        today = [{"text": f"Full Time\n\nX {i}–0 Y\nWe had X at 50% ✓\n\nl", "dueAt": "2026-12-06T12:00:00Z"} for i in range(7)]
        buf = Buffer(recent=today)
        ft_posts.run(now=NOW, conn=Conn(rows), post=buf)
        self.assertEqual(len(buf.created), ft_posts.PER_DAY - 7)

    def test_only_production_posts(self):
        buf = Buffer()
        with mock.patch.object(ft_posts.config, "ENV", "staging"):
            ft_posts.run(now=NOW, conn=Conn([(row(), "Tottenham", "Arsenal")]), post=buf)
        self.assertEqual(buf.created, [])

    def test_no_key_posts_nothing(self):
        buf = Buffer()
        with mock.patch.dict("os.environ", {"BUFFER_API_KEY": ""}):
            ft_posts.run(now=NOW, conn=Conn([(row(), "Tottenham", "Arsenal")]), post=buf)
        self.assertEqual(buf.created, [])


if __name__ == "__main__":
    unittest.main()
