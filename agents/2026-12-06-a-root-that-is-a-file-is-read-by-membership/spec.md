# A root that is a file is read by membership

A short spec, written on 2026-12-06 and not reviewed. Nothing is built. Checked against `dev` at `e975f5cf` with [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md) applied. It records a cost the build of that spec measured and did not change.

## The outcome wanted

`search`, `grep` and `glob` over a list of 10,000 files issue the statements one membership chunk costs, a few in all, where today they issue 50 to 100. Each of those statements reads the listed files by their paths, where today each statement of `search` and `grep` walks every text file of the store. The answer is the same rows in the same order.

## What the code does today

EXECUTED on 2026-12-06 on SQLite, through the shell, over lists of 2,000, 4,000 and 6,000 file paths with `--files-from`:

| Program | 2,000 | 4,000 | 6,000 | More for each 1,000 paths |
|---|---|---|---|---|
| `search refund` | 39 | 55 | 75 | 8 to 10 |
| `grep -l refund` | 38 | 58 | 78 | 10 |
| `glob 'f*'` | 21 | 31 | 41 | 5 |
| `traverse -n 5 outbound` | 13 | 13 | 13 | 0 |

READ: the storage reads the roots of a call as the arms of one `OR`, each arm a root and everything beneath it, 200 arms to a statement (`_PATTERN_ARM_CEILING` and `arms_within`, `src/vfs/storage/backends/database/dialects.py:686`, `:700`). The ceiling is a measured one, and it clears SQLite's expression depth of 1,000. EXECUTED: of the 35 statements of one `glob` over 4,000 listed files, 20 carried 1,201 binds each, which is 200 roots a statement, and one carried 4,002, so the call already holds every root in one statement; what that statement reads was not read. The counts show one statement a chunk for `glob` and two for `search` and `grep`. `traverse` takes its starts as rows and is not affected.

EXECUTED on 2026-12-06 on SQLite, at the code review of the list spec: each chunk statement of a listed `grep -l` and `search` plans as `SEARCH vfs_entries USING INDEX ix_vfs_entries_encoded_kind (encoded=? AND kind=?); USE TEMP B-TREE FOR ORDER BY`. That index holds every text file, so the statement walks them all and tests the 200 arms on each. A listed `glob` plans as a `MULTI-INDEX OR` of path ranges and walks no text file, yet its time grows with the store too: 1,000 listed files took 0.4 s over 6,000 files and 2.6 s over 60,000, with the same 12 statements and the time inside the engine; which statement grows was not read. `glob`'s time budget covers matching its pattern and not reading the rows (`src/vfs/storage/backends/database/reads.py:533`), so 60,000 listed files over 60,000 ran to the line's deadline. The times of `search` and `grep` follow their plan:

| Listed files | Files in the store | `search` or `grep -l` |
|---|---|---|
| 1,000 | 6,000 | 0.8 to 1.1 s |
| 1,000 | 30,000 | 2.5 to 2.9 s |
| 6,000 | 6,000 | about 5 s |
| 6,000 | 60,000 | past the verb's 10 s budget; the answer came back cut short |

## The problem

A list of files is the common case of a step: `grep -l`, `search` and `glob -t f` print files. Each file root is one arm of an `OR` that also tests "beneath it", which is never true for a file. There are two costs. The first is round trips: at the reference deployment a step over 10,000 listed files is 50 to 100 statements where 2 to 4 would do. The second is the larger: for `search` and `grep` each of those statements walks every text file of the store, so the time of a step grows with the chunks of its list times the size of the store. At 10,000,000 files a list of 1,000 paths is about ten walks of every text file, INFERRED from the plan, and such a step reaches the verb's time budget and answers cut short. This is a read whose cost is in proportion to the corpus and not to what it returns, which the reference deployment rejects for a verb call. Nothing waits on a lock. The shell says when a step is cut short and exits 2, so the cost is loud and not a wrong answer.

## Decisions

1. **A root the call knows to be a file is read by membership of its path.** The roots are split once, by kind: files go into `path IN (...)` chunks of the storage's `membership_budget`, 32,668 keys on both engines, and directories stay arms of the `OR`. Reason: a file has nothing beneath it, so its arm is a membership test written the long way.
2. **A membership chunk is read by its paths, on both engines.** The statement of a chunk must plan as lookups of the listed paths, never as a walk of the store's text files with the list tested on each row. Reason: the walk is the larger cost, and a `path IN` that the planner still answers from the wider index would end the round trips and keep the walk. A directory root keeps a path range, as `glob` has today.
3. **The rows and their order are unchanged.** The split is a change of statements, not of results; every verb merges its chunks as it merges them today.
4. **Nothing changes for a call with a few roots.** A call under one chunk of arms may keep the form it has, where that form does not walk the store; whether a call of a few file roots walks it today was not read.

## Tests

- A counted test on both engines: over a store ten times the size, a listed `search`, a listed `grep` and a listed `glob` each visit the same number of rows, read from the engine's own count of rows visited or from its plan, never from a clock.
- The engine test of the list spec, `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list`, tightens for lists of files: 1,000 more listed files cost no more statements, on both engines.
- A list of 1,000 files and 400 directories still answers the same rows as the same roots typed one call at a time.

## Scope

In: how the database backend reads roots that are files, for `glob`, `grep` and `search`. Out: the memory backend, `traverse`, and the wide scoring of a long list by `search`, which has [a spec of its own](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md).

## Not checked

- The counts were not measured on Postgres, and the Postgres plan of a chunk statement was not read.
- Where the split is made was not read: the three verbs may share one builder or hold one each. Whether a call already knows the kind of each root, or must read it, was not read either.
- Whether a membership of 32,668 paths plans as well as 163 statements of 200 arms on Postgres was not measured.

## One line

A listed file is read with `path IN`, a chunk of 32,668 at a time and by its path, so a list costs what it names and not what the store holds; only a directory costs an arm of the `OR`.
