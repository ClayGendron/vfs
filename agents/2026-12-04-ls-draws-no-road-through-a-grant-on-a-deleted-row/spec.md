# ls draws no road through a grant on a deleted row

Written on 2026-12-04 as a draft, and not reviewed. Its outcome is met by the landings of [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), which read a caller's grant roots on one side of the tombstone: `Visibility._existing_roots` in `src/vfs/storage/backends/database/rights.py` asks for the live rows on the live road and for the newest deleted rows under the trash view. With those landings `without_roads_through_deleted_grants` and `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not` are deleted, as the outcome below says, and `test_neither_ls_nor_tree_draws_a_road_to_a_grant_on_a_deleted_row` in `tests/support/derived_contract.py` pins the outcome for `ls`, `stat` and `tree` on every engine leg (EXECUTED on the memory and SQLite legs). The named test in `tests/storage/database/test_rights.py` is not written, because the contract row covers the same three answers on every leg. The text below is the draft as written. It records a defect the code review of the `tree` oracle found ([the review](../../context/reviews/2026-12-04-tree-is-pinned-to-ls-repeated-by-an-oracle-code-review.md), finding M1), checked again at `cc8ad16a` on the branch `the-derived-verbs-are-pinned-to-their-definitions-by-oracles`, whose `src/` is `dev` at `bd9bc4d1`. The defect shows on the memory leg and on Postgres 19 (EXECUTED by the review), and the parity rows of [the derived-verbs spec](../2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/spec.md) show it on the memory, SQLite-file and Postgres 19 legs (EXECUTED, decision 10 there).

## The facts

- Reproduction (EXECUTED by the review, memory leg and Postgres 19): write `/r/a/x.txt` and `/r/a-b/y.txt` as the system actor; set posture `none` at `/`; grant `ada` `read` on both files; delete `/r/a/x.txt`. Then `tree /r` for `ada` is `/r/a-b`, `/r/a-b/y.txt`; `ls /r` for `ada` lists `/r/a` too, bare; and `ls /r/a` for `ada` answers success with no rows.
- The same on the fixed world of `DerivedContract`: `bob` is granted `read` on `/t/d/x.txt`, which is then deleted; `ls /t` lists `/t/d` bare, `ls /t/d` is an empty success, and `tree /t` holds no `/t/d`, whole or paged (EXECUTED, `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not`, three legs).
- The cause (READ at `cc8ad16a`): `Visibility.road` (`src/vfs/storage/backends/database/rights.py:615`) puts on the road every ancestor of each root `_existing_roots` returns (`:632-633`). `_existing_roots` (`:673-679`) keeps the grant roots that name a stored row, found by `rows_by_path` with no liveness term, so a tombstoned row counts. The docstring of `road` says "Live rows lead the way, or the tombstoned ones under the trash view". The two other road sources, owned rows and rows everyone may name, take the `trashed` flag; the roots do not. `road` also serves `seen_kinds`, so the descent ladder treats the phantom road as a directory the caller may name, which is why `ls /r/a` succeeds.
- `tree` draws a road only above a row its subtree read returns (`src/vfs/storage/backends/database/listings.py:205-218`, and `_roads_among`, `:365-392`), so `tree` is the right answer and `ls` the wrong one.

## The outcome wanted

- `ls` of a directory at a partial view lists a hidden child directory as a road only when a live row the caller may name lies beneath it, or a tombstoned one under the trash view, as the docstring of `road` says. On the reproduction, `ls /r` for `ada` is `/r/a-b`, and `ls /r/a` for `ada` is `not_found`, as a hidden directory is.
- `ls` repeated and `tree` agree on such a world. When this lands, `without_roads_through_deleted_grants` in `tests/support/oracles/derived.py`, its use in `tests/support/derived_contract.py`, and `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not` are deleted, and the parity rows pass with the depth rule alone.

## What a caller sees change

A named caller under a restrictive posture whose grant names a since-deleted row no longer sees the directories above it in `ls`, `stat` or a descent through them, and a path through them answers `not_found`, as any hidden path does. The system actor, a caller with no such grant, and the trash view see nothing change. What the caller loses is a bare name it already knew from its grant, so no row or field it could read before is withheld from it that it should see.

## Cost posture

The road is computed on every `ls`, `stat` and descent by a partial caller, about three verb calls in four at the reference deployment's 150,000 a day, so the fix adds no statement per call. The liveness of a root is a column of the row the root lookup already fetches; the fix reads `deleted_at` beside `path` in that same chunked statement and the cached roots keep each root with its liveness, so each call to `road` keeps the roots on the side of the tombstone its `trashed` flag asks for, from one lookup a view. The lookup stays one membership statement per chunk of the caller's roots, bounded by `membership_budget`, on both engines.

## Both engines

SQLite and Postgres share `Visibility.road` and `rows_by_path`; the defect is the same on both (EXECUTED on the memory, SQLite-file and Postgres 19 legs), and so is the fix. The parity rows of `DerivedContract` are the test on every leg, and a named test in `tests/storage/database/test_rights.py` pins the reproduction for `ls`, `stat` and the descent.

## Not checked

- Postgres 15 to 18.

## Choices to confirm

none: the outcome follows the docstring of `road`, and the cache keeps each root's liveness (Cost posture).

## One line

A grant on a deleted row puts its ancestors on `ls`'s road and not on `tree`'s; `ls` should read the root's liveness in the lookup it already makes, so the two agree and the oracle's second rule is deleted.
