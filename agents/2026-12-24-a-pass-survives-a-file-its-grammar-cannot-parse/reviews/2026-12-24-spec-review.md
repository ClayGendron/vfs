# Spec review: a pass survives a file its grammar cannot parse

The reviewer is a fresh sub-agent of the author's session and not the author. The spec is [the worker-process design](../spec.md), read at `aee35c19`. The reviewer was given the spec, [study 01](../studies/01-what-bounds-a-parse-and-what-contains-an-abort.md), [study 02](../studies/02-a-worker-process-contains-every-fault-found-with-no-patch-and-costs-ten-milliseconds-a-death.md), the spikes, [the review of the superseded design](2026-12-24-spec-review-of-the-superseded-in-process-design.md), two drafts, the rulings, and a list of places to check. No expected verdict was given, and no transcript or reasoning of the author. The live tree was the worktree, whose `src/`, `tests/` and `crates/` are those of `origin/dev`. The box was 45 minutes, because the spec touches the storage backend and a workflow; all thirteen steps were reached. Labels: EXECUTED means it was run for this review; READ means the cited file was read; INFERRED means reasoning.

Probes run, all on Linux, with the spike's built extension. EXECUTED: `faults.py` passed its thirteen cases. `hostile_set.py` over five bodies gave `died` (abort), `died` (overflow), `memory`, `reads` and `deadline`, with 5 starts for 4 ended workers, and the ordinary body after each was unchanged. `restamp.py` gave the spec's two answers. `costs.py` gave a start of 8.6 ms, a round trip of 65 µs and a death of 11.4 ms. `ordinary.py` over 2,500 files gave equal rows and no fault. `loaded.py` with 16 busy processes gave 16.2 s for the 72 KB Julia file. New probes covered the host's oddities, the size of an answer of references, small stalling bodies, a paused host, a host that ends during a pass, the check of an answer, and the mark a re-split leaves. Not run: `mutants.py`, which passed 60 s and was stopped; the full census; the whole hostile set; the whole suite, `scripts/ci.sh` and any engine leg; anything on macOS or Windows.

## Decisions, one line each

- **1, every parse in a worker.** Holds. READ: the parse sites are `chunk.rs:122`, `links.rs:120`, `links.rs:153` and `imports.rs:90`, reached from `indexing.py:766` and `:780` alone. The lint it names needs one exception, L4.
- **2, the host's own Python on the extension's file.** Holds. EXECUTED: loading by file gave the hello in 10.8 ms with three open descriptors. A chosen path that cannot be run ends the search too early, L6.
- **3, frames on the standard streams.** The transport holds. The check of an answer does not cover what reaches the database, M3. Two sizes it rests on are false, M2.
- **4, one body a trip and four lanes.** Holds, with its reason. The ceiling is for one pass and not for one host, L8.
- **5, four bounds.** The read count, the stack and the deadline hold. The heap cap does not bound the worker, M2. The deadline test has a trap at the exact instant, L5.
- **6, a pool lives for one pass.** Holds, and agrees with the ruling that storage owns no background work. Two steps of the end are not stated, L7.
- **7, no worker means a plain stamp.** The one-way stamp holds. The repair harms every reader while it runs, M1, and the class "for now" can last for ever, M4.
- **8, what a caller does with a fault.** Holds for bodies that are at fault. A body that is not at fault is treated the same, M5.
- **9, YAML stays and no generation is raised.** Holds. EXECUTED on a sample; READ for the rest.
- **10, the split stays in SQLite's writer transaction.** The departure is named and is not new. Its claim that no bound can shorten the hold without harm is false, M6.
- **11, faults counted in the answer.** Holds. READ: 58 grammars and `links`, by five kinds, is 295, and 300 with `notebook`.
- **12, no patch, no copy, no pin.** Holds.

## Acceptance criteria, countable as written

- `tests/test_grammar.py`: each case counts faults, round trips or starts. The slow case breaks the suite's budget, M7. `test_a_worker_ended_from_outside_is_replaced` fixes the wrong answer, M5.
- `tests/storage/database/test_grammar_pass.py`: countable. No case reads how many entries the repair puts on the side a grep scans, M1.
- `tests/test_native.py`: the written list can fail. EXECUTED: the extension offers `chunk_spans`, `markdown_refs` and `python_imports` today, so the test is red before step 3.
- `tests/lint/test_code_shape.py`: countable, once L4 says what the lint reads.
- The `engines` step names both files, and they hold every test the platform table names. It is the first proof on macOS and Windows, as the spec says.
- No criterion names a clock.

## The diagram and the scope

- The diagram: one Mermaid block with the three line styles. It agrees with the Design, and every new component is in it. READ: the tree has no `context/architecture/`, so it has no page to redraw.
- The scope: one landing in five steps, each green on its own as described. The reason for not cutting it holds.
- The dependencies: all built. One active spec that would call a function this work removes is not named, L3. Both drafts it leaves out give a reason that holds: the YAML question has no evidence about retrieval, and the split outside the transaction has six races to answer.

## Scale and the production posture

- An answer grows with references times the length of a line, and not with the body alone, M2.
- The repair of plain stamps grows with the store, and it moves that many entries to the side every grep and search reads, M1.
- The hold on SQLite's writer grows with the stalling files of a slice, M6. EXECUTED: `a<` as reStructuredText took 1.1 s at 4 KB, 4.1 s at 8 KB and 7.4 s at 12 KB. A slice of 1 MiB of any of them holds the writer for 70 to 160 s on four lanes, so the spec's 160 s is about the top for this shape.
- No read verb and no write verb parses. Round trips, starts and statements are as the spec counts them.
- In a mixed fleet the hosts do not undo each other without end. Each file a host with no worker indexes is split, indexed and, where its chunks differ, embedded a second time, L9.

## Constitution and CLAUDE.md checks

- Article 1: it composes Entry and Mount, and adds no first-class thing.
- Articles 2 to 5: no verb, answer type or backend contract changes. Both engines keep the same results.
- `AGENTS.md`: no numpy, no designed cap on the corpus, no fallback in Python, counts and not clocks. The rule on locks is broken today and stays broken, and the spec says so.
- The new module needs a rung in the layer ladder and a name for one exception, L1.

## Premortem

- An application with no worker fills a large store, a capable host repairs it, and greps are cut short for the hours of that rebuild. This is M1.
- A Markdown file with many short references on wide lines takes a gigabyte in each worker, and a container sized by the documentation kills them. This is M2.
- A machine limit on processes is always met, and an index that worked before never moves again. This is M4.

## Findings, most severe first

### M1. The repair of plain stamps puts every repaired file on the side that each grep and search scans

[Decision 7](../spec.md#7-where-no-worker-can-start-files-are-split-plainly-and-stamped-so) clears `encoded` on each entry it repairs. It refuses to do that for every entry at a raise of a generation, because it "would put a whole corpus on the side every grep scans". A store filled by a host with no worker has the same size of repair. Its slices commit long before the epoch is published.

Evidence: READ, `SCAN_TIER_BUDGET` is 25,000 rows, shared by `grep` and `search` (`ops.py:426`, `grep.py:363`), and the rows past it are not read. The rebuild of 10,000,000 files is about four hours by the spec's own figure. In a mixed fleet the same happens at each nightly rebuild, over what the other host indexed that day.

The defect decision 7 mends is real. EXECUTED, `restamp.py`: with `encoded` left alone no epoch is built and the index names chunks that are gone.

A mark for it already exists. The re-split sets `indexed_epoch` to null in the same transaction (`indexing.py:379`), and a publish sets it (`indexing.py:616`). EXECUTED, over 301 files: after a rebuild no row is live, `encoded`, `chunked` and `indexable` with a null `indexed_epoch`; after a re-split that leaves `encoded` alone, all 301 are. The mark survives a crash between the slices and the build.

Fix text: "The repair leaves `encoded` as it is. The rebuild's `_work_pending` also answers yes where a live row is `encoded`, `chunked` and `indexable` and has no `indexed_epoch`. That read is once a rebuild and joins no slice. Until the publish, `grep` reads the old postings, which are still true, and `search` answers a re-split entry as it does after a raise of the generation." The last clause is already pinned for a raise, READ, `test_a_search_during_a_generation_bump_ranks_from_the_published_epoch` (`tests/storage/database/test_search.py:1352`).

Closed by: the amended decision, and a test that reads the count of rows not `encoded` between the last slice and the publish, which is zero.

### M2. An answer of references is not bounded as the spec says, and a worker can take four times its cap

[Decision 5](../spec.md#5-four-bounds-and-one-of-them-is-a-clock) says that 2 MiB of the shortest links answer in about 100 MB, that the body's size bounds the rows, and that the figure was reckoned. Under "Cost" and "What the docs must say", each process takes up to 256 MB.

Evidence, EXECUTED, one body each of at most 2 MiB as Markdown, through the spike at the shipped limits:

| Body | Answer | Worker's peak memory |
|---|---|---|
| 32 paragraphs of 64 KB: 256 four-byte characters, then `` `/` `` repeated | 355 MB | 1,016 MB |
| the same in 256 paragraphs of 8 KB | 316 MB | 910 MB |
| `[a](b)` repeated, in paragraphs of 64 KB | 93 MB | 510 MB |

None met the heap cap, because the cap counts tree-sitter's memory and not the rows. Each reference carries its own copy of the folded line, up to 1 KB (`links.rs:28`, and `context_at`).

If built, the first two are called `garbled`, since a frame may not be longer than the cap. That blames a sound worker. Four lanes can take about 4 GB where the documentation promises 1 GB. An answer just under the cap is held whole by the host, which is the process that no file may exhaust.

Fix text: "An answer of references holds each distinct folded line once, and each reference names its line by number. The worker counts its answer as it builds it, and exits with status 77 where the answer would pass `ANSWER_BYTES`, 32 MiB." With one copy a line, the answer is bounded by a few times the body. The memory figures in "Cost" and in the documentation should be the worker's measured peak and not the parser's cap.

Closed by: the changed frame, a test with the first body that reads its fault or its rows, and a corrected figure for each process.

### M3. The check of an answer leaves out the fields that can stop a pass for good

[Decision 3](../spec.md#3-frames-cross-the-childs-standard-streams-on-blocking-calls-from-the-pools-own-threads) checks that spans follow one another and lie inside the body, that a text is UTF-8, and that a frame is not too long. The line numbers, the length of a context, a null character and the text outside the spans are not checked.

Evidence: EXECUTED, the spike's check accepts a line number of 4,294,967,295, an answer with no rows at all, and spans that start late or end early. READ: `line_start` and `line_end` are `Integer` (`rows.py:708`), which on Postgres holds at most 2,147,483,647, and `context` is `String(256)` (`rows.py:752`). INFERRED: such a row is refused by Postgres and the slice rolls back. If the damage repeats with the body, the pass meets the same file for ever, which is the fault this work removes. An answer with no rows leaves the file with no chunk, so `search` does not find it.

A worker damaged by a write past a buffer is a known case and not a guess: study 01 found three such writes.

Fix text: "The host also checks that the text before the first span, after the last, and in an answer with no spans is blank; that lines are at least 1, do not fall, and are at most the body's count of lines; that a context has at most 256 characters; and that no text holds a null character. An answer that fails is `garbled`."

Closed by: the wider check, and one stand-in for each in `test_an_answer_that_does_not_cut_the_body_is_garbled`.

### M4. A shortage of processes that does not end fails every pass, where the same host indexes today

[Decision 7](../spec.md#7-where-no-worker-can-start-files-are-split-plainly-and-stamped-so) reads `EAGAIN` as "for now" and fails the slice. A limit on a user's processes, and a container's limit on its processes, both answer `EAGAIN`, and both are usually permanent. A start that never says hello is also "for now". On such a host the first slice that needs a grammar fails in every pass, and the index never moves. Today the same host needs no process.

Evidence: EXECUTED, under a limit of one process a start gives `BlockingIOError(11)`, and `Thread.start()` gives `RuntimeError("can't start new thread")`. The second is not mentioned in the spec, so what a lane's thread that cannot start does is left to the build.

The plain stamp already makes plain chunks mendable by the next rebuild on the same host, so the harm the class guards against is small.

Fix text: "Where a pool has never had a worker, any failure to start one, a shortage and a missing hello included, is answered `NoWorker`; the plain stamp lets the next rebuild that can start one repair it. Only a pool that has already had a worker answers the retryable error. A thread that cannot be started is treated as a worker that cannot be."

Closed by: the changed rule, and `test_a_shortage_is_not_a_verdict` split into a pool that has had a worker and one that has not, with a case for the thread.

### M5. An ordinary file can lose its structure for good for a cause that is not its own

[Decision 8](../spec.md#8-what-each-caller-does-with-a-fault) stamps a faulted entry as current, so no rebuild mends it. Three causes that are not the body's reach that path.

- **A worker that died while idle.** Its next body is `died`, although that body was never sent. `test_a_worker_ended_from_outside_is_replaced` fixes this answer. An idle worker holds up to 172 MB, which makes it a likely target when memory is short. The spec's own rule is that the culprit is the body in flight.
- **A paused host.** EXECUTED: a process group stopped for three seconds during an ordinary body, with a deadline of two, gave `deadline`. The same body took 0.39 s unpaused. A container that is frozen, and Ctrl-Z in a terminal, do this.
- **A loaded machine.** EXECUTED: 16.2 s with 16 busy processes on four cores, against a deadline of 10. The spec states this one, and does not say beside it that the cut is permanent.

The result is stable, so nothing flaps: the entry keeps the ordinary stamp and is not parsed again. The record counts such files and does not let an operator mend them.

Fix text, decision 4: "Before a body is sent the lane asks whether its worker is still alive. One that has ended is replaced, and no body is blamed." Fix text, accepted limits: "A body cut plainly by the deadline, on a loaded or a paused machine, or because its worker was ended from outside, stays so until its text or the generation changes. A rebuild does not mend it."

Closed by: both sentences, and the test changed to read rows for the next body and two starts.

### M6. The hold on SQLite's writer has a cheap bound that costs no file anything

[Decision 10](../spec.md#10-the-split-stays-inside-sqlites-writer-transaction) says that the bounds cannot make the hold short without harm, and leaves holds of up to 160 seconds. That is true of a shorter deadline. It is not true of a shorter slice.

Evidence: READ, the cursor already carries candidates that one slice did not take to the next (`indexing.py:243`, `:334`), and lanes take bodies in order, so the bodies not yet sent are the end of the slice where requests are made in entry order. INFERRED: a slice that stops handing out bodies after a set time can write what it has and leave the rest pending. No file is cut differently, and the hold becomes about one or two deadlines whatever the slice holds.

Leaving the full change to its draft is defensible: the hold is not new, a stall has no bound today, and the draft's races are real. No case was found where the worker holds the writer much longer than the host does now on four cores. `AGENTS.md` still says that such a lock is held for the length of a commit, so the bound that fits this work should be in it or be refused with a reason.

Fix text: "`ask` hands out no body once `SLICE_SECONDS`, 1.0, has passed since the slice's first. The entries whose bodies were not sent are left out of the slice and carried in the cursor. The first entry of a slice is always finished, so each slice moves the pass on. One stalling file then holds the writer for at most two deadlines, and `k` of them for that and not for `k`." The table's last two rows change with it. A stalling Markdown file can already cost two deadlines, one for its chunks and one for its references, which the table should say.

Closed by: the bound with a test on an injected clock that counts slices and reads equal chunks, or a "Not chosen" line whose reason holds.

### M7. The slow case takes more than the whole suite's budget, and nothing leaves it out

[What the suite gains](../spec.md#what-the-suite-gains) puts `test_every_hostile_body_is_contained` at about 90 seconds and marks it `slow` for that. The mark leaves nothing out by default.

Evidence: READ, `AGENTS.md`, "Tooling": the whole suite's budget is one minute and nothing deselects a slow test, because that tier costs about eleven seconds; `tests/conftest.py:352` says the same. EXECUTED from the study's log: 89.6 seconds, 50 of them in five bodies that each wait for the deadline. One test cannot be spread over workers, so it sets the floor of every local run and of five Python legs.

Fix text: "The slow case passes the pool a deadline of one second, and is one parametrized case a body, so the workers share it. The five bodies that stall end in five seconds." A row already allows more than one fault, so a shorter deadline changes no assertion about the culprit. The bodies that need more than a second then end by the deadline, and the other endings keep their own cases in `test_each_ending_names_its_body`.

Closed by: the changed test and its new figure.

### L1. The module's place and one exception are not named

READ: `tests/lint/test_code_shape.py:74` refuses a module with no rung in `LAYERS`, and `ask` "raises the retryable error" with no name. Fix text: "`vfs.grammar` has a rung of its own between `vfs.deadline` and `vfs.models`; it imports `vfs.native` and `vfs.deadline` alone. The retryable error is `WorkerShortage`."

### L2. The count of what the heap cap misses is incomplete

Fix text, decision 5, "What stays unbounded": "Python's own heap in the worker, about 14 MB with nothing parsed, and the tree-sitter memory's 16-byte header a block are outside the count too."

### L3. An active spec would call the import reader in the host

READ: [Python imports become `imports` edges in the index pass](../../2026-11-25-python-imports-become-imports-edges-in-the-index-pass/spec.md) builds on `native.python_imports` and rewrites the same chunk pass. Fix text, "Builds on": "The spec of `imports` edges is active and not built. After this work it asks `GrammarPool.python_imports`, and its extraction stamp needs a plain form as `md:2:plain` is one." This is also what justifies moving a function that has no caller.

### L4. The lint over the crate meets a parse that is not a grammar's

READ: `verify.rs:96` calls `.parse(pattern)` on a regular expression. Fix text: "The lint reads the files that name `tree_sitter`, and refuses that name outside `worker.rs`, `chunk.rs`, `links.rs` and `imports.rs`. In the last three it refuses a call of `parse` or `parse_with_options` on a parser."

### L5. The test of the deadline can hang at the exact instant

READ: `Deadline.expired()` is true strictly after the instant (`deadline.py:246`). A wait that moves the clock by exactly the seconds left stops on the instant, so a loop on `expired()` never ends. The module also says a deadline is never stored on a long-lived object. Fix text: "The watcher ends a worker whose `remaining()` is zero. The deadline is held for one request, which is why a lane may hold it."

### L6. A path that exists and cannot be run ends the search

EXECUTED: with `sys.executable` naming a directory called `python`, the start failed with `EACCES` and no worker ran, though step 4 would have found one. Fix text: "A candidate is a regular file this process may execute. Names are compared without case on Windows and macOS."

### L7. Two steps of ending a pool are not stated

A second cancellation can interrupt the hop that `close()` waits in, and a start blocked in the system's own call has no process to end. Fix text: "Each lane reaps the worker it drove, so a `close()` that is cut short leaves no dead process unread. The deadline of a start is counted from the return of the system's call, which nothing bounds."

### L8. The ceiling is a pass's and not a host's

INFERRED: a host that refreshes ten file systems at once may hold forty workers, since each pass keeps its own between slices. Fix text, decision 4 and the production page: "Four lanes and their memory are for each pass that is running. A host that runs passes side by side multiplies them."

### L9. What a mixed fleet costs is not in the table

Fix text, "Cost": "A file indexed by a host with no worker and repaired later is split and indexed twice, and embedded twice where its chunks differ. A fleet should run its passes on hosts that can start a worker."

### L10. The kind of a fault can be wrong in one kind of host

EXECUTED: with SIGCHLD ignored, the heap exit is read as status 0 and called `died`. Fix text, decision 5: "Where the host ignores SIGCHLD or reaps every child itself, the status is lost and `memory` is counted as `died`. The body's treatment is the same."

## Checked and found clean

- **Containment.** READ and EXECUTED: after step 3 nothing left on the native module parses with a grammar. `supported_grammars` returns a list of names (`python.rs:479`). `crates/vfs-shell` and `vfs-shell-wasm` do not depend on the crate that holds the grammars. The oracles in `tests/support/` are regular expressions and ship in no wheel. A write and a read reach no splitter. A stopping pool and a missing worker both lead to the plain splitter or to an error. No path back into the host was found.
- **The refusal test can fail.** `vfs` is in `sys.modules` in any process that imported the package, EXECUTED, and the worker never imports it.
- **The child's start.** EXECUTED: rows came back with an empty `sys.executable`, with descriptors 0, 1 and 2 closed in the host, with `PYTHONHOME` naming nothing, and with a space and an accent in the extension's path. The child held three descriptors.
- **Deadlock.** The worker reads on one thread and parses on another, READ, and bodies of 2 MiB crossed both ways.
- **Stray output.** READ: assertions, Rust panics and crash text go to stderr, which is the null device. A stray byte on stdout becomes a wrong length or a failed check, and then `garbled`.
- **Binary mode on Windows.** INFERRED: Rust's streams write to a pipe without translating, and so do Python's `buffer` streams in the stand-ins, so no mode needs to be set.
- **The Windows launcher.** INFERRED: taking the base interpreter removes the second process, so ending the child ends the parser. The hello's process id is a real test of it.
- **An orphan.** EXECUTED on Linux: a killed host leaves no worker, even with a forked child alive. INFERRED: the end of stdin serves on Windows too, so no job object is needed.
- **A host that ends during a pass.** EXECUTED: a main thread that ends with an `ask` running, a loop on a daemon thread, and Ctrl-C under `asyncio.run` each ended at once and left no worker.
- **The formula.** Derived again: a start happens only for a lane's first body or after a worker ended, so starts are at most `min(w, n) + h`, and a death on a lane's last body needs none, so at least `h`. EXECUTED: 256 bodies with 32 deaths on four lanes stayed inside it. With M5 mended, a worker that died idle adds one start and no fault.
- **The one-way stamp.** READ: both columns hold 32 characters (`rows.py:532`), the fingerprint reads the plain function alone (`indexing.py:170`), and an older host reads the plain stamp as stale and repairs it. Two hosts cannot take turns.
- **The read count.** The margin of 1.4 is thin and stated.
- **The other tests' cost.** 293 passes at four starts of 10 ms is small beside the suite.
- **Simplicity.** A native helper, a kept pool, a batch in one trip and a second try were each weighed, and the simpler one was taken. M1 and M4 are the two places where less mechanism gives more.
- **Notes with no rank.** On Windows a low page file may answer an error outside the four numbers; M4's rule covers it. The worker keeps the host's environment, which the accepted limits state. `mutants.py` should state its running time.

## Verdict

**Not yet: M1, M2, M3, M4, M5, M6 and M7.** The containment itself holds: no path was found by which the host parses after the build.

## Dispositions

Written on 2026-12-24, after the amendment of [the spec](../spec.md). Nothing here changes the verdict above, which is of the text at `aee35c19`.

- **M1, accepted.** Closed in decision 7, "The repair must reach the index, and must not reach the scan", with `indexed_epoch IS NULL` as the mark, and by `test_an_able_host_repairs_plain_chunks_once`, which counts 0 rows on the scanned side before the publish, and `test_a_repair_that_dies_before_its_publish_is_finished_by_the_next`. Run in `spikes/05/mark.py`.
- **M2, accepted, by another mechanism than the fix text.** Closed in decision 3: an answer carries places and no text, its cap follows from the size of the request, and no sound worker can meet it. The first body of the finding answers 4.1 MB and not 355. The memory figures are the measured peak, 351 MB, in decision 4, "Cost" and the documentation.
- **M3, accepted, by another mechanism in part.** Closed in decision 3: lines, contexts and texts are made by the host and cannot be refused by a database; the cover of the text is checked. The fix text's check of blank text would have refused sound answers, in 2 of 41,329 ordinary files among others, so the worker widens such an answer first. Closed by `test_an_answer_that_does_not_cut_the_body_is_garbled` and `test_a_sound_answer_is_never_garbled`.
- **Decision 9, changed after the review.** The review found it to hold with no generation raised. The widened spans of M3 change how some files are cut, so `CHUNK_GENERATION` is now raised to 3. Closed by `test_a_file_of_generation_2_is_split_again_and_holds_all_its_text`.
- **M4, accepted.** Closed in decision 7, the two cases of a pool that has had a worker and one that has not, and by the two tests named for them, with a case for the thread.
- **M5, accepted.** Closed in decision 4, the look before a body is sent, in "Accepted limits", and by `test_a_worker_that_died_idle_blames_no_body`.
- **M6, accepted, with one addition.** Closed in decision 10: `SLICE_SECONDS`, the rest carried in the cursor, and a new table of holds. A slice makes one `ask` in entry order, so one stalling file costs one deadline and a second, and not two deadlines, wherever there are two lanes. The addition is `WRITER_TURN`: a run showed that a waiting write gets no turn between slices without it. Closed by `test_a_slow_slice_is_cut_and_its_rest_carried`, `test_an_empty_slice_never_happens` and `test_a_spent_slice_hands_out_no_body`.
- **M7, accepted.** Closed in "Tests": six endings, one cheap body each, about 0.2 seconds and 11 starts, with no `slow` case left. The full set is a script.
- **L1, accepted.** Decision 1 for the rung, decision 7 for `WorkerShortage`.
- **L2, accepted.** Decision 5, "What stays unbounded".
- **L3, accepted.** "Builds on", with the call and the plain stamp that spec then needs.
- **L4, accepted.** Decision 1, the lint; `cuts.rs` is one more file that may not name `tree_sitter`.
- **L5, accepted.** Decision 5, how the deadline is tested.
- **L6, accepted.** Decision 2, "Which Python", and a case in `test_no_interpreter_starts_nothing`.
- **L7, accepted.** Decision 6, "The end of a pass".
- **L8, accepted.** Decision 4, with what two passes at once cost, and the production page.
- **L9, accepted.** "Cost", "A mixed fleet", and the production page.
- **L10, accepted.** Decision 5, below the table of bounds.

Written on the same day, after the re-read, before the first step of the build.

- **R1, accepted.** Decision 3, "The row of an import", with the layout of the fix text. The operation stays, since three files use it, and no parity test is deleted.
- **R2, accepted.** Decision 3, "The worker is not believed", with a stand-in in `test_an_answer_that_does_not_cut_the_body_is_garbled`. The check needs the chunk size, so `cut_spans` takes it.
- **R3, accepted.** Decision 9, "What changes in the cuts, exactly".
- **R4, accepted.** Decision 9, "What a reader sees while it runs", and the production page under "What the docs must say".
- **R5, accepted.** "Tests", "Support".
- **R6, accepted.** "Tests": the `memory` case on the shipped heap, and `test_the_shipped_bounds_reach_a_worker`.
- **R7, accepted.** Decision 5 and "Accepted limits", in the same words.

## Re-read

2026-12-24, re-read on `5cfd8ece`: **Fit to build.** M1 to M7 and L1 to L10 are closed. Seven Lows are new, each with its fix text, and none needs a round. EXECUTED below means run on Linux on this checkout; nothing was run on macOS or Windows.

### The state of each finding

- **M1, closed.** EXECUTED, `mark.py 60`: with the stored mark, 0 rows stand on the scanned side before the publish and no dead chunk id after it. Clearing `encoded` puts all 60 there, and the pass as it stands leaves 180 dead chunk ids.
- **M2, closed by places.** EXECUTED: 14,820 answers over damaged ordinary text in 57 grammars at two chunk sizes, and 20,000 generated Markdown bodies. No sound answer was refused and none faulted.
- **M3, closed by places.** READ: every stored field is derived by the host from checked places, so no row reaches the database that it could refuse. What a lying worker can still cost is R2.
- **M4, M5, M7, closed.** EXECUTED, `endings.py`: each of the six endings gave its named fault between two equal ordinary answers, in 0.02 to 0.06 seconds with the cheap bounds, with 2 starts, or 1 for `reads`. The overflow case runs on the shipped stack with the shipped body, so it proves the shipped thing. On Windows the same ending is INFERRED.
- **M6, closed.** READ: the cursor rule holds. The rows carried are read first in the next slice, the place taken past them is the last carried id, and a completed entry beyond the cut is no longer awaiting, so it is not read twice. The first entry with a request always completes, and a file that stalls is stamped, so a pass ends. EXECUTED, `turns.py` with slices of 1 second: a write waited 10.0 seconds with no pause and 0.9 with 0.15.
- **L1 to L10, closed**, READ in the places the dispositions name.

### What was asked and found sound

- **The widening rule makes no large chunk.** EXECUTED: a 2 MiB YAML file whose tree ends early came back as one span of the whole file, and `_assemble_spans` cut it into 1,029 chunks, the largest 2,037 bytes, equal to the text when joined. It holds because the host computes "over one chunk" after the widening. The embedding and BM25 paths therefore meet only chunks of ordinary size.
- **Text between spans.** READ: `atomic_spans` gives each gap a span, so only the two ends can be uncovered. EXECUTED: no gap in the 14,820 answers.
- **The generation raise.** EXECUTED: after the raise `refresh` answered `unavailable` and `grep` and `search` found the old files and a new one; after a rebuild all three worked. Two existing tests pin `search` during a raise.
- **`WRITER_TURN` is worth keeping.** It is one constant and one sleep, and without it the bound on a slice shortens no wait. A test that counts the waits can fail. On a SQLite built with whole-second sleeps it gives nothing and costs 0.15 seconds a cut slice.

### New findings

- **R1, Low. The imports row is not laid out.** READ: the spec gives "the places of each path's identifiers". It does not say how a plain `import` is told from a `from`, or how `*`, `__future__` and an empty module are sent, though EXECUTED `python_imports` returns all of these. The parity tests fix the rows, so a wrong layout fails a test. The cap holds for the layout below at 12 bytes for `,b` and 29 for `import a`, INFERRED by arithmetic. Fix text for decision 3: "An imports row is the statement's start and end, one byte that is 1 for a plain `import`, the count of dots, the count of paths, and for each path a count of places and the places. Every number but the byte is four bytes. In a `from` import the first path is the module, with no places where it names only dots, and the rest are names. `*` and `__future__` are sent as places like an identifier. The shortest form, `,b`, takes 12 bytes."
- **R2, Low. A lying worker can make the host build millions of rows.** EXECUTED: for a 2 MiB body, 2,097,150 spans of one byte were accepted, then as many references, and the host's peak was 835 MB. On SQLite the insert of those chunk rows would hold the writer, INFERRED. No sound answer held two neighbouring spans that fit one chunk together: 0 of 14,820. Fix text for "The worker is not believed": "Two neighbouring spans together are longer than one chunk, since the splitter would have joined them. So a body has at most about two spans for each chunk's length of text." Add one stand-in for it to `test_an_answer_that_does_not_cut_the_body_is_garbled`.
- **R3, Low. Some references change their stored line.** EXECUTED: 31 of 20,000 generated Markdown bodies gave the same destinations with another folded line. The smallest is a code span that opens at a line's end with its path on the next: today the line is the one with the backtick, and after the change the one with the path. The ordinary corpus showed none. Fix text for decision 9: "The line stored with a reference is the one its destination starts on. It differs from today only for a code span whose path is on a later line than its backtick, and an empty destination is left out. Neither is worth a raise, so `LINK_GENERATION` stays 2, and such a file is mended when its text changes."
- **R4, Low. "`grep` answers in full" has a limit.** EXECUTED, with the 25,000-row budget lowered to 3 and 8 files written after the raise: `grep` answered 3 of 9 rows and `search` 4, each with its truncation record. At the reference deployment's 50,000 writes in eight hours the budget fills in about four, the length of the parses alone, and a nightly batch fills it in minutes. A rebuild holds the lease against `refresh` today too; the raise makes it longer. Fix text for decision 9 and the production page: "Both answer in full while no more than 25,000 written files await the index. Past that they answer in part and say so. The rebuild is therefore run when few files are written, and no large batch is started until it publishes."
- **R5, Low. The suite would run with a one-second wall.** READ: `tests/conftest.py` leaves every shipped budget of seconds unbounded, because one fires on a slow machine in a test that names none, and `test_indexing.py` asserts exact slices. The spec does not add `SLICE_SECONDS` to that fixture. Fix text for "Tests": "`_unbounded_budgets` sets `SLICE_SECONDS` and the pool's deadline to infinity for the session, and a test of either names its own."
- **R6, Low. No test shows that the shipped heap and read bounds reach a worker.** READ: both cases give their own. EXECUTED: 32 KB of `a<` as Java met the shipped heap in 0.22 seconds, and 255 KB of prose as Lua met the shipped read count in 3.84. Fix text: "The `memory` case uses 32 KB and the shipped heap. One more case reads the command line of a default pool and finds the three shipped bounds in it."
- **R7, Low. One load is stated two ways.** READ: decision 5 says one ordinary file in 41,329 is split plainly "under five" processes a core, and "Accepted limits" says "four busy processes a core". Both describe 16 others on four cores. Fix text: "with 16 other busy processes on four cores" in both.

### The premortem, again

- **The upgrade is run on a working day and greps come back in part.** R4's text.
- **A container's memory limit ends workers and many files are cut plainly.** The record and the production page name it.
- **A loaded host cuts an ordinary file plainly and nobody notices.** Accepted and stated; the pass's record is the only sign.
- **A grammar upgrade changes what a parser skips and sound answers are refused.** The two hand-run scripts are the guard, and `garbled` still gives plain chunks and no crash.

### Simplicity, once more

The mechanism is not over-built for the outcome. The text can be cut, without a change of outcome: the account of the superseded design in the opening, the refinements of the study's own spike in decision 2, and those "Not chosen" lines that restate a study. The largest single cut is the imports operation, which has no caller: the extension may drop `python_imports` and the imports spec may add the operation when it is built. That removes R1, `cut_imports` and one row kind, and leaves no parse in the host. It is a choice and not a condition.

### Checks run

`fuzz.py` and probes of its kind in the scratch directory; `endings.py`; `mark.py 60`; `turns.py 1` and `turns.py 1 0.15`. `places.py`, `hostile_places.py` and the 11-second turns were read and not rerun. The multi-part request, the imports places and the cut slice exist in no spike, so they were read alone. No engine leg and no whole suite was run.
