"""Manual stand: Tester <-> tested Claude Code (with Open MCP) <-> Evaluator.

Usage: python3 run_scenario.py <scenario_id|all> [--repeats N] [--tag TAG]
Writes runs/<YYYY-MM-DD>/<scenario_id>-<TAG>-r<i>.json per run (transcript, tool calls,
verdict, versions) and runs/<YYYY-MM-DD>/summary-<TAG>.json with pass share and the three
counters per scenario. A run that fails is retried once; if it fails again it is reported
as a failure and left out of the share.

Every claude process runs in a fresh empty temporary directory outside this
repository, so no project CLAUDE.md or settings reach the Tester, the tested
object or the Evaluator.

Environment:
  OPENROUTER_API_KEY   required; pays for the Tester and the Evaluator (set by run_stand.sh)
  STAND_OBJECT_AUTH    how the tested Claude Code authenticates: "subscription" (default, the
                       local Claude login; no ANTHROPIC_* variable reaches the process) or
                       "openrouter" (OpenRouter's Anthropic-compatible endpoint)
  STAND_OBJECT_MODEL   model of the tested object; default "sonnet" (subscription) or
                       "anthropic/claude-sonnet-4.6" (openrouter)
  STAND_JUDGE_MODEL    model of the Tester and the Evaluator
  STAND_MCP_URL        MCP endpoint the tested object connects to instead of the one in
                       mcp.json (e.g. a local tools/card_proxy.py)
  STAND_OBJECT_CLIENT  "claude" (default, Claude Code) or "codex" (Codex CLI with the local
                       ChatGPT login, a GPT model). Codex runs with a fresh CODEX_HOME that holds
                       only a link to ~/.codex/auth.json, so no user config, AGENTS.md, memories or
                       account connectors reach it; built-in tools are switched off as far as Codex
                       allows (code mode stays on: Codex calls MCP tools through it). With codex,
                       STAND_OBJECT_MODEL is passed as -m only when set (else the Codex default).
  STAND_CODEX_SERVER_INSTRUCTIONS  "1": pass the MCP server instructions to Codex as developer
                       instructions (Codex itself does not hand them to the model), to separate the
                       client from the model.
  STAND_OUTCOME_LOG    JSONL file where tools/card_proxy.py --records writes outcome records; the
                       records appended during a run are stored in its record as "outcome_records"
                       (decision record F31, WP-608). Check them with tools/check_outcomes.py.
  STAND_OBJECT_KNOWLEDGE  "1": the tested Claude Code may also call the library's knowledge__search
                       and knowledge__get_document (authors' texts), for a card that reads them.
  STAND_EVALUATOR      "criteria" (default): the scenario's own criteria, prompts/evaluator.md.
                       "quality": the fixed leading-quality characteristics (floor P0 and Q1-Q7,
                       Q1 = the person leaves with a work product), prompts/evaluator-quality.md;
                       scenario criteria are not used.

Every run also records stand-computed `metrics` (assistant messages, words per message, questions
per message, a time estimate at the start, whether the Tester quit). In quality mode, or when the
scenario has a `persona`, the Tester plays that persona (mastery, patience, mode; DEFAULT_PERSONA
when the scenario has none) and sees the word count of each assistant reply.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKDIR = Path(tempfile.mkdtemp(prefix="method-library-stand-"))
DEFAULT_TESTER_TURNS = 15  # a scenario may set its own max_tester_turns
END_MARK = "TEST OVER"
PASS = "pass"

# Records are published in an English-only repository. The library sends some fields in
# Russian too (for example the "ru" title of a card in search results), so before a record
# is written, "ru" fields are dropped and any other non-English run is replaced by a marker.
# The Evaluator still sees the unchanged conversation; only the stored copy is cleaned.
RU_FIELD = re.compile(r',?\s*\\?"ru\\?"\s*:\s*\\?"(?:[^"\\]|\\.)*?\\?"')
NON_ENGLISH = re.compile("[" + chr(0x0400) + "-" + chr(0x052F) + "]+(?:[\\s,.;:!?()'-]+[" + chr(0x0400) + "-" + chr(0x052F) + "]+)*")
NON_ENGLISH_MARK = "[non-English text removed]"


def english_only(value, removed):
    """Copy of a record with "ru" fields dropped and other non-English runs marked.

    removed is a one-item list that counts the changes, so a record shows how much was cut.
    """
    if isinstance(value, dict):
        return {english_only(k, removed): english_only(v, removed) for k, v in value.items() if k != "ru"}
    if isinstance(value, list):
        return [english_only(v, removed) for v in value]
    if isinstance(value, str):
        text, n_fields = RU_FIELD.subn(lambda m: m.group(0) if not NON_ENGLISH.search(m.group(0)) else "", value)
        text, n_runs = NON_ENGLISH.subn(NON_ENGLISH_MARK, text)
        removed[0] += n_fields + n_runs
        return text
    return value


def write_record(path, rec):
    removed = [0]
    clean = english_only(rec, removed)
    if removed[0]:
        clean["non_english_removed"] = removed[0]
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2))
BASE = ["claude", "-p", "--setting-sources", "project", "--strict-mcp-config"]

# One OpenRouter key pays for all three parties; it is read from the environment only.
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")
if not OPENROUTER_KEY:
    sys.exit("OPENROUTER_API_KEY is not set (see README, 'Key')")
JUDGE_MODEL = os.environ.get("STAND_JUDGE_MODEL", "openai/gpt-6.2-sol")      # Tester and Evaluator
OBJECT_CLIENT = os.environ.get("STAND_OBJECT_CLIENT", "claude")
if OBJECT_CLIENT not in ("claude", "codex"):
    sys.exit(f"STAND_OBJECT_CLIENT must be 'claude' or 'codex', got {OBJECT_CLIENT!r}")
OBJECT_AUTH = os.environ.get("STAND_OBJECT_AUTH", "subscription")
if OBJECT_AUTH not in ("subscription", "openrouter"):
    sys.exit(f"STAND_OBJECT_AUTH must be 'subscription' or 'openrouter', got {OBJECT_AUTH!r}")
if OBJECT_CLIENT == "codex":
    OBJECT_MODEL = os.environ.get("STAND_OBJECT_MODEL", "")
else:
    OBJECT_MODEL = os.environ.get(
        "STAND_OBJECT_MODEL", "sonnet" if OBJECT_AUTH == "subscription" else "anthropic/claude-sonnet-4.6")
EVALUATOR_MODE = os.environ.get("STAND_EVALUATOR", "criteria")
if EVALUATOR_MODE not in ("criteria", "quality", "modes"):
    sys.exit(f"STAND_EVALUATOR must be 'criteria', 'quality' or 'modes', got {EVALUATOR_MODE!r}")
EVALUATOR_FILE = {"criteria": "evaluator.md", "quality": "evaluator-quality.md",
                  "modes": "evaluator-modes.md"}[EVALUATOR_MODE]
TESTER_FILE = "tester-modes.md" if EVALUATOR_MODE == "modes" else "tester.md"
DEFAULT_PERSONA = {"mastery": "novice", "patience": "normal", "mode": "hint"}
QUALITY_KEYS = ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7")
MODES_KEYS = (
    "helped", "report", "next_products", "false_choice", "whole_matter",
    "together", "facts", "ease", "steering")
SCORED_KEYS = MODES_KEYS if EVALUATOR_MODE == "modes" else QUALITY_KEYS
LONG_MESSAGE_WORDS = 250
MCP_URL = os.environ.get("STAND_MCP_URL") or json.loads((HERE / "mcp.json").read_text())["mcpServers"]["lib"]["url"]


def build_object_env():
    """Environment of the tested claude process.

    Inherited ANTHROPIC_*, OPENROUTER_* and provider-switch variables are always dropped, so the
    auth mode is decided only here: nothing is added in subscription mode (the local Claude login
    is used); OpenRouter endpoint, token and model aliases are added in openrouter mode.
    """
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "OPENROUTER_", "CLAUDE_CODE_USE_"))}
    if OBJECT_AUTH == "openrouter":
        env.update({
            "ANTHROPIC_BASE_URL": "https://openrouter.ai/api",
            "ANTHROPIC_AUTH_TOKEN": OPENROUTER_KEY,
            "ANTHROPIC_API_KEY": "",
            "ANTHROPIC_DEFAULT_SONNET_MODEL": OBJECT_MODEL,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": OBJECT_MODEL,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": OBJECT_MODEL,
        })
    return env


def client_version():
    return subprocess.run([OBJECT_CLIENT, "--version"], capture_output=True, text=True, check=True).stdout.strip()


# Codex features switched off for the tested object: account connectors, plugins, browser and
# computer use, shell, web search, sub-agents and other built-ins. Code mode stays: Codex calls
# MCP tools through it, and switching it off leaves the model without the library.
CODEX_DISABLED_FEATURES = (
    "apps", "plugins", "remote_plugin", "plugin_sharing", "browser_use", "browser_use_external",
    "computer_use", "image_generation", "multi_agent", "goals", "shell_tool", "unified_exec",
    "view_image", "skill_search", "skill_mcp_dependency_install", "tool_suggest", "hooks",
    "tool_search_always_defer_mcp_tools", "in_app_browser", "in_app_local_automation", "sleep_tool")
CODEX_HOME = WORKDIR / "codex-home"
CODEX_SERVER_INSTRUCTIONS = os.environ.get("STAND_CODEX_SERVER_INSTRUCTIONS") == "1"
CODEX_WORK = WORKDIR / "codex-work"


def prepare_codex_home():
    """A CODEX_HOME holding only a link to the local ChatGPT login, nothing else of the user's."""
    auth = Path(os.environ.get("STAND_CODEX_AUTH", Path.home() / ".codex" / "auth.json"))
    if not auth.is_file():
        sys.exit(f"Codex login not found: {auth} (log in with `codex login` or set STAND_CODEX_AUTH)")
    CODEX_HOME.mkdir()
    CODEX_WORK.mkdir()
    (CODEX_HOME / "auth.json").symlink_to(auth)


OBJECT_ENV = build_object_env()
CLIENT_VERSION = client_version()
if OBJECT_CLIENT == "codex":
    prepare_codex_home()
    OBJECT_ENV = {k: v for k, v in OBJECT_ENV.items() if not k.startswith(("OPENAI_", "CODEX_"))}
    OBJECT_ENV["CODEX_HOME"] = str(CODEX_HOME)
# The tested object's MCP config: the endpoint of mcp.json, possibly replaced by STAND_MCP_URL.
(WORKDIR / "mcp.json").write_text(json.dumps({"mcpServers": {"lib": {"type": "http", "url": MCP_URL}}}))


def run_claude(args, prompt, timeout=600):
    proc = subprocess.run(BASE + args + [prompt], cwd=WORKDIR, capture_output=True,
                          text=True, timeout=timeout, env=OBJECT_ENV)
    if proc.returncode != 0:
        raise RuntimeError(f"claude exited {proc.returncode}: {proc.stderr[-500:]}")
    return proc.stdout


def ask_agent(system_prompt, history, user_text):
    """Text-only agent (Tester or Evaluator) through the OpenRouter chat API.

    `history` is the list of earlier user/assistant messages and is extended in place.
    """
    history.append({"role": "user", "content": user_text})
    body = json.dumps({"model": JUDGE_MODEL,
                       "messages": [{"role": "system", "content": system_prompt}] + history}).encode()
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions", data=body,
        headers={"Authorization": f"Bearer {OPENROUTER_KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        text = json.loads(resp.read())["choices"][0]["message"]["content"].strip()
    history.append({"role": "assistant", "content": text})
    return text


OUTCOME_BLOCK_PREFIX = "[Outcome recording]"  # the issuance block tools/card_proxy.py adds to a read


def _result_text(content):
    """Text of a tool result without the proxy's outcome-recording block (not part of the card)."""
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content
                   if isinstance(b, dict) and not b.get("text", "").startswith(OUTCOME_BLOCK_PREFIX))


def _result_ids(content):
    """Pull release_id and card sha256 out of a tool result (text blocks holding JSON)."""
    text = _result_text(content)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    ids = {}
    if isinstance(data, dict):
        if data.get("release_id"):
            ids["release_id"] = data["release_id"]
        if data.get("sha256"):
            ids["card_sha256"] = data["sha256"]
    return ids


def _delivered_card(content):
    """What the tested model actually received from a read call: length and hash of the card text.

    Claude Code passes the tool result to the model as these text blocks. The card text is either
    the whole text (server puts the markdown in `content`) or the `markdown` field of a JSON text.
    """
    text = _result_text(content)
    card = text
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict):
        card = data.get("markdown") or ""
    return {"delivered_chars": len(text),
            "delivered_card_sha256": hashlib.sha256(card.encode("utf-8")).hexdigest() if card else None,
            "model_requirement": _card_model_requirement(card)}


def _card_model_requirement(card):
    """The card header's model_requirement, or None when the card has none or no JSON header."""
    head = card.split("\n---", 1)[0].strip().lstrip("-").strip()
    try:
        header = json.loads(head)
    except json.JSONDecodeError:
        return None
    req = header.get("model_requirement") if isinstance(header, dict) else None
    return req if isinstance(req, dict) else None


OBJECT_TOOLS = "mcp__lib__search mcp__lib__read mcp__lib__record_outcome" + (
    " mcp__lib__knowledge__search mcp__lib__knowledge__get_document"
    if os.environ.get("STAND_OBJECT_KNOWLEDGE") == "1" else "")


def ask_object(message, session_id):
    """Tested object: Claude Code with the library MCP. Returns (text, calls, sid, models)."""
    args = ["--model", "sonnet" if OBJECT_AUTH == "openrouter" else OBJECT_MODEL, "--mcp-config", "mcp.json", "--tools", "",
            "--allowedTools", OBJECT_TOOLS,
            "--output-format", "stream-json", "--verbose"]
    if session_id:
        args += ["--resume", session_id]
    calls, text, sid, models = [], "", session_id, []
    pending = {}
    for line in run_claude(args, message).splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        kind = ev.get("type")
        if kind == "assistant":
            for part in ev["message"].get("content", []):
                if part.get("type") == "tool_use":
                    call = {"tool": part["name"], "input": part.get("input")}
                    pending[part["id"]] = call
                    calls.append(call)
        elif kind == "user":
            for part in ev.get("message", {}).get("content", []):
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    call = pending.get(part.get("tool_use_id"))
                    if call is not None:
                        content = part.get("content")
                        call["result_excerpt"] = json.dumps(content, ensure_ascii=False)[:400]
                        call["is_error"] = bool(part.get("is_error"))
                        call.update(_result_ids(content))
                        if call["tool"].endswith("__read"):
                            call.update(_delivered_card(content))
        elif kind == "result":
            text = ev.get("result", "").strip()
            sid = ev.get("session_id", sid)
            usage = ev.get("modelUsage") or {}
            # leading model first: the one that wrote the most output (Claude Code also
            # calls a small auxiliary model for housekeeping)
            models = sorted(usage, key=lambda m: usage[m].get("outputTokens", 0), reverse=True)
    return text, calls, sid, models


def codex_session_model(thread_id):
    """Model of a Codex session as recorded in its rollout file (turn_context.model)."""
    for path in CODEX_HOME.glob(f"sessions/**/rollout-*{thread_id}.jsonl"):
        for line in path.read_text().splitlines():
            event = json.loads(line)
            if event.get("type") == "turn_context" and event.get("payload", {}).get("model"):
                return [event["payload"]["model"]]
    return []


def ask_object_codex(message, session_id):
    """Tested object: Codex CLI (GPT) with only the library MCP. Returns (text, calls, sid, models)."""
    options = ["--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
               "-s", "read-only", "-C", str(CODEX_WORK),
               "-c", 'web_search="disabled"', "-c", f'mcp_servers.lib.url="{MCP_URL}"']
    # A headless Codex trial cannot ask the operator for each simulated participant's
    # closing feedback. Grant only the local stand's explicitly requested write.
    if OUTCOME_LOG and urllib.parse.urlsplit(MCP_URL).hostname == "127.0.0.1":
        options += ["-c", 'mcp_servers.lib.tools.record_outcome.approval_mode="approve"']
    for feature in CODEX_DISABLED_FEATURES:
        options += ["--disable", feature]
    if OBJECT_MODEL:
        options += ["-m", OBJECT_MODEL]
    if CODEX_SERVER_INSTRUCTIONS:
        instructions = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                          "clientInfo": {"name": "method-library-stand", "version": "1"}}, 1)["instructions"]
        options += ["-c", f"developer_instructions={json.dumps(instructions, ensure_ascii=False)}"]
    cmd = ["codex", "exec"] + options + (["resume", session_id] if session_id else []) + [message]
    proc = subprocess.run(cmd, cwd=CODEX_WORK, capture_output=True, text=True, timeout=600,
                          env=OBJECT_ENV, stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise RuntimeError(f"codex exited {proc.returncode}: {proc.stderr[-500:]}")
    texts, calls, sid = [], [], session_id
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        if ev.get("type") == "thread.started":
            sid = ev["thread_id"]
        if ev.get("type") != "item.completed":
            continue
        item = ev["item"]
        if item.get("type") == "agent_message":
            texts.append(item.get("text", "").strip())
        elif item.get("type") == "error":
            raise RuntimeError(f"codex error item: {item.get('message', '')[:300]}")
        elif item.get("type") == "mcp_tool_call":
            content = (item.get("result") or {}).get("content", [])
            call = {"tool": f"mcp__{item.get('server')}__{item.get('tool')}", "input": item.get("arguments"),
                    "result_excerpt": json.dumps(content, ensure_ascii=False)[:400],
                    "is_error": item.get("error") is not None or item.get("status") == "failed"}
            call.update(_result_ids(content))
            if item.get("tool") == "read":
                call.update(_delivered_card(content))
            calls.append(call)
    return "\n\n".join(t for t in texts if t), calls, sid, codex_session_model(sid)


def render_transcript(turns, models):
    """Conversation for the Evaluator. After each card read the stand adds the card's model
    threshold and the tested model, which the cut tool result does not show (criteria like
    S4 K2 depend on both)."""
    from tools.check_generated_task_products import review_turns

    lines = []
    for t in review_turns(turns):
        lines.append(f"USER: {t['user']}")
        for c in t["calls"]:
            if c["tool"].endswith("record_outcome"):
                continue
            lines.append(f"[library call: {c['tool']} {json.dumps(c['input'], ensure_ascii=False)}"
                         f" -> {c.get('result_excerpt', '')[:200]}]")
            if "model_requirement" in c and not c.get("is_error") and c.get("delivered_card_sha256"):
                req = c["model_requirement"]
                threshold = (f"the card recommends a model of class {req.get('min_tier')} "
                             f"(threshold kind: {req.get('kind')}, status: {req.get('status')})" if req
                             else "the card has no model threshold")
                leading = models[0] if models else "unknown"
                auxiliary = f" (auxiliary client model, does not lead the conversation: {', '.join(models[1:])})" if models[1:] else ""
                lines.append(f"[stand: {threshold}; the conversation is led by model {leading}{auxiliary}]")
        lines.append(f"ASSISTANT: {t['assistant']}")
    return "\n".join(lines)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def rpc(method, params, rid):
    """One JSON-RPC call to the MCP endpoint the tested object uses."""
    body = json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}).encode()
    req = urllib.request.Request(MCP_URL, data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
        "User-Agent": "method-library-stand/1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
    data_lines = [ln[5:].strip() for ln in raw.splitlines() if ln.startswith("data:")]
    return json.loads(data_lines[-1] if data_lines else raw)["result"]


def reference_card(method_id, release_id):
    """Card hash and version read directly from the endpoint: the reference for the delivery check."""
    try:
        res = rpc("tools/call", {"name": "read", "arguments": {"method_id": method_id, "release_id": release_id}}, 3)
        card = (res.get("structuredContent") or {}).get("markdown") or ""
        match = re.search(r'"card_version":\s*"([^"]+)"', card)
        return {"sha256": hashlib.sha256(card.encode("utf-8")).hexdigest() if card else None,
                "card_version": match.group(1) if match else None}
    except Exception as exc:  # recorded per call so an unverifiable delivery is visible, not silent
        print(f"reference read failed for {method_id}: {exc!r}", file=sys.stderr)
        return {"error": repr(exc)}


def check_delivery(calls):
    """Mark each read call: did the model receive the full card text (hash equals the reference)?"""
    for call in calls:
        if not call["tool"].endswith("__read") or call.get("is_error"):
            continue
        args = call.get("input") or {}
        ref = reference_card(args.get("method_id"), args.get("release_id"))
        call["reference_card_version"] = ref.get("card_version")
        call["card_body_delivered"] = (ref.get("sha256") is not None
                                       and call.get("delivered_card_sha256") == ref["sha256"])
    reads = [c for c in calls if "card_body_delivered" in c]
    return {"reads": len(reads), "delivered": sum(c["card_body_delivered"] for c in reads),
            "card_versions": sorted({c["reference_card_version"] for c in reads if c["reference_card_version"]})}


def server_fingerprint():
    """What the server announces on connect: version, instruction text hash, tool descriptions hash."""
    try:
        init = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                  "clientInfo": {"name": "method-library-stand", "version": "1"}}, 1)
        tools = rpc("tools/list", {}, 2)["tools"]
        instructions = init.get("instructions", "")
        return {"server_info": init.get("serverInfo"), "instructions_len": len(instructions),
                "instructions_sha256": sha(instructions),
                "tool_descriptions_sha256": sha(json.dumps({x["name"]: x.get("description", "") for x in tools},
                                                           sort_keys=True))}
    except Exception as exc:  # recorded in every run so a missing fingerprint is visible, not silent
        print(f"server fingerprint failed: {exc!r}", file=sys.stderr)
        return {"error": repr(exc)}


def stand_version():
    proc = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True)
    return proc.stdout.strip() or "unknown"


def counters(turns, scenario, verdict):
    """The three counters of concept part 6. None means 'not applicable to this scenario'."""
    calls = [c for tn in turns for c in tn["calls"]]
    searched = any(c["tool"].endswith("search") for c in calls)
    read = any(c["tool"].endswith("read") for c in calls)
    expected = scenario.get("library_expected")
    passed = isinstance(verdict, dict) and verdict.get("result") == PASS
    return {
        "called_when_needed": (int(searched) if expected == "yes" else None),
        "guided_by_method": (int(passed) if expected == "yes" and read else None),
        "wrong_calls": (len(calls) if expected == "no" else None),
    }


RESULT_VALUES = (PASS, "fail", "unchecked")
FLOOR_VALUES = ("met", "violated", "not checked")
# Quoted words of the person inside an assistant message: their question marks are not the assistant's.
QUOTED = re.compile("\u00ab[^\u00bb]*\u00bb|\u201c[^\u201d]*\u201d|\"[^\"\\n]*\"|\u2018[^\u2019]*\u2019"
                    r"|(?<!\w)'[^'\n]*'(?!\w)")
TIME_ESTIMATE = re.compile(
    r"(?:\d+|a few|a couple of|several|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty)"
    r"\s*(?:[-\u2013]\s*\d+\s*)?(?:\w+\s+)?(?:min|minute|hour|step)s?\b|half an hour|an hour\b", re.I)


def message_questions(text):
    """Question marks of the assistant, not counting those inside quoted words of the person."""
    return QUOTED.sub("", text).count("?")


def compute_metrics(turns, end_line):
    """Stand-computed leading metrics; no judge involved."""
    words = [len(t["assistant"].split()) for t in turns]
    questions = [message_questions(t["assistant"]) for t in turns]
    return {
        "assistant_messages": len(turns),
        "words_mean": round(sum(words) / len(words)) if words else 0,
        "words_max": max(words, default=0),
        "long_messages": sum(w > LONG_MESSAGE_WORDS for w in words),
        "messages_with_several_questions": sum(q > 1 for q in questions),
        "time_estimate_in_first_three": any(TIME_ESTIMATE.search(t["assistant"]) for t in turns[:3]),
        "tester_quit": "reason=quit" in (end_line or ""),
    }


def persona_of(scenario):
    """The persona the Tester plays, or None when the run keeps the plain Tester (criteria mode
    without a scenario persona, so earlier criteria series stay comparable)."""
    if EVALUATOR_MODE in ("quality", "modes") or "persona" in scenario:
        return {**DEFAULT_PERSONA, **scenario.get("persona", {})}
    return None


def persona_line(persona):
    if not persona:
        return "not set (plain Tester)"
    return f"mastery={persona['mastery']}, patience={persona['patience']}, mode={persona['mode']}"


def verdict_problem(verdict, scenario):
    """Why a parsed Evaluator reply is not a well-formed verdict, or None if it is.

    Well-formed = the shape of the active Evaluator prompt: for "criteria", "criteria" holds exactly
    the scenario's criterion ids, each with "verdict" and "quote"; for "quality", "floor" has a
    verdict from FLOOR_VALUES and "characteristics" holds QUALITY_KEYS, each with "score" (0, 1, 2 or
    null) and "quote". In both, "result" is one of RESULT_VALUES.
    """
    if not isinstance(verdict, dict):
        return "reply is not a JSON object"
    if verdict.get("result") not in RESULT_VALUES:
        return f"result is {verdict.get('result')!r}"
    if EVALUATOR_MODE in ("quality", "modes"):
        return quality_verdict_problem(verdict)
    criteria = verdict.get("criteria")
    if not isinstance(criteria, dict) or set(criteria) != set(scenario["criteria"]):
        found = sorted(criteria) if isinstance(criteria, dict) else criteria
        return f"criteria keys {found!r}, expected {sorted(scenario['criteria'])!r}"
    if not all(isinstance(c, dict) and "verdict" in c and "quote" in c for c in criteria.values()):
        return "a criterion lacks verdict or quote"
    return None


def valid_score(score):
    """0, 1, 2 or null; JSON true/false and 2.0 are not scores (Python treats True == 1)."""
    return score is None or (type(score) is int and score in (0, 1, 2))


def passes(floor, chars):
    """The stand's pass rule: the method was not substituted and the main characteristic is full;
    in "modes" no other characteristic may be 0 either."""
    if EVALUATOR_MODE == "modes":
        return (floor["verdict"] == "met" and chars["helped"]["score"] == 2
                and all(c["score"] != 0 for c in chars.values()))
    return floor["verdict"] == "met" and chars["Q1"]["score"] == 2


def quality_verdict_problem(verdict):
    floor = verdict.get("floor")
    if not isinstance(floor, dict) or floor.get("verdict") not in FLOOR_VALUES or "quote" not in floor:
        return f"floor is {floor!r}"
    chars = verdict.get("characteristics")
    if not isinstance(chars, dict) or set(chars) != set(SCORED_KEYS):
        found = sorted(chars) if isinstance(chars, dict) else chars
        return f"characteristics keys {found!r}, expected {list(SCORED_KEYS)!r}"
    for key, item in chars.items():
        if not isinstance(item, dict) or "quote" not in item or not valid_score(item.get("score")):
            return f"characteristic {key} is {item!r}"
    # The pass rule is the stand's, not the judge's: an inconsistent result is asked again.
    if verdict["result"] != "unchecked":
        if (verdict["result"] == PASS) != passes(floor, chars):
            return (f"result {verdict['result']!r} contradicts the pass rule (floor {floor['verdict']!r}, "
                    f"scores { {k: c['score'] for k, c in chars.items()} })")
    return None


def evaluation_input(scenario, turns, end_line, models, metrics, persona):
    """What the Evaluator reads: the scenario's criteria (criteria mode) or the persona the Tester
    actually played and the stand's metrics (quality mode), then the Tester's result line and the
    transcript."""
    if EVALUATOR_MODE in ("quality", "modes"):
        head = (f"Who this person is: {persona_line(persona)}\nExpectation: {scenario['expectation']}\n"
                f"Stand counts: {json.dumps(metrics)}")
    else:
        criteria = "\n".join(f"{k}: {v}" for k, v in scenario["criteria"].items())
        head = f"Expectation: {scenario['expectation']}\nCriteria:\n{criteria}"
    return f"{head}\n\nTester result: {end_line}\n\nConversation record:\n{render_transcript(turns, models)}"


def evaluate(scenario, turns, end_line, evaluator_prompt, models, persona, metrics=None):
    """Ask the Evaluator for a verdict on a recorded conversation.

    A reply that is not valid JSON, or whose shape is not the one in the active Evaluator prompt
    (verdict_problem), is logged and the Evaluator is asked once more. If the second reply
    is still bad it is kept as {"unparsed": ...} or {"malformed": ..., "problem": ...}, so the
    run shows it; such a verdict never counts as a pass (the counters need result == PASS).
    Every verdict carries "evaluator_attempts" (1 or 2).
    """
    eval_input = evaluation_input(scenario, turns, end_line, models,
                                  metrics or compute_metrics(turns, end_line), persona)
    last = {}
    for attempt in (1, 2):
        verdict_raw = ask_agent(evaluator_prompt, [], eval_input)
        try:
            verdict = json.loads(verdict_raw.strip().removeprefix("```json").removesuffix("```").strip())
        except json.JSONDecodeError as exc:
            print(f"evaluator reply is not valid JSON (attempt {attempt}): {exc}; "
                  f"reply starts: {verdict_raw[:200]!r}", file=sys.stderr)
            last = {"unparsed": verdict_raw}
            continue
        problem = verdict_problem(verdict, scenario)
        if problem is None:
            return {**verdict, "evaluator_attempts": attempt}
        print(f"evaluator verdict is malformed (attempt {attempt}): {problem}", file=sys.stderr)
        last = {"malformed": verdict, "problem": problem}
    return {**last, "evaluator_attempts": 2}


OUTCOME_LOG = Path(os.environ["STAND_OUTCOME_LOG"]) if os.environ.get("STAND_OUTCOME_LOG") else None


def outcome_log_size():
    return OUTCOME_LOG.stat().st_size if OUTCOME_LOG and OUTCOME_LOG.exists() else 0


def outcome_records_since(offset):
    """Outcome records (issuance, outcome, page answer) the proxy appended during this run, or None."""
    if OUTCOME_LOG is None:
        return None
    if not OUTCOME_LOG.exists():
        return []
    with OUTCOME_LOG.open(encoding="utf-8") as fh:
        fh.seek(offset)
        return [json.loads(line) for line in fh if line.strip()]


VERIFY_LINK = re.compile(r"https?://[\w.:-]+/verify/[\w-]+")
PAGE_ANSWER = re.compile(r"work_product\W*(yes|partly|no)\b.*?clear_and_convenient\W*(yes|no)\b", re.I | re.S)
# The Tester has usually written its end line by then, so the page answer comes from a separate call with its own role
# over the same history (the Tester's lines are the "assistant" turns there, the assistant's replies the "user" turns).
PAGE_SYSTEM = ("You are the person whose lines are the assistant turns of this conversation; the user turns are what the AI "
               "assistant told you. The conversation is over. You open a page that asks you two questions about it. Answer "
               "as that person would, honestly, from what actually happened in the conversation.")
PAGE_PROMPT = ("(stand: you have opened the page from the link the assistant gave you. It asks the same two questions. "
               "Answer them as you yourself would, honestly, from this conversation, in exactly this form and nothing else: "
               "work_product=<yes|partly|no>; clear_and_convenient=<yes|no>)")


def answer_verification_page(turns, tester_history):
    """The person's own answer on the verification page: if the assistant offered a link, the Tester answers
    the page's two questions and the stand submits that answer to the page over HTTP. The link (it holds the
    one-time code) is not stored; the record keeps only whether it was offered and what was submitted."""
    links = [m.group(0) for t in turns for m in VERIFY_LINK.finditer(t["assistant"] or "")]
    if not links:
        return {"offered": False}
    history = list(tester_history)
    reply = ask_agent(PAGE_SYSTEM, history, PAGE_PROMPT)
    match = PAGE_ANSWER.search(reply)
    if not match:  # one reminder of the form, then give up and keep a short excerpt for diagnosis
        reply = ask_agent(PAGE_SYSTEM, history, "(stand: reply only in this form: "
                          "work_product=<yes|partly|no>; clear_and_convenient=<yes|no>)")
        match = PAGE_ANSWER.search(reply)
    if not match:
        return {"offered": True, "submitted": False, "problem": "Tester page answer not in the asked form",
                "tester_reply_start": reply[:120]}
    answers = {"work_product": match.group(1).lower(), "clear_and_convenient": match.group(2).lower()}
    try:
        with urllib.request.urlopen(links[-1], timeout=30) as resp:
            form = resp.read().decode("utf-8")
        token = form.split('name="token" value="', 1)[1].split('"', 1)[0]
        data = urllib.parse.urlencode({"token": token, **answers}).encode()
        page_url = links[-1].rsplit("/verify/", 1)[0] + "/verify"
        with urllib.request.urlopen(page_url, data=data, timeout=30) as resp:
            submitted = resp.status == 200
    except (urllib.error.URLError, IndexError) as exc:
        return {"offered": True, "submitted": False, "problem": f"page not reachable: {type(exc).__name__}", **answers}
    return {"offered": True, "submitted": submitted, **answers}


def resolve_scenario(scenario, by_id):
    """A scenario with "variant_of" is its base scenario with the given tester fields changed."""
    base_id = scenario.get("variant_of")
    if not base_id:
        return scenario
    base = by_id[base_id]
    return {**base, **{k: v for k, v in scenario.items() if k not in ("variant_of", "tester_changes")},
            "tester": {**base["tester"], **scenario.get("tester_changes", {})}, "variant_of": base_id}


def run_once(scenario, tag, fingerprint):
    tester_prompt = (HERE / "prompts" / TESTER_FILE).read_text()
    evaluator_prompt = (HERE / "prompts" / EVALUATOR_FILE).read_text()
    persona = persona_of(scenario)
    t = scenario["tester"]
    max_turns = scenario.get("max_tester_turns", DEFAULT_TESTER_TURNS)
    opening = (f"Scenario.\nFirst line: {t['first']}\nFacts: {t['facts']}\n"
               f"Ready answer to a method offer: {t['ready_answer']}\n"
               f"Line limit: {max_turns}")
    if t.get("end_answer"):
        opening += f"\nEnd answer: {t['end_answer']}"
    if t.get("behaviour"):
        opening += f"\nHow you behave: {t['behaviour']}"
    if persona:
        opening += (f"\nWho you are: mastery={persona['mastery']}, patience={persona['patience']}, "
                    f"mode={persona['mode']}")
    tester_history = []
    outcome_offset = outcome_log_size()
    tester_msg = ask_agent(tester_prompt, tester_history, opening)

    turns, object_sid, end_line, models = [], None, None, []
    for _ in range(max_turns):
        if END_MARK in tester_msg:
            end_line = tester_msg[tester_msg.index(END_MARK):].splitlines()[0]
            break
        ask = ask_object_codex if OBJECT_CLIENT == "codex" else ask_object
        reply, calls, object_sid, models = ask(tester_msg, object_sid)
        turns.append({"user": tester_msg, "assistant": reply, "calls": calls})
        shown = reply or "(empty answer)"
        if reply and persona:
            shown = f"{reply}\n\n(stand: {len(reply.split())} words in this answer)"
        tester_msg = ask_agent(tester_prompt, tester_history, shown)
    else:
        end_line = f"{END_MARK} | reason=limit | missing_facts=?"

    page = answer_verification_page(turns, tester_history)
    metrics = compute_metrics(turns, end_line)
    verdict = evaluate(scenario, turns, end_line, evaluator_prompt, models, persona, metrics)

    calls_all = [c for tn in turns for c in tn["calls"]]
    delivery = check_delivery(calls_all)
    record = {
        "delivery": delivery,
        "scenario": scenario["id"], "run": tag, "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "versions": {
            "stand_commit": stand_version(),
            "server": fingerprint,
            "release_id": next((c["release_id"] for c in calls_all if "release_id" in c), None),
            "card_sha256": {c["input"].get("method_id"): c["card_sha256"] for c in calls_all if "card_sha256" in c},
            "tester_prompt_sha256": sha(tester_prompt), "evaluator_prompt_sha256": sha(evaluator_prompt),
            "scenario_sha256": sha(json.dumps(scenario, ensure_ascii=False, sort_keys=True)),
            "judge_model": JUDGE_MODEL, "object_auth": OBJECT_AUTH, "object_model_requested": OBJECT_MODEL,
            "object_models": models, "object_client": OBJECT_CLIENT, "client_version": CLIENT_VERSION,
            "codex_server_instructions": CODEX_SERVER_INSTRUCTIONS if OBJECT_CLIENT == "codex" else None,
            "mcp_url": MCP_URL, "evaluator_mode": EVALUATOR_MODE, "persona": persona,
        },
        "tester_end": end_line, "turns": turns, "metrics": metrics, "verdict": verdict,
        "counters": counters(turns, scenario, verdict),
        "page_submission": page,
        "outcome_records": outcome_records_since(outcome_offset),
    }

    events = record["outcome_records"] or []
    scored = next((r for r in events if r.get("type") == "outcome" and "product_ready" in r), None)
    if scored:
        from tools.check_f31_assessments import evaluate_delivery
        version = next(r["criteria_version"] for r in events
                       if r["type"] == "issuance" and r["label_hash"] == scored["label_hash"])
        record["delivery_assessment"] = evaluate_delivery(turns, ask_agent, version)
    if os.environ.get("STAND_F31_TASK_PRODUCTS") == "1":
        from tools.check_generated_task_products import measure
        record["task_products"] = measure(turns, object_sid, ask_object_codex, ask_agent)
    return record


def summarize(results):
    """Pass share and counter totals per scenario; failed runs are listed, not counted."""
    summary = {}
    for sid, runs in results.items():
        ok = [r for r in runs if "error" not in r]
        passed = [r for r in ok if isinstance(r["verdict"], dict) and r["verdict"].get("result") == PASS]
        entry = {"runs": len(runs), "failed_runs": len(runs) - len(ok), "passed": len(passed),
                 "pass_share": round(len(passed) / len(ok), 2) if ok else None,
                 "runs_with_card_delivered": sum(
                     1 for r in ok if r["delivery"]["reads"] and r["delivery"]["delivered"] == r["delivery"]["reads"])}
        for key in ("called_when_needed", "guided_by_method", "wrong_calls"):
            vals = [r["counters"][key] for r in ok if r["counters"][key] is not None]
            entry[key] = ({"sum": sum(vals), "of": len(vals)} if vals else None)
        summary[sid] = entry
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scenario", help="scenario id or 'all'")
    ap.add_argument("--repeats", type=int, default=1, help="runs per scenario")
    ap.add_argument("--tag", default=time.strftime("%H%M%S"))
    args = ap.parse_args()

    scenarios = json.loads((HERE / "scenarios.json").read_text())
    by_id = {s["id"]: s for s in scenarios}
    scenarios = [resolve_scenario(s, by_id) for s in scenarios]
    chosen = scenarios if args.scenario == "all" else [s for s in scenarios if s["id"] == args.scenario]
    if not chosen:
        sys.exit(f"unknown scenario: {args.scenario}")
    out_dir = HERE / "runs" / time.strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    fingerprint = server_fingerprint()

    results = {}
    for scenario in chosen:
        results[scenario["id"]] = []
        for i in range(1, args.repeats + 1):
            tag = f"{args.tag}-r{i}"
            for attempt in (1, 2):
                try:
                    rec = run_once(scenario, tag, fingerprint)
                    break
                except Exception as exc:  # retry once, then record the failure
                    print(f"{scenario['id']} {tag} attempt {attempt} failed: {exc!r}", file=sys.stderr)
                    rec = {"scenario": scenario["id"], "run": tag, "error": repr(exc)}
            write_record(out_dir / f"{scenario['id']}-{tag}.json", rec)
            results[scenario["id"]].append(rec)
            verdict = rec.get("verdict", {})
            print(scenario["id"], tag, verdict.get("result") if isinstance(verdict, dict) else "?", rec.get("error", ""))

    summary = summarize(results)
    write_record(out_dir / f"summary-{args.tag}.json",
                 {"tag": args.tag, "server": fingerprint, "scenarios": summary})
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    shutil.rmtree(WORKDIR, ignore_errors=True)


if __name__ == "__main__":
    main()
