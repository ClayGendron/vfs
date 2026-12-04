# A SQLite file whose text is not UTF-8 is refused at first touch

A draft, written on 2026-12-04. It is not reviewed, and nothing is built. It was checked against `dev` at `bd9bc4d1`, with the byte-slice builders of [unit 178-1](../2026-11-25-the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect/spec.md) on its branch. It is the spec that unit's Scope says is owed.

## The outcome wanted

Opening a SQLite file whose text encoding is UTF-16 answers one classified refusal at first touch that names the encoding, before any verb runs. Today such a file is served and some verbs answer wrong without an error.

## Builds on

- The `content_bytes` profile fact, built on `dev` (`src/vfs/storage/backends/database/dialects.py:157-164`, `:390`), used by grep at `src/vfs/storage/backends/database/reads.py:799` and by search at `src/vfs/storage/backends/database/search.py:785`.
- The `blob_cast` form of `body_slice`, built on the branch `the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect` (`src/vfs/storage/backends/database/slices.py`).
- First touch, which runs the profile's `file_settings` (`src/vfs/storage/backends/database/engine.py:445-447`).

## What the code does today

- No code under `src/vfs` reads `PRAGMA encoding` (READ, a search of `src/vfs`).
- On a SQLite file created with `PRAGMA encoding = 'UTF-16le'`, `SQLiteStorage` wrote `"aé needle\n"` with success, read it back whole and right, answered `grep` for `needle` with success and no match, and a `blob_cast` slice of `(0, 4)` answered `b'a\x00\xe9\x00'`, UTF-16 bytes (EXECUTED on SQLite 3.53.1, 2026-12-04).
- A database vfs creates is UTF-8, SQLite's default; the encoding of a file is fixed once its first table exists.

## The problem

Grep, search and the byte slice cast text to bytes and read the bytes as UTF-8. On a UTF-16 file those bytes are UTF-16, so grep finds nothing and answers success, and a slice returns bytes that `size_bytes` does not count. The failure is silent, which is worse than a refusal.

## Decisions

1. **First touch reads `PRAGMA encoding` on SQLite and refuses any value but `UTF-8`.** The refusal is a classified `Result` error at first touch, never an exception. Reason: one check covers grep, search, the checked read and the slice together, and a file's encoding cannot change after its first table.
2. **The check is one statement per first touch.** It rides the first-touch path, not any verb call, so it costs nothing per call.

## Tests

- `tests/storage/database/test_engine.py::test_a_utf16_sqlite_file_is_refused_at_first_touch`: a file created `UTF-16le` answers one refusal naming the encoding, and no verb runs.
- `tests/storage/database/test_engine.py::test_a_utf8_sqlite_file_passes_the_encoding_check`: a fresh file passes, and the check is one recorded statement.

## Scope

In: the first-touch check in `src/vfs/storage/backends/database/engine.py` and its two tests. Out: transcoding a UTF-16 file, which vfs does not offer.

## Not checked

- Which `ErrorKind` the refusal carries; the build reads the kinds first touch already answers and takes the nearest.
- A file whose encoding is `UTF-16be`; the same rule covers it.

## Choices to confirm

1. **Refuse, or serve without `content_bytes` and `body_slice`?** Serving would keep the file usable at the cost of a second, unmeasured profile. Taken: refuse, because it is additive and cheaper to reverse.

## One line

A SQLite file whose text is not UTF-8 is refused at first touch, so grep, search and the byte slice never read UTF-16 bytes as UTF-8.
