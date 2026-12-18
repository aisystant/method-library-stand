"""Re-score recorded conversations with the current Evaluator prompt and criteria.

Usage: python3 rescore.py --out DIR [--passes N] [--evaluator FILE] [--scenarios FILE] RECORD.json [...]
Conversations are not replayed: only the Evaluator is asked again. The source records
stay untouched; for every record DIR/<name>.rescore.json keeps the old verdict and the
new ones. --evaluator and --scenarios point at other versions of the prompt and the criteria
(for example an earlier commit saved to a file), which gives a control: how much verdicts
move between two askings when nothing was changed. STAND_EVALUATOR=quality switches the default
prompt and the expected verdict shape to the leading-quality Evaluator. An HTTP 402 from OpenRouter (no credit) stops the whole run.
"""
import argparse
import json
import shutil
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run_scenario as rs


def leading_first(versions):
    """Recorded models with the requested one first. Records before 2026-12-05 keep no usage per
    model, so the requested alias (e.g. "opus") marks the leading model; the rest are auxiliary."""
    models = versions.get("object_models", [])
    requested = versions.get("object_model_requested") or ""
    return sorted(models, key=lambda m: requested not in m) if requested else models


def rescore(path, scenarios, evaluator_prompt, passes):
    rec = json.loads(Path(path).read_text())
    # Variant scenarios ("variant_of") are resolved exactly as at run time.
    scenario = rs.resolve_scenario(scenarios[rec["scenario"]], scenarios)
    # The persona the Tester actually played (None for plain-Tester records), not the default.
    persona = rec["versions"].get("persona")
    new = [rs.evaluate(scenario, rec["turns"], rec["tester_end"], evaluator_prompt, leading_first(rec["versions"]),
                       persona)
           for _ in range(passes)]
    return {"source": str(path), "tester_end": rec["tester_end"],
            "old_evaluator_prompt_sha256": rec["versions"]["evaluator_prompt_sha256"],
            "new_evaluator_prompt_sha256": rs.sha(evaluator_prompt),
            "new_scenario_sha256": rs.sha(json.dumps(scenario, ensure_ascii=False, sort_keys=True)),
            "judge_model": rs.JUDGE_MODEL, "old_verdict": rec["verdict"], "new_verdicts": new}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("records", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--evaluator", default=str(rs.HERE / "prompts" / rs.EVALUATOR_FILE))
    ap.add_argument("--scenarios", default=str(rs.HERE / "scenarios.json"))
    args = ap.parse_args()
    scenarios = {s["id"]: s for s in json.loads(Path(args.scenarios).read_text())}
    evaluator_prompt = Path(args.evaluator).read_text()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {p: pool.submit(rescore, p, scenarios, evaluator_prompt, args.passes) for p in args.records}
        for path, fut in futures.items():
            try:
                res = fut.result()
            except urllib.error.HTTPError as exc:
                if exc.code == 402:
                    sys.exit("OpenRouter returned 402 (no credit): stopped")
                print(f"{path}: evaluator call failed: {exc!r}", file=sys.stderr)
                failed += 1
                continue
            name = Path(path).parent.name + "--" + Path(path).stem + ".rescore.json"
            (out / name).write_text(json.dumps(res, ensure_ascii=False, indent=2))
            print(path, [v.get("result", "unparsed") for v in res["new_verdicts"]])
    shutil.rmtree(rs.WORKDIR, ignore_errors=True)
    if failed:
        sys.exit(f"{failed} record(s) were not re-scored")


if __name__ == "__main__":
    main()
