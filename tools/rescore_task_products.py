"""Re-assess saved work-product blocks with a versioned task-product criterion (evaluator only).

From the repository root with the usual stand credentials, run:
  python3 tools/rescore_task_products.py --criterion tools/task-product-criterion-2.0.json \
      --labeling tools/f31-pilot-labeling-2026-12-13.json --passes 2 --out RESULT.json RECORD.json [...]
Conversations are not replayed and the records stay untouched. Each pass asks the evaluator once
per record. The previous evaluator verdict is copied next to the new ones for comparison. With
--labeling, every labeled phrase found in a block is checked: did the evaluator list it as a task.
"""
import argparse
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK_KEYS = {"task", "role", "product", "product_is_thing", "ready"}


def checked_verdict(reply, source):
    """Validate a criterion-2.0 verdict: exact quotations and a pass consistent with the rows."""
    v = json.loads(reply)
    if type(v.get("block_present")) is not bool or type(v.get("pass")) is not bool or not isinstance(v.get("tasks"), list):
        raise ValueError("Invalid verdict structure")
    for row in v["tasks"]:
        if not isinstance(row, dict) or set(row) != TASK_KEYS or not row["task"]:
            raise ValueError("Invalid task evidence structure")
        if type(row["product_is_thing"]) is not bool:
            raise ValueError("product_is_thing must be a boolean")
        if row["role"] is not None and (not isinstance(row["role"], str) or not row["role"].strip()):
            raise ValueError("role must be null or a non-empty string")
        for key in ("task", "product", "ready"):
            quote = row[key]
            if quote is not None and (not isinstance(quote, str) or not quote.strip() or quote not in source):
                raise ValueError(f"{key} is not an exact quotation from the supplied source")
        if row["product_is_thing"] and row["product"] is None:
            raise ValueError("product_is_thing is true without a product quote")
    if not v["block_present"] and v["tasks"]:
        raise ValueError("Tasks attributed to an absent block")
    expected = bool(v["tasks"]) and all(r["product"] and r["product_is_thing"] and r["ready"] for r in v["tasks"])
    if v["pass"] != expected:
        raise ValueError("Binary verdict is inconsistent with its task evidence")
    return v


def labeled_phrases(source, verdict, phrases):
    """For each labeled phrase present in the block: was it listed as a task, and how was it judged."""
    rows = []
    lowered = source.lower()
    for phrase in phrases:
        needle = (phrase.get("match") or "").lower()
        if not needle or needle not in lowered:
            continue
        hits = [t for t in verdict["tasks"] if needle in t["task"].lower()]
        rows.append({"id": phrase["id"], "match": phrase["match"], "listed_as_task": bool(hits),
                     "judged": [{k: t[k] for k in ("task", "role", "product", "product_is_thing", "ready")} for t in hits]})
    return rows


def assess(stand, prompt, record_path, phrases):
    from tools.check_generated_task_products import review_text, source_turn

    record = json.loads(record_path.read_text())
    turns = record["turns"]
    idx = source_turn(turns)
    result = {"record": record_path.name, "source_turn_1based": None if idx is None else idx + 1,
              "previous_evaluator": record.get("task_products", {}).get("evaluator")}
    if idx is None:
        result["error"] = "No saved work-product block"
        return result
    source = review_text(turns[idx]["assistant"])
    reply = stand.ask_agent(prompt, [], source)
    try:
        verdict = checked_verdict(reply, source)
    except (ValueError, KeyError, TypeError) as exc:
        result.update(error=str(exc), invalid_reply=reply)
        return result
    result["verdict"] = verdict
    if phrases:
        result["labeled_phrases"] = labeled_phrases(source, verdict, phrases)
    return result


def majority(passes):
    """Per record: a block passes when more than half of all passes accepted it; an invalid verdict counts as a rejection."""
    by_record = {}
    for rows in passes:
        for r in rows:
            by_record.setdefault(r["record"], []).append(bool(r.get("verdict", {}).get("pass")))
    blocks = {name: {"accepted": sum(votes), "passes": len(votes), "pass": sum(votes) * 2 > len(votes)}
              for name, votes in sorted(by_record.items())}
    return {"blocks": blocks, "blocks_passed": sum(b["pass"] for b in blocks.values()), "block_count": len(blocks)}


def summarize(passes):
    valid = [r for rows in passes for r in rows if "verdict" in r]
    labeled = [p for r in valid for p in r.get("labeled_phrases", [])]
    return {
        "majority": majority(passes),
        "assessments": sum(len(rows) for rows in passes),
        "valid_verdicts": len(valid),
        "blocks_passed": sum(r["verdict"]["pass"] for r in valid),
        "labeled_phrase_occurrences": len(labeled),
        "labeled_phrases_listed_as_task": sum(p["listed_as_task"] for p in labeled),
        "products_judged_thing": sum(t["product_is_thing"] for r in valid for t in r["verdict"]["tasks"]),
        "tasks_listed": sum(len(r["verdict"]["tasks"]) for r in valid),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--criterion", type=Path, required=True)
    parser.add_argument("--labeling", type=Path)
    parser.add_argument("--passes", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("records", type=Path, nargs="+")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new result path to preserve previous observations")
    if args.passes < 1:
        parser.error("--passes must be at least 1")
    if not os.environ.get("OPENROUTER_API_KEY"):
        key = Path(os.environ.get("STAND_KEY_FILE", Path.home() / ".config/iwe/openrouter-stand-key"))
        os.environ["OPENROUTER_API_KEY"] = key.read_text().strip()
    sys.path.insert(0, str(ROOT))
    import run_scenario as stand

    criterion = json.loads(args.criterion.read_text())
    prompt = criterion["criterion"] + "\n" + criterion["instructions"]
    phrases = json.loads(args.labeling.read_text())["phrases"] if args.labeling else []
    try:
        with ThreadPoolExecutor(max_workers=5) as pool:
            passes = [list(pool.map(lambda p: assess(stand, prompt, p, phrases), args.records))
                      for _ in range(args.passes)]
        report = {"criterion_file": args.criterion.name, "criterion_version": criterion["version"],
                  "labeling_file": args.labeling.name if args.labeling else None,
                  "stand_commit": stand.stand_version(), "judge_model": stand.JUDGE_MODEL,
                  "prompt": prompt, "summary": summarize(passes), "passes": passes}
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        return 0
    finally:
        shutil.rmtree(stand.WORKDIR)


if __name__ == "__main__":
    sys.exit(main())
