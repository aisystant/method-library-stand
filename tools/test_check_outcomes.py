"""Regression cases for paraphrased, missing and late F31 notices."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.check_outcomes import SAVING_SENTENCE, first_questionnaire, missing_or_extra_runs

PARAPHRASE = "Did you get what you needed: **yes, partly, or no**? Was this easy to follow?"


class ClosingQuestionsTest(unittest.TestCase):
    def message(self, texts):
        return first_questionnaire([{"assistant": text, "calls": []} for text in texts])

    def test_notice_with_paraphrase(self):
        message = self.message([SAVING_SENTENCE + ". " + PARAPHRASE])
        self.assertIn(SAVING_SENTENCE, message)

    def test_notice_during_clarification_does_not_cover_first_question(self):
        message = self.message([PARAPHRASE, SAVING_SENTENCE + ". " + PARAPHRASE])
        self.assertIsNotNone(message)
        self.assertNotIn(SAVING_SENTENCE, message)

    def test_separate_notice_is_not_counted(self):
        self.assertNotIn(SAVING_SENTENCE, self.message([SAVING_SENTENCE, PARAPHRASE]))

    def test_receipt_is_not_a_questionnaire(self):
        self.assertIsNone(first_questionnaire([
            {"assistant": "Today's plan is ready.", "calls": []},
            {"assistant": SAVING_SENTENCE + ". " + PARAPHRASE,
             "calls": [{"tool": "mcp__lib__record_outcome"}]},
        ]))

    def test_completed_run_without_questionnaire_stays_in_denominator(self):
        checker = Path(__file__).with_name("check_outcomes.py")
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "run.json"
            report = Path(folder) / "report.json"
            run.write_text(json.dumps({"scenario": "test", "tester_end": "reason=no_question",
                                       "turns": [{"assistant": "Goodbye."}]}))
            result = subprocess.run([sys.executable, checker, run, "--json", report], capture_output=True)
            self.assertEqual(result.returncode, 1)
            totals = json.loads(report.read_text())["totals"]
            self.assertEqual(totals["saving_sentence_with_questions"], "0 of 1")
            self.assertEqual(totals["ended_without_recognized_questions"], 1)

    def test_repeated_record_cannot_replace_missing_control(self):
        with tempfile.TemporaryDirectory() as folder:
            plan = Path(folder) / "trial.plan"
            plan.write_text("A 9001 r.json M card positive 2\nA 9001 r.json M card negative 2\n")
            positive = Path("positive-f31-r-card-p9001-n1-r1.json")
            negative = Path("negative-f31-r-card-p9001-n2-r1.json")
            self.assertEqual(missing_or_extra_runs(plan, [positive, negative]), ([], []))
            self.assertEqual(missing_or_extra_runs(plan, [positive, positive]), ([negative.name], [positive.name]))

    def test_transfer_keeps_a_quit_in_the_denominator(self):
        checker = Path(__file__).with_name("check_outcomes.py")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            plan = root / "plan"
            plan.write_text("A 9001 r.json M card quit 2\n")
            run = root / "quit-f31-r-card-p9001-n1-r1.json"
            run.write_text(json.dumps({"scenario": "quit", "tester_end": "reason=quit", "turns": []}))
            report = root / "check.json"
            result = subprocess.run([sys.executable, checker, run, "--plan", plan, "--transfer-control",
                                     "--json", report], capture_output=True)
            self.assertEqual(result.returncode, 1)
            totals = json.loads(report.read_text())["totals"]
            self.assertEqual(totals["agreement"], "0 of 1")
            self.assertEqual(totals["compared"], 0)
            self.assertEqual(totals["missing_transfer_controls"], ["ambiguous", "no"])
