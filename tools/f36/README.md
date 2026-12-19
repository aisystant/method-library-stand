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

## Second version: measures after the pilot's review, 19 December

The pilot (author of the methods) rated six conversations; the first evaluator agreed on two. Its numbers above do not show benefit to a person. Changed since:

- **Evaluator**: helped, report, next_products, false_choice, whole_matter, together, facts, ease, steering. On the same six conversations it agrees on about five, but the expectations of three of them were updated with the pilot's remarks, so this is not an independent check.
- **Hints 2.x**: the assistant may call a choice false and ask "why not both?"; learning happens while doing; the session ends with a "Work session report"; a handover covers all matters.
- **Stories R-***: invented people in situations of the kind heard at program meetings; R-real is the control where the choice is real.

**Delivery defect found.** Claude Code 2.1.353 shows the model only the first 4096 characters of a server's instructions (the live ones have 15934). In rounds 1 to 7 the universal part was mostly cut off, so those rounds do not test it. From 2.1 on it is delivered inside the `read` result (section "How to lead" of the card drafts; `../f36-in-read-*.json` leaves a pointer in the instructions).

| round | hints | stories | new | live server now |
|---|---|---|---|---|
| 8 | 2.1 in read | 9 R-*, one run each, Opus | 3/9 | 2/9 |
| 9 | 2.2 in read | 9 R-*, two runs each, Opus | 10/18 | not run |

Round 9 by method actually opened: Evaporating Cloud 8/10, curious person 1/2, the other three stories 1/6. In those six conversations the assistant never opened OPS.4 or E.13: for the conference it took the general FPF entry, for the shift it did not search. The next bottleneck is the choice of the method, not the leading.

Limits: one or two runs per cell; hints 2.1 and 2.2 were tuned on these same stories; Opus only; person and evaluator are one model. R-tasks and the first facts line of R-evening were reworded after round 9.
