# Spec review: Grep and the index pass name a file they could not read and go on

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 9](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md), whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `cb448d58fa2b`, with [the plan](../plan.md) whole, [part 2](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) at decisions 5 to 10, [the source on a pass and a damaged body](../../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md) and the tree. The other three sources were not opened. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached inside it. The saved outputs of the part's three probes were read. The stamp probe was run again and gave the same output. Two throwaway probes were run on SQLite. The first compared the pending rows of `grep`'s first scan with the record of `search` where one PDF waits beneath `/tmp`, wrote a file at the seam `before-chunk-split`, raised a driver's error from a read after the publish, damaged a chunk row, and put a rendering back to pending where its bytes are gone. The second tried to repair a damaged chunk row by writing the file again, and asked `read` about a damaged text. Labels: EXECUTED means run for this review; READ means read in the file cited, at `0b0dbfda`; INFERRED means reasoning.

## Questions put to the review, answered first

1. **The seven columns and the deleted rows.** They leave no such state for a damaged text or rendering. The seven columns are written by one function from both places. `encoded` false keeps the file on the side that both verbs scan, and the old postings and `lex_docs` rows are dropped by the join on `encoded` (READ, `search.py:640`, `grep.py:738`). No probe for work takes the row up again, since each asks for `indexable` (READ, `indexing.py:1070`, `:1156`, `:1168`). A repair clears `chunked`, and the null hash makes the split happen (EXECUTED, the stamp probe). Damage found by the build is stamped in the publish, after the word index was built from the healthy files alone, so the order is safe (READ, `indexing.py:561-565`). A damaged chunk row is another matter: the part leaves it out and names a repair that does not work (M3).
2. **A rendering put back to pending.** No pass renders it for ever, since every text a renderer gives is cleaned of lone surrogates before it is stored (READ, `src/vfs/rendering/seam.py:231-242`). One state is rendered by no pass: a file whose own bytes are gone stays pending, and each pass says "run rebuild again" (EXECUTED) (L1).
3. **The two counts.** They are not equal in every scope. Where the store keeps session folders, `grep` counts a pending binary beneath `/tmp` and `search` does not, with `allow_scan` and without it: 2 against 1 (EXECUTED) (M1). Under a cut the count is a floor with `exact` false in both. The floors may differ, since `grep`'s scan has only the budget the index side left, and that is honest. The trash view counts nothing in both.
4. **The way of the record.** It is exact enough to build. A redriven slice sets `next_retired` again and is adopted once. A lost publish is not added. A later phase that answers a failure keeps the record. A later phase that raises loses it, and no later pass names those files (M2).
5. **U+FFFD before the strict decode.** Sound. A served region starts and ends at a line's edge (READ, `crates/vfs-core/src/verify.rs:123-146`), and a newline byte is never part of a longer UTF-8 sequence, so a bad sequence lies whole inside a region and always leaves U+FFFD there. A healthy file with that character is cleared by the strict decode. `MatchSpan` is unchanged. The other callers of the matcher hand it `str`, and the parity bodies hold no damage (READ, `tests/pattern_matching/test_matcher_parity.py`).
6. **The record through part 2.** Yes. A file is named in `path` and `data["paths"]` alone, both of which decision 6 of part 2 judges and decision 8 rebases. The message holds counts alone. The counts stay the mount's, which the plan rules.

The standing questions. (a) A builder would guess at two things: what becomes of the record when a phase raises (M2), and how the record joins an answer without dropping its reports (L2). (b) The facts hold but for M1, M3 and L4. (c) It contradicts no ruling without saying so; the departure for renderings is named. (d) The costs are multiplied and bounded. (e) Each new behaviour's test would fail first, and none reads a clock. One cannot be made at one of its two seams (L3).

## Decisions, one line each

- 1, one function for UTF-8: holds. Its stated agreement with `read` is looser than said (L4).
- 2, replacement in `hit_lines`: holds (question 5).
- 3, one warning a file: holds. The path is the reported one (READ, `descent.py:569`), and a warning does not change a shell line's exit status (READ, `src/vfs/shell/invocation.py:365-373`).
- 4, the count: the function and the place hold; the claim of one number does not (M1).
- 5, bytes decoded on the worker: holds. The three selects are the ones that read a stored body in a pass, with the lender of decision 7 (READ).
- 6, the stamp: holds (question 1). The select after the flip drops a file that a write reached first, since a write clears `chunked`.
- 7, the rendering made again: holds but for a file with no bytes (L1).
- 8, one record a pass: the shape and the count hold; the promise after a failure does not hold for a raised one (M2).

## Acceptance criteria, countable as written

- The matcher, the verb, the renderings and the rights: countable. Each names its file and test and compares a record, a row or a count of calls.
- The count: countable. No test holds a store that keeps session folders (M1).
- The pass: countable. The seven columns are read back, and bodies and statements are counted. `test_a_write_that_races_the_stamp_wins` can be made at `before-publish` alone (L3). `test_a_pass_that_fails_later_still_names_what_it_stamped` does not say whether the later phase answers or raises (M2).
- The tests that change: the case `[damaged_chunk]` that replaces part 2's works for `rebuild`, whose word build reads every chunk row (EXECUTED).

## The diagram and the scope

- The diagram: none, and the template for specs under `agents/` asks for none. A note.
- The scope: one pull request. The two halves share `strict_text` and its words, and the tree is green at its end. `backend.py` joins the Scope with M2.
- Dependencies: part 2 (reviewed, not built) and part 8 (drafted, not built). The shapes quoted from part 2 are in its decisions 6 to 10 as quoted. `tests/base/test_index_passes.py` is made by part 2.

## Scale and the production posture

- The flips, the select, the deletes and the reset of renderings are chunked by the declared budgets, so no statement grows with a 10,000-file batch. A slice holds at most 256 entries (READ, `indexing.py`, `CHUNK_SLICE_ENTRIES`).
- A pass with no damage sends no statement more. The index visit, 11,000,000 a day, gains a cast in a select list and moves its decode to the worker.
- A `grep`, a share of 150,000 calls a day, gains one short column and a walk of rows already in memory.
- The damaged pairs of a build are held in memory and grow with the damage, as `covered` does with the corpus. The bound of 4,096 paths cuts what is named and not what is stamped or counted.
- No table lock is taken, no lock is held longer in a healthy store, and no read waits.

## Constitution and AGENTS.md checks

- Primitives: it reads and stamps Entry rows and adds no sixth.
- No numpy, no designed cap on the corpus, no Python fallback for a kernel. Tests count and never time.
- Both engines: the damage is met on SQLite alone, since Postgres refuses the bytes (READ, the damage probe's output), and the count is tested on both.

## Premortem

- An operator is told that one damaged file never stops a pass, and a damaged chunk row stops every `rebuild` with no path named: M3.
- A pass stamps files, a later read raises, and nobody is ever told which files left the index: M2.
- The contract test of equal counts passes on a bare storage and the claim is false on the file system people use, which keeps session folders: M1.

## Findings, most severe first

1. **M1. `grep` and `search` give two numbers where a binary waits beneath `/tmp`** ([decision 4](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#4-a-grep-counts-the-binaries-that-wait-for-a-rendering-with-the-function-search-calls)). The text says that the first scan and `search` give one number. `search` hands its scan `index_bounds`, which leave out `/tmp` where the store keeps session folders (READ, `backend.py:825`, `search.py:544`), and `grep` hands none. With one PDF beneath `/tmp` and one outside, the first scan holds 2 pending rows and `search` says 1, and the same under `allow_scan` (EXECUTED). `grep` is the right one, since it does read those folders. The reason given for not counting the second scan is then wrong as well: a binary written beneath `/tmp` between a pass's render step and its chunk pass is stamped `encoded` while it is pending, so only the second scan holds it and `grep` would be silent about it (INFERRED). Consequence if built: a stated guarantee that is false on every file system with sessions. Closes with this text and its test:
   - In place of the bullet "The second scan": "**Both scans are counted.** The rows are the `admitted` rows of the first scan and of the second, for bodies the index never takes (`grep.py:420`). No row is in both, since the first reads rows that are not `encoded` and the second rows that are; where the first scan reads everything, the second does not run. `exact` is true only where each scan that ran was judged whole and did not overflow and the deadline stands."
   - Added after it: "**The two verbs count alike over what both read.** `search` never reads beneath `/tmp` where the store keeps session folders, and `grep` does. So `grep` counts a binary that waits there and `search` does not. Everywhere else the two numbers are equal while neither scan is cut."
   - In Tests, under the count: "`tests/storage/database/test_grep.py`: `test_a_pending_binary_beneath_tmp_is_counted_by_grep_alone[index]`, `[allow_scan]`, over a storage after `keep_session_folders()`, and `test_a_pending_binary_already_stamped_encoded_beneath_tmp_is_counted`, whose row is set by hand."
2. **M2. A phase that raises loses the record, and no later pass names the files** ([decision 8](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#8-a-pass-answers-one-record-for-all-the-damaged-files-it-stamped)). The text promises that a pass that fails after some slices committed still names their files. The `DamageMet` is a local of `rebuild` and `refresh`. `MaintenanceContext.rows` classifies nothing, so a driver's error in a read of the embed step or the signal phase is raised through both functions, after the slices and the publish committed (EXECUTED: an `OperationalError` left `rebuild` with the file already `chunked` and `encoded`). Decision 10 of part 2 catches it in `DatabaseStorage.rebuild` and `refresh`, outside the place where the record joins. The files are stamped by then, so they are never named. Consequence if built: files leave the index in silence, which is the fault the part ends. Closes with this text and its test:
   - In place of "`rebuild` and `refresh` in `maintenance.py` each make one and pass it down": "`MaintenanceContext` gains a field `damage: DamageMet`, made new for each pass by `_maintenance()` (`backend.py:1948`), which already builds one context a pass. `_chunk_slices`, `_gram_phases` and `_refresh_phases` add to it."
   - Added to "The record joins the answer at the outermost place": "Where a phase raises, `rebuild` and `refresh` add nothing, and the catch of part 2's decision 10 in `DatabaseStorage.rebuild` and `refresh` appends `context.damage.records()` to the refusal it answers. The two roads exclude each other, so the record is given once."
   - In Scope, In: "`src/vfs/storage/backends/database/backend.py`: the new field, and the record in the catch that part 2 makes."
   - In Tests, the later failure becomes two cases: "`test_a_pass_that_fails_later_still_names_what_it_stamped[answered]`, where a later phase answers a failure, and `[raised]`, where the embed step's read of the stored identity raises a driver's error."
3. **M3. A damaged chunk row still stops every `rebuild`, and the repair named does not repair it** ([Left as it is](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#left-as-it-is)). The text says that writing the file makes the chunk rows again. Writing the same text does not: the chunk hash still equals the text's, the pass keeps the old rows, and the next `rebuild` fails in the same way. Only another text repaired it (EXECUTED). The failure names no path, and `read` with `verify` finds the file healthy (EXECUTED), so nothing tells an operator which file to write. The text gives the case to part 4, whose spec does not mention it (READ). A disk fault meets a chunk row about as often as a body, since the two tables hold the same text (INFERRED). Leaving it out can stand, but not on a false repair and not under an outcome that says "never a call or a pass". Closes with this text:
   - In place of the bullet: "**A damaged chunk row** still fails every `rebuild` that has work to do, at the word build, and the failure names no file (EXECUTED). `read` with `verify` does not find it, since it checks the body. Writing the same text again does not help: its chunk hash still stands, so the old rows are kept (EXECUTED). A different text, or a new chunk generation, makes the rows again. No part takes this case yet."
   - The first line of the outcome becomes: "One damaged or unrendered file body costs a warning, never a call or a pass."
   - Added to Choices to confirm: "9. **A damaged chunk row still stops a `rebuild`.** The other side reads the chunk rows as bytes in the word build and splits the file again when one is damaged. Side taken: left out, since it changes `lexical.py`, which is part 4's. It can be added later and changes no answer."
4. **L1. A rendering whose file has lost its bytes waits for ever** ([decision 7](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#7-a-pass-makes-a-damaged-rendering-again)). `render_rows` skips a row with no stored bytes (READ, `render.py`), so after the reset each pass warns that one binary is pending and to run it again (EXECUTED), and the damaged text that `grep` could still search is gone. Fix text, added after "It cannot go round for ever": "One file is never rendered: one whose row of `vfs_blobs` is missing. Step 4 leaves such a file out: its select of the renderings also asks that the row of `vfs_blobs` exists. The file then keeps its damaged text under the stamp of a damaged text, `grep` still reads it, and `read` of its bytes reports them missing. It counts under `renderings`." And in `test_render.py`: "`test_a_damaged_rendering_with_no_stored_bytes_is_stamped_and_not_put_back`."
5. **L2. The helper that joins records drops the reports** ([decision 8](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#8-a-pass-answers-one-record-for-all-the-damaged-files-it-stamped)). `with_notes` builds a `Maintenance` of `ops` and `errors` alone and puts the notes first (READ, `maintenance.py`), and `_rebuild_phases` and `_refresh_phases` answer a `rendering` report. Fix text: "The record is appended with `result.model_copy(update={"errors": ...})`, in the type the field has, and not with `with_notes`, which would drop the `rendering` report and put the record first. A test compares `rendering` in a pass that both renders a file and meets a damaged one."
6. **L3. The race cannot be made at `before-chunk-split`** ([Tests](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#tests)). The damage exists on SQLite alone, and there a slice holds the one writer from its start: a write at that seam was refused as a conflict after four attempts (EXECUTED). Fix text: "`test_a_write_that_races_the_stamp_wins[rebuild]`, `[refresh]`: the file is written at `before-publish`, where the pass holds no transaction. The stamp misses, the file stays to be chunked, and no record names it. In the chunk pass no write can come between on SQLite, whose slice holds the writer; the guard there is the one that every flip has."
7. **L4. `read` seldom says that a damaged text is not UTF-8** ([Builds on](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#builds-on)). A changed byte also breaks the recorded hash, which is judged first, so `read` answers "the body does not match its recorded hash" (EXECUTED). The words of the constant are answered only where the hash agrees (READ, `integrity.py`, `screen`). Fix text, added to that bullet: "For a text whose bytes changed after it was written, `read` answers the hash first: `the body does not match its recorded hash`. `grep` and a pass check no hash, so they say what they saw, that the text is not UTF-8. For a rendering, which has no recorded hash, the words are the same."

## Checked and found clean

- What the code does today: the reads, the failures and their words, against the saved outputs and the tree.
- The version guard, the liveness term and the statement budgets of `_flip_flags`, and that a null can be set through its guarded form.
- The condition of the publish: `publish_delta` with nothing kept or posted sends its compare-and-set and moves the generation, which is wanted, since a `grep` in flight must see it.
- `state.damaged` assigned and not appended: a build that ran again after a rival leaves none of the first run's files.
- The lender: a damaged lowest donor costs one more render and no more.
- The double of `_delta_scans` in `plan_store.py` passes its arguments on, as stated.
- The new `profile` argument of `build_epoch` has one caller in `src/` and none in `tests/` (READ). Its position is free.
- Choices 1 to 8 each name the other side and take the side that can be changed later. Choice 7 of the plan is taken as ruled.
- A note: a strict decode of a whole body on the loop, where a healthy file's served line holds U+FFFD, is the cost that serving `content` has today.

## Disposition

2026-12-25, after round 1. The states behind M1, M2, M3, L1, L3 and L4 were run again by [a saved probe](../probes/part-9/what_the_review_asked_to_be_run.py), whose [output](../probes/part-9/what_the_review_asked_to_be_run_output.md) agrees with each finding.

- **M1**: taken in decision 4, Tests, the docs, "Earlier decisions this reverses" and choice 10: both scans are counted, and the two verbs count alike over what both read. The row that was INFERRED is EXECUTED: a PDF written between the render step and the chunk pass is left `encoded` and pending. One departure: `exact` is also false where the second scan was left out for want of room, with a test of its own. The bullet on a skipped overlay is corrected for that row.
- **M2**: taken in decision 8, Scope and Tests: the record is collected on `MaintenanceContext.damage`, and part 2's catch appends it to its refusal. One departure: the field has a default factory, so `_maintenance()` is not edited. A pass that ends with no answer at all, and a commit in doubt, are named under "Left as it is".
- **M3**: taken in "The outcome wanted", "Left as it is", Scope and choice 9: the false repair is gone and the case is left out openly. One fact is added: a `search` that serves the damaged chunk fails too (EXECUTED).
- **L1**: taken in decisions 6 and 7 and Tests: a file with no stored bytes is stamped and not put back. The check rides on the select of step 2, and the words of the record say that a rendering is made again where the bytes are stored.
- **L2**: taken in decision 8 and Tests, as written.
- **L3**: taken in Tests, as written.
- **L4**: taken in "Builds on" and decision 1, with one test that holds both answers.

## Round 2

Dated 2026-12-25, the last round. The amended text, an uncommitted draft over `0b0dbfda` whose SHA-256 begins `65d596e48ad9`, was read whole from the working tree against round 1, its Disposition, the saved output of the review probe, and decisions 6 to 10 of [part 2](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md). `src/` and `tests/` are the same at the checkout's commit as at `0b0dbfda`. One throwaway probe was run: decisions 5 to 8 were built from the text alone in a scratch copy of the package, and `rebuild` and `refresh` were run over it on SQLite ("the prototype"). It leaves out decisions 1 to 4, the catch of part 2, and Postgres. The labels are those of the first paragraph.

- **M1: closed.** Both scans are counted, and the text says where the two verbs differ and why. No row is in both scans: the second asks for `encoded` rows and the first, with the index, for the others (READ, `scope.py:337-342`). One word of the rule for `exact` is loose (L5).
- **M2: closed.** The record is collected on the context. The field with a default factory stands after `run_retention`, which has a default as well, so no caller of the class changes (EXECUTED, the prototype). The catch of part 2 stays INFERRED, since it is not built, and the case `[raised]` holds it.
- **M3: closed.** The false repair is gone, the outcome speaks of a file body, and choice 9 names the other side. The added fact on `search` agrees with the saved output.
- **L1: closed.** A rendering with no stored bytes keeps its text, is found by `grep`, and is named by one pass and by neither of the next two (EXECUTED, the prototype).
- **L2, L3, L4: closed.** `model_copy` keeps the report, the race is made at `before-publish`, and the two answers of `read` and `grep` are told apart.

**The questions put to this round, answered.**

1. **The seven columns: no such state was found** (EXECUTED, the prototype). Damage met by the chunk pass and by the build, in `rebuild` and in `refresh`, leaves all seven values, no chunk row and no fresh row. `grep` and `search` find the word that came with the damage. A second pass says nothing. The same healthy text written again is split, indexed and found, after a `refresh` and after a later `rebuild`. A damaged chunk row stays outside, and is now said to be.
2. **Put back to pending: neither.** The next pass renders the file and the third does nothing, for both passes and from both places (EXECUTED, the prototype).
3. **The two counts.** Equal where both verbs read the same files and neither scan is cut. Under `allow_scan` the scan of `grep` reads indexed files too, so it is cut sooner, and the text says that a cut count is a floor. The trash view counts nothing in both.
4. **The way of the record: exact enough to build.** It was built from the text with no guess. A write at `before-publish` leaves no stamp and no record (EXECUTED, the prototype). A slice or a build that ran again assigns its value anew, and a failed publish never reaches the line that adds it (READ, `maintenance.py`). A later phase that fails leaves the context untouched (INFERRED).
5. **U+FFFD before the strict decode: sound**, as round 1 found. The amendment does not touch it.
6. **The filter of part 2: yes.** The amended words of the message still hold counts and no path. `path` and `data["paths"]` are the two places that decisions 6 to 8 of part 2 judge and rebase (READ).

**The departures, judged.**

- **`exact` is false where the second scan was left out for want of room: sound**, and more honest than the fix text of M1. Its bracket needs one more condition (L5).
- **The default factory: sound**, and smaller than the edit it replaces.
- **The check for stored bytes on the select of step 2: sound.** It reads the key alone, one seek a damaged file.
- A note on that rule: "Nothing could render it" is a little too strong. A healthy twin of the same bytes could lend its text without them (READ, `render_rows`). The side taken loses nothing, since the damaged text is still searched.

**L5 (new, Low). The bracket in the rule for `exact` is true of a scan that reads everything** ([decision 4](../part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md#4-a-grep-counts-the-binaries-that-wait-for-a-rendering-with-the-function-search-calls)). Under `allow_scan` or an inverted match the second scan never runs, and nothing was left out. Coded as the bracket says, such a call whose first scan fills the budget exactly, with nothing cut, would say "at least" of an exact number. Fix text, in place of "(`room` at 0 with directories in `kept_out`)": "(`room` at 0 with directories in `kept_out`, where the first scan did not read everything)".

Not reached: nothing that a decision rests on. The tests of the spec were read and not written.

Disposition of round 2, on 2026-12-25: **L5** is taken in decision 4 as written, with the reason beside it and one test in two cases, `test_a_scan_of_everything_that_fills_its_budget_exactly_is_exact`; the note on a healthy twin is taken in decision 7, whose rule does not change; M1 to M3 and L1 to L4 stand closed; no third round is held.

## Verdict

Not yet: M1, M2 and M3, on the draft whose SHA-256 begins `cb448d58fa2b`. The design of the stamp, the replaced line and the one record is sound, no High stands, and each finding carries the text that closes it.

2026-12-25, round 2, re-read on the amended draft whose SHA-256 begins `65d596e48ad9`: Fit to build. M1 to M3 and L1 to L4 are closed. L5 is a write-in, and its fix text closes it as it stands.
