"""Weekly outcome summary as one Markdown page for the owner (decision record F31 item 9, WP-608).

Usage: python3 tools/outcome_summary.py <records.jsonl | run record.json>... [--min-group 5] [--title T]

Reads issuance, outcome and page-answer records (a JSONL file from tools/card_proxy.py --records or
the "outcome_records" of stand run records) and prints, per method, text variant and rules version:
issuances, outcomes, share of issuances without an outcome, the person's answers, the AI's messages,
the AI self-check against the person's answer, and the verification-page mismatch; then the split
of issuances between variants. Every share is shown with its denominator. Groups with fewer than
--min-group outcomes show counts only.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def load(paths):
    records = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            records += [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            records += json.loads(text).get("outcome_records") or []
    return records


def share(part, whole):
    return f"{part} of {whole} ({round(100 * part / whole)}%)" if whole else "-"


def group_rows(records, min_group):
    issuances = {r["label_hash"]: r for r in records if r["type"] == "issuance"}
    outcomes = {r["label_hash"]: r for r in records if r["type"] == "outcome"}
    pages = {r["label_hash"]: r for r in records if r["type"] == "page_answer"}
    groups = defaultdict(list)
    for key, iss in issuances.items():
        groups[(iss["method_id"], iss["text_variant"], iss["rules_version"])].append(key)
    rows = []
    for (method, variant, rules), keys in sorted(groups.items()):
        got = [outcomes[k] for k in keys if k in outcomes]
        row = {"method": method, "variant": variant, "rules": rules, "issuances": len(keys),
               "without_outcome": share(len(keys) - len(got), len(keys))}
        if len(got) < min_group:
            row["hidden"] = True
            rows.append(row)
            continue
        answers = Counter(o["work_product"] for o in got)
        self_yes_person_not = sum(all(o["conditions"].values()) and o["work_product"] != "yes" for o in got)
        person_yes_self_not = sum(not all(o["conditions"].values()) and o["work_product"] == "yes" for o in got)
        sampled = [k for k in keys if issuances[k]["in_verification_sample"]]
        both = [k for k in sampled if k in pages and k in outcomes]
        row.update({
            "answers": ", ".join(f"{v} {answers[v]}" for v in ("yes", "partly", "no", "no_answer") if answers[v]),
            "convenient_no": share(sum(o["clear_and_convenient"] == "no" for o in got), len(got)),
            "messages": round(sum(o["assistant_messages"] for o in got) / len(got)),
            "self_check_vs_person": f"AI says all five met but person not yes: {self_yes_person_not}; "
                                    f"person yes but AI not: {person_yes_self_not} (of {len(got)})",
            "page_mismatch": share(sum(pages[k]["work_product"] != outcomes[k]["work_product"] for k in both),
                                   len(both)) + f"; sampled {len(sampled)}, opened {sum(k in pages for k in sampled)}",
            "hindered": ", ".join(f"{h} {n}" for h, n in Counter(
                h for o in got for h in o["hindered"] if h != "nothing").most_common()) or "-",
        })
        rows.append(row)
    return rows, issuances


def render(rows, issuances, min_group, title):
    lines = [f"# {title}", "",
             "Each line is one method, text variant (card or author's original) and version of the leading rules. "
             "An issuance is one time the server gave out the method's text; it is not always a conversation "
             "(the text is also read before the person agrees, and by programs). Every share shows its denominator.", ""]
    for r in rows:
        lines.append(f"## {r['method']} - {r['variant']} - rules {r['rules']}")
        lines.append(f"- Issuances: {r['issuances']}; without an outcome: {r['without_outcome']}")
        if r.get("hidden"):
            lines.append(f"- Fewer than {min_group} outcomes: details hidden.")
        else:
            lines += [f"- Left with a work product (person's answer): {r['answers']}",
                      f"- Not clear or not convenient: {r['convenient_no']}; what hindered: {r['hindered']}",
                      f"- Assistant messages per conversation, mean: {r['messages']}",
                      f"- Self-check vs person: {r['self_check_vs_person']}",
                      f"- Verification page disagrees with the recorded answer: {r['page_mismatch']}"]
        lines.append("")
    split = defaultdict(Counter)
    for iss in issuances.values():
        split[(iss["method_id"], iss["rules_version"])][iss["text_variant"]] += 1
    lines.append("## Variant split (should follow the assigned proportion)")
    for (method, rules), counts in sorted(split.items()):
        lines.append(f"- {method}, rules {rules}: card {counts['card']}, original {counts['original']}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--min-group", type=int, default=5)
    ap.add_argument("--title", default="Method Library: conversation outcomes")
    args = ap.parse_args()
    rows, issuances = group_rows(load(args.paths), args.min_group)
    print(render(rows, issuances, args.min_group, args.title), end="")


if __name__ == "__main__":
    main()
