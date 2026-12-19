"""Summary of a modes round: pass share, mean scores and length per arm and per scenario.

Usage: python3 tools/modes_summary.py <ports file: "<port> <arm>" per line> [runs dir ...]
"""
import collections
import json
import re
import sys
from pathlib import Path

KEYS = (
    "helped", "report", "next_products", "false_choice", "whole_matter",
    "together", "facts", "ease", "steering")


def load(ports_file, run_dirs):
    arms = dict(line.split() for line in Path(ports_file).read_text().splitlines() if line.strip())
    rows = []
    for folder in run_dirs:
        for path in sorted(Path(folder).glob("[MR]*-p*-n*.json")):
            port = re.search(r"-p(\d+)-n", path.name).group(1)
            record = json.loads(path.read_text())
            if port in arms and "verdict" in record:
                rows.append((arms[port], record))
    return rows


def mean(scores):
    known = [s for s in scores if s is not None]
    return f"{sum(known) / len(known):.2f}" if known else "-"


def line(label, records):
    verdicts = [r["verdict"] for r in records if "characteristics" in r["verdict"]]
    passed = sum(v["result"] == "pass" for v in verdicts)
    quits = sum("reason=quit" in r["tester_end"] for r in records)
    messages = [r["metrics"]["assistant_messages"] for r in records]
    cells = " ".join(f"{k}={mean([v['characteristics'][k]['score'] for v in verdicts])}" for k in KEYS)
    return (f"{label:28} pass {passed}/{len(verdicts)} quit {quits} "
            f"msgs {min(messages)}-{max(messages)} {cells}")


def main():
    rows = load(sys.argv[1], sys.argv[2:])
    by_arm = collections.defaultdict(list)
    by_cell = collections.defaultdict(list)
    for arm, record in rows:
        by_arm[arm].append(record)
        by_cell[record["scenario"], arm].append(record)
    for arm, records in by_arm.items():
        print(line(arm, records))
    for (scenario, arm), records in sorted(by_cell.items()):
        print(line(f"{scenario} / {arm}", records))


if __name__ == "__main__":
    main()
