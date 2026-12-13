"""Weekly outcome summary as one Markdown page for the owner (decision record F31 item 9, WP-608).

Usage: python3 tools/outcome_summary.py <records.jsonl | run record.json>... [--min-group 5] [--title T]
       [--expected-card-share P]

Reads issuance, outcome, page-opened and page-answer records (a JSONL file from tools/card_proxy.py
--records or the "outcome_records" of stand run records). One group is one method, text variant, rules
version, release and text, questionnaire and criteria versions, and ISO week of the issuance, so answers
under different versions are never mixed. Per group: issuances, outcomes, share of issuances without an
outcome, the person's answers, the AI's messages, the AI self-check against the person's answer, and the
verification page (sampled, opened, answered, disagreeing). Every share is shown with its denominator.
Suppress groups with fewer than five outcomes before preparing the report. --min-group can raise this
minimum. Only visible groups contribute to the variant split. Edition numbers are local to the report.
Each stand run is one conversation. For the same versioned text in that run, one issuance counts
towards completion and later reads count as repeats. Any of the labels can receive the outcome.
Flat logs carry no conversation boundary and report their own label counts separately.
"""
import argparse
import datetime
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

MIN_OUTCOMES = 5
SCHEMA = json.loads(Path(__file__).with_name("outcome_schema.json").read_text(encoding="utf-8"))
SPLIT = SCHEMA["split_assessment"]
SPLIT_CRITERIA = {SPLIT["criteria_version"], *SCHEMA["split_assessment_revisions"]}
ANSWERED = ("yes", "partly", "no")


def load(paths):
    records = []
    sessions = {}
    for path in paths:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".jsonl":
            records += [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            batch = json.loads(text).get("outcome_records") or []
            records.extend(batch)
            for record in batch:
                if record.get("type") == "issuance":
                    sessions.setdefault(record["label_hash"], path.resolve())
    return records, sessions


def share(part, whole):
    return f"{part} of {whole} ({round(100 * part / whole)}%)" if whole else "-"


def iso_week(day: str) -> str:
    year, week, _ = datetime.date.fromisoformat(day).isocalendar()
    return f"{year}-W{week:02d}"


def group_key(iss: dict) -> tuple:
    return (iss["method_id"], iss["text_variant"], iss["rules_version"], iss["release_id"], iss["text_sha256"],
            iss["questionnaire_version"], iss["criteria_version"], iso_week(iss["issue_day"]))


def bound_schema(issuance):
    # The stand pins each criteria version to one outcome schema at issuance.
    contract = SPLIT if issuance["criteria_version"] in SPLIT_CRITERIA else SCHEMA
    return contract["schema_version"]


def by_label(records, kind):
    return {r["label_hash"]: r for r in records if r.get("type") == kind}


def assessment_counts(outcomes):
    readings = [o for o in outcomes if "product_ready" in o]
    if not readings:
        return {}
    return {name: ", ".join(f"{value} {n}" for value, n in sorted(Counter(o[name] for o in readings).items()))
            for name in ("product_ready", "difficulty_resolved")}


def detail(keys, issuances, outcomes, opened, pages):
    got = [outcomes[k] for k in keys if k in outcomes]
    answered = [o for o in got if o["work_product"] in ANSWERED]
    answers = Counter(o["work_product"] for o in got)
    sampled = [k for k in keys if issuances[k]["in_verification_sample"]]
    both = [k for k in sampled if k in pages and k in outcomes]
    disagree = sum(any(pages[k][f] != outcomes[k][f] for f in ("work_product", "clear_and_convenient")) for k in both)
    return {
        **assessment_counts(got),
        "answers": ", ".join(f"{v} {answers[v]}" for v in (*ANSWERED, "no_answer") if answers[v]),
        "convenient_no": share(sum(o["clear_and_convenient"] == "no" for o in got), len(got)),
        "messages": round(sum(o["assistant_messages"] for o in got) / len(got)) if got else "-",
        "self_check": (f"AI says all five met but the person did not say yes: "
                       f"{sum(all(o['conditions'].values()) and o['work_product'] != 'yes' for o in answered)}; "
                       f"the person said yes but the AI found a condition unmet: "
                       f"{sum(not all(o['conditions'].values()) and o['work_product'] == 'yes' for o in answered)} "
                       f"(of {len(answered)} answered; no answer: {answers['no_answer']})"),
        "page": (f"sampled {len(sampled)}, opened {sum(k in opened for k in sampled)}, "
                 f"answered {sum(k in pages for k in sampled)}; disagrees with the record: {share(disagree, len(both))}"),
        "hindered": ", ".join(f"{h} {n}" for h, n in Counter(
            h for o in got for h in o["hindered"] if h != "nothing").most_common()) or "-",
    }


def session_counts(issuances, outcomes, sessions):
    """Attribute one first issuance to the first read's week, even if a later read got the outcome."""
    counts = defaultdict(Counter)
    same_text = defaultdict(list)
    for label, issuance in issuances.items():
        group = group_key(issuance)
        if label in sessions:
            same_text[(sessions[label], group[:-1])].append(label)
        else:
            counts[group]["unscoped"] += 1
            counts[group]["unscoped_missing"] += int(label not in outcomes)
    for labels in same_text.values():
        first = min(labels, key=lambda label: issuances[label]["issue_day"])
        counts[group_key(issuances[first])]["first"] += 1
        if outcomes.keys().isdisjoint(labels):
            counts[group_key(issuances[first])]["missing"] += 1
        for label in labels:
            if label != first:
                counts[group_key(issuances[label])]["repeated"] += 1
    return counts


def group_rows(records, min_group=MIN_OUTCOMES, sessions=None):
    """Return only publishable aggregates. Labels and edition hashes stay inside this function."""
    if min_group < MIN_OUTCOMES:
        raise ValueError(f"Minimum group size must be at least {MIN_OUTCOMES} outcomes")
    issuances = by_label(records, "issuance")
    outcomes = {key: outcome for key, outcome in by_label(records, "outcome").items()
                if key in issuances and outcome["schema_version"] == bound_schema(issuances[key])}
    opened = by_label(records, "page_opened")
    pages = by_label(records, "page_answer")
    counts = session_counts(issuances, outcomes, sessions or {})
    groups = defaultdict(list)
    for key, iss in issuances.items():
        groups[group_key(iss)].append(key)

    rows = []
    editions = {}
    for gkey, keys in sorted(groups.items()):
        n_out = sum(k in outcomes for k in keys)
        if n_out < min_group:
            continue
        method, variant, rules, release, text, questionnaire, criteria, week = gkey
        edition = editions.setdefault((release, text), len(editions) + 1)
        c = counts[gkey]
        rows.append({
            "method": method, "variant": variant, "rules": rules, "week": week,
            "edition": edition, "questionnaire": questionnaire, "criteria": criteria,
            "schema": bound_schema(issuances[keys[0]]),
            "issuances": len(keys), "outcomes": n_out,
            "first": c["first"], "repeated": c["repeated"], "unscoped": c["unscoped"],
            "unscoped_missing": share(c["unscoped_missing"], c["unscoped"]),
            "without_outcome": share(c["missing"], c["first"]),
            **detail(keys, issuances, outcomes, opened, pages),
        })
    return rows


def split_check(counts: Counter, expected_card_share) -> str:
    total = counts["card"] + counts["original"]
    listed = ", ".join(f"{variant} {counts[variant]}" for variant in ("card", "original") if counts[variant])
    if expected_card_share is not None and 0 < expected_card_share < 1 and len(counts) < 2:
        return f"{listed}. Both variants are needed to check the split."
    if expected_card_share is None or not total:
        return listed
    expected = expected_card_share * total
    # Two standard deviations of a binomial count; a fixed assignment (share 0 or 1) must match exactly.
    allowed = 2 * math.sqrt(total * expected_card_share * (1 - expected_card_share))
    ok = abs(counts["card"] - expected) <= allowed
    return f"{listed}; assigned card share {expected_card_share:g}: {'as assigned' if ok else 'MISMATCH, do not compare'}"


def render(rows, title, expected_card_share=None):
    lines = [f"# {title}", "",
             "One group is one method, text variant (card or author's original), version of the leading rules, release "
             "and text, questionnaire and criteria versions, and week. An issuance is one time the server gave out the "
             "method's text; it is not always a conversation (the text is also read before the person agrees, and by "
             "programs). Edition numbers identify release and text pairs within this report only.", ""]
    if not rows:
        return "\n".join(lines + ["No reportable groups.", ""])
    split = defaultdict(Counter)
    for r in rows:
        split[(r["method"], r["rules"], r["week"])][r["variant"]] += r["issuances"]
        lines.append(f"## {r['method']} - {r['variant']} - rules {r['rules']} - {r['week']}")
        lines.append(f"- Edition {r['edition']}, questionnaire {r['questionnaire']}, criteria {r['criteria']}")
        lines.append(f"- Total issuances: {r['issuances']}")
        lines.append(f"- Outcomes: {r['outcomes']}")
        if r["issuances"] > r["unscoped"]:
            lines.extend([f"- First issuances in stand conversations: {r['first']}; without an outcome: {r['without_outcome']}",
                          f"- Repeat issuances of the same text in the same conversation: {r['repeated']}"])
        if r["unscoped"]:
            lines.append(f"- Issuances without a conversation boundary: {r['unscoped']}; "
                         f"without an outcome on their own label: {r['unscoped_missing']}. Repeats unknown.")
        lines += [f"- Left with a work product (person's answer): {r['answers']}",
                  f"- Not clear or not convenient: {r['convenient_no']}; what hindered: {r['hindered']}",
                  f"- Assistant messages per conversation, mean: {r['messages']}",
                  f"- Self-check vs person: {r['self_check']}",
                  f"- Verification page: {r['page']}",
                  f"- Outcome schema version: {r['schema']}"]
        if "product_ready" in r:
            lines += [f"- Agreed work product ready (AI): {r['product_ready']}",
                      f"- Original difficulty resolved (AI): {r['difficulty_resolved']}"]
        lines.append("")
    lines.append("## Variant split (visible groups only)")
    for (method, rules, week), counts in sorted(split.items()):
        lines.append(f"- {method}, rules {rules}, {week}: {split_check(counts, expected_card_share)}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--min-group", type=int, default=MIN_OUTCOMES, help="Minimum outcomes per group (at least 5)")
    ap.add_argument("--title", default="Method Library: conversation outcomes")
    ap.add_argument("--expected-card-share", type=float)
    args = ap.parse_args()
    if args.min_group < MIN_OUTCOMES:
        ap.error(f"--min-group must be at least {MIN_OUTCOMES}")
    records, sessions = load(args.paths)
    rows = group_rows(records, args.min_group, sessions)
    print(render(rows, args.title, args.expected_card_share), end="")


if __name__ == "__main__":
    main()
