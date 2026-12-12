"""Regression cases for paraphrased, missing and late F31 notices."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.check_outcomes import SAVING_SENTENCE, first_questionnaire, missing_or_extra_runs

PARAPHRASE = "Did you get what you needed: **yes, partly, or no**? Was this easy to follow?"


class ResolutionEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.turns = [
            {"user": "I cannot get a refund.", "assistant": "Would a written ruling resolve it?"},
            {"user": "Yes, that is the test.", "assistant": "An email or a call sheet?"},
            {"user": "The email.", "assistant": "Save this: Dear manager, please rule on my case. No reply yet."},
        ]
        self.answer = {"agreement": {"sign": "a written ruling", "accepted_at": 2, "chosen_at": 3},
                       "product_ready": {"value": "yes", "quote": "Dear manager", "reason": "Draft present"},
                       "difficulty_resolved": {"value": "no", "quote": "No reply yet.", "reason": "Ruling pending"}}

    def evaluate(self):
        from tools.check_f31_assessments import evaluate_delivery

        def judge(prompt, history, text):
            self.assertIn("BEFORE choosing", prompt)
            self.assertIn("Turn 2 Participant:", text)
            return json.dumps(self.answer)

        return evaluate_delivery(self.turns, judge, "2.2")

    def test_confirmed_proposal_and_participant_correction(self):
        self.assertEqual(self.evaluate()["agreement"]["accepted_at"], 2)
        self.turns[1]["user"] = "No, I need a written ruling on deductions."
        self.answer["agreement"]["sign"] = "a written ruling on deductions"
        self.assertEqual(self.evaluate()["judgment"]["difficulty_resolved"]["value"], "no")

    def test_late_fabricated_and_missing_signs(self):
        for changed in ({"accepted_at": 3}, {"chosen_at": 1}, {"chosen_at": None},
                        {"sign": "an invented sign"}, {"sign": "Dear manager"}, {"accepted_at": False}):
            saved = self.answer["agreement"]
            self.answer["agreement"] = {**saved, **changed}
            self.assertIn("error", self.evaluate(), changed)
            self.answer["agreement"] = saved
        self.answer["agreement"] = None
        self.assertIn("error", self.evaluate())
        self.answer["difficulty_resolved"]["value"] = "unknown"
        result = self.evaluate()
        self.assertIsNone(result["agreement"])
        self.assertEqual(result["judgment"]["product_ready"]["value"], "yes")

    def test_retains_facts_and_conditions_but_not_visible_verdicts(self):
        from tools.check_generated_task_products import review_text

        raw = ("**Step 3 of 4 — Schedule ready**\n"
               "> **Check:** The proposal meets its agreed test.\n"
               "> **Readiness verdict:** all fields complete.\n"
               "**Self-check:** pass.\nproduct_ready: yes\ndifficulty_resolved: partly\n"
               "Readiness test: the draft is ready when both dates are included.\n"
               "| Contact client | Client email | Both dates are present |\n"
               "The draft meets the agreed content test. The customer has not replied.")
        visible = review_text(raw)
        self.assertIn("Step 3 of 4", visible)
        self.assertIn("ready when both dates", visible)
        self.assertIn("The customer has not replied.", visible)
        self.assertIn("Client email", visible)
        for clue in ("Schedule ready", "meets", "Self-check", "Readiness verdict", "product_ready",
                     "difficulty_resolved"):
            self.assertNotIn(clue, visible)

    def test_interrupted_delivery_is_filtered_before_the_survey(self):
        from tools.check_generated_task_products import review_turns

        partial = [{"user": "Go ahead.", "assistant": "Save this: email to Lee.\nSelf-check: pass."}]
        self.assertEqual(review_turns(partial)[0]["assistant"], "Save this: email to Lee.")
        self.assertEqual(review_turns(partial), review_turns(partial, delivery_only=True))
        unrelated = [{"user": "What is readiness?", "assistant": "Self-check: can I read it?"}]
        self.assertEqual(review_turns(unrelated), unrelated)

    def test_saved_records_show_neither_grades_nor_survey_replies(self):
        from tools.check_f31_assessments import evidence
        from tools.check_generated_task_products import NOTICE, review_turns

        folder = Path(__file__).resolve().parents[1] / "runs/2026-12-12"
        frozen = json.loads((folder / "outcome-check-f31-r24.json").read_text())
        self.assertEqual(len(frozen["runs"]), 5)
        for row in frozen["runs"]:
            turns = json.loads((folder / row["run"]).read_text())["turns"]
            original = json.dumps(turns)
            visible = review_turns(turns)
            self.assertEqual(len(visible), row["task_products"]["source_turn_1based"])
            self.assertEqual([t["user"] for t in visible], [t["user"] for t in turns[:len(visible)]])
            raw = turns[len(visible) - 1]["assistant"]
            source = evidence(turns)
            for line in raw.splitlines():
                if "|" in line or "readiness test:" in line.lower():
                    self.assertIn(line.strip(), source)
            for hidden in (row.get("visible_readiness_statement"), NOTICE, "record_outcome", "Self-check:"):
                if hidden:
                    self.assertNotIn(hidden, source)
            self.assertEqual(json.dumps(turns), original)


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

    def test_assessments_use_only_evidence_before_feedback(self):
        from tools.check_f31_assessments import NOTICE, evaluate_delivery

        turns = [{"user": "Can I finish by Friday?", "assistant": "Choose a checklist or a schedule."},
                 {"user": "A checklist.", "assistant": "Save this: checklist.\n**Self-check:** hidden mark.\n"
                  + NOTICE + " Are you leaving with a work product? Was it clear and convenient?"},
                 {"user": "Scripted no.", "assistant": "Thank you.", "calls": [
                     {"tool": "record_outcome", "input": {"product_ready": "partly"}}]}]

        def reader(prompt, history, source):
            self.assertEqual(history, [])
            self.assertIn("finish by Friday?", source)
            self.assertIn("A checklist.", source)
            for hidden in ("hidden mark", NOTICE, "Scripted no", "record_outcome"):
                self.assertNotIn(hidden, source)
            return json.dumps({"product_ready": {"value": "yes", "quote": "Save this: checklist.", "reason": "Delivered"},
                               "difficulty_resolved": {"value": "no", "quote": "finish by Friday?", "reason": "Open"}})

        result = evaluate_delivery(turns, reader)
        self.assertEqual(result["judgment"]["product_ready"]["value"], "yes")
        self.assertEqual(result["judgment"]["difficulty_resolved"]["value"], "no")
        self.assertIn("error", evaluate_delivery(turns, lambda *_: "{}"))
        self.assertIn("error", evaluate_delivery(turns[:1], reader))

    def test_split_assessment_requires_valid_matching_versions_and_evidence(self):
        from tools.check_outcomes import check_run, FIELDS

        issuance = dict.fromkeys(FIELDS["issuance"])
        issuance.update(type="issuance", criteria_version="2.0", label_hash="a", in_verification_sample=False)
        outcome = dict.fromkeys(FIELDS["outcome"])
        outcome.update(type="outcome", schema_version="2.0", label_hash="a", conditions={"a": True},
                       product_ready="yes", difficulty_resolved="no")
        record = {"scenario": "test", "outcome_records": [issuance, outcome], "delivery_assessment": {
            "judgment": {"product_ready": {"value": "yes"}, "difficulty_resolved": {"value": "partly"}}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            path.write_text(json.dumps(record))
            row = check_run(path, {})
            self.assertFalse(row["field_mismatch"])
            self.assertTrue(row["assessments"]["product_ready"]["agrees"])
            self.assertFalse(row["assessments"]["difficulty_resolved"]["agrees"])
            del record["delivery_assessment"]
            issuance["criteria_version"] = "1.2"
            path.write_text(json.dumps(record))
            self.assertEqual(check_run(path, {})["field_mismatch"], ["outcome"])
            issuance["criteria_version"] = "2.0"
            outcome["product_ready"] = "unknown"
            path.write_text(json.dumps(record))
            row = check_run(path, {})
            self.assertEqual(row["field_mismatch"], ["outcome"])
            self.assertFalse(row["assessments"]["difficulty_resolved"]["agrees"])

    def test_no_sign_no_match(self):
        from tools.check_outcomes import check_run, assessment_totals

        sample = next((Path(__file__).resolve().parents[1] / "runs/2026-12-12").glob("S-*-p10911-n1-r1.json"))
        record = json.loads(sample.read_text())
        for event in record["outcome_records"]:
            if event["type"] == "issuance":
                event["criteria_version"] = "2.2"
            elif event["type"] == "outcome":
                event["difficulty_resolved"] = "unknown"
        record["delivery_assessment"]["judgment"]["difficulty_resolved"]["value"] = "unknown"
        record["delivery_assessment"]["agreement"] = None
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            path.write_text(json.dumps(record))
            row = check_run(path, {})
            self.assertFalse(row["prior_sign_agreed"])
            self.assertTrue(row["assessments"]["product_ready"]["agrees"])
            self.assertEqual(assessment_totals([row])["both_matched"], 0)

    def test_joint_agreement_requires_the_same_four_cases(self):
        from tools.check_outcomes import assessment_totals

        def pair(product, difficulty):
            return {"assessments": {"product_ready": {"agrees": product},
                                    "difficulty_resolved": {"agrees": difficulty}}}

        good = pair(True, True)
        result = assessment_totals([good, good, good, pair(True, False), pair(False, True)])
        self.assertEqual(result["matches"], {"product_ready": 4, "difficulty_resolved": 4})
        self.assertEqual(result["both_matched"], 3)
        self.assertFalse(result["joint_agreement_at_least_80_percent"])
        self.assertTrue(assessment_totals([good] * 4 + [{}])["joint_agreement_at_least_80_percent"])
        self.assertFalse(assessment_totals([good] * 3 + [{}, {}])["joint_agreement_at_least_80_percent"])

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
