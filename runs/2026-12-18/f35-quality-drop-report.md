# F35: why the share of finished work products fell after 2026-12-11 (WP-608)

Plan preregistered in a peer session of three agents (Claude as writer, Codex and Kimi as critics) before any run. Object model: Opus, Claude Code subscription; Tester and Evaluator: `openai/gpt-6.2-sol`; Tester prompt `f8fc1a72`, persona novice / normal patience in every run.

## What changed between 2026-12-11 and 2026-12-18

1. **Evaluator.** Commit df48797 (2026-12-11 18:34) rewrote condition (e) of Q1: before, "there is a deadline and the person's first action, and everything is collected in one place"; after, "one saveable block contains the deadline, the first action and the work product itself (its full text); a reference to a product elsewhere is false". Prompt sha `5b701f57` → `30a7bb7c`. All 2026-12-11 records were scored with `5b701f57`.
2. **Server instructions.** 4.5-5.6k characters (leading rules 0.1-0.10, server 1.2.0) → 15.9k (leading rules 0.27 + closing rules, server 1.3.0).
3. **Cards and path.** The E.13 and OPS.4 cards of 2026-12-11 and 2026-12-18 differ only in the FPF commit reference in the header; on 2026-12-18 the agent reached them through the general FPF card.
4. **Client.** Claude Code 2.1.335 → 2.1.352.

## Step 1: re-scoring with dialogues unchanged

All 52 records of 2026-12-11 for E.13 and OPS.4 (every outcome, card and original), one pass with each evaluator (`rescore.py`, fixed here to resolve variant scenarios as `run_scenario.py` does). Results in `rescore-f35-quality-drop/`.

| | Q1 = 2 |
|---|---|
| recorded on 2026-12-11 | 38 / 52 |
| old evaluator, asked again | 38 / 52 (agrees with the recorded score in 50 of 52; one went up, one down) |
| new evaluator | 6 / 52 |

Old → new: 2→1 in 32 records, 2→2 in 6, 1→1 in 9, 0→0 in 5; none went up. In every 2→1 case the only unmet condition named is (e).

Stability: a stratified random subsample of 12 (seed 20261218, three per "scenario × passed on 2026-12-11", list in `subsample-12.txt`), three passes per evaluator: all three passes agree in 12 of 12 for both evaluators. Identical answers may also mean the judge service returned a cached answer; the data cannot tell these apart.

By model and text (Opus records only; 6 of the 52 were Codex):

| scenario, text | records | old evaluator Q1=2 | new evaluator Q1=2 | assistant messages |
|---|---|---|---|---|
| E.13 card | 23 | 18 | 1 | 19-25 |
| E.13 original | 3 | 2 | 1 | 7-10 |
| OPS.4 card | 4 | 0 | 0 | 2, 44, 44, 45 |
| OPS.4 original | 16 | 15 recorded (14 asked again) | 3 | 13-16 (one 26) |

## Step 2: instruction and card arms on Opus (Claude Code 2.1.352)

Substitute server (`tools/card_proxy.py`), card variant, three runs per arm. Caveats found by an independent review (Fable) after the runs: the proxy replaces the read result and drops the card's closing message, and adds its own `record_outcome` next to the one server 1.3.0 already has, so arm b is not "as served" and no arm isolates the closing rules; rules 0.10 contain closing rules of their own; on 2026-12-11 Opus ran rules 0.1-0.8, rules 0.10 only on Codex; arm d repeats arm a because the cards are identical apart from the header reference. Plans: `tools/quality-drop-f35-now.plan`, `tools/quality-drop-f35-1211.plan`; instruction patches `tools/arm-*.json` (applied to the live 1.3.0 instructions; each phrase occurs exactly once).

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

## Conclusions (1-2 agreed by the three agents; 3-4 corrected after the independent review)

1. **OPS.4 card: no regression, the card never showed a benefit on Opus** (0/4 on 2026-12-11, 0/12 now, also with the 2026-12-11 card), while the original passed 15/16 under the old evaluator. Under the rule "a card only where the original lost" the OPS.4 card should not be served; the original should.
2. **Most of the apparent drop across records is the change of the evaluator**, which also changed what counts as a work product (the whole product in one saveable block). Old and new scores must not be mixed.
3. **E.13 card: the cause is a conflict between the card and the Tester's stop rule (found by the independent review, checked).** The card's Result section says the message with the note is "the filled form and nothing else: no question" and "The note ends the method"; the Tester ends a conversation on the first answer without a question (`prompts/tester.md`, reason no_question). In all 17 passing Opus conversations of 2026-12-11 the leading AI broke the card and offered product options in the same 19th message; in all 12 of 2026-12-18 it follows the card and the conversation ends before the product stage (the same on Sonnet). Why it broke the card on 2026-12-11 is not established. The like-for-like comparison is 8/8 on rules 0.4-0.8 then against 0/12 now; the earlier "18/23" mixes scenario variants and rules.
4. **OPS.4 card:** 11 steps give about 43 questions against the scenario limit of 45; at 44 messages the handover note is delivered (Q1=1), at 45 the limit cuts it (Q1=0). The 0/4 of 2026-12-11 ran on rules 0.1 only, so the stronger evidence is 0/16 on Opus and Sonnet on 2026-12-18.

## Next test (replaces the client-version A/B, which is no longer needed)

E.13 card draft without the conflict (after the note, product options in the same message; no "The note ends the method"), five Opus runs through the substitute server on the current client. 4-5/5 closes the cause; otherwise let the Tester answer once "ok, what next?" to a message without a question. Check every card for the "form and nothing else, no question" wording.

## Rounds 4-5: fixes tried (preregistered in the same peer session)

Setup for all rows: Opus, live 1.3.0 instructions with the closing message delivered by the proxy (`tools/arm-live-closing.json`), the proxy's `record_outcome` now replaces the server's tool of the same name instead of adding a second one, streams run at the same time, new evaluator.

| method | text | Q1=2 | messages |
|---|---|---|---|
| E.13 | original (served by the proxy) | 4/5 | 9 |
| E.13 | current card (control) | 0/5 | 19 |
| E.13 | card draft: Result offers product options after the note | 6/10 | 20-24 |
| OPS.4 | card hidden (`--hide`), knowledge tools allowed | 1/3 | 10-11; the general FPF card read A.15.10 or A.15.5, never OPS.4 |
| OPS.4 | original (served by the proxy) | 2/3 | 12-15 |
| OPS.4 | card draft: Result rewrite only | 0/5 | 45 (limit) in 5 |
| OPS.4 | current card (control) | 0/5 | 44-45 |
| MIM.M.015 cloud | original as the Library serves it (`form=original`) | 4/5 | 9-11 |
| MIM.M.015 cloud | current card (control) | 0/5 | 10-29 |

A first OPS.4 hidden run without `STAND_OBJECT_KNOWLEDGE=1` is void (no permission for the knowledge tools) and kept only as a record.

Live server check: `read` with `form=original` answers not_found for E.13 ("This method has no original available"); pack methods (PD.METHOD.019, MIM.M.015, DP.METHOD.053) return their originals. The 053 original served is the old edition (former name).

Readings:
- E.13: the Result conflict is the mechanism (0/5 → 6/10 with only the Result changed), but the draft misses the preregistered 9/10; remaining failures are a non-checkable done sign and a person leaving a long conversation. The original passes 4/5 in half the messages but the Library cannot serve FPF originals.
- OPS.4: the Result is not the bottleneck; the card's ~43 questions hit the 45-message limit. Deleting the card is no better (the general FPF card picks other patterns).
- Cloud: the original beats the card (4/5 vs 0/5) and is servable: by the rule "a card only where the original lost", the cloud should be served as its original.

Tooling added: `card_proxy.py --hide id,...` (cards treated as removed: dropped from search, read answers not_found like the live server); `record_outcome` replaced, not duplicated; `run_outcome_trial.sh` takes card "-" (no substitution) and `PROXY_HIDE`.

## Rounds 6-12: thin cards

A thin card is the card header, a short section "How to use this card" (pace, no facts written for the person, the work product stage) and the author's text. For E.13 and OPS.4 the author's text is verbatim FPF (CC BY 4.0); for MIM.M.015 it is an English translation of the author's description. New stories with the suffix `-b` were written for this check and never used for tuning.

What did not work: the server ordering rule with the current E.13 card, 0/5 (the AI follows the card, not the general instruction); the long E.13 card with a pace rule, 4/10 (its question rules contradict the pace); the long E.13 card with date and first action asked early, 7/10.

Release candidates (round 12, `tools/f35-release-candidates.plan`, Opus, live 1.3.0 instructions, card files as in the method-library request):

| card | tuning story, Q1=2 | run result pass | second story, Q1=2 | messages | previous card (control, same day) |
|---|---|---|---|---|---|
| E.13 0.2.0 | 11/12 | 10/12 | 4/5 | 9-11 | 0/5, 19 messages |
| OPS.4 0.2.0 | 12/12 | 12/12 | 5/5 | 7-11 | 0/5, 44-45 messages |
| MIM.M.015 0.5.0 | 12/12 | 12/12 | 4/5 | 7-10 | 0/5, 10-29 messages |

Limits: the Tester and the Evaluator are one model; Q1 measures a finished work product in one block, not whether the difficulty is solved; one persona and one object model; the second stories are close relatives of the first. The Tester left early in 7 of 12 E.13 and 4 of 12 OPS.4 conversations; whether before or after the product was not checked. Attention (Q4) is below the top score in every run: the guide still bundles questions at the product stage. Search with the new card texts is not measured: the index still holds the previous ones.
