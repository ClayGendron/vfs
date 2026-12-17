# The statistics a caller's search is scored under are ruled before the chunk numbering is repaired

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a design question found by the code review of the change on the open branch `perf/arch-3-path-ordered-search` at `6f672981`, and left open there because it is a decision about the security posture. Its evidence is the review record `reviews/2026-12-17-code-review-path-ordered-search.md` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, which is on the open branch `perf/google-drive-scale-performance` and the branches stacked on it, and not yet on `dev`. The build waits for the ruling named under Choices to confirm.

## The outcome wanted

A ranked search by a caller who sees part of the store costs what it returns on a working day, after files have been written, and not only on a corpus nobody has touched since the last full rebuild. What a score may reveal about files the caller cannot see is a stated rule, and the code that keeps the rule is as small as the rule allows.

## Terms

- **Corpus statistics.** The numbers a lexical score is computed from: how many documents hold a term, how many documents there are, and their mean length.
- **Per-caller statistics.** Corpus statistics counted over the documents the caller may see. A score then reveals nothing about a hidden document.
- **Whole-corpus statistics.** Corpus statistics counted over every document. A score then depends, slightly, on hidden documents.
- **Stale number.** The change numbers every chunk in path order at each full rebuild, so a directory subtree is one range of numbers. A file written, moved, restored or purged since the rebuild holds a number that no longer says where it is; the change records each one in a table, `vfs_lex_drift`.

## What the code does today

Each figure is from the review record, executed on SQLite and on PostgreSQL 16 at `6f672981` against its base `828dd075`.

- The rule that a caller is scored under per-caller statistics predates the change. The change keeps it with prefix sums over the path-ordered numbers and with the stale-number table; most of the 1,070 lines it adds to `lexical.py` exist for that rule.
- With nothing written since the rebuild, a search by a caller of one grant read 26 rows inside the server where the base read 128.
- With files written since the rebuild, every search by a caller other than the system reads the whole stale-number table, then about three rows for each entry in it, whatever the caller may see: 26, 331, 3,042 and 30,116 rows after 0, 100, 1,000 and 10,000 overwritten files, against 128, 132, 143 and 217 on the base.
- The table is kept correct from eight call sites in four modules. With the write at one of them removed (a restore into another folder), 282 tests pass and a hidden term appears in another caller's exported statistics.
- Two corpora that differ only in a file the caller cannot see gave bit-identical scores, order and statistics in twelve scenarios on both engines. The rule holds on the change as written.

## The problem

At the reference deployment 50,000 files change on a working day and 1,000,000 in the nightly batch. A search that reads three rows per stale file reads about 150,000 rows by the end of the day and about 3,000,000 after the batch, on a verb whose cost must follow its answer. The review names a smaller repair that keeps the rule (decision 2). Whether the rule itself is worth its cost is the question that comes first, because the answer decides how much of the change is kept.

## Decisions

1. **The rule is ruled first.** See Choices to confirm. The two sides, from the review's table:

   | | Per-caller statistics | Whole-corpus statistics |
   |---|---|---|
   | Statements a search adds | 1 | 0 |
   | Rows a search reads for each grant span | 1 | 0 |
   | Rows a search reads for each stale entry | about 3 | none for an overwrite |
   | Staleness still tracked for | overwrite, move, restore, purge | move, restore, purge |
   | What a score reveals | nothing about a hidden file | whether any hidden document holds a rare term: one yes or no per probe, repeatable |
   | Exported statistics | may be shown to the caller | withheld from every caller but the system |

2. **If per-caller statistics stay, the stale-number table is keyed by path.** An overwrite at an unchanged path is not recorded at all: the review removed that write and all 282 tests passed, because the entry's range admits the same rows. A move, a restore or a purge is recorded under its old and its new path, so a search seeks only the stale entries inside its own spans. Reason: the cost then follows what the caller sees.
3. **Staleness is recorded at one place.** Every path change already passes one place in the write path; the record is written there and not at eight call sites. One property test runs every verb that changes a path, a tombstone or a body against two corpora that differ only in a hidden file, on both engines. Reason: the next write path cannot then forget the record silently, and the mutant the review found is killed.
4. **The rebuild streams path order from the database.** The chunks are read joined to their entries in path order with keyset paging. Reason: the change holds every covered path in memory, 265 MB at 1,000,000 entries, and issues one membership statement per 1,024 entries.

## Cost

Per verb call, after the repair of decision 2: rows read are bounded by the stale entries inside the caller's spans, not by the day's writes. Per index visit: decision 4 removes about 2.6 GB of Python memory at 10,000,000 files from the daily rebuild. Neither was measured; both are the review's directions.

## Tests

Written first, each seen failing on `6f672981`:

- A counted test on both engines: a search by a caller whose only grant is in an untouched folder reads the same number of rows after 0 and after 1,000 overwritten files elsewhere and a partial index pass.
- The property test of decision 3, which is the leak test of this change.
- A benchmark front that overwrites 0 and 1,000 files, runs a partial pass and searches, with a shape check that a search's work does not follow the files changed since the rebuild. It is specified in [the benchmark's spec](../2026-12-17-the-scale-benchmark-measures-a-search-after-writes-and-the-default-traversal/spec.md).

## Scope

In: the lexical leg of ranked search, the stale-number table and its writers, the full rebuild's read of chunks. Out: the vector leg, which is [its own spec](../2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md).

## Not checked

- Bytes on the wire at high staleness; only rows were counted.
- How long a writer waits behind the seal of stale rows before a rebuild.
- A move racing a rebuild.
- What other products do: whether the systems studied for the grants question score a caller under whole-corpus statistics. The review did not study it, and a ruling for whole-corpus statistics would rest on it.
- Postgres 15, 17, 18 and 19.

## Choices to confirm

- **Which statistics is a caller scored under?** The options: per-caller statistics, as today, repaired by decisions 2 to 4; or whole-corpus statistics, with exported statistics withheld from every caller but the system. No side is taken. Per-caller statistics is the rule on `dev` and reveals nothing; whole-corpus statistics removes most of the machinery and opens a narrow, repeatable probe of hidden content. A rule about what a caller may learn is not the cheaper to reverse in either direction, so the build waits for the ruling.

## One line

A search is cheap on a corpus nobody has written to and follows every write of the day after that; rule whether a caller's scores may depend on hidden files, then key the stale-number table by path and write it at one place.
