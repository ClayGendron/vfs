# A word search reads short lists in path order and ranks them in the Rust engine

A draft, written on 2026-12-31 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. Each step of decision 25 is one pull request. It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md) and the assertion of its story E5, that a hidden row never shows in a caller's search. Its source is [the research on ranking by words](../2026-12-30-the-word-ranking-is-computed-by-the-database/memo.md), whose [comparison of designs](../2026-12-30-the-word-ranking-is-computed-by-the-database/which-design-to-run-at-enterprise-scale.md) ranks the design called `kernel` first. A claim is marked EXECUTED (run), READ (read in the code or a document) or INFERRED (reasoned).

## The outcome wanted

- **A search over 100,000,000 chunks answers in a fraction of a second** for a caller who reads everything, one folder, ten thousand folders, or everything but ten thousand private folders.
- **A longer query takes hardly longer.** Past a few words the time stays nearly level.
- **It ranks close to an exact ranking.** On labelled searches over real text its first tens score within 0.01 of nDCG of an exact ranking by every word. In a small store they are that ranking. In a large one a few rows may differ. Answers are the same on SQLite and Postgres.
- **Every number a caller sees counts only what that caller may read at that moment.** A file moved, rewritten, deleted or hidden a second ago is not counted from its old place.
- **A search holds a bounded amount of memory in vfs, whatever it is asked:** some tens of megabytes, and 128 at most. The word half of a rebuild holds one piece at a time, where today it holds the whole index.
- **Nothing is installed in the database.** Plain tables and plain statements are enough, so a managed Postgres serves it.

How it is seen: the counted tests below pin statements, bytes and rows, and one trial at full size on real text comes before the switch (decision 25).

## Builds on

- The research above, with its prototype and harness. It built no code of vfs.
- [The probes of this spec](probes/README.md), which run that prototype over SQLite, over plain statements, for callers of nearly everything, and over a base in pieces.
- [The pressure test](reviews/2026-12-31-pressure-test-of-the-design.md) of the prototype. It found wrong rankings, no bound on a long query and a process that one damaged byte can end. Each finding names the decision here that answers it.
- Built on `dev`: the live set of a base and its deltas, the lease, the compare-and-set publish (`indexing.py:694`, `:729`), the fresh rows of pending files (`fresh.py`), one snapshot for each read (`op_isolation`, `dialects.py:551`), the offload pool (`offload.py:232`), and the rule of who may read a row (`Rights`, `storage/grants.py:429`).
- [Part 4](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md) of the plan for `search`, `grep` and `glob`, specified and not built. This spec keeps its rulings and replaces its mechanism; "What this does to part 4" says which decision goes where.
- [Part 6](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md), specified and not built. It hands over a scope as keys, spans and joins (`ScopeBounds`). Decision 14 reads it. Where part 6 has not landed, the scope is today's list of entry ids and the same decision serves it.
- [The evaluation of pull request 140](https://github.com/ClayGendron/vfs/blob/claude/evaluate-path-ordered-search/agents/2026-12-25-path-ordered-search-returns-as-a-smaller-change-cut-from-dev/reviews/2026-12-25-evaluation-of-pull-request-140.md), on an open branch. It recommends numbers in path order, one shared record of dead numbers, and counts over what the caller may read. This spec is that form.

## Terms

- **Posting**: the record that one chunk holds one word, and how often.
- **Chunk number**: a chunk's place in the index, counted in the order of paths. Beneath a folder the numbers are one unbroken run.
- **Place**: the first and last chunk number of a file or a folder, with the count of words before and within it.
- **Base**: what the last full rebuild wrote. **Delta**: what one partial pass wrote after it. The base and its deltas are the **live set**.
- **Piece**: a part of the base, in path order, small enough to be sorted in memory.
- **Store**: one table of rows of 8,000 bytes. Every list of the index stands somewhere in it, named by its place in the run of bytes.
- **Slice**: a stretch of bytes inside one row of the store. The engine asks for slices and not for rows.
- **Tier**: the postings of one common word whose weight lies between two values. Reading the best tiers first is what lets a search skip the rest.
- **Dead number**: a chunk number whose text is no longer held under it, recorded once for every caller.
- **Displaced file**: a file whose text, path or life changed since the last pass, so its numbers in the index no longer speak for it.
- **Everyone level**: what a file's folder rules give to every caller. A **posture** is one such rule on one folder.

## What the code does today

- **The index holds numbers in the order chunks were first written.** `vfs_lex_docs` has a row for each chunk, and `vfs_lex_postings` a row for each block of 128 postings (READ, `models/rows.py:939-985`). A folder's chunks are scattered over all of it.
- **A caller who reads part of a store pays for all of it.** `visible_lexicon` counts every chunk the caller may read, reads every block of every word, and resolves the rights of every chunk those blocks name (READ, `lexical.py:400`, `:564`, `:630`). At the reference deployment that is up to 100,000,000 rows a search (INFERRED).
- **A common word is read whole.** Three words in one chunk of ten each are 234,000 blocks, 135 MB, and about 1 GB of memory in the host (INFERRED, part 4, "Cost").
- **A rebuild holds the whole index in memory.** `LexicalAccumulator` keeps every posting until the scan ends (READ, `crates/vfs-core/src/lexical.rs:715`; the docstring of `build_epoch` says so). At 100,000,000 real chunks of about 98 postings the index is about 65 GB (INFERRED, the memo).
- **Who may read a file is decided three ways** (READ, `ranges.py:146`, `grants.py:429`). The everyone level is stamped on the file's row. The caller's own grants are ranges of paths. And a caller reads each file it owns, wherever it lies. The research prototype knew only ranges of paths.
- **A move rewrites paths and marks nothing for the index.** `_apply_rewrites` "bumps no versions", so that a moved folder does not flood the overlay (READ, `topology.py:893`). Under numbers in path order a moved file would go on being counted where it was.
- **A partial pass never sees a deletion.** `publish_delta` removes the old rows of the files it posts and of no others (READ, `indexing.py:729`).
- **A query has no limit on its words.** Each word multiplies the work (READ, `search.py:398`).

## The problem

Search is the one read verb whose cost follows the size of the store and not the size of the answer. At the reference deployment that means 15,000 searches a day, each walking up to a hundred million rows, for the ordinary caller: a person who may read most of the company's files and not all of them. The memory of one search has no bound, and neither has that of a rebuild.

The prototype answers such a search in tens to hundreds of milliseconds at full size. It lacks what vfs needs before it can be trusted: the two other ways a file is readable, files that moved or changed since the last pass, SQLite, a rebuild that starts from text, and limits.

## The shape

```text
the caller's rights ──► runs of chunk numbers ─┐
files changed since the last pass ─► cut out ──┤
                                               ▼
query words ──► Rust engine: which bytes can matter? ──► one statement: these slices
                     ▲                                          │
                     └──────────── bytes ◄──────────────────────┘   2 to 10 rounds
                     │
                     ▼
        the best chunks, exact scores, the caller's own counts
```

The database finds rows by key and cuts bytes. All arithmetic is in the Rust engine, in the process of vfs. Neither side ever holds a whole list.

## Decisions

### What is stored

### 1. Chunks are numbered in the order of their files' paths

A rebuild reads the live, indexable files in bytewise order of path, and each file's chunks by `chunk_index`. It gives the first the number 1 and leaves no number out. A delta does the same for the files it posts, from the next multiple of 16,000 past the greatest number of the live set, plus one. A chunk of no words has a number too.

Reason: a folder, a grant or a private area is then one run of numbers, found by two seeks. The order is that of `BytewiseString`, which both engines keep.

Numbers are 32 bits wide, 1 to 4,294,967,295. That is 43 times the reference deployment, and a rebuild starts again from 1. A pass that would pass the end stops with `ErrorKind.unavailable`, not retryable, and says "run rebuild"; a rebuild that would pass it says that the index holds at most that many chunks. The known direction is a wider number in a new format. It is not built, because it adds 4 bytes to every number a search holds.

### 2. Six tables replace four

`vfs_lex_docs`, `vfs_lex_postings`, `vfs_lex_df` and `vfs_lex_stats` go. In `models/rows.py`:

| Table | Columns | Keys |
|---|---|---|
| `vfs_lex_store` | `page` BigInteger, `epoch` Integer, `data` bytes of at most 8,000 | primary key `page`; index on `epoch` |
| `vfs_lex_words` | `term`, `epoch`, `piece` Integer, `df` Integer, `head` bytes, `tiers` bytes or null | primary key `(term, epoch, piece)` |
| `vfs_lex_files` | `epoch`, `first_chunk` BigInteger, `last_chunk` BigInteger, `entry_id`, `path`, `words_before` BigInteger, `words` BigInteger | primary key `(epoch, first_chunk)`; unique `(epoch, path)`; index `(entry_id, epoch)` |
| `vfs_lex_owners` | `owner_id`, `epoch`, `runs` bytes | primary key `(owner_id, epoch)` |
| `vfs_lex_epochs` | `epoch`, `format` Integer, `info` bytes | primary key `epoch` |
| `vfs_lex_displaced` | `entry_id`, `mark` ULID | primary key `entry_id` |

- The first five are rows of one epoch and join `VFSTables.epoch_scoped()`, so the reclaim of today removes them. The last is not.
- `page` counts up for ever, so a rebuild's rows never collide with those a search is reading. A rebuild writes about 8,000,000 rows, so 32 bits would be spent in nine months; it is 64 bits, and so is every place in the store. On Postgres `data` has storage `PLAIN`, and `head` and `tiers` have `EXTERNAL`: a slice is then cut without unpacking a value. On SQLite `vfs_lex_store` keeps its row id, which `page` is, and the others are `WITHOUT ROWID` but for `vfs_lex_words`, whose rows are long.
- `vfs_lex_files` has a row for each file where `vfs_lex_docs` had one for each chunk, a tenth as many.
- `vfs_lex_owners.runs` holds an owner's files as runs of chunk numbers, two neighbouring files of one owner being one run. An account that loaded the whole store is a few runs and not ten million rows. Today's plan for such a store read one row a file (EXECUTED, the evaluation of pull request 140).

The research prototype also kept a table of folders. It is left out: a folder is two seeks in `vfs_lex_files`, and one table less is written.

### 3. A word's list is stored twice, once by number and once by weight

This is the prototype's form, READ in [its notes](../2026-12-30-the-word-ranking-is-computed-by-the-database/probes/14-whose-statistics-and-rival-designs/designs/kernel/notes.md):

- *By number*, in blocks of 64, for a caller who reads a small part and for looking up one chunk.
- *By weight*, in tiers, the heaviest first, for the budget of decision 20. A tier holds chunk numbers alone, in stripes of 131,072, and one tier follows the other, so the top of a word is one run of bytes. The first tier is the best 1,024 postings, each next one is as large as all before it, up to a hundredth of the word. From there they end at 2, 4, 7, 11, 16, 22, 30, 40, 55, 75 and 100 hundredths. A word of fewer than 256 postings in a piece has none, since the few it has are read whole. With the prototype's 4,096 and a base in 128 pieces nearly every rare word fell under it in each piece, and up to a tenth of the true first ten were missed with 20,000,000 postings. With 256 one of 2,200 was, with the same budget, and the lists grew by 0.3% (EXECUTED at 100,000,000 chunks).
- *The best 1/64 or so of a long word*, whole, for a search of one word.
- A word of 128 postings or fewer in a piece stands whole in its row of `vfs_lex_words`.
- The length of each chunk in 16 bits, and the dead numbers as decision 6 says.

In a list by number each posting names the length of its chunk as one of eight classes. **The classes are equal steps in what one occurrence of a word is worth,** from the shortest chunk to the longest, but for a thousandth at each end. The prototype cut them into equal shares of all words, so that every chunk shorter than most fell in one class. The best chunks of a rare word are short ones, and it valued them all alike. EXECUTED at 100,000,000 chunks: with the prototype's classes a search for "is chargeback owner" missed two of the true first ten whatever its budget, and with equal steps it missed none.

The prototype held the tiers a second way as well, stripe after stripe, for an exact ranking of several common words. With decision 20 nothing reads that copy, and it is not built.

Reason: blocks in order of number cannot be skipped for several common words, because a block of 128 always holds a posting near the best. Tiers can (EXECUTED, the notes, first line). The two copies together take about two thirds of the space of the ranges design on real files, 110 MB against 161 (EXECUTED). The code is written afresh for vfs, with names and comments of the house. The prototype's source is a reference and is not copied in.

### 4. The base is built in pieces, so a rebuild holds one piece

The builder takes chunk texts in path order. When it holds `LEXICAL_PIECE_BYTES`, 512 MiB, of postings, it closes the piece at the next multiple of 16,000 chunks, sorts it, writes its rows out and starts the next. A piece is a segment of its own for the engine: it has its rows in `vfs_lex_words` and its own tiers. All pieces of a base have one epoch and one run of numbers, so a folder that crosses two pieces is still one run.

Reason: today's memory is the whole index, 65 GB at the reference deployment. The research measured 345 to 363 MB for a rebuild. That was the second half alone, which began from lists already sorted in a table, so it does not answer for a rebuild from text. The gram half of a rebuild, and the list of files covered, stay in memory as today (READ, `indexing.py:504`); they are another piece of work. The other cure is to write sorted runs to a disk and merge them. It gives one piece, and it needs 65 GB of scratch disk beside vfs and a second pass over all of it. A piece needs neither, and it can be interrupted between two pieces.

What pieces cost a search, EXECUTED at 100,000,000 chunks of the made corpus, one piece against 128:

| Search, k = 1,000 | One piece | 128 pieces |
|---|---|---|
| one common word, whole store | 1 ms, 0.05 MB | 44 ms, 5.1 MB |
| three common words, whole store | 85 ms, 19.1 MB | 107 ms, 19.7 MB |
| three common words, 10,000 folders | 101 ms, 5.0 MB | 104 ms, 5.1 MB |

The answers were the same: 264 of 264 searches with the words both held. Beside that, the way of decision 20 was run over a base in one piece and in 128: a caller of everything waited 118 ms and 130 for 22 words with 20,000,000 postings, and both found the true first ten. The one piece held words by weight from 4,096 postings and the 128 from 256 ([output](probes/against-other-engines/results/made_pieces.jsonl)). At 65 GB and 512 MiB the reference deployment has about 130 pieces (INFERRED).

### 5. The numbers a list may hold are checked where they are written

| Number | Room | How often it could be passed | What the build does past it |
|---|---|---|---|
| how often a chunk holds one word | 16 bits | never at the chunk size vfs ships, 2,048 characters | keeps the greatest value, 65,535 |
| the length of a chunk, in words | 15 bits | the same: a chunk makes at most about one word for each of its characters | keeps the greatest value, 32,767 |
| a chunk number | 32 bits | 43 times the reference deployment | decision 1 |
| a row of the store | 64 bits | never | |

The prototype keeps the low 12 bits of the first number and cuts the rest off in silence, so a word held 4,096 times counts as held by none (READ, `build.rs:114`, `:120`). It uses the top bit of a length as a mark of its own, and with chunks past 32,767 words the pressure test got wrong scores in 271 of 1,440 searches. Here one function, `clamped(tf, length)`, makes both numbers before any list is built. A weight hardly changes past a few hundred: at 65,535 of a word it is within one part in 50,000 of its greatest value for a chunk of the mean length (INFERRED from the formula). The oracle uses the same function. A list's tiers are built for at most as many postings as a piece holds.

### 6. Each delta carries its own dead numbers, and nothing published is changed

A row of `vfs_lex_epochs` names the pieces, the classes of length, the totals and the place of the dead lists as they stand once that epoch is live. A delta writes the dead lists it changes as new rows of the store. A search reads the row of the greatest epoch in its live set.

A dead list covers 4,096 numbers. Beside the lists of each 262,144 stands a directory that gives, for each list, how many chunks and how many words are dead before it. A run of numbers is then corrected from the directory, and only the lists at its two ends are read. To keep dead chunks out of an answer, only the lists that hold a chunk still in the running are read.

Reason: the prototype reads a dead list whole for every 262,144 numbers, with the length of every dead chunk. With a tenth of all chunks dead, one common word over 1,000 folders went from 0.3 MB to 24 and from 13 ms to 145 (EXECUTED, the pressure test, finding 7). With lists of 4,096 the same search reads about 2 MB of them (INFERRED).

The prototype also replaced one row, so a build that lost its publish could have spoken for the index. Here a lost build is invisible, as its other rows are today, and a search that began before a publish reads on in its own snapshot.

### What keeps the numbers true between two passes

### 7. A write that displaces a file says so, in its own transaction

Every statement that changes the text, the path or the life of a file that already has a row, and of no directory, writes one row `(entry_id, mark)` into `vfs_lex_displaced`. `mark` is a new ULID for each call, and a second change replaces it. The sites, READ in `storage/backends/database/`:

| Change | Where |
|---|---|
| an overwrite | `writes.py`, the upsert at `:1393` |
| a rendering that lands | `render.py:391` |
| a replacing copy, for the file replaced | `topology.py:1187` |
| a move, the root and every descendant | `topology.py:797`, `:893` |
| a delete, with its descendants | `trash.py:875`, `:1290` |
| a restore, which gives a path back | `trash.py:1555` |
| an entry taken into or out of a session's folder | `session_folders.py:129`, `acceptance.py:480` |

One function, `displace(session, tables, profile, membership_budget, entry_ids, mark)`, in a new module `displaced.py`, does it as a chunked upsert. A new file writes no row, since nothing in the index speaks for it. A change of posture or of a grant writes none, since decision 11 reads those directly.

The row is written whether or not the index holds the file yet. A rebuild may be reading the old text at that moment, and a row left out would let that text count until the next pass.

**A row too many costs time and changes no answer. A row too few changes an answer.** So a check, `assert_displacement_is_recorded` in `tests/support/integrity_contract.py`, compares every live file with its place in the index. It runs after every test of the storage suite.

### 8. A search cuts displaced files out, and puts back the ones that only moved

A search reads every displaced row once, with the file's places in the live set and its row of `vfs_entries`, by two joins on `entry_id`. Then, in the host:

1. Each place of a displaced file is cut out of the caller's runs.
2. If the file is live, `encoded` and `indexable`, and the caller may read it by `Rights.admits` on its present path, owner and level, then its place in the newest live segment is put back.

A rewritten file is then ranked by the overlay alone, as today. A moved file is found at once under its new path. A deleted one is gone. A file moved out of a folder is not counted for a caller who is given that folder afterwards, which is the one leak the evaluation of pull request 140 left open.

A whole caller goes the same way. Its counts then hold no superseded text either, which reverses decision 14 of part 4, and old text cannot fill its window.

### 9. A pass retires exactly the rows it read

A pass reads `vfs_lex_displaced` **before** it reads any entry, and remembers each `(entry_id, mark)`. For each, by what it finds:

- the file is gone, deleted, or no longer indexable: its numbers are dead. A file restored later is not `encoded` (READ, `trash.py:875`), so the overlay ranks it until a pass posts it anew;
- its text awaits the index: posted anew, and its old numbers are dead;
- it is `encoded` and has no place, or its path is not the path of its place: its chunks are posted again in the delta, under the new path, and its old numbers are dead. The gram index is not touched, since it knows no path;
- otherwise nothing is dead.

At the publish, in the same transaction as the flags and the pointer, the rows still bearing the mark that was read are deleted. A change that committed later has another mark, so its row stays, and the next search still cuts the file out. A rebuild does the same with every row it read.

The order matters on Postgres, where a build reads at `READ COMMITTED` (READ, `dialects.py:552`). A change that the first read missed keeps its row, whatever the later reads saw.

### Who may read what, in chunk numbers

### 10. The three ways to read a file become one set of runs

At the level `search` needs, a caller's runs are:

```text
( the regions everyone may read, less the sealed regions )
  joined with the caller's own spans, a session's folder among them
  joined with the files the caller owns, inside its owner arms
  less the displaced files, and with those put back that decision 8 names
```

It is a function `places_for(...)` in a new module `places.py`. It answers disjoint runs in ascending order, each with the words before and within it, so the count of chunks and their mean length are sums over the ends of the runs. A caller named by several subjects has the spans and arms `Rights` already holds for the meet.

EXECUTED against the rule vfs ships, `Rights.admits`, over 6,000 random worlds of postures, grants, groups, owners, several subjects at once, sealed regions and joined folders: 630,000 files were judged and none differently ([output](probes/who-may-read/three_ways_become_one_set.txt)). 18,088 of them were readable by ownership alone, and 5,335 bore the level of a posture that had since changed.

Every row an answer carries is still judged by `view.holds`, as today (READ, `rights.py:952`). The runs decide the counts and the order. That judgement stays the gate.

### 11. The regions everyone may read are taken from the posture rows

`posture_regions` (`storage/grants.py`) turns the posture rows into ranges of paths. A search uses them in place of the level stamped on each file. The posture rows "stay the truth" and the stamps are derived (READ, `labels.py:1-8`). A posture change is therefore in force in the counts from its commit, while the stamps are still being rewritten, and the holes of a relabel need no case of their own.

The rows are read once for each `grant_revision` and kept, since a posture changes a few times a day.

### 12. Runs are kept in the host, by segment

A cache, `PlaceCache`, one for each storage, holds the runs of one set of path ranges in one segment. Its key is `(epoch, grant_revision)` for everyone's regions, and `(epoch, RightsKey)` for a caller's own spans and owner arms. It holds at most `LEXICAL_PLACES_BYTES`, 64 MiB, the least recently used going first.

Reason: a segment's rows never change, so an entry is never stale and nothing has to be cleared. Both halves of the key are read in the search's own snapshot. After a pass, only the new delta is looked up. Without the cache each search pays two seeks a range.

EXECUTED at 100,000,000 chunks, k = 1,000, for a caller who reads everything but 10,000 private folders, with 2,500 files changed since the last pass:

| Search | Every range looked up by the search | Runs kept, changed files read |
|---|---|---|
| one common word | 557 ms | 82 ms |
| one rare and two common | 300 ms | 158 ms |
| three common words | 380 ms | 230 ms |
| seven words | 440 ms | 307 ms |

The left column has no changed files, so the gain is larger than it shows. All 20 answers matched the reference. With 42,000 changed files, the state inside the nightly batch, the right column is 397, 482, 565 and 696 ms.

### 13. Counts are of the caller's runs, always

`n_docs`, the mean length and each word's `df` are counted over the runs of decision 10. The one exception is a common word of a longer query, whose count is read from a sample of those same runs (decision 20). This is the ruling of the plan and of part 4's decision 13, and it is not opened again. There is no fast path that counts the whole store for a caller of part.

A caller who may read every live file gets the same answer as the system, by the same road.

### 14. A scope narrows what may be returned and not what is counted

The engine takes two sets of runs: what is counted, and what may be returned, which is the first cut by the scope. A folder is one range, a listed file is one place. `chunk_ids_for` goes, and with it the bound of 5,000 entries on the word leg: a scope of any size that is ranges and keys is ranked in one search by decision 20, and exactly when it is under the first limit. A join arm of part 6, or a filter on a name, stays as it is on `dev`: the ranking is widened from 1,000 to 4,000 and judged after.

The prototype has one set and not two. The second is INFERRED to need no new method, since the tiers are already read under a mask.

### The search

### 15. The Rust engine asks and is fed

In `crates/vfs-core/src/ranker/`: `codec.rs`, `build.rs`, `search.rs`. `python.rs` gains two classes, and `src/vfs/models/lexical.py` fronts them:

- `LexicalBuild(average, budget, classes=None, first_page, first_chunk)`: `add(texts) -> lengths`, `full() -> bool`, `close_piece()`, `next_store_rows()`, `next_word_rows()`, `die(numbers, lengths)`, `finish() -> bytes`.
- `LexicalSearch(terms, k, counted, returned, limits)`: `ask() -> None | Heads | Slices`, `feed(data)`, `step()`, `answer() -> Ranked`.

`Heads` names words. `Slices` names rows of the store, and offsets and lengths inside them. `Ranked` holds the chunks best first, their scores, `n_docs`, the mean length, each word's `df`, and whether a limit ended it. No statement text and no driver is known to the crate. `PROTOCOL_VERSION` goes up by one.

Every list crosses as an array and none as a joined string, and `step` takes the search's deadline. `k` of 0 and a caller who may read nothing are answered before the engine is asked.

`feed` and `step` let go of Python's lock, and `step` runs on the offload pool, so other callers of the loop are served while a search is ranked.

### 16. The statements are plain, one text for each engine

Each question of the engine goes as plain statements through the session vfs already has. On Postgres the arrays go as `unnest`, on SQLite as `json_each`, which is what `range_source` names (READ, `ranges.py:161`). No stored function is created.

EXECUTED: the unchanged engine gave the same 48 of 48 answers over SQLite, and 48 of 48 over plain statements through asyncpg, as with the prototype's stored functions.

| Search at 100,000,000 chunks, k = 1,000 | Stored functions | Plain, Postgres | SQLite |
|---|---|---|---|
| one common word, whole store | 2 ms | 2 ms | 0.3 ms |
| three common words, whole store | 90 ms | 155 ms | 111 ms |
| three common words, one folder | 12 ms | 15 ms | 20 ms |
| three common words, 10,000 folders | 104 ms | 145 ms | 157 ms |

Stored functions are about a third faster. They are not taken, because they would be objects of vfs in the user's schema, to be installed, upgraded with every format and granted, for one engine of the two. They can be added later with no change to a stored row.

Slices come back joined into rows of about 256 KB, each with its place in the question. The host feeds them in that order, and a place that is missing or out of order is the failure of decision 23.

### 17. A statement asks for at most 4 MiB in at most 16,384 slices

`LEXICAL_STATEMENT_BYTES` and `LEXICAL_STATEMENT_SLICES`. The engine cuts its question into as many statements as that takes, and the host reads the wall between two of them. Three common words over the whole store were 14 statements in this form.

Reason: the prototype puts a whole question in one statement, and a question has no size of its own. One of 16 common words over 10,000 folders asked for 138,458 slices, 17.5 MB, and one over the whole store for 104 MB in 23,618 slices (EXECUTED, [output](probes/many-words/slices_of_a_question.jsonl)). At 30 words the server refused the string it was asked to build. A cap on both sizes keeps the parameters under about 400 KB, the answer under 4 MiB, and the wait for a cancelled search to one statement.

### 18. Scores are whole numbers

A weight is `idf × tf × 2.2 / (tf + 1.2 × (0.25 + 0.75 × length ÷ mean))` in units of 2^-32, rounded once for each posting, with `idf` rounded to units of 2^-20. A chunk's score is a sum of whole numbers, and ties go to the lower chunk number, which is path order.

Reason: a sum of whole numbers is the same in any order, so no hidden list can move the last bit of a score. Part 4 found that leak through `RRF` and closed it with a looser bound (its decision 12). Here it cannot arise. The overlay is scored by the same function, so a pending file and an indexed one with the same words score alike. The score a caller sees is the number divided by 2^32 and rounded to `SCORE_DECIMALS`.

**A bound is never more than its list can hold.** To rule a chunk out, the prototype adds up bounds in 16-bit numbers, on a scale at which the greatest weights of all the words just fit. But the bound it uses for one posting comes from the posting's class of length, and it can be greater than the greatest weight of the list. The sum then wraps to a negative number, and a chunk that belongs in the answer is dropped with no error (READ, `search.rs:683`). It shows when chunks are of nearly equal length, which is what a splitter by size makes. EXECUTED: with chunks of 390 to 400 words, one rarer word and three common ones, **20 of 24 searches were wrong**, and up to a quarter of the right rows were missing. With each bound held to the list's greatest weight all 24 were right ([script and output](probes/pressure/)). The build holds each bound so, adds with sums that stop at the end of their range and do not wrap, and tests chunks of equal length first.

Scores move by up to 1.7 millionths from today's (EXECUTED, the memo). The recorded rankings are recorded again.

### 19. A word's best list serves every caller

For one word, the engine first reads the word's best postings and drops those outside the runs. If enough are left, and the best posting not read cannot reach the last of them, it stops.

EXECUTED with [that one change](probes/who-may-read/best_for_part.diff) at 100,000,000 chunks, k = 1,000: one common word for a caller of one run over everything fell from 333 ms to 2, of half the store from 96 to 3, of everything but 2,500 changed files from 488 to 65. All 28 answers were the same. The change as run gives up where a delta holds the word; the build counts the delta's few postings in as well. How common the word is among the caller's chunks is then taken from the sample of decision 20. It scales every score alike and cannot move the order.

### What a search may cost

### 20. One budget: the strongest postings of every word find the chunks, and every word scores the best of them

**The time of a search must not grow with the number of its words.** A search that would read more than `LEXICAL_READ_WHOLE`, 1,000,000 postings, does not read them all. It spends one budget, whatever the number of its words and for every caller:

1. The distinct words of a query are taken in its order, 64 at most (`MAX_COUNTED_TERMS`).
2. A caller of everything knows how common each word is: the store says it. A caller of part does not, so the text of `SAMPLED_CHUNKS`, 1,024, of their own chunks is read, evenly spaced over their runs, and the words in it are counted with `overlay_postings`, which the overlay has today. A count never goes above the word's count in the whole store.
3. The tiers of all words are put in one order, by what a posting in them is worth: the word's `idf` times the weight in the middle of the tier. They are read from the top until the budget is spent. **The budget is a fifth as many postings as the store has chunks,** at least the first limit and at most `SearchLimits.postings`, 20,000,000. So a store of up to 100,000,000 chunks, the reference deployment, has a fifth read, and a larger one less. A tier too large for what is left closes its word, and smaller ones of other words still follow. A word with no tiers is one tier.
4. A word whose postings were all read is now counted exactly among the caller's chunks.
5. Each chunk the caller may read gets the sum of its tiers. The best 1,000 are **found** (`FOUND_CHUNKS`).
6. The text of those 1,000 is read, and every word of the query scores them by decision 18. The order among the found is the exact one. For a caller of part it rests on the counts of steps 2 and 4.

A search of one word reads its best list instead (decision 19). A search under the first limit is ranked exactly, by every word, as before, if its words times the runs of its caller are at most 20,000. Past that the many small questions cost more than the budget does. So a small store is ranked exactly for nearly every caller.

What is read is bounded by the budget, the sample by 1,024 chunks and the scoring by 1,000. None of the three grows with the words.

Reason: a common word is long, but nearly all of its postings are worth almost nothing. The few that are worth something, a short chunk that says the word often, stand in its first tiers. The rare words need no rule of their own, since their postings are worth the most and are read first.

EXECUTED ([how it compares on real text](how-it-compares-on-real-text.md)):

- **It ranks close to an exact ranking.** Six labelled collections of real text, up to 5,233,329 passages, with the budget cut in proportion. With a fifth, the greatest loss of nDCG@10 against scoring every posting was 0.0008 over all searches of a collection, and 0.0019 for the searches of 15 words or more of the hardest one. With a tenth, which is what a store of 200,000,000 chunks would have read, it was 0.0056 and 0.0134. The other five collections lost at most 0.0017 with a tenth, over all their searches.
- **Its time grows slowly.** On 5,233,329 real passages, k = 1,000, the middle search took 12 ms at 4 to 7 words and 15 at 25 or more. Lucene took 7 and 29 inside its own process, and ParadeDB 13 and 47. With 20,000,000 postings there and not a fifth the design took 20 and 57, so the budget follows the size of the store. At 100,000,000 made-up chunks in 128 pieces, k = 1,000, a caller of everything waited 78 ms for two words, 99 for eight and 130 for 22. Lucene on the same chunks took 26, 97 and 545 inside its own process. The slowest search of any kind of caller took 188 ms.
- **It holds up with many searches at once,** decision 22: 21 searches a second on a machine of four cores that ran the database and the host together, where the reference peak is 2.
- **It finds the true first ten.** Over 220 searches, all but one of the 2,200 were among the 1,000 chunks scored. Of the true first hundred 86% were, at worst. The corpus has no text, so handbook pages stood in for it, and the last order was not checked there.
- **For ten rows it is slower than Lucene:** 13 ms against 7 on the real passages. It does nearly the same work for ten rows as for 1,000.

The sample reads nothing the caller may not read, and neither does any choice made from it. To take the counts from the whole store would be free, and would tell a caller about hidden text.

An answer found by a budget carries no record. Its scores are right by the counts it has, and the chance that a better chunk was missed is what a setting buys down: `SearchLimits.postings`.

**What this replaces.** An earlier draft of this decision let the rarest words alone find the chunks and at most twelve words score them. On real sentences it ranked worse: nDCG@10 fell from 0.495 to 0.469 for the 1,159 searches of 15 words or more on the handbook, where this one loses nothing. Both halves of it did harm. The limit of twelve words cost about two thirds of the loss, and leaving the common words out of the finding the rest ([output](probes/against-other-engines/results/handbook_ways_to_spend.jsonl)). It had been judged on 278 claims of one small collection, where the loss showed as only 0.005.

Without a rule there is no bound at all. In the pressure test 25 very common words, some of them repeats, took 7.5 seconds and 399 MB, and 30 were stopped at 87 seconds and 2.9 GB.

### 21. A search that would pass a limit answers what it has, and says so

The first limit ends no search: it is spent by plan, and the answer is whole. For the others the engine keeps two counts and reads the clock, between two statements and within a step at each stripe:

| Limit | Setting | Default | What it was set from |
|---|---|---|---|
| Postings read to find, a fifth of the store's chunks and at most | `postings` | 20,000,000 | choices 1 and 3 |
| Bytes a search may be sent | `sent_bytes` | 64 MiB | the budget sent at most 32 MB in 220 searches; the rest is room for deltas and changed files |
| Bytes a search may hold | `held_bytes` | 128 MiB | three times the 38 MB that 16 common words added at most, before the budget. With it a search added up to 74 MB to its process, the connection and the texts among them |
| Time | `WALL_TIME_BUDGET`, as today | 10 seconds | |

The clock must be read inside a step. In the search of 30 words the database was idle for most of 87 seconds, so neither the server's timeout nor a check between statements would have ended it.

The bytes of a question are known before it is asked, and so are the places a step will fill, so a limit is met **before** it is passed and never after. The engine then ranks the chunks it holds by the weights it knows, and answers them with `complete` false. `search_rows` adds one `truncated` record, with the reason "search byte budget", "search memory budget" or the wall's own, the budget as its data, and the guidance every cut answer has (READ, `search.py:1203`). The answer may miss a chunk that belongs in it. No score in it is wrong: the engine finishes the lookups of the best k it holds before it answers, and what that costs is set aside at the start, 24 bytes a word for each of k chunks and 2 MiB of slices.

Refusing the search was the other side. It was not taken, because every other stage keeps what it reached when its wall ends it (READ, part 4, decision 16), and because an agent can use ten good rows and a warning.

The budget, the two byte limits and the places of decision 22 are one frozen value, `SearchLimits(postings, sent_bytes, held_bytes, at_once)`, that `DatabaseStorage` takes as the keyword `search_limits`, its defaults the figures here. A host with a slow link to its database, 1 Gbit/s or another region, lowers the first to 10,000,000: a search then sends at most 20 MB. The ruling this rests on is choice 1.

Whether a limit was met can depend on hidden postings, since a tier's bytes hold them too. The record gives the reason and no number.

### 22. At most four searches rank at once in one process

`SearchLimits.at_once`, 4, is a queue in the order of arrival, one for each storage. A search waits for its turn before it opens its first question to the store and gives it up when the ranking ends. The wall runs while it waits.

Reason: sixteen searches at once held 253 MB for normal words and 584 MB for many common ones. Four at a time, with the rest waiting, held 105 and 237 MB and kept 96% and about 80% of the throughput (EXECUTED, the research). That was before the budget of decision 20.

With the budget, at 100,000,000 chunks, every search of 4 to 22 words and spending all of it, each client a process of its own, and the database on the same four cores as the clients (EXECUTED, [output](probes/many-searches-at-once/at_once.jsonl)):

| At once | Searches a second | Middle and 95th of 100 | The same with 10,000,000 postings |
|---|---|---|---|
| 1 | 7 | 130 and 189 ms | 10 a second, 94 and 137 ms |
| 2 | 13 | 141 and 224 ms | 20 a second, 97 and 136 ms |
| 4 | 21 | 182 and 279 ms | 31 a second, 125 and 175 ms |
| 8 | 23 | 342 and 536 ms | 32 a second, 247 and 401 ms |

Past four at once this machine has no core left, so more places only add waiting. A search costs about 50 ms of the database's processor and 110 of the host's. So one core of the database serves about 20 searches a second, and hosts are added beside each other (INFERRED).

**The link between the database and the host is the first thing to fill.** Searches that arrive at random times and wait for one of four places, with the time counted from the arrival (EXECUTED through [a link of a set speed](probes/many-searches-at-once/link.py), [output](probes/many-searches-at-once/over_a_link.jsonl)):

| Link | Searches a second | 20,000,000 postings, up to 32 MB | 10,000,000 postings, up to 20 MB |
|---|---|---|---|
| none, one machine | 2 | 138 and 191 ms | not run |
| none, one machine | 10 | 150 and 294 ms | 108 and 165 ms |
| 5 Gbit/s | 2 | 170 and 236 ms | not run |
| 5 Gbit/s | 10 | 215 and 511 ms | 139 and 243 ms |
| 1 Gbit/s | 2 | 651 and 1,185 ms | 291 and 469 ms |

The reference peak is 2 searches a second: 20 calls, of which under a tenth are searches. That is about 60 MB a second, half of a link of 1 Gbit/s and a tenth of one of 5. At 20 a second, ten times the peak, a link of 5 Gbit/s is full, and one of 10 or 25 is needed (INFERRED). The size of the store adds nothing to this, since the budget has a greatest number.

### 23. A damaged index is an error for the search and never for the process

Every length, count and place read from a stored row is checked against the bytes at hand before it is used, and against `held_bytes` before room is made for it. The decoders are safe Rust: no `unsafe` in `ranker/`. A check that fails, a missing row and a panic each become `LexicalIndexDamaged`, which the search answers as `ErrorKind.internal`, not retryable, with "run rebuild". `python.rs` catches a panic at the seam.

Reason, EXECUTED by the pressure test, which changed stored bytes at random. One damaged count asked for 51 GB and another for 35, and Rust ends the process when that fails; a panic can be caught and this cannot. A decoder read past its bytes and the process fell to a segmentation fault. Two sound searches of 25,200 panicked at the edge of an empty list.

The rows that are read whole, those of `vfs_lex_words`, `vfs_lex_owners` and `vfs_lex_epochs`, carry a checksum of 4 bytes, since everything else is found through them. A slice of the store carries none, because it is a part of a row. Damage there that keeps the form of a list cannot be seen: 85 of 3,000 searches over a damaged store gave a wrong answer with no error. The database's own checksums are the guard for those, and the next rebuild writes all of it anew.

Every loop of the engine is over a count that was checked. One changed byte made a loop of the prototype that never ends.

### The pass

### 24. A pass is one build, a publish and a reclaim, as today

`build_lexical_epoch`, `build_lexical_delta`, `publish_epoch`, `publish_delta` and `reclaim_epochs` keep their names, their places and their transactions. What changes inside:

- The lexical scan of a rebuild is in two parts. One streamed statement reads the id and path of every file to be posted, in the order of paths. The chunk texts are then read a page of files at a time, by `(entry_id, chunk_index)`. The gram scan is one streamed statement already (READ, `indexing.py:1048`). This too must be one: a build reads at `READ COMMITTED`, and a scan by pages of path could meet a file twice, or miss it, when the file moves while the scan runs. Numbers are given as texts arrive, so a file whose chunks changed in between is numbered by what was read, and decision 7's row cuts it out. Files the gram scan did not cover are left out, as today.
- The gram scan is untouched.
- A delta posts the files the gram delta posts, and the moved ones of decision 9.
- The mean length a piece is built under is its own. Each word row keeps it, and a stored bound is restated under the mean of the caller's runs (READ, `up` and `down` in the prototype's `search.rs`). The classes of length are fixed by the first piece of a base and inherited by its deltas. They steer what is read first. Under a budget they can change which chunks are found, and never a score.
- `publish_delta` no longer deletes rows of `vfs_lex_docs`, since dead numbers do that work.
- **The new index is new rows, always.** A search under `REPEATABLE READ` reads one state from its first statement to its last, as `dev` already has it. The pressure test swapped the index inside 699 searches of the prototype at `READ COMMITTED`: 143 gave a wrong answer with no error. Under `REPEATABLE READ` none did. No statement of a pass is a `TRUNCATE`, which would break that and wait on readers.
- Two passes at once are kept apart by today's lease. The prototype, which has none, let one fail on a key.
- Any number of deltas may stand, and each makes every search a little dearer. With 0, 40 and 96 standing, three common words took 55, 82 and 110 ms (EXECUTED, the pressure test).

`INDEX_FORMAT_VERSION` goes from 4 to 5 and `SCHEMA_FORMAT_VERSION` from 45 to 46, or the next free numbers. The options hash of the lexical half names the format, the tokenizer, `k1` and `b`. A store of another format is refused as today, and a rebuild makes the index anew.

### 25. It lands in three steps, and the switch waits for a trial

1. **The engine alone.** `crates/vfs-core/src/ranker/`, the seam, a readable oracle in `tests/support/oracles/ranker.py`, and the parity tests over a store held in a dictionary. Nothing in `src/vfs/storage` uses it.
2. **The index is written.** The tables, the displaced rows, the builds and the publish, beside today's index. A test searches both and compares.
3. **The switch.** `search_rows` reads the new index. The four old tables go, with `score_blocks`, `select_blocks`, `candidate_ids`, `encode_block`, `decode_summary` and the accumulator behind them, and the tests and harnesses that call them.

Between 2 and 3 stands one trial: a corpus of real text of at least 10,000,000 chunks, built and searched with recorded queries, on Postgres and in part on SQLite. It passes when every sampled answer equals the oracle's, no search meets a limit of decision 21 but the first, the postings read level off as words are added, the first tens of labelled queries are as good as those of an exact scoring within 0.01 of nDCG, over all of them and over those of 15 words or more, and the size of the index per chunk is within a quarter of the 610 bytes the arithmetic below assumes. All large runs so far used words made to order.

Each step leaves `dev` green.

## What this does to part 4

| Part 4 | Here |
|---|---|
| 1 to 5, 7, 8: the rounds, `select_blocks`, the slack, the scorer's loop | gone with the code they change |
| 6: no stored row changes | reversed |
| 9, 10: only text a file holds now is counted | kept, by decisions 7 to 9 |
| 11: a pending file is ranked by the overlay | kept |
| 12: a bound that hides nothing | not needed, by decision 18 |
| 13: a partial caller's counts are of its visible set | kept, by decision 13 |
| 14: a whole caller's counts include old text | reversed, by decision 8 |
| 15: the trait `search_vector_staleness` | untouched, and still to be built from part 4 |
| 16: the wall, and scoring off the loop | kept, by decisions 15 and 21 |

Its leak tests are kept and named below. Parts 5 and 7 use `chunk_ranking(...) -> (ranking, completed)`. `search_rows` keeps that shape under the name `word_ranking`, so they need no other change than the name. Decision 1 of part 7, which chooses an exact rung by the size of a scope, then speaks of the vector leg alone.

## Cost

Per search, at the reference deployment: 10,000,000 files, 100,000,000 chunks, about 130 pieces and up to 96 deltas.

| What | How much | Bound |
|---|---|---|
| Rows of `vfs_lex_words` | words × segments that hold them: 15 × 226 = 3,390 for a sentence of fifteen, up to 64 × 226 = 14,464 | the 64 words of decision 20 |
| Bytes from the store | under 3 MB for one word and for a caller of one folder tree with few words; 5 to 8 MB for that caller with many; 20 to 32 MB for a search that spends the budget (EXECUTED) | decisions 20 and 21 |
| Texts of chunks | 1,000, and 1,024 more for a caller of part: about 1.5 MB each | decision 20 |
| Displaced files | one row each: 1,250 to 2,500 in working hours, about 20 ms; up to 45,000 inside the nightly batch, about 300 ms | the time between two passes |
| Seeks for the caller's ranges | two for each range and segment, once; then none until a pass or a change of rights | `PlaceCache` |
| Memory in vfs | 1 to 19 MB for up to seven words, up to 38 MB for sixteen (EXECUTED, before the budget). With the budget up to 74 MB added to the process, about 300 MB for four at once (INFERRED) |
| Processor | about 50 ms in the database and 110 in the host for a search that spends the budget (EXECUTED) | decision 20 | decision 21 |
| Statements | 5 to 21 where the prototype took 2 to 10 round trips, before the budget. The budgeted search asked 3 to 5 times, and under the cap of 4 MiB its 32 MB are at least 8 statements (INFERRED) | decision 17 |

Per day, at 15,000 searches: at most about 500 GB from the database to vfs, 6 MB a second, if every search spent the whole budget. Those of callers who read one tree send a quarter of that at most. It assumes the two stand in one region.

- **Per write.** One keyed upsert for each existing file changed, in the statement batches the write already has: about 1,000,000 a day, on rows of the writer's own files, so there is no hot row. A move of a folder writes one for each file beneath it, beside the row it already rewrites for each.
- **Per partial pass.** The texts of the files changed or moved, the dead lists those numbers fall in, and one lookup of the runs again for each caller seen. The prototype's passes took 7 to 112 ms and 0.1 to 2.2 MB without the reading of text (EXECUTED).
- **Per rebuild.** Ten million places read in path order, all text once, and an index of about 61 GB written (INFERRED: 98 postings a chunk, and two thirds of the 90 GB the memo gives the ranges design). Today's is about 65 GB. The memory of the word half is one piece, 512 MiB, and its sorting. The text is read by file in path order where today it is read in the order it was written, so the scan is ten million seeks, once a day.
- **Locks.** None is added. The publish holds its rows for a commit, as today. A search reads one snapshot and waits for nobody.

A moved folder of 100,000 files costs each search about half a second until the next pass, and that pass posts a million chunks again. The known direction is one row that says where a folder's run now belongs, since a move keeps the order within it. It is not built, because a run then has to be judged under two paths.

## Left as it is

- **The overlay** of files that await the index, but for the arithmetic of its scores.
- **The vector leg**, the fusion, the regions of an answer, the globs, and `view.holds` over every row returned.
- **The gram index**, its epochs and its numbering. Path order there is a question of its own.
- **The tokenizer.** The words of a text do not change.
- **The generic floor**, which has no ranked search.

## Tests

Each is written first and seen failing. Postgres is `ENGINE_LEGS` of `tests/support/server_schemas.py`. No test reads a clock.

**In `crates/vfs-core/src/ranker/`:** each coding is read back as written, at its edges: an empty list, one posting, 64, 65, 128, 129 and 4,096 postings, the greatest number, count and length; and every function that reads bytes is fed 100,000 random and damaged inputs and answers an error or a value and never panics.

**`tests/models/test_ranker.py`, against the oracle:**

- `test_generated_searches_match_the_oracle`: the oracle scores every posting, and follows the six steps of decision 20. Random corpora, words, runs, dead numbers, pieces, deltas and k, over a store in a dictionary. Every chunk, score and count is equal. Small thresholds are passed in, so that each road of the engine is taken, and the test asserts that each was.
- `test_the_order_of_words_moves_nothing` and `test_a_word_twice_counts_once`.
- `test_a_base_in_pieces_answers_as_one`, for searches ranked exactly.
- `test_the_edges_are_answered`: k of 0 and of more than all chunks, a caller of nothing, of one chunk, of the last chunk, and a store of no words.
- `test_a_tenth_dead_costs_what_is_touched`: with every tenth chunk dead, the bytes of dead lists read for one folder are at most two lists and a directory.
- `test_a_search_never_asks_for_more_than_a_statement_holds`: slices and bytes of each question, counted.
- `test_a_hidden_posting_moves_no_number`: hidden postings are added, removed and changed; the answer is equal to the last bit.
- `test_chunks_of_equal_length_lose_no_row`: lengths of 390 to 400, one word in a few hundred chunks and three in half of them, k of 1, 10 and 100. It fails on the prototype.
- `test_the_greatest_count_and_length_are_kept_and_not_wrapped`: 4,095, 4,096, 32,767, 32,768 and past 65,535, in every kind of list.
- `test_a_damaged_index_is_an_error`: 10,000 random changes of stored bytes; each search answers or raises `LexicalIndexDamaged`, and the bytes it holds stay under the limit.
- `test_a_limit_ends_the_search_before_it_is_passed`: the bytes asked for and held, counted by the engine, with small limits; the answer is marked incomplete and each of its scores is right.
- `test_what_a_word_is_worth_is_the_callers_own`: a word made common by hidden files alone is still worth what it is among the caller's chunks.
- `test_a_word_read_whole_is_counted_exactly`, and one closed by the budget is not.
- `test_every_row_has_the_exact_score`: against a scoring of every posting. None is hidden, twice there or without a word of the query.
- `test_a_base_in_pieces_finds_what_one_piece_finds`: a rare word with fewer postings in each piece than the greatest that is not held by weight. It fails with the prototype's 4,096.
- `test_a_budget_for_everything_finds_the_true_first_ten`: the way of decision 20 with no limit, against the exact ranking.
- `test_a_rare_word_in_short_chunks_is_found`: chunks of 10 to 500 words, a word in one of ten thousand. It fails with the prototype's classes of length.
- `test_the_work_does_not_grow_with_the_words`: a query grown from 6 words to 60, for a caller of everything, of one folder and of scattered folders; the postings read and the slices asked for stay under one bound, counted by the engine.
- `test_a_search_under_the_first_limit_is_ranked_exactly`, for any number of words and every kind of caller whose runs times words are at most 20,000.

**`tests/storage/database/test_displaced.py`:**

- one node for each row of the table in decision 7, on SQLite and Postgres: the change leaves one displaced row, a second change replaces its mark, and a new file leaves none;
- `test_a_change_during_a_rebuild_is_cut_out_after_it`: a file is overwritten, moved to an earlier path, moved to a later one or deleted between the pass's first read and its publish, at each `seam`; no file has two places in one epoch; the row survives the publish and the old text is counted by nobody;
- `test_a_pass_retires_only_the_marks_it_read`;
- `test_a_moved_file_is_found_under_its_new_path_before_and_after_a_pass`.

**`tests/storage/database/test_places.py`:**

- `test_runs_are_the_files_the_visible_set_holds`: random trees, postures, grants, owners, sealed regions, session folders and displaced files; the files under `places_for` equal the rows of `visible_entries` that are live, `encoded` and `indexable`. It is the test that decision 10 is right.
- `test_a_posture_change_is_counted_before_its_labels_are`: with the relabel stopped after its first chunk.
- `test_a_second_search_looks_no_range_up`: statements counted; one more only after a pass or a change of rights.
- `test_an_owner_of_every_file_is_one_run`.

**`tests/storage/database/test_search.py`, on SQLite and Postgres:**

- `test_a_hidden_half_moves_no_number_a_partial_caller_sees`, from part 4: the hidden files absent, present, rewritten and deleted, with the default fusion and with `RRF`.
- `test_a_file_that_left_a_folder_is_not_counted_for_a_later_grantee`: a file moves out, a caller is then granted the folder, and `df` and `n_docs` are as if the file had never been there.
- `test_a_caller_granted_the_root_is_answered_as_the_system`: rows, scores and counts.
- `test_both_engines_answer_the_same`: one corpus and 60 queries; rows and scores equal.
- `test_a_folder_past_the_old_bound_is_ranked_in_one_search`: past 5,000 entries and under the first limit of decision 20, against a scoring of every posting.
- `test_old_text_fills_no_window`, for a whole and for a partial caller.
- `test_a_cancelled_search_leaves_its_connection_usable`: cancelled at each statement and in the engine; the next search on the pool is right and the place of decision 22 is given back.
- `test_a_publish_during_a_search_changes_nothing_it_reads`: a rebuild publishes and reclaims between two questions of one search, on Postgres and on a SQLite file.

**`tests/storage/database/test_lexical.py`:** `test_a_rebuild_holds_one_piece`: a budget of 64 KB, the builder's own count of bytes held stays under it and a declared slack, and the base has more than ten pieces.

The heavy ones are marked `slow`. `tests/ranking` records its baselines again, and its quality pins must hold. It gains one: decision 20 against an exact ranking on labelled sentences of 15 words or more, with the budget cut to a fifth of the store, as it is at full size. An earlier rule passed on SciFact alone and was wrong, so the set holds pages of a wiki as well.

## Scope

In, over the three steps:

- `crates/vfs-core/src/ranker/` (new), `python.rs`, `lib.rs`; in the last step the retired half of `lexical.rs`.
- `src/vfs/_native.pyi`, `src/vfs/native.py`, `src/vfs/models/lexical.py`, `src/vfs/models/rows.py`.
- `src/vfs/storage/backends/database/`: `lexical.py`, `indexing.py`, `maintenance.py`, `search.py`; the new `displaced.py` and `places.py`; and the sites of decision 7.
- `src/vfs/storage/grants.py`: `posture_regions` gains nothing; a function that answers the regions at or above one level is added beside it.
- The tests and support files above, `tests/ranking/driver.py`, `tests/support/lexical_fidelity.py`.

Out:

- `grep` and `glob` by chunk number, and the vector leg by runs: each would read `places_for`, and each needs its own measure.
- Stored functions on Postgres, a wider chunk number, a moved folder as one row, and the places of displaced files kept in the host: named above as directions.
- The migration of a store: [part 4 of the other half's plan](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md). This format can only be rebuilt.

## What the docs must say

- The page on search: what is counted, that a large search is found by the strongest postings of its words within a budget, and what the record of a limit means.
- The page on running vfs at scale: vfs and its database belong in one region; how much a search sends and holds; how often to run a pass, and that a rebuild follows the nightly batch.
- The docstrings of `rebuild`, `refresh` and the new settings.

`scripts/docs.sh check` runs before the pull request.

## Earlier decisions this reverses

- Decision 55 of the earlier records, postings by block scored in two rounds, kept as test data under `tests/fixtures/ranking/vfs_native/`. Its two reasons stand: the engine is ours, and it runs in the host.
- Decisions 6 and 14 of part 4, as the table above says.
- The note in `topology.py:893` that a move marks nothing for the index.
- The first requirement of [the research](../2026-12-30-the-word-ranking-is-computed-by-the-database/memo.md), that only about k rows reach the host. A search now sends bytes, up to a limit. Choice 1 is that ruling.

## Not checked

- **Real text at full size.** Every run at 100,000,000 chunks used 7 to 22 words made to order. The answers were also checked on real files of a small size. Decision 25 puts a trial before the switch.
- **A store too large for memory.** Lists and texts were read from memory. Alone, 1,000 texts took 4 ms from memory. From the disk of the machine used they took 87 with reading ahead and 124 one after the other (EXECUTED, [output](probes/texts-from-disk/cold.jsonl)). A caller of part reads as many again for the sample. If that is too slow on the disks of the deployment, the lists by number can score the found chunks in place of their texts; that way was not built.
- **The budget with real text at 100,000,000 chunks.** Quality was measured on real text up to 5,233,329 passages, with the budget cut in proportion. Time and the true first ten at full size were measured on the made corpus.
- **SQLite with the budget.** The way of decision 20 ran on Postgres alone.
- **Four budgeted searches in one process.** Many at once were run as a process each. In one process they share its memory and the offload pool. A batch of writes or a pass of the index beside them was not run either.
- **The quality of the budget for a caller of part on real text.** Their rows, scores and order were checked, and their true first ten on the made corpus.
- **The second set of runs,** decision 14, was not run.
- **The lookup of changed files** was run by path, as a stand-in, and not by the two joins of decision 8. The joins read the entry's row as well, so they cost more; twice is a fair guess (INFERRED).
- **SQLite's times** are of one connection on a file that fits the machine's cache.
- **asyncpg was driven by itself,** and not through SQLAlchemy, which vfs uses and which adds its own cost to each row. The rows are few: one for each 256 KB.
- **The scan by path** in a rebuild, ten million seeks, was not timed.
- **The nightly batch.** The prototype was run with a tenth of all chunks dead, spread evenly, and stayed under 0.21 seconds. The smaller dead lists of decision 6 were not built.
- **How long a search takes can depend on hidden files,** as it does today and in every index that several people share. The pressure test ran 3,600 pairs of stores that differ in hidden files alone. No answer differed. The bytes sent differed in nearly all, and the round trips in 445. A caller sees neither, but could time them. No bound is put on that here.

## Choices to confirm

1. **May a search send up to about 32 MB to vfs, and not only about as many rows as it returns?** Ruled on 2027-01-01: yes, if it holds up with many searches at once. It does: on one machine at ten times the reference peak, and over a link of 5 Gbit/s at five times (decision 22). The wall is 64 MiB. An earlier ruling, of 2026-12-31, had cut it to 20 MB; that stays as the setting for a slow link. It is what lets the ranking run outside the database, with nothing installed in it. It is right where vfs and its database stand in one region. The other side ranks inside Postgres in SQL and stored functions. The best such design took 112 ms of the server's processor a search where the prototype took 30, and answered in 152 ms in one zone where the prototype took 55 (EXECUTED, the research). It has nothing to offer SQLite. On a link 10 ms long the prototype was ahead in the mean, 121 ms against 158, and each was ahead in half of the searches. These figures are of searches before the budget and were not run again.
2. **A search that meets a limit answers what it has, with a warning.** The other side is a refusal. Side taken: the answer, as at the wall today. A refusal can replace it without touching a stored row.
3. **How large is the budget, and how many texts are scored?** Settled by the ruling of choice 1: a fifth of the store's chunks, at most 20,000,000 postings, and 1,000 texts. What was weighed, at 100,000,000 chunks and on the long searches of the hardest collection (EXECUTED):

   | Postings | Most sent | 22 words, a caller of everything | Of the true first ten | nDCG@10 lost |
   |---|---|---|---|---|
   | 5,000,000 | 13 MB | 77 ms | 96%, at worst 70% | 0.018 |
   | 10,000,000 | 20 MB | 94 ms | 99%, at worst 90% | 0.013 |
   | **20,000,000** | **32 MB** | **128 ms** | **all but one of 2,200** | **0.002** |

   At 10,000,000 more texts win back a part. With 10,000,000 postings and 3,000 texts the loss is 0.007 in place of 0.013, for about 3 MB more, twice the time to score and three times the reads from a disk ([output](probes/against-other-engines/results/share_by_size.jsonl)). That was not taken. 200,000,000 chunks would want 40,000,000 postings for the same share, and about twice the bytes (INFERRED), so the number is looked at again when a store grows past 100,000,000. The budget is a setting and the number of texts a constant, and neither changes a stored row.
4. **This replaces most of part 4 before 0.1.0.** The other side builds part 4 first, as the smaller change, and throws it away later. Side taken: the first step here touches nothing of part 4, so the choice can wait until that step is reviewed. If the trial of decision 25 fails, part 4 is built as written.
5. **The text of a file that changed is left out of the counts at once, for every caller.** The other side counts it until the next pass, for callers who may read the file. It would save about 20 ms a search in working hours and 300 ms inside the nightly batch. It would leave moved files alone to be cut out, since only those can leak. Side taken: left out, as part 4 rules for a caller of part.
6. **The base in pieces of 512 MiB.** The other side merges runs on a scratch disk. Side taken: pieces, which need no disk. The number of pieces is a setting of the build, and a search ranked exactly does not depend on it. One with a budget may find a few other rows: for two words, 95% of the true first hundred from one piece and 88% from 128.

## One line

Chunks are numbered in path order, the database hands over only the bytes that can matter, and the Rust engine in vfs spends one budget on the strongest postings of every word and scores the best chunks by all of them, counting only what the caller may read now.
