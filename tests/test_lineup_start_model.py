"""The predicted XI's chance of starting (experiments/lineup_accuracy) and the match-day re-pick."""
import json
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
        self.known = {}

    def run_with(self, injured):
        conn = FakeConn(self.inputs, [])
        live = {(1, 10): {p: {"excluded": True, "state": "injured"} for p in injured}}
        with patch.object(pr.availability, "load", return_value=live), \
             patch.object(pr, "known_absences", return_value=self.known), \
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

    def test_a_player_fpl_rules_out_is_replaced_too(self):
        self.known = {(1, 10): ({6}, {})}
        n, conn, capture = self.run_with(set())
        self.assertEqual(n, 1)
        players = {r[2] for r in next(rows for kind, rows in conn.writes if kind == "insert")}
        self.assertNotIn(6, players)
        self.assertEqual(capture.call_args.args[3][(1, 10)]["excluded_players"], [6])

    def test_the_minutes_rule_is_never_re_picked(self):
        with patch.object(pr, "LINEUP_RULE", "minutes"):
            n, conn, _ = self.run_with({5})
        self.assertEqual(n, 0)


class CoverTests(unittest.TestCase):
    """MC-0142: a missing player's place is shared among those who cover it; a ban isn't a demotion."""
    ROLES = {1: "GK", 2: "GK", **{p: "CB" for p in (3, 4, 5)}, **{p: "CM" for p in (6, 7, 8, 9, 10)},
             **{p: "ST" for p in (11, 12, 13, 14, 15)}}

    def chances(self, out):
        own = Counter({p: 0.9 for p in self.ROLES})
        own[2], own[5], own[10], own[15] = 0.05, 0.2, 0.2, 0.2
        return own, pr.cover_chances(own, out, lambda p, _: ((0.0, 1000.0), self.ROLES[p], 0), K,
                                     lambda p: Counter({self.ROLES[p]: 3}))

    def test_the_spare_centre_back_gains_most_when_a_centre_back_is_out(self):
        own, got = self.chances({3})
        self.assertNotIn(3, got)
        self.assertGreater(got[5], own[5] + 0.2)
        self.assertGreater(got[5], got[10] + 0.2)

    def test_a_club_adds_up_to_an_eleven_and_the_keepers_to_one(self):
        _, got = self.chances({3, 11})
        self.assertAlmostEqual(sum(v for p, v in got.items() if p > 2), pr.COVER_TOTAL["OUT"], places=3)
        self.assertAlmostEqual(got[1] + got[2], pr.COVER_TOTAL["GK"], places=3)
        self.assertTrue(all(0 < v < 1 for v in got.values()))

    def test_a_match_missed_through_a_ban_is_not_read_as_being_dropped(self):
        def match(days, xi):
            return (K - timedelta(days=days), {p: (90, True) for p in xi}, frozenset())
        history = [match(21, {1}), match(14, {1}), match(7, {2})]
        banned = {(K - timedelta(days=7), 1)}
        self.assertEqual(pr.clear_history(history, 1, banned), history[:2])
        self.assertEqual(pr.clear_history(history, 1, set()), history)
        self.assertEqual(pr.clear_history(history[2:], 1, banned), history[2:])     # never left with nothing


@patch.object(pr, "COVER", False)     # the placing rules on their own, from made-up chances
class PickTests(unittest.TestCase):
    def test_placing_never_changes_who_is_picked_when_no_spare_defender_could_start(self):
        roles = {1: "GK", 2: "CB", 3: "CB", 4: "LB", 5: "RB", 6: "CM", 7: "CM", 8: "LM", 9: "RM",
                 10: "ST", 11: "ST", 12: "ST", 13: "CB"}
        chance = Counter({p: 0.9 for p in roles})
        chance[5], chance[12], chance[13] = 0.03, 0.8, 0.04   # the spare defenders are under DEFENDER_MIN_CHANCE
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


class KnownConn:
    """Answers known_absences' reads: which fixtures are Premier League, FPL's latest capture,
    and the previous match's Missing Fixture players."""

    def __init__(self, pl, states, carried):
        self.pl, self.states, self.carried, self.asked = pl, states, carried, []

    def execute(self, sql, params=None):
        text = " ".join(sql.split())
        self.asked.append(text.split()[0])
        if text.startswith("select fixture_id from fixtures"):
            return Rows([(f,) for f in params[0] if f in self.pl])
        if "from fpl_captures" in text:
            return Rows([(7, 2026, 17, [{"event_id": 17, "fpl_team_h": 100, "fpl_team_a": 200}])])
        if "from fpl_player_states" in text:
            return Rows(self.states)
        if "kind = 'team'" in text:
            return Rows([(100, 10), (200, 20)])
        if text.startswith("with prev"):
            return Rows([r for r in self.carried if r[0] in params[0]])
        raise AssertionError(text)


Rows.fetchone = lambda self: self[0] if self else None


class KnownAbsenceTests(unittest.TestCase):
    """MC-0064 (experiments/lineup_availability)."""

    def test_premier_league_sides_leave_out_whoever_fpl_gives_no_chance(self):
        conn = KnownConn({1}, [(5, "i", 0, "Muscular injury - Expected back 26 Dec"),
                               (6, "d", 75, "Illness - 75% chance of playing"),
                               (8, "s", 0, "Suspended until 14 Dec")], [])
        got = pr.known_absences(conn, [(1, K + timedelta(days=6), 10, 20, True)], {})
        out, scale = got[(1, 10)]
        self.assertEqual(out, {5})                  # back 26 Dec: out; ban over by 19 Dec: in
        self.assertEqual(scale, {6: 0.75})
        self.assertEqual(got[(1, 20)], got[(1, 10)])
        self.assertNotIn("with", conn.asked)        # no carrying in the Premier League

    def test_other_sides_carry_the_last_list_until_their_own_is_out(self):
        conn = KnownConn(set(), [], [(10, 5), (20, 6)])
        live = {(1, 20): {9: {"excluded": True, "evidence": [{"source": "api_football"}]}}}
        got = pr.known_absences(conn, [(1, K, 10, 20, True), (2, K + timedelta(days=7), 10, 30, True)], live)
        self.assertEqual(got, {(1, 10): ({5}, {})})  # 20's own list is out; fixture 2 isn't 10's next

    def test_a_manual_absence_alone_is_not_the_match_list(self):
        conn = KnownConn(set(), [], [(10, 5)])
        live = {(1, 10): {9: {"excluded": True, "evidence": [{"source": "manual"}]}}}
        self.assertEqual(pr.known_absences(conn, [(1, K, 10, 20, True)], live), {(1, 10): ({5}, {})})

    def test_nothing_upcoming_reads_nothing(self):
        conn = KnownConn(set(), [], [])
        self.assertEqual(pr.known_absences(conn, [(1, K, 10, 20, False)], {}), {})
        self.assertEqual(conn.asked, [])


class FplChanceTests(unittest.TestCase):
    def test_the_line_up_copy_matches_the_fantasy_model(self):
        from thecornerfc.fantasy_games import fantasy as fm
        states = [None, ("a", 100, ""), ("i", 0, "Knee injury - Unknown return date"),
                  ("i", 0, "Muscular injury - Expected back 26 Dec"), ("s", 0, "Suspended until 14 Dec"),
                  ("d", 75, "Illness - 75% chance of playing"), ("d", None, ""), ("u", 0, "Left the club"),
                  ("n", None, ""), ("d", 25, "Hamstring - Expected back 2 Jan")]
        for state in states:
            for kickoff in (K, K + timedelta(days=20)):
                for events in ((17, 17), (17, 18), (17, None)):
                    self.assertEqual(pr.fpl_chance(state, kickoff, *events),
                                     fm.fpl_availability(state, kickoff, *events), (state, kickoff, events))


class MisfitTests(unittest.TestCase):
    """MC-0066: no centre-back at AM because the AMs are out (Cuenca, Fulham, 2026-12-15)."""

    def test_an_off_role_pick_gives_his_slot_to_the_likeliest_who_fits(self):
        roles = {1: "GK", 2: "LB", 3: "CB", 4: "CB", 5: "RB", 6: "DM", 7: "DM", 8: "LW", 9: "AM",
                 10: "RW", 11: "ST", 12: "CB", 13: "LW", 14: "ST"}
        chance = Counter({p: 0.9 for p in roles})
        chance[9], chance[12], chance[13], chance[14] = 0.6, 0.41, 0.36, 0.34
        raw = lambda p, _: ((0.0, 1000.0), "GK" if roles[p] == "GK" else pr.role_group(roles[p]), 0)
        roles_of = lambda p: Counter({roles[p]: 3})
        placed = {x[0]: x[4] for x in pr._pick_lineup(chance, {9}, raw, K, "4-2-3-1", roles_of, True)[2]}
        self.assertNotIn(12, placed)                # the third centre-back
        self.assertIn(13, placed)                   # the winger, likelier than the striker
        self.assertEqual(len(placed), 11)

    def test_nothing_changes_when_everyone_fits(self):
        roles = {1: "GK", 2: "LB", 3: "CB", 4: "CB", 5: "RB", 6: "DM", 7: "DM", 8: "LW", 9: "AM",
                 10: "RW", 11: "ST", 12: "CB"}
        chance = Counter({p: 0.9 for p in roles})
        chance[12] = 0.4
        raw = lambda p, _: ((0.0, 1000.0), "GK" if roles[p] == "GK" else pr.role_group(roles[p]), 0)
        roles_of = lambda p: Counter({roles[p]: 3})
        placed = {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-2-3-1", roles_of, True)[2]}
        self.assertEqual(placed[9], "AM")
        self.assertNotIn(12, placed)


class RestTests(unittest.TestCase):
    """MC-0148: the chance of starting that knows rest, rotation, rivals and cup line-ups."""
    DAY = timedelta(days=1)

    def chances(self, minutes, days):
        """A settled side of 12 whose last match was `days` ago; player 11 played `minutes` in it."""
        xi = {p: (90, True) for p in range(1, 12)}
        history = [(K - self.DAY * (days + 7 * i), dict(xi), frozenset()) for i in range(9, -1, -1)]
        history[-1][1][11] = (minutes, True)
        squads = [frozenset(h[1]) for h in history]
        role = {p: "GK" if p == 1 else "ST" if p == 11 else "CB" for p in xi}
        own = {p: pr.start_probability(pr.start_features(history, p, K)) for p in xi}
        return pr.rest_chances(history, squads, [], (history[-1][0], False, None, False), K, own, role, {}, Counter())

    def test_every_feature_has_a_value_and_every_chance_is_one(self):
        got = self.chances(90, 7)
        self.assertEqual(set(got), set(range(1, 12)))
        self.assertTrue(all(0 < v < 1 for v in got.values()))

    def test_a_striker_taken_off_early_is_likelier_to_be_rested_three_days_later(self):
        self.assertLess(self.chances(65, 3)[11], self.chances(90, 3)[11])
        self.assertLess(self.chances(65, 3)[11], self.chances(65, 7)[11])

    def test_the_trees_match_the_ones_that_were_tested(self):
        model = json.loads(pr.REST_FILE.read_bytes())
        row = [0.5] * len(pr.REST_FEATURES)
        z = model["base"]
        for features, cuts, leaves in model["trees"]:
            i = 0
            while i < len(features):
                i = 2 * i + (2 if row[features[i]] > cuts[i] else 1)
            z += leaves[i - len(features)]
        self.assertAlmostEqual(sum(part(row) for part in pr.load_rest_model()), z, places=9)

    def test_the_calendar_around_a_match(self):
        d = self.DAY
        matches = [(1, K - 7 * d, 10, 20), (2, K - 3 * d, 30, 10), (3, K, 10, 40), (4, K + 4 * d, 10, 50)]
        calendar, cups = pr._match_calendar(matches, {2, 4}, {(2, 10): frozenset(range(11))})
        ks, around = pr._around(calendar, cups, 10, K)
        self.assertEqual(ks, [(K - 3 * d, frozenset(range(11)))])
        self.assertEqual(around, (K - 3 * d, True, K + 4 * d, True))
        self.assertEqual(pr._around(calendar, cups, 99, K), ([], (None, False, None, False)))


@patch.object(pr, "COVER", False)     # the placing rules on their own, from made-up chances
class SwapTests(unittest.TestCase):
    """MC-0143: the least needed player makes way for one who fits (Acheampong, Chelsea, 2026-12-29)."""
    def test_the_least_likely_centre_back_makes_way_for_the_striker_not_the_spare_man_up_front(self):
        roles = {1: "GK", 2: "LB", 3: "CB", 4: "CB", 5: "CB", 6: "RB", 7: "DM", 8: "DM", 9: "LW", 10: "AM", 11: "RW", 12: "ST"}
        chance = Counter({p: 0.9 for p in roles})
        chance[4], chance[12] = 0.6, 0.5
        raw = lambda p, _: ((0.0, 1000.0), "GK" if p == 1 else pr.role_group(roles[p]), 0)
        placed = {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-2-3-1", lambda p: Counter({roles[p]: 3}), True)[2]}
        self.assertEqual(placed[12], "ST")
        self.assertNotIn(4, placed)
        self.assertEqual((placed[3], placed[5]), ("CB", "CB"))


@patch.object(pr, "COVER", False)     # the placing rules on their own, from made-up chances
class StrikerTests(unittest.TestCase):
    """MC-0117: no right-back at striker because the strikers are out (Hume, Sunderland, 2026-12-24)."""
    ROLES = {1: "GK", 2: "LB", 3: "CB", 4: "CB", 5: "RB", 6: "DM", 7: "DM", 8: "LW", 9: "AM",
             10: "RW", 11: "RW", 12: "ST"}

    def place(self, striker_chance):
        chance = Counter({p: 0.9 for p in self.ROLES})
        chance[10], chance[12] = 0.5, striker_chance
        raw = lambda p, _: ((0.0, 1000.0), "GK" if p == 1 else pr.role_group(self.ROLES[p]), 0)
        return {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-2-3-1",
                                                    lambda p: Counter({self.ROLES[p]: 3}), True)[2]}

    def test_the_likeliest_striker_comes_in_for_the_least_needed_player(self):
        placed = self.place(0.3)
        self.assertEqual(placed[12], "ST")
        self.assertNotIn(10, placed)                # the spare, less likely right winger
        self.assertEqual((placed[8], placed[11]), ("LW", "RW"))
        self.assertEqual(len(placed), 11)

    def test_a_striker_with_almost_no_chance_changes_nothing(self):
        placed = self.place(0.01)
        self.assertNotIn(12, placed)
        self.assertEqual(len(placed), 11)

    def test_a_striker_already_picked_takes_the_slot(self):
        roles = {**{p: Counter({r: 3}) for p, r in self.ROLES.items() if p < 11},
                 11: Counter({"LW": 8, "ST": 1})}
        roles[8] = Counter({"AM": 3})
        predicted = [(p, "GK" if p == 1 else "X", 0.0, 0.9, slot) for p, slot in
                     zip(roles, ("GK", "LB", "CB", "CB", "RB", "DM", "DM", "ST", "AM", "RW", "LW"))]
        placed = {x[0]: x[4] for x in pr._with_striker(predicted, predicted, roles.get, None)}
        self.assertEqual(placed[11], "ST")
        self.assertEqual(set(placed), set(roles))


@patch.object(pr, "COVER", False)     # the placing rules on their own, from made-up chances
class DefenderTests(unittest.TestCase):
    """MC-0129: no midfielder at right-back while a right-back is available (Merino and White,
    Arsenal, 2026-12-29)."""
    ROLES = {1: "GK", 2: "LB", 3: "CB", 4: "CB", 5: "DM", 6: "DM", 7: "CM", 8: "LW", 9: "AM",
             10: "RW", 11: "ST", 12: "RB"}

    def place(self, full_back_chance):
        chance = Counter({p: 0.9 for p in self.ROLES})
        chance[6], chance[12] = 0.44, full_back_chance
        raw = lambda p, _: ((0.0, 1000.0), "GK" if p == 1 else pr.role_group(self.ROLES[p]), 0)
        return {x[0]: x[4] for x in pr._pick_lineup(chance, set(), raw, K, "4-2-3-1",
                                                    lambda p: Counter({self.ROLES[p]: 3}), True)[2]}

    def test_the_right_back_comes_in_for_the_least_needed_midfielder(self):
        placed = self.place(0.42)
        self.assertEqual(placed[12], "RB")
        self.assertNotIn(6, placed)
        self.assertEqual((placed[5], placed[7]), ("DM", "DM"))
        self.assertEqual(len(placed), 11)

    def test_a_right_back_with_almost_no_chance_changes_nothing(self):
        placed = self.place(0.01)
        self.assertNotIn(12, placed)
        self.assertEqual(len(placed), 11)

    def test_a_winger_may_hold_a_wing_back_slot_but_not_full_back(self):
        roles = lambda p: Counter({"RM": 3})
        self.assertTrue(pr._plays(1, "W", "RWB", roles, None))
        self.assertFalse(pr._plays(1, "W", "RB", roles, None))


class SlotFitTests(unittest.TestCase):
    """MC-0067: a midfielder covers full-back, not centre-back (Szoboszlai, Liverpool, 2026-12-17)."""

    def test_a_cb_rb_takes_cb_and_the_extra_midfielder_rb(self):
        roles = {1: Counter({"GK": 3}), 2: Counter({"LB": 3}), 3: Counter({"CB": 3}),
                 4: Counter({"RB": 12, "CB": 2}), 5: Counter({"DM": 15}), 6: Counter({"DM": 3}),
                 7: Counter({"DM": 16}), 8: Counter({"LW": 3}), 9: Counter({"AM": 3}),
                 10: Counter({"RW": 3}), 11: Counter({"ST": 3})}
        last = {4: "CB"}
        predicted = [(p, "GK" if p == 1 else "X", 0.0, 0.9, None) for p in roles]
        slots = pr.formation_slots("4-2-3-1")
        placed = {x[0]: x[4] for x in pr._place_best(predicted, slots, roles.get, last.get)}
        self.assertEqual(placed[4], "CB")
        self.assertEqual(placed[3], "CB")
        self.assertEqual(sorted(placed[p] for p in (5, 6, 7)), ["DM", "DM", "RB"])

    def test_the_ranks_keep_their_own_fit(self):
        self.assertEqual(pr.GROUP_FIT[frozenset(("CB", "DM"))], 0.4)
        self.assertEqual(pr.GROUP_FIT[frozenset(("FB", "DM"))], 0.2)
        self.assertGreater(pr.role_fit("DM", "RB"), pr.role_fit("DM", "CB"))
