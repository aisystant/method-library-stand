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


def source_turn(turns):
    from .check_outcomes import first_questionnaire, normalized
    questionnaire = first_questionnaire(turns)
    if questionnaire:
        for i, t in enumerate(turns):
            msg = t.get("assistant") or ""
            if normalized(msg) == questionnaire:
                # The standard ending can also arrive as a message by itself.
                pos = msg.find(NOTICE)
                if pos >= 0 and not msg[:pos].strip(" \n>*_") and len(msg[pos:].splitlines()) <= 3:
                    return i-1 if i else None
                return i
    return next((i for i in reversed(range(len(turns))) if MARKED_BLOCK.search(turns[i].get("assistant") or "")), None)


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
    source = turns[measurement["source_turn_1based"] - 1]["assistant"]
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
    source = turns[idx]["assistant"]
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
