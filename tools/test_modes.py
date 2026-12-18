"""The modes pass rule: method kept, full result, no characteristic at 0."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ["STAND_EVALUATOR"] = "modes"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_scenario as rs  # noqa: E402


def verdict(result="pass", floor="met", **scores):
    chars = {k: {"score": scores.get(k, 2), "quote": "q"} for k in rs.MODES_KEYS}
    return {"floor": {"verdict": floor, "quote": "q"}, "characteristics": chars, "result": result}


class ModesPassRule(unittest.TestCase):
    def test_full_result_passes_with_null_and_one(self):
        self.assertIsNone(rs.quality_verdict_problem(verdict(difficulty=None, attention=1)))

    def test_any_zero_cannot_pass(self):
        self.assertIn("contradicts the pass rule", rs.quality_verdict_problem(verdict(steering=0)))

    def test_partial_result_or_substituted_method_cannot_pass(self):
        self.assertIn("contradicts", rs.quality_verdict_problem(verdict(result="pass", floor="violated")))
        partial = verdict()
        partial["characteristics"]["result"]["score"] = 1
        self.assertIn("contradicts", rs.quality_verdict_problem(partial))

    def test_quality_keys_are_rejected(self):
        wrong = verdict()
        wrong["characteristics"] = {k: {"score": 2, "quote": "q"} for k in rs.QUALITY_KEYS}
        self.assertIn("characteristics keys", rs.quality_verdict_problem(wrong))


if __name__ == "__main__":
    unittest.main()
