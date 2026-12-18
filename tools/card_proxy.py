"""Local MCP proxy for a pre-merge card trial or a fixed candidate order.

Forwards every JSON-RPC request to the live Method Library MCP unchanged, except:
- `read` of <method_id>: its Markdown and sha256 are replaced with a local card file
  (pass "-" as card_path to keep the live card). Since method-library #15 the server
  also returns the Markdown in structuredContent.markdown, which is the part Claude
  Code shows the model; the proxy replaces it there too;
- with --markdown-in-structured, the card Markdown is copied into
  structuredContent.markdown even if the server does not send it (servers before #15);
- with --search-order id1,id2,..., `search` results are reordered: the listed ids
  first in that order, the rest after in server order. Used to reproduce a ranking
  the live release no longer gives (find-method acceptance case R2);
- with --fit-fields, every `search` result gets the card's `use_when` and `do_not_use_when`
  lists, taken from the header of that card in the same release (server draft 0.3, part 9);
- with a substituted card, its `search` results always carry the draft's own `use_when` and
  `do_not_use_when` (the live server sends the published ones since method-library #20);
- with --inject, a substituted card that the live release does not have yet is shown first in
  every `search` result and its `read` is answered from the draft file;
- with --instruction-patch <file>, a JSON file {"old": ..., "new": ...}: the phrase "old" is
  replaced by "new" in the server instructions (initialize) and in every tool description
  that contains it (tools/list). The proxy refuses to start serving a patched initialize if
  the phrase is missing, so a changed live text cannot silently leave the old wording;
- with --records <file.jsonl>, conversation outcomes are recorded (decision record F31, WP-608;
  tools/outcome_registry.py): every successful `read` makes an issuance (random label for the AI,
  only its hash kept) and the proxy adds the tool `record_outcome` and a verification page
  (GET /verify/<one-time code>). The page link is given only in the record_outcome reply, so the AI does
  not know at read time whether the conversation is in the verification sample. No rate limiting here:
  the stand listens on 127.0.0.1 only; the live server limits in memory without storing addresses (F32). --original <file> gives the author's original text of the same
  method; --variant card|original|random chooses which text an issuance delivers (random uses
  --seed); --verify-every k puts every k-th issuance into the verification sample;
  --label-ttl-hours sets how long a label is valid; --rules-version names the leading rules
  (default: the patch file name). Reads by the stand itself (User-Agent method-library-stand/1)
  make no issuance and get the text of the latest issuance of that method.

- with --hide id1,id2,..., those cards are treated as removed from the release: dropped from every
  `search` result, and their `read` answers not_found as the live server does; "*" hides every card;
- with --cards-dir <dir>, the released text of every card that has <dir>/<method_id>/METHOD.md is
  replaced with that file, in `read` and in the conditions and summary shown by `search`.

Usage: python3 card_proxy.py <port> <method_id|-> <card_path|-> [--markdown-in-structured]
       [--search-order id1,id2,...] [--hide id1,id2,...|*] [--cards-dir <dir>] [--fit-fields] [--inject] [--instruction-patch <file>]
       [--records <file>] [--original <file>] [--variant card|original|random] [--seed N]
       [--verify-every K] [--label-ttl-hours H] [--rules-version NAME]
"""
import hashlib
import json
import random
import sys
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from outcome_registry import SCHEMA, TOOL_NAME, Registry, page_form

UPSTREAM = "https://open.aisystant.com/mcp"
PORT, METHOD_ID, CARD_ARG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
MARKDOWN_IN_STRUCTURED = "--markdown-in-structured" in sys.argv[4:]
def option_value(flag: str):
    """Value that follows <flag> among the optional arguments, or None."""
    return next((sys.argv[i + 1] for i, arg in enumerate(sys.argv[4:-1], start=4) if arg == flag), None)


SEARCH_ORDER_ARG = option_value("--search-order")
SEARCH_ORDER = SEARCH_ORDER_ARG.split(",") if SEARCH_ORDER_ARG else []
FIT_FIELDS = "--fit-fields" in sys.argv[4:]
# Cards treated as removed from the release: dropped from search, read answers not_found as the live server does.
HIDE_ARG = option_value("--hide")
HIDE = set(HIDE_ARG.split(",")) if HIDE_ARG else set()
# Several cards at once: <dir>/<method_id>/METHOD.md replaces the released text of that card.
CARDS_DIR_ARG = option_value("--cards-dir")
CARDS = ({p.parent.name: p.read_text(encoding="utf-8") for p in Path(CARDS_DIR_ARG).glob("*/METHOD.md")}
         if CARDS_DIR_ARG else {})
if CARDS_DIR_ARG and not CARDS:
    sys.exit(f"--cards-dir {CARDS_DIR_ARG}: no <method_id>/METHOD.md in it")
# A card that is not in the live release yet: search shows it first, read returns the draft.
INJECT = "--inject" in sys.argv[4:]
PATCH_ARG = option_value("--instruction-patch")
INSTRUCTION_PATCH = json.loads(Path(PATCH_ARG).read_text(encoding="utf-8")) if PATCH_ARG else None
FIT_FIELD_NAMES = ("use_when", "do_not_use_when")
_fit_cache: dict = {}
CARD_TEXT = None if CARD_ARG == "-" else Path(CARD_ARG).read_text(encoding="utf-8")
CARD_SHA = CARD_TEXT and hashlib.sha256(CARD_TEXT.encode("utf-8")).hexdigest()
ORIGINAL_ARG = option_value("--original")
TEXTS = {"card": CARD_TEXT, "original": Path(ORIGINAL_ARG).read_text(encoding="utf-8") if ORIGINAL_ARG else None}
VARIANT = option_value("--variant") or "card"
if VARIANT not in ("card", "original", "random") or (VARIANT != "card" and TEXTS["original"] is None):
    sys.exit("--variant original|random needs --original <file>")
RANDOM = random.Random(int(option_value("--seed") or 0))
RECORDS_ARG = option_value("--records")
REGISTRY = RECORDS_ARG and Registry(
    records_path=Path(RECORDS_ARG),
    criteria_version=(INSTRUCTION_PATCH or {}).get("outcome_criteria_version"),
    schema_version=(INSTRUCTION_PATCH or {}).get("outcome_schema_version", SCHEMA["schema_version"]),
    rules_version=option_value("--rules-version") or (Path(PATCH_ARG).stem if PATCH_ARG else "live"),
    verify_every=int(option_value("--verify-every") or 5),
    label_ttl_seconds=int(float(option_value("--label-ttl-hours") or 24) * 3600))
STAND_USER_AGENT = "method-library-stand/1"
_last_variant: dict = {}  # method id -> variant of its latest issuance, for the stand's reference reads


def choose_variant(method_id: str, stand_read: bool) -> str:
    """Which text this read delivers: the server assigns it; the AI cannot choose or change it."""
    if method_id != METHOD_ID or CARD_TEXT is None:
        return "card"
    if stand_read:
        return _last_variant.get(method_id, "card")
    variant = RANDOM.choice(("card", "original")) if VARIANT == "random" else VARIANT
    _last_variant[method_id] = variant
    return variant


def forward(body: bytes) -> bytes:
    req = urllib.request.Request(UPSTREAM, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "method-library-stand-proxy/1"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read().decode("utf-8")
    data_lines = [ln[5:].strip() for ln in raw.splitlines() if ln.startswith("data:")]
    return (data_lines[-1] if data_lines else raw).encode("utf-8")


def tool_call(request: dict, reply: dict, name: str):
    """The result of a successful tools/call <name>, or None for any other message."""
    params = request.get("params") or {}
    if request.get("method") != "tools/call" or params.get("name") != name:
        return None
    result = reply.get("result") or {}
    return None if result.get("isError") else result


def ordered(results: list) -> list:
    rank = {method_id: i for i, method_id in enumerate(SEARCH_ORDER)}
    return sorted(results, key=lambda r: rank.get(r.get("method_id"), len(rank)))


def header_fit_fields(markdown: str, where: str) -> dict:
    """use_when / do_not_use_when from the JSON header of a card's Markdown."""
    header = json.loads(markdown.split("\n---", 1)[0].strip().lstrip("-"))
    missing = [name for name in FIT_FIELD_NAMES if not header.get(name)]
    if missing:
        raise ValueError(f"card {where} has no {missing}")
    return {name: header[name] for name in FIT_FIELD_NAMES}


def card_fit_fields(method_id: str, release_id: str) -> dict:
    """use_when / do_not_use_when from the header of a card, read upstream once per release."""
    key = (method_id, release_id)
    if key not in _fit_cache:
        request = {"jsonrpc": "2.0", "id": "fit", "method": "tools/call",
                   "params": {"name": "read", "arguments": {"method_id": method_id, "release_id": release_id}}}
        reply = json.loads(forward(json.dumps(request).encode("utf-8")))
        markdown = reply["result"]["structuredContent"]["markdown"]
        _fit_cache[key] = header_fit_fields(markdown, f"{method_id} in release {release_id}")
    return _fit_cache[key]


# The substituted card's own criteria. Since method-library #20 the live server returns
# use_when / do_not_use_when in every search result, so without this a draft that changes
# them would be shown to the model with the published ones.
DRAFT_FIT_FIELDS = CARD_TEXT and header_fit_fields(CARD_TEXT, f"draft {CARD_ARG}")


def with_fit_fields(results: list, release_id: str) -> list:
    return [{**r, **card_fit_fields(r["method_id"], release_id)} for r in results]


def with_draft_fit_fields(results: list) -> list:
    return [{**r, **DRAFT_FIT_FIELDS} if r.get("method_id") == METHOD_ID else r for r in results]


def draft_summary() -> dict:
    """A search result for the draft card, built from its header the way the server builds one."""
    header = json.loads(CARD_TEXT.split("\n---", 1)[0].strip().lstrip("-"))
    return {"method_id": METHOD_ID, "name": header["name"], "title": header["title"],
            "summary": header["summary"], "source_url": header.get("origin", {}).get("url"), **DRAFT_FIT_FIELDS}


def with_injected_draft(results: list) -> list:
    if any(r.get("method_id") == METHOD_ID for r in results):
        return results
    return [draft_summary(), *results]


def is_hidden(method_id) -> bool:
    """--hide "*" empties the library."""
    return "*" in HIDE or method_id in HIDE


def with_card_header(result: dict) -> dict:
    """A search result of a card from --cards-dir carries that card's own summary and conditions."""
    text = CARDS.get(result.get("method_id"))
    if text is None:
        return result
    header = json.loads(text.split("\n---", 1)[0].strip().lstrip("-"))
    return {**result, "summary": header["summary"], **header_fit_fields(text, result["method_id"])}


def patch_search(request: dict, reply: dict) -> dict:
    result = tool_call(request, reply, "search")
    if result is None or not (SEARCH_ORDER or FIT_FIELDS or DRAFT_FIT_FIELDS or HIDE or CARDS):
        return reply
    body = json.loads(result["content"][0]["text"])

    def rewrite(results: list) -> list:
        results = [with_card_header(r) for r in results if not is_hidden(r.get("method_id"))]
        results = with_injected_draft(results) if INJECT else results
        results = ordered(results)
        results = with_fit_fields(results, body["release_id"]) if FIT_FIELDS else results
        return with_draft_fit_fields(results) if DRAFT_FIT_FIELDS else results

    body["results"] = rewrite(body["results"])
    result["content"] = [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}]
    if "results" in (result.get("structuredContent") or {}):
        result["structuredContent"]["results"] = rewrite(result["structuredContent"]["results"])
    print(f"patched search: {[r['method_id'] for r in body['results']]} fit_fields={FIT_FIELDS} "
          f"draft_fit_fields={bool(DRAFT_FIT_FIELDS)}", file=sys.stderr, flush=True)
    return reply


def replace_phrase(text: str, where: str) -> str:
    old, new = INSTRUCTION_PATCH["old"], INSTRUCTION_PATCH["new"]
    if old not in text:
        raise ValueError(f"instruction patch: phrase not found in {where}")
    return text.replace(old, new)


def patch_texts(request: dict, reply: dict) -> dict:
    """Server draft text: the patched phrase in the instructions and in tool descriptions."""
    if INSTRUCTION_PATCH is None or "result" not in reply:
        return reply
    result = reply["result"]
    if request.get("method") == "initialize":
        result["instructions"] = replace_phrase(result["instructions"], "instructions")
        print("patched instructions", file=sys.stderr, flush=True)
    elif request.get("method") == "tools/list":
        for tool in result["tools"]:
            if INSTRUCTION_PATCH["old"] in tool.get("description", ""):
                tool["description"] = replace_phrase(tool["description"], f"tool {tool['name']}")
                print(f"patched description of {tool['name']}", file=sys.stderr, flush=True)
    return reply


def is_injected_read(request: dict) -> bool:
    params = request.get("params") or {}
    return (INJECT and request.get("method") == "tools/call" and params.get("name") == "read"
            and (params.get("arguments") or {}).get("method_id") == METHOD_ID)


def injected_read(request: dict, text: str) -> dict:
    """The upstream does not know a card that is not released yet: answer its read from the draft."""
    text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    print(f"injected read {METHOD_ID} sha256 {text_sha[:12]}", file=sys.stderr, flush=True)
    return {"jsonrpc": "2.0", "id": request.get("id"), "result": {
        "content": [{"type": "text", "text": text}],
        "structuredContent": {"kind": "card", "method_id": METHOD_ID, "release_id": "draft",
                              "markdown": text, "sha256": text_sha}}}


def patch_read(request: dict, reply: dict, text) -> dict:
    result = tool_call(request, reply, "read")
    if result is None:
        return reply
    params = request.get("params") or {}
    structured = result.setdefault("structuredContent", {})
    method_id = (params.get("arguments") or {}).get("method_id")
    text = CARDS.get(method_id, text if method_id == METHOD_ID else None)
    if text is not None:
        result["content"] = [{"type": "text", "text": text}]
        structured["sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if "markdown" in structured:
            structured["markdown"] = text
    if MARKDOWN_IN_STRUCTURED:
        structured["markdown"] = result["content"][0]["text"]
    print(f"patched read {structured.get('method_id')} sha256 {structured['sha256'][:12]} "
          f"markdown_in_structured={MARKDOWN_IN_STRUCTURED}", file=sys.stderr, flush=True)
    return reply


OUTCOME_BLOCK_PREFIX = "[Outcome recording]"


def hidden_read(request: dict) -> dict:
    """The live server's answer to a read of a method_id the release does not have."""
    error = {"error": {"code": "not_found",
                       "message": "No method with that exact method_id exists in the requested release."}}
    return {"jsonrpc": "2.0", "id": request.get("id"),
            "result": {"content": [{"type": "text", "text": json.dumps(error)}], "isError": True}}


def with_tool_definition(request: dict, reply: dict) -> dict:
    """Serve the stand's own record_outcome. Servers since 1.3.0 already list a tool of that name:
    it is replaced, so the model never sees two tools with one name."""
    if REGISTRY and request.get("method") == "tools/list" and "result" in reply:
        tools = [t for t in reply["result"]["tools"] if t.get("name") != REGISTRY.tool_definition["name"]]
        reply["result"]["tools"] = tools + [REGISTRY.tool_definition]
    return reply


def with_issuance(request: dict, reply: dict, variant: str) -> dict:
    """Attach an issuance to a successful read: the label the AI passes to record_outcome. The release id
    comes from the upstream reply ("draft" for an injected card), never from the AI's arguments; whether
    the issuance is in the verification sample is not told. The card text itself is left unchanged."""
    result = tool_call(request, reply, "read")
    if not REGISTRY or result is None:
        return reply
    structured = result.get("structuredContent") or {}
    text = structured.get("markdown") or result["content"][0]["text"]
    args = (request.get("params") or {}).get("arguments") or {}
    given = REGISTRY.issue(structured.get("method_id") or args.get("method_id"),
                           structured.get("release_id"), text, variant)
    outcome = {"label": given["label"], "questionnaire_version": given["questionnaire_version"],
               "criteria_version": given["criteria_version"]}
    closing = ""
    if INSTRUCTION_PATCH and INSTRUCTION_PATCH.get("deliver_closing_message"):
        questionnaire = SCHEMA["questionnaire"]
        closing = "\n".join([questionnaire["saving_notice"], *questionnaire["questions"].values()])
        outcome["closing_message"] = closing
    result.setdefault("structuredContent", {})["outcome"] = outcome
    recording_note = f"{OUTCOME_BLOCK_PREFIX} label: {given['label']}"
    if closing:
        recording_note += "\nClosing message to show verbatim:\n" + closing
    result["content"].append({"type": "text", "text": recording_note})
    print(f"issuance {structured.get('method_id')} variant={variant}", file=sys.stderr, flush=True)
    return reply


def outcome_reply(request: dict, host: str) -> dict:
    ok, message, code = REGISTRY.record_outcome((request.get("params") or {}).get("arguments"))
    if code:
        message += (f". This conversation is in the verification sample: in your next message give the person "
                    f"this link, where they can answer the same two questions themselves: http://{host}/verify/{code}")
    print(f"record_outcome: {'accepted' if ok else 'rejected'}", file=sys.stderr, flush=True)
    return {"jsonrpc": "2.0", "id": request.get("id"),
            "result": {"content": [{"type": "text", "text": message}], "isError": not ok}}


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status: int, body: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        """Verification page: the one-time code is spent on opening; the form carries a token in its body."""
        code = self.path.removeprefix("/verify/") if REGISTRY and self.path.startswith("/verify/") else None
        token = code and REGISTRY.redeem_page_code(code)
        if not token:
            self.send_body(404, b"This link is not valid or has already been used.", "text/plain; charset=utf-8")
            return
        self.send_body(200, page_form(token).encode("utf-8"), "text/html; charset=utf-8")

    def page_post(self, body: bytes):
        form = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode("utf-8")).items()}
        ok = REGISTRY.page_answer(form.get("token", ""), form.get("work_product", ""),
                                  form.get("clear_and_convenient", ""))
        self.send_body(200 if ok else 400, b"Thank you." if ok else b"The answer was not saved.",
                       "text/plain; charset=utf-8")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if REGISTRY and self.path == "/verify":
            self.page_post(body)
            return
        request = json.loads(body)
        params = request.get("params") or {}
        if REGISTRY and request.get("method") == "tools/call" and params.get("name") == TOOL_NAME:
            host = self.headers.get("Host", f"127.0.0.1:{PORT}")
            self.send_body(200, json.dumps(outcome_reply(request, host)).encode("utf-8"), "application/json")
            return
        stand_read = self.headers.get("User-Agent") == STAND_USER_AGENT
        is_read = request.get("method") == "tools/call" and params.get("name") == "read"
        variant = choose_variant((params.get("arguments") or {}).get("method_id"), stand_read) if is_read else "card"
        if is_read and is_hidden((params.get("arguments") or {}).get("method_id")):
            self.send_body(200, json.dumps(hidden_read(request)).encode("utf-8"), "application/json")
            return
        if is_injected_read(request):
            reply = injected_read(request, TEXTS[variant])
        else:
            raw_reply = forward(body)
            if not raw_reply.strip():  # notifications get an empty 202 upstream
                self.send_response(202)
                self.end_headers()
                return
            reply = patch_read(request, json.loads(raw_reply), TEXTS[variant])
        reply = with_tool_definition(request, patch_texts(request, patch_search(request, reply)))
        if not stand_read:
            reply = with_issuance(request, reply, variant)
        self.send_body(200, json.dumps(reply).encode("utf-8"), "application/json")

    def log_message(self, *args):
        pass  # no access log: request lines would carry verification codes


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"proxy on 127.0.0.1:{PORT}, {METHOD_ID} -> {CARD_ARG} ({CARD_SHA and CARD_SHA[:12]}), "
          f"markdown_in_structured={MARKDOWN_IN_STRUCTURED}, search_order={SEARCH_ORDER}, "
          f"fit_fields={FIT_FIELDS}, instruction_patch={PATCH_ARG}",
          file=sys.stderr, flush=True)
    server.serve_forever()
