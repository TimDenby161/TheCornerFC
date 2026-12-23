"""Beat the Model (T-095) and the Fantasy points page for signed-in accounts (T-104): the
migrations are in the schema word for word, and nothing is reachable with the public key alone."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "db/migrations/20261123_beat_the_model.sql"
POINTS = ROOT / "db/migrations/20261123_fantasy_points_public.sql"
OPEN = ROOT / "db/migrations/20261223_fantasy_points_signed_out.sql"
TABLES = ("btm_players", "btm_picks", "btm_model", "btm_rounds", "btm_seasons")
PLAYER_FUNCTIONS = ("btm_round(integer)", "btm_pick(integer, integer, integer)", "btm_set_name(text)",
                    "btm_table(integer)")


class MigrationsTest(unittest.TestCase):
    def test_they_are_in_the_schema_word_for_word(self):
        schema = (ROOT / "db/schema.sql").read_text()
        self.assertIn(GAME.read_text(), schema)
        self.assertIn(POINTS.read_text(), schema)
        self.assertIn(OPEN.read_text(), schema)

    def test_every_game_table_has_row_level_security_and_is_shut(self):
        sql = GAME.read_text()
        for table in TABLES:
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
            self.assertRegex(sql, rf"REVOKE ALL ON [^;]*public\.{table}\b[^;]*FROM %I")

    def test_players_reach_only_their_four_functions_and_only_when_signed_in(self):
        sql = GAME.read_text()
        grant = re.search(r"GRANT EXECUTE ON FUNCTION (.*?) TO authenticated;", sql, re.S).group(1)
        self.assertEqual(sorted(re.findall(r"public\.(\w+\([^)]*\))", re.sub(r"\s+", " ", grant))),
                         sorted(PLAYER_FUNCTIONS))
        self.assertNotIn("TO anon", sql)
        self.assertIn("REVOKE ALL ON FUNCTION public.btm_score() FROM PUBLIC;", sql)

    def test_every_function_pins_its_search_path(self):
        for path in (GAME, POINTS, OPEN):
            sql = path.read_text()
            functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
            self.assertTrue(functions)
            self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions), path.name)

    def test_the_points_page_opens_only_the_predictions_to_signed_in_callers(self):
        sql = POINTS.read_text()
        self.assertNotIn("TO anon", sql)
        self.assertEqual(sql.count("auth.uid() IS NULL OR coalesce((auth.jwt()->>'is_anonymous')::boolean, false)"), 2)
        self.assertNotIn("fpl_team", sql.replace("fpl_team_owners", ""))
        self.assertNotIn("efl_predictions", sql.split("BEGIN;", 1)[1])
        self.assertEqual(set(re.findall(r"d\.name = '(\w+)'", sql)), {"fpl_predictions"})

    def test_signed_out_visitors_get_the_predictions_and_nothing_else(self):
        """Owner's decision 2026-12-23: the points and the planner without an account."""
        body = OPEN.read_text().split("BEGIN;", 1)[1]
        self.assertEqual(set(re.findall(r"d\.name = '(\w+)'", body)), {"fpl_predictions"})
        self.assertEqual(set(re.findall(r"FUNCTION public\.(\w+)", body)), {"fantasy_points_stamp", "fantasy_points_doc"})
        self.assertNotRegex(body, r"GRANT[^;]*\bON (TABLE )?public\.")



XI = ROOT / "db/migrations/20261130_btm_lineups.sql"
XI_TABLES = ("btm_xi_picks", "btm_xi_model", "btm_xi_rounds", "btm_xi_seasons")


class LineupsMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(XI.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_every_table_has_row_level_security_and_is_shut(self):
        sql = XI.read_text()
        for table in XI_TABLES:
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
            self.assertRegex(sql, rf"REVOKE ALL ON [^;]*public\.{table}\b[^;]*FROM %I")

    def test_signed_out_reaches_only_the_squad_list(self):
        sql = XI.read_text()
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.btm_xi_squad(integer)"])
        grant = re.search(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO authenticated;", sql, re.S).group(1)
        self.assertEqual(sorted(re.findall(r"public\.(\w+\([^)]*\))", re.sub(r"\s+", " ", grant))),
                         sorted(["btm_xi_round(integer)", "btm_xi_pick(integer, integer, integer[])",
                                 "btm_xi_table(integer)", "btm_xi_squad(integer)"]))
        self.assertIn("REVOKE ALL ON FUNCTION public.btm_xi_score() FROM PUBLIC;", sql)

    def test_the_model_xi_is_shown_only_once_picks_close(self):
        sql = XI.read_text()
        self.assertIn("'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()", sql)
        self.assertIn("SELECT p_kickoff - interval '90 minutes';", sql)
        # picks close at the close, and for good once the model's XI is frozen and shown
        self.assertIn("IF public.btm_xi_close(m.kickoff) <= pg_catalog.now()\n       OR EXISTS (SELECT 1 FROM public.btm_xi_model b", sql)

    def test_the_squad_list_holds_no_rank(self):
        squad = XI.read_text().split("FUNCTION public.btm_xi_squad", 1)[1].split("$$;", 1)[0]
        self.assertNotRegex(squad, r"rank|rating|predicted")

    def test_every_function_pins_its_search_path(self):
        sql = XI.read_text()
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))



FORMATION = ROOT / "db/migrations/20261210_btm_xi_formation.sql"


class FormationMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(FORMATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_only_signed_in_players_reach_the_new_pick_and_the_old_one_is_gone(self):
        sql = FORMATION.read_text()
        self.assertNotIn("TO anon", sql)
        self.assertIn("DROP FUNCTION IF EXISTS public.btm_xi_pick(integer, integer, integer[]);", sql)
        self.assertIn("REVOKE ALL ON FUNCTION public.btm_xi_pick(integer, integer, integer[], text) FROM PUBLIC;", sql)
        # the site's call with three arguments goes on working until the new page is deployed
        self.assertIn("p_formation text DEFAULT NULL", sql)

    def test_the_xi_keeps_its_order_and_the_formation_is_checked(self):
        sql = FORMATION.read_text()
        self.assertNotIn("array_agg(DISTINCT", sql)   # the old pick sorted the ids, losing their places
        self.assertIn("VALUES (v_me, p_fixture, p_team, p_players, p_formation)", sql)
        self.assertIn("regexp_split_to_table(p_formation, '-') x) <> 10", sql)

    def test_the_round_still_shows_the_model_xi_only_once_picks_close(self):
        sql = FORMATION.read_text()
        self.assertIn("'model', CASE WHEN public.btm_xi_close(m.kickoff) <= pg_catalog.now()", sql)
        self.assertIn("'formation', k.formation,", sql)

    def test_every_function_pins_its_search_path(self):
        sql = FORMATION.read_text()
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))


BOARD = ROOT / "db/migrations/20261130_btm_board.sql"


class BoardMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(BOARD.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_players_reach_only_the_board_and_never_the_rows_behind_it(self):
        sql = BOARD.read_text()
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO authenticated;", sql), ["public.btm_board(integer)"])
        self.assertNotIn("TO anon", sql)
        for fn in ("btm_board_rows(smallint, integer)", "btm_team_union(integer[], integer[])", "btm_score()", "btm_xi_score()"):
            self.assertIn(f"REVOKE ALL ON FUNCTION public.{fn} FROM PUBLIC;", sql)

    def test_the_rating_is_accuracy_pulled_to_the_average_with_a_capped_variety_bonus(self):
        sql = BOARD.read_text()
        self.assertIn("(coalesce(x.correct, 0) + 33 * a.px) / (11 * coalesce(x.played, 0) + 33)", sql)
        self.assertIn("(coalesce(s.results, 0) + 10 * a.pr) / (coalesce(s.played, 0) + 10)", sql)
        self.assertIn("(coalesce(s.exact, 0) + 10 * a.pe) / (coalesce(s.played, 0) + 10)", sql)
        self.assertIn("LEAST(0.10, 0.01 * GREATEST(coalesce(pg_catalog.cardinality(x.teams), 0) - 1, 0))", sql)
        self.assertIn("ORDER BY r.rating DESC, r.xi_correct DESC, r.results DESC", sql)

    def test_every_function_pins_its_search_path(self):
        sql = BOARD.read_text()
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))



BOTS = ROOT / "db/migrations/20261130_btm_bots.sql"


class BotsMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(BOTS.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_bots_are_named_said_what_they_do_and_reserved(self):
        sql = BOTS.read_text()
        for name in ("Coin Flip Colin", "Home Banker Hal", "Draw Merchant Dee"):
            self.assertIn(f"'{name}'", sql)
        self.assertIn("OR EXISTS (SELECT 1 FROM public.btm_bots b WHERE pg_catalog.lower(b.name) = pg_catalog.lower(v_name))", sql)

    def test_a_bot_picks_only_from_before_kick_off(self):
        xi = BOTS.read_text().split("FUNCTION public.btm_bot_xi", 1)[1].split("$$;", 1)[0]
        self.assertEqual(xi.count("f.kickoff < p_kickoff"), 2)
        self.assertNotIn("official_lineup_snapshots", xi.replace("btm_xi_started(f.fixture_id", ""))

    def test_every_table_is_shut_and_nothing_new_is_granted(self):
        sql = BOTS.read_text()
        for table in ("btm_bots", "btm_bot_rounds", "btm_bot_seasons", "btm_bot_done", "btm_bot_xi_done"):
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO authenticated;", sql),
                         ["public.btm_board(integer), public.btm_set_name(text)"])
        self.assertNotIn("TO anon", sql)

    def test_every_function_pins_its_search_path(self):
        sql = BOTS.read_text()
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))



PRIOR = ROOT / "db/migrations/20261130_btm_rating_prior.sql"


class RatingPriorMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(PRIOR.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_average_leans_on_the_model_as_10_xis_and_50_picks(self):
        sql = PRIOR.read_text()
        self.assertIn("+ 110 * m.mx)", sql)
        self.assertIn("+ 50 * m.mr)", sql)
        self.assertIn("+ 50 * m.me)", sql)
        self.assertIn("REVOKE ALL ON FUNCTION public.btm_board_avg(smallint, integer) FROM PUBLIC;", sql)
        self.assertNotIn("GRANT", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), 1)



MODEL_RATING = ROOT / "db/migrations/20261130_btm_model_rating.sql"


class ModelRatingMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(MODEL_RATING.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_the_model_is_rated_by_the_same_formula_and_only_the_board_is_granted(self):
        sql = MODEL_RATING.read_text()
        self.assertIn("public.btm_rating(x.correct, x.played, s.results, s.exact, s.played, x.teams, a.px, a.pr, a.pe))", sql)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO authenticated;", sql), ["public.btm_board(integer)"])
        self.assertNotIn("TO anon", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), 1)



MORE_BOTS = ROOT / "db/migrations/20261130_btm_more_bots.sql"


class MoreBotsMigrationTest(unittest.TestCase):
    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(MORE_BOTS.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_six_more_bots_each_say_what_they_do(self):
        sql = MORE_BOTS.read_text()
        for name in ("Form Frank", "Big Six Barry", "Goal-Fest Gary", "Away Day Ali", "Youth Yasmin", "Veteran Vic"):
            self.assertRegex(sql, rf"\('\w+', '{name}', '[^']{{20,}}")

    def test_their_rules_read_only_from_before_kick_off(self):
        sql = MORE_BOTS.read_text()
        xi = sql.split("FUNCTION public.btm_bot_xi", 1)[1].split("$$;", 1)[0]
        self.assertEqual(xi.count("f.kickoff < p_kickoff"), 6)
        form = sql.split("FUNCTION public.btm_bot_form", 1)[1].split("$$;", 1)[0]
        self.assertIn("f.kickoff < p_kickoff", form)

    def test_the_back_fill_runs_once_and_nothing_is_granted(self):
        sql = MORE_BOTS.read_text()
        self.assertIn("IF EXISTS (SELECT 1 FROM public.btm_bot_seasons s WHERE s.bot = ANY (v_new))", sql)
        self.assertNotIn("GRANT", sql)
        functions = re.findall(r"CREATE OR REPLACE FUNCTION (public\.\w+)\(", sql)
        self.assertEqual(len(re.findall(r"SET search_path = ''", sql)), len(functions))



LEAGUES = ROOT / "db/migrations/20261204_btm_leagues.sql"


class LeaguesMigrationTest(unittest.TestCase):
    """Private leagues (T-121): shut tables, and a signed-out visitor reaches only an invite's name"""

    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(LEAGUES.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_both_tables_have_row_level_security_and_are_shut(self):
        sql = LEAGUES.read_text()
        for table in ("btm_leagues", "btm_league_members"):
            self.assertIn(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;", sql)
        self.assertIn("REVOKE ALL ON public.btm_leagues, public.btm_league_members FROM %I", sql)
        self.assertNotIn("CREATE POLICY", sql)

    def test_signed_out_reaches_only_the_invite_peek(self):
        sql = LEAGUES.read_text()
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO anon;", sql), ["public.btm_league_peek(text)"])

    def test_every_player_function_checks_the_caller_and_answers_no_store(self):
        sql = LEAGUES.read_text()
        bodies = re.findall(r"FUNCTION public\.(btm_\w+)\([^)]*\) RETURNS jsonb(.*?)END; \$\$;", sql, re.S)
        self.assertEqual({n for n, _ in bodies}, {"btm_league_create", "btm_league_peek", "btm_league_join",
                                                  "btm_league_leave", "btm_leagues_mine", "btm_league_table"})
        for name, body in bodies:
            self.assertIn("private, no-store", body, name)
            if name != "btm_league_peek":
                self.assertIn("auth.uid()", body, name)
                self.assertIn("is_anonymous", body, name)

    def test_a_table_is_only_for_its_members_and_never_shows_an_email(self):
        sql = LEAGUES.read_text()
        table = sql[sql.index("FUNCTION public.btm_league_table"):]
        self.assertIn("JOIN public.btm_league_members m ON m.league_id = x.league_id AND m.user_id = v_me", table)
        self.assertNotIn("email", table)

    def test_every_function_pins_its_search_path(self):
        sql = LEAGUES.read_text()
        self.assertEqual(len(re.findall(r"CREATE OR REPLACE FUNCTION", sql)), len(re.findall(r"SET search_path = ''", sql)))


if __name__ == "__main__":
    unittest.main()


EFL = ROOT / "db/migrations/20261210_btm_efl.sql"


class EflMigrationTest(unittest.TestCase):
    """The Championship, League One and League Two in the game (T-136)."""

    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(EFL.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_every_round_table_is_keyed_by_league(self):
        sql = EFL.read_text()
        for table in ("btm_model", "btm_xi_model", "btm_rounds", "btm_xi_rounds", "btm_bot_rounds"):
            self.assertIn(f"ALTER TABLE public.{table} ADD COLUMN IF NOT EXISTS comp smallint NOT NULL DEFAULT 39;", sql)
        self.assertIn("PRIMARY KEY (season, comp, round, user_id)", sql)
        self.assertIn("PRIMARY KEY (bot, season, comp, round)", sql)
        for target in ("(season, comp, round, user_id) DO UPDATE", "(bot, season, comp, round) DO UPDATE"):
            self.assertIn(target, sql)
        self.assertNotIn("ON CONFLICT (season, round, user_id)", sql)
        self.assertNotIn("ON CONFLICT (bot, season, round)", sql)

    def test_the_four_leagues_and_no_other(self):
        sql = EFL.read_text()
        self.assertNotIn("WHERE m.league_id = 39", sql)
        self.assertNotIn("x.league_id = 39", sql)
        self.assertIn("p_comp IN (39, 40, 41, 42)", sql)
        self.assertEqual(sql.count("league_id IN (39, 40, 41, 42)"), 4)
        # nothing of the new leagues from before they joined the game (no XI known only afterwards)
        self.assertEqual(sql.count("AND (m.league_id = 39 OR m.kickoff >= '2026-12-12 00:00+00'::timestamptz)"), 2)

    def test_the_site_calls_keep_working_before_the_new_page(self):
        sql = EFL.read_text()
        for fn in ("btm_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39)",
                   "btm_xi_round(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39)",
                   "btm_board(p_round integer DEFAULT NULL, p_comp integer DEFAULT 39)",
                   "btm_league_table(p_league bigint, p_round integer DEFAULT NULL, p_comp integer DEFAULT 39)"):
            self.assertIn(fn, sql)
        # the old one-argument functions go, so a call is never ambiguous
        for old in ("btm_round(integer)", "btm_xi_round(integer)", "btm_board(integer)", "btm_league_table(bigint, integer)"):
            self.assertIn(f"DROP FUNCTION IF EXISTS public.{old};", sql)
        # the emails' two-argument board stays, as the Premier League's
        self.assertIn("SELECT * FROM public.btm_board_rows(p_season, p_round, 39);", sql)

    def test_the_bonus_counts_leagues(self):
        sql = EFL.read_text()
        self.assertIn("LEAST(0.10, 0.01 * GREATEST(coalesce(p_teams, 0) - 1, 0))", sql)
        self.assertIn("LEAST(0.06, 0.02 * GREATEST(coalesce(p_leagues, 0) - 1, 0))", sql)

    def test_only_signed_in_players_reach_it(self):
        sql = EFL.read_text()
        self.assertNotIn("TO anon", sql)
        self.assertNotIn("TO PUBLIC", sql)
        self.assertEqual(re.findall(r"GRANT EXECUTE ON FUNCTION ([^;]*?) TO authenticated;", sql, re.S),
                         ["public.btm_round(integer, integer), public.btm_xi_round(integer, integer),\n"
                          "            public.btm_board(integer, integer), public.btm_league_table(bigint, integer, integer)"])

    def test_every_function_pins_its_search_path(self):
        sql = EFL.read_text()
        for body in re.split(r"CREATE OR REPLACE FUNCTION ", sql)[1:]:
            self.assertIn("SET search_path = ''", body.split("AS $$")[0], body[:60])


RUDE = ROOT / "db/migrations/20261221_btm_rude_names.sql"


class RudeNamesMigrationTest(unittest.TestCase):
    """No rude names (owner, 2026-12-21): both name functions refuse them, and the check is not public"""

    def test_it_is_in_the_schema_word_for_word(self):
        self.assertIn(RUDE.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_both_name_functions_ask_the_check(self):
        sql = RUDE.read_text()
        for name in ("btm_set_name", "btm_league_create"):
            body = sql.split(f"FUNCTION public.{name}(p_name text) RETURNS jsonb")[1].split("END; $$;")[0]
            self.assertIn("public.btm_name_rude(", body, name)
            self.assertIn("private, no-store", body, name)

    def test_the_check_is_reached_by_no_one_and_pins_its_search_path(self):
        sql = RUDE.read_text()
        self.assertIn("REVOKE ALL ON FUNCTION public.btm_name_rude(text) FROM authenticated;", sql)
        self.assertNotIn("TO anon", sql)
        for body in re.split(r"CREATE OR REPLACE FUNCTION ", sql)[1:]:
            self.assertIn("SET search_path = ''", body.split("AS $$")[0], body[:60])
