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
  the phrase is missing, so a changed live text cannot silently leave the old wording.

Usage: python3 card_proxy.py <port> <method_id|-> <card_path|-> [--markdown-in-structured]
       [--search-order id1,id2,...] [--fit-fields] [--inject] [--instruction-patch <file>]
"""
import hashlib
import json
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

UPSTREAM = "https://lib.aisystant.ai/mcp"
PORT, METHOD_ID, CARD_ARG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
MARKDOWN_IN_STRUCTURED = "--markdown-in-structured" in sys.argv[4:]
def option_value(flag: str):
    """Value that follows <flag> among the optional arguments, or None."""
    return next((sys.argv[i + 1] for i, arg in enumerate(sys.argv[4:-1], start=4) if arg == flag), None)


SEARCH_ORDER_ARG = option_value("--search-order")
SEARCH_ORDER = SEARCH_ORDER_ARG.split(",") if SEARCH_ORDER_ARG else []
FIT_FIELDS = "--fit-fields" in sys.argv[4:]
# A card that is not in the live release yet: search shows it first, read returns the draft.
INJECT = "--inject" in sys.argv[4:]
PATCH_ARG = option_value("--instruction-patch")
INSTRUCTION_PATCH = json.loads(Path(PATCH_ARG).read_text(encoding="utf-8")) if PATCH_ARG else None
FIT_FIELD_NAMES = ("use_when", "do_not_use_when")
_fit_cache: dict = {}
CARD_TEXT = None if CARD_ARG == "-" else Path(CARD_ARG).read_text(encoding="utf-8")
CARD_SHA = CARD_TEXT and hashlib.sha256(CARD_TEXT.encode("utf-8")).hexdigest()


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
            "summary": header["summary"], "source_url": header["origin"]["url"], **DRAFT_FIT_FIELDS}


def with_injected_draft(results: list) -> list:
    if any(r.get("method_id") == METHOD_ID for r in results):
        return results
    return [draft_summary(), *results]


def patch_search(request: dict, reply: dict) -> dict:
    result = tool_call(request, reply, "search")
    if result is None or not (SEARCH_ORDER or FIT_FIELDS or DRAFT_FIT_FIELDS):
        return reply
    body = json.loads(result["content"][0]["text"])

    def rewrite(results: list) -> list:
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


def injected_read(request: dict, reply: dict) -> dict:
    """The upstream does not know a card that is not released yet: answer its read from the draft."""
    params = request.get("params") or {}
    args = params.get("arguments") or {}
    if not (INJECT and request.get("method") == "tools/call" and params.get("name") == "read"
            and args.get("method_id") == METHOD_ID):
        return reply
    print(f"injected read {METHOD_ID} sha256 {CARD_SHA[:12]}", file=sys.stderr, flush=True)
    return {"jsonrpc": "2.0", "id": request.get("id"), "result": {
        "content": [{"type": "text", "text": CARD_TEXT}],
        "structuredContent": {"kind": "card", "method_id": METHOD_ID, "release_id": args.get("release_id"),
                              "markdown": CARD_TEXT, "sha256": CARD_SHA}}}


def patch_read(request: dict, reply: dict) -> dict:
    result = tool_call(request, reply, "read")
    if result is None:
        return reply
    params = request.get("params") or {}
    structured = result.setdefault("structuredContent", {})
    if CARD_TEXT is not None and (params.get("arguments") or {}).get("method_id") == METHOD_ID:
        result["content"] = [{"type": "text", "text": CARD_TEXT}]
        structured["sha256"] = CARD_SHA
        if "markdown" in structured:
            structured["markdown"] = CARD_TEXT
    if MARKDOWN_IN_STRUCTURED:
        structured["markdown"] = result["content"][0]["text"]
    print(f"patched read {structured.get('method_id')} sha256 {structured['sha256'][:12]} "
          f"markdown_in_structured={MARKDOWN_IN_STRUCTURED}", file=sys.stderr, flush=True)
    return reply


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        request = json.loads(body)
        raw_reply = forward(body)
        if not raw_reply.strip():  # notifications get an empty 202 upstream
            self.send_response(202)
            self.end_headers()
            return
        reply = json.loads(raw_reply)
        reply = patch_texts(request, patch_search(request, patch_read(request, injected_read(request, reply))))
        reply = json.dumps(reply).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"proxy on 127.0.0.1:{PORT}, {METHOD_ID} -> {CARD_ARG} ({CARD_SHA and CARD_SHA[:12]}), "
          f"markdown_in_structured={MARKDOWN_IN_STRUCTURED}, search_order={SEARCH_ORDER}, "
          f"fit_fields={FIT_FIELDS}, instruction_patch={PATCH_ARG}",
          file=sys.stderr, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
