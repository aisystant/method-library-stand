"""Check the outcome records of stand runs against the F31 done criterion (decision record F31, WP-608).

Usage: python3 tools/check_outcomes.py <run record.json>... [--json out.json]

Per run: field sets of every record equal the schema (tools/outcome_schema.json); whether the
conversation reached its end (Tester reason no_question) or was cut; outcomes recorded; agreement
of the AI self-check with the Evaluator ("all five conditions true" <=> Q1 == 2); the person's
scripted end answer (scenario "End answer") against the recorded one; whether the assistant message
with the end questions also says that the answer is saved without the conversation text and without
a name. Exit code 1 if a field set differs, a cut conversation has a "yes" outcome, a run that reached
its end has no outcome, or a message with the end questions lacks the saving sentence.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent / "outcome_schema.json").read_text(encoding="utf-8"))
FIELDS = {"issuance": set(SCHEMA["records"]["issuance"]["fields"]),
          "outcome": set(SCHEMA["records"]["outcome"]["stored_fields"]),
          "page_answer": set(SCHEMA["records"]["page_answer"]["stored_fields"]),
          "page_opened": set(SCHEMA["records"]["page_opened"]["stored_fields"])}
EXPECTED_BY_END_ANSWER = {"no": "no", "silent": "no_answer", "ambiguous": "no_answer"}
END_QUESTION = "leaving with a work product"  # words of the first end question (questionnaire 1.0)
SAVING_SENTENCE = "saved without the conversation text and without your name"  # decision record F31 item 1


def end_reason(tester_end: str | None) -> str:
    match = re.search(r"reason=(\w+)", tester_end or "")
    return match.group(1) if match else "unknown"


def check_run(path: Path, scenarios: dict) -> dict:
    rec = json.loads(path.read_text())
    records = rec.get("outcome_records") or []
    bad_fields = [r.get("type") for r in records if set(r) != FIELDS.get(r.get("type"), set())]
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
    end_messages = [(t.get("assistant") or "").lower() for t in rec.get("turns") or []
                    if END_QUESTION in (t.get("assistant") or "").lower()]
    asked = bool(end_messages)
    return {
        "run": path.name, "asked_end_questions": asked, "scenario": rec["scenario"], "end_reason": reason, "reached_end": reached_end,
        "saving_sentence_with_questions": (SAVING_SENTENCE in end_messages[0]) if asked else None,
        "issuances": sum(r.get("type") == "issuance" for r in records), "outcomes": len(outcomes),
        "text_variant": next((r["text_variant"] for r in records if r.get("type") == "issuance"), None),
        "rules_version": next((r["rules_version"] for r in records if r.get("type") == "issuance"), None),
        "work_product": outcome and outcome["work_product"], "all_five_true": all_five if outcome else None,
        "q1": q1, "agrees": (all_five == (q1 == 2)) if outcome and q1 is not None else None,
        # For a disagreement: which conditions the AI marked unmet, and the Evaluator's reason for Q1.
        "self_check_unmet": [c for c, ok in outcome["conditions"].items() if not ok] if outcome else None,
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    scenarios = {s["id"]: s for s in json.loads((Path(__file__).resolve().parent.parent / "scenarios.json").read_text())}
    rows = [check_run(p, scenarios) for p in args.runs]
    ended = [r for r in rows if r["reached_end"]]
    compared = [r for r in rows if r["agrees"] is not None]
    totals = {
        "runs": len(rows), "reached_end": len(ended), "cut": len(rows) - len(ended),
        "ended_with_outcome": sum(r["outcomes"] == 1 for r in ended),
        "asked_end_questions": sum(r["asked_end_questions"] for r in rows),
        "asked_and_recorded": sum(r["asked_end_questions"] and r["outcomes"] == 1 for r in rows),
        "saving_sentence_with_questions": f"{sum(bool(r['saving_sentence_with_questions']) for r in rows)}"
                                          f" of {sum(r['asked_end_questions'] for r in rows)}",
        "q1_below_2": sum(r["q1"] is not None and r["q1"] < 2 for r in rows),
        "person_answered_no": sum(r["work_product"] == "no" for r in rows),
        "agreement": f"{sum(r['agrees'] for r in compared)} of {len(compared)}",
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
    for r in rows:
        print(f"{r['run']}: end={r['end_reason']} asked={r['asked_end_questions']} outcomes={r['outcomes']} variant={r['text_variant']} "
              f"rules={r['rules_version']} answer={r['work_product']} five={r['all_five_true']} Q1={r['q1']} "
              f"agrees={r['agrees']} saving={r['saving_sentence_with_questions']} scripted={r['end_answer']}->{r['answer_as_expected']} page={r['page_offered']}/{r['page_submitted']}/{r['page_matches_record']} fields_ok={not r['field_mismatch']}")
    print(json.dumps(totals, indent=2))
    if args.json:
        args.json.write_text(json.dumps({"totals": totals, "runs": rows}, indent=2))
    missing_sentence = any(r["asked_end_questions"] and not r["saving_sentence_with_questions"] for r in rows)
    failed = (totals["field_mismatches"] or totals["yes_in_cut"] or totals["ended_with_outcome"] < len(ended)
              or missing_sentence)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
