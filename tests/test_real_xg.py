"""Real expected goals from shot positions (pipeline/real_xg.py) and the Finishing score made from them
(publish/site_finishing.py)."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from thecornerfc.models.player_ratings import STATS
from thecornerfc.pipeline import real_xg
from thecornerfc.publish import site_finishing as sf

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261231_fixture_real_xg.sql"


def app(fixture, player, minutes, season=2026, league=39, shots_on=0, goals=0):
    stats = {"shots_on": shots_on, "goals": goals}
    return (fixture, 50, player, minutes, True, "F", "ST", None, season, league, "FT", *[stats.get(k, 0) for k in STATS[3:]], None)


def shot(player, name, xg, team="a", kind="RegularPlay", event="Miss"):
    return {"player": {"id": player, "name": name}, "team_id": team, "expected_goals": xg, "situation": kind, "event_type": event}


class RealXgTests(unittest.TestCase):
    def test_the_table_is_in_the_schema_and_shut(self):
        text = MIGRATION.read_text()
        self.assertIn(text, (ROOT / "db/schema.sql").read_text())
        self.assertIn("ENABLE ROW LEVEL SECURITY", text)
        self.assertIn("FROM PUBLIC, anon, authenticated", text)

    def test_no_model_reads_it(self):
        # the owner's decision, 2026-12-31: the Finishing score only
        for path in (ROOT / "thecornerfc/models").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for name in ("real_xg", "site_finishing", "pitchapi"):
                self.assertNotIn(name, text.lower(), path.name)

    def test_a_season_off_the_free_plan_is_skipped_but_a_bad_key_stops_the_run(self):
        api = real_xg.PitchApi("key")
        api.session = Mock()
        with patch.object(real_xg.time, "sleep"):
            api.session.get.return_value = Mock(status_code=403, headers={}, text='{"error":{"code":"PLAN_UPGRADE_REQUIRED"}}')
            self.assertIsNone(api.get("/leagues/x/matches?season=2025"))
            api.session.get.return_value = Mock(status_code=403, headers={}, text='{"error":{"code":"INVALID_KEY"}}')
            with self.assertRaises(real_xg.Refused):
                api.get("/leagues")

    def test_the_leagues_agree(self):
        self.assertEqual(set(real_xg.LEAGUES), set(sf.LEAGUE_EASE))

    def test_matches_pair_by_time_and_score(self):
        def m(i, day, home, away, hg, ag):
            return {"id": i, "time_utc": f"2026-08-{day}T15:00:00Z", "home_team": {"id": home}, "away_team": {"id": away},
                    "score_home": hg, "score_away": ag}
        from datetime import datetime, timezone
        at = lambda day: datetime(2026, 8, day, 15, tzinfo=timezone.utc)
        ours = [(1, at(15), 10, 20, 2, 1), (2, at(15), 30, 40, 0, 0), (3, at(22), 20, 30, 3, 1)]
        theirs = [m("x", 15, "a", "b", 2, 1), m("y", 15, "c", "d", 0, 0), m("z", 22, "b", "c", 3, 1)]
        self.assertEqual(real_xg.pair_matches(theirs, ours),
                         {"x": (1, {"a": 10, "b": 20}), "y": (2, {"c": 30, "d": 40}), "z": (3, {"b": 20, "c": 30})})

    def test_shots_go_to_the_right_player_without_penalties(self):
        shots = {"periods": [{"period": "FirstHalf", "shots": [
            shot("p1", "Erling Haaland", 0.4, event="Goal"), shot("p1", "Erling Haaland", 0.79, kind="Penalty", event="Goal"),
            shot("p2", "Martin Ødegaard", 0.1), shot("p3", "Nobody Known", 0.2)]},
            {"period": "PenaltyShootout", "shots": [shot("p1", "Erling Haaland", 0.8)]}]}
        sides = {50: [(1, "E. Haaland", "Erling Braut Haaland"), (2, "M. Odegaard", "Martin Ødegaard")], 42: [(3, "E. Haaland", "")]}
        self.assertEqual(real_xg.match_players(shots, {"a": 50}, sides), ({1: [0.4, 1], 2: [0.1, 0]}, 1))

    def test_games_level_on_time_and_score_are_not_guessed_at(self):
        from datetime import datetime, timezone
        day = datetime(2026, 8, 15, 15, tzinfo=timezone.utc)
        ours = [(1, day, 10, 20, 1, 1), (2, day, 30, 40, 1, 1)]
        theirs = [{"id": i, "time_utc": "2026-08-15T15:00:00Z", "home_team": {"id": h}, "away_team": {"id": a}, "score_home": 1,
                   "score_away": 1} for i, h, a in (("x", "a", "b"), ("y", "c", "d"))]
        self.assertEqual(real_xg.pair_matches(theirs, ours), {})

    def test_a_shared_al_or_first_name_is_not_a_match(self):
        self.assertEqual(real_xg.likeness("Unknown Al-Someone", "S. Al Dawsari", "Salem Al Dawsari"), 0)
        self.assertEqual(real_xg.likeness("João Mario", "João Pedro", "João Pedro Junqueira"), 0)
        self.assertGreater(real_xg.likeness("Salem Al-Dawsari", "S. Al Dawsari", ""), 1)
        self.assertGreater(real_xg.likeness("Vinicius Junior", "Vinicius Junior", ""), 1)

    def test_a_surname_spelt_two_ways_is_one_player(self):
        for theirs, ours in (("Viktor Tsigankov", "V. Tsygankov"), ("Evan N'Dicka", "E. Ndicka"), ("Yehor Yarmoliuk", "Y. Yarmolyuk"),
                             ("Samuel Iling-Junior", "S. Iling-Junior"), ("Connor O'Riordan", "C. O&apos;Riordan"), ("Dagur Thórhallsson", "D. Þór\u00adhalls\u00adson")):
            self.assertGreater(real_xg.likeness(theirs, ours, ""), 0, theirs)
        self.assertEqual(real_xg.likeness("James Collins", "J. Coleman", ""), 0)
        self.assertLess(real_xg.likeness("Viktor Tsigankov", "V. Tsygankov", ""), real_xg.likeness("A. Tsigankov", "V. Tsigankov", ""))

    def test_only_a_penalty_is_nothing_not_the_estimate(self):
        shots = {"periods": [{"period": "FirstHalf", "shots": [shot("p1", "Erling Haaland", 0.79, kind="Penalty", event="Goal")]}]}
        self.assertEqual(real_xg.match_players(shots, {"a": 50}, {50: [(1, "E. Haaland", "")]}), ({1: [0.0, 0]}, 0))

    def test_few_minutes_sit_near_the_average_and_everyone_is_scored(self):
        apps, real = [], {}
        for f in range(30):                                      # 1 scores well all season, 2 is ordinary
            apps += [app(f, 1, 90), app(f, 2, 90)]
            real[f] = {1: [0.8, 1], 2: [0.2, 0]}
        apps += [app(0, 3, 20)]                                  # one good chance in 20 minutes
        real[0][3] = [0.8, 1]
        got = sf.finishing_scores({1: "ST", 2: "ST", 3: "ST"}, apps, real)
        self.assertEqual(set(got), {1, 2, 3})
        self.assertGreater(got[1], got[2])
        rate = sf.two_seasons(apps, real)
        self.assertGreater(rate[3][1] / rate[3][0], rate[1][1] / rate[1][0])     # a better rate, on almost nothing

    def test_last_season_counts_for_less_and_older_ones_not_at_all(self):
        apps = [app(1, 1, 90), app(2, 1, 90, season=2025), app(3, 1, 90, season=2024)]
        minutes, xg, _, played = sf.two_seasons(apps, {1: {1: [0.5, 0]}, 2: {1: [0.5, 0]}, 3: {1: [9, 0]}})[1]
        self.assertAlmostEqual(minutes, 90 * 1.7)
        self.assertAlmostEqual(xg, 0.5 * 1.7 / sf.LEAGUE_EASE[39])
        self.assertEqual(played, 180)

    def test_a_match_without_shots_uses_the_estimate(self):
        self.assertGreater(sf.two_seasons([app(1, 1, 90, shots_on=3)], {})[1][1], 0)
        self.assertGreater(sf.two_seasons([app(1, 1, 90, shots_on=3)], {1: {2: [0.3, 0]}})[1][1], 0)     # his weren't placed
        self.assertEqual(sf.two_seasons([app(1, 1, 90)], {1: {2: [0.3, 0]}})[1][1], 0)

    def test_nothing_changes_without_the_table(self):
        class Conn:
            def execute(self, *_):
                return self
            def fetchone(self):
                return (None,)
        skills = {1: {"finishing": 50.0}, 2: None}
        self.assertIs(sf.with_real_finishing(Conn(), skills, {1: "ST"}, []), skills)


if __name__ == "__main__":
    unittest.main()
