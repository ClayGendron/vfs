# The bulk-insert path has a module of its own

A draft, written on 2026-12-04. The facts were read or run on `dev` at `bd9bc4d1` and on the three branches named below at their heads that day. It is not reviewed, and nothing is built. It serves no roadmap story: it is a preparatory move, with no change of behaviour, that frees room in `dialects.py` for the work in flight.

## The outcome wanted

`bulk_insert` and everything only it uses live in `src/vfs/storage/backends/database/bulk.py`. `dialects.py` keeps the per-dialect policy and the helpers the rest of the adapter shares, and drops from 940 lines to 818; `bulk.py` holds 167. Every bulk insert sends the same statements, with the same parameters, in the same order, as before. The four pieces of work in flight that grow `dialects.py` can then all land under the module ceiling, in any order.

## Builds on

- `src/vfs/storage/backends/database/dialects.py` at `bd9bc4d1`, its "Bulk inserts" section (`:649-729`) and the three bulk helpers under "Internal helpers" (`:900-940`).
- The module ceiling: `MODULE_LINE_CEILING = 1000` (`tests/lint/test_code_shape.py:83`), held by `test_a_listed_module_never_grows_and_an_unlisted_one_stays_under_the_ceiling` (`:502`). `dialects.py` has no entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:27-33`).
- The layer ladder (`tests/lint/test_code_shape.py:50`): a module under `vfs.storage.backends` belongs to that unit, so a new module of the adapter needs no rung of its own.
- [The bulk-insert path follows the driver on the connection](../2026-11-25-the-bulk-insert-path-follows-the-driver-on-the-connection/spec.md), specified on `dev` and not built, with a review on the branch `the-bulk-insert-path-follows-the-driver-on-the-connection`. Once this move lands, its edits to the bulk path are edits to `bulk.py`.

## What the code does today

Each was run with `wc -l` on the file as each branch holds it.

- **`dialects.py` holds 940 lines on `dev`.** The ceiling is 1,000.
- **Three branches in flight grow it, none touching the bulk section.** `first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal` holds 971 (31 more), `a-commit-whose-connection-drops-answers-in-doubt` holds 962 (22 more), and `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` holds 964 (24 more). Their hunks sit in `DialectProfile`, the `POSTGRESQL` profile, the module docstring, the classifiers and the chunking helpers.
- **The bulk-insert spec adds about 18 more when built.** Together that is about 1,035 lines, so whichever lands last fails the lint.
- **The bulk path is one concern of about 125 lines.** `_BulkStatement`, `_COPY_PROLOGUE`, `_SQLSTATE_INTEGRITY_CLASS`, `_BulkKey`, `_BULK_STATEMENTS` and `bulk_insert` (`dialects.py:649-729`), and `_bulk_statement`, `_wrap_driver_error` and `_bulk_values` (`:900-940`). No other code in `dialects.py` reads any of them.
- **Its callers are ten modules.** `writes.py`, `topology.py`, `indexing.py`, `lexical.py`, `segments.py`, `edges.py`, `signals.py`, `render.py` and `versions.py` under the adapter, and `src/vfs/kernel_store/store.py`. In `tests/`, `test_dialects.py`, `test_races.py` and `tests/storage/test_conformance.py` import or reach it.

## Decisions

1. **What moves.** The nine names above, unchanged: same names, same bodies, same docstrings and comments. They are the bulk path and nothing else uses them.
2. **What stays, and why.** `bulk_insert` reads five things that stay in `dialects.py`, each because code outside the bulk path uses it too. `profile_for` resolves every profile. `chunked` and `rows_per_statement` page every multi-row statement of the adapter. `BulkInsertMode` types the `DialectProfile.bulk_insert` field, which is profile policy and stays with the profile. `_sqlstate_of` reads the SQLSTATE for every classifier in `dialects.py`.
3. **`_sqlstate_of` is imported under its private name.** Making it public would rename a helper the first-touch branch calls in its new `is_missing_schema`, and so turn a move into a conflict on that branch. A private name imported across the adapter has precedent: `_under_meta_root` from `vfs.paths` (`src/vfs/storage/backends/database/scope.py:32`).
4. **`upsert_constructor` stays.** It builds the `ON CONFLICT` insert that create arbitration needs (`writes.py:639`, `src/vfs/kernel_store/store.py:309`), it learns rows back, and the bulk path never calls it. It belongs to the profile's `arbitration` policy, not to the bulk path.
5. **`BLOB_PAGE_BYTES` stays.** `maintenance.py` pages its reads by it, and `bulk_insert` never reads it.
6. **The dependency points one way.** `bulk.py` imports from `dialects.py`; `dialects.py` does not import `bulk.py`. There is no cycle and no function-local import.
7. **Nothing is re-exported from `dialects.py`.** There is no legacy to protect, so every importer names `bulk.py`.
8. **`bulk.py` is laid out by the file-organization rule.** A new module docstring saying what the path does and its three modes, taken from the existing docstrings; the imports; the constants and shared types; the public `bulk_insert` under a "Bulk inserts" banner; the three private helpers under a trailing "Internal helpers" banner.
9. **`dialects.py`'s module docstring is left as it is.** It lists the policies the module declares, not the bulk path, so it stays true; leaving it untouched also keeps clear of the in-doubt branch's edit to it.
10. **The tests that pin the bulk path move to `tests/storage/database/test_bulk.py`.** The test files there mirror the adapter's modules one to one. The section "Bulk inserts" of `test_dialects.py`, its five helpers and the classes `TestBulkInsert` and `TestBulkStatementCache`, moves whole. `TestUpsertConstructor` stays, with the function it pins.
11. **Only what names the module changes in a moved test.** `_pin_mode` patches `profile_for` where `bulk_insert` now looks it up, `bulk`, and `dialects._bulk_statement` and `dialects._BULK_STATEMENTS` read `bulk.`. No assertion changes.

## Tests

No test is added and no assertion is edited. The proof that nothing changed is the moved tests passing as they stand, and the whole suite on SQLite and on the Postgres leg. A counted check, `probes/p01_statements_a_write_sends.py`, run with the build and not kept as a test, compares the statements a one-file write and a 200-file write send, on SQLite and on Postgres, before and after the move: the same statement texts, executemany flags and parameter counts, in the same order, and on Postgres the same `COPY` calls with the same record counts.

## Scope

In: `src/vfs/storage/backends/database/bulk.py` (new) and `dialects.py`; the importers `writes.py`, `topology.py`, `indexing.py`, `lexical.py`, `segments.py`, `edges.py`, `signals.py`, `render.py`, `versions.py` and `src/vfs/kernel_store/store.py`; `tests/storage/database/test_bulk.py` (new), `test_dialects.py`, `test_races.py` and `tests/storage/test_conformance.py`.

Out: any change to the bulk path's behaviour, which the bulk-insert spec owns. The rows of `context/standards/mutant-ledger.md` (B1 to B8) and the line citations of `context/standards/how-we-code.md` that name `dialects.py`: `context/` takes no new work, and those citations already point at moved lines.

## Not checked

- The build of the bulk-insert spec, whose 18 lines are its estimate, not a measurement.
- Any interpreter but 3.13, and any Postgres version but 19.

## One line

The bulk-insert path moves unchanged from `dialects.py` to a module of its own, `bulk.py`, so the four pieces of work in flight that grow `dialects.py` all fit under the 1,000-line ceiling.
