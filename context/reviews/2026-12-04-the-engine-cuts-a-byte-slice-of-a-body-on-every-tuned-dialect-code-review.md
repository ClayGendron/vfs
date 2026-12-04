# Code review of The engine cuts a byte slice of a body on every tuned dialect

The reviewer is an agent (Claude, model `claude-opus-5-5`), a fresh sub-agent of the author's session; not the author: it wrote no line of the change, its spec, its tests or its commit messages. Reviewed: `bd9bc4d1..3a197a64`, 3 commits, subjects under Scope, for [the spec](../../agents/2026-11-25-the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect/spec.md), read with [its spec review](../../agents/2026-11-25-the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect/reviews/2026-12-04-spec-review.md), whose review, amendment and signature were the builder's own, so its decisions were read with the same doubt as the code. Given: the spec, the diff, the standards, `AGENTS.md` and the tree; not given: the author's summary, transcript, reasoning or expected verdict. Re-ran: `tests/storage/database/test_slices.py` and `tests/storage/database/test_dialects.py::TestDialectPolicy` on SQLite and on Postgres 19 (`localhost:54320`), 57 passed; `ruff check`, `ruff format --check` and `ty check` on the four touched Python files, all clean; scratch probes `p1.py` (exactness, SQLite and Postgres 19), `p2.py` (a LATIN1 database on Postgres 16 and a SQL_ASCII database on Postgres 15, each created and dropped), `p3.py` (blocks read by a text slice on Postgres 19 and 16); seven mutants. `scripts/ci.sh` and the whole suite were not run, by the brief: CI runs the gate. Method: one reviewer, the lenses in order; the security lens in guidance mode. Box: 35 minutes; kept.

Labels: EXECUTED means run in this review; READ means the file cited was read; INFERRED means reasoning.

## Scope

- `f714b3ee` Review the byte-slice spec and amend it to the tree and Postgres 19
- `61cf0043` The engine cuts a byte slice of a body on SQLite and Postgres
- `3a197a64` Draft a spec to refuse a SQLite file whose text is not UTF-8
- `git diff --stat bd9bc4d1..3a197a64`: 7 files, 631 insertions, 26 deletions. New: `src/vfs/storage/backends/database/slices.py` (114 lines), `tests/storage/database/test_slices.py` (322), the spec review, the draft spec. Changed: `src/vfs/storage/backends/database/dialects.py` (+11), `tests/storage/database/test_dialects.py` (+10), the spec.
- No drift: `git status --porcelain` was empty at `3a197a64` before and after every mutant (EXECUTED).

## Acceptance criteria against evidence

- "`test_each_tuned_profile_declares_its_body_slice_and_the_floor_none`": met, EXECUTED, `tests/storage/database/test_dialects.py::TestDialectPolicy::test_each_tuned_profile_declares_its_body_slice_and_the_floor_none` passes.
- "every profile in `PROFILES` that declares `blob_cast` declares `content_bytes`": met, EXECUTED, `::test_a_blob_cast_slice_rests_on_the_content_bytes_fact` passes.
- "`test_each_form_renders_its_spelling[sqlite|postgresql]`": met, EXECUTED; a mutant that drops the character prefix is killed by its fragment (READ).
- "two slices of different ranges compile to equal text; the bind counts are 2 for `data` on both, and 2 and 3 for `content`": met, EXECUTED, `::test_the_statement_text_never_changes_with_the_range`.
- "`slices.SQL_INT_MAX == vfs.params.INT_CEILING`": met, EXECUTED, `::test_the_ceiling_is_the_params_ceiling`.
- "six pairs bind the `end`, `start` and `count` decision 5 gives": met, EXECUTED, `::test_every_bound_number_fits_a_postgres_integer`; no pair has an offset past `SQL_INT_MAX`, and a mutant there survives (H1).
- "every `(offset, length)` with both from 0 to 80 ... each value equals `raw[offset:offset + length]`, and the recorded statements that select a slice number 81": met, EXECUTED on SQLite and Postgres 19, `::test_every_slice_of_a_mixed_body_is_its_exact_bytes`.
- "offset at and past the end, `length == 0`, negatives, `SQL_INT_MAX` pairs ... a row with no body answers `None`": met, EXECUTED, `::test_an_empty_slice_is_empty_bytes_and_no_body_is_null`.
- "every slice is `None` on SQLite and `b\"\"` on the Postgres leg, and both keys are present": met, EXECUTED, `::test_a_present_empty_body_answers_what_its_engine_answers`.
- "its recorded binds number the chunk plus 8 on SQLite and plus 10 on Postgres": met, EXECUTED, `::test_a_full_membership_chunk_has_room_for_the_slice_binds`.
- "one statement slicing 65,536 bytes at offset 1,000,003 from each returns two values of exactly 65,536 bytes": met, EXECUTED, `::test_a_slice_of_a_large_body_returns_only_its_bytes` (slow).
- "the slice's blocks read, times 10, are fewer than the whole value's": met, EXECUTED, `::test_a_data_slice_reads_only_the_chunks_it_covers_on_postgres`; the test is a count and is honest: a mutant that cuts from `decode(encode(data, 'hex'), 'hex')`, exact but whole, fails it at 535 blocks against 535.
- The outcome, "every slice of a mixed 1- to 4-byte-character body equals Python's `body.encode()[offset:offset + length]`, in one statement": met, EXECUTED, and beyond the tests: `p1.py` cut five bodies (combining marks, 2-, 3- and 4-byte characters, ASCII, one byte, and on SQLite a body holding NUL) at every byte boundary plus every pair of `0, 1, 2**31 - 2, 2**31 - 1, 2**31, 2**32, 2**63, 2**63 + 7, -1, -2**63`, 17,164 values on SQLite and 16,836 on Postgres 19, with no mismatch and no error; invalid UTF-8 stored as SQLite TEXT came back as stored (`b'af\xff'` and so on).

## Findings, most severe first

- H1 (tests, survived mutant) No test cuts at an offset past `SQL_INT_MAX`, `tests/storage/database/test_slices.py:93`-`101` and `:136`: with `start = min(offset, end)` at `src/vfs/storage/backends/database/slices.py:107` mutated to `start = offset`, all 22 tests of the file pass on SQLite and Postgres 19 (EXECUTED). Under that mutant `offset = 2**40, length = 5` binds a start of 2**40 + 1 and a negative count, which Postgres's `integer` refuses at the driver and SQLite's `substr` reads backwards from (INFERRED); the code as built answers `b''` there on both engines (EXECUTED, `p1.py`). Fix: add `(2**40, 5, (1, 0, 0))` and `(2**63, 5, (1, 0, 0))` to the parameters of `test_every_bound_number_fits_a_postgres_integer`, and `(2**40, 5)` and `(2**63, SQL_INT_MAX)` to the `pairs` of `test_an_empty_slice_is_empty_bytes_and_no_body_is_null`, whose assertion already compares with `_python_slice`.
- M1 (contract, breach; adversarial, wrong answer outside the supported shape) On a Postgres database whose server encoding is `SQL_ASCII`, `content_slice` raises `invalid byte sequence for encoding "UTF8": 0xc3` for any window whose end falls inside a multi-byte character, `src/vfs/storage/backends/database/slices.py:85`-`86`: there `substr` counts bytes, so the prefix ends mid-character, and `convert_to(..., 'UTF8')` validates it. EXECUTED (`p2.py`, Postgres 15, a database created `SQL_ASCII` and dropped). In a `LATIN1` database every one of 3,364 slices was exact (EXECUTED, Postgres 16). Spec decision 3 says the bytes "are UTF-8 on any Postgres database", and nothing under `src/vfs` reads or checks `server_encoding` (READ, a search for `server_encoding`, `SQL_ASCII`, `client_encoding` finds nothing). Closes: either a sentence in the `body_slice` paragraph of `DialectProfile` and in `content_slice`'s docstring, "The `convert_to` form assumes a server encoding other than `SQL_ASCII`, where a window ending inside a character raises", plus a spec of its own that refuses a `SQL_ASCII` Postgres database at first touch beside the SQLite UTF-16 refusal; or a Disposition line that rules `SQL_ASCII` unsupported and moves the spec's "Not checked" line on non-UTF8 databases to this finding's evidence.
- M2 (contract, breach) A builder handed the floor's `None`, or any form but `"blob_cast"`, builds SQL silently, `src/vfs/storage/backends/database/slices.py:62`-`64` and `:80`-`86`: `content_slice` sends every other value to the `convert_to` branch, and `data_slice` never reads `form`. EXECUTED: with `form=profile_for("duckdb").body_slice`, which is `None`, both compile on the SQLite dialect, the content slice as `substr(convert_to(substr(vfs_content.content, 1, ?), 'UTF8'), ?, ?)`, which fails only at execution, and `form="Blob_cast"` does the same. The gate the spec names is the type checker alone, and nothing pins that `ty` refuses an unnarrowed profile. Closes: an exhaustive branch, `if form == "blob_cast": ... elif form == "convert_to": ... else: assert_never(form)` (from `typing`, a call that raises under `-O`, not an `assert` statement), and the same check of `form` in `data_slice`; and a test `test_a_builder_refuses_a_form_it_does_not_know` asserting `pytest.raises(AssertionError)` for each builder called with `form=None` (cast past the type checker).
- L1 (scale, growth) The fixed-bind room is spent by slice count, and only the module docstring's per-slice counts say so, `src/vfs/storage/backends/database/slices.py:16`-`18`: `membership_budget` holds back 32 binds, so a statement over a full chunk holds at most ten content slices on Postgres and sixteen on SQLite (READ `dialects.py:550`, `:563`; INFERRED). No caller exists, so nothing fails today. Fix text, appended to that docstring paragraph: "A statement over a full membership chunk has 32 binds to spend beside its keys, so it holds at most ten ``content`` slices on Postgres."

## Lenses

### Contract

Register: the module docstring and the two function docstrings of `slices.py`, the `body_slice` paragraph of `DialectProfile`, spec decisions 1 to 11 and its Tests section, the three commit subjects (READ). Checked and clean: the window arithmetic of decision 5 against the code line by line, and by execution across offsets and lengths up to 2**63 + 7 and down to -2**63 on both engines (EXECUTED, `p1.py`); decision 7's text stability and bind counts (EXECUTED); decision 11's empty-body answers on both engines (EXECUTED); the docstring's engine-side reads: on Postgres 16 an uncompressed 3,000,000-byte text body read 7 blocks for a 4,096-byte slice at offset 0 and 383, the whole value, at offsets 1,500,000 and 2,900,000, and on Postgres 19 an `lz4` value read 12 blocks, the whole compressed value, for every slice and for `md5` (EXECUTED, `p3.py`), as the module docstring says; the docstring's claim that `data` reads only its chunks (EXECUTED by the block test and its mutant). The commit subject "on SQLite and Postgres" holds. Not reached: the `pglz`-compressed text path, which was not measured, and Postgres 17 and 18.

### Scale

Every number is a bind; no statement grows with batch size; the slice adds 2 or 3 constant binds per statement, inside the 32 held back (EXECUTED by the full-chunk test at the chunk plus 8 and plus 10). Nothing fetches the whole body to the client on either engine (EXECUTED, the 4 MiB test returns 65,536 bytes). Inside Postgres a deep text slice reads the whole value, uncompressed or under `lz4`, as stated (EXECUTED, `p3.py`); SQLite loads the whole value in process, carried from the spec and not measured here. The growth with slice count is L1. Not reached: SQLite page counts.

### Tests

Mutants, each applied to `slices.py` after a backup to the scratch directory, run against `tests/storage/database/test_slices.py` on SQLite and Postgres 19, restored by `cp` and checked by `cmp` (EXECUTED): the `data` start and count swapped, killed (9 failed); the start passed 0-based, killed (12 failed); the prefix bound by `count` in place of `end`, killed (5 failed); the `content` count one too long, killed (14 failed); the empty-slice rule removed, killed (3 failed, a driver error past `integer`); the `data` slice cut from a whole-value copy, killed by the block test (535 against 535); the start left unclamped past the ceiling, survived (H1). The 1-based offset passed through is the 0-based mutant's mirror and is killed by the same bind test (READ). The tests count binds, statements and blocks, never time (READ). Not reached: a mutant on `test_dialects.py`.

### Ownership

Layer map: `vfs.storage.backends.database.slices` on the adapter's rung beside `dialects`, imported by no module yet; adds no import outside SQLAlchemy and `typing` to any rung; ladder unchanged.

Size: `src/vfs/storage/backends/database/dialects.py` 940 to 951, `src/vfs/storage/backends/database/slices.py` 0 to 114; allowlist unchanged.

The module owns SQL expressions only, and the profile owns the spelling choice, as `range_source` does (READ). `_python_slice` in the test restates the clamp of `_window` as the oracle; that is the test's job, not duplication. The new field is justified against "keep profiles lightweight": SQLAlchemy has no "UTF-8 bytes of a text column", and `cast(content, LargeBinary)` on Postgres parses escapes (READ, spec; INFERRED). The `blob_cast` value overlaps the existing `content_bytes` fact, and the consistency test pins the overlap (READ). Clean otherwise.

### Adversarial

Attacks run: every byte boundary of bodies with combining marks and 2-, 3- and 4-byte characters; NUL inside SQLite text; invalid UTF-8 as SQLite TEXT; offsets and lengths at and beyond 2**31 - 1 and 2**63, and negative to -2**63; a LATIN1 and a SQL_ASCII Postgres database; the floor's `None` form (EXECUTED, `p1.py`, `p2.py`, inline compile). Found: M1 and M2. The draft spec [a SQLite file whose text is not UTF-8 is refused at first touch](../../agents/2026-12-04-a-sqlite-file-whose-text-is-not-utf-8-is-refused-at-first-touch/spec.md) adds nothing beyond a first-touch refusal of a UTF-16 SQLite file except naming the `blob_cast` slice among what it protects; it could carry M1's `SQL_ASCII` refusal as its Postgres half. Not reached: a SQLite file created UTF-16, which the draft covers.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries: the SQL builder (a caller's offset and length reach a statement) and resource exhaustion (a range sized to the whole body). Blocks read: Injection; Resource and file handling. Records: injection `rejected`, every number is an `Integer` bind and the only literals rendered are the constants `1` and `'UTF8'` (EXECUTED, compiled text shows `?` and `$n::INTEGER`); oversized numbers `rejected`, clamped to `[0, 2**31 - 1]` before binding, and a Python integer past 64 bits never reaches the driver (EXECUTED); whole-body transfer `rejected`, only the slice leaves the database (EXECUTED). No confirmed record.

## Standards checks

- *Tests first*: not reproduced.
- *The constitution*: no verb, primitive or public name is touched; nothing to judge beyond the profile.
- *The production posture*: never assumes SQLite (both engines tuned, the floor declares none); no statement grows with batch size; the budget is the profile's reserve; no designed cap, `SQL_INT_MAX` is Postgres's `integer`; no numpy.
- *The patterns standard*: no exception for a bad range, which is a later unit's classified refusal; M2 asks for a raise on a programming error at construction, which the standard allows.
- *Tooling*: `ruff check`, `ruff format --check` and `ty` clean on the touched files (EXECUTED); no `assert` in `src/`; imports at the top; no comment longer than two lines; no spec, unit or decision number in the code or docstrings (READ).

## Disposition

Awaits the author.

## Verdict

Does not land yet: H1, a missing pin of an offset past the ceiling (the unclamped-start mutant survives); M1, a SQL_ASCII Postgres database raises on a text slice, closed by a stated assumption and a refusal spec or a Disposition ruling; M2, a builder builds SQL for a form it does not know, closed by an exhaustive branch and its test.
