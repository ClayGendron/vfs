# Code review of a pending file narrowed by its signature and ranked by its chunks

A fresh reviewer that did not write the change reviewed it against [the spec](../spec.md) and [its review](2026-12-24-spec-review.md). The range is `58652417..99600f43`, whose code commits are the five under Scope; the tree was clean at the tip. Re-run: `tests/storage/database/test_fresh.py`, `tests/models/test_fresh.py`, `tests/models/test_rows.py` and `tests/test_native.py` with the Postgres 19 leg on asyncpg, 419 passed; the Postgres cases of `test_fresh.py` on psycopg 3, 73 passed; `test_grep.py`, `test_search.py`, `test_integrity.py`, `test_refresh.py` and `test_render.py` with the asyncpg leg, 352 passed; `tests/lint`, 59 passed; `ruff check`, `ruff format --check` and `ty check` at zero. `scripts/ci.sh`, the whole suite and `scripts/docs.sh check` were not run: CI runs them for the same head. The method is one reviewer, lenses in order. The box is 60 minutes and was not timed; every lens was finished, with what was not reached named in each ledger. EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Scope

- `19cb4763` Add the gram signature kernel and the table that holds a fresh row
- `058df312` A pending file is read by grep only when its signature admits the pattern
- `6c172aec` Add the two kernels that make a file's words and count a query over them
- `e2f4fc34` A pending file is ranked by its chunks, from words its write left
- `9a0720e5` A page of the filtered scan sorts nothing but its own run

The diff over `src`, `crates`, `tests`, `documentation` and `pyproject.toml` is 49 files, 3,440 insertions and 210 deletions. `documentation/` and `pyproject.toml` are unchanged. There is no drift. The research and spec documents on the branch were not reviewed.

## Acceptance criteria against evidence

The spec lists decisions and tests in place of criteria; each group is judged here.

- Decisions 1 to 6, the row: met. EXECUTED: `test_a_fresh_row_is_keyed_by_its_entry_and_names_its_text`, `test_the_schema_format_is_45`, `test_a_signature_stays_on_its_rows_page` and `test_the_generic_floor_writes_no_row_and_reads_none`. On a live server `attstorage` of `bits` is `m`, and 10,000 rows left 8 KB in the TOAST table beside 16.9 MB of heap.
- Decisions 7 to 11, the signature: met. EXECUTED: the parity rows and the worked examples of `tests/test_native.py`, and the differential greps under Adversarial.
- Decision 12, words only where a call is small enough to split while its caller waits: not met in its purpose, H1 and H2. The three limits are pinned at their edges by `test_a_call_past_a_limit_counts_no_words_for_any_file`.
- Decisions 13 to 16, the words and their kernels: met. EXECUTED: over 180 queries on three corpora, the scores and the order of a search over pending files equalled those after a rebuild, to six places, for the system and for a caller of partial rights.
- Decisions 17 and 18, every site: met but for M1. EXECUTED: the site table under Contract.
- Decision 19, derivation off the event loop and before the transaction: met by the code, pinned in part, M2. Its consequence for an edit and a copy on SQLite is H2.
- Decision 20, one upsert in `entry_id` order: met; the bounds are pinned by `test_a_batch_writes_its_rows_in_bounded_executions`, the order by nothing, M2.
- Decision 21: met, `test_a_store_adds_one_statement_and_an_unchanged_write_none`.
- Decisions 22 to 25, grep's reader: met. EXECUTED: `TestTheFilteredScanIsPaged`, `TestTheTestInTheStatement`, and the differential greps with pages of one, two and seven rows.
- Decisions 26 to 29, the overlay: met. EXECUTED: `TestSearchCountsAPendingFileFromItsWords`. L1 is a cost of decision 27a.
- Decisions 30 to 32, the reclaim: met. EXECUTED: `TestReclaim`, and passes run beside writers on both engines.
- Decision 33: met for the altered file, `test_grep_judges_an_altered_body_by_the_text_the_entry_records`. It does not cover the unaltered file of M1.
- Decision 34: met. READ: each changed pin has its reason beside it and none was weakened.

## Findings, most severe first

1. **H1. One small write ends the serving process** (Adversarial, `critical`; Security, `confirmed` high), `src/vfs/models/fresh.py:230`, reached from `derive` at `src/vfs/storage/backends/database/fresh.py:91`. The write now parses its text with tree-sitter, and the YAML grammar's scanner fails a C assertion on deep nesting, which aborts the process and cannot be caught. EXECUTED: `InMemoryStorage().write` of a 2,200-byte `.yaml` file, `"- " * 1100`, exits 134 with `ts_parser__external_scanner_serialize: Assertion 'length <= 1024' failed`, before any row is stored; `crash.py 1100 write yaml "- "` in the scratch directory. Refutation tried: the splitter's defect is older than the change, since with words turned off the same file is stored and the next `refresh` aborts in the same place. The change moves it from a maintenance pass onto the verb of any caller who may write one file, in the process that serves every other caller. Closes with: a guard in the splitter that sends such a body to the text fallback before the grammar sees it, which mends the pass too, or no words for a grammar whose scanner can abort; and a test that writes the file above.
2. **H2. The time and the memory of the split have no bound, and an edit spends them inside SQLite's write transaction** (Scale, `blocker`; Security, `confirmed` medium), `crates/vfs-core/src/chunk.rs:122`, `src/vfs/models/fresh.py:209`, `src/vfs/storage/backends/database/fresh.py:144`. The three limits bound bytes, and several grammars take quadratic time or worse in the bytes, so a call within the limits is not a call that returns. EXECUTED, one file a call: 255 KB of plain prose named `.lua`, 37.4 s; 250 KB of `<div>` as `.html`, 5.7 s against 0.02 s with words off; 16 KB of `a<` as `.rst`, 12.6 s; 32 KB of `a<` as `.cs`, 5.2 s and 2.9 GB resident; as `.java`, 2.7 s and 3.5 GB. EXECUTED on a SQLite file: an edit of the `.html` file took 5.4 s and another caller's one-line write waited 5.3 s behind it; with words off, both took 0.02 s. Refutation tried: ordinary code, prose, SQL, CSV and JSON under their own extensions split in under 0.4 s, so the defect needs a mismatched, generated or hostile file; `AGENTS.md` still forbids a lock held past a commit, and decision 12's reason is a write that returns within half a second. On `dev` only a pass pays this. The spec's Cost line, about 100 ms for a mebibyte inside the transaction, holds for Markdown alone. Closes with: a budget on the parse, which tree-sitter's progress callback carries, past which the call's words are absent and `search` reads the body; the same budget covers the memory, which grows with the parse; and a counted test that a parse past the budget leaves a signature and no words.
3. **M1. A copy can give an unaltered file the signature of another file's altered text, and grep then misses its lines** (Contract, `breach`), `src/vfs/models/fresh.py:76` and `src/vfs/storage/backends/database/fresh.py:99`. Values are shared by hash, generation and extension, which name the recorded text and not the text in hand; a copy reads bodies as they stand. Two files of one recorded text, one altered behind the store, are both given what was made from whichever comes last. EXECUTED, `twin.py`: `/d/a.md` and `/d/b.md` hold `zebracorn words`, `/d/b.md` is altered in the table, `/d` is copied to `/e`; a read of `/e/a.md` returns `zebracorn words`, and a grep of `/e` for `zebracorn` returns nothing; with the fresh rows deleted it returns `/e/a.md`. Refutation tried: decision 33 excuses a body that differs from the text its entry names, and `/e/a.md` does not differ; the module's own promise is that a row "leaves no file out of an answer". It is Medium and not High because it needs an alteration behind the store and a twin in one copy, and the next pass mends it. Renderings share values the same way (INFERRED). Closes with: `Derived` keyed by the whole `FreshText`, text included, and the probe as a test.
4. **M2. Four written decisions are held by no test** (Tests, `medium`, survived mutants). EXECUTED in a copy of the tree outside the checkout, SQLite leg: `return await call_offloaded(offload_pool(), work)` made `return work()` in `derive` leaves `test_fresh.py` green, so nothing holds "off the event loop"; the derivation taken away from before the transaction for a rendering, for `accept_body` and for the tools' write leaves green `test_fresh.py` with `test_render.py` and `test_indexing.py`, with `test_integrity.py`, and with `test_command_line.py` and the conformance file; `sorted(held)` made `held` in `store_fresh` stays green; and the extension dropped from `FreshText.key` stays green, so nothing holds that one text written as `.py` and `.md` in one call gives each its own words. No wrong answer follows from any of the four, which is why this is not a High. Closes with: a `LoopTicker` row for `derive`, the order-of-steps test run over the three other sites, an assertion on the `entry_id` order of an execution's rows, and one write of one text under two extensions.
5. **L1. The overlay scores every pending chunk on the event loop** (Scale, `minor`), `src/vfs/storage/backends/database/search.py:817`. The depth was at most 25,000 documents and is now every document. EXECUTED: 0.02 s at 25,000, 0.28 s at 250,000, which is the spec's own example, and 1.1 s at 1,000,000, with every other call on the loop stopped. At the reference deployment's 2,500 pending files it is about 25,000 documents. Fix: run `score_blocks` and the fold of its answer through `call_offloaded`, as the two steps before it are.
6. **L2. A docstring overstates its guarantee** (Contract, `decay`), `src/vfs/storage/backends/database/fresh.py:10`: "a site that fails to write one is slow and never wrong" is true, and beside it nothing says that a site must make a row from the text it stores. Fix text, after that sentence: "A site that writes one makes it from the very text it stores, and never from another entry's of the same hash."
7. **L3. The walk's second judgement has no test** (Tests, `low`), `src/vfs/storage/backends/database/fresh.py:330`. EXECUTED: the delete without `dead` stays green. The loss would be a body read. Fix: a rival's upsert committed between the slice's read and its delete, or the clause and its sentence removed as cover for an engine that is not served.
8. **L4. The spec's Cost section is false on the split** (Contract, `decay`), `spec.md`, "Per lock". Fix text: "words cost a parse, whose time depends on the grammar and the text and is stopped at the parse's budget."

## Lenses

### Contract

Method: the module docstrings, the decisions and the commit messages were read first, then the code. Every site that stores or changes a text was found by a search for writes to `vfs_content`, `vfs_blobs` and `content_hash`.

- `_replace_bodies` in `writes.py`, which a write, a batch, an overwrite, an edit, an append, the tools' write, the first files of a session folder and any file beneath `/tmp` all reach: upserts, or deletes for bytes and for a text of no trigram. A row whose creation lost to a rival carries the rival's id and is not taken for a minted one.
- `_copy_bodies` and `_execute_replace_copy` in `topology.py`: upsert, with the destination's extension and the source's generation; the replacing copy that answers `unchanged` changes no body. M1 is here.
- `land_renderings` in `render.py`: upserts under the generation, only for rows the stamp reached.
- `_commit_acceptance` in `acceptance.py`: upserts a text and deletes for bytes. A body whose digest equals the recorded one is not accepted anew.
- `_purge` in `trash.py`: deletes. The retention pass also removes orphan bodies, whose fresh rows the walk of the same rebuild takes.
- A move, a delete and a restore keep the entry's id, hash and generation, so the row stays right; a move that changes the extension makes the words absent. `chmod`, a relabel and a session's folder claim touch no text.
- There is no verb that restores a version in place: a caller reads the version and writes it. The memory backend is the database backend; there is no other.

Departures under "As built" were judged one by one: the fold's digest in the tag, the boolean field, the page of one row more, the delete of an overwrite that leaves no signature, the reclaim of files beneath `/tmp`, `SKIP LOCKED`, documents numbered from 1, the tags in the statement with the rest compared in Python, one file a call of the splitter, and the damaged batch counted from its bodies are each sound. The claim that ten patterns add nothing to the compiled cache is pinned.

Documentation: no page for users, no Maintainers page and no glossary term is owed. No published page describes how a file awaiting the index is served, no exported name is added, and the two changes a caller sees are cost and rank. The docstrings of `grep.py`, `search.py`, `refresh` and `rebuild` say what is true now.

Checked and found clean: the docstrings and the messages above, `valid` against null generations and null hashes, the page's edge, the words' validity. Not reached: whether the docs site builds, which CI holds.

### Scale

- The upsert: one statement of nine parameters whatever the batch. EXECUTED: 10,000 files of 5 KB sent ten driver calls of 1,000 rows on asyncpg and on psycopg 3 and ten on SQLite, each an executemany, with 343 MB resident for the process.
- The page statement binds two beyond the page it wraps, and both are charged to the arms' budget; the bit tests are literals in flat `AND` and `OR` lists, so no depth cap is met. EXECUTED: the widest plan, 3,072 tests, took 0.13 s over 10,000 files on Postgres.
- SQLite plans. EXECUTED: with statistics that say `vfs_fresh` holds one row the join is a scan of that table for each row of the page, 3.0 s at 10,000 pending files against 0.04 s for the seek. The tree bounds it: the write's own listing names a table that grew tenfold, the analysis follows the commit, and a checkout replaces a connection whose statistics moved, a second mount's connections included. After one 10,000-file write over such statistics both mounts sought the key. What is left is the moment between that commit and its analysis. No finding.
- Postgres plans. EXECUTED: a nested loop on the primary key with stale statistics and a hash join with new ones, 20 and 25 ms at 10,000 pending files.
- Memory: a page holds at most 25,001 entry rows, as `dev` did; the overlay holds one batch's words; a batch holds its signatures, about 1 KB a file and at most 16 KB, beside bodies that are larger.
- Locks: no reader waits on a row of the table. The refresh deletes by key inside its publish; the walk holds one slice of 1,000 rows, passes over a held row and stops between slices when the lease is lost. H2 is the one lock held for more than a commit.

Checked and found clean: every added `IN` list goes through `chunked` and `membership`; no hardcoded chunk stands in for an engine cap. Not reached: 25,000 files of ten chunks through the verb itself, and a rebuild's walk over millions of rows.

### Tests

The tests are at the layer of the behaviour, count statements, bodies, rows and pages, and none reads a clock. The seam tests place a real rival. EXECUTED mutants, nine applied in a copy of the tree: the fold that keeps a file's last document for its best is killed by `test_files_with_words_and_files_without_are_scored_once_each_on_one_scale`; those of M2 and L3 survive; `_DERIVE_BATCH_BYTES` without a bound survives, which is a bound on memory alone and is noted here. The changed integrity test keeps its claim that a grep hashes no body and takes its hit from text both bodies hold, and a new test beside it states decision 33. `test_indexing.py` narrows a spy to text because the walk calls `length` on bits; the count it held is unchanged.

Checked and found clean: the changed pins of statement counts, each read beside its reason. Not reached: the rows of the mutant ledger were not replayed; `V1` to `V4` and `W2` touch the changed functions and the suite of `test_grep.py` that kills them is green.

### Ownership

Layer map: `vfs.native`, `vfs._native` on rung 0; `vfs.models.chunk`, `vfs.models.chunking`, `vfs.models.fresh`, `vfs.models.rows` on rung 4; the fourteen touched modules of `vfs.storage.backends.database` on the rung of `vfs.storage.backends`; adds `vfs.models.fresh` to rung 4, `vfs.offload` to rung 7 and `vfs.batching` to rung 1, all below their importers; ladder unchanged.

Size: `models/fresh.py` 0 to 231, `database/fresh.py` 0 to 351, `chunk.py` 119 to 102, `chunking.py` 514 to 539, `rows.py` 1,239 to 1,275, `native.py` 176 to 177, `acceptance.py` 525 to 540, `backend.py` 2,593 to 2,599, `core.py` 435 to 438, `dialects.py` 1,022 to 1,031, `grep.py` 801 to 812, `indexing.py` 1,004 to 1,010, `maintenance.py` 937 to 981, `render.py` 458 to 473, `scope.py` 409 to 450, `search.py` 1,020 to 1,055, `topology.py` 1,217 to 1,245, `trash.py` 1,706 to 1,708, `writes.py` 1,423 to 1,456; allowlist unchanged.

| Logic | Rightful owner | Today |
|---|---|---|
| The two formats, their tags, the limits, the filter | `models/fresh.py` | the same |
| The route from an extension to its chunks | `models/chunking.py` | the same, moved out of `Chunk.split_batch` |
| The upsert, validity, the test's spelling, the reclaim | `database/fresh.py` | the same |
| The paging loop and the deadline between pages | `scope.py`, which owns the scan's bounds | the same |
| The numbering of documents and the scale | `search.py` | the same |
| Which text an entry is left holding | each site that stores it | the same, one small function a site |

No duplication, no second home of the validity rule: `words_for_entries` compares in Python what `names_text` says in a statement, and the docstring says why. Checked and found clean: imports at the top, banners, comments of two lines, no document cited from code, and the one `assert` that narrows.

### Adversarial

- Lost matches, random: 14 kinds of change over files of mixed case, `İ`, `ı`, `ſ`, `ß`, the Kelvin sign, a BOM, `\r`, `\r\n`, U+2028 and a PDF, then greps of literals, cuts, alternations, classes, gaps, anchors, inline flags, whole words, inverted matches, `/.vfs/trash` scopes and a caller of partial rights, in three output modes, with the fresh rows in place and with them deleted, at page sizes 1, 2, 7 and 25,000. EXECUTED: 8,100 greps on SQLite, 360 on Postgres with asyncpg and 1,200 with psycopg 3, about half with hits, no difference in rows, lines or errors.
- Wrong ranks: 360 searches before and after a rebuild, half as a caller of partial rights, every one equal in order and score where no file is empty. An empty file counts as a document in the overlay and not in the index, which is how `dev` counts it.
- Races: six writers, copiers and deleters beside rebuilds and refreshes with a slice of 20 rows, 25 s on Postgres and 15 s on SQLite. EXECUTED: every pass succeeded, the reader never failed, there was no deadlock, and forty greps afterwards gave the same answers with the rows deleted.
- Hostile texts: H1 and H2.

Refuted leads: a page's edge that skips the same path in the trash; a bit test reached with an empty value on Postgres; a varint of a damaged value that sizes an allocation; a connection of a second mount that keeps old statistics. Not reached: Postgres 15 to 18, which CI runs.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Blocks read: Injection, Access control, Resource and file handling, Business logic, Feature abuse and data leakage.

- Boundary: a caller with `add` or more supplies a text; the control is the three limits of `words_fit`; the sink is the tree-sitter parse in the serving process. `confirmed`, high: H1. `confirmed`, medium: H2.
- Boundary: a caller supplies a pattern; the control is that only integers the engine computed enter the statement; the sink is `SignatureTest` as text. `rejected`: `pack_tests` and the `get_bit` spelling format whole numbers and nothing else, and no path carries the pattern's text there.
- Boundary: a caller of partial rights greps or searches beside files it may not read; the control is the rights group inside the page and the view after it; the sink is the answer, its records and its scores. `rejected`: rights are applied before the join, the page's edge and count stay in the server, and EXECUTED greps as such a caller showed no difference; a pending score counts readable documents alone.
- Boundary: a stored words value altered in the table; the sink is the counting kernel. `rejected`: every length is checked against the bytes present and a fault is a `ValueError` that costs a body read.
- The sandbox of the skill's execution rules was not available; the probes ran as scratch scripts on local stores and on one database of their own, since dropped.

## Standards checks

- *Tests first*: not reproduced.
- *The constitution*: Article 1 holds. Namespace, Entry and the others are untouched, and a fresh row is a storage detail no caller can name.
- *The production posture*: both engines are served with one set of answers and the floor is left out by a profile field; no statement grows with the batch; no numpy and no designed cap on the corpus. H2 breaks the rule on a lock held past a commit.
- *The patterns standard*: one seam, an oracle a kernel, named types, a profile field that says what SQLAlchemy does not model, chunked membership and named seams are all used as written.
- *Tooling*: `ruff check`, `ruff format --check` and `ty check` at zero; `assert` narrows; imports at the top; no spec number in code.

## Disposition

Awaits the answers.

## Verdict

Does not land yet: H1, a 2 KB YAML write that aborts the process; H2, a split with no bound on time or memory that an edit runs inside SQLite's write transaction; M1, which closes with values keyed by the text itself; and M2, which closes with the four tests named. The signature half is sound on every probe but M1, and the ranks are exact. On `99600f43`.

## Second round, 2026-12-24

The change judged is `git diff 99600f43..c83d78ac -- src tests`, with the tree at `537286b8`. The probes of the first round were run again on that tree. Checks run: `tests/storage/database/test_fresh.py`, `test_search.py`, `test_closing.py`, `tests/models/test_fresh.py`, `tests/models/test_rows.py` and `tests/lint` with the Postgres 19 leg on asyncpg, 464 passed; `ruff check`, `ruff format --check` and `ty check` at zero.

### The first round's findings

- **H1: fixed on the write path.** EXECUTED: the write of `"- " * 1100` as `.yaml` returns and exits 0, where it exited 134. No write path imports a grammar: the only callers of the splitter's grammar route are `Chunk.split_batch` in the chunk pass and the notebook splitter it calls, the links kernel is called by the pass, and the imports kernel by no code that stores a text. A `refresh` over that file still exits 134, as it does on `dev`; that older defect stands in [a spec of its own](../../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md).
- **H2: fixed.** EXECUTED: an edit of the 250 KB `.html` file takes 0.03 s, where it took 5.4 s, and the other writer waits 0.02 s, where it waited 5.3 s; the `.cs` file takes 0.02 s. Twenty-seven hostile shapes were tried at the three limits: the worst 1 MiB call takes 166 ms, all spaces, the worst 256 KiB body 42 ms, and the process stays at 109 MB.
- **M1: fixed.** EXECUTED: the untouched copy is found by `grep` with the rows in place, for either file altered, and the answers equal those with the rows deleted.
- **M2: fixed.** EXECUTED, each mutant now fails a test: derivation on the event loop, the rows in the order given, and values not made before the transaction for a rendering, for `accept_body` and for the tools write. The fourth decision, the extension in the key, no longer exists.
- **L1: fixed.** Scoring on the event loop fails a test.
- **L2: fixed.** The docstring says that a site makes its row from the very text it stores.
- **L3: fixed.** A walk that deletes by key alone fails a test on Postgres.
- **L4: open in part.** "As built" gives the new cost, but the "Per lock" line of Cost still reads "about 100 ms for Markdown", and no grammar is run.

### The decision to run no grammar

- Nothing reads the extension for words: no `words_ext` and no `ext` reaches `FreshText`, `derive`, `store_fresh` or `words_for_entries`.
- The rank claim holds. EXECUTED on this repository's own files, code and Markdown, 960 to 1,080 indexed and 120 to 240 pending, 185 to 189 queries, three seeds: the first ten agree with the search after a refresh at 0.957, 0.950 and 0.969 from words, against 0.865, 0.847 and 0.910 from bodies; the first result is the same in 90%, 93% and 89%, against 79%, 78% and 86%.
- A pending file that a refresh puts in the first ten ranks below its whole-body place in 50 of 1,012 cases, by 44 places at most and by four or fewer in most. In the other direction the mean fall is 1.3 to 2.8 places from words and 58 to 81 from bodies.
- Where the pass also uses the plain splitter, 60 queries for each of two callers give the same order and score before and after a rebuild, on SQLite and on Postgres. With `.md` and `.py` files mixed in, the same files answer every query and the scores differ, as decided.

### The hop below 16 KiB

- The race is gone for a call under the threshold, which reaches its session with no hop. EXECUTED: a hop made to return 10 to 18 loop turns late stops `test_closing.py` passing when every write hops, and changes nothing with the threshold in place.
- It stands for a call over the threshold, as a fact of any hop and not a fault: such a write is still refused `backend_unavailable`, in 60 of 60 runs at each of 17,000 and 100,000 characters. No test in reach depends on it: 1,844 tests of the closing, conformance, core, cancelled-start, races and descent files pass with every hop 0.15 s late.
- An edit, an append and a copy inside a transaction follow the same rule, so a small one no longer hops while it holds the write lock. On SQLite that is shorter for the writers behind it.

### New findings

- **N1, Medium. A search misses a pending file when a cut falls inside its word** (`src/vfs/models/fresh.py:220`). The plain splitter cuts a run of over 2,048 characters with no space or newline at a fixed length, so a word there is counted as two halves and the whole word as none. EXECUTED: a minified `.json` file whose only `zebracorn` crosses character 2,048 answers `search` with nothing; with its words off the search finds it from the body, and after a refresh it is found again, since the grammar cuts at nodes. Measured on generated one-line files of 120 to 142 KB: 25 of 8,853, 48 of 8,000 and 32 of 7,226 distinct terms belong to no chunk, and none is lost by the pass. A file with spaces or lines loses none. It is not High because it needs such a file and a word that stands nowhere else in it, `grep` finds it, and the next pass mends it. But "As built" states the cost as rank alone, and the outcome wanted promises the same files. A `.txt` file loses the word after a pass as well, which is older. Fix: where a fixed-length cut falls between two characters of one term, make no words for the text, so `search` reads its body as it did; and add the probe as a test.
- **N2, Low. Three figures are wrong.** `DERIVE_OFFLOAD_BYTES` counts characters and says "two at worst": 16,383 characters of a ligature and a space, 31 KB, take 4.2 ms on the loop. Fix text: "The characters of a call's texts from which ...; about a millisecond, and a few at worst." "As built" says two milliseconds likewise. It also says the plain splitter takes "under a millisecond on each of those files": the `.lua` file takes 12 ms and the `.html` file 11 ms.

### Probed and clean

- Greps with the rows in place against the rows deleted: 3,600 on SQLite, 480 on asyncpg and 360 on psycopg 3, after random operations; no difference.
- Writers, copiers and deleters beside passes, 15 s on Postgres and 10 s on SQLite: no pass failed, and the answers were the same with the rows deleted.
- Security: the boundary of H1 and H2 from a write is `rejected` now; a hostile text reaches only the plain splitter and the tokenizer, both bounded as measured.

### Not checked

- The Python 3.11 leg itself, the whole suite, `scripts/ci.sh`, `scripts/docs.sh check`, and Postgres 15 to 18.
- The exact failure CI saw: the race was reproduced on Python 3.13 by a delayed hop, and not on 3.11.

### Standing verdict

Does not land yet: N1, which closes with no words for a text whose word is cut in two, and its test, or with a reason in the Disposition. Every High and Medium of the first round is closed. On `537286b8`.

## Third round, 2026-12-24

The change judged is `git show fca67ba8 -- src tests`, with the tree at `9ad51aa1`. Checks run: `tests/models/test_fresh.py` and `tests/storage/database/test_fresh.py` on SQLite and the Postgres 19 leg on asyncpg, 200 passed.

- **N1: fixed.** EXECUTED: the minified `.json` and `.js` files whose only `zebracorn` crosses character 2,048 are found while pending, as is the same text named `.txt`. The four generated one-line files, which lost 25, 48, 32 and 6 terms, lose none.
- The guard was attacked. None of the 29 characters `str.isspace` accepts joins two terms or changes the term on either side of it. Of 6,000 random texts, which mix those characters, long runs and awkward letters, 773 kept words, and the terms counted over their chunks equalled those of the whole text in every one. No chunk was empty, and bytes gave the same answer as the text they spell. No pending file found from its body is known to be lost from its words.
- The guard refuses more than it must: about half of the refused random texts had no term cut. The cost is one body read, as before this work, and 4 of this repository's 13,644 files up to 256 KiB are refused.
- **N2: fixed.** The constant's docstring says characters and about four milliseconds, and the spec says 60 ms, 166 ms and at most 12 ms; each agrees with the second round's measurements.
- **L4: fixed.** The "Per lock" line gives the plain splitter's figures.
- Search before and after a rebuild, on SQLite and on Postgres, 60 queries for each of two callers: equal in order and score for plain extensions, and the same files with `.md` and `.py` mixed in.

### New finding

- **N3, Low. A docstring is stale** (`src/vfs/models/fresh.py`, `fresh_values`). It says that each text that is valid UTF-8 has its words. Fix text: "With *words*, each text has its words too, counted over the plain splitter's chunks of it, unless it is not valid UTF-8 or the splitter cuts it inside a run."

### Standing verdict

Lands: no High or Medium stands, and N3 is a write-in that needs no round. On `9ad51aa1`.
