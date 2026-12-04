# Spec review: A bytes-sourced row prints one placeholder line in every arrangement, and `to_payload()` carries no bytes unless `include_bytes=True`

Reviewed: [the spec](../spec.md), at commit `bd9bc4d1` on the branch `a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked`, cut from `origin/dev` with no commit of its own, by one reader. Read with it: [the roadmap](../../../context/standards/roadmap.md) at lines 664 to 672 (story F1), [the shell's progress](../../2026-11-21-the-shell-speaks-bash/progress.md) at line 35 (the ruling of 2026-11-22), [the vid spec](../../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), the first lines of the sibling drafts 167-3, 178-2, 171-1, 169-3, 167-5 and 152-4, [the review template](../../templates/review.md), [AGENTS.md](../../../AGENTS.md) and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict; no question was put to the review. Probes run: a scratch script outside the repository wrote `/r.pdf` as `b"%PDF-1.4\x00"` through `DatabaseStorage` on SQLite and read it three ways; a search of `src/` and `tests/` for every caller of `to_payload`, `to_json(`, `from_payload` and `model_dump`; `wc -l` of the two modules; a listing of `documentation/how-to/`. Not reached: Postgres, which the spec rightly does not touch, and the sibling drafts beyond their status lines.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1, bytes-sourced is `source == "bytes"` or a non-`None` `data`: holds. EXECUTED: the default read carries `source='bytes'` and no `data`; a read with `columns={"data"}` carries `data` and no `source`, so both arms are needed.
2. Decision 2, the five-part line with no tail: holds, on roadmap F1 criterion 1 (READ, `roadmap.md:669`), and names its departure from the archived source.
3. Decision 3, an absent part prints `?` and the size is never `len(data)`: holds; the mask is the authority on what a call fetched (READ, `entry.py:443-487`).
4. Decision 4, the line is collapsed to one line: holds; `_error_line` ends in `" ".join(line.splitlines())` (READ, `render.py:125`).
5. Decision 5, the verbatim read prints the placeholder and then a non-empty rendering: holds. READ: `_render_read` is at `render.py:313-323`, unchanged since the spec was written.
6. Decision 6, the `data` field and cell print the placeholder for a bytes-sourced row whether or not the bytes were fetched: holds, and the unpopulated note's own rule at `render.py:136-141` supports the counting change. It does not say what a block's head prints when the projection starts with `data`: L2.
7. Decision 7, the three arrangements and the fall-through of grep and search to the table: holds. READ: `render.py:355-356` and `:454-455` are the fall-throughs as cited; `run` is still in `_DEFAULT_PROJECTION` at `projection.py:57`.
8. Decision 8, no decode of text-typed bytes: holds, and is taken on the side cheaper to reverse.
9. Decision 9, the render note still prints after the placeholder: holds. EXECUTED: the default read today prints the warning line alone.
10. Decision 10, `include_bytes: bool = False` on `to_payload` and `to_json`: holds. EXECUTED: no module of `src/` calls `Result.to_payload`, `Result.to_json` or `model_dump`; the hits are `Mount.to_payload`, `PermissionMap.to_payload` and `units_to_json`, none of them a `Result`. There is no MCP face on the tree, and the shell host, the sync face, `session.py`, `sync_session.py` and `kernel_store/` serialize no result. The spec does not list these faces by name: L4.
11. Decision 11, the strip copies only rows that carry `data` and runs before the serializer: holds. READ: `to_payload` builds its target by `model_copy` and serializes it with `model_dump_json` (`envelope.py:771-794`), so a second `model_copy` composes with the rollup.
12. Decision 12, `from_payload` and the base64 setting unchanged: holds. READ: `ser_json_bytes="base64"` and `val_json_bytes="base64"` are now at `entry.py:453`, not `:447`: M1.
13. Decision 13, `is_bytes_sourced` and `render_placeholder` public in `vfs.results.render`, exported by no `__all__`: holds; `render.py` has no `__all__` (READ).
14. Decision 14, the shell is unchanged: holds, on the ruling at `progress.md:35` (READ). READ: the host still decodes with replacement (`host.py:270`) and reads bodies in process (`host.py:377`).
15. Decision 15, the placeholder prints `version`, not `vid`: holds as a decision, but its reason describes the vid as an open branch, and the vid is built on `dev`: M2.
16. Decision 16, `kinds.py` untouched: holds. READ: the producer note is at `kinds.py:50`, unchanged.
17. Decision 17, no engine leg: holds; no statement, lock or table is touched.
18. Decision 18, the growth bound and the leaf module: holds as a rule, but its figures are stale. EXECUTED: `envelope.py` is 972 lines on `dev`, not 948, so it has 28 lines of room under the ceiling, and the ceiling is at `test_code_shape.py:83`, not `:76`: M1.
19. Decision 19, `render_placeholder` formats any row and never raises: holds, with precedent in `_error_line` and `_format_field`.

## Acceptance criteria, countable as written

1. The thirteen tests of `TestBinaryPlaceholder` in `tests/results/test_render.py`: countable; each compares an exact string or counts occurrences. READ: the file's `obs` helper is at line 18 and `TestErrorRendering::test_error_lines_collapse_peer_newlines` at line 70, as cited.
2. The seven tests added to `TestWireContract` in `tests/results/test_results.py`: countable; exact dictionaries, a spy's receiver and a count of 10,000 rows. READ: the class is at line 419.
3. `TestBytesReads::test_a_default_read_of_a_binary_renders_the_whole_placeholder` in `tests/storage/database/test_reads.py`: countable. EXECUTED: the row a real read produces has `application/pdf`, `9` and version `1`, and the `columns={"data"}` row has no `source`, `mime_type` or `size_bytes`, so `[binary /r.pdf ? ?B v1]` is what decision 3 prints.
4. The four tests named to stay green unchanged: each exists at the node id named (READ, `test_result_laws.py:101`, `test_host.py:924` and `:932`, `test_models.py:860`).

## The tests and the scope

- Scope: one pull request, green at its end: two modules of `src/`, three test files, and a leaf module only when decision 18's rule fires.
- Tests: every decision that changes behaviour has a named test. Decision 15 has none; the strip's leaving `vid` alone is a sentence of decision 11 and is asserted by `test_the_default_payload_carries_no_bytes` once its row carries a `vid` (M2's fix text).
- Depends on: the renderer and the envelope, built; the shell, built; the vid, built on `dev` (EXECUTED, `effective_columns(frozenset({"data"}), content=True)` holds `vid`, `tests/storage/database/test_reads.py:887`), not open as the spec says (M2). The sibling drafts 167-3, 178-2, 171-1, 169-3, 167-5 and 152-4 are all still drafts, not built (READ, each status line), so the order the spec states holds.

## Scale and the production posture

- The placeholder adds one string per bytes-sourced row inside per-row loops that already run; it grows with the rows a call returned, never with the corpus, and rides the per-verb-call multiplier only for results rendered to text.
- The strip adds one pass over the rows and one shallow copy per row with `data`; at the 10,000-row batch that is at most 10,000 copies and no byte encoded. It removes the base64 cost that grew with body size. EXECUTED: one 1 MiB body serializes to 1,398,258 characters of JSON today.
- `include_bytes=True` keeps today's profile, with no ceiling of its own; the spec names the profile honestly and leaves the bound to the boundary that sends it, which is not a designed cap.
- No statement, no lock, no table: the engines' caps do not apply, and no read waits on anything.

## Constitution and AGENTS.md checks

- Primitives: Entry, through its `Observation` rows; no sixth thing is added.
- Articles touched: Article 2, bounded output by default, which the default strip serves; Article 4 is untouched, since no backend changes.
- Posture: no numpy, no designed cap, no pure-Python fallback, counts and never clocks in every named test, imports at the top in the proposed leaf module.

## Premortem

1. A host relied on the bytes in the payload and silently lost every body. EXECUTED search: no caller of `Result.to_payload` exists in `src/`, and no test passes a row with `data` through it; checked clean, and L4 has the spec name each face.
2. The build pushed `envelope.py` over the 1,000-line ceiling and the lint went red. The room is 28 lines, not 52: M1.
3. A sibling landed later and replaced `_render_read` or `_render_block` whole, dropping the placeholder. Decision 13 names the helpers 167-3 cites, and the parametrized test of decision 7 would fail; checked clean.

## Findings, most severe first

1. **M1. Line numbers and counts are stale against today's `dev`** (Builds on, What the code does today, decisions 12 and 18): `envelope.py` is 972 lines, not 948, and its wire methods are at `:771` (`to_payload`), `:796` (`from_payload`) and `:839` (`to_json`), with the internal helpers at `:855`; the render notes and the bare row are at `reads.py:972-1012` and `:1015`; the base64 setting is at `entry.py:453`; the ceiling is at `test_code_shape.py:83`; the base64 test is at `test_models.py:860`. Consequence if built: decision 18's "at most 24 lines" leaves 4 lines for the docstring sentences the docs section asks for, so the build would either break its own bound or cross the ceiling. Closes with: the counts and line numbers re-read on `bd9bc4d1`, and decision 18's bound stated as the ceiling, with the leaf module taken when the measured change does not fit. Fix text for decision 18: "`envelope.py` is 972 lines on `dev` at `bd9bc4d1` and `render.py` 728, under `MODULE_LINE_CEILING` (1000, `tests/lint/test_code_shape.py:83`). The bound is the ceiling, not a line budget of this unit's own: where `envelope.py` cannot hold the strip and its docstring sentences under 1000, the row half of the strip moves to the leaf module as `without_data`."
2. **M2. The vid is named as an open branch, and it is built** (Builds on, What the code does today item 4, decision 15): `Observation.vid` is a field on `dev` (READ, `entry.py:467`), and a read with `columns={"data"}` populates `path`, `kind`, `version`, `vid` and `data` (EXECUTED; `test_reads.py:887`), not the four fields item 4 names. Consequence if built: a test copied from item 4 would assert the wrong mask, and the strip's promise to leave `vid` alone would rest on no test. Closes with: the Builds on line and item 4 restated against `dev`, and `test_the_default_payload_carries_no_bytes` building its bytes row with a `vid` and asserting it survives. Fix text for the Builds on line: "[A row carries a vid, and a change can require it](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built on `dev`: every row that carries a version carries a `vid` beside it (`src/vfs/models/entry.py:467`). Decision 15 relies only on that name, and the strip touches no `vid`."
3. **L1. The choices are already taken** (Choices to confirm): each of the five entries says "Taken", names both options and takes the additive or cheaper-to-reverse side. Fix text: rename the section "Choices taken in the build" and give each entry the option taken, the reason and the other option in one sentence.
4. **L2. A block's head field is not covered** (decision 6): `_render_block` prints its first projected field through `_format_field` as the header (READ, `render.py:295`), so a projection that begins with `data` would still print a `repr`. Fix text, appended to decision 6: "A block's head is printed through `_row_field` as well, so a projection that begins with `data` heads a bytes-sourced row's block with the placeholder and any other row's with the empty string."
5. **L3. The docs page the spec waits on is not on the tree** (Scope, What the docs must say): `documentation/how-to/store-and-search-documents.md` does not exist on `dev` (EXECUTED, a listing of `documentation/how-to/`), and unit 152-4 is a draft. Fix text: "`documentation/how-to/store-and-search-documents.md` is not on `dev` at this unit's landing, so no hand-written page changes; unit 152-4 states this unit's behaviour from its start."
6. **L4. The faces a host reaches a payload through are not named** (decision 10, today item 6): the spec says no module calls the method but does not name the faces that might. Fix text, appended to today item 6: "No face serializes a result: there is no MCP face on `dev`, the shell host reads bodies in process and serializes no `Result`, and the sync face, `session.py`, `sync_session.py` and `kernel_store/` call neither method (EXECUTED, a search of `src/` for `to_payload`, `to_json(`, `from_payload` and `model_dump`). So no caller under `src/` passes `include_bytes=True`, and none needs to."

## Checked and found clean

Decisions 1 to 5, 7 to 11, 13, 14, 16, 17 and 19 against the lines they cite; the render arrangement line numbers, which are unchanged since the spec was written; the four named green tests; the roadmap criterion the placeholder grammar pins; the shell ruling of 2026-11-22; the absence of any `src/` caller of `Result.to_payload`; the generated docs export, which is git-ignored (`.gitignore:239`) and so carries no committed copy of the docstrings to refresh; the scale posture of the strip and the placeholder.

## Disposition

1. M1: fixed: the spec's line numbers and counts are re-read on `bd9bc4d1`, and decision 18 states the ceiling as the bound with the leaf module taken when the measured change does not fit. READ, confirmed.
2. M2: fixed: the Builds on line names the vid as built, today item 4 names `vid` in the `columns={"data"}` mask, decision 15's reason is restated, and `test_the_default_payload_carries_no_bytes` asserts the `vid` survives. READ, confirmed.
3. L1: fixed: the section is "Choices taken in the build", five entries of one sentence each. READ, confirmed.
4. L2: fixed: decision 6 carries the head-field sentence, and `test_a_data_field_in_a_block_prints_the_placeholder` adds a projection headed by `data`. READ, confirmed.
5. L3: fixed: Scope and What the docs must say state that the how-to page is not on `dev` and no hand-written page changes. READ, confirmed.
6. L4: fixed: today item 6 names each face. READ, confirmed.

## Verdict

Not yet: M1 (stale counts under decision 18) and M2 (the vid named as unbuilt). On `bd9bc4d1`.
2026-12-04, re-read on the amended spec: Fit to build.
