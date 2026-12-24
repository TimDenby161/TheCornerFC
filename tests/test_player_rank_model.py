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


def app(fixture, player, role, season, *, team=1, minutes=90, goals=0, key_passes=0, passes=40, shots_on=None):
    stats = dict.fromkeys(pr.STATS[3:], 0)
    # every goal is a shot on target (finishing reads both since MC-0084)
    stats.update(goals=goals, shots_on=goals if shots_on is None else shots_on, key_passes=key_passes, passes=passes, passes_accurate=int(passes * .8), duels=10, duels_won=5,
                 saves=3 + player % 2, goals_conceded=1)
    return (fixture, team, player, minutes, True, "G" if role == "GK" else "M", role, None, season, 39, "FT",
            *stats.values(), 1.0)


class PositionLevels(unittest.TestCase):
    """season_model step 6 on a small made-up league: 20 central mids, 20 wingers and 2 keepers
    over two seasons, with enough young and old players for the age curve to be measured."""
    BORN = ([(p, date(2002, 1, 1)) for p in range(1, 31)] + [(p, date(1992, 1, 1)) for p in range(31, 41)]
            + [(41, date(1994, 1, 1)), (42, date(1990, 1, 1))])

    def model(self, extra=(), projections=None):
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
                               position_ranks=ranks, projections=projections)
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

    def test_ranks_before_matching_are_handed_back(self):
        # MC-0090: the latest season's ranks before the spreads are matched, which order equal ranks
        apps, fid = [], 0
        for season in (2024, 2025):
            for game in range(30):
                fid += 1
                for player in range(1, 41):
                    apps.append(app(fid, player, "CM" if player <= 20 else "RW", season,
                                    goals=player % 3 == 0, key_passes=player % 5, passes=30 + player))
                for keeper in (41, 42):
                    apps.append(app(fid, keeper, "GK", season, passes=20 + keeper))
        args = dict(born=self.BORN, team_level=[(1, 2024, 1000.0, 30), (1, 2025, 1000.0, 30)], careers=[],
                    covered=[(1, 2024), (1, 2025)], team_games=[(1, 2024, 30), (1, 2025, 30)])
        team_rank = {(a[0], a[1]): 1000.0 for a in apps}
        plain = pr.season_model(pr._norms(apps), apps, team_rank, **args)
        unmatched = {}
        pr.season_model(pr._norms(apps), apps, team_rank, match_spreads=True, unmatched=unmatched, **args)
        self.assertEqual(unmatched, {p: r for p, y, r, *_ in plain if y == 2025})

    def test_related_positions_pay_less(self):
        full = 10.0
        fit = lambda a, b: min(2 * (1 - pr.GROUP_FIT.get(frozenset((a, b)), pr.OFF_ROLE_FIT)), pr.UNRELATED_MAX)
        self.assertAlmostEqual(full * fit("FB", "WB"), 3.0)
        self.assertAlmostEqual(full * fit("W", "WB"), 10.0)
        self.assertAlmostEqual(full * fit("AM", "WB"), 14.0)


class KeeperAbility(unittest.TestCase):
    """MC-0074: keepers on ability, with a small penalty for being dropped when fit."""

    def test_first_choice_share_counts_starts_against_bench_and_ignores_absences(self):
        benches = {(1, 2026): [5, 0], (1, 2025): [38, 9], (2, 2026): [10, 5], (2, 2025): [10, 21]}
        self.assertAlmostEqual(pr.first_choice_share(benches, 1, (2026, 2025)), 43 / 52)
        self.assertAlmostEqual(pr.first_choice_share(benches, 2, (2026, 2025)), 20 / 46)
        self.assertIsNone(pr.first_choice_share(benches, 3, (2026, 2025)))

    def test_dropped_penalty_is_small_capped_and_none_for_a_first_choice(self):
        self.assertEqual(pr.dropped_penalty(61.0, 0.85, 3.0), 61.0)
        self.assertEqual(pr.dropped_penalty(61.0, 0.8, 3.0), 61.0)
        self.assertEqual(pr.dropped_penalty(61.0, 0.4, 3.0), 59.5)
        self.assertEqual(pr.dropped_penalty(61.0, 0.0, 3.0), 58.0)
        self.assertEqual(pr.dropped_penalty(61.0, None, 3.0), 61.0)
        self.assertEqual(pr.dropped_penalty(1.0, 0.0, 3.0), 0.0)

    def test_keepers_lose_the_share_markdown_and_outfield_players_keep_it(self):
        def share_model(flag):
            apps, fid = [], 0
            for season in (2024, 2025):
                for game in range(30):
                    fid += 1
                    for player in range(1, 41):
                        apps.append(app(fid, player, "CM" if player <= 20 else "RW", season, passes=30 + player))
                    apps.append(app(fid, 41, "GK", season, passes=60))
                    if game < 10:                      # keeper 42 plays a third of the games
                        apps.append(app(fid, 42, "GK", season, passes=62))
            rows = pr.season_model(pr._norms(apps), apps, {(a[0], a[1]): 1000.0 for a in apps},
                                   born=PositionLevels.BORN, team_level=[(1, 2024, 1000.0, 30), (1, 2025, 1000.0, 30)],
                                   careers=[], covered=[(1, 2024), (1, 2025)], team_games=[(1, 2024, 30), (1, 2025, 30)],
                                   keeper_share_markdown=flag)
            return {(p, y): r for p, y, r, *_ in rows}
        marked, unmarked = share_model(True), share_model(False)
        self.assertGreater(unmarked[(42, 2025)], marked[(42, 2025)])
        self.assertEqual({k: v for k, v in marked.items() if k[0] <= 40}, {k: v for k, v in unmarked.items() if k[0] <= 40})


class KeeperRecent(unittest.TestCase):
    """MC-0075: a fit keeper loses up to RECENT_POINTS for not playing his club's last matches."""

    def test_recent_share_and_the_four_point_penalty(self):
        last5 = [{1: 90, 2: 0}] * 2 + [{2: 90}] * 3
        self.assertEqual(pr.recent_share(last5, 2), 0.6)
        self.assertEqual(pr.recent_share(last5, 3), 0.0)
        self.assertEqual(pr.recent_share([], 1), 0.0)
        self.assertEqual(pr.dropped_penalty(63.9, 0.0, pr.RECENT_POINTS), 59.9)
        self.assertEqual(pr.dropped_penalty(61.4, 1.0, pr.RECENT_POINTS), 61.4)
        self.assertEqual(pr.dropped_penalty(61.0, 0.4, pr.RECENT_POINTS), 59.0)


class UnprovenStart(unittest.TestCase):
    """MC-0071: an unproven player starts from his club's level, not the flat prior."""

    def model(self, flag):
        apps, fid = [], 0
        for season in (2024, 2025):
            for game in range(30):
                fid += 1
                for player in range(1, 41):
                    apps.append(app(fid, player, "CM" if player <= 20 else "RW", season, passes=30 + player))
                apps.append(app(fid, 41, "GK", season, passes=60))
                apps.append(app(fid, 42, "GK", season, passes=62))
                if season == 2024 and game == 0:   # player 51: ten minutes once, no birth date
                    apps.append(app(fid, 51, "CM", season, minutes=10, passes=30))
        rows = pr.season_model(pr._norms(apps), apps, {(a[0], a[1]): 1000.0 for a in apps},
                               born=PositionLevels.BORN, team_level=[(1, 2024, 1000.0, 30), (1, 2025, 1000.0, 30)],
                               careers=[(51, 2025, 1)], covered=[(1, 2024), (1, 2025)],
                               team_games=[(1, 2024, 30), (1, 2025, 30)], unproven_start=flag)
        return {(p, y): (r, m) for p, y, r, m, _ in rows}

    def test_an_unproven_player_moves_and_regulars_do_not(self):
        old, new = self.model(False), self.model(True)
        self.assertNotEqual(old[(51, 2025)][0], new[(51, 2025)][0])
        self.assertEqual(new[(51, 2024)][1], 10)               # shows the minutes he played
        self.assertEqual({k: v for k, v in old.items() if k[0] != 51}, {k: v for k, v in new.items() if k[0] != 51})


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


class RankUnmatchedMigration(unittest.TestCase):
    def test_the_migration_is_in_the_schema(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        text = (root / "db/migrations/20261221_player_rank_unmatched.sql").read_text()
        self.assertIn(text, (root / "db/schema.sql").read_text())
        self.assertIn("rank_unmatched numeric(4,1)", text)


class PlayerXg(unittest.TestCase):
    """MC-0084: finishing from each player's share of his side's xG."""
    N = len(pr.STATS) - 3

    def row(self, fid, team, player, goals, shots_on, opp_xg):
        r = list(app(fid, player, "ST", 2025, team=team, goals=goals, shots_on=shots_on))
        r[-1] = opp_xg
        return tuple(r)

    def test_splits_the_sides_xg_by_shots_on_target(self):
        # side 1 had 2.0 xG (the opponent's rows carry it); player 1 had 3 of its 4 shots on target
        rows = [self.row(1, 1, 1, 1, 3, 0.5), self.row(1, 1, 2, 0, 1, 0.5), self.row(1, 2, 3, 0, 2, 2.0)]
        out = pr.player_xg(rows)
        self.assertEqual(len(out[0]), len(rows[0]) + 1)
        self.assertEqual(out[0][-1], 0.5)                                # the opponent's xG stays last
        self.assertAlmostEqual(out[0][-2], pr.XG_SCALE * 2.0 * 3 / 4)
        self.assertAlmostEqual(out[2][-2], pr.XG_SCALE * 0.5)            # all of side 2's shots on target
        self.assertAlmostEqual(pr._row_stats({"stats": out[0][11:], "minutes": 90})["pxg"], pr.XG_SCALE * 1.5)

    def test_without_the_sides_xg_uses_goals_per_shot_on_target(self):
        out = pr.player_xg([self.row(1, 1, 1, 1, 2, None), self.row(1, 2, 2, 0, 1, None)])
        self.assertAlmostEqual(out[0][-2], pr.GOALS_PER_SHOT_ON * 2)
        self.assertAlmostEqual(pr._row_stats({"stats": self.row(1, 1, 1, 0, 3, None)[11:], "minutes": 90})["pxg"],
                               pr.GOALS_PER_SHOT_ON * 3)                 # a row that never went through player_xg

    def test_beating_xg_counts_more_with_more_shots(self):
        def fin(goals, xg, shots_on):
            s = dict.fromkeys(pr.SUMS, 0.0)
            s.update(minutes=900, goals=goals, pxg=xg, shots_on=shots_on)
            return pr.metrics(s)["xg_fin"]
        self.assertAlmostEqual(fin(5, 5, 20), 0.5)                       # on his xG: his xG per 90
        few, many = fin(10, 5, 20) - fin(5, 5, 20), fin(10, 5, 400) - fin(5, 5, 400)
        self.assertAlmostEqual(few, 0.5 * 20 / (20 + pr.FINISHING_K))
        self.assertGreater(many, 2 * few)
        self.assertEqual(pr.SKILLS["finishing"], {"xg_fin": 1.0})


if __name__ == "__main__":
    unittest.main()


class HandSetCaps(unittest.TestCase):
    """MC-0078: a hand-set cap holds until CAP_RELEASE_MINUTES league minutes after the set date."""

    def _fixtures(self, minutes_after, minutes_before=0):
        from datetime import datetime, timezone
        fx = [(1, datetime(2026, 12, 1, tzinfo=timezone.utc), 10, 11, False, 2026),
              (2, datetime(2026, 12, 27, tzinfo=timezone.utc), 10, 12, False, 2026),
              (3, datetime(2027, 1, 3, tzinfo=timezone.utc), 10, 13, True, 2026)]
        apps = {1: [{"team": 10, "player": 7, "minutes": minutes_before}],
                2: [{"team": 10, "player": 7, "minutes": minutes_after}],
                3: [{"team": 10, "player": 7, "minutes": 900}]}
        return fx, apps

    def test_cap_holds_without_enough_minutes_after_it_was_set(self):
        fx, apps = self._fixtures(minutes_after=90, minutes_before=2000)
        held = pr.held_caps({7: (42.0, date(2026, 12, 20))}, fx, apps)
        self.assertEqual(held, {7: 42.0})

    def test_cap_lapses_after_release_minutes(self):
        fx, apps = self._fixtures(minutes_after=pr.CAP_RELEASE_MINUTES)
        self.assertEqual(pr.held_caps({7: (42.0, date(2026, 12, 20))}, fx, apps), {})

    def test_apply_caps_lowers_only_the_current_season_and_never_raises(self):
        rows = [(7, 2025, 55.0, 0, None), (7, 2026, 56.9, 0, None), (8, 2026, 30.0, 10, None)]
        proj = {7: {2027: 58.4, 2028: 40.0}}
        pos = {7: {"CM": 57.0, "DM": 41.0}}
        out = pr.apply_caps({7: 42.0, 8: 42.0}, 2026, rows, proj, pos)
        self.assertEqual(out, [(7, 2025, 55.0, 0, None), (7, 2026, 42.0, 0, None), (8, 2026, 30.0, 10, None)])
        self.assertEqual(proj, {7: {2027: 42.0, 2028: 40.0}})
        self.assertEqual(pos, {7: {"CM": 42.0, "DM": 41.0}})

    def test_the_shipped_file_loads(self):
        caps = pr.load_rating_caps()
        self.assertEqual(caps[402633], (42.0, date(2026, 12, 20)))


class SquadMembersWithoutMinutes(unittest.TestCase):
    """MC-0079: a current squad member with no minutes here is rated from nothing, marked down
    for not playing at his club, and placed by his broad position (a keeper as a keeper)."""

    def model(self, unrated, born91=date(2007, 12, 27)):
        apps, fid = [], 0
        for season in (2024, 2025):
            for game in range(30):
                fid += 1
                for player in range(1, 41):
                    apps.append(app(fid, player, "CM" if player <= 20 else "RW", season, passes=30 + player))
                for keeper in (41, 42):
                    apps.append(app(fid, keeper, "GK", season, passes=20 + keeper))
        born = PositionLevels.BORN + [(90, date(2008, 7, 1))] + ([(91, born91)] if born91 else [])
        proj = {}
        rows = pr.season_model(pr._norms(apps), apps, {(a[0], a[1]): 1000.0 for a in apps}, born=born,
                               team_level=[(1, 2024, 1000.0, 30), (1, 2025, 1000.0, 30)], careers=[],
                               covered=[(1, 2024), (1, 2025)], team_games=[(1, 2024, 30), (1, 2025, 30)],
                               projections=proj, unrated=unrated, squad_absence=True)
        return {(r[0], r[1]): r for r in rows}, proj

    def test_every_season_and_a_projection(self):
        rows, proj = self.model([(90, "G", 1), (91, "F", 1)])
        for p in (90, 91):
            self.assertEqual(sorted(y for q, y in rows if q == p), list(range(pr.FILL_FROM_SEASON, 2026)))
            self.assertIn(p, proj)
        self.assertEqual(rows[(91, 2025)][4], 1)         # this season shown at his club, no minutes
        self.assertEqual(rows[(91, 2025)][3], 0)

    def test_marked_down_at_his_club_and_not_without_one(self):
        at_club, _ = self.model([(91, "F", 1)])
        no_club, _ = self.model([(91, "F", None)])
        injured, _ = self.model([(91, "F")])              # injury-list rows carry no club
        self.assertLess(at_club[(91, 2025)][2], no_club[(91, 2025)][2])
        self.assertEqual(injured[(91, 2025)][2], no_club[(91, 2025)][2])

    def test_keepers_take_no_squad_markdown(self):
        at_club, _ = self.model([(90, "G", 1)])
        no_club, _ = self.model([(90, "G", None)])
        self.assertEqual(at_club[(90, 2025)][2], no_club[(90, 2025)][2])

    def test_the_query_reads_squads_and_maps_attackers(self):
        self.assertIn("team_squads", pr.UNRATED_SQL)
        self.assertIn("squad_snapshots", pr.UNRATED_SQL)
        self.assertIn("translate(", pr.UNRATED_SQL)

    def test_an_impossible_birth_date_reads_as_none(self):
        # MC-0080: the feed's placeholder (born after the season started) is ignored, as is a coach's
        rank = lambda b: self.model([(91, "F", 1)], born91=b)[0][(91, 2025)][2]
        none = rank(None)
        self.assertEqual(rank(date(2026, 9, 23)), none)
        self.assertEqual(rank(date(1970, 1, 1)), none)
        self.assertNotEqual(rank(date(2007, 12, 27)), none)


class SpreadMatchingTests(unittest.TestCase):
    """MC-0082: each role group's season ranks take the spread of all regulars together."""

    def test_quantiles_map_across_and_ends_shift(self):
        mine, pooled = [60.0, 70.0, 80.0], [50.0, 60.0, 70.0, 80.0, 90.0]
        self.assertEqual(pr.spread_rank(70.0, mine, pooled), 70.0)
        self.assertEqual(pr.spread_rank(75.0, mine, pooled), 80.0)
        self.assertEqual(pr.spread_rank(85.0, mine, pooled), 90.0)     # MC-0088: held at the best regular's
        self.assertEqual(pr.spread_rank(55.0, mine, pooled), 45.0)
        self.assertEqual(pr.spread_rank(99.0, [10.0, 20.0], [50.0, 95.0]), 95.0)

    def test_every_group_gets_the_same_shares_and_keeps_its_order(self):
        rows, group_of = [], {}
        for g, base in (("CB", 55), ("ST", 70), ("GK", 62)):
            for i in range(40):
                p = len(rows)
                rows.append((p, 2026, base + i * 0.5, 1000, None))
                group_of[(p, 2026)] = g
        rows.append((999, 2026, 90.0, 100, None))          # not a regular: mapped, not counted
        group_of[(999, 2026)] = "CB"
        out = pr._match_spreads(rows, group_of, 2026)
        by = {}
        for (p, _, r, m, _) in out:
            if m >= pr.SPREAD_MINUTES:
                by.setdefault(group_of[(p, 2026)], []).append(r)
        shares = {g: sum(r >= 70 for r in v) for g, v in by.items()}
        self.assertEqual(len(set(shares.values())), 1, shares)
        cb = [r for (p, _, r, _, _) in out if group_of[(p, 2026)] == "CB" and p != 999]
        self.assertEqual(cb, sorted(cb))
        self.assertEqual(out[-1][2], max(cb))               # MC-0088: held at the best regular's, not past

    def test_the_season_under_way_counts_regulars_in_proportion(self):
        # MC-0092: half the season played, so 450 minutes make a regular
        class Conn:
            def execute(self, sql, params):
                return type("R", (), {"fetchone": lambda self: (2026, 190, 380)})()
        self.assertEqual(pr.current_spread_marks(Conn()), {2026: pr.SPREAD_MINUTES / 2})
        rows = [(p, 2026, 50.0 + p, 500, None) for p in range(40)] + [(99, 2026, 99.0, 400, None)]
        group_of = {(p, 2026): "CB" for p in list(range(40)) + [99]}
        self.assertEqual(len(pr._spread_maps(rows, group_of)), 0)                        # nobody has 900
        self.assertEqual(len(pr._spread_maps(rows, group_of, {2026: 450.0})[2026]["CB"][0]), 40)

    def test_a_complete_season_keeps_the_full_mark(self):
        class Conn:
            def execute(self, sql, params):
                return type("R", (), {"fetchone": lambda self: (2025, 380, 380)})()
        self.assertEqual(pr.current_spread_marks(Conn()), {})

    def test_midfielders_are_matched_together(self):
        # MC-0095: AM and CM share the M group, so a strong AM stays above a CM he out-ranks
        # even when attacking mids as a whole rank higher than central mids
        rows = [(p, 2026, 70.0 + p * 0.5, 1000, None) for p in range(40)]            # AMs: 70 to 89.5
        rows += [(100 + p, 2026, 55.0 + p * 0.5, 1000, None) for p in range(40)]     # CMs: 55 to 74.5
        rows += [(200 + p, 2026, 60.0 + p * 0.5, 1000, None) for p in range(40)]     # CBs: 60 to 79.5
        group_of = {(p, 2026): "AM" if p < 100 else "CM" if p < 200 else "CB" for p, *_ in rows}
        out = {p: r for p, _, r, _, _ in pr._match_spreads(rows, group_of, 2026)}
        self.assertGreater(out[10], out[139])          # AM 75.0 above the best CM, 74.5
        self.assertEqual(pr.SPREAD_GROUPS["AM"], pr.SPREAD_GROUPS["CM"])

    def test_the_top_keeps_its_gaps_and_defenders_stop_at_the_cap(self):
        # MC-0108: each group's best no longer shares one number, and GK and D top out at TOP_CAP
        rows, group_of = [], {}
        for i, g in enumerate(("CB", "CM", "ST", "GK")):
            for k in range(100):
                p = i * 1000 + k
                rows.append((p, 2026, 75.0 + k * 0.2 + (5.0 if k == 99 else 0.0) * (i + 1) / 4, 1000, None))
                group_of[(p, 2026)] = g
        out = {p: r for p, _, r, _, _ in pr._match_spreads(rows, group_of, 2026)}
        bests = [out[i * 1000 + 99] for i in range(4)]
        self.assertEqual(len(set(bests)), 4, bests)                   # no shared top number
        self.assertLessEqual(out[99], pr.TOP_CAP["D"])                # best CB at most 95
        self.assertLessEqual(out[3099], pr.TOP_CAP["GK"])
        self.assertGreater(out[2099], pr.TOP_CAP["D"])                # a striker can go past it

    def test_the_best_midfielder_stays_at_his_rank_before_matching(self):
        # MC-0120: midfielders stand as far clear of their own top 1% as strikers, from lower down;
        # matching used to put their best level with the best striker
        rows, group_of = [], {}
        for i, (g, low) in enumerate((("AM", 60.0), ("ST", 63.0))):
            for k in range(200):
                p = i * 1000 + k
                rows.append((p, 2026, low + k * 0.15 + (4.0 if k == 199 else 0.0), 1000, None))
                group_of[(p, 2026)] = g
        out = {p: r for p, _, r, _, _ in pr._match_spreads(rows, group_of, 2026)}
        self.assertLessEqual(out[199], 60.0 + 199 * 0.15 + 4.0)
        self.assertLess(out[199], out[1199])
        mids = [out[k] for k in range(200)]
        self.assertEqual(mids, sorted(mids))                          # nobody changes places within the group
        with patch.object(pr, "OWN_BEST_CAP", set()):
            free = {p: r for p, _, r, _, _ in pr._match_spreads(rows, group_of, 2026)}
        self.assertEqual(free[199], free[1199])                       # what it did before
        self.assertEqual([out[1000 + k] for k in range(200)], [free[1000 + k] for k in range(200)])   # strikers unmoved

    def test_a_small_group_is_left_alone(self):
        rows = [(p, 2026, 50.0 + p, 1000, None) for p in range(40)] + [(40, 2026, 10.0, 1000, None)]
        group_of = {(p, 2026): "CB" for p in range(40)} | {(40, 2026): "GK"}   # GK: a group of one
        self.assertEqual(pr._match_spreads(rows, group_of, 2026)[-1][2], 10.0)


class PlayerVersionTests(unittest.TestCase):
    def test_the_player_version_configuration_is_valid_json(self):
        # a tuple setting (BIRTH_AGES) once failed the nightly at version registration
        from thecornerfc.evidence import model_versions, player_history
        seen = {}
        with patch.object(player_history, "register_model_version",
                          lambda conn, kind, name, **kw: seen.update(kw, name=name)):
            player_history.register_version(None)
        model_versions.version_metadata(model_versions.ModelType.PLAYER, seen["name"],
                                        configuration=seen["configuration"])
