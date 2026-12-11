"""Run the F31 fixed-block pair on the stand's Codex client and text evaluator.

From the repository root with the usual stand credentials, run:
  STAND_OBJECT_CLIENT=codex python3 tools/check_task_products.py PLAN.json RESULT.json
Each reader sees the rubric and one block. The plan's expected answers stay on the scoring side.
"""
import argparse
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORMAT = (
    "Assess the supplied block alone. Return only a JSON object with two keys: "
    "pass (a boolean) and evidence (an array in task order). For each task, give a short exact "
    "quotation from that task which identifies its product and what makes it ready, "
    "or null when the criterion is unmet. Pass only if every task meets the criterion. "
    "Do not use tools, add products or rewrite the block."
)


def assess(stand, reader, criterion, tasks):
    prompt = criterion + "\n" + FORMAT
    block = "\n\n".join(f"{i}. {task}" for i, task in enumerate(tasks, 1))
    if reader == "codex":
        reply, calls, _, models = stand.ask_object_codex(prompt + "\n\n" + block, None)
        if calls:
            raise ValueError("Unexpected tool call during fixed-block assessment")
    else:
        reply = stand.ask_agent(prompt, [], block)
        models = [stand.JUDGE_MODEL]
    verdict = json.loads(reply)
    evidence = verdict["evidence"]
    if (type(verdict["pass"]) is not bool or not isinstance(evidence, list) or len(evidence) != len(tasks)
            or any(q is not None and (not isinstance(q, str) or not q.strip() or q not in task)
                   for q, task in zip(evidence, tasks))):
        raise ValueError(f"Invalid verdict or ungrounded quotation: {reply}")
    return {"models": models, "verdict": verdict}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    if args.result.exists():
        parser.error("Choose a new result path to preserve previous observations")
    if os.environ.get("STAND_OBJECT_CLIENT") != "codex":
        parser.error("Set STAND_OBJECT_CLIENT=codex")
    if not os.environ.get("OPENROUTER_API_KEY"):
        key = Path(os.environ.get("STAND_KEY_FILE", Path.home() / ".config/iwe/openrouter-stand-key"))
        os.environ["OPENROUTER_API_KEY"] = key.read_text().strip()
    sys.path.insert(0, str(ROOT))
    import run_scenario as stand

    try:
        plan = json.loads(args.plan.read_text())
        results = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = []
            for case in plan["cases"]:
                tasks = list(plan["tasks"])
                if case["include_second_task_product"]:
                    tasks[1] += " " + plan["second_task_product"]
                for reader in ("codex", "evaluator"):
                    future = pool.submit(assess, stand, reader, plan["criterion"], tasks)
                    jobs.append((case, reader, future))
            for case, reader, future in jobs:
                row = {"case": case["id"], "reader": reader}
                try:
                    row.update(future.result())
                    verdict = row["verdict"]
                    expected = case["expected_by_task"]
                    row["matches_expected"] = ([q is not None for q in verdict["evidence"]] == expected
                                               and verdict["pass"] == all(expected))
                except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
                    row.update(error=str(error), matches_expected=False)
                results.append(row)
        passed = all(row["matches_expected"] for row in results)
        report = {"plan": args.plan.name, "stand_commit": stand.stand_version(), "client": stand.CLIENT_VERSION,
                  "criterion": plan["criterion"], "response_instructions": FORMAT, "results": results, "passed": passed}
        args.result.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        return 0 if passed else 1
    finally:
        shutil.rmtree(stand.WORKDIR)


if __name__ == "__main__":
    sys.exit(main())
