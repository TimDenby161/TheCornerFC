"""The player rank model as rebuilt in October 2026: counted stats only, wing-backs their own
group, stats counting more at strong clubs, a level per position, backup keepers."""
import unittest
from datetime import date
from unittest.mock import patch

from thecornerfc.models import player_ratings as pr, positions


def sums(**stats):
    s = dict.fromkeys(pr.SUMS, 0.0)
    s.update(minutes=900.0, **stats)
    return s


class Weights(unittest.TestCase):
    def test_no_match_rating_or_discipline(self):
        for group, weights in pr.WEIGHTS.items():
            self.assertFalse({"rating", "gk_rating", "discipline"} & set(weights), group)

    def test_every_group_adds_up_to_one(self):
        # a window's score is pulled towards MINUTES_PRIOR, so the scale must be the same
        for group, weights in pr.WEIGHTS.items():
            self.assertAlmostEqual(sum(abs(w) for w in weights.values()), 1.0, places=3, msg=group)

    def test_every_group_has_weights(self):
        self.assertEqual(set(pr.WEIGHTS), set(pr.OUTFIELD_GROUPS) | {"GK"})
        self.assertEqual(set(pr.POSITION_STATS), set(pr.OUTFIELD_GROUPS))
        self.assertEqual(set(pr.POSITION_OFFSET), set(pr.OUTFIELD_GROUPS))

    def test_every_weighted_stat_is_a_metric(self):
        m = pr.metrics(sums())
        for group, weights in pr.WEIGHTS.items():
            self.assertLessEqual(set(weights), set(m), group)


class Metrics(unittest.TestCase):
    def test_failed_dribbles(self):
        m = pr.metrics(sums(dribbles=30.0, dribbles_won=12.0))
        self.assertAlmostEqual(m["dribbles_lost"], 1.8)
        self.assertNotIn("rating", m)

    def test_failed_dribbles_never_negative(self):
        self.assertEqual(pr.metrics(sums(dribbles=0.0, dribbles_won=3.0))["dribbles_lost"], 0.0)

    def test_row_stats_take_the_attempts_and_no_rating(self):
        row = {"stats": [1] * len(pr.STATS[3:]) + [0.7], "minutes": 90, "opp_xg": 0.7}
        d = pr._row_stats(row)
        self.assertEqual(d["dribbles"], 1)
        self.assertNotIn("rating_mins", d)


class WingBacks(unittest.TestCase):
    def test_their_own_group(self):
        self.assertEqual(positions.group("LWB"), "WB")
        self.assertEqual(positions.group("RWB"), "WB")
        self.assertEqual(positions.group("LB"), "FB")
        self.assertIn("WB", positions.GROUP_LABELS)

    def test_fill_slots_as_full_backs_did(self):
        self.assertEqual(pr.role_fit("RB", "RWB"), pr.SAME_GROUP_FIT)
        self.assertEqual(pr.role_fit("LWB", "LB"), pr.SAME_GROUP_FIT)
        self.assertEqual(pr.role_fit("CB", "RWB"), pr.role_fit("CB", "RB"))
        self.assertEqual(pr.role_fit("RWB", "RW"), pr.role_fit("RB", "RW"))


class StrongClubs(unittest.TestCase):
    def test_stats_count_as_before_at_a_weaker_club(self):
        club = pr.TOP_STATS_FROM - 50
        gap = pr.unsoft_ceiling(pr.outfield_rank(60, club, pos="ST")) - pr.unsoft_ceiling(pr.outfield_rank(50, club, pos="ST"))
        self.assertAlmostEqual(gap, pr.OUT_STATS_WEIGHT * 10, places=6)

    def test_stats_count_double_at_the_top(self):
        club = pr.TOP_STATS_FULL
        gap = pr.unsoft_ceiling(pr.outfield_rank(40, club, pos="ST")) - pr.unsoft_ceiling(pr.outfield_rank(50, club, pos="ST"))
        self.assertAlmostEqual(gap, -pr.OUT_STATS_WEIGHT * pr.TOP_STATS * 10, places=6)

    def test_an_average_season_is_unchanged(self):
        self.assertAlmostEqual(pr.outfield_rank(50, 1100, pos="CM"), pr.soft_ceiling(100 * 1100 / pr.CLUB_RANK_MAX - pr.OUT_CLUB_OFFSET))


def app(fixture, player, role, season, *, team=1, minutes=90, goals=0, key_passes=0, passes=40):
    stats = dict.fromkeys(pr.STATS[3:], 0)
    stats.update(goals=goals, key_passes=key_passes, passes=passes, passes_accurate=int(passes * .8), duels=10, duels_won=5,
                 saves=3 + player % 2, goals_conceded=1)
    return (fixture, team, player, minutes, True, "G" if role == "GK" else "M", role, None, season, 39, "FT",
            *stats.values(), 1.0)


class PositionLevels(unittest.TestCase):
    """season_model step 6 on a small made-up league: 20 central mids, 20 wingers and 2 keepers
    over two seasons, with enough young and old players for the age curve to be measured."""
    BORN = ([(p, date(2002, 1, 1)) for p in range(1, 31)] + [(p, date(1992, 1, 1)) for p in range(31, 41)]
            + [(41, date(1994, 1, 1)), (42, date(1990, 1, 1))])

    def model(self, extra=(), projections=None, keeper_share=None):
        apps, fid = [], 0
        for season in (2024, 2025):
            for game in range(30):
                fid += 1
                for player in range(1, 41):
                    role = "CM" if player <= 20 else "RW"
                    apps.append(app(fid, player, role, season, goals=player % 3 == 0, key_passes=player % 5, passes=30 + player))
                for keeper in (41, 42):
                    apps.append(app(fid, keeper, "GK", season, passes=20 + keeper))
        apps += list(extra)
        norms = pr._norms(apps)
        team_rank = {(a[0], a[1]): 1000.0 for a in apps}
        ranks = {}
        rows = pr.season_model(norms, apps, team_rank, born=self.BORN, team_level=[(1, 2024, 1000.0, 30), (1, 2025, 1000.0, 30)],
                               careers=[], covered=[(1, 2024), (1, 2025)], team_games=[(1, 2024, 30), (1, 2025, 30)],
                               position_ranks=ranks, projections=projections, keeper_share=keeper_share)
        return rows, ranks

    def test_only_keepers_move_five_points_in_each_season_and_projection(self):
        old, new = {}, {}
        with patch.object(pr, "GK_RANK_REDUCTION", 0):
            before, positions_before = self.model(projections=old)
        after, positions_after = self.model(projections=new)
        self.assertEqual(positions_before, positions_after)
        self.assertEqual(pr.published_rank(3, "GK"), 0)
        self.assertEqual(pr.published_rank(71.7, "GK"), 66.7)
        self.assertIn(41, new)
        for (pid, year, rank, *_), (other, season, updated, *_) in zip(before, after, strict=True):
            self.assertEqual((pid, year), (other, season))
            delta = 5 if pid in (41, 42) else 0
            self.assertAlmostEqual(rank - updated, delta)
            for y, projected in new[pid].items():
                self.assertAlmostEqual(old[pid][y] - projected, delta)

    def test_each_position_moves_with_this_season(self):
        # player 30, a winger, with one start in central midfield: his rank in each is pulled
        # towards this season, as his own rank is, and not at all with no pull
        one = [app(999, 30, "CM", 2025, goals=1, key_passes=0, passes=60)]
        _, ranks = self.model(one)
        with patch.object(pr, "DEVIATION_MINUTES", 1e12):
            _, level = self.model(one)
        self.assertNotEqual(ranks[30]["CM"], level[30]["CM"])
        self.assertNotEqual(ranks[30]["W"], level[30]["W"])

    def test_every_outfield_position_played_or_not(self):
        with patch.object(pr, "FAMILIARITY_PENALTY", 10.0):      # the mechanism, at its old setting
            rows, ranks = self.model()
        self.assertEqual(set(ranks), set(range(1, 41)))          # no keeper
        for player in (5, 30):
            self.assertEqual(set(ranks[player]), set(pr.OUTFIELD_GROUPS))
        # one he has never started in pays the whole penalty for how far it is from his own: a
        # winger is nearer an attacking mid than a centre-back
        with patch.object(pr, "FAMILIARITY_PENALTY", 0.0):
            _, free = self.model()
        full = lambda a, b: 10.0 * min(2 * (1 - pr.GROUP_FIT.get(frozenset((a, b)), pr.OFF_ROLE_FIT)), pr.UNRELATED_MAX)
        self.assertAlmostEqual(free[30]["AM"] - ranks[30]["AM"], full("W", "AM"), delta=0.11)
        self.assertAlmostEqual(free[30]["CB"] - ranks[30]["CB"], full("W", "CB"), delta=0.11)
        self.assertLess(ranks[30]["CB"], ranks[30]["AM"])

    def test_a_position_he_rarely_plays_is_marked_down(self):
        # player 30, a winger, with one start in central midfield
        one = [app(999, 30, "CM", 2025, goals=1, key_passes=0, passes=60)]
        with patch.object(pr, "FAMILIARITY_PENALTY", 10.0):      # the mechanism, at its old setting
            _, ranks = self.model(one)
        self.assertEqual(set(ranks[30]), set(pr.OUTFIELD_GROUPS))
        with patch.object(pr, "FAMILIARITY_PENALTY", 0.0):
            _, free = self.model(one)
        # a winger in central midfield (fit 0.4) pays 1.2 times the penalty, less the little he has played there
        self.assertAlmostEqual(free[30]["CM"] - ranks[30]["CM"], 1.2 * 10.0, delta=1.0)
        self.assertEqual(free[30]["W"], ranks[30]["W"])          # nothing off his own position

    def test_there_is_no_extra_penalty_out_of_position(self):
        # MC-0051: his stats scored as that position's and his seasons counted by fit already mark
        # him down; the extra penalty made out-of-position ranks 4.6 points too low
        self.assertEqual(pr.FAMILIARITY_PENALTY, 0.0)
        _, ranks = self.model()
        self.assertLess(ranks[30]["CB"], ranks[30]["W"])          # a winger is still lower at centre-back

    def test_related_positions_pay_less(self):
        full = 10.0
        fit = lambda a, b: min(2 * (1 - pr.GROUP_FIT.get(frozenset((a, b)), pr.OFF_ROLE_FIT)), pr.UNRELATED_MAX)
        self.assertAlmostEqual(full * fit("FB", "WB"), 3.0)
        self.assertAlmostEqual(full * fit("W", "WB"), 10.0)
        self.assertAlmostEqual(full * fit("AM", "WB"), 14.0)


class RecentKeepers(unittest.TestCase):
    """MC-0070: a keeper's current rank follows his share of the club's last five league matches."""

    def test_recent_share_counts_his_minutes_over_the_matches(self):
        matches = [{1: 90, 2: 0}, {1: 90}, {2: 90}, {2: 90}, {2: 45, 1: 45}]
        self.assertAlmostEqual(pr.recent_share(matches, 2), 225 / 450)
        self.assertAlmostEqual(pr.recent_share(matches, 1), 225 / 450)
        self.assertEqual(pr.recent_share(matches, 3), 0.0)
        self.assertEqual(pr.recent_share([], 1), 0.0)
        self.assertEqual(pr.recent_share([{1: 95}], 1), 1.0)

    def test_squad_scale_is_the_backup_discount_at_zero_and_nothing_from_the_full_share(self):
        # 60.0 published is 65.0 before the five-point keeper shift
        self.assertEqual(pr.squad_scale(60.0, 0.0), round(65.0 * 0.8 - 5, 1))
        self.assertEqual(pr.squad_scale(60.0, pr.GK_FULL_SHARE), 60.0)
        self.assertEqual(pr.squad_scale(60.0, 1.0), 60.0)
        self.assertEqual(pr.squad_scale(60.0, 0.4), round(65.0 * 0.9 - 5, 1))

    def test_keeper_share_replaces_the_season_share_it_names_and_leaves_outfield_alone(self):
        before, _ = PositionLevels().model()
        after, _ = PositionLevels().model(keeper_share={(41, 2025): 0.0})
        old = {(p, y): r for p, y, r, *_ in before}
        new = {(p, y): r for p, y, r, *_ in after}
        self.assertLess(new[(41, 2025)], old[(41, 2025)])
        self.assertEqual({k: v for k, v in old.items() if k[0] <= 40}, {k: v for k, v in new.items() if k[0] <= 40})
        self.assertEqual(PositionLevels().model(keeper_share={(41, 2025): 1.0})[0], before)


class PossessionAdjusted(unittest.TestCase):
    """Defensive counts scaled by the opponent's share of the match's passes (MC-0062)."""
    at = {k: 11 + i for i, k in enumerate(pr.STATS[3:])}

    def row(self, fixture, team, passes, tackles):
        r = [fixture, team, team * 10, 90, True, "D", "CB", None, 2026, 39, "FT"] + [0] * len(pr.STATS[3:]) + [None]
        r[self.at["passes"]], r[self.at["tackles"]], r[self.at["dribbled_past"]] = passes, tackles, 2
        return tuple(r)

    def test_scales_defending_by_the_opponents_share(self):
        out = pr.possession_adjusted([self.row(1, 1, 600, 2), self.row(1, 2, 400, 4)])
        self.assertAlmostEqual(out[0][self.at["tackles"]], 2 * 1.25)   # opponent had 40% of the ball
        self.assertAlmostEqual(out[1][self.at["tackles"]], 4 * 0.5 / 0.6)
        self.assertAlmostEqual(out[0][self.at["dribbled_past"]], 2.5)
        self.assertEqual(out[0][self.at["passes"]], 600)                # passing as played

    def test_capped_at_double_and_left_alone_without_both_sides(self):
        out = pr.possession_adjusted([self.row(1, 1, 950, 1), self.row(1, 2, 50, 1), self.row(2, 3, 500, 3)])
        self.assertAlmostEqual(out[0][self.at["tackles"]], 2.0)
        self.assertAlmostEqual(out[1][self.at["tackles"]], 0.5 / 0.95)
        self.assertEqual(out[2][self.at["tackles"]], 3)


if __name__ == "__main__":
    unittest.main()
