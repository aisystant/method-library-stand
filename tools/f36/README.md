# F36: modes of leading and two layers of hints (WP-608)

Question: does an AI lead a person better by the author's text alone, with hints common to all methods (universal part), or with both the common hints and hints of the given method (special part)?

**Files.** `universal-1.0.txt` to `universal-1.3.txt`: the universal part; `../f36-*.json`: the same as instruction patches; `../../prompts/tester-modes.md`, `../../prompts/evaluator-modes.md`: the played person and the evaluation by mode; `run_round.sh`: one round; `results/`: summaries. Card drafts are not stored in this repository.

**Modes.** LOOK (curious, up to 5 minutes), LEARN (first time or not mastered, about 25 minutes), WORK (knows the method, as fast as possible), CAREFUL LEARN (a real urgent matter, does not want to study).

**Pass.** The author's method is kept, the result suits the mode in full, and no other characteristic (understanding, own words, difficulty, attention, level, steering) is 0. Stricter than Q1=2 of F35: the numbers are not comparable.

## Results

| round | stories | model | bare AI | author text | author + universal | author + universal + special | live server now |
|---|---|---|---|---|---|---|---|
| 2 (universal 1.1) | 7, used for tuning | Opus | 1/14 | 6/14 | 6/14 | 11/14 | 5/14 |
| 3 (universal 1.2) | 7 new, not used before | Opus | | | | 8/14 | 2/14 |
| 3 (universal 1.2) | 7 new, not used before | Sonnet | | | | 9/14 | 2/14 |
| 4 (universal 1.3) | the same 14 | Opus and Sonnet | | | | 37/56 | |

New stories, both models: 17/28 against 4/28 (Fisher exact, two-sided, p = 0.0007). Round 2 differences are within chance (11/14 against 5/14: p = 0.054; against 6/14: p = 0.12).

Round 4 by case, of 8: look 6, look with a real case 8, change of method 6, hard but right method 6, learn 4, work 4, urgent 3.

## Limits

- Round 1 is void as a measurement: the played person quit when shown the finished document (36 of 46 quits). Fixed in `tester-modes.md` before round 2.
- The wording changes 1.2 to 1.3 gave no measurable gain (17/28 again on the second set). The rule "under 100 words" is not followed: the mean stays near 150.
- Person and evaluator are played by one model, and the evaluator was not calibrated against a human.
- "Live server now" ran with the released cards, "author" arms with a new translation of the cloud; the arms differ in text as well as in hints.
- Minutes are not measured; modes are judged by messages.
- M2-learn and M2-stay had past calendar dates in round 3; removed before round 4.
