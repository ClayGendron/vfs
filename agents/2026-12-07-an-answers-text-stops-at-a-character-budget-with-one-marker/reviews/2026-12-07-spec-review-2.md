# Spec review: an answer's text stops at a character budget with one marker, keeps every error, and never hides a row behind its key

Reviewed by a fresh reader that did not write the spec. This is a second read: [the first review](2026-12-07-spec-review.md), at `bc23d22d`, ended "Not yet: H1, M1 and M2", and the revision read here is [the spec](../spec.md) at commit `03d5cb12`, whose amendment is `git diff 3d578fa9 03d5cb12` over the spec, the first review's Disposition and a new probe, `probes/budget_model.py` (EXECUTED: the diff was read in full). Read with it: the Disposition of the first review; the documents the first review read, again where the amendment cites them, namely ruling 46 and ruling 74 of [the write-up of the rulings](../../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), decision 4 of [the wire adapter](../../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md) at its line 61, decision 6 and choice 3 of [the clipped-output spec](../../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), `src/vfs/paths.py:831-867` and `src/vfs/results/render.py:479-501`. Not read: any summary of the amendment beyond the Disposition, any account of how it was written, any expected verdict; none was offered. Probes run: (1) `probes/budget_model.py`, which prints every figure the amended Tests name; (2) an independent model written for this review from the spec's words alone, `mine.py` and `mine2.py` in the review's scratch folder, which reimplements decisions 4, 5, 6, 13 and 18 over the text `dev` renders and reproduces every figure checked: the worked `ls` example (198 characters), the worked `Run` example (149), the 2,000-row page under 1,530 (100 rows kept, `more: after=/big/f0099.md`) and under 1,505 (100 rows, no `more:` line), the same page under 120 (the marker alone, 27999 and 2000), the band of budgets that keep exactly 100 rows (1,527 to 1,540; 1,526 keeps 99 and 1,541 keeps 101), the tree node (146 to 162 keep exactly `t`, `a/` and `b.md`, and 150 prints `more: after=/t/a`), the table layout (997 characters, 22 rows, 178 remaining, `more: after=/big/f0021.md`), the read of 5,000 lines (1,992), the line of 1,000 printed lines and the `cat` message (497 characters, 37 lines, 8644 and 964), the `exec` run ending in `end` (118 lines kept, 167 and 83, 298 characters), the 300-character delete (`[output truncated: 308 characters removed, 1 row remaining]`) and `Deleted /a` under 9 returned whole; (3) the same independent model on a read whose content ends in blank lines, which found the edge of N1. Time box: 45 minutes, since the spec changes the public surface of every answer type; every step was reached, and the stop came after the lint run on this file. Not reached: the blocks of `stat`, `grep`, `search`, the walk and the grant table were reasoned over and not modelled, as the spec's own "Not checked" says of them.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is each of the twelve findings closed where it was named, not only in the Disposition.** Yes, all twelve, each read in the amended spec at the place the finding named (READ, the diff; detail under "Findings of the first read, re-read"). The numbers the rewritten tests carry were re-derived by the independent model (EXECUTED, probe 2).
2. **Does the amendment open a new defect.** Two edges, both Low, both in the newline rule of decision 5 and the placement rule of decision 6, and neither changes a length, a count or a bound. N1: decision 11 now says a block's text never ends in the body's separator, which a multi-row `read` whose content ends in a blank line contradicts, and one named `test_cut.py` fixture contradicts it too. N2: a partial block whose kept prefix ends on an empty line ends in `\n`, so decision 6 sets the marker directly after it and the kept empty line cannot be seen; the separator before a block of which no line is kept is not stated either. The rule for when a cut is not made holds at every threshold tried: at the budget equal to the unbudgeted length the text is returned whole, one below it the cut is made whenever the reservation fits, and where the reservation does not fit the text is returned whole unless the cut shortens it (EXECUTED, probe 2, and INFERRED: when the reservation fits and the text is over the budget, the cut text is at most the budget and so shorter). The row counts hold in every arrangement modelled, and the new one-path action row is the wire adapter's own count (READ, its line 61). The marker starts its own line in every case tried: kept text ending in `\n`, kept text without it, nothing kept, a `Run` with and without facts, a last printed line with and without its newline (EXECUTED, probe 2).
3. **Do the numbers the tests name hold.** Yes, every figure checked, by an independent model and not only by the author's (EXECUTED, probes 1 and 2; the list is in the opening paragraph). The reconcile node's bound, a reservation of at most 119 with no tail for a body under 100,000 characters and 100 rows under the longest hint, checks by hand: 19 + 5 + 21 + 3 + 17 + 52 + 1 = 118 characters of marker and one newline (INFERRED, the `grep` hint of decision 8 being the longest at 52).
4. **Is every decision buildable with nothing left to invent.** Yes, once N1 and N2's sentences are written in; each is one sentence, and both cases give a text of the same length and the same two counts whichever way the build reads them, so neither is a choice that changes behaviour a test pins (INFERRED from probe 3).

## Decisions, one line each

1. Decisions 1 to 3, 7 to 10, 13 and 23 to 27: unchanged in substance from the first read, where each held; decision 2's precedent is now the roadmap's keyword form (READ).
2. Decision 4: holds; the reservation now names a `Run`'s newline after the marker, and the rule that a cut shortens the text closes M1 (EXECUTED, probe 2 at `Deleted /a` under 9, an empty `ls` with twenty warnings under 50, an empty `Run` with one warning under 5).
3. Decision 5: holds; one newline rule for every arrangement and `render_output`, with N1 and N2's write-ins (READ, `spec.md:58`).
4. Decision 6: holds; the marker's placement is stated and both worked examples reproduce (EXECUTED, probe 2), with N2's write-in.
5. Decision 11: holds; `paths` is `str(row.path)`, and the one-path action line counts one row, as the wire adapter's decision 4 does (READ, `spec.md:76`; the wire adapter at its line 61); the separator clause is N1.
6. Decision 12: holds; the empty answer's word is routed to decision 4's rule (READ, `spec.md:94`).
7. Decision 18: holds; the blocks of a line's output join to `output` exactly, and `LINE_HINT` cites ruling 46 (READ, `spec.md:99`; the write-up's row 46).
8. Decision 25: holds on ruling 74, now a decision and not a choice (READ).
9. Decision 28: holds; the seam test is now that the budgeted text is shorter, matching decision 4, and what the seam does not give a two-file save is stated (READ, `spec.md:121`).
10. Choices to confirm 1 to 5: each names its sides, takes the cheaper to reverse, and none is settled the other way by a ruling on record (READ, the write-up's rows 46 and 74).

## Acceptance criteria, countable as written

1. The four new `test_cut.py` nodes: countable at the allowance layer, and each figure holds by hand (`abc\n` under 3 keeps nothing, under 4 keeps it; `a\n` and `b` under 2 keep `a\n`, removing 1 and 1; `x\ny\n` and `z` under 4 keep `x\ny\n`, under 3 keep `x`), with N1 on the last fixture.
2. `TestRenderBudget::test_the_marker_is_one_line_after_the_kept_body_and_before_the_tail`: countable, 997 characters and 178 rows (EXECUTED, probe 2).
3. `TestRenderBudget::test_a_read_is_cut_at_a_line_boundary_and_counts_what_it_removed`: countable, 1,992 characters (EXECUTED, probe 2).
4. `TestRenderBudget::test_rows_remaining_and_characters_removed_reconcile_in_every_arrangement`: countable; half of a body of at least 1,000 characters always exceeds the reservation of at most 119 (INFERRED, Question 3).
5. `TestRenderBudget::test_a_cut_that_would_lengthen_the_text_is_not_made`: countable; the `grep` case the model did not run holds by hand, since `(no matches)` is 12 characters and any marker is longer (INFERRED).
6. `TestRenderBudget::test_every_renderer_checks_its_budget`: countable; closes L7.
7. `TestRenderBudget::test_the_marker_hint_follows_the_op`: countable; 396 and 389 characters under 400, and the 300-character delete (EXECUTED, probes 1 and 2).
8. `TestText`, four nodes: countable; 1,530, 1,505, 120 and the tree under 150 each reproduce (EXECUTED, probe 2).
9. `test_execution.py`, four nodes: countable; 497, 149 and 298 characters reproduce (EXECUTED, probe 2).
10. `tests/shell/test_host.py::test_a_line_result_under_a_budget_cuts_its_output_by_lines_and_keeps_its_facts`: countable; it equals the `Run` node, 497 characters, since the line prints the same streams and fact (EXECUTED, `probes/line.py` and probe 2).
11. Every other node: as at the first read, countable.

## The tests and the scope

- Scope: one pull request, green at its end; the amendment adds five test nodes and no module (READ, Scope).
- Depends on: unchanged from the first read; everything it rests on is built on `dev`, and the wire adapter, unit 167-4, the slice marker and the clipped-output spec are specified and not built and are not waited for (READ).

## Scale and the production posture

- Unchanged from the first read: everything rides one render per verb call, grows with the rows the call returned, and is bounded by them; the rule that a cut shortens the text adds one length comparison (INFERRED).

## Constitution and AGENTS.md checks

- Primitives: none manipulated; no sixth first-class thing (INFERRED).
- Posture: no numpy, no designed cap, imports at the top, no validating `assert`, counts and never clocks; the amendment touches none of these (READ).

## Premortem

1. The build reads "never ending in the body's separator" as a rule to enforce and strips the trailing blank line of a read's content from its block, so the unbudgeted text of a multi-row read changes; became N1.
2. A cut of a read lands just after an empty line, and the text shows one blank line fewer than N says was kept; became N2.
3. A test budget drifts with a fixture's path length and cuts nothing; checked clean: every budget the Tests name was reproduced by an independent model, and the spec requires a changed fixture to be re-run on the model.

## Findings, most severe first

Findings of the first read, re-read:

1. **H1, a block that ends in its newline: closed.** Decision 5 states one rule (a one-line block is kept whole or not at all; a partial block keeps k lines without the `\n` after the k-th), decision 6 places the marker, decision 11 and decision 18 match, Terms says a final `\n` starts no line, and three `test_cut.py` nodes and `test_the_marker_of_a_run_starts_its_own_line` pin it (READ, `spec.md:27`, `:58`, `:59`, `:76`, `:99`; EXECUTED, probe 2). READ, confirmed.
2. **M1, a cut that lengthens the text: closed.** Decision 4 makes a cut only when it shortens the text and names the three bodies returned whole; the outcome states the bound in the same words; `test_a_cut_that_would_lengthen_the_text_is_not_made` pins it (READ, `spec.md:57`, `:176`; EXECUTED, probe 2). READ, confirmed.
3. **M2, two tests that could not cut: closed.** The tree node is rewritten over a hundred `/t/a-cNN.md` files under 150, the last-line node moved to `cut_body` with a `Run` node of 200 lines and `end` under 300, and every budget named carries its count (READ, `spec.md:189`, `:198`; EXECUTED, probe 2). READ, confirmed.
4. **L1 to L9: closed**, each as its fix text said: L1 at decision 11, L2 at decisions 18 and 25 with choices 1 and 3 removed, L3 at choice 3, L4 and L5 at decision 28, L6 at decision 2, L7 by `test_every_renderer_checks_its_budget`, L8 at the `TestText` heading, L9 in the outcome (READ, the diff). READ, confirmed.

New findings:

1. **N1, Low. "Never ending in the body's separator" is false for a read and for a named fixture** (`agents/2026-12-07-an-answers-text-stops-at-a-character-budget-with-one-marker/spec.md:76`, decision 11; `:159`, `test_a_kept_whole_block_keeps_its_final_newline`): a multi-row `read` draws each block as `f"==> {o.path} <==\n{_read_body(o)}"` joined by `"\n\n"` (READ, `src/vfs/results/render.py:491-492`), so a content ending in a blank line gives a block ending in the separator itself; and the `test_cut.py` fixture puts a block `x\ny\n` before the newline separator. A build that enforces the clause would change the unbudgeted text, against decision 11's own "the string each arrangement returns today". Fix text, replacing the parenthesis after `text: str` in decision 11: "(whole lines, exactly as the arrangement draws them, so it ends in `"\n"` only where the drawn text does, and may end in the body's separator where a read's content ends in a blank line)".
2. **N2, Low. A kept empty line, and the separator before a block of which nothing is kept** (`agents/2026-12-07-an-answers-text-stops-at-a-character-budget-with-one-marker/spec.md:58`, decision 5; `:59`, decision 6): a partial block whose k-th kept line is empty ends in `\n`, so decision 6 sets the marker directly after it; a content `l1\nl2\n\n\n` followed by a long line, cut after its fourth line, renders `l1\nl2\n\n[output truncated: …]`, one blank line shown for two kept, and a cut after the third renders the same text as a cut after the second (EXECUTED, probe 3). Decision 5 also does not say that the separator before the first block that does not fit is kept only with a line of that block. Lengths, counts and bounds are unchanged either way. Fix text, at the end of decision 5: "The separator before a block is kept only with at least one line of that block." And in decision 6, replacing "one `"\n"` sits between the kept text and the marker when the kept text does not end in `"\n"`, nothing when it does": "one `"\n"` sits between the kept text and the marker, unless the kept text ends with a block kept whole whose text ends in `"\n"`, when nothing does; so a kept empty line always shows". The reservation of decision 4 already holds that newline.

## Checked and found clean

- Every figure the amended Tests name, by an independent model (EXECUTED, probe 2; the opening paragraph lists them).
- The thresholds of the rule that a cut shortens the text, at the budget one below, at and one above the unbudgeted length and the reservation, on the 2,000-row page and the tree (EXECUTED, probe 2).
- A last printed line with and without its newline, a `Run` that printed nothing, a body of one block, a tail larger than the budget (EXECUTED, probe 2; READ, `spec.md:176`).
- The one-path action row against the wire adapter's decision 4, "A named single action … finishes its row" (READ, its line 61).
- The new `address_of` citation (READ, `src/vfs/paths.py:867`).

## Disposition

Answered on 2026-12-07 at the build, by the fix text of each finding.

- N1: fixed: decision 11's parenthesis after `text: str` takes the fix text; a block's text is exactly what the arrangement draws and may end in the body's separator.
- N2: fixed: decision 5 ends with "The separator before a block is kept only with at least one line of that block.", and decision 6 places one `\n` before the marker unless the kept text ends with a block kept whole whose text ends in `\n`.

## Verdict

Fit to build: H1, M1, M2 and L1 to L9 are closed and confirmed, and the two new findings are Lows whose fix text can be written in at the build. On `03d5cb12`.
