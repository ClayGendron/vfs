# A grep reads a pending file only when its signature admits the pattern, and a search ranks a pending file by its chunks

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It was checked against `dev` at `58652417`. It serves no roadmap story; it is the first landing of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md), whose studies 03, 04, 08, 09 and 10 measured what it decides. Study 10 built the signature half through the tree in a worktree and left [a patch](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/10-slice/slice.patch), which is a map and not a source: it was cut at `ca00b3a6`, its tests were written after its code, and section 8 of the study names two faults left in it.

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
- **Valid**: a fresh row is valid for an entry when its `body_hash` and `render_generation` equal the entry's `content_hash` and `render_generation`, and its tag is the running one. A part of a row whose tag is not the running one is treated as absent.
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

1. One new table, `vfs_fresh`, with one row a pending file. Columns, in this order: `entry_id` (the primary key, of the type `vfs_content` keys by), `body_hash`, `render_generation`, `sig_tag`, `bits`, `words_tag`, `chunk_lengths`, `words`. The last three are nullable together. Reason: one row to write, replace and reclaim; study 08 measured it against a row a term and a row a chunk.
2. The identity of the text is the entry's `content_hash` with its `render_generation`. Reason: both stand on the entry row and are set by the statement that changes the text, so no new column is needed; study 10, section 4. An entry with no hash matches no row.
3. A signature and a set of words are functions of the text alone. A row made for a text is right for that text whenever the entry holds it again. Nothing else reads the row, so a wrong or missing row can only cost a body read.
4. On Postgres `bits` is `STORAGE MAIN`, set by an `after_create` step as `vfs_blobs` sets its own (`rows.py`, `_attach_blob_storage_ddl`). Reason: under the default 17% of signatures leave the row and one nomination over 10,000 files touches 29,295 pages in place of 2,720; `PLAIN` makes a write with a very large signature fail (study 09).
5. The schema number rises by one, and no migration is written. Reason: a mount of another number is refused at first touch (`rows.py:155`), and the project is not released.
6. The generic dialect floor writes no row and reads none. Reason: it has no bit test, and rows nothing reads are waste. The switch is one `DialectProfile` field that names how a bit of a blob is tested; it is absent on the floor.

### The signature

7. The format is study 09's, section 2, which is exact and holds three worked examples. A Bloom filter over the distinct trigram keys of the body's folded bytes. Bits: 6 times the distinct trigrams, rounded up to a multiple of 64, at least 512 and at most 131,072. For a key: `x = key × 0x9E3779B97F4A7C15 mod 2^64`; `h_i = ((x >> 32) + i × ((x mod 2^32) | 1)) mod 2^32` for i in 0, 1, 2; the position is `(h_i × byte length) >> 29`; the lowest bit of a byte is first. The size is the value's length; no size column exists.
8. `sig_tag` is a 60-bit digest of the format's name, its three parameters and the trigram options digest `grep` already checks. Reason: a row made under another format or another fold table must read as absent.
9. The bits are made by one new kernel in `crates/vfs-core` over the existing extractor, with a batch form. It signs the bytes as they stand: a stored body may not be valid UTF-8 (study 10, section 8). A readable reference lives in `tests/support/oracles/` and a parity test pins the kernel to it. The native protocol version rises.
10. A body with fewer than three folded bytes gets no row. Reason: it holds no trigram, and reading it costs less than a row.
11. A file the index gate refuses gets a row like any other. Reason: it is pending for good, so its row spares every later `grep`. This settles [the refused-file spec](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md) for `grep`.

### The words

12. Words are made when the write call holds at most 100 files with text and the body is at most 256 KiB; the two limits are named constants beside the format. Otherwise the three words columns are NULL and `search` reads the body as today. Reason: the splitter costs 0.23 to 0.33 ms a kilobyte (study 11), a pass splits the file again, and a write returns within half a second. A large batch belongs to a segment of its own, which is other work.
13. The chunks are those the chunk pass would make: the same splitter with the same options. The terms are those the lexical index would hold: the same tokenizer. Reason: a pending file is then scored on the documents it will be scored on after a pass.
14. `chunk_lengths` is a varint count followed by one varint token count a chunk, in chunk order. `words` is, for each distinct term in bytewise order, a varint byte length, the term's UTF-8 bytes, a varint pair count, and the pairs as (varint gap of chunk position, varint count). Reason: plain bytes read whole and scanned in the engine beat a search on the server and beat JSON (study 08, section 6).
15. `words_tag` is a 60-bit digest of the words format's name, the tokenizer's identity and `chunk_generation()`. A row whose `words_tag` is not the running one has a valid signature and absent words.
16. Two new kernels: one makes `chunk_lengths` and `words` from a file's chunk texts; one takes rows of (`chunk_lengths`, `words`) with the query's terms and a time budget and returns, a term, the (document, count, length) triples of the chunks that hold it, in the shape `overlay_postings` returns. Each has a reference in `tests/support/oracles/` and a parity test.

### The write

17. Every site that stores or changes a file's text writes the fresh row in the same transaction, by one upsert on `entry_id` a chunk of rows: write, batch write, edit, append, a landed rendering, both copy paths. A purge deletes the row. A move, a delete and a restore do nothing: the key and the text stand. Reason: study 10, section 5.
18. A site left out is safe: the entry's hash or generation no longer equals the row's, and the body is read. `accept_body` is covered where its text is in hand, and is otherwise left to that rule.
19. Signatures and words are derived off the event loop. Where the text is known before the transaction opens, a plain write and a batch, they are derived before it opens. Reason: on SQLite the transaction is the one write lock; 10,000 signatures take about 0.45 s (study 10).
20. The upsert is chunked by the bind-parameter budget and by a declared byte budget for its blobs, as posting rows are (`indexing.py`, `_POSTING_BATCH_BYTES`). No statement grows with the batch.
21. A write whose text is unchanged writes nothing, as today.

### The readers

22. `grep`'s scan statement left-joins `vfs_fresh` on `entry_id` and keeps a pending row when it has no valid signature or its signature admits the plan. The test runs in the statement on both engines: `get_bit` on Postgres, and on SQLite a function registered where a connection is dressed (`core.py`). Reason: the `LIMIT` then counts bodies to read and not files pending, and one path serves both engines; study 10, section 6.
23. A signature admits a plan when, for at least one of the plan's AND-groups, every tested trigram has its three bits set. At most 16 trigrams a group are tested, the first 16 in key order, with no document-frequency lookup. Reason: study 09 measured the lookup as unneeded.
24. The bit tests enter the statement as one text fragment of integers the engine computed, never a caller's text, and the fragment takes no place in SQLAlchemy's statement cache. Reason: as expressions 64 words cost 272 ms to compile on a first call (study 10); each new pattern would otherwise push a useful statement out of the cache.
25. A `grep` that reads everything, an inverted match or a pattern with no trigram, takes no filter. The second scan of files under `/tmp` is left as it is.
26. `search`'s overlay asks for the fresh rows of the pending files its gates admit, by membership chunks under the content byte budget. A file with valid words is counted from them and its body is not fetched. Any other file is counted from its body as today. Reason: the overlay already holds each admitted entry's row, so validity is judged without another statement once `content_hash` and `render_generation` are among the columns it fetches.
27. Each chunk of a file with words is one document: its length is the chunk's, and the count of documents reached and their summed length count chunks. The file's score is its best chunk's. A term the epoch never saw takes its rarity from what the overlay counted, as today.
28. The answer's shape does not change. A pending file still answers as one whole-document region with id -1 and a preview cut from its live body, read for the answering entries alone as today.
29. The scan budget and its named truncation stay as they are, in both verbs.

### The reclaim

30. A pass deletes the fresh rows of the entries it encoded, by `entry_id`, in the step that marks them, in chunks. Reason: study 10's slice walked every standing row on each refresh, which grows with the corpus; four existing tests caught it.
31. A rebuild also walks `vfs_fresh` once by primary key in slices, each a transaction of its own, and deletes every row whose entry is gone, trashed, encoded, or no longer holds the row's text. A valid row of a live pending entry stands. Reason: a refused file's row must outlive passes, and orphans must not; the walk is per corpus, once a day, bounded in memory and interruptible.
32. No reclaim takes a table lock, and no reader waits on one.

### What changes for a caller

33. A pending body altered in the table without the store's knowledge is judged by the signature of the text its entry names, as an indexed body is judged by its postings. A `grep` for text only the altered body holds does not find it until the entry is written again. Reason: keeping today's behaviour means reading every pending body, which is the cost removed. The integrity contract's test that `grep` hashes no body keeps that claim and its count; its hit is taken from text both bodies hold.
34. Pinned statement counts rise by one for a write that stores text. Each pin is changed with the reason beside it.

## Cost

- Per file write, about 1,050,000 a day: one upsert row of about 850 bytes of signature for a median file and 1,150 for the mean (study 09), plus words of 1 to 3 KB where made. On Postgres 1.3 to 2.3 KB more log a write for the signature (study 10) and 2 to 5 KB for the words (study 08). No row is hot: the key is the file.
- Per batch: one upsert a chunk of rows. Study 10 measured 33 to 35 statements for 10,000 creates, with the widest statement at 11,321 parameters against a cap of 32,767. Words are not made for a batch over 100 files.
- Per verb call, `grep`: the join reads one row's bits a pending file in scope, about 1 KB, in place of its body, about 10 KB. Study 10 measured 467 to 40 ms on Postgres and 241 to 49 ms on SQLite at 10,000 pending files for a rare word, and no gain at 100.
- Per verb call, `search`: the words of the pending files in scope, in place of their bodies. Study 08 measured 13 MB against 23 MB at 2,500 files and about half the time.
- Per index visit: one delete by key a chunk of encoded entries.
- Per corpus, the rebuild's walk: one pass over `vfs_fresh`, whose rows are bounded by the pending and refused files.
- Per lock: none added. On SQLite the derivation of a batch's signatures leaves the write lock for the time before the transaction.

## Left as it is

- Chunk rows, vectors and the index flags. A pass still splits, embeds and encodes as today.
- The region a pending file answers with. It could be its best chunk; that waits for chunk rows written by the write.
- Files under `/tmp`, which a second scan reads.
- A refused file's words. `search` reads its body as today.
- A row whose tag is no longer the running one. It reads as absent until its file is written again or a rebuild removes it.

## Tests

Written before the code, at the layer named. Counts and states, never clocks. The storage tests run on SQLite and on the Postgres leg.

- `tests/test_native.py`: the signature kernel equals its oracle on generated bodies, empty, short, non-ASCII and invalid UTF-8 among them; study 09's three worked examples are asserted bit for bit; the words kernels equal their oracles; a words row read back gives the counts a direct tokenizing of each chunk gives.
- `tests/models/test_rows.py`: the table, its column order, the schema number, and on Postgres the storage of `bits` read back.
- `tests/storage/database/test_fresh.py`, new:
  - a written file has a valid row; an edit, an append, an overwrite, a landed rendering and each copy path leave a valid row for the new text; a purge leaves none; a move, a delete and a restore leave the row valid.
  - a `grep` for a word no pending file holds fetches no body, counted; a `grep` for a word one of 200 pending files holds fetches that body and at most a stated few others.
  - with the row deleted, made stale by hash, made stale by generation, or given another tag, the same `grep` returns the same lines and fetches the body.
  - the scan budget counts bodies fetched: with more pending files than the budget and a rare word, no truncation is recorded.
  - an inverted match and a pattern with no trigram return what they return on `dev`.
  - a refused file is not read by a `grep` that cannot match it, and is found by one that can.
  - a batch of 10,000 files writes its rows in a number of statements that does not grow with a second 10,000, each inside the bind cap; marked `slow`.
  - a `search` over pending files with words fetches no pending body before the preview read, counted, and ranks a long file that holds the phrase in one chunk above a short file that holds one of its words; the same corpus after a refresh gives the same first results.
  - a file over 256 KiB, a file in a batch of 101, and a row with another `words_tag` are scored from their bodies, and are found.
  - a refresh leaves no row for an entry it encoded and issues a number of statements that does not grow with the files no index takes; a rebuild leaves the row of a refused file and removes an orphan and a trashed file's row.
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
- Whether the splitter and tokenizer the chunk pass uses can be called for one file from the write path without the pass's other work.
- The line numbers study 10 cites, against `dev` after `ca00b3a6`.
- A SQLite function registered on every connection, under the load of many readers.
- Postgres 15 to 18; CI's matrix runs them.

## Choices to confirm

- **Decision 33, the body altered behind the store.** Taken: the signature speaks for the text the entry names. The other side is to exempt pending files, which removes the feature's gain. It is reversible by dropping the join.
- **Decision 12, the limits of 100 files and 256 KiB.** Taken as constants. Raising either is a one-line change with a measurement.
- **Decision 22, the test in the statement on SQLite.** Study 09 preferred fetching the bits and testing them in the engine; study 10 ran the registered function. Taken: the statement, for the `LIMIT`. Reversible inside `fresh.py`.
- **Decision 1, the name `vfs_fresh`.** Taken from the research. A rename is a schema number.

## One line

A write stores one small row of signature and words beside a pending file, `grep` reads the file only when the signature admits the pattern, and `search` ranks it by its best chunk.
