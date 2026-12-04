# The derived verbs are pinned to their definitions by oracles

A draft, written on 2026-11-25, amended on 2026-12-04 by [its review](reviews/2026-12-04-spec-review.md), and amended again the same day by [the code review of its build](../../context/reviews/2026-12-04-tree-is-pinned-to-ls-repeated-by-an-oracle-code-review.md), which found a second difference (decision 10). It was first checked against `dev` at `27f3d24d` and against the open branch `origin/edit-requires-a-vid` at `85880fed`; it is now checked against `dev` at `bd9bc4d1`, where the vid series is merged (READ: `f115f05a`). It serves no roadmap story and no gate: it is unit 181-4 of [the backlog conversion](../2026-11-25-the-backlog-converted/units.md), unplaced, converted from section 5, criterion 17 and task 9 of [spec 181](../../context/specifications/archive/181-the-public-surface-regrouped-by-kernel-group/spec.md), read through [the reassessment of 181-4](../2026-11-25-the-backlog-converted/reassessment/history-and-surface.md). On 2026-12-04 it was cut to its first landing, the `tree` oracle and its parity tests; the `edit` oracle is the draft [the edit verb is pinned to its definition by an oracle](../2026-12-04-the-edit-verb-is-pinned-to-its-definition-by-an-oracle/spec.md). Decision numbers were renumbered by the cut; the earlier draft is in git history.

## The outcome wanted

A reader of the test suite finds one readable definition of `tree` in terms of `ls`, and a test on every engine leg that goes red when a storage's own `tree` departs from that definition.

- `tree` of a path, asked whole or drained a page at a time, returns the same rows in the same order as `ls` of that path and of every directory beneath it, each `ls` drained a page at a time, collected and sorted by path. "The same rows" means every field, the populated mask and the `vid` included, at the system actor and at named callers who see only part of the tree. Two differences stand on `dev`, each a hidden directory `ls` lists as a road and `tree` leaves out, and each is pinned as it is: under `max_depth`, the road only to rows deeper than the bound (decision 6); and at any depth, the road only to a granted row since deleted (decision 10).
- The third clause of the unit's title, `delete(cascade=False)` on a non-empty directory answering `not_empty`, is built and pinned on `dev`, and is cited, not specified again.

Two later pieces of work then have a referee for `tree`: a reshaped `tree` push-down (the shallow page and the Postgres subtree range), and the `tree` the router composes for a mount whose storage lacks it (unit 179-10).

## What is already built

READ on `dev` at `bd9bc4d1`, 2026-12-04: no oracle of a derived verb exists. `tests/support/oracles/` holds `glob`, `grams`, `grants`, `graph_walk`, `lexical`, `links`, `matcher`, `meeting_subgraph`, `postings`, `signals` and `vectors`, and no `derived`. No `DerivedContract` and no `tests/support/contract/` package exist; the conformance classes mix `StorageContract`, `GrantsContract`, `CursorContract` and `VidContract` (`tests/storage/test_conformance.py:66`, `:103`, `:183`). What is built is the `not_empty` clause and the vid series, both cited under Builds on. "Partly built" in [the ranked backlog](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md) row 96 means those two.

## Builds on

- [The listing spec](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), built. `ls` and `tree` take `after=` and `limit=` at the kernel (`src/vfs/base.py:865`, `:902`) and at the seam (`src/vfs/storage/protocol.py:167-187`), and a page carries `Result.next_after` (`src/vfs/results/envelope.py:386`). `tests/support/cursor_contract.py:1-7` pins that each paged listing equals itself asked whole, so this spec compares the two verbs and never a verb with itself.
- The `not_empty` clause, built: `delete` takes `cascade: bool = True` (`src/vfs/base.py:1114`), its docstring names `not_empty` (`:1131`), and it is pinned by `tests/support/storage_contract.py:870-875` on every conformance leg and by `tests/storage/database/test_trash.py:237`. Nothing here touches it.
- [The vid spec](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built and merged: every whole row of `ls` and `tree` carries a `vid`, a bare row none (its decision 4); `VidContract` pins it on every leg.
- The conformance harness: `StorageContract`, `GrantsContract`, `CursorContract` and `VidContract` mix into `TestMemoryConformance`, `TestSqliteConformance` and `TestPostgresConformance`; the memory class is in the `slow` tier and names `TestSqliteConformance` as the leg that proves the engine.
- The random grant worlds: `tests/support/grant_worlds.py` with `LAYOUTS`, `SIBLINGS` (`:47-66`) and `SUBJECT_SETS` (`:74`), and the replay helpers `_replay` and `_authority` of `tests/storage/database/test_rights.py:102`, `:121`.
- Units of this conversion, each written, not reviewed and not built: [unit 179-1](../2026-11-25-the-conformance-battery-is-split-by-kernel-operation-with-no-test-lost/spec.md) splits the contracts into a package; [unit 179-10](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md) composes `tree`, `copy`, `glob`, `grep` and `edit` in the router; [unit 169-1](../2026-11-25-the-meta-root-is-synthesized-and-refuses-every-write-beneath-it/spec.md) keeps `/.vfs` out of `ls /` and `tree /`. None has landed, so this unit lands first and adds a mixin of its own (decision 4).

## Terms

- **Oracle.** A readable reference implementation under `tests/support/oracles/`, kept only where a parity test reads it, shipped in no wheel (AGENTS.md, Tooling).
- **Push-down.** A storage's own answer to `tree`: one subtree select, `tree_rows` (`src/vfs/storage/backends/database/listings.py:146`).
- **Drained.** A listing asked page after page, each page `after=` the `next_after` of the one before, until `next_after` is `None`.
- **Partial view.** What a named caller under a restrictive posture sees: whole rows where it holds `read`, bare rows (`path` and `kind` only) where it holds `list` or where a hidden directory is the road down to a row it may see, and nothing elsewhere.
- **Held.** A caller holds a path when it holds `list` or more on it.

## What the code does today

- `ls` lists a directory by `parent_id`; under a partial view "a road directory lists like any directory, a row the caller holds only `list` on shows bare, and a hidden child directory shows as a bare name only when it is itself on the road" (`listings.py:90-93`), at any depth (READ).
- `tree` reads the subtree in one select bounded at `max_depth` (`_subtree`, `listings.py:407-421`, the bound at `:420`) and, asked whole, shows each visible row's hidden ancestors as bare road rows (`:205-218`). A page draws its roads the same way: from the rows in hand and, for a prefix of the page's key, from `_roads_among` (`:365-392`), which reads the same bounded subtree statement (READ).
- `tree` orders by the binary-collated `path` column (`listings.py:6-8`). Path order is not the order of a depth-first walk: `/t/a-x` sorts before `/t/a/b`.

## The problem

Spec 181 calls `tree` derived: built from kernel calls, storing no fact of its own. Nothing in the tree says what it is derived from, and no test would see a push-down depart from it. The existing `tree` tests compare against hand-written path lists of a few rows (`tests/support/storage_contract.py:531-584`), and none is asked at a partial view against `ls`. Three pieces of work will change or replace the push-down: [the shallow tree page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md), [the Postgres subtree range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md) and unit 179-10. Each needs a referee whose answer is right by construction, at a partial view, where a wrong row is a leak.

The composition is the definition and never the product: at the reference deployment's 1,000,000 directories, `tree` composed from `ls` is one call per directory, where the push-down is a fixed handful of statements a call (see Cost).

## Decisions

1. **The oracle lives in `tests/support/oracles/derived.py`, as an async function over the storage seam.** Reason: AGENTS.md places the readable reference implementations there, and they ship in no wheel; the seam is where the push-down lives, and the kernel routes `tree` to one storage call. The package docstring of `tests/support/oracles/__init__.py` gains one sentence: an oracle may compose the seam's own verbs and still imports nothing of `vfs.native`, which `tests/test_oracles.py` enforces over every module of the package.

2. **The `tree` oracle is `ls` repeated, drained, and sorted by path.** `tree(storage, path, *, max_depth=None, limit=None, columns=None, authority=None) -> Result` asks `ls(path)` at `columns` and `authority`, drained at `limit`. A refusal of any `ls` is its answer. A single row whose path is `path` and whose kind is not `directory` is its answer, since `ls` of a file lists the file. Otherwise, from `path` at depth 0, a row at depth `k` is kept, and listed in turn when it is a directory and `max_depth` is `None` or `k < max_depth`; a bare road directory is listed like any other. The rows are returned sorted by `str(row.path)`. Reason: `tree_rows` promises "every row beneath *path*, in path order, to *max_depth* levels" (`listings.py:160`), and Python's code-point order of a `str` is UTF-8 byte order, the binary collation of the column. The oracle takes no `after`, because it compares whole drains, and no `max_depth` below 1, which the push-down refuses `invalid` (`storage_contract.py:575-579`).

3. **`tree` and its oracle are compared whole, row for row, whole and drained.** Each side's rows are compared as `[row.model_dump() for row in rows]`, in order, so every field, the populated mask and the `vid` count; each refusal as `[(error.kind, error.path) for error in errors]`. The test asks `storage.tree` at `limit=None` once and at `limit=1` page after page, and compares each with the oracle at the same `limit`. Reason: "row for row" at a partial view means the mask too, since a leak is a field populated where it should be bare; `limit=1` puts a key after every row in both verbs' cursors, the case the road rule is hardest on.

4. **The parity tests are a contract mixin, `DerivedContract`, in `tests/support/derived_contract.py`, mixed into the three conformance classes.** Its fixed world is built through the seam as the system actor: `/t/a/b/c.txt`, `/t/a/b.txt`, `/t/a-x/é.md`, `/t/h/secret.txt`, `/t/h/pub/ok.txt`, `/t/h.1`, `/t/h.2`, `/t/d.1`, `/t/z.txt`, `/t/d/x.txt` (granted to `bob` and then deleted), `/t/bin.dat` (bytes), the empty directory `/t/empty`, the directory `/t/gone` holding `f.txt` and `g/h.txt` and deleted with its cascade, and the file `/t/f0.txt`, deleted. The posture at `/` is `none`; `bob` holds `read` on `/t/a` and `/t/h/pub`, and `list` on `/t/a-x`, `/t/z.txt`, `/t/h.1`, `/t/h.2` and `/t/d.1`. Reason: `CursorContract` and `VidContract` are mixed the same way, so the Postgres leg runs it and checks the byte order of `é` and `-` on a server collation. The names hold a sibling that sorts before `/` (`a-x`), a file beside a directory of the same stem, a non-ASCII name, a road directory (`/t/h`) with listed siblings that sort just after it, so a page's key is a road's door (`/t/h.1` follows `/t/h`), a list-only file and directory, tombstones in the range, and a grant on a deleted file (`/t/d/x.txt`) beside a listed `/t/d.1`. Unit 179-1 has not landed, so the mixin is a module of its own; that unit moves its rows when it lands.

5. **A seeded test runs the oracle over random grant worlds, in the heavy tier.** `tests/storage/database/test_rights.py` gains `test_tree_lists_what_ls_repeated_lists_in_every_world`, marked `slow`: one world of each layout drawn from `random.Random(TREE_WORLD_SEED)`, replayed with `_replay`, the layout's second file deleted, `tree /` compared with the oracle for the system actor and each of `SUBJECT_SETS` through `_authority`, at `(max_depth, limit)` of `(None, None)`, `(None, 1)`, `(1, None)` and `(2, None)`: 48 comparisons, counted by the test. Each comparison applies decision 6's rule with `held` read from the grants oracle as `set_rank(world, subjects, path) >= LEVEL_RANK["list"]`, always true for the system actor. The test asserts the rule dropped at least one row. `TREE_WORLD_SEED` is 2: over these 48 comparisons the rule drops 10 rows at seed 2, 13 at seeds 7 and 9, and none at seed 181 or at seeds 1, 3 to 6, 8 and 10 to 12, and no seed of those thirteen differs once the rule is applied (EXECUTED, 2026-12-04, memory leg). Reason: the random worlds hold nested postures, group memberships and owner floors that no fixed world states, on the memory leg where `_replay` builds them; a seed that draws no road past the bound would leave the rule untested, which the earlier draft's seed 181 did at depth 2 alone.

6. **Under `max_depth` at a partial view, `tree` is compared with the oracle less its roads past the bound, and the difference is pinned as `dev` answers it.** `ls` names a hidden child directory "when it is itself on the road" to a row the caller is shown, at any depth. The push-down bounds its subtree select at the depth and draws a road row only as a hidden ancestor of a row that select read, whole or paged. So a hidden directory whose shown rows all lie deeper than the bound is in `ls` and not in `tree`: on the fixed world `bob`'s `tree /t` at `max_depth=1` holds no `/t/h`, whole or paged, where `ls /t` lists it bare. A road directory and a directory the caller holds `list` on are the same bare row by design, so the oracle cannot answer as the push-down does; it stays `ls` repeated, and the module gains one helper the comparison applies to the oracle's rows: `without_roads_past_the_bound(rows, held, root, max_depth)` drops each `directory` row that `held` refuses, beneath which no row of `rows` is held, and which itself or a row beneath it sits at `max_depth` below `root`, where the oracle stopped listing; it keeps the order of the rest. At `max_depth=None` it drops nothing, and at the system actor, who holds every row, neither rule drops anything, which each parity case asserts. The rule does not drop a road inside the bound: on the fixed world it keeps `/t/d` at `max_depth=2`, which decision 10's rule alone may drop, and the named test asserts so. Reason: no code under `src/` changes here; an exact rule keeps the difference from growing, since a `tree` that dropped a held directory, or a road above a row of its own answer, still fails. Precedent: `_expected` of `tests/storage/database/test_rights.py:128-133`, which draws a road set from the grants oracle the same way.

7. **No code under `src/` changes.** No router fallback is built from the oracle, no docstring changes, and the push-down is not touched. Reason: every shipped backend answers `tree` natively; a composed `tree` is unit 179-10's, held to this oracle except at the bound of decision 6.

8. **Each test is seen failing by a mutation, applied to a backed-up copy and restored from it.** The mutations: of the storage, the whole `tree` answer of `tree_rows` with its last row dropped, a road row given a field, or its sort reversed; of the oracle, the sort dropped, descent one level past `max_depth`, the rule of decision 6 dropped or widened to every road inside the bound, the rule of decision 10 dropped or widened to ignore the grant roots, and the drain's limit and cursor checks dropped. Reason: the push-down already exists, so a parity test written first passes at once; a test that no mutation turns red pins nothing.

9. **This spec owns the definition of `tree` as a composition; unit 179-10 owns the composed verbs and the definitions of `copy`, `glob` and `grep`.** Its decision 5 states the same walk ("Tree walks directories with batch `ls`, then yields full path order", road directories kept bare and descended, descent stopped at `max_depth`); where the two texts differ inside that claim, this oracle's text stands. Outside the claim, the batching of its walk, its page, the trash view and a road past a depth bound (decision 6) are that unit's. The `edit` definition is the draft named in the first paragraph.

10. **At a partial view, `tree` is compared with the oracle less its roads to granted rows since deleted, and the difference is pinned as `dev` answers it.** `ls` draws its roads through `Visibility.road`, which puts the ancestors of every grant root it finds stored on the road, and finds them with `rows_by_path`, tombstones included (`src/vfs/storage/backends/database/rights.py:632-633`, `:673-679`, READ at `cc8ad16a`), against its own docstring, "Live rows lead the way". `tree` draws a road only above a row it returns. So a hidden directory whose only reason is a grant on a deleted row is in `ls` and not in `tree`: on the fixed world `bob`'s `ls /t` lists `/t/d` bare and `ls /t/d` answers an empty success, and `tree /t` holds no `/t/d`, whole or paged (EXECUTED, memory, SQLite-file and Postgres 19 legs). `tree` is the right answer and `ls` the wrong one; this landing changes no verb, so the defect is the draft [ls draws no road through a grant on a deleted row](../2026-12-04-ls-draws-no-road-through-a-grant-on-a-deleted-row/spec.md), and the comparison states the difference by a second rule: `without_roads_through_deleted_grants(rows, held, roots)` drops each `directory` row that `held` refuses, beneath which no row of `rows` is held, and beneath which every grant root the caller holds at `list` or more is a deleted row, at least one. `roots` maps each root to whether its row is live, and the test supplies it from what it knows of its world. A comparison applies this rule first, then decision 6's. The rule cannot hide a wrong `tree` where it has nothing to state: with the deleted grant marked live it drops nothing, which the named test asserts. The seeded test of decision 5 does not apply it: the generator never deletes a granted row on the seeds tried (seeds 1 to 40 by the code review, EXECUTED), and supplying `roots` for a subject set would need the grants oracle to state a set's listing roots, which it does not, so the case is not drawn there and the seeded test is left as it is. When the draft lands, this rule and its named test are deleted. Reason: as decision 6.

## Cost

Nothing ships: no statement, loop or structure is added under `src/`, so no multiplier of the reference deployment applies to the product.

The tests' own work, by count. On the fixed world, one comparison drains `ls` once per directory listed: at most seven directories under `/t`, so at most eight `ls` calls whole and, at `limit=1`, one page per row and one per directory, about 40 calls with the rows added for the two differences and the door. Each `ls` is a fixed number of statements (the listing spec's measured table). The twelve parity cases make under 400 `ls` calls a leg. The seeded test is 48 comparisons on the memory leg alone, `slow`. The rule of decision 6 is in memory: one pass over a comparison's rows for each directory the caller does not hold.

The figure recorded for unit 179-10: the oracle makes one `ls` a directory, so a whole-corpus `tree` composed its way at 1,000,000 directories is 1,000,000 calls, against the push-down's handful of statements; unit 179-10's batched walk, 256 parents an `ls`, is at least 3,907 calls. That profile is the oracle's own, and the oracle ships nowhere.

## Left as it is

- **A road directory past a depth bound.** Both answers stay as `dev` gives them, and the comparison states the difference (decision 6).
- **The trash view and a meta root.** `ls` of `/.vfs/trash` lists the tombstoned roots at every depth, so it is not `ls` repeated, and no oracle claims it. The comparisons run at `/t` and at `/`.
- **The kernel across mounts.** `tree` crossing a mount is not compared with `ls` repeated (choice 3).
- **The push-down.** Its statements and costs are unchanged; the cursor contract holds them.

## Tests

In `tests/support/derived_contract.py`, class `DerivedContract`, run on the memory, SQLite-file and Postgres legs through `tests/storage/test_conformance.py`:

- `test_tree_equals_ls_repeated`, parametrized over the authority (`system`, `bob`), `max_depth` (`None`, 1, 2) and `limit` (`None`, 1): twelve cases at `/t`, by decisions 2, 3 and 6. In the four cases at `max_depth=None` the rule's output equals its input.
- `test_tree_under_a_depth_bound_omits_a_road_that_leads_past_it`, by decision 6: for `bob`, `ls /t` holds `/t/h` with the mask `path` and `kind`; `tree /t` at `max_depth=1` holds `/t/a`, `/t/a-x`, `/t/d.1`, `/t/h.1`, `/t/h.2`, `/t/z.txt` and no `/t/h`, whole and drained at `limit=1`; the oracle at `max_depth=1` holds those, `/t/d` and `/t/h`, and after decision 10's rule the depth rule drops exactly `/t/h`; at `max_depth=2` `tree` holds `/t/h` and the depth rule drops nothing, and alone it keeps `/t/d`. For the system actor the oracle and `tree` hold the same 10 rows at `max_depth=1`.
- `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not`, whole and paged, by decision 10: for `bob`, `ls /t` holds `/t/d` bare, `ls /t/d` is an empty success, `tree /t` holds no `/t/d`, the rule drops exactly `/t/d` from the oracle, and with the grant marked live it drops nothing.
- `tests/test_oracles.py::test_a_drain_refuses_a_page_over_its_limit_or_a_key_that_does_not_advance`, two cases: the oracle's one drain helper, which every drain of the oracle and of these tests uses, fails at once on a page over its limit or a cursor that repeats a key.
- `test_tree_of_a_file_equals_ls_of_it`, at `/t/a/b.txt` for both authorities and at `/t/z.txt` for `bob`, where the row is bare.
- `test_tree_refusals_equal_ls_refusals`: `/t/nope` for both authorities and `/t/h/secret.txt` for `bob` are `not_found` from both.
- `test_tree_with_columns_equals_ls_repeated_with_columns`, at `columns={"size_bytes"}`, for both authorities.

In `tests/storage/database/test_rights.py`: `test_tree_lists_what_ls_repeated_lists_in_every_world`, marked `slow`, by decisions 5 and 6.

`tests/test_oracles.py::test_oracles_import_nothing_from_the_seam` covers the new module unchanged. The partial-view cases are the leak pin of `tree` against `ls`: a row or a field `ls` withholds from `bob` that `tree` returns fails decision 3's comparison.

## Scope

In: `tests/support/oracles/derived.py`, new, holding the oracle and the rule; one sentence in the docstring of `tests/support/oracles/__init__.py`; `tests/support/derived_contract.py`, new, with the import and the three class lines of `tests/storage/test_conformance.py`; one test and one seed constant in `tests/storage/database/test_rights.py`.

Out:

- The `edit` oracle and its parity tests: [the edit draft](../2026-12-04-the-edit-verb-is-pinned-to-its-definition-by-an-oracle/spec.md).
- `delete(cascade=False)` and `not_empty`, built and pinned.
- A `tree` composed in the router: unit 179-10.
- An oracle for `copy`, `glob` or `grep` as a composition.
- A `tree` and an `ls` that agree on a road past a depth bound (choice 4).
- `ls` that draws no road through a grant on a deleted row: [its draft](../2026-12-04-ls-draws-no-road-through-a-grant-on-a-deleted-row/spec.md) (choice 6).
- `tree` across mounts at the kernel: [the mount-point listing draft](../2026-11-21-a-listing-at-a-mount-point-is-read-again/spec.md) first (choice 3).
- The definition sentences of the kernel's `tree` and `edit` docstrings (choice 1).

## Earlier decisions this reverses

- Spec 181 section 5 wrote a docstring sentence for `tree`; it is not written (choice 1).
- The earlier draft of this spec held `tree` and `edit` in one landing after the vid series (its choice 2); the vid series has merged, and the landing is cut to `tree` (choice 2).

## Not checked

- The rows of Tests were the probe of this amendment, run on 2026-12-04 at `bd9bc4d1`: every row passes on the memory, SQLite-file and Postgres 19 legs, and no difference between `tree` and the oracle beyond decision 6's was found (EXECUTED); the code review then found decision 10's on a world these rows did not draw, and the rows now draw it. Postgres 15 to 18 were not run.
- That the rule of decision 6 is exact on every world rests on the reading of `tree_rows` and `_roads_among` and on the worlds the tests draw; no proof was made.
- `tree` against `ls` repeated at the kernel across nested mounts.

## Choices to confirm

none: each choice below is ruled, with the side taken and the side not taken.

1. **The kernel's `tree` docstring does not state the definition.** Taken: no sentence; the definition lives in the oracle module. Not taken: spec 181's sentence in `src/vfs/base.py`, which is held at its exact line count by `MODULE_LINE_BASELINE` (3,222 on `dev`, `tests/lint/allowlist.py:27`) and would run the docs gate; it can be added later with nothing to undo.
2. **One pull request now, for `tree` alone.** Taken: the `tree` half lands now; the vid series it waited on has merged, so "after the vid landing" is now, and the `edit` half is cut to its own draft for the time box, sharing the oracle module and the mixin. Not taken: one pull request holding both halves.
3. **`tree` is not compared with `ls` repeated at the kernel across mounts**, until the mount-point listing draft lands. Not taken: a kernel-level row over a nested mount now, with the known divergences marked.
4. **At a depth bound, neither verb changes**, and the comparison states the difference by an exact rule and one named test (decision 6). Not taken: the `tree` push-down changed to list the road, which reads past the bound the shallow tree page spec is written to avoid.
5. **The definition of `tree` as a composition is owned here**, inside the claim of decision 9. Not taken: unit 179-10 owning all five definitions, with this oracle one fixture among its tests.
6. **A road through a grant on a deleted row: no verb changes in this landing**, and the comparison states the difference by an exact rule and one named test (decision 10); `tree` is right and `ls` is fixed by its own draft. Not taken: `ls` fixed in this pull request, which changes `src/` in a landing that is tests only.

## One line

A readable oracle defines `tree` as `ls` repeated and sorted by path, and a conformance mixin on every leg, with a seeded test over random grant worlds, holds the push-down to it at the system actor and at partial views, with the two roads `ls` draws and `tree` does not, past a depth bound and to a deleted grant, pinned as differences.
