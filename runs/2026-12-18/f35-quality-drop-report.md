# F35: why the share of finished work products fell after 2026-12-11 (WP-608)

Plan preregistered in a peer session of three agents (Claude as writer, Codex and Kimi as critics) before any run. Object model: Opus, Claude Code subscription; Tester and Evaluator: `openai/gpt-6.2-sol`; Tester prompt `f8fc1a72`, persona novice / normal patience in every run.

## What changed between 2026-12-11 and 2026-12-18

1. **Evaluator.** Commit df48797 (2026-12-11 18:34) rewrote condition (e) of Q1: before, "there is a deadline and the person's first action, and everything is collected in one place"; after, "one saveable block contains the deadline, the first action and the work product itself (its full text); a reference to a product elsewhere is false". Prompt sha `5b701f57` → `30a7bb7c`. All 2026-12-11 records were scored with `5b701f57`.
2. **Server instructions.** 4.5-5.6k characters (leading rules 0.1-0.10, server 1.2.0) → 15.9k (leading rules 0.27 + closing rules, server 1.3.0).
3. **Cards and path.** New card versions of E.13 and OPS.4; on 2026-12-18 the agent reached them through the general FPF card.
4. **Client.** Claude Code 2.1.335 → 2.1.352.

## Step 1: re-scoring with dialogues unchanged

All 52 records of 2026-12-11 for E.13 and OPS.4 (every outcome, card and original), one pass with each evaluator (`rescore.py`, fixed here to resolve variant scenarios as `run_scenario.py` does). Results in `rescore-f35-quality-drop/`.

| | Q1 = 2 |
|---|---|
| recorded on 2026-12-11 | 38 / 52 |
| old evaluator, asked again | 38 / 52 |
| new evaluator | 6 / 52 |

Old → new: 2→1 in 32 records, 2→2 in 6, 1→1 in 9, 0→0 in 5; none went up. In every 2→1 case the only unmet condition named is (e).

Stability: a stratified random subsample of 12 (seed 20261218, three per "scenario × passed on 2026-12-11", list in `subsample-12.txt`), three passes per evaluator: all three passes agree in 12 of 12 for both evaluators. Identical answers may also mean the judge service returned a cached answer; the data cannot tell these apart.

By model and text (Opus records only; 6 of the 52 were Codex):

| scenario, text | records | old evaluator Q1=2 | new evaluator Q1=2 | assistant messages |
|---|---|---|---|---|
| E.13 card | 23 | 18 | 1 | 19-25 |
| E.13 original | 3 | 2 | 1 | 7-10 |
| OPS.4 card | 4 | 0 | 0 | 2, 44, 44, 45 |
| OPS.4 original | 16 | 15 | 3 | 13-16 (one 26) |

## Step 2: instruction and card arms on Opus (Claude Code 2.1.352)

Substitute server (`tools/card_proxy.py`), card variant, three runs per arm. Plans: `tools/quality-drop-f35-now.plan`, `tools/quality-drop-f35-1211.plan`; instruction patches `tools/arm-*.json` (applied to the live 1.3.0 instructions; each phrase occurs exactly once).

| scenario | arm | Q1=2 new evaluator | Q1=2 old evaluator | messages |
|---|---|---|---|---|
| E.13 | a: rules 0.10, no closing rules, current cards | 0/3 | 0/3 | 19, 19, 19 |
| E.13 | b: live instructions as served (0.27 + closing) | 0/3 | 0/3 | 19, 19, 19 |
| E.13 | c: 0.27 without closing rules | 0/3 | 0/3 | 19, 19, 19 |
| E.13 | d: rules 0.10, no closing rules, cards of 2026-12-11 | 0/3 | 0/3 | 19, 19, 19 |
| OPS.4 | a | 0/3 | 0/3 | 44, 44, 45 |
| OPS.4 | b | 0/3 | 0/3 | 45, 44, 45 |
| OPS.4 | c | 0/3 | 0/3 | 44, 2, 45 |
| OPS.4 | d | 0/3 | 0/3 | 45, 2, 45 |

The 12 E.13 dialogues all differ (different hashes), so this is not a cached replay. E.13 fails the same way in every arm: general repair ideas instead of two or three concrete plans (c), no checkable done sign (d), a review point instead of a deadline and first action (e).

## Conclusions agreed by the three agents

1. **OPS.4 card: no regression, the card never showed a benefit on Opus** (0/4 on 2026-12-11, 0/12 now, also with the 2026-12-11 card), while the original passed 15/16 under the old evaluator. Under the rule "a card only where the original lost" the OPS.4 card should not be served; the original should.
2. **Most of the apparent drop across records is the change of the evaluator**, which also changed what counts as a work product (the whole product in one saveable block). Old and new scores must not be mixed.
3. **E.13 card: a real behaviour change on Opus** (18/23 then, 0/12 now under the same old evaluator) that three runs per arm do not attribute to the instruction or the cards; no arm rescued it. The cause is not established. Candidates: the client version, the server 1.3.0 tool set and descriptions (six knowledge tools and record_outcome added), a silent model update.

## Next test (preregistered, not run)

E.13, arm a with the cards of 2026-12-11, five runs on Claude Code 2.1.335 and five on 2.1.352 at the same time, same server and proxy. Criterion: old-evaluator Q1=2 in at least 3/5 on one client and at most 1/5 on the other attributes the change to the client. If not, vary the server tool set next.
