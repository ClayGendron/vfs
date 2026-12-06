# A root that is a file is read by membership

A short spec, written on 2026-12-06 and not reviewed. Nothing is built. Checked against `dev` at `e975f5cf` with [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md) applied. It records a cost the build of that spec measured and did not change.

## The outcome wanted

`search`, `grep` and `glob` over a list of 10,000 files issue the statements one membership chunk costs, a few in all, where today they issue 50 to 100. The answer is the same rows in the same order.

## What the code does today

EXECUTED on 2026-12-06 on SQLite, through the shell, over lists of 2,000, 4,000 and 6,000 file paths with `--files-from`:

| Program | 2,000 | 4,000 | 6,000 | More for each 1,000 paths |
|---|---|---|---|---|
| `search refund` | 39 | 55 | 75 | 8 to 10 |
| `grep -l refund` | 38 | 58 | 78 | 10 |
| `glob 'f*'` | 21 | 31 | 41 | 5 |
| `traverse -n 5 outbound` | 13 | 13 | 13 | 0 |

READ: the storage reads the roots of a call as the arms of one `OR`, each arm a root and everything beneath it, 200 arms to a statement (`_PATTERN_ARM_CEILING` and `arms_within`, `src/vfs/storage/backends/database/dialects.py:686`, `:700`). The ceiling is a measured one, and it clears SQLite's expression depth of 1,000. EXECUTED: of the 35 statements of one `glob` over 4,000 listed files, 20 carried 1,201 binds each, which is 200 roots a statement, and one carried 4,002, so the call already holds every root in one statement; what that statement reads was not read. The counts show one statement a chunk for `glob` and two for `search` and `grep`. `traverse` takes its starts as rows and is not affected.

## The problem

A list of files is the common case of a step: `grep -l`, `search` and `glob -t f` print files. Each file root is one arm of an `OR` that also tests "beneath it", which is never true for a file. At the reference deployment a step over 10,000 listed files is 50 to 100 round trips where 2 to 4 would do. Each statement is bounded and reads by index, so this is a cost and not a fault: nothing grows with the corpus, and nothing waits on a lock.

## Decisions

1. **A root the call knows to be a file is read by membership of its path.** The roots are split once, by kind: files go into `path IN (...)` chunks of the storage's `membership_budget`, 32,668 keys on both engines, and directories stay arms of the `OR`. Reason: a file has nothing beneath it, so its arm is a membership test written the long way.
2. **The rows and their order are unchanged.** The split is a change of statements, not of results; every verb merges its chunks as it merges them today.
3. **Nothing changes for a call with a few roots.** A call under one chunk of arms may keep the form it has.

## Tests

- The engine test of the list spec, `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list`, tightens for lists of files: 1,000 more listed files cost no more statements, on both engines.
- A list of 1,000 files and 400 directories still answers the same rows as the same roots typed one call at a time.

## Scope

In: how the database backend reads roots that are files, for `glob`, `grep` and `search`. Out: the memory backend, `traverse`, and the wide scoring of a long list by `search`, which has [a spec of its own](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md).

## Not checked

- The counts were not measured on Postgres.
- Where the split is made was not read: the three verbs may share one builder or hold one each. Whether a call already knows the kind of each root, or must read it, was not read either.
- Whether a membership of 32,668 paths plans as well as 163 statements of 200 arms on Postgres was not measured.

## One line

A listed file is read with `path IN`, a chunk of 32,668 at a time, and only a directory costs an arm of the `OR`.
