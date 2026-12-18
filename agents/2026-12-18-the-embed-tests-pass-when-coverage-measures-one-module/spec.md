# The embed tests pass when coverage measures one module

A draft, written on 2026-12-18 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a finding of the code review of the rebuilt traversal change (the review record under `reviews/` in the work directory `agents/2026-12-16-google-drive-scale-performance/` on the open branch `perf/arch-2-recursive-cte-traverse`), which recorded it and did not act on it.

## The outcome wanted

A test run that measures the coverage of one module passes the tests the whole-package run passes. A build that proves one file is fully covered then reads a clean result.

How it is seen: `uv run pytest tests/storage --cov=vfs.storage.backends.database.traverse` reports no failure.

## What the code does today

EXECUTED twice on the base of the change and twice on its head, on Python 3.13 (`reviews/repro/rev139c/cov_run1.txt` and `cov_run2.txt` on the branch above):

- With `--cov=vfs.storage.backends.database.traverse`, two tests fail every time: `tests/storage/database/test_embed.py::TestEmbedDialectPaths::test_a_page_of_vectors_binds_one_vector_to_a_row[postgres-pgvector]` and `[sqlite-pgvector]`. 4,533 tests pass.
- With no `--cov`, or with the gate's whole-package coverage, both pass.
- The failure is an `ImportError`, "cannot load module more than once per process", raised inside numpy's `_core/multiarray.py` when `src/vfs/models/vector.py:50` imports `pgvector.sqlalchemy`. pgvector's Python package imports numpy; vfs does not.
- `vector.py:49-55` catches `ImportError` at that import and records pgvector as absent. The catch is written for a missing optional extra.

## The problem

A single-module coverage run is the quick proof that a changed file is fully covered, and it is what a build on a small machine runs in place of the whole gate. Two failures that are not the change's are then read on every such run, and were reported as unexplained by one build before a review traced them. The second harm is in the source: an import that fails for a reason other than absence is recorded as absence, so a broken pgvector reads as a missing one.

## Decisions

1. **The cause is found before anything is changed.** What imports `vfs.models.vector`, or numpy, a second time under single-module coverage is traced: the order of imports, and whether coverage's module import of the named target is what loads the package twice. Reason: the fix differs if the fault is in the test's setup, in the way the target is named to coverage, or in the source's import.
2. **The catch at `vector.py:49-55` is not widened and not relied on.** If the trace shows the catch hides a real failure, the catch is narrowed to a missing module.

## Tests

- The command under The outcome wanted, run in the gate's environment, reports no failure. It is a check of the build, not a new test in `tests/`, unless the trace finds a fault a test can hold.

## Scope

In: the trace, and whatever it finds in `tests/` setup or at `vector.py:49-55`. Out: removing numpy from the environment, which pgvector's Python package requires.

## Not checked

- Python versions other than 3.13.
- Whether naming the target as a path (`--cov=src/vfs/storage/backends/database/traverse.py`) avoids it.
- Whether other single-module targets fail the same way.

## One line

Two embed tests fail only when coverage is asked for one module, because numpy is then loaded twice through pgvector, and the cause is not yet traced.
