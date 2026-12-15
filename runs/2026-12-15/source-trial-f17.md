# Source trial of six FPF patterns (WP-608 F17), 2026-12-15

**Question.** Can the AI lead a person by the author's original text of an FPF pattern, with no card? Owner's rule of 2026-12-14: a card is made only where the original loses, that is fails 3 or more of 12 stand conversations.

**Selection.** No search-frequency data exists yet: the library counts usage only for its own released cards. Patterns labelled "lead" in F17 were ranked by how often other FPF patterns and the owner's packs refer to them. The five patterns tried on 2026-12-11 were left out. E.23 was skipped because it improves FPF texts, not a person's difficulty. Selected: B.3, C.39, B.5.2, F.1, A.3.1.MI, RMP.1.

**Setup.** Tested object: Claude Code (subscription, Opus by the trial runner) connected to `tools/card_proxy.py` over the live server 1.3.0 with `--inject --variant original`. The delivered text was the JSON catalogue header plus the verbatim pattern from FPF commit `cb1465a`. Rules: `instruction-leading-0.25.json`, the same rules as the earlier card trials. On the live server's own rules no run reached Q1 = 2 on 2026-12-14. Evaluator: `quality`. Pass: P0 met and Q1 = 2. Scenarios are new: one `*-needed` story per pattern plus a `*-patient` variant. Plans: `tools/source-trial-f17-r1.plan` (4 conversations per pattern) and `tools/source-trial-f17-r2.plan` (8 more for B.3). Outcome records stayed in the proxy; nothing was written to the live database.

**Result.**

| Pattern | Text size | Text reached the model | Passed | Verdict |
|---|---|---|---|---|
| B.3 Is This Claim Supported for This Use? | 40 KB | 12 of 12 | 9 of 12 | original loses (needs 10); all 3 fails are the normal-patience Tester quitting on long messages (mean 206-212 words, max about 285) |
| B.5.2 Generate and Compare Candidate Explanations | 31 KB | 4 of 4 | 0 of 4 | original loses; messages up to 550 words with several questions each; 2 quits, 2 work products not fully checkable |
| C.39 Find and Develop a Way to Obtain a Result | 120 KB | 0 of 4 | (3 of 4) | not measured |
| F.1 Find and Select Sources for a Current Question | 65 KB | 0 of 4 | (1 of 4) | not measured |
| A.3.1.MI Introduce a Method into Practice | 60 KB | 0 of 4 | (1 of 4) | not measured |
| RMP.1 Decide Whether a Question Needs Research | 63 KB | 0 of 4 | (4 of 4) | not measured |

**Findings.**

1. Claude Code does not pass a tool result of about 60 KB or more to the model. It saves the result to a file and shows a 2 KB preview, and the tested object has no file tools. A 40 KB text arrived whole. The four large originals therefore were not read: those conversations measure the leading rules without the method and are excluded, as the stand's delivery rule requires. The same limit applies to any person who connects the library through Claude Code. The limit in ChatGPT was not checked.
2. Where the text arrived, both originals lost. The cause is length and question density, not wrong steps: P0 was met in all 16 delivered conversations.
3. RMP.1 passed 4 of 4 without its text being read. Under rules 0.25 the pass rule does not separate "led by the method" from "led well by general rules". A text-faithfulness check would need scenario criteria per pattern.

**Next.** B.3 and B.5.2 go to the card queue. For originals above about 50 KB, the library needs either a card or delivery in parts before an original can be issued at all.

## Round 3: B.3 and B.5.2 on owner-approved stories

**Setup.** As in rounds 1-2. The stories were written by the editor from each pattern's conditions of use and approved by the owner on 2026-12-15. Each method got three stories: for B.3 the vendor claim, an interested assessor and a stale certificate; for B.5.2 an anomaly, an opportunity and a supplied explanation to check. Every story ran 4 times: twice with a normal-patience person and twice with a patient person, so 12 conversations per method (`tools/source-trial-f17-r3.plan`). Controls `S-B.3-not-needed` and `S-B.5.2-not-needed` ran twice each with the criteria Evaluator. Every text reached the model in full (24 of 24).

| Method | Passed (of 12) | Normal-patience person | Patient person | Verdict |
|---|---|---|---|---|
| B.3 | 7 | 1 of 6 | 6 of 6 | original loses (needs 10) |
| B.5.2 | 9 | 3 of 6 | 6 of 6 | original loses (needs 10) |

- Every failure is the normal-patience Tester quitting because the messages were too long: messages reached 260-430 words before the person quit. P0 (the method was not substituted) was met in 24 of 24.
- Controls: 4 of 4 passed. Twice the assistant found B.5.2 for the job-offer choice, did not lead by it and compared the offers directly.
- Reading: both originals lead correctly. They lose on message length, not on steps. A shorter card or a message-length rule in the leading rules could fix this, and the stand has not yet compared the two.

## Round 4: the same stories with a message-length rule (rules 0.26)

**Setup.** Round 3 repeated with `tools/instruction-leading-0.26.json`, which is rules 0.25 with one change approved by the owner on 2026-12-15. The phrase "keep each message short" now reads "keep each message under 150 words": if more is needed, split it across turns; a comparison table or the final saveable block may be longer; never paste the method's text or restate the person's whole situation. Plan: `tools/source-trial-f17-r4.plan`, 24 conversations, every text delivered.

| Method | Rules 0.25 (round 3) | Rules 0.26 (round 4) | Normal-patience person (0.26) | Verdict |
|---|---|---|---|---|
| B.3 | 7 of 12 | 10 of 12 | 5 of 6 | original passes |
| B.5.2 | 9 of 12 | 10 of 12 | 4 of 6 | original passes |

- No Tester quit in round 4 (0 of 24), against 8 of 24 in round 3. Mean words per message fell from 221 to 173 and the mean longest message from 471 to 383 words. The 150-word limit is not met exactly, but the messages are short enough that nobody leaves.
- The four remaining failures are not about length. Three are Q1 = 1 because one work-product condition was missing (a done sign an outsider cannot check, or the saveable block was incomplete). One is P0 violated: in B.3 the assistant stated "more evidence needed" as a settled result before asking the person what support would be enough.
- Reading: under rules 0.26 the authors' originals of B.3 and B.5.2 lead well enough, and no card is needed. This holds only where the server sends these leading rules. The live server's own instruction (1.3.0) has neither 0.25 nor 0.26; under it no run reached Q1 = 2 on 2026-12-14.

## Rounds 5-7: the exact instruction proposed for method-library (#43)

The proxy patch `tools/instruction-live-leading-0.26.json` sends the leading part of 0.26 before the live server's own closing rules (`closing-rules-1`), which is the composition of method-library #43. Each round has 12 conversations, one per story and persona (`tools/source-trial-f17-r5.plan`, `-r6`, `-r7`).

| Round | Change | Passed | B.3 | B.5.2 | Saving notice with the questions |
|---|---|---|---|---|---|
| 5 | first version; the patch lacked `deliver_closing_message` (stand error) | 9 of 12 | 6 of 6 | 3 of 6 | 0 of 10 (invalid: no closing message delivered) |
| 6 | closing message delivered | 10 of 12 | 6 of 6 | 4 of 6 | 0 of 12 |
| 7 | the first sentence of 0.26 restored ("always begin the questions with this exact notice") | 8 of 12 | 3 of 6 | 5 of 6 | 11 of 11 |

- The saving notice needs that first sentence. Without it the notice was missing even when the closing message reached the model (round 6). With it the notice appeared 11 of 11 times. #43 now carries the sentence (93b2ea7).
- Leading quality over rounds 5-7 was 27 of 36 (75 percent), against 20 of 24 (83 percent) for the full 0.26 in round 4. Two failures were P0, both in round 5: B.5.2 called unverified facts known, or replaced the comparison with a majority rule. All other failures were Q1 = 1, mostly condition (e): a deadline or first action left as a placeholder in the saved block. Only 1 person quit in 36 conversations.
- Against the live server today (0 of 6 complete work products on 2026-12-14), the composition is a clear improvement. Whether it reaches 10 of 12 per method needs more conversations: B.3 alone ranged from 3 to 6 of 6 between rounds.

## Round 8: the same instruction with examples that no stand story uses (rules 0.27)

**Why.** The examples in 0.26 came from the stand's own stories (furniture workshop, varnish, a refund to a student, a written decision on a request). method-library 7d73e54 dropped the stand's leading rules for this reason: the model could copy those examples into other topics, and stand stories on the same topics would be tested against their own answer key. Owner's instruction on 2026-12-15: rewrite the examples and rerun.

**Change.** `tools/instruction-live-leading-0.27.json` is the round-7 instruction with 11 example passages replaced by examples from a domain that no story in `scenarios.json` mentions (a garden diary and seedlings, a painted fence, money back to a bicycle buyer). Each example keeps its form: a physical thing first, then its state. No rule changed. Plan: `tools/source-trial-f17-r8.plan`, the same 12 story and persona pairs as round 7.

| Round | Rules | Passed | B.3 | B.5.2 | Saving notice | Quit |
|---|---|---|---|---|---|---|
| 7 | 0.26 (stand examples) | 8 of 12 | 3 of 6 | 5 of 6 | 11 of 11 | 0 |
| 8 | 0.27 (neutral examples) | 9 of 12 | 5 of 6 | 4 of 6 | 12 of 12 | 0 |

- Not worse than round 7. All three failures are Q1 = 1 with P0 met: one work-product condition missing (a done sign an outsider cannot check, or a deadline or first action missing from the saved block).
- No example leaked: none of the new example words (fence, seedling, greenhouse, bicycle, garden diary, paint) appears in any round-8 conversation; none of the old ones appeared in round 7.
- Rounds 5-8 together: 36 of 48 complete work products under the composition of method-library #43, against 0 of 6 under the live instruction on 2026-12-14.
