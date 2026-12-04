# Spec review: The engine cuts a byte slice of a body on every tuned dialect

Reviewed: [the spec](../spec.md), at commit `bd9bc4d1` of `dev`, by a reader that did not write it. Read with it: [the two-engine spec](../../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md), [unit 178-2](../../2026-11-25-read-takes-a-byte-range-and-the-row-says-which-slice-it-carries/spec.md) at the decisions this spec quotes, [the key-list spec](../../2026-11-21-a-key-list-is-one-array-bind/spec.md) for its state, story K6 of [the roadmap](../../../context/standards/roadmap.md) at lines 186 to 192, [how we code](../../../context/standards/how-we-code.md) at line 24, [the constitution](../../../context/standards/constitution.md), [AGENTS.md](../../../AGENTS.md), [the review template](../../templates/review.md), and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict; the brief carried questions only. Probes run, from scripts kept outside the repository under the session scratchpad's `slice/` folder: `p01_sqlite.py` on SQLite 3.53.1 (UTF-8), `p02_pg.py` on Postgres 19.0 (server encoding UTF8) in a `probe_` schema it dropped, `p03_render.py` rendering the candidate spellings on the SQLite, psycopg2 and asyncpg dialects, and a read of `default_toast_compression` on Postgres 15.20, 16.16 and 19.0. Every `path:line` the spec cites was read at `bd9bc4d1`. Not reached: Postgres 17 and 18, a Postgres database whose server encoding is not UTF8, and a count of SQLite page reads inside `substr`. The box was 20 minutes; all thirteen steps were reached inside it.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **What do `substr` and `substring` return for bytes and for text at offsets inside, at and past the end, on SQLite and on Postgres 19?** Exactly Python's slice, through the spec's arithmetic. EXECUTED: every one of the 6,561 pairs `(offset, length)` from 0 to 80 over the 78-byte mixed body matched `raw[offset:offset + length]` for both the `data` and the `content` spelling, on SQLite 3.53.1 and on Postgres 19.0; offsets at 78 and past it (500) answer `b''` on both. A plain `substr` of a text column counts characters on both engines (`substr(content, 2, 1)` is `'é'`), which is why the text form must turn the column into bytes first.
2. **A multi-byte character cut in half?** The bytes come back cut, undecoded. EXECUTED: bytes 6 to 8 of the body are `b'\xf0\x9f'`, half of `😀`, on both engines. The builders decode nothing, as decision 3 says.
3. **An absent body; an empty body?** An absent body answers `NULL` on both. A present empty body answers `NULL` on SQLite and `b''` on Postgres. EXECUTED: on SQLite `substr` over `x''` and over `CAST('' AS BLOB)` is `NULL` with `typeof` `null` at `(1, 1)`, `(1, 0)` and `(3, 5)`; on Postgres 19 both forms answer `b''` at `(1, 0, 0)`, `(1, 1, 1)` and `(4, 5, 8)`. This closes the spec's own "Not checked" line on Postgres and matches decision 11's expectation (L2).
4. **On Postgres, is `substring` of an `EXTERNAL`-stored `bytea` a ranged fetch?** Yes. EXECUTED on 19.0 under `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` over a 4,194,304-byte body in an `EXTERNAL` column: `md5(data)` read 535 blocks, a 65,536-byte slice at offset 1,000,003 read 13, and a 4,096-byte slice at 0 read 5. The slice's length was 65,536.
5. **How does the spec get byte offsets for `text` in a UTF-8 database, where `substr` counts characters?** By transcoding a character prefix to bytes and cutting the bytes: `substr(convert_to(substr(content, 1, :end), 'UTF8'), :start, :count)`. A character is at least one byte, so the first `end` bytes lie inside the first `end` characters (INFERRED), and the outer `substr` of a `bytea` counts bytes. EXECUTED: the 6,561 pairs matched on 19.0, a 65,536-byte slice at offset 1,000,003 of `"aé€😀" * 400_000` matched the encoded body there, and the obvious `CAST(text AS bytea)` raises `invalid input syntax for type bytea` on `'a\b'`, as the spec says.
6. **Does the text prefix bound what Postgres fetches?** Only where the text value is stored uncompressed or under `pglz`, and Postgres 19 compresses with `lz4` by default. EXECUTED: `default_toast_compression` is `pglz` on 15.20 and 16.16 and `lz4` on 19.0. On 19.0 a random 1,000,000-character text body stored `lz4` (940,356 bytes) read 125 blocks for `md5`, 124 for a 4,096-byte prefix slice, 124 without the prefix, and 124 for a slice at 1,000,003; the same body in an `EXTERNAL` column read 510 whole and 6 for the prefix slice. The wire carries only the slice on every version. This is M1.

## Decisions, one line each

1. Decision 1: holds, on the AGENTS.md rule that a profile field is justified only where SQLAlchemy takes no position, with `range_source` as precedent (READ `dialects.py:78`, `:337`); its cited lines have moved (L1).
2. Decision 2: holds, on the 6,561 pairs EXECUTED on both engines and the rendering EXECUTED: `func.substr` renders `substr(` on SQLite, psycopg2 and asyncpg alike.
3. Decision 3: holds for exactness (EXECUTED, question 5) and for the `blob_cast` reinterpretation (EXECUTED, `b'caf\xff'` back as stored); its claim that "Postgres then fetches only a prefix of the stored value" holds on 15 and 16 and on an uncompressed value, and not for a compressed value on 19 (M1).
4. Decision 4: holds; the required `form` gates both builders alike, and `data_slice` does not use it in its spelling, which the decision names as deliberate (INFERRED: a note, not a finding).
5. Decision 5: holds, and its rule that an empty slice binds `1, 0, 0` is load-bearing: without it `(SQL_INT_MAX, SQL_INT_MAX)` binds a start of 2³¹, past Postgres's `integer` (EXECUTED in `p01`, which omitted the rule and bound 2,147,483,648). Postgres refuses a negative count (`negative substring length not allowed`, EXECUTED), and SQLite reads a negative start from the end (`substr(data, -3, 2)` is `b'zz'`, EXECUTED), so the clamp is required on both.
6. Decision 6: holds; `INT_CEILING` is at `src/vfs/params.py:69`, and `vfs.storage.backends` and `vfs.params` share a rung (READ `tests/lint/test_code_shape.py:50-77`).
7. Decision 7: holds; the rendered text carries every number as a bind and the literal `1` and `'UTF8'` in the text (EXECUTED, 5 binds for one `content` and one `data` slice on Postgres, 4 on SQLite); `_FILTER_BIND_RESERVE` is 32 at `dialects.py:539`.
8. Decision 8: holds; `SCHEMA_FORMAT_VERSION` is 28 at `rows.py:137`.
9. Decision 9: does not hold as written for Postgres 19 (M1); the `data` figure holds (EXECUTED, 13 against 535 blocks on 19.0).
10. Decision 10: holds; nothing in the scope calls the builders.
11. Decision 11: holds; the Postgres answer it expected is now EXECUTED (L2).

## Acceptance criteria, countable as written

1. `test_each_tuned_profile_declares_its_body_slice_and_the_floor_none`: countable, four equalities.
2. `test_a_blob_cast_slice_rests_on_the_content_bytes_fact`: countable over `PROFILES`.
3. `test_each_form_renders_its_spelling`: countable, fragments in rendered text without a server.
4. `test_the_statement_text_never_changes_with_the_range`: countable, text equality and bind counts 2, 2 and 3.
5. `test_the_ceiling_is_the_params_ceiling`: countable.
6. `test_every_slice_of_a_mixed_body_is_its_exact_bytes`: countable, 6,561 equalities and 81 statements; the statement count is over every recorded statement, which on the Postgres leg may include a session's own statements, so it should count the statements that select a slice (L3).
7. `test_an_empty_slice_is_empty_bytes_and_no_body_is_null`: countable.
8. `test_a_present_empty_body_answers_what_its_engine_answers`: countable; the Postgres expectation is now executed (L2).
9. `test_a_full_membership_chunk_has_room_for_the_slice_binds`: countable, chunk plus 8 and plus 10.
10. `test_a_slice_of_a_large_body_returns_only_its_bytes`: countable, two lengths and two equalities.
11. `test_a_data_slice_reads_only_the_chunks_it_covers_on_postgres`: countable, a block ratio; on 19.0 it is 13 × 10 = 130 against 535 (EXECUTED).

## The tests and the scope

- Scope: one pull request; a profile field, one new module and two test files, green at its end.
- Depends on: the two-engine spec, built (READ `dialects.py:364-465`: `SQLITE`, `POSTGRESQL`, `GENERIC`, and `PROFILES` of two); `range_source`, `content_bytes`, `EXTERNAL` storage and the engine-leg fixtures, built (READ). Downstream 178-2, 178-3, 175-1 and 180-2 are written and not built and do not hold this unit. The key-list spec is written and not built, so membership on Postgres is still an expanding `IN` (READ: no `any_(` in the adapter outside `ranges.py`), and the full-chunk bind count stands as written.

## Scale and the production posture

- A slice adds 2 or 3 binds per statement, constant in batch size, inside the 32-bind reserve (EXECUTED render; READ `dialects.py:539-552`); nothing grows with input.
- The engine cuts in both spellings; nothing fetches a whole body to cut it in Python. Engine-side reads are a named profile (decision 9), never a cap.
- No lock, no write, no index or rebuild path is touched.

## Constitution and AGENTS.md checks

- Primitives: none added; a slice is a column expression over an Entry's body.
- Posture: no numpy, no designed cap (`SQL_INT_MAX` is Postgres's `integer` and the `size_bytes` column's width), no Python fallback on a tuned dialect, the floor is served no slice.
- Size: `dialects.py` holds 940 lines at `bd9bc4d1`, so the field's dozen lines stay under the 1,000 ceiling (EXECUTED `wc -l`).

## Premortem

1. A docstring promises a prefix fetch that the newest supported Postgres does not do, and a later spec sizes a text window on it: M1.
2. A boundary bind past 2³¹ − 1 fails at the driver on Postgres: closed by decision 5's empty-slice rule and pinned by the `(SQL_INT_MAX, SQL_INT_MAX)` case, run on 19.0 with no error (EXECUTED).
3. A statement count on the Postgres leg includes a session statement and the 81-statement test fails for a reason unrelated to the slice: L3.

## Findings, most severe first

1. **M1. Postgres 19 compresses text with `lz4` by default, so a text slice there reads the whole compressed value** ([Decisions](../spec.md#decisions), decisions 3 and 9; [Cost](../spec.md#cost); [Not checked](../spec.md#not-checked)): the spec states the prefix fetch as Postgres's behaviour and names `lz4` as an exception, but `lz4` is the default on 19.0 (EXECUTED: 124 of 125 blocks for a 4,096-byte slice of a compressed random text body), while 15 and 16 default to `pglz`. Consequence if built: the module docstring would promise a bounded engine-side read that the newest leg does not give. Closes with: decision 9, the Cost line and the Not checked line stating the measured profile per version (a prefix of an uncompressed or `pglz` value; the whole compressed value under `lz4`, the default from 19; the wire carrying only the slice on every version), and the docstring saying the same.
2. **L1. Citations moved** ([Builds on](../spec.md#builds-on), [What the code does today](../spec.md#what-the-code-does-today)): fix text: `dialects.py:78`, `:337`, `:364`, `:417`, `:453`, `:461`; `content_bytes` at `dialects.py:157-164`, `:333`, `:390`, used at `reads.py:799` and `search.py:785`; `_FILTER_BIND_RESERVE` at `dialects.py:539-552`; bodies at `rows.py:500-519`; `_attach_blob_storage_ddl` at `rows.py:905-913`; `SCHEMA_FORMAT_VERSION` at `rows.py:137`; `size_bytes` at `rows.py:427`; the point projection at `reads.py:1152-1167`; `INT_CEILING` at `params.py:69`; the EXPLAIN precedent at `tests/support/cursor_contract.py:102-111`; `dialects.py` holds 940 lines; checked against `bd9bc4d1`.
3. **L2. The Postgres empty-body answer is executed** (decision 11, Not checked): fix text: "On Postgres both builders answer empty bytes for a present empty body (EXECUTED on 19.0)."
4. **L3. Count the slice statements, not every statement** (Tests, the exactness test): fix text: "the recorded statements that select a slice number 81".
5. **L4. The Postgres bounds are executed** (Not checked, the start bind of `SQL_INT_MAX` and the prefix bind of `SQL_INT_MAX`): fix text: "Both ran on 19.0 with no error: `substr(data, 2147483647, 5)` answered `b''` and a prefix of 2,147,483,647 characters answered the whole body."

## Checked and found clean

The arithmetic of decision 5 over all nine edge pairs on both engines (EXECUTED); the rendering of all three spellings and their bind counts (EXECUTED); `blob_cast` returning non-UTF-8 text as stored (EXECUTED); the layer rule that keeps `params` out of the adapter (READ); `ADAPTER_IMPORTERS` at `tests/lint/test_code_shape.py:39-48`, which a module inside the adapter needs no change to (READ); the conftest deselection of the `postgres` marker when the URL is unset (READ `tests/conftest.py:250`); the precedent at `ranges.py:12-13` (READ); K6's first criterion at `roadmap.md:189` (READ). Note: `data_slice` takes a `form` it does not spell with, by decision 4's choice of symmetric gating.

## Disposition

1. M1: fixed: decision 9, the Cost line and the Not checked line now give the profile per Postgres version, with the 19.0 figures, and the docstring states it. READ, confirmed.
2. L1: fixed: every citation moved to `bd9bc4d1`. READ, confirmed.
3. L2: fixed: decision 11 states the executed Postgres answer, and the Not checked line is removed. READ, confirmed.
4. L3: fixed: the exactness test counts the statements that select a slice. READ, confirmed.
5. L4: fixed: the Not checked line now records both runs on 19.0. READ, confirmed.

## Verdict

Not yet: M1, the engine-side read of a text slice on Postgres 19 is promised as a prefix and measured as the whole compressed value. On `bd9bc4d1`.

2026-12-04, re-read on `f714b3ee` and on the build's later amendment (choice 4 reworded, one rendering test added to the Tests list): Fit to build. M1 is closed in decisions 3 and 9, the Cost and Not checked; the four write-ins are applied; no decision changed its design, and the choices taken in the build are recorded with the options not taken.
