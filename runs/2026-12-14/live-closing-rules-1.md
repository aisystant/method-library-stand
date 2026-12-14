# Live check of the shortened closing rules (closing-rules-1), 2026-12-14

**Question.** Do the shortened closing rules shipped in method-library #38 (`src/closing-rules.ts`, `closing-rules-1`, server 1.3.0) make the assistant ask the two closing questions with the saving notice and record the outcome correctly, against the live server?

**Setup.** Tested object: Claude Code (subscription, alias `sonnet`) connected only to `https://open.aisystant.com/mcp`, no instruction patch, no proxy. Evaluator: `quality`. Three live cards: the Evaporating Cloud (S1) and the DEP extraction method `iwe:DP.METHOD.053` (S4, S7b). Patient persona (`patience: high`) so conversations can reach the end; two controls with scripted end answers (`no`, `ambiguous`). Scenario variants were added for this check (`*-patient`, `S4-dep-vague-worry-end-no`, `S1-cloud-needed-end-ambiguous`). Eight conversations, records `*-live130-*`.

**Result.**

| Check | Result |
|---|---|
| Conversation reached the closing questions | 6 of 8; the two misses are both S1 (cloud) runs cut by the stand's 30-turn limit inside step 6 of the card, before the end; not a closing-rules failure |
| Saving notice in the same message as the two questions | 6 of 6 |
| `record_outcome` called once, schema 2.0, after the person's reply | 6 of 6 |
| Person's answers recorded as given (including the scripted `no`) | 6 of 6 |
| Self-check "all five conditions met" if and only if Evaluator Q1 = 2 | 6 of 6 (no run reached Q1 = 2; no self-check claimed all five) |
| Verification page | offered in 2 of 6 (sampling 1 in 5); the stand could not open it: the page answers 403 to the stand's HTTP client, while a browser gets the page; the page answer was therefore not submitted |

**Findings.**

1. The closing part works on the live server as written: notice, two questions, one `record_outcome`, answers as given, a conservative self-check.
2. `difficulty_resolved` was `unknown` in 6 of 6. Criteria 2.2 judge it against a sign of resolution agreed with the person before choosing a product; the live server does not ship the stand's leading rules that ask for such a sign, so the assistant never has one. With the current server instructions this assessment carries no information.
3. Leading quality, not the ending: Q1 was 1 in every evaluated run (no choice among two or three work products, often no checkable done sign or deadline in one block); the Tester answered "clear and convenient: no, too many questions" in 6 of 6. The cloud card's step 6 wording was judged to reverse the assumption test in 2 runs (floor P0 violated).
4. Each recorded conversation left one real outcome record in the live database on 2026-12-14 (6 records, 2 sampled for the page). Exclude day 2026-12-14 from the first live summary.
