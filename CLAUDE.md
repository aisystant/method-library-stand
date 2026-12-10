# method-library-stand - instructions for Claude Code

> **Class:** DS/instrument. Data domains and writer/owner/readers are in `README.md`.

## Work-Product Gate

Non-trivial work (>15 min) here needs an agreed work product. Current: WP-608.

## Rules

- Everything is in English: code, prompts, scenarios, run records, commit messages. No Cyrillic anywhere; check with `python3 tools/no_cyrillic.py` before committing.
- Never commit API keys or tokens. Scenarios use invented stories only, no real people's data.
- Card drafts are not stored here; pass a draft file path to `tools/card_proxy.py`.
- The stand must not leak project instructions into the tested object: every `claude` process runs in a fresh temporary directory outside this repository (`run_scenario.py`).
