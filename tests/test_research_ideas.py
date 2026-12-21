import json
import tempfile
import unittest
from pathlib import Path

from thecornerfc.evidence import ideas, model_changes


def idea(**over):
    base = {"id": "I-001", "model": "player", "title": "T", "why": "W", "test": "How", "source": "S",
            "added": "2026-12-21", "status": "queued", "change": None}
    return {**base, **over}


class ResearchQueueTests(unittest.TestCase):
    def test_the_repository_s_queue_is_sound_and_names_only_changes_in_the_register(self):
        known = {c["id"] for c in model_changes.load()}
        self.assertIsInstance(ideas.load(known_changes=known), list)

    def test_a_good_idea_has_no_problems(self):
        self.assertEqual(ideas.problems(idea()), [])
        self.assertEqual(ideas.problems(idea(status="registered", change="MC-0093")), [])
        self.assertEqual(ideas.problems(idea(status="dropped", note="Needs data we don't have")), [])

    def test_each_rule_is_checked(self):
        self.assertIn("its id is I- and three digits", ideas.problems(idea(id="X-1")))
        self.assertTrue(any("its model is one of" in p for p in ideas.problems(idea(model="weather"))))
        self.assertIn("why is missing", ideas.problems(idea(why=" ")))
        self.assertIn("added is a date (YYYY-MM-DD)", ideas.problems(idea(added="yesterday")))
        self.assertIn("a registered idea names its change (MC- and four digits)", ideas.problems(idea(status="registered")))
        self.assertIn("only a registered idea names a change", ideas.problems(idea(change="MC-0001")))
        self.assertIn("a dropped idea says why in its note", ideas.problems(idea(status="dropped")))

    def test_load_names_every_problem_a_repeated_id_and_an_unknown_change(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ideas.json"
            path.write_text(json.dumps([idea(), idea(), idea(id="I-002", status="registered", change="MC-9999")]), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                ideas.load(path, known_changes={"MC-0001"})
        self.assertIn("its id is used twice", str(caught.exception))
        self.assertIn("MC-9999 is not in the register", str(caught.exception))

    def test_a_missing_queue_is_empty(self):
        self.assertEqual(ideas.load(Path(tempfile.gettempdir()) / "no-such-ideas.json"), [])

    def test_only_queued_ideas_are_listed_numbered_in_order(self):
        q = ideas.queued([idea(id="I-001"), idea(id="I-002", status="registered", change="MC-0001"), idea(id="I-003")])
        self.assertEqual([(x["id"], x["rank"]) for x in q], [("I-001", 1), ("I-003", 2)])

    def test_the_tracker_s_document_carries_the_queue_and_the_public_record_does_not(self):
        from thecornerfc.publish import site_record
        doc = model_changes.document([], environment=None, generated_at=None, ideas=ideas.queued([idea()]))
        self.assertEqual(doc["ideas"][0]["id"], "I-001")
        self.assertNotIn("ideas", site_record.public_model(doc, None))


if __name__ == "__main__":
    unittest.main()
