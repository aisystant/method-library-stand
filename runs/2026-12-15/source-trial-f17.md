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
