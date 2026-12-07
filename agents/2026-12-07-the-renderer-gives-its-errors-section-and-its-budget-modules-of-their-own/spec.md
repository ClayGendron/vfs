# The renderer gives its errors section and its budget modules of their own, and keeps the arrangements

A draft, written on 2026-12-07 from the code review of [the character budget](../2026-12-07-an-answers-text-stops-at-a-character-budget-with-one-marker/spec.md) (its finding M3, [the review](../2026-12-07-an-answers-text-stops-at-a-character-budget-with-one-marker/reviews/2026-12-07-code-review.md)), which added `src/vfs/results/render.py` to `MODULE_LINE_BASELINE` at 1,093 lines. It is not reviewed, and nothing is built. It was checked against branch `claude/compassionate-faraday-nvtbil` after `bd4f1364`, with the fix pass of that review in the working tree. It rests on ruling 74 of [the write-up of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md): a line count is an indicator and not a force, and code moves out where that makes sense for the code.

## The outcome wanted

`src/vfs/results/render.py` holds what each arrangement draws and nothing else of its own: the errors section and the assembly of a budgeted text each live in a module of their own, every text the renderer draws is unchanged character for character, and `render.py` is under 1,000 lines, so its entry in `MODULE_LINE_BASELINE` is removed.

## Builds on

- The character budget, built on `claude/compassionate-faraday-nvtbil` and not yet landed: its `render_output`, `_fitted`, `_NARROWING`, `_marker`, `_with_marker`, `_printed_lines`, `_joined`, `_hint_of` and `_word_body` are what decision 2 moves. This spec waits for it.
- Landing A of [the bounded renderer](../2026-11-25-the-verb-renderer-is-bounded-never-silent-and-marks-kind-and-rank/spec.md), built on `dev`: its "As built" planned the move of the errors section to `src/vfs/results/error_lines.py`, which the character budget's decision 25 did not take.
- The line allowlist in `tests/lint/allowlist.py` and the size lint `tests/lint/test_code_shape.py::test_a_listed_module_never_grows_and_an_unlisted_one_stays_under_the_ceiling`.

## What the code does today

Measured by parsing `render.py` (1,093 lines by `wc -l`) and counting each top-level definition with its docstring; the remaining 198 lines are the module docstring, the imports, the banners and the blank lines between definitions.

| Concern | Names | Lines |
|---|---|---|
| The arrangements and the entry points | `render_result`, `render_graph`, `render_grants`, `_render_body`, the path list and table, `stat` blocks, `read`, `grep`, `search`, `tree`, the walk, the grant table, the action line, their field and table helpers, `_pluralize`, `_verb_for` | 584 |
| The assembly of a budgeted text | `_Narrowing`, `_NARROWING`, `_MORE`, `_word_body`, `_fitted`, `_joined`, `_hint_of`, `_printed_lines`, `_marker`, `_with_marker`, `render_output` | 101 |
| The errors section | `_SEVERITY_ORDER`, `_render_errors`, `_error_groups`, `_error_line`, `render_errors`, `_render_write_errors` | 72 |
| The `write` summary | `_WRITE_SUMMARY_KINDS`, `_FILE_STATUSES`, `_render_write`, `_render_write_success`, `_file_summary` | 61 |
| The unpopulated-projection note | `_PROJECTION_FREE_FUNCTIONS`, `_render_unpopulated_projection_note`, `_field_unpopulated` | 50 |
| The bytes placeholder | `is_bytes_sourced`, `render_placeholder`, `_UNKNOWN_PART` | 27 |

`render_errors` is read by `src/vfs/results/envelope.py` and by `tests/results/test_execution.py`; `_error_groups` and `_error_line` are read by `_render_write_errors` as well as `_render_errors`.

## The problem

`render.py` holds four concerns: what each arrangement draws, the errors section every answer prints, how a body is bounded and marked under a budget, and the placeholder of a bytes body. The errors section and the budget's assembly know no arrangement: the first reads only `ResultError`, and the second reads only a `Body`, a hint and the parts of a tail. Each is read by more than the arrangements (the envelope reads the errors section; `Run.to_str` reads `render_output`), and each will grow on its own: the wire adapter extends the cut and the marker, and a character cap on the errors section, if ever ruled, belongs beside it. Kept in one module, a change to either is reviewed against 1,093 lines of drawing code.

## Decisions

1. **The errors section moves to `src/vfs/results/error_lines.py`.** It holds `render_errors`, and `error_groups` and `error_line` under unprefixed names that `render.py` imports for the `write` summary's errors block and that `vfs.results` does not export, as `paging.py` and `cut.py` hold theirs; `_SEVERITY_ORDER` moves with them. `envelope.py`, `render.py` and the tests import `render_errors` from it. Reason: the section is a concern of its own, read by the envelope and by every answer type.
2. **The assembly of a budgeted text moves to `src/vfs/results/fitting.py`.** It holds `render_output`, the hint table as `NARROWING`, the marker, the assembly now named `_fitted` as `fitted`, and their helpers. `render.py` imports `fitted` and the hint lookup; `execution.py` imports `render_output` from it. `cut.py` stays verb-free, which is why the hint table does not move there. Reason: the module says how a drawn body becomes a bounded text, and knows no arrangement.
3. **What stays in `render.py`:** the entry points, every arrangement and its blocks, the `write` summary, the unpopulated-projection note and the bytes placeholder. The `write` summary and the note are drawing; the placeholder is read by the arrangements and by `is_bytes_sourced`'s callers, and moving it saves no concern.
4. **Order:** decision 1, then decision 2, one pull request, each move one commit that changes no text.
5. **The allowlist entry falls with each move, and is removed once `render.py` is under 1,000 lines.** By the counts above about 80 and 110 lines leave with their imports and docstrings, which takes the module to about 900.

## Tests

- No text changes: every existing node of `tests/results/test_render.py`, `test_next_after.py`, `test_execution.py`, `test_graph.py`, `test_grants.py`, `test_outcome.py`, `tests/shell/test_host.py` and `tests/base/test_grant_routing.py` passes unchanged, apart from the import line of `render_errors`.
- A comparison of every arrangement's text with and without a budget, rendered before and after each move over the same answers, is equal character for character; the character budget's build ran such a comparison over 42 answers and its review over 1,152.
- `tests/lint/test_code_shape.py` holds the new modules on the same rung of the import ladder and the removed allowlist entry.

## Scope

In: `src/vfs/results/render.py`, new `src/vfs/results/error_lines.py` and `src/vfs/results/fitting.py`, `src/vfs/results/envelope.py` and `src/vfs/results/execution.py` for their imports, the import lines of the tests above, and `tests/lint/allowlist.py`.

Out: every behaviour of the renderer; the wire adapter, which extends the cut in its own spec.

## Not checked

Nothing was built or run for this draft beyond the measurement of `render.py`. The lines that leave are counted from the definitions and are not measured after a move.

## Choices to confirm

- The name of the budget's module: `fitting.py`, after the function it holds, or `marker.py`, after what a caller sees. `fitting.py` is taken; a rename is one commit.
- Whether `render_errors` stays importable from `render.py` for one release. Not taken: the design is unreleased, so callers move with it.

## One line

The errors section and the assembly of a budgeted text leave `render.py` for modules of their own, every text stays the same, and `render.py` falls under the size ceiling.
