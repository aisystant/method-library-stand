"""Regression cases for counting repeated reads without losing outcomes or sample events."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.outcome_summary import group_rows, load, render


def issued(label, text="a" * 64, day="2026-12-11"):
    return dict(type="issuance", label_hash=label, method_id="M", text_variant="card", release_id="r",
                rules_version="0.10", text_sha256=text, questionnaire_version="1.0", criteria_version="1.2",
                issue_day=day, in_verification_sample=True)


class RepeatedReadTest(unittest.TestCase):
    def test_run_boundaries_repeated_files_and_later_outcome(self):
        outcome = dict(type="outcome", label_hash="b", work_product="yes", conditions={"e": True},
                       clear_and_convenient="yes", hindered=["nothing"], schema_version="1.0", assistant_messages=2)
        with tempfile.TemporaryDirectory() as tmp:
            first, second, raw = [Path(tmp) / s for s in ("first.json", "second.json", "raw.jsonl")]
            first.write_text(json.dumps({"outcome_records": [issued("a"), issued("b"), outcome]}))
            second.write_text(json.dumps({"outcome_records": [issued("c"), issued("d"), issued("e", "a"*63+"b")]}))
            raw.write_text(json.dumps(issued("b")) + "\n" + json.dumps(issued("f")))
            records, sessions = load([raw, first, second, first])
            rows, _ = group_rows(records, 0, sessions)
            group, other_text = rows
            self.assertEqual((group["issuances"], group["first"], group["repeated"], group["unscoped"]), (5, 2, 2, 1))
            self.assertEqual(group["without_outcome"], "1 of 2 (50%)")
            self.assertEqual(group["unscoped_missing"], "1 of 1 (100%)")
            self.assertEqual(group["answers"], "yes 1")
            self.assertIn("sampled 5", group["page"])
            self.assertEqual(other_text["without_outcome"], "1 of 1 (100%)")
            self.assertTrue(all(row["hidden"] for row in group_rows(records, 5, sessions)[0]))

    def test_assessments_reported_separately_and_hidden_for_small_groups(self):
        records = [dict(issued("a"), criteria_version="2.0"),
                   dict(type="outcome", label_hash="a", work_product="no", conditions={"e": False},
                        clear_and_convenient="yes", hindered=["nothing"], schema_version="2.0",
                        assistant_messages=2, product_ready="yes", difficulty_resolved="unknown")]
        rows, issuances = group_rows(records, 1)
        text = render(rows, issuances, 1, "test", None)
        self.assertIn("Agreed work product ready (AI): yes 1", text)
        self.assertIn("Original difficulty resolved (AI): unknown 1", text)
        self.assertIn("person's answer): no 1", text)
        hidden, _ = group_rows(records, 5)
        self.assertNotIn("difficulty_resolved", hidden[0])
        self.assertNotIn("product_ready", hidden[0])

    def test_cross_week_repeat_and_unscoped_reads(self):
        records = [issued("a", day="2026-12-13"), issued("b", day="2026-12-14")]
        rows, _ = group_rows(records, 0, {"a": "same run", "b": "same run"})
        self.assertEqual([(r["first"], r["repeated"]) for r in rows], [(1, 0), (0, 1)])
        self.assertEqual(rows[1]["without_outcome"], "-")
        flat, _ = group_rows(records, 0)
        self.assertEqual([(r["unscoped"], r["first"]) for r in flat], [(1, 0), (1, 0)])
