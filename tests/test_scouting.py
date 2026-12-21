from datetime import datetime, timedelta, timezone
import unittest

from thecornerfc.models.player_ratings import STATS
from thecornerfc.publish.site_players import SITE_PLAYER_FIELDS, attach_profiles, scouting_profiles

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


def row(player, fixture, **stats):
    return (fixture, 1, player, 90, True, "F", "ST", None, 2026, 39, "FT",
            *(stats.get(k) for k in STATS[3:]), None)


class ScoutingTests(unittest.TestCase):
    def profiles(self, role="ST", n=21, ages=None):
        fixtures = [(i, NOW - timedelta(days=i), 39) for i in range(1, 23)]
        fixtures.append((600, NOW - timedelta(days=600), 39))
        positions = {p: role for p in range(n)}
        positions[99] = "CB"
        apps = [row(p, i, goals=int(p > 1), passes=15, passes_accurate=12, duels=4, duels_won=2,
                    saves=3, goals_conceded=1, dribbles=1, dribbles_won=0)
                for p in positions for i in range(1, 11)]
        apps += [row(0, i, goals=0, passes=2, passes_accurate=5) for i in range(11, 21)]
        apps += [row(0, 21, goals=5), row(1, 600, goals=5)]
        positions[98] = role
        apps += [row(98, 1, goals=5)]
        return scouting_profiles(positions, apps[::-1], fixtures, NOW, ages)

    def test_time_minutes_role_and_ties(self):
        result = self.profiles()
        self.assertEqual(result[0]["recent_apps"], 20)
        self.assertEqual(result[0]["recent_last"], 20261216)
        self.assertEqual(result[1]["recent_mins"], 900)
        self.assertEqual(result[0]["rate_goals"], 0)
        self.assertEqual(result[1]["pct_goals"], 2)    # tied with one other at the bottom
        self.assertEqual(result[2]["pct_goals"], 55)   # 2 below, 18 tied: (2 + 9) / 20
        self.assertEqual(result[2]["n_goals"], 20)
        self.assertNotIn("pct_goals", result[98])
        self.assertNotIn("pct_goals", result[99])
        self.assertNotIn("pct_goals", self.profiles(n=19)[0])

    def test_unsupported_missing_and_unreliable_rates_do_not_become_zeroes(self):
        out = self.profiles()
        self.assertNotIn("pct_pass_acc", out[0])
        self.assertEqual(out[2]["n_pass_acc"], 19)
        self.assertNotIn("pct_duels_pct", out[2])
        self.assertNotIn("pct_shots_on", out[2])
        self.assertNotIn("pct_save_pct", out[2])
        keeper = self.profiles("GK")[2]
        self.assertIn("pct_save_pct", keeper)
        self.assertIn("pct_conceded", keeper)
        self.assertNotIn("pct_goals", keeper)

    def test_age_bands_include_two_years_either_side_but_require_twenty_eligible_players(self):
        ages = {p: 20 for p in range(22)}
        ages.update({0: 18, 1: 22, 20: 23, 21: None})
        result = self.profiles(n=22, ages=ages)
        self.assertEqual(result[2]["age_n_goals"], 19)
        self.assertEqual(result[2]["age_pct_goals"], 55)
        self.assertNotIn("age_pct_goals", result[0])
        self.assertNotIn("age_pct_goals", result[21])
        self.assertEqual(result[2]["role_mins"], 900)

    def test_minutes_agree_for_filters_and_both_access_levels_without_exposing_profiles(self):
        def entry(pid):
            return {"player_id": pid, "skills": {"creating": 52}, "minutes": 400,
                    "data": [None] * len(SITE_PLAYER_FIELDS), "data_free": [None] * len(SITE_PLAYER_FIELDS)}
        rows = [entry(1), entry(2)]
        attach_profiles(rows, {1: {"recent_mins": 950, "pct_goals": 93}})
        for row, expected in zip(rows, [950, 0]):
            self.assertEqual(row["minutes"], expected)
            for field in ("data", "data_free"):
                self.assertEqual(row[field][SITE_PLAYER_FIELDS.index("minutes")], expected)
            self.assertIsNone(row["data_free"][-1])
        self.assertEqual(rows[0]["data"][-1]["creating"], 52)
        self.assertEqual(rows[0]["data"][-1]["pct_goals"], 93)
