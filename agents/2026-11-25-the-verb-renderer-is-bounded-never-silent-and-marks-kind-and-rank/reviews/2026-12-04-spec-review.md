# Spec review: the verb renderer is bounded, never silent, and marks kind and rank

A single reader, not the spec's author, read the spec at the head of branch `the-verb-renderer-is-bounded-never-silent-and-marks-kind-and-rank`, cut from `a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked` at `49dbd295`, which is 9 commits ahead of `origin/dev` and 0 behind. The box was 20 minutes and was not exhausted. Claims are labelled EXECUTED (run), READ (the file cited was read) or INFERRED (reasoning). No author questions and no author summary were offered.

Probes. EXECUTED: `ALL_OPS` holds 25 ops, and exactly `glob`, `grep`, `ls`, `read`, `run`, `search`, `stat`, `traverse` and `tree` render an empty successful result as `''`, as do an unknown op and a two-op merge; `render_result` and `Result.to_str` take `projection` alone; `validate_projection(("path", "rank"))` raises `ValueError: unknown field 'rank'`. EXECUTED (`wc -l`): `render.py` holds 785 lines, `envelope.py` 996, `host.py` 522, `projection.py` 160, `paging.py` 119. READ: the default projection is read by the renderer alone (`grep` of `default_projection`, `_DEFAULT_PROJECTION` and `resolve_projection` under `src/`), so a render-only name in a default reaches no backend; the shell's only `to_str` call is `host.py:169`.

## Findings

### High

None.

### Medium

**M1. `envelope.py` holds 996 lines, so decision 25's move of the error record is certain, and its list of names is short by one.** READ: the vid series added `stale_vid` (`envelope.py:310-320`) beside the five names decision 25 lists, the record now spans `envelope.py:80-336`, and it reads `vfs.vid` as well as `vfs.paths` and `vfs.results.kinds`. INFERRED: decision 24's signature and roll add about 18 lines, which reach 1,014. Fix text, decision 25: "`envelope.py` holds 996 lines on the branch this unit is cut from, so the landing that adds `max_errors` moves the error record first, unchanged: `ResultError`, `classified`, `already_exists`, `wrong_kind`, `stale_vid` and `validation_message` to `src/vfs/results/errors.py`, which reads `vfs.paths`, `vfs.vid` and `vfs.results.kinds`." Closed by the amendment.

**M2. Every line citation of `render.py`, `envelope.py` and `host.py` is of `dev` at `27f3d24d`, and the tree has moved.** READ: `_error_line` is at `render.py:132-164`, `_render_errors` at `:124-129`, `_render_write_errors` at `:700-705`, `_pluralize` at `:755-759`, the tail at `:72-76`; `Result.to_str` at `envelope.py:856-862`, `to_payload` at `:773-854`, `_rolled_errors` at `:883`; the default search pin at `tests/results/test_render.py:336`, the two empty pins at `:376-377` and `:486-487`. The sizes in decision 3, decision 25 and What the code does today are 728 and 948 and are now 785 and 996. Fix text: re-cite each against the branch head and state the sizes as measured there. Closed by the amendment.

**M3. Unit 167-2 is built, not "written, not reviewed and not built".** READ: `is_bytes_sourced`, `render_placeholder`, `_read_body` and `_row_field` exist (`render.py:84-113`, `:265-269`, `:374-380`), and this branch is cut from it. Fix text, Builds on: "Unit 167-2, built and reviewed on the branch this one is cut from (pull request 75), not yet on `dev`; its helpers are in the tree and this unit keeps them." Closed by the amendment.

**M4. The spec is several landings, not one.** INFERRED: 25 decisions touch six modules, add a module, and move about 260 lines out of `envelope.py`; the parts are independent, since the empty words, the slash, the error folding and the rank change no budget and the budget needs none of them. Fix text, a section "Landings": "Landing A holds decisions 14 to 17 and 19 to 22: the empty words, the directory slash, the fan-out fold and the rank. Landing B holds decisions 1 to 13, 18, 24 and 25: the budget, the cut, the marker and its hints, the resume key, the line's budget and `max_errors` with the move of the error record. Each leaves the tree green alone, A first." Closed by the amendment.

### Low

**L1. The status line says draft and not reviewed.** Fix text: "Reviewed on 2026-12-04 (fit to build, in two landings); landing A built on 2026-12-04; landing B not built."

**L2. "Choices to confirm" holds choices that are already taken.** Each of the six names its side. Fix text: rename the section "Choices taken in the build" and give each the option, the reason and the other option in one sentence.

**L3. What the docs must say names `documentation/` alone, and `docs/` with `README.md` holds the tested fences.** READ: `scripts/ci.sh:79-80` runs `pytest docs README.md`. Fix text: "The fences of `docs/` and `README.md` run under the gate, and any that print a directory row of `ls`, `glob` or `tree`, a default `search` header, or an empty listing change with the text."

**L4. Decision 19 names `render_output` among the three users of `_error_groups`, which landing A does not add.** Fix text: "`_error_groups(errors)` serves `_render_errors` and `_render_write_errors`, and `render_output` once landing B adds it."

## Decisions, one line each

1 to 13 (budget, cut, marker, hint, raise, blocks, write whole, resume key): hold as written, with M2's citations; landing B. 14 and 15 (empty words): hold; the probe confirms the nine ops. 16 and 17 (slash on `ls`, `glob`, `tree`; the shell prints bash): hold. 18 (the line's budget): holds; landing B. 19 (fold equal errors): holds, with L4. 20 to 22 (rank render-only, default, note): hold; the default projection reaches no backend. 23 (tests first): holds. 24 (`max_errors`): holds; landing B. 25 (module room): holds with M1.

## Acceptance criteria

Each test names a file and a node and counts lines, characters or calls; none names a clock. The pins at `test_render.py:336`, `:376-377` and `:486-487` move with M2's citations.

## Premortem

The rank column breaks a host that parses `score=` from default search text: checked, no `src/` caller reads rendered text (READ), so clean. The fold hides which mount failed: it names every source on one line, so clean. A text pin outside `tests/results/` prints a directory through `ls` and goes red: possible, and the build greps `tests/`, `docs/`, `documentation/` and `README.md` for it (L3).

## Checked and found clean

The budget's opt-in default leaves `str(result)` unchanged; the renderer issues no statement and takes no lock; the import ladder keeps `vfs.params` out of `render.py`; `OBSERVATION_FIELDS` still equals the model's fields less `populated`; the shell's one `to_str` call is the facts of `LineResult`.

## Disposition

M1, M2, M3 and M4 are closed by the amendment of 2026-12-04, as written above. L1, L2, L3 and L4 are applied as written. Found in the build of landing A and recorded under the spec's As built: decision 15 would have put `(no rows)` on every shell line through `LineResult.to_str`'s call of `Result(ops=("cli",)).to_str()`, against decision 17; the line now draws its facts through `render_errors`, and `tests/shell/test_host.py::test_a_line_result_prints_its_output_then_its_facts` pins it.

## Verdict

Fit to build, in two landings, once the fix text of M1 to M4 is in the spec.
