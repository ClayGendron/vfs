# The schema format number is pinned to the tables it names, so two changes cannot share one number

A draft, written on 2026-12-06 from [the stored-answer spec](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md), decision 5, which found the case and leaves it out. It is not reviewed, and nothing is built. Checked against the branch `a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back` at `6854cb86`, whose `src/vfs/models/rows.py` equals `dev`'s at `57c61c88`.

## The outcome wanted

Two changes that each add to the schema and each move `SCHEMA_FORMAT_VERSION` to the same number cannot both reach `dev` with a green tree. The second to merge meets a failing test, or a git conflict, that tells it to take the next number.

## The problem

- First touch writes `SCHEMA_FORMAT_VERSION` into the meta row and refuses any other number with `vfs.unavailable.schema` (`src/vfs/models/rows.py:138`, `src/vfs/storage/backends/database/engine.py:865-873`) (READ). The number is the only thing that tells two schemas apart.
- Three pieces of work move it from 29: the executable bit (branch `a-file-carries-its-executable-bit`, its decision 3, to 30), the stored answer (its decision 5, to the next number on `dev` when it is built, checked again before its merge, expected 31) and the history of rights changes (its spec on `dev`, to "the next number"). Two branches that each change `rows.py:138` from `29` to `30` make the same edit to that line, so git merges them with no conflict, and the merged tree names two different schemas 30. A database provisioned by a build that holds only one of them is then read by the other as its own, and fails at the first statement that touches a missing table or column, not at first touch.
- The tests that read the number, `tests/models/test_rows.py:222-224` and `tests/support/cursor_contract.py:150`, compare it to a literal, which both branches also change the same way (READ).

## Decisions

1. **`rows.py` declares `SCHEMA_FORMAT_DIGEST`, beside `SCHEMA_FORMAT_VERSION`: the first 16 hex characters of the SHA-256 of the DDL of every table and index `build_vfs_tables` makes, compiled for SQLite and for Postgres.** The DDL is `CreateTable` and `CreateIndex` of each object, in the sorted order of the metadata, compiled with each dialect, joined with newlines, with no schema and the default embedding configuration. Reason: a schema change changes the DDL, so the digest moves with it.
2. **`tests/models/test_rows.py::test_the_schema_format_digest_names_its_tables` computes the digest and compares it to `SCHEMA_FORMAT_DIGEST`; a change to the tables that does not change the literal fails it, and its message says to move `SCHEMA_FORMAT_VERSION` and the digest together.** Reason: two branches that change the tables differently write different digests on the same line beside the same number, so git reports a conflict there, and the one resolving it takes the next number.
3. **The digest is not stored in the database.** First touch keeps comparing the number alone. Reason: the guard is for the tree, and pre-release databases are re-provisioned.

## Tests

- `tests/models/test_rows.py::test_the_schema_format_digest_names_its_tables`: equal on the tree as it is; a copy of the metadata with one added column gives another digest.

## Scope

In: `src/vfs/models/rows.py` (the constant), `tests/models/test_rows.py`. One pull request. It may land before or after the three changes above; each that lands after it moves the digest with its number. The case it closes that no other check does is the executable-bit change landing after the stored-answer change: that branch moves 29 to 30 with no check of its own, and the stored-answer change's pull request can only tell it so.

Out: storing the digest, any migration.

## Not checked

The DDL compiled on Postgres without a server was not tried for the pgvector column, which `build_vfs_tables` adds only with a native embedding configuration; decision 1 leaves that configuration out.

## One line

A digest of the tables' DDL sits beside the schema format number, so two changes that take the same number for different tables conflict in git or fail a test instead of merging silently.
