# A grep reads a pending file only when its signature admits the pattern, and a search ranks a pending file by its chunks

A draft, written on 2026-12-24 and revised the same day after [its review](reviews/2026-12-24-spec-review.md), whose twenty findings, fifteen at first and five on its re-read, are each answered in the decisions below. The row, the signature, the write, `grep`'s reader and the reclaim are built, in `19cb4763` and `058df312`; and the words in `6c172aec` and `e2f4fc34`. Its [code review](reviews/2026-12-24-code-review.md) found that a write must run no grammar, which `c83d78ac` built and which changes decisions 3, 12a, 13 and 19 and the table of decision 1. The section "As built" names that change and every other place the build departed from the text, and it is the standing account where it and a decision differ. It was checked against `dev` at `58652417`. It serves no roadmap story; it is the first landing of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md), whose studies 03, 04, 08, 09 and 10 measured what it decides. Study 10 built the signature half through the tree in a worktree and left [a patch](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/10-slice/slice.patch), which is a map and not a source: it was cut at `ca00b3a6`, its tests were written after its code, and section 8 of the study names two faults left in it.

## The outcome wanted

A file written a moment ago is found by `grep` and ranked by `search` as it is today, with two differences a caller can see only as cost and rank.

- A `grep` for a pattern that a pending file cannot hold does not read that file's body. A rare word over 10,000 pending files reads the bodies that may hold it, and no others.
- A `search` ranks a pending file by its best chunk, on the scale the index ranks chunks on. Today it ranks the whole file as one document, so a long file falls far below its place.

Both are seen in counted tests: bodies fetched by a `grep`, and the order of a `search`.

## Builds on

- The scan tier of `grep` and the overlay of `search`, built on `dev`: `src/vfs/storage/backends/database/grep.py`, `scope.py` (`entries_for_scan`), `search.py:430` and `search.py:721` to `775`.
- The write path's one place that stores a body, and the other sites that change a file's text, as study 10 lists them at `ca00b3a6`: `writes.py` `_replace_bodies`, `render.py` `land_renderings`, `topology.py` `_copy_bodies` and `_execute_replace_copy`, `trash.py` purge.
- The Rust engine's trigram extractor, splitter and tokenizer, fronted by `src/vfs/native.py`.
- It waits for nothing. The home and the stamp of the research's section 6.1 are not needed by it: study 10, section 11.

## Terms

- **Pending file**: a live file that no index segment holds, `NOT encoded` on its entry row. `grep`'s scan tier and `search`'s overlay serve it by reading its body.
- **Trigram**: three consecutive bytes of a body's folded text. Its **key** is the three bytes as one 24-bit number (`src/vfs/models/code_grams.py`, `pack_gram`).
- **Signature**: a Bloom filter over a file's distinct trigrams. It can say that a pattern cannot be in the file, and is never wrong when it says so.
- **Words**: for one file, each distinct term of its text with the count of its occurrences in each chunk, and each chunk's token count.
- **Fresh row**: the one row of `vfs_fresh` a pending file has, holding its signature and, where they were made, its words.
- **Valid**: a fresh row is valid for an entry when its `body_hash` equals the entry's `content_hash`, its `render_generation` equals the entry's with two absent generations counted equal, its `bits` is not empty, and its `sig_tag` is the running one. An entry with no hash has no valid row. The row's words are valid when the row is, its `words_tag` is the running one, and its `words_ext` equals the entry's `ext`, two absent ones counted equal; words that are not valid are treated as absent, and the signature stands.
- **Pass**: a `refresh` or a `rebuild`.

## What the code does today

- `grep` fetches and matches the body of every pending file in scope, up to the scan budget. At 2,500 pending files one call reads about 24 MB to answer a rare word (study 10, section 7).
- `search` fetches the bodies of the pending files its gates admit, counts the query's terms in each whole body through the engine (`overlay_postings`), and scores each file as one document: `search.py:754` to `775`. The hit is one whole-document chunk with id -1.
- A file scored whole is marked down for its length. A 27 KB file ranked 347th for a phrase it holds and 2nd after a refresh (study 02). Against a rebuild's first ten, whole-file scoring kept 0.86 to 0.88 at a quarter of the corpus pending and chunk scoring kept 0.99 (study 04).
- A file the index gate refuses, over 2 MiB or over 20,000 distinct trigrams, is pending for good and is read by every unscoped call (`indexing.py`, `MAX_INDEXABLE_BYTES`, `MAX_DISTINCT_GRAMS`).

## The problem

Every reader pays for every pending file. The multiplier is per verb call, about 150,000 a day, and the cost is in proportion to the pending files and not to the answer. A late refresh makes each `grep` read tens of megabytes. And the rank a `search` gives a file changes when a pass indexes it, because the two sides score different documents.

## Decisions

### The row

1. One new table, `vfs_fresh`, with one row a pending file. Columns, in this order: `entry_id` (the primary key, of the type `vfs_content` keys by), `body_hash`, `render_generation`, `sig_tag`, `bits`, `words_tag`, `words_ext`, `chunk_lengths`, `words`. The last four are nullable together. Reason: one row to write, replace and reclaim; study 08 measured it against a row a term and a row a chunk.
2. The identity of the text is the entry's `content_hash` with its `render_generation`. Reason: both stand on the entry row and are set by the statement that changes the text, so no new column is needed; study 10, section 4. An entry with no hash matches no row. A text file has no generation on either side, so the comparison is null-safe: `IS NOT DISTINCT FROM`, or its spelling on the engine.
3. A signature is a function of the text alone. The words are a function of the text and the file's extension, since the splitter picks its grammar by extension: one text split into 72 chunks as `.py`, 63 as `.md` and 75 as `.txt`. So the row holds `words_ext`, the entry's `ext` when the words were made, and a move that changes the extension leaves a valid signature and absent words. A row made for a text is right for that text whenever the entry holds it again. A missing row or absent words cost a body read and nothing else.
4. On Postgres `bits` is `STORAGE MAIN`, set by an `after_create` step as `vfs_blobs` sets its own (`rows.py`, `_attach_blob_storage_ddl`). Reason: under the default 17% of signatures leave the row and one nomination over 10,000 files touches 29,295 pages in place of 2,720; `PLAIN` makes a write with a very large signature fail (study 09).
5. The schema number rises by one, and no migration is written. Reason: a mount of another number is refused at first touch (`rows.py:155`), and the project is not released.
6. The generic dialect floor writes no row and reads none. Reason: it has no bit test, and rows nothing reads are waste. The switch is one `DialectProfile` field that names how a bit of a blob is tested; it is absent on the floor.

### The signature

7. The format is study 09's, section 3, which is exact and holds three worked examples. A Bloom filter over the distinct trigram keys of the body's folded bytes. Bits: 6 times the distinct trigrams, rounded up to a multiple of 64, at least 512 and at most 131,072. For a key: `x = key × 0x9E3779B97F4A7C15 mod 2^64`; `h_i = ((x >> 32) + i × ((x mod 2^32) | 1)) mod 2^32` for i in 0, 1, 2; the position is `(h_i × byte length) >> 29`; the lowest bit of a byte is first. The size is the value's length; no size column exists.
8. `sig_tag` is a 60-bit digest of the format's name, its three parameters and the trigram options digest `grep` already checks. Reason: a row made under another format or another fold table must read as absent.
9. The bits are made by one new kernel in `crates/vfs-core` over the existing extractor, with a batch form. It signs the bytes as they stand: a stored body may not be valid UTF-8 (study 10, section 8). A readable reference lives in `tests/support/oracles/` and a parity test pins the kernel to it. The native protocol version rises.
10. A body with fewer than three folded bytes gets no row. Reason: it holds no trigram, and reading it costs less than a row. This departs from the format in one place and only in the store: the kernel gives 64 zero bytes for such a body, as the format says, and the write stores nothing.
11. A file the index gate refuses gets a row like any other. Reason: it is pending for good, so its row spares every later `grep`. This settles [the refused-file spec](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md) for `grep`.

### The words

12. Words are made when the call holds at most 100 files with text, no body of the call is over 256 KiB, and the call's bodies together are at most 1 MiB; the three limits are named constants beside the format. Past any of the three no file of the call gets words: the four words columns are NULL and `search` reads the body as today. Reason: the splitter costs 0.23 to 0.33 ms a kilobyte (study 11), a pass splits the file again, and a write returns within half a second. The total is needed because the first two bound one factor each: 100 files of 256 KiB took 2.4 s to split. A large batch belongs to a segment of its own, which is other work.
12a. The call is one verb call: a write or a batch counts its files, and a copy counts the files of the one operation. A landed rendering gets a signature and no words, since the pass that lands it indexes it at once. A body that is not valid UTF-8 gets a signature and no words, since the splitter takes text. A refused file within the limits has words and is ranked by its chunks for good; one over 256 KiB has none.
13. The chunks are those the chunk pass would make: the same splitter with the same options. The terms are those the lexical index would hold: the same tokenizer. Reason: a pending file is then scored on the documents it will be scored on after a pass.
14. `chunk_lengths` is a varint count followed by one varint token count a chunk, in chunk order. `words` is, for each distinct term in bytewise order, a varint byte length, the term's UTF-8 bytes, a varint pair count, and the pairs as (varint gap of chunk position, varint count). Reason: plain bytes read whole and scanned in the engine beat a search on the server and beat JSON (study 08, section 6).
15. `words_tag` is a 60-bit digest of the words format's name, the tokenizer's identity and `chunk_generation()`. A row whose `words_tag` is not the running one has a valid signature and absent words.
16. Two new kernels. One makes `chunk_lengths` and `words` from a file's chunk texts. The other takes rows of (first document id, `chunk_lengths`, `words`), the query's terms and a time budget, and returns `OverlayPostings` as `overlay_postings` does: a chunk at position `p` of a row is document `first id + p`; `reached` and `total_dl` count chunks; a file is counted whole or not at all; `completed` says whether every row was. Each kernel has a reference in `tests/support/oracles/` and a parity test.

### The write

17. Every site that stores or changes a file's text writes the fresh row in the same transaction, by one upsert on `entry_id` a chunk of rows: write, batch write, edit, append, a landed rendering, both copy paths. A purge deletes the row. A move, a delete and a restore do nothing: the key and the text stand. A site that leaves an entry with no text deletes its fresh row in the same transaction: a body replaced by a binary awaiting its rendering, a landing that stores no text, a copy of such a file, and `accept_body` of a binary. Reason: study 10, section 5; and a text overwritten by the same bytes as a binary keeps its hash and its absent generation, so its old row would stay valid with no text behind it.
18. A site left out is safe: the entry's hash or generation no longer equals the row's, and the body is read. `accept_body` is covered where its text is in hand, and is otherwise left to that rule.
19. Signatures and words are derived off the event loop. Where the text is known before the transaction opens, a plain write and a batch, they are derived before it opens. An edit, an append and a copy learn their text inside the transaction and derive there, bounded by decision 12's bytes for the words; deriving an edit before its transaction is later work. Reason: on SQLite the transaction is the one write lock; 10,000 signatures take about 0.45 s (study 10).
20. The upsert is one statement at every site: a single-row insert with `ON CONFLICT (entry_id) DO UPDATE`, built by `upsert_constructor` (`dialects.py`), compiled once, and run by the driver's executemany over the rows in `entry_id` order. The rows of one execution are bounded by a declared row count and a declared byte budget for their blobs, as posting rows are (`indexing.py`, `_POSTING_BATCH_BYTES`). Reason: the tree's bulk insert is a `COPY` on Postgres, which cannot carry a conflict clause; a delete before an insert is a second statement on every overwrite; and a multi-row `VALUES` is compiled anew each time, 12 statements and about 0.7 s for 10,000 rows against 46 ms for the executemany on SQLite. The statement is one size whatever the batch.
21. A write whose text is unchanged writes nothing, as today.

### The readers

22. `grep`'s scan statement left-joins `vfs_fresh` on `entry_id` and keeps a pending row when it has no valid signature or its signature admits the plan. The test runs in the statement on both engines: `get_bit` on Postgres, and on SQLite a function registered where a connection is dressed (`core.py`). Reason: the `LIMIT` then counts bodies to read and not files pending, and one path serves both engines; study 10, section 6. On Postgres the test is `get_bit` terms; on SQLite the function takes the bits and the finished hashes packed in one value. What the join and the test bind is counted in the statement's bind spend.
22a. A filtered scan reads the pending rows in pages, in path order. An inner select takes the next `SCAN_TIER_BUDGET` pending rows in scope and in rights past the last path seen, and the outer applies the join and the test. Pages follow until the limit is filled or no pending row is left. The deadline is read between pages, and a scan the wall stops records the wall's truncation. Each statement also returns the page's edge, its last path and the number of rows the inner select held, whether or not any row is admitted; the next page starts past the edge, and the scan ends when a page held fewer rows than its size. A scan that runs as several statements, one for each group of arms or rights, pages each on its own. At or below `SCAN_TIER_BUDGET` pending rows it is one statement, as today; a scan with no filter is today's statement. Reason: rows a signature rejects do not count toward the `LIMIT`, so one statement would otherwise test every pending signature with no bound and no wall: 300,000 rows took 1.4 s in a probe, and a mount seeded with millions of files before its first rebuild would hold a connection for most of a minute.
23. A signature admits a plan when, for at least one of the plan's AND-groups, every tested trigram has its three bits set. At most 16 trigrams a group are tested, those at `floor(i × n / 16)` of the group's `n` sorted keys, every first hash before any second, with no document-frequency lookup. Reason: this is the format's section 3.4 and what every engine run of study 09 used; the study measured the lookup as unneeded. The widest plan is 64 groups, 3,072 bit tests. The compiled test the study prefers on Postgres past 512 terms is not built.
24. The bit tests enter the statement as one text fragment of integers the engine computed, never a caller's text, and the fragment is a clause element that declares itself uncacheable, so the statement that carries it is compiled each call and never stored. Reason: as expressions 64 words cost 272 ms to compile on a first call (study 10); each new pattern would otherwise push a useful statement out of the cache.
25. A `grep` that reads everything, an inverted match or a pattern with no trigram, takes no filter. The second scan of files under `/tmp` is left as it is.
26. `search`'s overlay asks for the fresh rows of the pending files its gates admit, by membership chunks under the content byte budget. A file with valid words is counted from them and its body is not fetched. Any other file is counted from its body as today. Reason: the overlay already holds each admitted entry's row, so validity is judged without another statement once `content_hash` and `render_generation` are among the columns it fetches.
27. Each chunk of a file with words is one document: its length is the chunk's, and the count of documents reached and their summed length count chunks. The file's score is its best chunk's, as an indexed file's is. A term the epoch never saw takes its rarity from what the overlay counted, as today.
27a. The overlay numbers its documents itself, from 0 upward across the whole call: a file with words takes one id a chunk, any other file one id, and an array holds the entry of each id. The entries' surrogate ids are no longer read. The scorer is asked for every document and not for the scan budget's count, and each entry keeps its best. Reason: a chunk numbered from 0 could equal another file's surrogate id, and the scorer adds by id; and 25,000 files of ten chunks are 250,000 documents, which a depth of 25,000 would cut with no record.
28. The answer's shape does not change. A pending file still answers as one whole-document region with id -1 and a preview cut from its live body, read for the answering entries alone as today.
29. The scan budget and its named truncation stay as they are, in both verbs.

### The reclaim

30. A refresh deletes, inside its publish and after the flags are flipped, the fresh rows of its kept and posted entries whose entry is now encoded, by `entry_id`, in chunks. A rebuild deletes none by id: its walk removes them. Reason: study 10's slice walked every standing row on each refresh, which grows with the corpus; a rebuild's encoded entries are the whole corpus, 10,000,000 keys inside a publish that holds SQLite's writer; and the flip is guarded by version, so a file rewritten during the pass stays pending and must keep the row its new write made.
31. Every rebuild walks `vfs_fresh` once, after its publish where it has one, by primary key in slices, each a transaction of its own, and deletes every row whose entry is gone, trashed, encoded, or no longer holds the row's text. A valid row of a live pending entry stands. Reason: a refused file's row must outlive passes, and orphans must not; the walk is per corpus, once a day, bounded in memory and interruptible.
32. No reclaim takes a table lock, and no reader waits on one.

### What changes for a caller

33. A pending body altered in the table without the store's knowledge is judged by the signature of the text its entry names, as an indexed body is judged by its postings. A `grep` for text only the altered body holds does not find it until the entry is written again. Reason: keeping today's behaviour means reading every pending body, which is the cost removed. The integrity contract's test that `grep` hashes no body keeps that claim and its count; its hit is taken from text both bodies hold.
34. Pinned statement counts rise by one for a write that stores text, and by one for a write that replaces a stored text with a binary, for the delete of its row; a created binary adds none. In `tests/storage/database/test_search.py` the overlay's counts change: the surrogate read goes and one read of fresh rows a batch comes; the tests of the body path keep their claims by deleting the fresh rows first. Each pin is changed with the reason beside it.

## As built

Where the build departed from the decisions, with its reason. The decisions above are left as they were written.

- Decision 8: `sig_tag` digests the fold table's own digest and not the trigram options digest. The options digest holds limits that move no bit, and the models layer may not import it.
- Decision 6: the profile field is a boolean, `bit_test`.
- Decision 22a: a page holds one row more than the budget, so a scope of exactly the budget is one statement.
- Decision 17: any overwrite that leaves no signature costs one delete: a binary over a binary, or a text under three folded bytes.
- Decision 30: a refresh also deletes the rows of the `/tmp` files it marks encoded.
- Decision 31: the walk takes its slice with `SKIP LOCKED` where the engine has it and proves each row again in its delete.
- Decision 24: ten patterns add nothing to SQLAlchemy's compiled cache. asyncpg's own prepared-statement cache, which is bounded and evicts the oldest, still takes one entry a pattern.
- Decision 19, site by site: a write, a batch, a write of tools, `accept_body` and a rendering derive before the transaction; an edit, an append and both copies derive inside it. All run off the event loop.
- The fixed corpus of 200 files: a word admits no false candidate, and a pattern of one trigram admits 36. Over 300 one-trigram patterns the mean is 13.6 and the range 0 to 104.
- Decision 22a: the page statement sorts nothing but its own run, and the caller orders the rows a page admits. An SQLite that cannot see the page's order built a temporary b-tree for a second sort, which a plan test of a whole-name glob refuses; one CI leg ran such an SQLite. The statement therefore carries no limit of its own and answers at most a page of rows.
- Decision 27a: documents are numbered from 1, since the block codec refuses id 0.
- Decision 26: the two format tags are tested in the statement that reads the fresh rows; the hash, the generation and the extension are compared in Python against the entry rows the overlay already holds. No join is made.
- Decision 12a: a copy operation that spans more than one 8 MiB page of bodies gets no words, being over the call's limit already. A copy call of many operations has no limit across them.
- Decisions 3, 13 and 1, changed after the code review: a write counts its words over the chunks of the plain splitter, `split_with_line_ranges` with its defaults, for every file whatever its extension, a notebook included, and runs no grammar. Reason: a grammar on the write path let one small write end the process, a 2,200-byte `.yaml` file tripping a C assertion in the scanner, and let one file of 16 to 255 KB take 5 to 37 seconds and up to 3.5 GB inside SQLite's write transaction. The plain splitter is linear: 60 ms for 1 MiB of prose, 166 ms for the worst hostile mebibyte found, and at most 12 ms on each of those files. The words are therefore a function of the text alone again, the `words_ext` column is gone and `vfs_fresh` has eight columns, a moved file keeps its words, and `chunk.py` and `chunking.py` are as they were. The pass still runs the grammar, and that older defect has [a spec of its own](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md).
- The cost of that change in rank: a pending file with a grammar is counted over chunks the pass will not make, so its rank is close to its rank after a refresh and not equal to it. Measured on 2,000 indexed and 500 pending files, 55% Markdown and 30% Python, over 50 queries: the first ten agree with the same search after a refresh at 0.940 and the first result is the same in 96% of queries, against 0.812 and 88% from whole bodies. The grammar route had measured 0.998, on a corpus of prose.
- Decision 19, changed after a CI failure: a call whose texts are under 16 KiB in all and fewer than 256 derives where it stands, and a larger call makes one hop to the offload pool. Reason: a hop before the write asked for its session raced the tests that step the event loop beside a write, and one failed a CI leg; and a hop costs more than deriving one small file. The work done in place is about a millisecond, and about four on the worst text found; the threshold counts characters.
- `accept_body` derives inside its read session, before its writer transaction.
- The overlay's documents are scored off the event loop.
- `Derived` values are shared by the text in hand and not by the recorded hash. Shared by hash, a folder copy gave a sound file the signature of a twin whose body had been altered behind the store, and `grep` missed it.
- A text the plain splitter cuts inside a run gets no words, and `search` reads its body. The splitter cuts a run of more than 2,048 characters with no space or line end at a fixed length, and a term astride that cut is in neither chunk's words: the review's second round found minified `.json` and `.js` files whose only match was lost to `search` while pending, 0.3 to 0.6% of the terms of generated one-line files. The test is one look at each pair of neighbouring chunks: a cut with no white space on either side of it.
- An empty notebook has one plain chunk while pending and can match its raw JSON until a pass, as whole-body scoring already did.
- A words value that does not decode: the byte batch that holds it is counted from its bodies, and the search answers.
- Decision 33 holds for `search` as for `grep`: a body altered behind the store is ranked by the text its entry names, and only its preview shows the altered text.
- Measured on the built code after that change: the median search over pending files took about 45 ms from words and 90 ms from bodies on SQLite; on Postgres fetching and counting the words took 10.5 ms against 46 ms for the bodies. Words added 0.6 ms to a 4 KB write on SQLite and 0.8 ms on Postgres, and 6.0 and 6.5 ms to a 100 KB write.

## Cost

- Per file write, about 1,050,000 a day: one upsert row of about 850 bytes of signature for a median file and 1,150 for the mean (study 09), plus words of 1 to 3 KB where made. On Postgres 1.3 to 2.3 KB more log a write for the signature (study 10) and 2 to 5 KB for the words (study 08). No row is hot: the key is the file.
- Per batch: one executemany a chunk of rows, about 12 for 10,000 files under a 1 MiB budget of blobs, each the same nine-parameter statement. Study 10's 33 to 35 statements were for a delete and a bulk insert and are not this statement's. Words are not made for a batch over 100 files.
- Per verb call, `grep`: the join reads one row's bits a pending file in scope, about 1 KB, in place of its body, about 10 KB. Study 10 measured 467 to 40 ms on Postgres and 241 to 49 ms on SQLite at 10,000 pending files for a rare word, and no gain at 100.
- Per verb call, `search`: the words of the pending files in scope, in place of their bodies. Study 08 measured 13 MB against 23 MB at 2,500 files and about half the time.
- Per index visit: one delete by key a chunk of encoded entries.
- Per corpus, the rebuild's walk: one pass over `vfs_fresh`, whose rows are bounded by the pending and refused files.
- Per verb call, a filtered `grep` over more pending files than the scan budget: one page a 25,000 pending rows, stopped by the wall. At the 2,500 to 10,000 pending files a refresh leaves it is one statement.
- Per lock: none added. On SQLite the derivation of a write's and a batch's rows leaves the write lock for the time before the transaction. An edit, an append and a copy derive inside it: a signature costs about 0.045 ms a file, and words at most the plain splitting of 1 MiB, 60 ms for prose and 166 ms for the worst text found.

## Left as it is

- Chunk rows, vectors and the index flags. A pass still splits, embeds and encodes as today.
- The region a pending file answers with. It could be its best chunk; that waits for chunk rows written by the write.
- Files under `/tmp`, which a second scan reads.
- The words of a refused file over 256 KiB. `search` reads its body as today.
- A row whose tag is no longer the running one. It reads as absent until its file is written again or a rebuild removes it.

## Tests

Written before the code, at the layer named. Counts and states, never clocks. The storage tests run on SQLite and on the Postgres leg.

- `tests/test_native.py`: the signature kernel equals its oracle on generated bodies, empty, short, non-ASCII and invalid UTF-8 among them; study 09's three worked examples are asserted bit for bit; the words kernels equal their oracles; a words row read back gives the counts a direct tokenizing of each chunk gives.
- `tests/models/test_rows.py`: the table, its column order, the schema number, and on Postgres the storage of `bits` read back.
- `tests/storage/database/test_fresh.py`, new:
  - a written file has a valid row; an edit, an append, an overwrite, a landed rendering and each copy path leave a valid row for the new text; a purge leaves none; a move, a delete and a restore leave the row valid; a file written back to an earlier text has a valid row for it.
  - a body under three folded bytes has no row; a write of unchanged text issues no statement on `vfs_fresh`; a text file overwritten by the same bytes as a binary has no row; `accept_body` leaves a valid row or none, never one valid for another text.
  - the rows of a plain write and of a batch are derived before the transaction opens, shown by the order of a spied kernel call and the session's first statement.
  - a `grep` for a word no pending file holds fetches no body, counted; a `grep` for a word one of 200 pending files holds fetches that body and the exact number of others the format admits on that fixed corpus, which the test states.
  - with the row deleted, made stale by hash, made stale by generation, given another tag, or given empty bits, the same `grep` returns the same lines and fetches the body; a text file, whose generation is absent on both sides, has a valid row.
  - with the page lowered, a filtered scan over more pending files than a page issues one statement a page; the only match, standing past two pages whose every row is rejected, is found; a deadline that expires between two pages stops the scan and records the wall's truncation.
  - ten different patterns leave the engine's compiled-statement cache no larger than one pattern does; the widest plan, 64 groups, runs on both engines.
  - the scan budget counts bodies fetched: with more pending files than the budget and a rare word, no truncation is recorded.
  - an inverted match and a pattern with no trigram return what they return on `dev`.
  - a refused file is not read by a `grep` that cannot match it, and is found by one that can.
  - a batch of 20,000 files writes its fresh rows in at most twice the executions of a batch of 10,000, and no execution holds more rows than the declared count or more bytes than the byte budget; marked `slow`.
  - a `search` over pending files with words fetches no pending body before the preview read, counted, and ranks a long file that holds the phrase in one chunk above a short file that holds one of its words; the same corpus after a refresh gives the same first results.
  - a file over 256 KiB, a file in a batch of 101, a file in a call of more than 1 MiB, a body that is not valid UTF-8, a landed rendering, a row with another `words_tag`, and a pending `.txt` moved to `.py` are scored from their bodies, and are found.
  - files with words and files without meet in one call and each is scored once, with no score shared; with more matching chunks than the scan budget, every matching file is still answered; a term the epoch never saw ranks the chunk that holds it; a pending file answers as one whole-document region with id -1.
  - a refresh leaves no row for an entry it encoded and issues a number of statements that does not grow with the files no index takes; a file rewritten at the `refresh:before-publish` seam keeps the row its new write made; a rebuild leaves the row of a refused file and removes an orphan and a trashed file's row, and does so when it has nothing to publish; the reclaim issues row deletes alone and no lock statement.
  - a caller with partial rights sees through the join exactly what the scan tier shows today: a leak test with a file the caller may not read whose signature admits the pattern.
  - on the generic floor no row is written and `grep` answers as on `dev`.
- `tests/support/integrity_contract.py`: the test of decision 33, and a new one that states the rule.
- The pins of decision 34, each changed in its own test.
- A randomized equality test, marked `slow`: a few hundred patterns of the kinds study 10 used over a few thousand pending files give, with every fresh row deleted, the lines they give with the rows in place.

## Scope

In: `crates/vfs-core` (three kernels and their binding), `src/vfs/native.py`, `src/vfs/_native.pyi`, `src/vfs/models/rows.py`, a new `src/vfs/models/fresh.py` for the two formats and their tags, a new `src/vfs/storage/backends/database/fresh.py` for the upsert, the validity predicate, the bit test and the reclaim, and the sites of decisions 17, 22, 26, 30 and 31 in `writes.py`, `render.py`, `topology.py`, `trash.py`, `scope.py`, `grep.py`, `search.py`, `maintenance.py`, `indexing.py`, `core.py` and `dialects.py`. The oracles and tests above.

Out, each with where it belongs: chunk rows written by the write, the home and the stamp, vectors after a write and the `settle` verb, batch segments, the fusion rule for a file with no vector, and a refresh that seeks vectors a write left: all in the research's section 11. The three defects of its section 13, which have specs of their own.

## What the docs must say

- The module docstrings of `grep.py` and `search.py`, which describe the scan tier and the overlay, say what a fresh row is and that a body altered behind the store is judged by its entry's text.
- The docstrings of `refresh` and `rebuild` say what each reclaims.
- Whether a page for users, a Maintainers page or a glossary term is needed is answered in the review record and the pull request, with the reason. `scripts/docs.sh check` is the gate for any docstring changed, and CI runs it.

## Not checked

- The words on the real path. Studies 04 and 08 ran them on tables of their own, with chunk rows beside them.
- Whether the single-row upsert reaches the driver's executemany on asyncpg as it does on SQLite. The build checks it.
- The line numbers study 10 cites, against `dev` after `ca00b3a6`.
- A SQLite function registered on every connection, under the load of many readers.
- Postgres 15 to 18; CI's matrix runs them.

## Choices to confirm

- **Decision 33, the body altered behind the store.** Taken: the signature speaks for the text the entry names. The other side is to exempt pending files, which removes the feature's gain. It is reversible by dropping the join.
- **Decision 12, the limits of 100 files, 256 KiB a body and 1 MiB a call.** Taken as constants. Raising any is a one-line change with a measurement.
- **Decision 22, the test in the statement on SQLite.** Study 09 preferred fetching the bits and testing them in the engine; study 10 ran the registered function. Taken: the statement, for the `LIMIT`. Reversible inside `fresh.py`.
- **Decision 1, the name `vfs_fresh`.** Taken from the research. A rename is a schema number.

## One line

A write stores one small row of signature and words beside a pending file, `grep` reads the file only when the signature admits the pattern, and `search` ranks it by its best chunk.
