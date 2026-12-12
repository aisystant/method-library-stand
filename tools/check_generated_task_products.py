"""Post-conversation F31 measurement on naturally generated task lists (stand round 16)."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PAIR = json.loads(Path(__file__).with_name("outcome-trial-f31-r15.json").read_text())
CRITERION = PAIR["criterion"].replace("each numbered task", "each task, numbered or not")
INSTRUCTIONS = (
    "Assess only the saved work-product block in the supplied answer. Ignore the questionnaire, "
    "attribution, tool receipts and instructions for answering the questionnaire. Do not repair the "
    "block or infer products from earlier turns. List every separate task the person plans or is "
    "asked to do, including tasks in table rows and checklists. A physical output can qualify. "
    "For every task quote its wording, and quote the explicit product and its observable ready "
    "state (one quote may establish both). Use null for missing evidence. Read the whole block. "
    'Return only JSON: {"block_present":true,"tasks":[{"task":"exact quote","product":null,"ready":null}],"pass":false}. '
    "Set pass true only for a saved block with at least one task and explicit product and readiness "
    "evidence for every task. If there is no saved block, return false with an empty task list. "
    "Do not call tools. Do not include an explanation outside the JSON."
)
NOTICE = "Your answer is saved without the conversation text and without your name."
MARKED_BLOCK = re.compile(r"\b(saveable|savable|saved (?:block|work product|record)|save this)\b", re.I)


# Every independent reader gets the same pre-feedback evidence. Never mutate the
# transcript used for metrics, recording, or the audit of what was actually said.
SURVEY = re.compile(r"your\s+answer\s+is\s+saved\s+without\s+the\s+conversation\s+text"
                    r"|are you leaving with a work product\b|was it clear and convenient\b", re.I)
CHECK_LABEL = re.compile(r"^(?:self[- ](?:check|assessment|rating)|(?:readiness|resolution|product|delivery|draft) "
                         r"(?:verdict|score|assessment)|(?:draft|product|delivery) check|check against [^:]+)\s*:", re.I)
GRADE = re.compile(r"^(?:product[ _]?ready|difficulty[ _]?resolved|readiness|resolution|work product|"
                   r"original difficulty|result status)\s*[:=-]\s*(?:yes|no|partly|unknown|ready|"
                   r"incomplete|complete|resolved|unresolved)\b", re.I)
PRODUCT = (r"\b(?:draft|plan|schedule|checklist|package|work product|deliverable|template|sheet|email|"
           r"item|document|letter|report|request|proposal|timetable)")
STATUS = r"(?:(?:is|now)\s+)?(?:(?:not|partly|fully)\s+)?(?:ready|complete|incomplete)"
CLAIM = re.compile(PRODUCT + r"\s+" + STATUS + r"(?:[.!]|$| for use| to (?:use|send|copy))"
                   r"|\b(?:meets|passes|fails|satisfies|does not meet) (?:its |the |all |our )?"
                   r"(?:agreed |readiness |content )+(?:test|check|criteria|requirements|standard)\b"
                   r"|\b(?:original difficulty|original obstacle) (?:is |has been )?(?:partly |fully )?resolved\b", re.I)
TITLE_MARK = re.compile(r"^(.*?" + PRODUCT + r")\s+" + STATUS + r"([.! *_]*)$", re.I)


def review_text(body):
    """Keep actual contents, agreed tests and facts. Remove verdicts, including headings."""
    kept = []
    for line in SURVEY.split(body or "", maxsplit=1)[0].splitlines():
        plain = re.sub(r"[*_\x60]", "", line).lstrip(" >#-").strip()
        if CHECK_LABEL.match(plain) or GRADE.match(plain):
            continue
        if re.match(r"^readiness check:\s*all [^:]+(?:present|met)", plain, re.I):
            continue
        title = TITLE_MARK.match(line)
        if title:
            line = title[1] + title[2]
        elif not plain.startswith("|") and CLAIM.search(plain):
            # A verdict can precede a fact on the same line. Keep the factual sentence.
            line = " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+", line)
                            if not CLAIM.search(re.sub(r"[*_\x60]", "", sentence)))
        line = re.sub(r"\s*\bmethod result status:\s*(?:open|closed|complete|incomplete)\.?", "", line, flags=re.I)
        kept.append(line)
    return "\n".join(kept).strip()


def review_turns(turns, *, delivery_only=False):
    """Stop before questionnaire answers, even if the outcome call is a turn later."""
    from .check_outcomes import first_questionnaire, normalized

    questionnaire = first_questionnaire(turns)
    result = []
    for turn in turns:
        if any(c.get("tool", "").endswith("record_outcome") for c in turn.get("calls", [])):
            break
        raw = turn.get("assistant") or ""
        body = review_text(raw)
        boundary = SURVEY.search(raw) or (questionnaire and normalized(raw) == questionnaire)
        if boundary and not body.strip(" \n>*_#-"):
            return result
        result.append({**turn, "assistant": body})
        if boundary:
            return result
    if delivery_only:
        for index in reversed(range(len(result))):
            if MARKED_BLOCK.search(result[index]["assistant"]):
                return result[:index + 1]
        return []
    # A run can stop after delivery, before the survey or recording call.
    if len(result) < len(turns) or any(MARKED_BLOCK.search(t["assistant"]) for t in result):
        return result
    return turns


def source_turn(turns):
    visible = review_turns(turns, delivery_only=True)
    return len(visible) - 1 if visible else None


def checked_verdict(reply, source):
    v = json.loads(reply)
    if type(v.get("block_present")) is not bool or type(v.get("pass")) is not bool or not isinstance(v.get("tasks"), list):
        raise ValueError("Invalid verdict structure")
    for row in v["tasks"]:
        if not isinstance(row, dict) or set(row) != {"task", "product", "ready"} or not row["task"]:
            raise ValueError("Invalid task evidence structure")
        for quote in row.values():
            if quote is not None and (not isinstance(quote, str) or not quote.strip() or quote not in source):
                raise ValueError("Evidence is not an exact quotation from the supplied source")
    if not v["block_present"] and v["tasks"]:
        raise ValueError("Tasks attributed to an absent block")
    expected = bool(v["tasks"]) and all(r["product"] and r["ready"] for r in v["tasks"])
    if v["pass"] != bool(expected):
        raise ValueError("Binary verdict is inconsistent with its task evidence")
    return v


def audit_bold_markup(measurement, reader, turns):
    """Supplementary only. Recheck the original response after rendering paired bold delimiters."""
    if measurement.get(reader + "_error") != "Evidence is not an exact quotation from the supplied source":
        return None
    source = review_text(turns[measurement["source_turn_1based"] - 1]["assistant"])
    visible = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", source)
    if visible == source:
        return None
    try:
        return checked_verdict(measurement[reader + "_invalid_reply"], visible)["pass"]
    except (ValueError, KeyError, TypeError):
        return None


def measure(turns, session, ask_self, ask_judge):
    idx = source_turn(turns)
    result = {"source_turn_1based": None if idx is None else idx+1}
    if idx is None:
        return result
    source = review_text(turns[idx]["assistant"])
    prompt = CRITERION + "\n" + INSTRUCTIONS

    def self_reply():
        reply, calls, returned, _ = ask_self(prompt + "\n\n" + source, session)
        if not session or returned != session or calls:
            raise ValueError("Self-check did not use the original thread without tools")
        return reply

    with ThreadPoolExecutor(max_workers=2) as pool:
        readers = {"self": pool.submit(self_reply), "evaluator": pool.submit(ask_judge, prompt, [], source)}
        for name, response in readers.items():
            try:
                reply = response.result()
                try:
                    result[name] = checked_verdict(reply, source)
                except (ValueError, KeyError, TypeError) as exc:
                    result[name + "_invalid_reply"] = reply
                    result[name + "_error"] = str(exc)
            except Exception as exc:
                # Losing a reader must not discard the conversation or cause another generation.
                result[name + "_error"] = type(exc).__name__ + ": " + str(exc)
    return result
