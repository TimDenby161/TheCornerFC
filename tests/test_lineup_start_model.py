"""The predicted XI's chance of starting (experiments/lineup_accuracy) and the match-day re-pick."""
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from thecornerfc.models import player_ratings as pr

K = datetime(2026, 12, 13, 15, tzinfo=timezone.utc)


def match(days_ago, xi, out=()):
    return (K - timedelta(days=days_ago), xi, frozenset(out))


class StartFeatureTests(unittest.TestCase):
    def setUp(self):
        # oldest first: he started 3 matches ago, came off the bench 2 ago, was on the injury list
        # for the last one and didn't play in it
        self.history = [match(21, {7: (90, True)}), match(14, {7: (20, False)}), match(7, {}, out={7})]

    def test_features_follow_their_names(self):
        f = dict(zip(pr.START_FEATURES, pr.start_features(self.history, 7, K)))
        self.assertEqual(f["started_last"], 0.0)
        self.assertEqual(f["starts_last2"], 0.0)
        self.assertAlmostEqual(f["starts_last5"], 1 / 3)
        self.assertAlmostEqual(f["minutes_last5"], 110 / 270)
        self.assertAlmostEqual(f["sub_apps_last5"], 1 / 3)
        self.assertEqual(f["off_early_last"], 0.0)
        self.assertEqual(f["injured_last3"], 1.0)
        self.assertAlmostEqual(f["days_since_start"], 21 / 60)

    def test_a_player_who_never_started_is_as_far_from_a_start_as_counted(self):
        f = dict(zip(pr.START_FEATURES, pr.start_features(self.history, 8, K)))
        self.assertEqual(f["days_since_start"], 1.0)
        self.assertEqual(f["starts_last20"], 0.0)

    def test_off_before_the_hour_counts_only_for_a_starter(self):
        f = dict(zip(pr.START_FEATURES, pr.start_features([match(3, {7: (45, True), 8: (45, False)})], 7, K)))
        self.assertEqual(f["off_early_last"], 1.0)
        f = dict(zip(pr.START_FEATURES, pr.start_features([match(3, {7: (45, True), 8: (45, False)})], 8, K)))
        self.assertEqual(f["off_early_last"], 0.0)

    def test_the_chance_is_a_probability(self):
        p = pr.start_probability(pr.start_features(self.history, 7, K))
        self.assertTrue(0 < p < 1)


def candidate(p, chance, pos="CM", role="CM"):
    return {"player": p, "position": pos, "raw_score": [0.1, 1000.0], "minutes": 90,
            "start_probability": chance, "roles": {role: 5}, "label": role, "player_rating": 70.0}


class FakeConn:
    """Answers repick_lineups' four reads and records its writes."""

    def __init__(self, inputs, excluded):
        self.inputs, self.excluded, self.writes = inputs, excluded, []

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        if text.startswith("select fixture_id, kickoff"):
            return Rows([(1, K, 10, 20, True, 2026)])
        if "cross join lateral" in text:
            return Rows([(1, 10, 99, "start-model", self.excluded)])
        if text.startswith("select snapshot_id, selection_inputs"):
            return Rows([(99, self.inputs)])
        self.writes.append((text.split()[0], params))
        return Rows([])

    def cursor(self):
        conn = self

        class Cursor:
            def executemany(self, sql, rows):
                conn.writes.append(("insert", list(rows)))
        return Cursor()

    def commit(self):
        pass


class Rows(list):
    def fetchall(self):
        return list(self)


class RepickTests(unittest.TestCase):
    def setUp(self):
        players = [candidate(1, 0.9, "GK", "GK")] + [candidate(p, 0.8) for p in range(2, 12)]
        self.inputs = {"rule": "start-model", "formation": None, "excluded_players": [],
                       "scored_candidates": players + [candidate(12, 0.3)], "excluded_candidates": [],
                       "slots": [], "recent_minutes": [], "unscored_candidates": []}

    def run_with(self, injured):
        conn = FakeConn(self.inputs, [])
        live = {(1, 10): {p: {"excluded": True, "state": "injured"} for p in injured}}
        with patch.object(pr.availability, "load", return_value=live), \
             patch.object(pr.lineup_snapshots, "capture_predictions") as capture:
            n = pr.repick_lineups(conn, [1])
        return n, conn, capture

    def test_a_player_newly_ruled_out_is_replaced_by_the_next_most_likely(self):
        n, conn, capture = self.run_with({5})
        self.assertEqual(n, 1)
        inserted = next(rows for kind, rows in conn.writes if kind == "insert")
        players = {r[2] for r in inserted}
        self.assertNotIn(5, players)
        self.assertIn(12, players)
        self.assertEqual(len(players), 11)
        new_inputs = capture.call_args.args[3][(1, 10)]
        self.assertEqual(new_inputs["excluded_players"], [5])
        self.assertEqual(new_inputs["repicked_from"], 99)

    def test_nothing_is_written_when_the_injury_list_has_not_moved(self):
        n, conn, capture = self.run_with(set())
        self.assertEqual(n, 0)
        self.assertEqual(conn.writes, [])
        capture.assert_not_called()

    def test_the_minutes_rule_is_never_re_picked(self):
        with patch.object(pr, "LINEUP_RULE", "minutes"):
            n, conn, _ = self.run_with({5})
        self.assertEqual(n, 0)


class PickTests(unittest.TestCase):
    def test_placing_into_the_formation_never_changes_who_is_picked(self):
        roles = {1: "GK", 2: "CB", 3: "CB", 4: "LB", 5: "RB", 6: "CM", 7: "CM", 8: "LM", 9: "RM",
                 10: "ST", 11: "ST", 12: "ST", 13: "CB"}
        chance = Counter({p: 0.9 for p in roles})
        chance[5], chance[12], chance[13] = 0.2, 0.8, 0.3   # the right-back is unlikely; a third striker likelier
        raw = lambda p, _: ((0.0, 1000.0), "GK" if roles[p] == "GK" else pr.role_group(roles[p]), 0)
        roles_of = lambda p: Counter({roles[p]: 3})
        plain = pr._select_lineup(chance, set(), raw, K, None, roles_of)[2]
        placed = pr._pick_lineup(chance, set(), raw, K, "4-4-2", roles_of, True)[2]
        self.assertEqual({x[0] for x in placed}, {x[0] for x in plain})
        self.assertIn(12, {x[0] for x in placed})
        self.assertNotIn(13, {x[0] for x in placed})
        self.assertNotIn(5, {x[0] for x in placed})
        self.assertTrue(all(x[4] for x in placed))     # every one has a slot in the 4-4-2

    def test_the_assignment_is_the_cheapest_one(self):
        import itertools
        import random
        rng = random.Random(7)
        for n in (1, 2, 4, 6):
            for _ in range(20):
                cost = [[rng.random() for _ in range(n)] for _ in range(n)]
                col = pr._assign(cost)
                self.assertEqual(sorted(col), list(range(n)))
                best = min(sum(cost[i][j] for i, j in enumerate(perm)) for perm in itertools.permutations(range(n)))
                self.assertAlmostEqual(sum(cost[i][j] for i, j in enumerate(col)), best)

    def test_a_regular_who_played_wide_last_time_goes_wide_not_the_central_midfielder(self):
        # Hull, 14 December: the likelier starter who plays CM and RM took a CM slot slot-by-slot,
        # leaving a pure central midfielder on the right
        roles = {1: Counter({"GK": 5}), 2: Counter({"CB": 5}), 3: Counter({"CB": 5}), 4: Counter({"LB": 5}),
                 5: Counter({"RB": 5}), 6: Counter({"CM": 10}), 7: Counter({"CM": 5, "RM": 3, "AM": 2}),
                 8: Counter({"CM": 10}), 9: Counter({"LM": 5}), 10: Counter({"ST": 5}), 11: Counter({"ST": 5})}
        last = {7: "RM", 8: "CM"}
        chance = Counter({p: 0.9 for p in roles})
        chance[7], chance[8] = 0.95, 0.6
        group = lambda p: "GK" if p == 1 else pr.role_group(roles[p].most_common(1)[0][0])
        raw = lambda p, _: ((0.0, 1000.0), group(p), 0)
        with patch.object(pr, "SLOT_BEST_FIT", False):
            before = {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-4-2", roles.get, True, last.get)[2]}
        after = {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-4-2", roles.get, True, last.get)[2]}
        self.assertEqual((before[7], before[8]), ("CM", "RM"))
        self.assertEqual((after[7], after[8]), ("RM", "CM"))
        self.assertEqual(set(before), set(after))


if __name__ == "__main__":
    unittest.main()
