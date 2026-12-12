"""Conversation outcome recording for the substitute library server (decision record F31, WP-608).

Three records, all written to one JSONL file, none holding conversation text, names, free text,
a person identifier, an address or an exact time (days only):
- issuance: made by the server when a card is read; the AI gets a random label, the server keeps
  only its hash together with what it delivered (method, release, text hash, text variant, rules,
  questionnaire and criteria versions, whether the issuance is in the verification sample);
- outcome: sent by the AI through the record_outcome tool; strict validation against
  tools/outcome_schema.json, one outcome per label;
- page_opened: the verification page was opened (its one-time code redeemed); in the live table this is
  the issuance field page_opened, in this append-only file a separate record;
- page_answer: the person's own answers on the verification page, opened by a one-time code.

Whether an issuance is in the verification sample is decided by the server at issuance and is not told to
the AI: the page code is made only when the outcome is recorded and handed back in the record_outcome reply.
Labels, page codes and form tokens expire, and expired entries are purged from memory.

Nothing here logs a label, a page code, a token or a request body. Rejections are reported to the
caller with a fixed message that never echoes the submitted fields or values.
"""
import hashlib
import json
import re
import secrets
import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent / "outcome_schema.json").read_text(encoding="utf-8"))
VALUES = SCHEMA["questionnaire"]["values"]
SPLIT = SCHEMA["split_assessment"]
DEFAULT_SCHEMA = SCHEMA["schema_version"]
CONDITIONS = tuple(SCHEMA["criteria"]["conditions"])
ASSISTANT_FIELDS = set(SCHEMA["records"]["outcome"]["filled_by_assistant"])
TEXT_VARIANTS = tuple(SCHEMA["records"]["issuance"]["text_variant"])

TOOL_NAME = "record_outcome"
MAX_ASSISTANT_MESSAGES = 500
# A release id is a full commit hash (40 hex digits) from the upstream library, or "draft" for a card the stand injects.
RELEASE_ID = re.compile(r"[0-9a-f]{40}|draft")
TOOL_DEFINITION = {
    "name": TOOL_NAME,
    "description": (
        "Record the outcome of a conversation led by a method card, at its end. Pass the outcome label "
        "you received with the card, the person's own answers to the two end questions (no_answer if they "
        "did not answer or the answer was unclear), what hindered from the fixed list (nothing if nothing), "
        "your own check of the five work-product conditions (true/false each), and the number of your "
        "messages. work_product and clear_and_convenient take only the option the person explicitly named: "
        "a reply such as 'kind of', 'I guess' or 'sort of' names no option, so before calling, ask once more "
        "listing the options; if the person still names none, pass no_answer. Never turn a vague reply into "
        "partly. Never pass conversation text, names or free text: there is no field for them and any "
        "extra field is rejected. If the reply of this tool gives a verification link, give it to the person "
        "in your next message. Conditions: " + "; ".join(
            f"{k}: {v}" for k, v in SCHEMA["criteria"]["conditions"].items())),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": sorted(ASSISTANT_FIELDS),
        "properties": {
            "label": {"type": "string", "description": "the outcome label received with the card"},
            "schema_version": {"type": "string", "enum": [DEFAULT_SCHEMA]},
            "work_product": {"type": "string", "enum": VALUES["work_product"]},
            "clear_and_convenient": {"type": "string", "enum": VALUES["clear_and_convenient"]},
            "hindered": {"type": "array", "items": {"type": "string", "enum": VALUES["hindered"]},
                         "minItems": 1, "uniqueItems": True},
            "conditions": {"type": "object", "additionalProperties": False, "required": list(CONDITIONS),
                           "properties": {c: {"type": "boolean"} for c in CONDITIONS}},
            "assistant_messages": {"type": "integer", "minimum": 0, "maximum": MAX_ASSISTANT_MESSAGES},
        },
    },
}

REJECTED = "outcome not recorded: the arguments do not match the record_outcome schema"
UNKNOWN_LABEL = "outcome not recorded: unknown or expired label"
DUPLICATE = "outcome not recorded: an outcome for this label already exists"


def day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def label_hash(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def release_or_unknown(release_id) -> str:
    """The upstream release id if it has the expected form, otherwise "unknown": never a free client string."""
    return release_id if isinstance(release_id, str) and RELEASE_ID.fullmatch(release_id) else "unknown"


def split_criteria(version):
    """Expand the version pinned at issuance for both independent readers."""
    if version == SPLIT["criteria_version"]:
        return SPLIT
    changes = SCHEMA["split_assessment_revisions"].get(version)
    if not changes:
        raise ValueError("Unsupported assessment criteria")
    criteria = deepcopy(split_criteria(changes.get("extends", SPLIT["criteria_version"])))
    criteria["criteria_version"] = version
    if changes.get("require_prior_sign"):
        criteria["require_prior_sign"] = True
    for name in criteria["fields"]:
        if name in changes:
            criteria["fields"][name]["criterion"] += " " + changes[name]
    return criteria


def assessment_fields(version):
    if version == DEFAULT_SCHEMA:
        return {}
    if version == SPLIT["schema_version"]:
        return SPLIT["fields"]
    raise ValueError("Unsupported outcome schema version")


def outcome_problem(args, version=DEFAULT_SCHEMA) -> str | None:
    """A category of what is wrong with record_outcome arguments, or None. Never echoes values."""
    fields = assessment_fields(version)
    if not isinstance(args, dict) or set(args) != ASSISTANT_FIELDS | set(fields):
        return "field set"
    if not isinstance(args["label"], str) or args["schema_version"] != version:
        return "label or schema version"
    for name, spec in fields.items():
        if args[name] not in spec["values"]:
            return "assessment value"
    if args["work_product"] not in VALUES["work_product"]:
        return "work_product value"
    if args["clear_and_convenient"] not in VALUES["clear_and_convenient"]:
        return "clear_and_convenient value"
    hindered = args["hindered"]
    if (not isinstance(hindered, list) or not hindered or len(set(map(str, hindered))) != len(hindered)
            or any(h not in VALUES["hindered"] for h in hindered)
            or ("nothing" in hindered and len(hindered) > 1)):
        return "hindered value"
    conditions = args["conditions"]
    if (not isinstance(conditions, dict) or set(conditions) != set(CONDITIONS)
            or any(type(v) is not bool for v in conditions.values())):
        return "conditions"
    messages = args["assistant_messages"]
    if type(messages) is not int or not 0 <= messages <= MAX_ASSISTANT_MESSAGES:
        return "assistant_messages"
    return None


@dataclass
class Registry:
    records_path: Path
    rules_version: str
    verify_every: int = 5
    label_ttl_seconds: int = 24 * 3600
    page_ttl_seconds: int = 72 * 3600
    schema_version: str = DEFAULT_SCHEMA
    criteria_version: str | None = None
    _issued: dict = field(default_factory=dict)       # label hash -> (expiry, issuance record)
    _outcomes: set = field(default_factory=set)       # label hashes with an outcome (purged with the label)
    _page_codes: dict = field(default_factory=dict)   # code hash -> (expiry, label hash), until redeemed
    _page_tokens: dict = field(default_factory=dict)  # token hash -> (expiry, label hash), until answered
    _count: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        # The stand selects one contract before issuance. The caller cannot switch versions.
        self.assessments = assessment_fields(self.schema_version)
        baseline = SPLIT["criteria_version"] if self.assessments else SCHEMA["criteria"]["version"]
        if self.criteria_version is None:
            self.criteria_version = baseline
        if not self.assessments and self.criteria_version != baseline:
            raise ValueError("Unexpected criteria for legacy schema")
        self.tool_definition = deepcopy(TOOL_DEFINITION)
        if self.assessments:
            criteria = split_criteria(self.criteria_version)
            self.tool_definition["description"] += " " + criteria["independence"]
            schema = self.tool_definition["inputSchema"]
            schema["properties"]["schema_version"]["enum"] = [self.schema_version]
            for name, spec in criteria["fields"].items():
                schema["required"].append(name)
                schema["properties"][name] = {
                    "type": "string", "enum": spec["values"], "description": spec["criterion"]}

    def _purge(self, now: float) -> None:
        """Drop expired labels, page codes and form tokens (called with the lock held)."""
        for key in [k for k, (expiry, _) in self._issued.items() if expiry < now]:
            del self._issued[key]
            self._outcomes.discard(key)
        for store in (self._page_codes, self._page_tokens):
            for key in [k for k, (expiry, _) in store.items() if expiry < now]:
                del store[key]

    def _write(self, record: dict) -> None:
        with self.records_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def issue(self, method_id: str, release_id, text: str, text_variant: str) -> dict:
        """Make an issuance for a delivered card text; returns what the AI is given."""
        if text_variant not in TEXT_VARIANTS:
            raise ValueError("unknown text variant")
        label = secrets.token_urlsafe(18)
        with self._lock:
            self._purge(time.time())
            self._count += 1
            in_sample = self.verify_every > 0 and self._count % self.verify_every == 0
            record = {"type": "issuance", "label_hash": label_hash(label), "method_id": method_id,
                      "release_id": release_or_unknown(release_id),
                      "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                      "text_variant": text_variant, "rules_version": self.rules_version,
                      "questionnaire_version": SCHEMA["questionnaire"]["version"],
                      "criteria_version": self.criteria_version,
                      "in_verification_sample": in_sample, "issue_day": day()}
            self._issued[record["label_hash"]] = (time.time() + self.label_ttl_seconds, record)
            self._write(record)
        return {"label": label, "questionnaire_version": record["questionnaire_version"],
                "criteria_version": record["criteria_version"]}

    def record_outcome(self, args) -> tuple[bool, str, str | None]:
        """(accepted, message, page code for a sampled issuance or None). The code is made here, so the AI
        learns about the sample only after the outcome is recorded; only its hash is kept, until it expires."""
        problem = outcome_problem(args, self.schema_version)
        if problem is not None:
            return False, f"{REJECTED} ({problem})", None
        key = label_hash(args["label"])
        now = time.time()
        with self._lock:
            self._purge(now)
            issued = self._issued.get(key)
            if issued is None:
                return False, UNKNOWN_LABEL, None
            if key in self._outcomes:
                return False, DUPLICATE, None
            self._outcomes.add(key)
            self._write({"type": "outcome", "label_hash": key, "schema_version": args["schema_version"],
                         **{name: args[name] for name in self.assessments},
                         "work_product": args["work_product"],
                         "clear_and_convenient": args["clear_and_convenient"],
                         "hindered": sorted(args["hindered"]), "conditions": dict(args["conditions"]),
                         "assistant_messages": args["assistant_messages"], "received_day": day()})
            code = None
            if issued[1]["in_verification_sample"]:
                code = secrets.token_urlsafe(18)
                self._page_codes[label_hash(code)] = (now + self.page_ttl_seconds, key)
        return True, "outcome recorded", code

    def redeem_page_code(self, code: str) -> str | None:
        """Open the verification page: the one-time code is spent, a form token is returned."""
        now = time.time()
        with self._lock:
            self._purge(now)
            entry = self._page_codes.pop(label_hash(code), None)
            if entry is None:
                return None
            key = entry[1]
            token = secrets.token_urlsafe(18)
            self._page_tokens[label_hash(token)] = (now + self.page_ttl_seconds, key)
            self._write({"type": "page_opened", "label_hash": key, "open_day": day()})
        return token

    def page_answer(self, token: str, work_product: str, clear_and_convenient: str) -> bool:
        if (work_product not in VALUES["work_product"]
                or clear_and_convenient not in VALUES["clear_and_convenient"]):
            return False
        with self._lock:
            self._purge(time.time())
            entry = self._page_tokens.pop(label_hash(token), None)
            if entry is None:
                return False
            self._write({"type": "page_answer", "label_hash": entry[1], "work_product": work_product,
                         "clear_and_convenient": clear_and_convenient, "answer_day": day()})
        return True


PAGE_FORM = """<!doctype html><html><head><meta charset="utf-8"><title>Method Library: your answer</title></head>
<body><form method="post" action="/verify">
<input type="hidden" name="token" value="{token}">
<p>{q1}</p>{wp}
<p>{q2}</p>{cc}
<p><button type="submit">Send</button></p>
<p>Your answer is saved without the conversation text and without your name.</p>
</form></body></html>"""


def page_form(token: str) -> str:
    def radios(name):
        return "".join(f'<label><input type="radio" name="{name}" value="{v}" required> {v}</label> '
                       for v in VALUES[name])
    questions = SCHEMA["questionnaire"]["questions"]
    return PAGE_FORM.format(token=token, q1=questions["work_product"], wp=radios("work_product"),
                            q2=questions["clear_and_convenient"], cc=radios("clear_and_convenient"))
