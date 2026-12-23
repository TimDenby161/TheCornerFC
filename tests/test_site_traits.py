from datetime import datetime, timedelta, timezone
import unittest

from thecornerfc.models.player_ratings import STATS
from thecornerfc.publish.site_traits import player_traits

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def row(player, fixture, minutes=90, **stats):
    return (fixture, player, player, minutes, True, "F", "ST", None, 2026, 39, "FT", *(stats.get(k) for k in STATS[3:]), None)


class TraitTests(unittest.TestCase):
    def traits(self, role="ST", n=21, late=None, matches=28, league=39):
        # fixture i was i days ago, each team (one player) at home, 1.0 expected goals to 1.0
        fixtures = [(i, NOW - timedelta(days=i), league, "League", 0, 1, 1, 1, "England", 1.0, 1.0)
                    for i in range(1, matches + 1)]
        apps = [row(p, i, key_passes=(late if p == 0 and late is not None and i <= 8 else p % 5 + i % 2),
                    shots_on=1 + i % 2, passes=20, passes_accurate=20 - p % 7, tackles=p, dribbles=2, dribbles_won=1)
                for p in range(n) for i in range(1, matches + 1)]
        return player_traits({p: role for p in range(n)}, apps, fixtures, NOW)

    def test_ranks_him_among_his_position_in_his_league(self):
        out = self.traits()
        self.assertEqual(out[20]["q_def_work"], 100)
        self.assertEqual(out[0]["q_def_work"], 0)
        self.assertEqual(out[0]["q_security"], 95)       # level at the top with players 7 and 14: 18 below, half of those two
        self.assertEqual((out[0]["q_peers"], out[0]["q_league"], out[0]["q_wide"]), (20, 39, 0))
        self.assertNotIn("q_tackling", out[0])           # not one of a striker's

    def test_needs_minutes_and_enough_others(self):
        self.assertEqual(self.traits(n=19), {})
        self.assertEqual(self.traits(matches=9), {})

    def test_a_change_needs_to_stand_out_from_his_own_spread(self):
        self.assertGreaterEqual(self.traits(late=6)[0]["d_creating"], 30)
        self.assertFalse([k for v in self.traits().values() for k in v if k.startswith("d_")])


if __name__ == "__main__":
    unittest.main()
