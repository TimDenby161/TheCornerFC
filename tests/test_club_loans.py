from datetime import date
import unittest
from unittest.mock import Mock

from thecornerfc.publish.site_clubs import _club_loans


class ClubLoansTests(unittest.TestCase):
    def test_match_the_published_squad_and_never_copy_ratings(self):
        conn = Mock()
        conn.execute.return_value = [(p, 1, 2, date(2026, 8, 30)) for p in [5, 6, 7]]
        player = dict(team=2, name="Test player", position="ST", age=21, rating=91)
        loans = _club_loans(conn, {5: player, 6: dict(player, team=3)}, {1: "Parent", 2: "Host"})
        self.assertEqual(set(loans), {1, 2})
        self.assertEqual([r["player"] for r in loans[1]], [5])
        self.assertEqual(loans[1][0]["hostName"], "Host")
        self.assertEqual(loans[1][0]["name"], "Test player")
        self.assertEqual(loans[2], [dict(player=5, parent=1, host=2, parentName="Parent",
                                        hostName="Host", since="2026-08-30")])
        self.assertNotIn("rating", loans[1][0])

    def test_no_transfer_evidence_leaves_clubs_unchanged(self):
        conn = Mock()
        conn.execute.return_value = []
        self.assertEqual(_club_loans(conn, {}, {}), {})
