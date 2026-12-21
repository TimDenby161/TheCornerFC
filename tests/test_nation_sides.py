"""Attack, Defence and Baseline Strength for the Nations page (models/nation_sides.py)."""
import unittest

from thecornerfc.models import nation_sides, nations
from thecornerfc.models.nations import Result


def match(day, home, away, hg, ag):
    return Result(day, home, away, hg, ag, "FIFA World Cup qualification", True)


class NationSidesTests(unittest.TestCase):
    def test_high_scoring_sides_lean_to_attack_and_low_scoring_to_defence(self):
        games = []
        for i in range(40):
            day = f"20{10 + i // 12:02d}-{i % 12 + 1:02d}-01"
            games += [match(day, "Goalland", "Other", 4, 3), match(day, "Tightland", "Other", 0, 0)]
        payload = nation_sides.add_sides({"nations": [{"name": "Goalland"}, {"name": "Tightland"}, {"name": "Nowhere"}]},
                                         games)
        goal, tight, nowhere = payload["nations"]
        self.assertGreater(goal["attack"], goal["defence"])
        self.assertLess(tight["attack"], tight["defence"])
        self.assertNotIn("attack", nowhere)                        # never played: left alone
        rank = nations.replay(games)["Goalland"][-1]
        self.assertAlmostEqual((goal["attack"] + goal["defence"]) / 2, rank, delta=0.1)   # average to Current

    def test_the_rank_itself_is_unchanged(self):
        games = [match("2020-01-01", "A", "B", 3, 0), match("2020-02-01", "B", "A", 1, 1)]
        self.assertEqual(nation_sides.replay(games)[0], nations.replay(games))


if __name__ == "__main__":
    unittest.main()
