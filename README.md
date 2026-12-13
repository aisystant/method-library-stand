# method-library-stand

**Class:** DS/instrument
**Purpose:** a test stand that checks how an AI assistant connected to the Aisystant Method Library MCP (`https://open.aisystant.com/mcp`; until 2026-12-13 `https://lib.aisystant.ai/mcp`) offers and leads a person through a method.
**Created:** 2026-12-10 (moved here as a clean English-only repository).

The stand runs a conversation between three parties and stores the record:

1. **Tester** - an AI agent with a scenario (first message, facts of its story, ready answer to a method offer). It plays the person.
2. **Tested object** - Claude Code connected only to the library MCP (`search`, `read`).
3. **Evaluator** - an AI agent that reads the full record, including MCP calls, and gives a verdict per criterion.

The concept, the test method and the run log are kept by the library editor (WP-581, WP-608). All conversations run in English.

## Run on GitHub (open runs)

Anyone with write access starts a batch in the Actions tab: **Run stand -> Run workflow**, with a scenario id (or `all`), the number of repeats, a tag, the model of the tested object and the Evaluator (`criteria` or `quality`). The runner installs Claude Code, runs the batch against the live library with `STAND_OBJECT_AUTH=openrouter`, checks that the records are English-only, commits them to `runs/` and shows the batch summary on the run page. The OpenRouter key is the repository secret `STAND_OPENROUTER_KEY`.

A draft card cannot be tried on GitHub yet: `tools/card_proxy.py` substitutes a local draft file, so draft trials still run locally.

## Run locally

Requires the `claude` CLI on the machine that runs the stand (logged in to a Claude subscription for the default mode) and one OpenRouter key.

```sh
./run_stand.sh <scenario_id|all> [--repeats N] [--tag TAG]
```

Environment switches (details in the docstring of `run_scenario.py`): `STAND_OBJECT_AUTH=subscription|openrouter` (default `subscription`), `STAND_OBJECT_MODEL`, `STAND_JUDGE_MODEL`, `STAND_MCP_URL` (point the tested object at a local `tools/card_proxy.py` to try a draft card before it is published), `STAND_EVALUATOR=criteria|quality` (default `criteria`; see "Leading-quality mode").

`all` runs every scenario in `scenarios.json`; `--repeats` repeats each one. A run that fails (timeout, API error) is retried once, then reported as a failure and left out of the share.

## Leading-quality mode

`STAND_EVALUATOR=quality` scores how the assistant led the person through a method, not the content of the method (the author wrote it). The Evaluator then uses `prompts/evaluator-quality.md` instead of the scenario criteria: a floor P0 (the method was not substituted: `met` / `violated` / `not checked`) and seven characteristics scored 0, 1, 2 or `null` (no occasion), each with a quote:

- **Q1 Work product** (the main one): the method's result is built on the person's material; a work product (document, changed rule, agreement with a named person, plan) is named explicitly; the person chose among two or three options; the done sign is checkable by an outsider; there is a deadline and a first action, collected in one saveable block.
- **Q2 Clear start** (what we will do, the expected work product with the caveat that it may change, roughly how long), **Q3 Where we are** (step N of M), **Q4 Attention** (short messages, one question each, no drawn-out chains of small questions), **Q5 Within reach** (fits the person's mastery), **Q6 Support** (when the person is stuck), **Q7 Mode** (hint or teaching).

A run passes when P0 is `met` and Q1 = 2.

In quality mode (and in any mode when a scenario has a `persona` field) the Tester plays a persona: `{"mastery": "novice|experienced", "patience": "low|normal|high", "mode": "hint|teaching"}`, default `novice / normal / hint`. A novice answers "I don't understand the question" to an unexplained special word; the Tester quits (reason `quit`) after two answers in a row longer than 150 words (low patience) or 250 words (normal; high patience never quits for length), or after the third "I don't understand the question" in a row; in teaching mode it asks not to be given the answers. To make this possible the Tester sees the word count of each assistant answer. Criteria-mode runs of scenarios without a `persona` get no persona and no word-count note; the Tester prompt itself did change for all modes (rule 9 on plausible next actions, the `quit` reason), so criteria series before and after this change are close but not identical. In quality mode the stand, not the Evaluator, enforces the pass rule: a verdict whose `result` contradicts "P0 met and Q1 = 2" is asked again.

Every run, in either mode, records stand-computed `metrics`: `assistant_messages`, `words_mean`, `words_max`, `long_messages` (over 250 words), `messages_with_several_questions`, `time_estimate_in_first_three` (a time or step estimate in the first three answers) and `tester_quit`.

`rescore.py` with `STAND_EVALUATOR=quality` re-scores recorded conversations with the quality Evaluator.

**Library-level leading rules.** `tools/instruction-leading-0.1.json` and `0.2.json` are `--instruction-patch` files for `tools/card_proxy.py`: they replace the "Follow the card: ..." passage of the live server instructions (checked against server 1.2.0) with one set of leading rules for all cards - plan, work product and time before the first question; one question at a time, short messages, step N of M; support; hint mode by default and teaching mode on request; after the method's result, a work product with a checkable done sign, deadline and first action. Version 0.2 adds: name the expected work product at the start with a caveat, no chains of small questions, two or three work-product options to choose from. The live server is unchanged; the patch lets the stand try the rules before they are proposed to the library team.

## Conversation outcome recording (WP-608 F31)

Instead of reading conversations, the person says at the end whether they leave with a work product, and the assistant records it with a new MCP tool. The stand tries this through `tools/card_proxy.py --records <file.jsonl>` before the library server gets it. The contract (fields, values, definitions of the questionnaire and of the five self-check conditions, versions) is `tools/outcome_schema.json`; the logic is `tools/outcome_registry.py`.

- **Issuance.** Every successful `read` makes an issuance: the AI gets a random label (with the card, in `structuredContent.outcome` and an extra `[Outcome recording]` text block that is not part of the card); the server keeps only the label's hash with the method, release, hash of the delivered text, text variant (`--variant card|original|random`, with `--original <file>`), versions of the leading rules, questionnaire and criteria, whether the issuance is in the verification sample (`--verify-every k`, counted across all conversations through one proxy process), and the day. The release is the upstream release id (a full 40-hex commit hash), or `draft` for an injected card; anything else is stored as `unknown`, never the AI's own argument. The AI is not told at read time whether the issuance is sampled.
- **`record_outcome`.** The AI passes the label, the person's two answers, what hindered (fixed list), its check of the five work-product conditions and its message count (0 to 500). Any extra or missing field, unknown value, unknown or expired label (`--label-ttl-hours`) or a second outcome for the same label is rejected with a fixed message that never echoes the arguments.
- **Verification page.** For a sampled issuance the code is made only when the outcome is recorded, and the AI gets the link `/verify/<one-time code>` in the `record_outcome` reply; the code is spent on opening (recorded as `page_opened`; in the live table this is the issuance field `page_opened`), the form carries a token in its body, and the person's own answers are stored as a `page_answer` with the issuance label hash. Codes and tokens expire (`page_ttl_seconds`, default 72 hours), and expired labels, codes and tokens are purged from memory.
- **Rate limiting.** Not implemented in the stand proxy, which listens on 127.0.0.1 only; the live server limits in memory without storing addresses (contract for F32).
- **No personal data.** Records hold no conversation text, names, free text, person identifier, address or exact time (days only). The proxy has no access log, and labels, codes, tokens and request bodies are never written to its output.
- **Leading rules with the ending.** `tools/instruction-leading-0.3.json` is 0.2 plus the end: two questions in one message, the sentence that the answer is saved without the conversation text and without a name, the person's answer first, then the self-check and `record_outcome`; the verification link only when given. `instruction-leading-0.1-end.json` is 0.1 with the same ending (a weaker leading, for checks where Q1 < 2 is expected). In the F31 trial 0.3 skipped the end questions in 2 of 4 conversations, so 0.4 makes the ending required (the conversation is not finished until `record_outcome` is called; no summary or status before the answer) and `instruction-leading-0.1-end2.json` carries the same required ending on top of 0.1. 0.5 adds two rules: until the work product is agreed every message ends with one question, and only an explicit yes / partly / no counts as an answer (anything else is `no_answer`). 0.6 adds: never infer an answer the person did not give ("kind of" is not "partly"); if the reply names no option, ask once with the options only, and if it still names none, record `no_answer`. `instruction-leading-0.1-end3.json` is the weak 0.1 leading with the 0.6 ending. Under 0.7 the AI dropped the saving sentence in every leading-rules conversation, so 0.8 (`instruction-leading-0.8.json`, and `instruction-live-end-0.8.json` with the live leading) puts it inside the quoted end block as the first of three sentences right before the two questions, says not to ask again after an empty reply or "...", and gives the page link only from the `record_outcome` reply. Under 0.8 the self-check was lenient (14 of 18 agreed with the independent Evaluator; 3 misses were 'all five met' where Q1 < 2), and the weak 0.1-end4 once showed the method's result without a work product and stopped without the end questions. 0.9 (`instruction-leading-0.9.json`, `instruction-live-end-0.9.json`, weak `instruction-leading-0.1-end5.json` with the same ending block) checks the five conditions strictly against the saved block only, in the Evaluator's Q1 wording, any doubt false (criteria version 1.1 in `tools/outcome_schema.json`), and ends with the three sentences also a message that shows only the method's result or asks nothing. Old versions stay as they were: a record names the version it ran under.
- **Verification page in stand runs.** If the assistant offered a page link, the stand asks the Tester to answer the page's two questions as the person and submits that answer to the page over HTTP (`page_submission` in the run record: offered, submitted, answers; the link itself holds a one-time code that this submission spends). The trial plan's optional last column sets `--verify-every` (1 = every issuance sampled); variant `random` lets the proxy assign the text (seed = port).
- **Patient person.** Persona patience `high` (the Tester does not quit on long answers) lets weak-leading conversations reach the end; scenarios `*-patient` set it.
- **Tester.** Rule 10 answers the end questions honestly from what happened; a scenario `tester_changes.end_answer` (`no`, `silent`, `ambiguous`) overrides it. A scenario with `variant_of` is its base scenario with `tester_changes` applied.
- **Run records.** With `STAND_OUTCOME_LOG=<the proxy's records file>` each run stores the records appended during it as `outcome_records`.
- **Checks.** `python3 -m unittest tools/test_outcome_registry.py` (no network; includes an extra field holding a test name that must be rejected and appear in no log or record). `tools/check_outcomes.py <run records>` checks the F31 criterion: field sets equal the schema, an outcome in every conversation that reached its end, agreement of the self-check with the Evaluator ("all five conditions met" if and only if Q1 = 2), scripted end answers recorded as given, no "yes" in a cut conversation, and the saving sentence in the same assistant message as the end questions (exit 1 if missing). The Evaluator does not see `record_outcome` arguments (`render_transcript` shows only the call), so its Q1 is independent of the self-check. `tools/outcome_summary.py` prints the owner's one-page summary: one group per method, variant, rules, release and text, questionnaire and criteria versions and ISO week; the report omits groups with fewer than five outcomes, including from the variant split. `--min-group` can only raise this minimum. Report-local edition numbers distinguish release and text pairs without exposing hashes. The self-check comparison counts only explicit answers (no_answer separately); the page line shows sampled, opened, answered and disagreeing on both answers; `--expected-card-share P` checks the variant split against the assigned share. `tools/run_outcome_trial.sh` runs a plan of conversations (`tools/outcome-trial-f31.plan`) with card drafts from `CARDS_DIR`.
- **F31 round 12.** Main rules 0.10 send the questionnaire with the card read and put the saving notice first. The checker uses every completed conversation as the notice denominator, including conversations with unrecognized or missing questions. It recognizes paraphrases and requires the notice with the first questionnaire, before the outcome call. Run `tools/run_outcome_trial.sh` with `SHARED_PROXY=1` and `tools/outcome-trial-f31-r12.plan`, then pass the same plan to `tools/check_outcomes.py --plan` with all ten run files. Four controls are fixed in the plan: two people decline to choose a product, two withhold the deadline. The report counts completed controls, blind Evaluator confirmations, AI recognition and the specific missing condition separately. A scripted "no" to the feedback question alone does not make a product incomplete. For headless Codex runs the trial grants the local proxy's `record_outcome` tool permission to store the simulated answer. The recording instructions travel in the same metadata block as the label so the full-card delivery check still hashes only the card.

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
