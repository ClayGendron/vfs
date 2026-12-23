# Conflicts of each merge, in the recommended order

Simulated with `git merge-tree` on the final heads. Every step starts from the finished result of the step before it, so the lists are the ones git will give, as long as no head moves.

`resolved/<pull request>/` holds the finished text of every file named below and of every file with a silent change. Each can be copied over the conflicted file. The steps for #142 and #143 were taken back out of the trial, not merged by hand twice; at both, `ruff check`, `ruff format --check` and `ty check` are at zero. #142's step also ran the database tests: SQLite passed, and Postgres passed but for one test that failed once in four runs (end of `faults.md`). It ran on the trial's extension, not one built at that step. #143's step ran no tests.

## How the squashes are joined

A squash hides its history, so a branch above it conflicts with its own lower half unless the two are joined first. A plain merge of `dev` into #138 after #137's squash gives 12 conflicts; joined, it gives none. For a lower branch L and the branch U above it:

1. L holds `origin/dev`, then is squashed to `dev`.
2. In U, merge L's final branch.
3. Check that `git diff --quiet <L's head> origin/dev` succeeds. If it does not, stop: step 4 would lose a change.
4. In U, `git merge -s ours origin/dev`, then set U's base to `dev`.

## The merges

| Pull request | Merge | Conflicts |
|---|---|---|
| #136 | `dev` | none |
| #141 | `dev` | none |
| #137 | `dev` | none |
| #138 | #137's branch, then the join | none |
| #139 | #138's branch, then the join | none |
| #142, holding #146 | `dev` | 19 files, 3 more changed in silence |
| #143 | #142's branch, then the join | 3 files |
| #144 | #143's branch, then the join | none |
| #147 | #144's branch, then the join | none |
| #140 | #139's branch and the join with `dev` as it stood after #139, then `dev` | none, then 10 files and 2 changed in silence |

#146 needs no merge: #142's branch contains it.

### #142 onto `dev`

`dev` is the side that holds the performance work.

| File | Rule |
|---|---|
| `conftest.py` | `dev`'s file whole (#141). Afterwards `grep -n "_keep_kernels\|_KERNELS"` prints nothing. `vfs-program` is not added to `PROCESS_POOL_PREFIXES`. |
| `tests/conftest.py` | No conflict; the merged file stands. |
| `pyproject.toml` | Both bounds, `sqlalchemy[asyncio]>=2.0.46,<2.1`, and one comment of two lines with both reasons. |
| `uv.lock` | Take either side, then `uv lock`. SQLAlchemy stays at 2.0.52. The file is not under `resolved/`. |
| `crates/vfs-core/src/python.rs`, `src/vfs/native.py` | Protocol 24, the branch's. |
| `src/vfs/models/rows.py` | Schema 43, the branch's; both sets of index names and types. |
| `src/vfs/paths.py` | One docstring: both lists of helpers. |
| `src/vfs/storage/backends/database/descent.py` | Fault L2: `_newest_id` takes a `FromClause` and caches for a `Table` alone. |
| `src/vfs/storage/backends/database/listings.py` | The branch's structure, where the trash has a reader of its own. The live page uses `dev`'s `children_with_roads`, and roads come from `_roads_among`. The `trashed` arguments go. |
| `src/vfs/storage/backends/database/reads.py` | `dev`'s `parent_id` term first, then the branch's name terms. `ARM_FIXED_BINDS` is 9. |
| `src/vfs/storage/backends/database/rights.py` | Both sets of imports, constants, methods and docstrings. The tool cap stands before the cache is filled. Faults H1 and L1. |
| `src/vfs/storage/backends/database/traverse.py` | Both sets of fields. `dev`'s hop of two arms calls the branch's hop statement, so its rule on `/.vfs` holds. |
| `src/vfs/storage/grants.py` | Both docstrings; fault H1. |
| `tests/models/test_rows.py`, `tests/storage/database/test_versions.py`, `tests/support/cursor_contract.py`, `tests/test_native.py` | 43 and 24. In `test_native.py` also `dev`'s line on `hash_embedding`. |
| `tests/storage/database/test_rights.py` | Both blocks of tests; `Severity` and `Rungs` are both imported. |
| `tests/storage/test_conformance.py` | Both sets of imports. |

Changed with no conflict: `tests/storage/database/test_grants_read.py` (H1's tests), `tests/storage/database/test_trash.py` (L1's selector), `tests/base/test_exec_scripts.py` (T1's count).

### #143 onto #142

| File | Rule |
|---|---|
| `tests/test_native.py` | Protocol 25, and the line on `hash_embedding`. |
| `tests/storage/test_conformance.py` | Both sets of imports. |
| `tests/storage/database/test_rights.py` | Both blocks of tests, and the wider import lines (`HOLDS`, `RUNGS_AT`, `Rungs`, `Severity`, `classified`). |

`python.rs`, `native.py`, `rows.py` and the other pins take the branch's 44 and 25 with no conflict.

### #140 onto `dev`

| File | Rule |
|---|---|
| `crates/vfs-core/src/python.rs`, `src/vfs/native.py`, `tests/test_native.py` | Protocol **26**, neither side's. |
| `src/vfs/models/rows.py`, `tests/models/test_rows.py`, `tests/storage/database/test_versions.py`, `tests/support/cursor_contract.py` | Schema **45**, neither side's. The index format stays 5. |
| `src/vfs/base.py` | `dev`'s fan-out call, with its `patterns`, inside the branch's `with merging_mounts():`. |
| `src/vfs/storage/backends/database/backend.py` | Both imports: `RUNGS_AT` and `sends_statistics`. |
| `tests/storage/database/test_grants_read.py` | Both sides' tests. |

Changed with no conflict: `src/vfs/storage/backends/database/engine.py` and `tests/storage/database/test_closing.py` (fault M1).

After this merge every file under `resolved/140/` equals the merged file of the same path. The trial branch itself was local and is not kept. The Rust extension is rebuilt after #142, #143 and #140, since each changes the protocol number.
