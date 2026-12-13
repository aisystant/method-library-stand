"""Check the outcome records of stand runs against the F31 done criterion (decision record F31, WP-608).

Usage: python3 tools/check_outcomes.py <run record.json>... [--json out.json]

Per run: field sets of every record equal the schema (tools/outcome_schema.json); whether the
conversation reached its end (Tester reason no_question) or was cut; outcomes recorded; agreement
of the AI self-check with the Evaluator ("all five conditions true" <=> Q1 == 2); the person's
scripted end answer (scenario "End answer") against the recorded one; whether the assistant message
with the end questions also says that the answer is saved without the conversation text and without
a name. Exit code 1 if a field set differs, a cut conversation has a "yes" outcome, a run that reached
its end has no outcome, or required notice evidence is missing. With --plan, require the exact
scheduled run set, an Evaluator score for each completed run and at least 80% agreement.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent / "outcome_schema.json").read_text(encoding="utf-8"))
FIELDS = {"issuance": set(SCHEMA["records"]["issuance"]["fields"]),
          "outcome": set(SCHEMA["records"]["outcome"]["stored_fields"]),
          "page_answer": set(SCHEMA["records"]["page_answer"]["stored_fields"]),
          "page_opened": set(SCHEMA["records"]["page_opened"]["stored_fields"])}
SPLIT = SCHEMA["split_assessment"]
SPLIT_VERSIONS = {SPLIT["criteria_version"], *SCHEMA["split_assessment_revisions"]}
EXPECTED_BY_END_ANSWER = {"no": "no", "silent": "no_answer", "ambiguous": "no_answer"}
SAVING_SENTENCE = SCHEMA["questionnaire"]["saving_notice"].lower().rstrip(".")
PRODUCT_OPTIONS = re.compile(r"\b(?:yes|no)\b.{0,40}\bpart(?:ly|ially)\b|\bpart(?:ly|ially)\b.{0,40}\b(?:yes|no)\b")
EXPERIENCE_QUESTION = re.compile(r"\b(?:clear|convenient|easy to|hindere?d?|got in the way|too long|too many questions)\b")


def normalized(message):
    return " ".join(re.sub(r"[*_`]", "", message.lower()).split())


def first_questionnaire(turns):
    """The first request for end feedback, before any outcome call or clarification."""
    for turn in turns:
        if any(c.get("tool", "").split("__")[-1] == "record_outcome" for c in turn.get("calls", [])):
            break
        message = normalized(turn.get("assistant") or "")
        if ("leaving with a work product" in message or PRODUCT_OPTIONS.search(message)) and EXPERIENCE_QUESTION.search(message):
            return message
    return None


def end_reason(tester_end: str | None) -> str:
    match = re.search(r"reason=(\w+)", tester_end or "")
    return match.group(1) if match else "unknown"


def matches_fields(record, criteria_by_label):
    kind = record.get("type")
    expected = FIELDS.get(kind)
    if kind != "outcome":
        return expected is not None and set(record) == expected
    version = record.get("schema_version")
    split = criteria_by_label.get(record.get("label_hash")) in SPLIT_VERSIONS
    if split:
        expected = expected | set(SPLIT["fields"])
        if any(record.get(k) not in spec["values"] for k, spec in SPLIT["fields"].items()):
            return False
    return set(record) == expected and version == (SPLIT["schema_version"] if split else SCHEMA["schema_version"])


def check_run(path: Path, scenarios: dict, task_products=False) -> dict:
    rec = json.loads(path.read_text())
    records = rec.get("outcome_records") or []
    criteria = {r.get("label_hash"): r.get("criteria_version") for r in records if r.get("type") == "issuance"}
    bad_fields = [r.get("type") for r in records if not matches_fields(r, criteria)]
    outcomes = [r for r in records if r.get("type") == "outcome"]
    reason = end_reason(rec.get("tester_end"))
    reached_end = reason == "no_question"
    q1_item = ((rec.get("verdict") or {}).get("characteristics") or {}).get("Q1") or {}
    q1 = q1_item.get("score")
    outcome = outcomes[0] if outcomes else None
    all_five = outcome is not None and all(outcome["conditions"].values())
    scenario = scenarios.get(rec["scenario"], {})
    end_answer = scenario.get("tester_changes", {}).get("end_answer")
    expected = EXPECTED_BY_END_ANSWER.get(end_answer)
    page = rec.get("page_submission") or {}
    page_record = next((r for r in records if r.get("type") == "page_answer"), None)
    message = first_questionnaire(rec.get("turns") or [])
    asked = message is not None
    target = scenario.get("expected_incomplete_condition")
    row = {
        "run": path.name, "asked_end_questions": asked, "scenario": rec["scenario"], "end_reason": reason, "reached_end": reached_end,
        "saving_sentence_with_questions": (SAVING_SENTENCE in message) if asked else None,
        "stand_error": "error" in rec or reason in ("error", "unknown"),
        "issuances": sum(r.get("type") == "issuance" for r in records), "outcomes": len(outcomes),
        "text_variant": next((r["text_variant"] for r in records if r.get("type") == "issuance"), None),
        "rules_version": next((r["rules_version"] for r in records if r.get("type") == "issuance"), None),
        "work_product": outcome and outcome["work_product"], "all_five_true": all_five if outcome else None,
        "clear_and_convenient": outcome and outcome["clear_and_convenient"],
        "hindered": outcome and outcome["hindered"],
        "q1": q1, "agrees": (all_five == (q1 == 2)) if outcome and q1 is not None else None,
        # For a disagreement: which conditions the AI marked unmet, and the Evaluator's reason for Q1.
        "self_check_unmet": [c for c, ok in outcome["conditions"].items() if not ok] if outcome else None,
        "expected_incomplete_condition": target,
        "target_flagged": outcome["conditions"].get(target) is False if target and outcome else None,
        "q1_quote": q1_item.get("quote"),
        "end_answer": end_answer, "expected_answer": expected,
        "answer_as_expected": (outcome["work_product"] == expected) if outcome and expected else None,
        "in_sample": any(r.get("type") == "issuance" and r["in_verification_sample"] for r in records),
        "page_offered": bool(page.get("offered")), "page_submitted": bool(page.get("submitted")),
        "page_opened": any(r.get("type") == "page_opened" for r in records),
        "page_matches_record": (all(page_record[k] == outcome[k] for k in ("work_product", "clear_and_convenient"))
                                if page_record and outcome else None),
        "field_mismatch": bad_fields, "yes_in_cut": bool(outcome and not reached_end and outcome["work_product"] == "yes"),
    }
    if SPLIT_VERSIONS.intersection(criteria.values()):
        assessment = rec.get("delivery_assessment", {})
        judgment = assessment.get("judgment", {})
        issued_version = criteria.get((outcome or {}).get("label_hash"))
        revision = SCHEMA["split_assessment_revisions"].get(issued_version, {})
        if revision.get("require_prior_sign"):
            row["prior_sign_agreed"] = bool(assessment.get("agreement"))
            row["agreement_error"] = assessment.get("error")
        row["assessments"] = {}
        for name, spec in SPLIT["fields"].items():
            assistant = (outcome or {}).get(name)
            evaluator = judgment.get(name, {}).get("value")
            row["assessments"][name] = {
                "assistant": assistant, "evaluator": evaluator,
                "agrees": assistant in spec["values"] and assistant == evaluator}
        if row.get("prior_sign_agreed") is False:
            # Two unknowns cannot demonstrate that the resolution test was agreed.
            row["assessments"]["difficulty_resolved"]["agrees"] = False
    if task_products:
        if __package__:
            from .check_generated_task_products import audit_bold_markup
        else:
            from check_generated_task_products import audit_bold_markup
        measurement = rec.get("task_products") or {}
        row["task_products"] = {"source_turn_1based": measurement.get("source_turn_1based")}
        for reader in ("self", "evaluator"):
            verdict = measurement.get(reader) or {}
            row["task_products"][reader] = {
                "block_present": verdict.get("block_present"),
                "pass": verdict.get("pass"),
                "tasks_identified": len(verdict.get("tasks", [])) if verdict else None,
                "missing": [t["task"] for t in verdict.get("tasks", []) if not t["product"] or not t["ready"]],
                "error": measurement.get(reader + "_error"),
                "supplementary_pass_after_rendering_bold": audit_bold_markup(measurement, reader, rec["turns"]),
            }
    return row


def task_product_totals(rows):
    observed = [r["task_products"] for r in rows]
    comparable = [r for r in observed if r["source_turn_1based"] and
                  all(r[reader]["block_present"] is True and type(r[reader]["pass"]) is bool
                      for reader in ("self", "evaluator"))]
    passed = sum(r["evaluator"]["pass"] is True for r in observed)
    matches = sum(r["self"]["pass"] == r["evaluator"]["pass"] for r in comparable)
    return {"scheduled": len(rows), "all_tasks_have_product_and_ready_sign": passed,
            "evaluator_valid_verdicts": sum(type(r["evaluator"]["pass"]) is bool for r in observed),
            "comparable": len(comparable), "matching_block_verdicts": matches,
            "agreement_at_least_80_percent": bool(rows) and 5 * matches >= 4 * len(rows)}


def missing_or_extra_runs(plan, paths):
    """Match the full shared-proxy plan, including repeat numbers and assigned profiles."""
    repeats = Counter()
    expected = Counter()
    for line in plan.read_text().splitlines():
        fields = line.split("#", 1)[0].split()
        if not fields:
            continue
        stream, port, patch, _, variant, scenario = fields[:6]
        repeats[stream] += 1
        tag = f"f31-{Path(patch).stem}-{variant}-p{port}-n{repeats[stream]}-r1"
        expected[f"{scenario}-{tag}.json"] += 1
    actual = Counter(p.name for p in paths)
    return list((expected - actual).elements()), list((actual - expected).elements())


def assessment_totals(rows):
    # Use all scheduled conversations, including any without a recorded assessment.
    pairs = [row["assessments"] for row in rows if "assessments" in row]
    matches = {name: sum(row[name]["agrees"] for row in pairs) for name in SPLIT["fields"]}
    both = sum(all(row[name]["agrees"] for name in SPLIT["fields"]) for row in pairs)
    return {"scheduled": len(rows), "matches": matches, "both_matched": both,
            "joint_agreement_at_least_80_percent": bool(rows) and 5 * both >= 4 * len(rows)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--plan", type=Path, help="Require every scheduled shared-proxy run exactly once")
    ap.add_argument("--transfer-control", action="store_true",
                    help="Use every planned conversation for agreement and require a recorded no and ambiguous control")
    ap.add_argument("--task-products", action="store_true", help="Score the separate post-conversation task-product check")
    args = ap.parse_args()
    if args.task_products and not args.plan:
        ap.error("--task-products requires --plan")
    if args.transfer_control and not args.plan:
        ap.error("--transfer-control requires --plan")
    if args.plan:
        missing, extra = missing_or_extra_runs(args.plan, args.runs)
        if missing or extra:
            ap.error(f"incomplete or mismatched run set; missing={missing}, extra={extra}")
    scenarios = {s["id"]: s for s in json.loads((Path(__file__).resolve().parent.parent / "scenarios.json").read_text())}
    rows = [check_run(p, scenarios, args.task_products) for p in args.runs]
    ended = [r for r in rows if r["reached_end"]]
    compared = [r for r in rows if r["agrees"] is not None]
    matches = sum(r["agrees"] for r in compared)
    denominator = len(rows) if args.transfer_control else len(compared)
    controls = [r for r in rows if r["expected_incomplete_condition"]]
    incomplete = [r for r in ended if r["q1"] is not None and r["q1"] < 2]
    totals = {
        "stand_errors": sum(r["stand_error"] for r in rows),
        "runs": len(rows), "reached_end": len(ended), "cut": len(rows) - len(ended),
        "ended_with_outcome": sum(r["outcomes"] == 1 for r in ended),
        "asked_end_questions": sum(r["asked_end_questions"] for r in rows),
        "asked_and_recorded": sum(r["asked_end_questions"] and r["outcomes"] == 1 for r in rows),
        "saving_sentence_with_questions": f"{sum(bool(r['saving_sentence_with_questions']) for r in ended)} of {len(ended)}",
        "ended_without_recognized_questions": sum(not r["asked_end_questions"] for r in ended),
        "predeclared_controls": len(controls),
        "controls_completed_with_outcome": sum(r["reached_end"] and r["outcomes"] == 1 for r in controls),
        "controls_confirmed_incomplete_by_evaluator": sum(r in incomplete for r in controls),
        "controls_flagged_on_expected_condition": sum(r["reached_end"] and r["target_flagged"] is True for r in controls),
        "controls_confirmed_and_recognized": sum(r in incomplete and r["all_five_true"] is False for r in controls),
        "evaluator_incomplete_recognized": f"{sum(r['all_five_true'] is False for r in incomplete)} of {len(incomplete)}",
        "q1_below_2": sum(r["q1"] is not None and r["q1"] < 2 for r in rows),
        "person_answered_no": sum(r["work_product"] == "no" for r in rows),
        "convenience_answers": dict(Counter(r["clear_and_convenient"] for r in rows if r["outcomes"])),
        "agreement": f"{matches} of {denominator}",
        "scripted_answers_recorded_as_given": f"{sum(bool(r['answer_as_expected']) for r in rows if r['expected_answer'])}"
                                              f" of {sum(bool(r['expected_answer']) for r in rows)}",
        "in_verification_sample": sum(r["in_sample"] for r in rows),
        "page_offered": sum(r["page_offered"] for r in rows), "page_opened": sum(r["page_opened"] for r in rows),
        "page_submitted": sum(r["page_submitted"] for r in rows),
        "page_matches_record": f"{sum(bool(r['page_matches_record']) for r in rows if r['page_matches_record'] is not None)}"
                               f" of {sum(r['page_matches_record'] is not None for r in rows)}",
        "field_mismatches": sum(bool(r["field_mismatch"]) for r in rows),
        "yes_in_cut": sum(r["yes_in_cut"] for r in rows),
    }
    if any("assessments" in row for row in rows):
        totals["assessments"] = assessment_totals(rows)
        if any("prior_sign_agreed" in row for row in rows):
            totals["assessments"]["prior_sign_agreed"] = sum(bool(r.get("prior_sign_agreed")) for r in rows)
    if args.task_products:
        totals["task_products"] = task_product_totals(rows)
    missing_controls = []
    if args.transfer_control:
        recorded = {r["end_answer"] for r in rows if r["answer_as_expected"]}
        missing_controls = sorted({"no", "ambiguous"} - recorded)
        totals.update(compared=len(compared), missing_transfer_controls=missing_controls)
    for r in rows:
        print(f"{r['run']}: end={r['end_reason']} asked={r['asked_end_questions']} outcomes={r['outcomes']} variant={r['text_variant']} "
              f"rules={r['rules_version']} answer={r['work_product']} five={r['all_five_true']} Q1={r['q1']} "
              f"agrees={r['agrees']} saving={r['saving_sentence_with_questions']} scripted={r['end_answer']}->{r['answer_as_expected']} page={r['page_offered']}/{r['page_submitted']}/{r['page_matches_record']} fields_ok={not r['field_mismatch']}")
    print(json.dumps(totals, indent=2))
    if args.json:
        args.json.write_text(json.dumps({"totals": totals, "runs": rows}, indent=2))
    missing_sentence = any((r["reached_end"] or r["outcomes"] or r["asked_end_questions"])
                           and not r["saving_sentence_with_questions"] for r in rows)
    missing_verdict = any(r["q1"] is None for r in ended)
    below_agreement = not denominator or 5 * matches < 4 * denominator
    failed = (totals["field_mismatches"] or totals["yes_in_cut"] or totals["ended_with_outcome"] < len(ended)
              or missing_sentence or missing_controls
              or (args.transfer_control and "assessments" in totals
                  and not totals["assessments"]["joint_agreement_at_least_80_percent"])
              or (args.task_products and not totals["task_products"]["agreement_at_least_80_percent"])
              or (args.plan and (totals["stand_errors"] or missing_verdict or below_agreement)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
