"""Regression cases for suppression, repeated reads and outcome assessments."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.outcome_summary import group_rows, load, render, session_counts


def issued(label, text="a" * 64, day="2026-12-11"):
    return dict(type="issuance", label_hash=label, method_id="M", text_variant="card", release_id="r",
                rules_version="0.10", text_sha256=text, questionnaire_version="1.0", criteria_version="1.2",
                issue_day=day, in_verification_sample=True)


def outcome(label):
    return dict(type="outcome", label_hash=label, work_product="yes", conditions={"e": True},
                clear_and_convenient="yes", hindered=["nothing"], schema_version="1.0", assistant_messages=2)


def group(prefix, size, **fields):
    records = []
    for i in range(size):
        label = f"{prefix}-{i}"
        records.extend([dict(issued(label), **fields), outcome(label)])
    return records


class SuppressionTest(unittest.TestCase):
    def test_hidden_groups_cannot_change_report_or_split(self):
        visible = group("visible-label", 5, release_id="b" * 40, text_sha256="c" * 64)
        hidden = group("small", 4, method_id="HiddenMethod")
        hidden += group("other", 4, text_variant="original")
        hidden += group("older", 4, release_id="a" * 40, text_sha256="0" * 64)
        hidden += [dict(issued(f"extra-{i}"), method_id="HiddenMethod") for i in range(6)]
        hidden.append(outcome("orphan"))
        hidden += hidden[:2]  # Duplicate records do not add another outcome.
        self.assertEqual(group_rows(hidden), [])
        self.assertEqual(render(group_rows(hidden), "test"), render(group_rows([]), "test"))
        rows = group_rows(hidden + visible)
        self.assertEqual(rows, group_rows(visible))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcomes"], 5)
        report = render(rows, "test", 0.5)
        self.assertEqual(report, render(group_rows(visible), "test", 0.5))
        self.assertIn("card 5", report)
        self.assertNotIn("MISMATCH", report)
        for private in ("HiddenMethod", "visible-label", "b" * 12, "c" * 12):
            self.assertNotIn(private, json.dumps(rows) + report)

    def test_outcomes_count_only_for_the_bound_schema(self):
        records = group("first", 5)
        records[-1]["schema_version"] = "2.0"
        self.assertEqual(group_rows(records), [])

    def test_visible_variants_and_distinct_editions(self):
        records = group("card", 5) + group("other", 5, text_variant="original", text_sha256="b" * 64)
        records += group("next", 5, release_id="s")
        rows = group_rows(records)
        self.assertEqual([r["edition"] for r in rows], [1, 2, 3])
        self.assertIn("card 10, original 5", render(rows, "test", 0.5))
        self.assertIn("MISMATCH", render(rows, "test", 0))
        self.assertEqual(group_rows(records, 6), [])

    def test_cli_export_and_minimum(self):
        script = Path(__file__).with_name("outcome_summary.py")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.jsonl"
            visible = group("first", 5)
            data = group("small", 4, method_id="HiddenMethod") + visible
            path.write_text("".join(json.dumps(r) + "\n" for r in data))
            cmd = [sys.executable, str(script), str(path), "--title", "test"]
            report = subprocess.check_output(cmd, text=True)
            self.assertEqual(report, render(group_rows(visible), "test"))
            rejected = subprocess.run(cmd + ["--min-group", "1"], capture_output=True, text=True)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, "")
            self.assertIn("must be at least 5", rejected.stderr)
        with self.assertRaises(ValueError):
            group_rows(data, 1)


class RepeatedReadTest(unittest.TestCase):
    def test_run_boundaries_repeated_files_and_later_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second, raw = [Path(tmp) / s for s in ("first.json", "second.json", "raw.jsonl")]
            first.write_text(json.dumps({"outcome_records": [issued("a"), issued("b"), outcome("b")]}))
            second.write_text(json.dumps({"outcome_records": [issued("c"), issued("d"), issued("e", "b" * 64)]}))
            raw.write_text(json.dumps(issued("b")) + "\n" + json.dumps(issued("f")))
            records, sessions = load([raw, first, second, first])
        self.assertEqual(group_rows(records, sessions=sessions), [])
        records += group("extra", 4) + group("other", 5, text_sha256="b" * 64)
        main, other = group_rows(records, sessions=sessions)
        self.assertEqual((main["issuances"], main["first"], main["repeated"], main["unscoped"]), (9, 2, 2, 5))
        self.assertEqual(main["without_outcome"], "1 of 2 (50%)")
        self.assertEqual(main["unscoped_missing"], "1 of 5 (20%)")
        self.assertEqual(main["answers"], "yes 5")
        self.assertIn("sampled 9", main["page"])
        self.assertEqual(other["without_outcome"], "1 of 1 (100%)")
        self.assertIn("Repeat issuances of the same text in the same conversation: 2", render([main], "test"))

    def test_assessments_reported_separately_and_hidden_for_small_groups(self):
        records = group("ratings", 5, criteria_version="2.2")
        for record in records[1::2]:
            record.update(schema_version="2.0", work_product="no", conditions={"e": False},
                          product_ready="yes", difficulty_resolved="unknown")
        text = render(group_rows(records), "test")
        self.assertIn("Agreed work product ready (AI): yes 5", text)
        self.assertIn("Original difficulty resolved (AI): unknown 5", text)
        self.assertIn("person's answer): no 5", text)
        self.assertEqual(group_rows(records[:-1]), [])

    def test_cross_week_repeat_and_unscoped_reads(self):
        reads = {"a": issued("a", day="2026-12-13"), "b": issued("b", day="2026-12-14")}
        counts = session_counts(reads, {"b": outcome("b")}, {"a": "same run", "b": "same run"})
        first, second = counts.values()
        self.assertEqual((first["first"], first["missing"], second["repeated"]), (1, 0, 1))
        flat = session_counts(reads, {}, {})
        self.assertEqual([(c["unscoped"], c["first"]) for c in flat.values()], [(1, 0), (1, 0)])
