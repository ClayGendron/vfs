# A slice keeps its bounds on a merge, and the renderer marks it

A draft, written on 2026-12-04 against branch `read-takes-a-byte-range-and-the-row-says-which-slice-it-carries` at `c550c911`. It is landing 2 of [the ranged read](../2026-11-25-read-takes-a-byte-range-and-the-row-says-which-slice-it-carries/spec.md); landing 1 is built there. Nothing here is built or reviewed.

## The outcome wanted

A ranged row merged with another row of the same path keeps its body, `range_start` and `range_length` together. A rendered read result says which bytes each sliced row holds and where the next page starts. The bytes a ranged read moves are counted at one seam, and the K6 criteria name the text window's `n + 6` bound.

## What landing 1 left

- `Result._merge_observation` in `src/vfs/results/envelope.py` fills fields one by one, so a whole body on the left and a sliced body on the right can merge into a row whose body and bounds come from different operands. No router path merges two rows of one path from one read, so landing 1 is correct alone; caller algebra (`|`, `&`) can reach it.
- `_render_read` in `src/vfs/results/render.py` prints a sliced row as a whole one: no `[slice: bytes A–B]` marker and no `next offset`.
- The bytes moved are counted only by the test spy on `rows_by_path` in `tests/storage/database/test_ranged_reads.py`; there is no `served_window` seam in `src/vfs/storage/slicing.py`.
- `README.md`'s read family does not name `range`.
- The K6 criteria 1 and 4 in `context/standards/roadmap.md` still state a literal `length` bound.

## Decisions to carry over

Decisions 7, 8 and 9 of the ranged-read spec, as drafted, with their tests: `tests/results/test_result_laws.py::test_merged_slice_bounds_stay_with_the_selected_body` and `tests/results/test_render.py::test_read_marks_each_slice_with_only_known_bounds`.

## Facts the build must also take up

- A native ranged read serves a present entry whose body row is gone as a row with a fetched-null body, where a whole read reports `missing`; 178-3 decision 1 owns that change.
- A bytes file whose rendering status is `empty` gets `""` from `render_notes` after the cut, with no range fields; the ranged-read spec's decision 4 asks for a zero-length slice there.
- A 10,000-path ranged batch was not run; the membership count was pinned with 7 paths in one statement. A slow test at 10,000 paths and a reduced declared budget belongs here.

## One line

Landing 2 keeps a slice's body and bounds together on a merge, marks each slice in the rendered read, and counts the moved bytes at one seam.
