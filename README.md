# method-library-stand

**Class:** DS/instrument
**Purpose:** a test stand that checks how an AI assistant connected to the Aisystant Method Library MCP (`https://lib.aisystant.ai/mcp`) offers and leads a person through a method.
**Created:** 2026-12-10 (moved here as a clean English-only repository).

The stand runs a conversation between three parties and stores the record:

1. **Tester** - an AI agent with a scenario (first message, facts of its story, ready answer to a method offer). It plays the person.
2. **Tested object** - Claude Code connected only to the library MCP (`search`, `read`).
3. **Evaluator** - an AI agent that reads the full record, including MCP calls, and gives a verdict per criterion.

The concept, the test method and the run log are kept by the library editor (WP-581, WP-608). All conversations run in English.

## Run on GitHub (open runs)

Anyone with write access starts a batch in the Actions tab: **Run stand -> Run workflow**, with a scenario id (or `all`), the number of repeats, a tag and the model of the tested object. The runner installs Claude Code, runs the batch against the live library with `STAND_OBJECT_AUTH=openrouter`, checks that the records are English-only, commits them to `runs/` and shows the batch summary on the run page. The OpenRouter key is the repository secret `STAND_OPENROUTER_KEY`.

A draft card cannot be tried on GitHub yet: `tools/card_proxy.py` substitutes a local draft file, so draft trials still run locally.

## Run locally

Requires the `claude` CLI on the machine that runs the stand (logged in to a Claude subscription for the default mode) and one OpenRouter key.

```sh
./run_stand.sh <scenario_id|all> [--repeats N] [--tag TAG]
```

Environment switches (details in the docstring of `run_scenario.py`): `STAND_OBJECT_AUTH=subscription|openrouter` (default `subscription`), `STAND_OBJECT_MODEL`, `STAND_JUDGE_MODEL`, `STAND_MCP_URL` (point the tested object at a local `tools/card_proxy.py` to try a draft card before it is published).

`all` runs every scenario in `scenarios.json`; `--repeats` repeats each one. A run that fails (timeout, API error) is retried once, then reported as a failure and left out of the share.

## What a run records

- Every run: `runs/<date>/<scenario>-<tag>-r<i>.json` with the transcript, MCP calls, verdicts and **versions**: stand commit, server version and hashes of the instruction text and tool descriptions it announced on connect, library `release_id`, card `sha256`, hashes of the Tester and Evaluator prompts and of the scenario, models, UTC date.
- Every batch: `runs/<date>/summary-<tag>.json` with, per scenario, the **pass share** and the **three counters** (concept part 6): `called_when_needed` (library searched when the scenario expects it), `guided_by_method` (a method was read and the Evaluator passed the run) and `wrong_calls` (library calls when the scenario expects none). A counter is `null` where it does not apply; scenarios declare `library_expected` (`yes` / `no`).

## Key

The OpenRouter key pays for the Tester and the Evaluator, which call the chat API (default model `openai/gpt-6.2-sol`, billed through the account-level OpenAI key while OpenAI credits last). The key lives in `~/.config/iwe/openrouter-stand-key` (override with `STAND_KEY_FILE`) and is read by `run_stand.sh` only; never commit it. The key has a weekly spend limit set in OpenRouter.

The tested Claude Code authenticates in one of two ways, chosen by `STAND_OBJECT_AUTH`:

- `subscription` (default): the `claude` process uses the local Claude login (a Claude subscription, counted against its usage limits). The runner removes every inherited `ANTHROPIC_*`, `OPENROUTER_*` and `CLAUDE_CODE_USE_*` variable from that process and passes no endpoint, token or model override; the model is the alias `sonnet` (change with `STAND_OBJECT_MODEL`), so the actual model is whatever the installed Claude Code resolves it to.
- `openrouter`: the process talks to OpenRouter's Anthropic-compatible endpoint with the same key (default model `anthropic/claude-sonnet-4.6`).

Each run records `object_auth`, `object_client` and `client_version` (Claude Code or Codex; runs before 2026-12-05 have `claude_code_version` instead), the requested and the actual (`object_models`) model and the MCP endpoint in its `versions` block.

### Tested object on a GPT model: Codex

`STAND_OBJECT_CLIENT=codex` makes the tested object Codex CLI with the local ChatGPT login (`codex login`); the model is the Codex default unless `STAND_OBJECT_MODEL` is set, and the actual one is read from the Codex session record. Codex gets a fresh `CODEX_HOME` holding only a link to `~/.codex/auth.json` (override with `STAND_CODEX_AUTH`), so the user's config, `AGENTS.md`, memories and account connectors do not reach it; it runs read-only in an empty directory with web search, shell, plugins, browser and other built-ins switched off (`CODEX_DISABLED_FEATURES` in `run_scenario.py`). Code mode stays on: Codex calls MCP tools through it.

Known difference (checked 2026-12-05 on Codex 0.155.1 through its session record): Codex does not pass the MCP server instructions to the model, so the rule "search before advising" reaches it only through the `search` tool description, if at all. A Codex run measures the Codex client with its GPT model, not a GPT model given everything the server publishes.

Delivery check: for every `read` call the run records what the tested model actually received (`delivered_chars`, `delivered_card_sha256`, taken from the tool result Claude Code passes to the model) and compares it with a reference read of the same `method_id` and `release_id` made directly against the endpoint (`card_body_delivered`, `reference_card_version`). The run's `delivery` block counts reads and delivered cards; the summary counts `runs_with_card_delivered`. A conversation without a delivered card is not a measurement of the card: it is excluded from the pass share decision and rerun. On a usage limit of the subscription the runs fail and are reported as failures; stop and resume later.

Scenarios are in `scenarios.json`, prompts in `prompts/`. Each run writes `runs/<YYYY-MM-DD>/<scenario_id>-<run_tag>.json`. Every `claude` process starts in a fresh empty temporary directory, so no project instructions reach the three parties. Records made before 2026-12-10 (Russian-language conversations) are archived by the editor and are not part of this repository.

## Data domains

| Data | Home | Sensitivity | Quarantine |
|-----|-----|-------------------|----------|
| Stand code, prompts, scenarios | this repository | public | none |
| Run records (conversations of the Tester with the tested object) | `runs/` | public; scenarios are invented stories, no real people | none |

**Outside-axis quarantine (secrets, payment data, other people's PII):** never commit API keys or tokens; keys live only in the runner's environment or repository secrets. Scenarios and run records contain no real people's data.

## Writer / Owner / Readers

- **Writer:** Tseren with an AI agent (Claude Code)
- **Owner:** Tseren
- **Readers:** the Aisystant team and anyone (public repository)

## Gate receipt (projection)

```yaml
approved_by: pilot
approved_at: 2026-12-10
approval_scope: instance
wp_ref: WP-608
```

### Known limits (review 2026-12-05)

- `card_proxy.py --fit-fields` takes `use_when` / `do_not_use_when` of every candidate from the live release, also for a substituted card: a draft that changes these fields is shown with the old ones.
- The leading model named to the Evaluator is the one with most output in the last turn's `modelUsage`, not summed over the conversation.

## Language

The repository is English-only: files, file names, commit messages and author identities. The No-Cyrillic Gate workflow checks every push; `tools/no_cyrillic.py` runs the same check locally.
