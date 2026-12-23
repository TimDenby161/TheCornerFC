"""Likely blank and double gameweeks (thecornerfc/fantasy_games/double_gameweeks.py)."""
from datetime import date
import random
import unittest

from thecornerfc.fantasy_games import double_gameweeks as dg
from thecornerfc.publish.site_fantasy import _placings

TODAY = date(2026, 12, 23)
STARTS = {24: date(2027, 2, 6), 25: date(2027, 2, 10), 26: date(2027, 2, 20), 30: date(2027, 3, 20), 32: date(2027, 4, 17),
          33: date(2027, 4, 24), 35: date(2027, 5, 8), 36: date(2027, 5, 15)}
CAL = dg.CALENDAR[2026]
A, B, C, D, E, F = 1, 2, 3, 4, 5, 6
FINAL_WEEK = {11: (30, A, E, date(2027, 3, 20)), 12: (30, F, B, date(2027, 3, 20)), 13: (30, C, D, date(2027, 3, 20))}


def done(a, b, winner):
    return ([(a, b, (1, 0))], winner)


class LikelyMovesTests(unittest.TestCase):
    def moves(self, matches=FINAL_WEEK, cups=None, europe=(), ranks=None, busy=None, today=TODAY):
        cups = {dg.LEAGUE_CUP: [[done(A, C, A), done(B, D, B)]]} if cups is None else cups
        return dg.likely_moves(matches, STARTS, CAL, cups, list(europe), dg.Ties(ranks or {}), today, busy, sims=400)

    def test_a_finalists_match_leaves_the_weekend_for_the_midweek_before_it(self):
        out = self.moves()
        self.assertEqual(set(out), {11, 12})                       # C v D: neither is in the final
        chance, to = out[11]
        self.assertEqual(chance, 1)
        self.assertEqual(set(to), {25, 32})                        # 17 February counts in GW25, 21 April in GW32
        self.assertGreater(to[25], to[32])
        self.assertAlmostEqual(sum(to.values()), 1)

    def test_a_club_in_a_european_play_off_cannot_use_february(self):
        table = [(n, 100 + n, (0, 1)) for n in range(1, 13)]      # clubs 101-112 win; A is one of twelve that lose
        out = self.moves(europe=[table])
        self.assertEqual(set(out[11][1]), {32})

    def test_a_midweek_already_taken_is_left_alone(self):
        out = self.moves(busy={E: [date(2027, 2, 16)]})
        self.assertEqual(set(out[11][1]), {32})
        self.assertIn(25, out[12][1])

    def test_an_undecided_tie_gives_a_chance_and_the_stronger_club_the_bigger_one(self):
        out = self.moves(cups={dg.LEAGUE_CUP: [[([(A, C, None), (C, A, None)], None), ([(D, B, None), (B, D, None)], None)]]},
                         ranks={A: 250, C: 60, B: 80, D: 80})
        self.assertGreater(out[11][0], 0.6)
        self.assertTrue(0.3 < out[12][0] < 0.7)

    def test_a_match_fpl_has_taken_out_goes_to_the_next_free_midweek(self):
        out = self.moves({11: (None, A, E, date(2027, 1, 16))}, cups={}, today=date(2027, 1, 17))
        self.assertEqual(out[11][0], 1)
        self.assertEqual(set(out[11][1]), {25})

    def test_nothing_moves_once_fpl_would_have_moved_it(self):
        self.assertEqual(self.moves(today=date(2027, 3, 16)), {})

    def test_the_same_every_time(self):
        cups = {dg.LEAGUE_CUP: [[([(A, C, None)], None), ([(B, D, None)], None)]]}
        self.assertEqual(self.moves(cups=cups), self.moves(cups=cups))

    def test_a_round_not_drawn_yet_is_drawn(self):
        rounds = [[done(i, i + 1, i) for i in range(1, 33, 2)]]    # 32 clubs, 16 winners, then nothing listed
        left = dg.cup_survivors(random.Random(1), dg.Ties({}), rounds, 4)
        self.assertEqual(len(left), 4)
        self.assertTrue(all(c % 2 for c in left))

    def test_cup_rounds_reads_legs_and_winners(self):
        rows = [("5th Round", 7, 8, None, True, 1, 0, 7), ("Semi-finals", A, B, None, True, 2, 1, A), ("Semi-finals", B, A, None, False, None, None, None)]
        self.assertEqual(dg._cup_rounds(rows, dg.LEAGUE_CUP_FROM), [[([(A, B, (2, 1)), (B, A, None)], None)]])


class PlacingsTests(unittest.TestCase):
    def test_a_match_counts_by_the_chance_of_each_week(self):
        self.assertEqual(_placings(30, None), [(30, 1.0)])
        self.assertEqual(_placings(30, (0.75, {32: 0.5, 25: 0.25})), [(30, 0.25), (25, 0.25), (32, 0.5)])
        self.assertEqual(_placings(None, (1.0, {25: 1.0})), [(25, 1.0)])
        self.assertEqual(_placings(None, None), [])


if __name__ == "__main__":
    unittest.main()
