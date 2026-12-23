# A file overwritten with text no index takes stops lending its old numbers

A draft, written on 2026-12-23 on the branch `perf/arch-3-path-ordered-search`. It is not reviewed. The change it describes was run in a copy of the tree and is not applied here; [change.diff](change.diff) and [test.diff](test.diff) hold it against the commit `d116a8c2`. Every `path:line` below is at that commit, relative to `src/vfs/storage/backends/database/`.

## The outcome wanted

A caller whose strong matches were overwritten with empty text, or with any other text the index does not take, is answered its remaining matches by a lexical search after the next partial pass. It is answered fully, with no truncation, whether it reads the files by a grant, because everyone may, or because it owns them.

## Builds on

- The path-ordered index on this branch: the range rows, the stale rows and the reach of a partial caller. Built, not on `dev`.
- The own-files seek that leaves out the numbers a later delta replaced (`lexical.py:894-900`). Built. This spec replaces its test with one that covers both cases.
- [A topology write keeps its stale record through the seal](../2026-12-23-a-topology-write-keeps-its-stale-record-through-the-seal/spec.md): a draft, not built. Its remedies speak of every recorder; the statement added here runs under the index lease, as the partial pass's own record does, so neither spec waits for the other.

## Terms

- **Unindexable text.** Text the chunk pass stamps `NOT indexable`: under three bytes, over 2 MiB, or with too many distinct grams (`indexing.py:855`). An empty file is the common case. Whitespace of three bytes or more is indexable.
- **Old numbers.** The base ordinals or delta chunk ids of the text a file held before. Their postings stay until a full rebuild, and a hit on one resolves to no row, since a search answers `encoded` files alone (`search.py:596`).
- **Window.** The number of top hits the lexical leg ranks before it judges them; it stops growing at four times `FUSION_K`, 4,000. When old numbers fill it, the answer is short and marked truncated.

## What the code does today

- READ: a pass splits a changed file again, deletes its chunks and sets its `indexed_epoch` to NULL (`indexing.py:381`). When the new text is unindexable the file is stamped `NOT indexable` (`indexing.py:375`), and no partial pass or rebuild posts it, since both read indexable rows alone. It stays `NOT encoded`.
- READ: the stale record of an overwrite is written by the publish, for the files the pass posted. An unindexable file is never posted, so it gets no stale row, and the arms for a caller's spans and for the regions everyone reads never cut its old numbers.
- READ: the own-files arm leaves out a range row when a later live epoch holds a newer one for the same file (`lexical.py:894-900`). An unindexable file has no newer row, so its old one is still added.
- EXECUTED on SQLite with a window of 40: twelve weak matches beside sixty strong ones numbered by the rebuild, the strong ones overwritten, one partial pass, a search of limit 10.

| The strong files' new text | By a grant | Everyone reads | By ownership |
|---|---|---|---|
| `bravo` | 10 rows | 10 rows | 10 rows |
| whitespace of six bytes | 10 rows | 10 rows | 10 rows |
| empty | 0 rows, truncated | 0 rows, truncated | 0 rows, truncated |
| `a` and a newline, two bytes | 0 rows, truncated | 0 rows, truncated | 0 rows, truncated |

- EXECUTED: `dev` at `29591618` also answers 0 rows and a truncation for the empty text in all three ways of reading, and 10 rows for `bravo`; the two other texts were not run there. The fault is older than this branch and is not a regression of it.
- EXECUTED: the system caller is answered 0 rows and a truncation in every cell of the table, `bravo` included. After 4,000 strong matches were overwritten, at the shipped window, it is answered 0 rows on `dev` and here. It sends no reach, so nothing cuts any old number for it once strong overwritten matches fill its window. This spec does not change that.

## The problem

Emptying files is ordinary: a pipeline truncates its outputs, a log is rotated. About 400 emptied files of ten strong chunks each fill the shipped window, and every partial caller who may read them then gets nothing for that word until a full rebuild, a day at the reference deployment. The truncation mark is the only sign of it.

## Decisions

1. **The own-files arm keeps a range row only when its epoch is not below the epoch that indexed the file last, and none for a file no index serves.** The epoch is one value: `indexed_epoch` where the file is `encoded`, with NULL read as 0, and otherwise a number past every epoch. It replaces the `NOT EXISTS`, since a file a delta posted again is stamped with that delta. A search answers no file that is not `encoded`, so leaving out its numbers loses no row.
2. **The two tests stay in one `CASE`.** Two simpler spellings were run and refused:
   - `indexed_epoch` compared by itself, beside the `NOT EXISTS`, loses rows. While a rebuild under a new chunk generation runs, the stamp is NULL and the old numbers still serve the file. The owner was answered 0 of 5 files in that window; the system caller found 5.
   - A bare `entry.encoded` as a condition loses no row, but SQLite then seeks the index led by `encoded`, a scan of the corpus. An owner of 10 files beside 5,000 others paid 26,800 steps, against 2,400 before.
3. **The chunk pass records each unindexable file stale, where it lies, in the slice that stamps it.** It uses the recorder the publish uses, `record_indexed`. A search then cuts the file's old numbers inside the caller's spans and the everyone regions, and adds none, since the added arm takes `encoded` files alone (`lexical.py:1051`). Reason: decision 1 covers the own-files arm only, and the other two learn of a changed file from its stale row.

## The change

[change.diff](change.diff), two edits:

```diff
--- a/src/vfs/storage/backends/database/lexical.py
+++ b/src/vfs/storage/backends/database/lexical.py
-    newer = ranges.alias("own_newer")
-    again = (newer.c.entry_id == ranges.c.entry_id, newer.c.epoch > ranges.c.epoch)
-    superseded = select(literal(1)).where(*again, *_in_live(newer.c.epoch, live, profile)).correlate(ranges).exists()
+    # The epoch that indexed the file last, past every epoch when none serves it; one value, so no flag is sought.
+    indexed = case((entry.c.encoded, func.coalesce(entry.c.indexed_epoch, 0)), else_=_PAST)
@@
-        if len(live) > 1:
-            conds.append(not_(superseded))
+        conds.append(ranges.c.epoch >= indexed)
--- a/src/vfs/storage/backends/database/indexing.py
+++ b/src/vfs/storage/backends/database/indexing.py
@@ chunk_dirty, before "if work.chunk_rows:"
+    # A body no index takes is never posted, so its old numbers are recorded stale here.
+    await record_indexed(session, tables, profile, membership_budget, [entry_id for entry_id, _ in work.ineligible])
```

What was run with it, all on SQLite:

- The extended test below: the tree without the change fails 4 of 8 cases, the four of the empty text. The first edit alone fails 1, the default posture numbered by the rebuild, where everyone reads the files. Both edits fail none.
- The table above again, for a caller who is not the system: 10 rows and no truncation in every cell.
- A randomized comparison of `search` with `grep` over overwrites, moves, trash, restores, passes and rebuilds: 4 seeds of 60 steps, no difference. The rebuild under a new chunk generation: the owner found 5 of 5 files during it.
- `test_search.py` and `test_lexical.py`: 212 passed.

## Cost

- **Per verb call.** Measured on SQLite with the first edit alone: 12 statements a search, before and after. It drops one index probe for each owned range row beside a delta. An owner of 10,000 files with 1,000 overwritten paid 1,142,700 steps, against 1,263,400 with the `NOT EXISTS`, in a store everyone reads, and 939,900 against 1,061,000 where the owner reads its own files alone. An owner of 10 overwritten files beside 5,000 others paid 1,800 steps against 2,400, and the plan seeks the owner index. With no other file in the store the same owner paid 2,900 against 2,300.
- **Per index visit.** By reading, not measured. One insert for each chunk of unindexable files in a slice, bounded by the membership budget, and none for a slice without one. Each such file adds one stale row, which every search whose hulls hold it reads until the next rebuild: the same price as an overwrite, stated in [the stale-row spec](../2026-12-19-a-directory-move-or-trash-is-one-stale-row-for-its-whole-subtree/spec.md).
- **Per lock.** The inserted rows are held for the rest of the slice's transaction. No read waits on them.
- No schema, index or protocol number changes.

## Tests

- [test.diff](test.diff) runs `test_a_callers_own_overwritten_files_never_crowd_its_answer` in `tests/storage/database/test_search.py` over empty text as well, on both engine legs:

```diff
+@pytest.mark.parametrize("text", ["bravo {n}\n", ""])
 async def test_a_callers_own_overwritten_files_never_crowd_its_answer(
-    env_var: str | None, posture: str, indexed: str, monkeypatch: pytest.MonkeyPatch
+    env_var: str | None, posture: str, indexed: str, text: str, monkeypatch: pytest.MonkeyPatch
 ) -> None:
@@
-        replaced = [Entry(path=entry.path, content=f"bravo {n}\n") for n, entry in enumerate(crowd)]
+        replaced = [Entry(path=entry.path, content=text.format(n=n)) for n, entry in enumerate(crowd)]
```

- `test_numbers_that_left_a_callers_span_never_crowd_its_answer` gains an `emptied` crowd, which pins the grant's arm by itself; not written.
- A test that an owner finds its files during a rebuild under a new chunk generation, at the seam `rebuild:before-publish`; it guards decision 2 and is not written.
- A plan test on SQLite that the own-files seek uses the owner index; not written.

## Scope

In: `_beside_spans_stmt` in `lexical.py`, `chunk_dirty` in `indexing.py`, and the tests above. Out: the system caller's crowding by old numbers, which needs a remedy of its own since that caller sends no reach.

## What the docs must say

The docstrings of `_beside_spans_stmt`, `Reach`, `record_stale` and `record_indexed` change with the code. `Reach` says today that a file whose new text holds no chunk keeps its old numbers until a rebuild; that sentence goes.

## Not checked

- The indexing, refresh and race tests with the change applied. The second edit writes in the chunk pass, so they are run before it lands.
- Anything on PostgreSQL, the plan of the own-files seek included.
- Text over 2 MiB or with too many distinct grams; by reading it takes the same road as empty text.
- A file a keeper of folders holds beneath `/tmp`. The pass stamps it `encoded` and not `indexable` (`indexing.py:375-378`), outside the list the second edit records, so by reading any old numbers it has are treated as they are today.
- The stale rows a rebuild under a new chunk generation writes, which reads every unindexable file again. By reading, the same run's seal moves them to the epoch it replaces and its reclaim drops them.

## Choices to confirm

- When it is built: with this branch, or after it. The side taken is after, since the fault is on `dev` too and the second edit changes what a pass records.
- Whether the chunk pass records every unindexable file or only those that hold a range row. The side taken is every one, which is what was run: it adds no read to the pass. The other writes fewer stale rows where a store takes in many files that were never indexed, at the price of one seek a file.

## One line

A file emptied or made unindexable stops lending the numbers of its old text, by one value in the own-files seek and one stale row written where the pass stamps it.
