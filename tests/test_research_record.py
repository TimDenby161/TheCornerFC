import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("research_record", ROOT / "experiments" / "research_record.py")
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


def summary(**over):
    s = {"metric": "mae", "evaluation": "backtest", "unseen": "yes", "label": "Next-match rating error, 2024-07 on",
         "delta": -0.05, "n": 1200, "baseline": 2.5, "after": 2.45, "interval": [-0.08, -0.02], "passes": True}
    return {**s, **over}


class SummaryTests(unittest.TestCase):
    def test_a_sound_summary_passes(self):
        self.assertEqual(rr.check_summary(summary()), [])

    def test_a_pass_needs_a_proven_gain_on_matches_it_was_not_built_on(self):
        self.assertTrue(rr.check_summary(summary(interval=[-0.08, 0.01])))
        self.assertTrue(rr.check_summary(summary(evaluation="development")))
        # higher is better for accuracy
        self.assertEqual(rr.check_summary(summary(metric="accuracy", delta=0.01, baseline=0.5, after=0.51, interval=[0.002, 0.02])), [])
        self.assertTrue(rr.check_summary(summary(metric="accuracy", delta=-0.01, baseline=0.5, after=0.49, interval=[-0.02, -0.002])))

    def test_figures_must_agree_with_each_other(self):
        self.assertIn("summary.delta is after minus baseline", rr.check_summary(summary(after=2.4)))
        self.assertIn("summary.delta lies inside its interval", rr.check_summary(summary(interval=[-0.04, -0.02], passes=False)))
        self.assertIn("summary.n is a whole number above zero", rr.check_summary(summary(n=0)))
        self.assertIn("summary.n is missing", rr.check_summary({k: v for k, v in summary().items() if k != "n"}))


class EventTests(unittest.TestCase):
    def change(self, events=()):
        return {"id": "MC-0093", "registration": {}, "events": list(events)}

    def test_a_pass_records_only_its_result(self):
        ev = rr.events_for(self.change(), summary(), "experiments/x/results.json", "2026-12-28")
        self.assertEqual([e["type"] for e in ev], ["result"])
        self.assertEqual(ev[0]["delta"], -0.05)
        self.assertIn("Passes its registered pass rule: 2.00% better on 1,200 rows", ev[0]["meaningful"])

    def test_a_failure_is_rejected_with_its_reason(self):
        ev = rr.events_for(self.change(), summary(delta=0.01, after=2.51, interval=[-0.01, 0.03], passes=False), "s", "2026-12-28")
        self.assertEqual([e["type"] for e in ev], ["result", "decision"])
        self.assertEqual(ev[1]["status"], "Rejected")
        self.assertIn("interval across zero", ev[1]["reason"])

    def test_the_same_result_is_never_recorded_twice(self):
        with self.assertRaises(rr.Refused):
            rr.events_for(self.change([{"type": "result", "source": "s"}]), summary(), "s", "2026-12-28")


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=ROOT / "experiments")
        self.run = Path(self.dir.name) / "run.py"
        self.run.write_text("print('evaluate')\n", encoding="utf-8")
        self.sha = hashlib.sha256(self.run.read_bytes()).hexdigest()

    def tearDown(self):
        self.dir.cleanup()

    @staticmethod
    def git(pushed=True, edited=False, committed_at="2026-12-28T03:10:00+00:00"):
        def run(*args):
            if args[0] == "diff":
                return (1 if edited else 0), ""
            if args[0] == "merge-base":
                return (0 if pushed else 1), ""
            if args[0] == "log" and args[1] == "-1":
                return 0, f"abc123 {committed_at}"
            if args[0] == "log":
                return 0, "abc123"
            return 0, ""
        return run

    def results(self, **over):
        return {"code_sha256": self.sha, "input_sha256": "a" * 64, "generated_at": "2026-12-28T03:40:00+00:00", **over}

    def test_a_result_from_the_committed_and_pushed_evaluator_is_sound(self):
        self.assertEqual(rr.provenance("MC-0093", self.run, self.results(), git=self.git()), [])

    def test_an_unpushed_or_edited_evaluator_is_refused(self):
        self.assertTrue(any("not pushed" in p for p in rr.provenance("MC-0093", self.run, self.results(), git=self.git(pushed=False))))
        self.assertTrue(any("edited" in p for p in rr.provenance("MC-0093", self.run, self.results(), git=self.git(edited=True))))

    def test_results_not_from_this_code_or_this_data_or_from_before_the_commit_are_refused(self):
        found = rr.provenance("MC-0093", self.run, self.results(code_sha256="0" * 64, input_sha256=None,
                                                                generated_at="2026-12-28T03:00:00+00:00"), git=self.git())
        self.assertTrue(any("code_sha256" in p for p in found))
        self.assertTrue(any("input_sha256" in p for p in found))
        self.assertTrue(any("before the evaluator was committed" in p for p in found))


if __name__ == "__main__":
    unittest.main()
