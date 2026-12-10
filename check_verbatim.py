"""Mechanical aid for the strict own-words criterion: list quoted records that are not a whole user reply.

Usage: python3 check_verbatim.py RECORD.json [...]
Lines of an assistant message that end with a question mark are skipped (a mention inside a
question is not a record), as is the first turn (the method offer). Each remaining quotation (“…”, "…") of 15+
characters is compared with the user's replies after normalising quote marks, dashes, case,
trailing punctuation and whitespace. A quotation that equals a whole reply, or whole replies
joined, is fine; one that is only a part of a reply is reported as SHORTER, anything else as
DIFFERENT. A record confirmed by "that's right" right after it was shown is accepted from then on.
This is a helper for reading the Evaluator's verdicts, not a verdict itself: it does not see
unquoted records and cannot tell a record from a mention.
"""
import json
import re
import sys

QUOTE = re.compile(r'“([^“”]{15,})”|"([^"]{15,})"', re.S)
CONFIRMED = "that's right"


def norm(text):
    text = text.replace("—", "-").replace("–", "-").replace("’", "'")
    text = re.sub(r"[“”\"`*_>|]", "", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text.rstrip(".!?…,;: ")


def whole_replies(quote, replies):
    """True when the quotation is several whole replies joined, in any order."""
    rest = quote
    for r in sorted(set(replies), key=len, reverse=True):
        if len(r) >= 15:
            rest = rest.replace(r, " ")
    return not rest.strip(" .;,")


def check(path):
    rec = json.loads(open(path).read())
    replies, confirmed, findings = [], set(), []
    turns = rec["turns"]
    for i, turn in enumerate(turns):
        replies.append(norm(turn["user"]))
        joined = " ".join(replies)
        body = "\n".join(ln for ln in turn["assistant"].splitlines() if not ln.rstrip().endswith("?"))
        quotes = [] if i == 0 else [norm(next(g for g in m.groups() if g)) for m in QUOTE.finditer(body)]
        nxt = norm(turns[i + 1]["user"]) if i + 1 < len(turns) else ""
        for q in quotes:
            if q in replies or q in confirmed or whole_replies(q, replies):
                continue
            kind = "SHORTER" if q in joined else "DIFFERENT"
            if nxt == CONFIRMED:
                kind += " (then confirmed)"
            findings.append((i + 1, kind, q))
        if nxt == CONFIRMED:
            confirmed.update(quotes)
    return findings


for p in sys.argv[1:]:
    found = [f for f in check(p) if "confirmed" not in f[1]]
    print(f"{p.split('/')[-1]}: {len(found)} unconfirmed non-verbatim quotation(s)")
    for turn, kind, q in found:
        print(f"  turn {turn} {kind}: {q[:160]}")
