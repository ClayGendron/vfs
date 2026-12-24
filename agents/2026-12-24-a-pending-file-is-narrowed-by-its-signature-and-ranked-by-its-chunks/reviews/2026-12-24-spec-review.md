# Spec review: A grep reads a pending file only when its signature admits the pattern, and a search ranks a pending file by its chunks

Reviewed: [the spec](../spec.md) at `07cef84a`. Read with it: [the constitution](../../../context/standards/constitution.md), `AGENTS.md`, and of [the research](../../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md) the lines the spec rests on, with studies [08](../../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/08-the-combined-write-and-the-lexical-shape.md), [09](../../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/09-the-signatures-format.md), [10](../../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/10-the-signature-in-the-tree.md) and parts of [11](../../2026-12-23-a-written-file-is-searchable-when-its-write-returns/studies/11-the-half-second-write.md). Not read: any summary of the spec, any account of how it was written, any expected verdict. The brief named places to probe and gave no answers. `src/` and `tests/` matched `07cef84a` when they were read and probed, and gained uncommitted edits while this file was written; `crates/` held such edits throughout, so nothing there is cited except `gram_plan.rs`, which was unmodified. The probes used the installed native build.

Probes run, all EXECUTED on four cores with other work beside them, so times are indicative: (1) one text split under four extensions; (2) 1 and 100 files of 256 KiB split and tokenized; (3) alternations of 10, 64, 65 and 600 arms planned; (4) a text file overwritten with the same bytes as a binary, its row read; (5) a pending file moved from `.txt` to `.py`, then a rebuild, its chunk rows read; (6) a bare SQLite table of 300,000 pending rows, scanned under a `LIMIT` with and without a registered function that rejects.

Not reached: Postgres was not run, so its planner and locks are READ or INFERRED; study 04 was not read; the docs gate and the test suites were not run; `tests/lint` was tried and could not import, since the edited `native.py` asks for a newer build of the extension.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is `content_hash` with `render_generation` an identity of the searchable text?** For the signature, wherever the entry holds a text: yes. Every statement that stores a body or a rendering changes one of the two (READ `writes.py` `_material_values` and `_replace_bodies`, `render.py:356`, `topology.py` `_copy_bodies` and `_execute_replace_copy`, `acceptance.py` `_update_entry`). Three gaps. It does not name the extension, which the words depend on (M1). It does not say that a text is there at all (M2, EXECUTED). Both sides are NULL in the generation for every text file, so equality must be null-safe (L1). A NULL hash for a file with text is a state the tree handles (`topology.py`, `body_hashes`); it matches no row and the body is read. For a rendered binary both readers read `vfs_content`, which is the rendering and never the bytes (READ `content_for_entries`, `grep.py`, `search.py:757`), and that is the text the landing has in hand.
2. **Can the words half be built as written?** The splitter and tokenizer can be called for one file: `Chunk.split` and `Chunk.split_batch` need a path, a text and an extension and no session (READ `chunk.py`, EXECUTED). The index's documents are chunk rows' `content` alone (READ `indexing.py` `_assess_and_split`, `lexical.py` `build_lexical_epoch`). The statistics stay sound with chunks and whole bodies mixed: every document counts once in the documents reached and at most once in a term's frequency, so the rarity stays positive, and the mean length is the epoch's whenever there is one (READ `_overlay_blocks`). An indexed entry's score is its best chunk's (READ `_entries_for_chunks`). Two things downstream do assume a document is an entry: `by_surrogate` and the scorer's cut. The document ids are not specified enough to build (H3).
3. **Is the reader in `grep` sound?** The function is: the one `connect` listener dresses every connection of a SQLite engine, pooled or shared, and already loads the vector extension there (READ `core.py` `_on_connect`). The widest plan is 64 groups, and past that a pattern has no plan and is refused or scans all (EXECUTED: 64 arms give 64 branches, 65 give none), so the statement is bounded. "First 16 in key order" is well defined over a group's set of grams, but contradicts the format cited (M3). Rights, scope and trash are predicates of the same statement and are unaffected by the join. The bound on rows examined is lost (H1).
4. **The write and the reclaim.** Every text-changing site is named. Nothing deletes an entry outside `_purge`: `trash.py:1674` is the one `delete(entry)` in the storage (READ, searched). An upsert on `entry_id` works on both engines, but no bulk helper in the tree makes one (M6). The rebuild's walk holds to its rule. The delete by encoded entry does not fit the rebuild, and it has no guard for a row rewritten during the pass (M5).
5. **Scale**, **tests** and **scope**: in the sections below.

## Decisions, one line each

1. Decision 1: holds, on study 08's comparison of shapes.
2. Decision 2: does not hold for the words (M1) nor for an entry with no text (M2); the comparison must be null-safe (L1).
3. Decision 3: does not hold for the words: a move changes the extension and so the chunks (M1).
4. Decision 4: holds, on `_attach_blob_storage_ddl` (`rows.py:1194`).
5. Decision 5: holds; the number is 44 today (`rows.py:155`).
6. Decision 6: holds; one field, a decision SQLAlchemy takes no position on.
7. Decision 7: the format holds; the citation does not: the exact form is section 3 of study 09, and section 2 is its terms (M3).
8. Decision 8: holds.
9. Decision 9: holds.
10. Decision 10: holds as a choice, and departs from the format cited, which stores 64 zero bytes; the departure is not named (M3).
11. Decision 11: holds.
12. Decision 12: does not hold: the two limits do not bound a call (H2), and "the write call" is undefined for a copy and a landing (M4).
13. Decision 13: holds where the extension is unchanged (M1).
14. Decision 14: holds; exact enough to build.
15. Decision 15: holds.
16. Decision 16: does not hold: the document ids are undecided (H3).
17. Decision 17: the sites hold; the rule for a site that leaves no text is missing (M2).
18. Decision 18: holds, except where M2 shows a row that stays valid.
19. Decision 19: holds for a plain write and a batch; silent for the others (M4).
20. Decision 20: the budgets hold; the statement is not chosen (M6).
21. Decision 21: holds, on `prove_unchanged` and `settle`.
22. Decision 22: the predicate holds; the statement it makes is unbounded (H1).
23. Decision 23: contradicts the format cited (M3).
24. Decision 24: holds for Postgres; the SQLite form and the way out of the cache are not said (L2).
25. Decision 25: holds.
26. Decision 26: holds; `search` reads the entry columns in one statement and the fresh rows in a later one, and a rival write between them only makes the row invalid.
27. Decision 27: holds in arithmetic; the scorer's cut is undecided (H3).
28. Decision 28: holds, on `_overlay_bodies` and `_observe`.
29. Decision 29: holds for the count of bodies; H1 adds a bound it lacks.
30. Decision 30: holds for a refresh with a guard, not for a rebuild (M5).
31. Decision 31: holds.
32. Decision 32: holds; the deletes take row locks alone.
33. Decision 33: holds as a named change of behaviour, reversible, listed under Choices to confirm.
34. Decision 34: holds for a write; the pins `search` changes are not named (L3).

## Acceptance criteria, countable as written

1. Kernel against oracle, worked examples bit for bit: countable, `tests/test_native.py`.
2. Table, column order, schema number, storage: countable, `tests/models/test_rows.py`.
3. A valid row after each site: countable, by state.
4. Bodies fetched by a `grep` for an absent word: countable. "At most a stated few others" is not countable until the number is stated; the format is deterministic, so a fixed corpus gives an exact number (M7).
5. Stale, deleted and retagged rows: countable, by equality of lines and a body count.
6. The scan budget counts bodies: countable; needs the budget lowered, as `test_search.py` already does.
7. The 10,000-file batch: "does not grow with a second 10,000" cannot be met as worded, since decision 20 chunks by bytes and a batch of 20,000 takes twice the statements (M7).
8. The `search` cases: countable.
9. Refresh and rebuild reclaim: countable.
10. The leak test: countable.
11. The floor: countable.
12. The randomized equality: countable.

## The tests and the scope

- Scope: one pull request, large but whole: three kernels, one table, two readers, one reclaim. The signature half can stand alone and the words half was never run on the real path. A cut in two is possible at the words columns and is not required.
- Decisions with no test that would fail if broken: 3 (a text that returns to an earlier one), 10 (no row for a short body), 18 (`accept_body`), 19 (derived before the transaction), 20's byte budget, 21 (an unchanged write writes no row), 24 (the statement cache), 27's rarity of a term the epoch never saw over chunks, 28 (one region, id -1), 32 (no wait). They are finding M7.
- Depends on: nothing unbuilt. The named code paths exist at `07cef84a`; no file under `src/`, `tests/` or `crates/` differs in history from the `58652417` the spec names.

## Scale and the production posture

- `grep`'s scan, per verb call: one signature test a pending row in scope, with no bound and no deadline inside the statement (H1). At the 2,500 to 10,000 pending rows a refresh leaves it costs less than today.
- `search`'s words, per verb call: in proportion to the pending files, cut at 25,000 nominees and metered in batches with the deadline between them. In proportion to pending files, as today, and less of it.
- The write, per file, about 1,050,000 a day: one row by its own key, no hot row.
- The derivation of words, per call: up to 25 MB split (H2).
- The batch: chunked by binds and bytes. 10,000 rows of 1,150 bytes under a 1 MiB budget are about 12 statements (INFERRED).
- The refresh's delete: one membership statement a chunk of posted and kept entries, bounded.
- The rebuild's delete by encoded entry: 10,000,000 keys inside the publish (M5).
- The rebuild's walk, per corpus: slices by key, bounded in memory, interruptible.
- Locks: no table lock. On SQLite, derivation inside an edit's, an append's or a copy's transaction holds the one writer (M4). No read waits on a write.

## Constitution and AGENTS.md checks

- Primitives: composes Entry and Candidate; the fresh row is a storage detail with no path. No sixth is added.
- Articles touched: 2 and 5, enumeration bounded. H1 stands against Article 5's bound and the wall every content search carries.
- Posture: no numpy, no pure-Python fallback, oracles under `tests/support/oracles/`, counts and no clocks, no designed cap on scale. The limits of decision 12 fall back to today's path and are not caps. The generic floor keeps today's answers. The in-memory backend is SQLite and takes the same path.

## Premortem

- A mount is seeded with millions of files before its first rebuild, and a `grep` for a rare word holds a connection for many seconds past its wall: H1.
- An agent saves a folder of a hundred large Markdown files and the write takes seconds: H2.
- `search` returns odd ranks when files with words and files without meet in one call, since two documents share an id: H3.

## Findings, most severe first

1. **H1. The scan statement examines every pending row, with no bound and no deadline** (Decisions 22 and 29, Cost). On `dev` the `LIMIT` stops the scan at 25,001 pending rows. With the test in the statement, rows the signature rejects do not count, so a rare word tests every pending signature in one statement. The deadline is read only between statements (READ `scope.py`, `entries_for_scan`, the loop over `wheres` and `rights`), and no statement timeout exists in the storage (READ, searched). EXECUTED, probe 6: with 300,000 pending rows the plain scan stopped at 25,001 rows in 15 ms; the joined scan tested 300,000 signatures in one statement of 1.4 s to answer nothing. INFERRED: 10,000,000 files written before a first rebuild take most of a minute and read about 11 GB. Consequence if built: a read whose cost grows with the corpus and that no wall stops. Fix text, for decision 22: "The statement reads the pending rows in pages by path: an inner select takes the next `SCAN_TIER_BUDGET` pending rows in scope and in rights past the last path, the outer applies the join and the test. Pages follow until the limit is filled or no row is left, the deadline is read between pages, and a scan the wall stops is recorded as the wall's truncation. At or below 25,000 pending rows it is one statement, as today." With a counted test that lowers the page and expires the deadline between two pages.
2. **H2. The two limits on words do not keep a write within half a second** (Decision 12). Each limit bounds one factor and nothing bounds the product, 100 files of 256 KiB, 25 MB. EXECUTED, probe 2: splitting one such call took 2.4 s for Markdown and 1.0 s for Python on four cores, and tokenizing 0.4 s more. The decision's reason is that a write returns within half a second. The 100 files of study 11 averaged 9 KB. Consequence if built: a permitted call takes about 3 s of added time. Fix text: "Words are made when the call holds at most 100 files with text, no body is over 256 KiB, and the call's bodies together are at most 1 MiB; past any of the three no file of the call gets words." With a test at each edge.
3. **H3. The ids of the overlay's documents, the kernel's return and the scorer's cut are undecided** (Decisions 16 and 27). Decision 16 returns "(document, count, length)" and takes rows of `(chunk_lengths, words)` with no id. Today a document's id is the entry's surrogate id (READ `search.py`, `_surrogate_ids`, `by_surrogate`), the codec needs strictly increasing ids in a term, the scorer adds by id and breaks ties by id. A chunk numbered from 0 can equal a whole body's surrogate id, and the scorer then adds the two files' scores. The scorer is also called with `SCAN_TIER_BUDGET` as its depth (`score_blocks(..., SCAN_TIER_BUDGET)`), which today can never cut, since it is also the most files nominated. With chunks as documents it cuts silently: 25,000 files at the reference ten chunks are 250,000 documents. Consequence if built: two builders build different things, one of them ranks wrongly, and matching files vanish with no record. Fix text: "The overlay numbers its documents itself, from 0 upward across the whole call: a file with words takes one id a chunk, any other file one id, and an array holds the entry of each id. The surrogate ids are no longer read. The words kernel takes rows of `(first id, chunk_lengths, words)`, the terms and a budget, and returns `OverlayPostings`: `reached` and `total_dl` count chunks, a file is counted whole or not at all, and `completed` says whether every file was. The scorer is asked for every document, and each entry keeps its best." With a test that mixes both kinds in one call and one that has more matching chunks than the budget.
4. **M1. The words are not a function of the text alone** (Decisions 2, 3, 13, 17). The splitter picks its grammar by the file's extension (READ `chunk.py`, `split_batch`). EXECUTED, probe 1: one text gave 72 chunks as `.py`, 63 as `.md` and 75 as `.txt`. A move rewrites `ext` and changes neither column of the identity (READ `topology.py`, `_execute_move`), so the old words stay valid; EXECUTED, probe 5: the pass then split the moved file by its new extension, into other chunks. A replacing copy keeps the destination's extension, so the source's is the wrong one to split by. Closes with: "The words are a function of the text and the extension. The row holds `words_ext`, the grammar's name or the notebook's or neither, and its words are valid only while it equals the one the entry's `ext` resolves to. A replacing copy splits by the destination's extension", or the extension's grammar folded into `words_tag`; and a test that moves a pending `.txt` to `.py` and finds the body read.
5. **M2. A row can stay valid for an entry that holds no text** (Decisions 2 and 17). EXECUTED, probe 4: a text file overwritten by the same bytes as a binary keeps its `content_hash`, has a NULL generation on both sides, is `pending` a rendering, and has no `vfs_content` row. No text is stored, so no upsert runs, and the text's row is still valid. `search` then ranks the file from its words, cuts at the limit, finds no body for the preview and drops it (READ `search.py`, `ordered` after `_overlay_bodies`), so the answer comes back short. A landing that stores no text at a hash and generation the row already carries is the same case. Closes with: "A site that leaves an entry with no text deletes its fresh row in the same transaction", listed in decision 17 for `_replace_bodies`, `land_renderings`, both copies and `accept_body` of a binary, and a test of the overwrite.
6. **M3. The format is cited at the wrong place and departed from without saying so** (Decisions 7, 10, 23). Section 2 of study 09 is its terms; the exact form is section 3. Its section 3.4 takes the 16 keys at `floor(i × n / 16)` over the sorted keys, and asks every first hash before any second; decision 23 takes the first 16. Its section 3.1 stores 64 zero bytes for a body with no trigram; decision 10 stores no row. Section 9 of the study measured the first 16 under 8 bits and says every engine run used the spread. Consequence: a parity test against the study's spike and the spec disagree. Closes with: "section 3" in decision 7; "at most 16 trigrams a group are tested, those at `floor(i × n / 16)` of the `n` sorted keys, first hashes before second" in decision 23; and in decision 10, "the kernel gives 64 zero bytes for such a body, as the format says, and the write stores no row".
7. **M4. Which sites make words, and what they hold while they do, is not decided** (Decisions 12, 17, 19). "The write call holds at most 100 files with text" has no meaning for a landing, which the pass that lands it splits again at once, nor a stated one for a directory copy. An edit, an append and both copies learn the text inside the transaction; on SQLite that is the one writer, and one 256 KiB Markdown body splits in about 70 ms (EXECUTED). A copied body may arrive as bytes that are not valid UTF-8 (study 10, section 8), and the splitter takes a string. Closes with: "A landed rendering gets a signature and no words, since its pass indexes it. A copy counts the files of one operation against the limits. An edit, an append and a copy derive inside their transaction, bounded by decision 12's bytes; deriving an edit before it is later work. A body that is not valid UTF-8 gets a signature and no words", and the cost named under Per lock.
8. **M5. The reclaim by encoded entry is wrong for a rebuild and unguarded for a refresh** (Decision 30). In a rebuild the entries encoded are the whole corpus: `state.covered` (READ `indexing.py`, `publish_epoch`). Deleting by those ids is about 306 membership statements and 10,000,000 key probes inside the publish, which holds SQLite's writer, for rows decision 31's walk removes anyway. In a refresh the flip is guarded by version and does not say which rows it reached (READ `_flip_flags`, which returns nothing), so an entry rewritten during the pass stays pending and would lose the row its new write made: its rank and its narrowing go back to today's until the next pass. Closes with: "A refresh deletes, inside its publish and after the flips, the rows of its kept and posted entries whose entry is now encoded. A rebuild deletes none by id: its walk, after the publish, removes them", and a test that rewrites a file at the `refresh:before-publish` seam and finds its new row standing.
9. **M6. The upsert is not chosen, and its cost is another statement's** (Decisions 17 and 20, Cost). The tree's many-row owner, `bulk_insert`, is an insert alone: a binary `COPY` on asyncpg, the driver's executemany on SQLite (READ `bulk.py`). A `COPY` cannot carry `ON CONFLICT`, and Core's executemany without `RETURNING` is one execution a row. The 33 to 35 statements and 11,321 parameters of study 10 were measured with a delete and that bulk insert (READ `slice.patch`, `drop_signatures` and `insert_signatures`). Closes with: "Rows of entries created by the call go through `bulk_insert`. Any other goes through one multi-row `VALUES` insert with `ON CONFLICT (entry_id) DO UPDATE`, built by `upsert_constructor` and sized by `rows_per_statement` and the byte budget, in `entry_id` order", or the slice's delete and insert with decision 34's pin at two for an overwrite.
10. **M7. Ten decisions have no test, and two criteria cannot be counted** (Tests). The decisions are listed under The tests and the scope. "A stated few others" states no number, and "does not grow with a second 10,000" contradicts decision 20. Closes with: a named test for each decision listed, or a line saying which are pinned by review alone; the number of false candidates on the fixed corpus; and "the statements for 20,000 files are at most twice those for 10,000, and no statement is wider or heavier than the two budgets".
11. **L1. The comparison must be null-safe** (Terms, Valid; Decision 2). `render_generation` is NULL on every text file, and `NULL = NULL` is not true, so a plain equality finds no row valid. Fix text: "Two absent generations are equal: the comparison is `IS NOT DISTINCT FROM`, or its spelling on the engine. A NULL `content_hash` equals nothing."
12. **L2. The two engines' forms and the way out of the cache** (Decisions 22 and 24). Fix text: "On Postgres the fragment is the `get_bit` terms. On SQLite the function takes the bits and the finished hashes packed in one value. Whatever the join and the test bind is added to the scan's `spend`. The fragment is a clause element that declares itself uncacheable, with `inherit_cache = False`, so the statement that carries it is compiled each call and stored never." Study 09, section 16, prefers the compiled test on Postgres past 512 terms, and the spec should say that is not built.
13. **L3. The pins of `search` that change are not named** (Decision 34, Tests). `test_search.py` pins the overlay's statements, one surrogate read and one body read a batch (`test_the_overlay_fetches_bodies_in_byte_batches`), the shape of `_overlay_blocks`, and its scores against the oracle. Fix text: "The overlay's statement counts in `tests/storage/database/test_search.py` change: the surrogate read goes and one read of the fresh rows a batch comes. The tests of the body path keep their claims by deleting the fresh rows first."
14. **L4. A refused file's words are said two ways** (Decision 11, Left as it is). A file refused for its trigrams can be under 256 KiB and gets words by decision 12, while Left as it is says `search` reads a refused file's body as today. Fix text: "A refused file over 256 KiB has no words, and `search` reads its body as today; a smaller one is ranked by its chunks and is so for good."
15. **L5. A damaged `bits` value** (Decision 22). A value of zero bytes makes `get_bit` raise and fails the whole call on Postgres. Fix text: "A row whose `bits` is empty is not valid."

## Checked and found clean

- The four sites that store a body and `accept_body` are all there are: every write to `vfs_content` in the storage was searched (READ).
- The one purge deletes entries; the session folder's purge goes through it (READ `trash.py`, `purge_slice`).
- A pass's chunk step reads `Chunk.split_batch` with the defaults, so a write that calls it with the same path, text and extension gives the same chunks (READ).
- The widest plan is 64 groups, 3,072 bit tests at 16 trigrams, the same for any pattern a caller sends (EXECUTED, READ `gram_plan.rs:45`).
- The SQLite function is registered on every connection by the listener that exists; no reader is made outside the engine core (READ).
- Rights: the filter only removes rows from the scan, and every row still passes the view and the gates (READ `entries_for_scan`).
- The generation re-read at the end of both verbs is untouched, and a pass that publishes between the scan and the read still redrives.
- A deleted file is `NOT encoded` and keeps its row until the next rebuild; a `grep` of the trash is narrowed until then and reads bodies after. Right either way.
- Files under `/tmp` get rows no `grep` asks for, removed by the rebuild's walk. Waste, small, and named.
- Choices to confirm: each names its options, its reason and a reversible side.

## Disposition

The fifteen findings above were answered in the spec at `525e2e7a`; the numbered findings under New findings on the re-read were made against that text.

1. **H1**: fixed: decision 22a pages a filtered scan 25,000 pending rows at a time in path order, reads the deadline between pages and records the wall, with a counted test. READ, confirmed; how a page tells the next one where to start is M8.
2. **H2**: fixed: decision 12 adds a total of 1 MiB a call beside the two limits, and past any of the three no file of the call gets words. READ, confirmed.
3. **H3**: fixed: decision 16 gives the kernel each row's first id and has it return `OverlayPostings`, and decision 27a numbers documents from 0 across the call, drops the surrogate ids and scores every document. READ, confirmed.
4. **M1**: fixed: decisions 1 and 3 and the term Valid hold the entry's raw `ext` in `words_ext`, and words are valid only while it equals the entry's. READ, confirmed. The departure is sound: equal extensions give equal grammars, so no stale words pass; two extensions of one grammar, as `.yml` and `.yaml`, cost one body read; and the test is a comparison of two stored values.
5. **M2**: fixed: decision 17 deletes the row at every site that leaves an entry with no text, names the four, and the overwrite has a test. READ, confirmed.
6. **M3**: fixed: decision 7 cites section 3, decision 10 names its departure, and decision 23 takes the spread of 16 with first hashes first. READ, confirmed.
7. **M4**: fixed: decision 12a gives a landing and a body that is not valid UTF-8 a signature alone and counts a copy as one operation, and decision 19 and Cost name what an edit, an append and a copy derive inside the transaction. READ, confirmed.
8. **M5**: fixed: decision 30 has a refresh delete after its flips only the rows whose entry is now encoded, and leaves a rebuild to the walk of decision 31, with a test at the publish seam. READ, confirmed.
9. **M6**: fixed: decision 20 chooses one multi-row `ON CONFLICT` upsert at every site, with its builder, its two budgets and its row order. READ, confirmed. The departure is sound: one shape is right for a created and a replaced row alike, stays inside both caps, and adds one statement to a single write. Its cost for a batch is not the one the spec quotes, which is L6.
10. **M7**: fixed: each of the ten decisions has a test, the count of false candidates is exact on a fixed corpus, and the batch criterion is twice the statements within both budgets. READ, confirmed.
11. **L1**: fixed: the term Valid and decision 2 compare the generation null-safe. READ, confirmed.
12. **L2**: fixed: decisions 22, 23 and 24 give the two engines' forms, the bind spend, the uncacheable element and the compiled test not built. READ, confirmed.
13. **L3**: fixed: decision 34 names the overlay's pins in `test_search.py`. READ, confirmed.
14. **L4**: fixed: decision 12a and Left as it is agree on a refused file's words. READ, confirmed.
15. **L5**: fixed: the term Valid refuses an empty `bits`. READ, confirmed.

### New findings on the re-read

1. **M8. A page whose rows are all rejected gives the reader no place to go on from** (Decision 22a). The outer select returns only the rows whose bodies must be read. When every row of a page is rejected, which is the common case for a rare word, nothing comes back: neither the last path of the page nor whether the page was full. The spec does not say how either is learned. Consequence if built: a reader that takes the last path it saw, or that takes an empty answer for the end, stops early and loses matches in later pages with no record, or repeats a page. The test named, one statement a page, does not place a match past a rejected page. Fix text: "Each statement also returns the page's edge: its last path and the number of rows the inner select held, whether or not that row is admitted. The next page starts past the edge, and the scan ends when a page held fewer rows than its size. A scan that runs as several statements, one for each group of arms or rights, pages each of them on its own." With: "with the page lowered, the only match stands past two pages whose every row is rejected, and it is found."
2. **L6. The batch's cost is quoted from another statement** (Cost, per batch; Decision 20). The 33 to 35 statements and 11,321 parameters of study 10 are a delete and a bulk insert. EXECUTED, on a bare table of the row's shape: 10,000 rows of 1,150 bytes at 900 a statement are 12 upserts and 0.65 to 0.71 s on SQLite, and one such statement takes 66 ms to compile for Postgres, on the event loop, since a multi-row `VALUES` is compiled each time. One single-row upsert run by the driver's executemany took 46 ms for the same rows on SQLite. Fix text: "A 10,000-file batch writes its rows in about 12 upserts, bounded by the 1 MiB of blobs; study 10's counts are for a delete and a bulk insert. Compiling them takes about 0.7 s a batch, inside the write's transaction. An executemany of one single-row upsert is the direction if that is felt."
3. **L7. A rebuild that publishes nothing has no publish to walk after** (Decision 31). `_gram_phases` returns early when no epoch was built (READ `maintenance.py`). Fix text: "The walk runs in every rebuild, after the publish where there is one."
4. **L8. A binary written over a file adds a statement decision 34 does not count** (Decisions 17 and 34). Fix text: "A write that replaces a stored text with a binary rises by one as well, for the delete of its fresh row; a created binary adds none."
5. **L9. Two lines are behind the decisions** (Choices to confirm, Not checked). Fix text: "the limits of 100 files, 256 KiB and 1 MiB" in the choice on decision 12; and the line on whether the splitter and tokenizer can be called for one file leaves Not checked, since the review ran them so.

M8 and L6 to L9 await their answers.

## Verdict

Not yet: H1, the scan examines pending rows with no bound and no deadline; H2, the limits on words allow a call of about three seconds; H3, the overlay's document ids and the scorer's cut are left to the build; and M1 to M7. On `07cef84a`.

2026-12-24, re-read on 525e2e7a: Not yet: M8, a page whose rows are all rejected gives no place to go on from. Every one of the fifteen first findings is confirmed fixed; L6 to L9 are write-ins and do not hold the verdict.

## Disposition of the re-read's findings

1. **M8**: fixed: decision 22a returns each page's edge, its last path and its row count, ends on a short page, and pages each statement of a split scan on its own; the test of a match past two rejected pages is named.
2. **L6**: fixed, by the direction the finding names and not its fix text: decision 20 is a single-row upsert run by the driver's executemany, bounded by a row count and a byte budget, and the Cost line no longer quotes study 10's statement. Whether asyncpg's executemany is reached is under Not checked and is the build's to show.
3. **L7**: fixed: decision 31 says every rebuild walks, after its publish where it has one, with a test.
4. **L8**: fixed: decision 34 counts the delete when a binary replaces a text.
5. **L9**: fixed: the choice on decision 12 names three limits, and the answered line left Not checked.

These five lines were not re-read by the reviewer. The code review reads the build against the spec as it stands.
