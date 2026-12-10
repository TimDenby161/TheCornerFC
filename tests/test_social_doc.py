"""The social doc (thecornerfc/publish/site_social.py): the private figures for the Instagram and
X posts, and the migration that keeps them behind a secret word."""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from thecornerfc.models.positions import GROUPS
from thecornerfc.publish import site_social
from thecornerfc.publish.site_matches import SITE_MATCH_FIELDS

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "db/migrations/20261210_social_docs.sql"
NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)


def player(pid, ability, *, plays=("ST",), age=25, league=39, team=50, future=(90.0,), pos_rank=None, ord_=None):
    return {"player_id": pid, "ord": pid if ord_ is None else ord_, "data": [pid, f"P&apos;{pid}"],
            "plays": list(plays), "pos_ranks": {GROUPS[p]: pos_rank if pos_rank is not None else ability for p in plays},
            "seasons": [ability, None], "future": list(future), "age": age, "league_id": league,
            "team_id": team, "nationality": "England"}


class MigrationTest(unittest.TestCase):
    def test_in_schema(self):
        self.assertIn(MIGRATION.read_text(), (ROOT / "db/schema.sql").read_text())

    def test_shut_and_keyed(self):
        sql = MIGRATION.read_text()
        self.assertIn("ALTER TABLE public.social_docs ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("EXECUTE format('REVOKE ALL ON public.social_docs FROM %I', r)", sql)
        self.assertIn("SET search_path = ''", sql)
        self.assertIn("extensions.digest(p_key, 'sha256')", sql)
        # the hash is set in the SQL editor, never in the repository
        code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
        self.assertNotRegex(code, r"(?i)insert\s+into\s+site\.settings")
        self.assertNotRegex(code, r"(?i)grant execute on function public\.social_doc\(text\) to %I")   # anon only


class PlayerListsTest(unittest.TestCase):
    def test_world_top_ten_by_ability_with_hidden_ranks_shown(self):
        rows = [player(i, 100 - i) for i in range(12)]
        doc = site_social.player_lists(rows, [2031], GROUPS, {50: "Arsenal"})
        top = doc["lists"][""]
        self.assertEqual([doc["players"][i][0] for i, _ in top], [f"P'{i}" for i in range(10)])
        self.assertEqual([v for _, v in top], list(range(100, 90, -1)))
        self.assertEqual(doc["players"][0], ["P'0", "Arsenal", 25, "England"])

    def test_short_lists_left_out(self):
        rows = [player(i, 100 - i, age=19 if i < 3 else 25) for i in range(12)]
        doc = site_social.player_lists(rows, [], GROUPS, {})
        self.assertNotIn("u21", doc["lists"])
        self.assertIn("ST", doc["lists"])
        self.assertIn("lg39", doc["lists"])
        self.assertNotIn("lg40", doc["lists"])

    def test_spec_order_and_sorts(self):
        rows = [player(i, 50 + i, age=20, future=(99.0 - i,), pos_rank=80 - i, plays=("ST", "RW")) for i in range(10)]
        doc = site_social.player_lists(rows, [2031], GROUPS, {})
        self.assertEqual([v for _, v in doc["lists"]["ST+u21+2031"]], list(range(99, 89, -1)))
        self.assertEqual([v for _, v in doc["lists"]["RW+u21"]], list(range(80, 70, -1)))
        self.assertEqual([v for _, v in doc["lists"][""]], list(range(59, 49, -1)))
        self.assertNotIn("GK", doc["lists"])
        self.assertNotIn("ST+2031+lg39", doc["lists"])     # projections are the world's only

    def test_ages(self):
        ages = [17, 18, 20, 21, 34, 35] * 4
        rows = [player(i, 90 - i, age=a) for i, a in enumerate(ages)]
        players, lists = (lambda d: (d["players"], d["lists"]))(site_social.player_lists(rows, [], GROUPS, {}))
        self.assertEqual({players[i][2] for i, _ in lists["u21"]}, {17, 18, 20})     # 21 is not under 21
        self.assertNotIn("u18", lists)                                               # four 17-year-olds
        self.assertNotIn("o35", lists)                                               # four 35-year-olds
        older = [player(100 + i, 50, age=35 + i % 3) for i in range(10)]
        self.assertIn("o35", site_social.player_lists(rows + older, [], GROUPS, {})["lists"])


class FantasyListsTest(unittest.TestCase):
    def payload(self):
        players, cells = [], []
        for i in range(12):
            players.append([i, f"F{i}", 1, "M", "F" if i % 2 else None, 55 + i, "a", 100, 1.0])
            cells.append([[0, 2, True, 10 - i * 0.5, 90, 0, 0, 0, []], [1, 3, False, 1.0, 90, 0, 0, 0, []],
                          [6, 3, False, 50.0, 90, 0, 0, 0, []]])
        return {"fields": ["player", "name", "team", "position", "fpl_position", "price", "fpl_status", "fpl_chance", "availability"],
                "cell_fields": ["gw", "opponent", "home", "xp", "minutes", "goals", "assists", "p_clean_sheet", "parts"],
                "teams": {"1": ["Arsenal", "ARS"]}, "gameweeks": [{"id": 16 + i} for i in range(7)],
                "players": players, "cells": cells}

    def test_lists_have_no_prices(self):
        out = site_social.fantasy_lists(self.payload())
        self.assertEqual(out["rounds"], [16, 17, 18, 19, 20])
        self.assertEqual(out["lists"]["next"][0], ["F0", "Arsenal", "MID", 10.0])
        self.assertEqual(out["lists"]["next5"][0], ["F0", "Arsenal", "MID", 11.0])   # the 7th round is past five
        self.assertNotIn("next+MID", out["lists"])        # six of twelve: not ten
        self.assertNotIn("price", repr(out))
        self.assertNotIn(55, [x for v in out["lists"].values() for e in v for x in e])

    def test_nothing_without_a_payload(self):
        self.assertIsNone(site_social.fantasy_lists(None))


class MatchPreviewsTest(unittest.TestCase):
    def row(self, fid, league, when, status="NS", intl=0):
        m = [None] * len(SITE_MATCH_FIELDS)
        at = {f: i for i, f in enumerate(SITE_MATCH_FIELDS)}
        m[at["id"]], m[at["kickoff"]], m[at["league"]], m[at["home"]], m[at["away"]] = fid, when.isoformat(), league, 1, 2
        m[at["status"]], m[at["intl"]], m[at["likely"]] = status, intl, "2-1"
        m[at["p_home"]], m[at["p_draw"]], m[at["p_away"]] = 0.5, 0.3, 0.2
        return m

    def test_upcoming_big_matches_with_xis(self):
        matches = [self.row(1, 39, NOW + timedelta(days=1)), self.row(2, 999, NOW + timedelta(days=1)),
                   self.row(3, 39, NOW + timedelta(days=20)), self.row(4, 2, NOW + timedelta(days=2), status="FT"),
                   self.row(5, 2, NOW + timedelta(days=2), intl=1)]
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            (1, 1, "B. Saka", "RW", 88.4), (1, 1, "D. Raya", "GK", 80), (1, 2, "X", "ST", None), (1, 7, "Y", "ST", 50)]
        out = site_social.match_previews(conn, matches, SITE_MATCH_FIELDS, {1: "Arsenal", 2: "Leeds"},
                                         {39: {"name": "Premier League"}}, NOW)
        self.assertEqual(list(out), ["1"])
        m = out["1"]
        self.assertEqual((m["home"], m["away"], m["likely"], m["competition"]), ("Arsenal", "Leeds", "2-1", "Premier League"))
        self.assertEqual(m["home_xi"], [["D. Raya", "GK", 80], ["B. Saka", "RW", 88]])
        self.assertEqual(m["away_xi"], [["X", "ST", None]])


class ExportSocialTest(unittest.TestCase):
    def test_stores_one_doc(self):
        conn = MagicMock()
        with patch.object(site_social, "store_social_doc") as store:
            site_social.export_social(conn, player_rows=[player(i, 90 - i) for i in range(10)], future_seasons=[],
                                      groups=GROUPS, teams={}, matches=[], match_fields=SITE_MATCH_FIELDS,
                                      competitions={}, fantasy=None, now=NOW)
        doc = store.call_args.args[1]
        self.assertEqual(set(doc), {"generated_at", "players", "lists", "matches", "fantasy"})
        self.assertIn("", doc["lists"])

    def test_a_failure_skips_it(self):
        conn = MagicMock()
        with patch.object(site_social, "store_social_doc", side_effect=RuntimeError("no table")):
            site_social.export_social(conn, player_rows=[], future_seasons=[], groups=GROUPS, teams={},
                                      matches=[], match_fields=SITE_MATCH_FIELDS, competitions={}, now=NOW)
        conn.rollback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
