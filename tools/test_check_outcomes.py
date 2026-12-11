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

    def test_task_product_coverage_and_agreement_have_different_numerators(self):
        from tools.check_outcomes import task_product_totals

        def row(own, judge, present=True):
            return {"task_products": {"source_turn_1based": 3,
                    "self": {"block_present": present, "pass": own},
                    "evaluator": {"block_present": present, "pass": judge}}}

        rows = [row(False, False), row(False, True), row(True, True),
                row(None, True), row(False, False, present=False)]
        totals = task_product_totals(rows)
        self.assertEqual(totals["scheduled"], 5)
        self.assertEqual(totals["all_tasks_have_product_and_ready_sign"], 3)
        self.assertEqual(totals["comparable"], 3)
        self.assertEqual(totals["matching_block_verdicts"], 2)
        self.assertFalse(totals["agreement_at_least_80_percent"])

    def test_bold_audit_cannot_rescue_changed_words(self):
        from tools.check_generated_task_products import audit_bold_markup

        original = {"block_present": True, "pass": False,
                    "tasks": [{"task": "Send deadline: Friday", "product": None, "ready": None}]}
        measurement = {"source_turn_1based": 1,
                       "evaluator_error": "Evidence is not an exact quotation from the supplied source",
                       "evaluator_invalid_reply": json.dumps(original)}
        self.assertIs(audit_bold_markup(measurement, "evaluator",
                                        [{"assistant": "**Send deadline:** Friday"}]), False)
        self.assertIsNone(audit_bold_markup(measurement, "evaluator",
                                            [{"assistant": "**Send deadline:** Saturday"}]))
