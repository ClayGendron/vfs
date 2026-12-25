# Spec review: A search on Postgres does not depend on the planner's statistics

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 5](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md) whole, as an uncommitted draft over `0b0dbfda`, SHA-256 beginning `9b8180d008bc`, with [the plan](../plan.md) whole, [part 4](../part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md) to the end of its cost, [part 3](../part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) at the decisions quoted, story E4 of [the roadmap](../../../context/standards/roadmap.md), decisions 6, 7 and 14 to 16 of [part 5 of the other half](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md), the saved outputs under [probes/part-5](../probes/part-5/), and the tree. The two source drafts were read at their headings and decisions only. Six questions came with it, and no answer, summary or expected verdict. Three throwaway probes were run. The first sent the read with ties to SQLite, which refused it as a syntax error (M1). The second walked an index on Postgres 16 for a caller of 2,000 rows beside 0 to 10,000 hidden ones, and the number of rows answered fell as the hidden rows grew (H1). The third rewrote 30 one-chunk files five times with a refresh after each, and the stored count went from 30 to 180 (M3). The spec's own probes were not run again. The box was 45 minutes and every step was reached inside it.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **`enable_sort = off` with `jit = off` on 15, 17, 18 and 19.** Very probably yes, and the spec holds the right test for it. INFERRED: the inner read with ties must have its rows in order of distance, and only the vector index gives that order without a sort. On 15 to 17 a disabled sort adds a constant cost of 10^10 to its path; on 18 and later the planner counts disabled nodes and compares that count first. The outer sort by distance and id is disabled in every candidate plan, so it favours none. An incremental sort needs an input that is already in distance order, which again is the index. `test_a_walk_reads_the_index_for_any_caller` reads the plan on 15 to 19 in the engine leg, before and after `ANALYZE`, so a version that differs is seen before the landing. No other version was run here.
2. **The exact read of up to 1,340,000 chunks.** Not at the declared share. By the spec's own figures the walk is about fifty times cheaper there. The share was fitted at 2,000,000 chunks and is used at 100,000,000 (M2).
3. **The two counts after part 4.** They stay available. `lexical_stats` answers the first, and `visible_lexicon` answers the second before the vector leg runs, whatever words the query has (READ, `src/vfs/storage/backends/database/search.py:433-437`). With no index published both are 0 and the read is exact. That is safe, because the embed step runs only after a publish has succeeded (READ, `maintenance.py:174`, `:773`), so a store with no published index holds no vectors to read. They do not mean the same thing. Part 4 makes `readable` a count of current text. `corpus` counts each superseded text again until a rebuild, and by much more than "slightly" (M3). For a partial caller the difference only lowers the measured share, which is the safe direction.
4. **What a partial caller learns.** The tier alone tells the power of two and no more. The cut walk tells much more. The number of rows it found falls as the hidden store grows, and the answer carries that number twice. The leak test does not show it (H1, L3).
5. **Coverage on SQLite.** Not as written. SQLite has no `FETCH FIRST ... WITH TIES`, so the walk's one read is a syntax error there (M1). The harmless `before` with its three bound values does run (EXECUTED).
6. **`ANALYZE` under the lease.** It fits. Each statement is a short transaction of its own through `execute_maintenance`, as retention and the signal phase are. It writes no row of vfs, so a run that has lost its lease does no harm with one, and no fence is needed. The beat has a connection of its own. Decisions 6 and 7 of the other half change the claim and the release, and neither forbids work between them. `after retention` meets an early return, and the answer of a lost lease is not stated (L1).

The questions asked of every review. (a) A builder would guess at how the walk is tested on SQLite (M1) and at what L1 names. (b) The facts about the tree that were checked hold, but for "slightly early" (M3). (c) H1 contradicts an outcome of the plan. (d) The costs are bounded, and one is not multiplied at the reference deployment (M2). A 10,000-file batch meets nothing of this part. (e) Each test counts or compares and none reads a clock. Two could not pass as written (M1, L2), and one describes stores that cannot exist (L3).

## Decisions, one line each

- 1, the read chosen from two counts: the idea holds, and it is the plan's ruling. The rule leaves out the window and uses a share fitted at one size (M2). Its reason on the counts is false in one word (M3).
- 2, the distance plus zero: holds (READ, the saved output around an `ANALYZE`: 0 of 40 queries differ, before and after).
- 3, one statement for any caller: holds. A view exists only where the caller's `read` rights are not whole (READ, `backend.py:2086-2090`), so `row_predicate()` answers a predicate and the `assert` narrows.
- 4, the settings and their growth: holds as measured, but for the share and the room at a wide window (H1, M2).
- 5, one statement before, one after: holds. All six are limited to the transaction.
- 6, the leg says what ran: holds. The departure from E4's fourth line is named.
- 7, a short walk is cut: holds for a whole caller. For a partial caller its record carries a number that depends on hidden files (H1).
- 8, the `ANALYZE` that ends a rebuild: holds; L1.
- 9, the pins on the product's path: holds (READ, the five builds: 400 of 400 each).
- 10, the gate of 0.005: holds, and the exclusion of the 64-number hash is said openly with its number.

## Acceptance criteria, countable as written

- `test_dialects.py::TestIndexWalk`: three, countable. They gain the window (M2).
- `test_vector_leg.py::TestTheWalk`: countable. The first two cannot pass on SQLite (M1), the second also names a scope that does not walk (L2), and the fourth cannot be staged as described (L3).
- `TestTheStatement` and `TestReferee`: countable.
- `test_conformance.py`, the pin, the recall floor of 390 and the two plan tests: countable.
- `test_indexing.py::TestRebuildAnalysis`: countable. The answer of the lost lease is missing (L1).
- `test_harness.py::TestHybridArms`: countable, a score against a score.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, green at its end once M1 is settled. No table changes.
- Dependencies: parts 3 and 4, unbuilt and named so. Part 3's decision 3 and part 4's decisions 9, 13 and 14 say what is quoted from them (READ).

## Scale and the production posture

- **A walk** sends 3 or 5 statements whatever the grants, and visits at most 100,000 rows. Bounded.
- **The exact read** of a partial caller is bounded by a share of the store and not by what is returned. It is today's cost, said openly, and it is dearer than it needs to be (M2).
- **A wide window** makes the walk dearer than the exact read on a store just past the count (M2).
- **`ANALYZE`** rides on the corpus, once a day, at 30,000 sampled rows a table. Its lock stops no read and no write.
- No statement grows with a batch, and no read waits on a writer.

## Constitution and CLAUDE.md checks

The part changes how Candidates are nominated and adds no primitive. No numpy, no fallback in Python, no clock in a test. The one new `assert` narrows. `IndexWalk` holds facts that SQLAlchemy takes no position on, which is what a profile field is for. The most of 100,000 rows is a bound on one walk with a record where it is met, and not a cap on the store.

## Premortem

1. A security review of 0.1.0 asks for 1,000 results as a partial caller, reads `found` in the record, and works out the size of the store that caller may not see. H1.
2. A person who may read one file in a hundred of 10,000,000 searches, and each search reads more than a million vectors while the index stands unused. M2.
3. The build writes the two SQLite tests, meets a syntax error, and either weakens the coverage or changes the product's statement to please a test. M1.

## Findings, most severe first

1. **H1. The length of a cut walk tells a partial caller how large the hidden store is** ([decision 7](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#7-a-walk-that-answers-fewer-rows-than-its-window-is-cut-and-is-not-deepened), [decision 1](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#1-vfs-chooses-the-read-from-two-chunk-counts-and-the-planner-never-does), Left as it is). A walk that its row cap ends has visited about 100,000 rows, and it answers the readable ones among them. So `found` is about 100,000 × readable ÷ store. The caller knows the first two numbers, from the documentation and from its own `lexical_stats`, and reads off the third.
   - EXECUTED, on Postgres 16 with a cap of 4,000 rows and a window of 1,500: 2,000 readable rows beside 4,000 hidden ones answered 1,494 to 1,500. Beside 6,000 hidden ones they answered 1,343 to 1,401. Beside 10,000 they answered 1,088 to 1,128. The first two stores hold 6,000 and 8,000 rows, which are under the same power of two.
   - At the shipped numbers a limit of 1,000, which the wire allows (READ, `src/vfs/mcp/verb_tool.py:69`), asks for a window of 10,000. That walk is cut wherever the caller reads less than about a tenth of the store.
   - Consequence if built: decision 1 rounds the store's size to hide it, and decision 7 hands it back. The plan's outcome is that "the ranking, the scores and the counts that a finding verb answers depend only on what its caller may read". The sentence "No hidden row, name or count is returned" is true of the letter alone, and the departure is not under Choices to confirm.
   - What the design should be instead: the window of a partial caller's walk is one that the walk can fill, worked out from the two numbers the caller may know, and the record carries nothing that the walk's end decided.
   - Fix text, for decision 7: "A partial caller's walk asks for `min(window, rows_most × readable ÷ (4 × store))` rows, where `store` is the size rounded up to a power of two. The division by 4 leaves room for twice the worst clustering measured. Where that is less than the leg's window, `cut` is true, because the leg did not read all it was asked for, and this depends only on numbers the caller may know. The second probe is held to the same most, and is not sent where the first already met it. For a partial caller the record's data is `{"window": window}` alone, with no `found`, and `legs["vector"]` has no `hits` where `cut` is true."
   - Fix text, for Left as it is, in place of "No hidden row, name or count is returned": "A walk under a scope that holds few chunks can still meet its row cap, and how many rows it then answers depends on how many hidden chunks lie near the query. A caller who plants files of its own at chosen distances can estimate that number."
   - Fix text, for Choices to confirm: "**A partial caller's walk shares one index with hidden files.** Side taken: it walks, as the plan rules, and what it can learn is said on the page about production. The other side reads every readable chunk for a partial caller, which leaks nothing and costs up to the whole store for one search. The choice is one test in `serves` and can be changed later."
   - A test beside it, on Postgres with `exact_chunks=0` and a planted `rows_most`: two stores under one power of two, one with three times the hidden files, a limit wide enough to meet the cap, no scope. `legs` and the records are equal.
2. **M1. The walk cannot run on SQLite, so two tests and the coverage they carry cannot pass** ([Tests](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#tests)). `nearest(..., approximate=True)` compiles to `FETCH FIRST ... ROWS WITH TIES`. EXECUTED: with that shape forced on a SQLite storage, `search` answers `near "FETCH": syntax error`. The profile's harmless `before` and `after` do not help, since the read itself is what fails. `scripts/ci.sh` holds 100% coverage with no server, so the branch would stay uncovered. Closes with: the two tests staged in a way that runs. Fix text: "On SQLite the test replaces `nearest` in the `search` module with a function that records `approximate` and builds the exact shape, because SQLite has no `FETCH ... WITH TIES`. The recorded value is true for a walk. The shape itself is pinned by `TestTheStatement`, compiled for Postgres, and by the plan tests on the engine leg."
3. **M2. The rule that picks the read was fitted at one size and does not know the window** ([decision 1](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#1-vfs-chooses-the-read-from-two-chunk-counts-and-the-planner-never-does), [Cost](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#cost)). Both halves follow from the spec's own figures: 12 pages for each row walked, 4.6 for each chunk of a selected exact read, and 0.25 for each chunk of a whole one.
   - *A partial caller at scale.* At one hundredth of the store a walk visits about 10,000 rows, or 120,000 pages, at any size of store. The exact read costs the same at 2,000,000 chunks. At 100,000,000 it is 1,340,000 chunks and 6,200,000 pages, fifty times the walk. A person who may read one file in a hundred is an ordinary caller. If all 15,000 searches of a day were such, that is 9 × 10^10 page touches, a product the Cost section does not form.
   - *A wide window.* A whole caller of 25,000 chunks who asks for 1,000 results walks 10,000 rows, about 120,000 pages, where the exact read is about 6,000 and right. At a limit of 3,000 the window is wider than the store, so `cut` is always true though the walk read everything.
   - Closes with: a rule that takes the window and the two costs, and its values in `TestIndexWalk`. Fix text: "`serves(corpus, readable, window)` answers false where `readable <= max(exact_chunks, 40 × window)`, since below that the exact read touches fewer pages. A whole caller above it walks. A partial caller above it walks where both hold, with `store` the size rounded up to a power of two: `readable × 250 >= store`, so that a window of 100 fills within a quarter of 100,000 rows, and `readable² >= 260 × store`, where the two reads cost the same. `rows_per_row` is 1,000, so a window of 100 may visit 100,000 rows and hold 51 MB. The window is that of the first probe, and the second keeps the read the first took. At 100,000,000 chunks the largest exact read is about 537,000 chunks and 2,500,000 pages." The memory and the worst case in Cost follow from it. With the 250 of this rule, the window of H1's fix is never under 100.
4. **M3. The stored count passes 20,000 on a store that holds far fewer chunks** ([decision 1](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#1-vfs-chooses-the-read-from-two-chunk-counts-and-the-planner-never-does), The outcome wanted). "Both only move a store across the line slightly early" is false. EXECUTED: 30 one-chunk files, rewritten and refreshed five times, read as `n_docs` 180 to a whole caller, while the vector leg found 30. A rebuild put it back to 30. So a store of 4,000 chunks whose files are rewritten through a working day is walked by the evening and read exactly after the rebuild. A partial caller of the same files reads exactly throughout, by part 4's count. Closes with: the claim corrected in both places. An exact count is not worth its statement on each search. Fix text, for decision 1: "For a whole caller each rewrite that a refresh indexes is counted again until the next rebuild, so a store that is rewritten often can pass the count at a fraction of 20,000 chunks. It is then walked until the rebuild. The answer says so in `tier`, and at 400 candidates a store that small loses almost nothing." Fix text, for the outcome: "Up to 20,000 chunks, as the index counts them since the last rebuild, the vector leg reads every one and sorts them exactly."
5. **L1. Where the analysis stands in `rebuild`, and what a lost lease answers** ([decision 8](../part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md#8-a-rebuild-on-postgres-ends-by-analyzing-the-tables-it-wrote)). `rebuild` returns before retention where `run_retention` is `None` (READ, `maintenance.py:175-176`), so code put after retention would be skipped there. Fix text: "The analysis runs whether or not the context has a retention step, and after it where it has one. A lease lost during the analysis adds the lease-lost record beside the answer, as it does before retention today, and keeps the `retention` report. `test_a_lost_lease_stops_the_analysis` asserts both."
6. **L2. The short walk's test names a scope that does not walk** (Tests, `test_a_short_walk_is_cut_and_not_deepened`). A scope by path with fewer than 100 chunks is on the narrow rung, which never walks (READ, `search.py:741`). Fix text: "The store holds 20 one-chunk files and the search has no path and no glob, and the limit is 30. The window of 300 is then wider than the store, and the answer is short of its limit."
7. **L3. A hidden half cannot be within the same power of two** (Tests, `test_a_hidden_half_changes_no_field_of_the_answer`). Doubling a store always moves it to the next power. Fix text: "Two stores hold the same 600 readable files. One also holds 300 hidden ones and the other 400, so both are under 1,024 chunks and neither count is the caller's own."

## Checked and found clean

- The tier in `embed.py:699-704`, the prelude, the clause fan and `walked` in `search.py:756-763`, the stop on a short list, and the exact scan of the pins are as stated (READ).
- `EXACT_VECTOR_SCAN`, `HNSW_RECALL_FLOOR` and `PGVECTOR_ITERATIVE_SCAN` have the users that the spec names and no others (READ, a search of `src` and `tests`).
- The figures of 118, 168, 193 and 198 of 200, the rows a filtered walk visits, the memory stops, and the scores of decision 10 are in the saved outputs (READ).
- The settings hold on a connection that has not loaded pgvector, and end with the transaction (READ, the saved output).
- The memory adds up: 40,000 and 100,000 rows at 512 bytes are 20 and 51 MB.
- `IndexWalk.serves` at a store of 0 and of 1 gives no error (INFERRED).
- A failed `ANALYZE` as a warning on a pass that succeeded is the right side, since the index is published.
- The entries under Choices to confirm name both sides, and each side taken can be reversed.
- Note: a file whose text was changed, chunked again and not yet published is outside `readable`, and its carried vectors are read by the leg. The gap lasts from the chunk pass to the publish of one pass and moves nothing but the choice of read.

## Disposition

Awaits the answers.

## Verdict

**Not yet: H1, M1, M2 and M3.** On the draft whose SHA-256 begins `9b8180d008bc`. The choice of the read, the plus zero, the declared settings and the `ANALYZE` are sound and well measured. What stands is a count that a cut walk gives away, a test that SQLite cannot run, a share that is right at one size only, and one false word about the stored count.
