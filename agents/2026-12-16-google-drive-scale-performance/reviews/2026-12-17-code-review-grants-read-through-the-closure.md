# Code review of grants read through the closure: no leak, one wrong listing fixed, and a gate that trades blocks for bytes

Written on 2026-12-17. It covers `perf/arch-1-grant-materialization` as specified again in [grants read through the closure](../specs/grants-read-through-the-closure.md), between its base `8ec2fb58` and `3fc4493e`, and the fixes made after it. Against the base the reviewed head changes 8 files under `src` (1,118 lines added, 56 removed) and 13 under `tests` (2,630 added, 190 removed). It answers the design question of [the review of the repair](2026-12-17-code-review-repair-of-the-stored-grants-change.md): the per-caller stored rows, their three tables, the background writer, the queue, the sweep and the stamp bit are gone. Every figure below was executed at `3fc4493e` on SQLite and on PostgreSQL 16.16, 17.12, 18.7 and 19.0 unless a line says it comes from a benchmark file. PostgreSQL 15 ran only in the pull request's own checks, which passed on that head. The scripts are in [repro/rev138c](repro/rev138c).

## Verdict

- **Security.** No leak was found. A randomized judge written apart from the change's own tests compared `stat`, `ls` whole and at 1, 2, 7 and 100 a page, `glob`, `grep` and its count, hybrid `search` with its scores, `tree`, the trash listing and `traverse` on 21 PostgreSQL worlds and 6 SQLite worlds, for callers of 3, 6, 250 and 2,000 grants beyond their groups': 0 differences from the judge. A caller of 8 pieces is sent its pieces and a caller of 9 reads its grants in the statement, and the two agree.
- **Correctness.** One wrong answer was found, in the listing statement, and is fixed below: a hidden directory on the road could be dropped from `ls` when a sibling's name was its own name followed by a byte that sorts below `/`. Nothing leaked; the listing was short.
- **Scale.** The grants read costs about 5 blocks per 1,000 grants and about 6 per principal once the grants' pages are marked all-visible, on every version tested. In 36 plan runs (four versions, grants tables of 1,000, 100,000 and 1,000,000 rows, statistics absent, fresh and stale, plans custom and generic) no plan read the grants whole, read them per candidate, or spilled to disk. No read waited on an open grant, revoke, membership change or posture change.
- **Design.** The change lands with the fixes below. The engine difference is two decisions on one existing profile fact, both in `Visibility`; no caller branches on the engine. Nothing of the stored-rows design remains in names, tables or parameters.

## What the change costs and saves

Counts from `results/fb642216_postgres_small.json` against `results/7e3d8c75_postgres_small.json`, and the same for SQLite.

| Row, PostgreSQL | Blocks, base to head | Bytes sent, base to head |
|---|---|---|
| `ladder_traverse_g10000_warm` | 25 to 375 | 660,695 to 735 |
| `ladder_grep_g10000_warm` | 151 to 542 | 661,811 to 1,851 |
| `ladder_search_lexical_g10000_warm` | 37,578 to 72,014 | 3,023,692 to 3,662 |
| `ladder_search_vector_g10000_warm` | 131,921 to 167,094 | 5,934,008 to 2,913,978 |
| `rights_ls_users_gdrive_50` | 37,272 to 375 | 81,154 to 2,234 |
| `rights_ls_users_gdrive_1000` | 31,213 to 1,858 | 89,889 to 806 |

- **The trade.** A PostgreSQL statement of a caller of many grants reads the grants where the base was sent them. The blocks rise and the bytes fall by two to three orders. The benchmark's ladder checks hold blocks to at most twice per tenfold grants; the base met them only by sending the grants as bytes. The nine gated rows of this trade are accepted with bounds in `bench/accepted.py`.
- **The listing.** `ls` of a directory of mostly hidden children costs what the roads it finds cost, where the base probed every hidden child. The statement returns every child and the hidden ones are dropped after it, as on the base, so the bytes received stay at about 410,000 on `/users`.
- **SQLite.** Every caller is sent its pieces, as on the base, and no row costs more than the base. Three ladder ratios rise although every count fell, because the low rungs fell furthest (lexical search at 1,000 grants 324,400 to 134,100 steps, at 10,000 grants 955,000 to 872,500).
- **A first call on a new connection** sends about 1,170 bytes more and issues three statements fewer (23 to 20): the cold resolution is folded into fewer, longer statements.
- **Two `glob` rows are not this change.** `glob_all_headers_paged_gdrive_1000` (1,777 to 5,085 blocks) and `glob_team_scoped_gdrive_1000` (883 to 4,129) send identical statements on both heads and hold no rights term. Both snapshots hold 40,500 entries; the head's heap is 4,091 pages against 5,478, and the planner reads it whole where on the base it joins three indexes.

## Findings

### 1. A stopped walk misjudged a child whose subtree sorts after a later sibling (critical, wrong result; fixed below)

`roads.py` asked a hidden child alone about its subtree only when the child's own path sorted after the point a walk had stopped. A child's subtree sorts after every sibling whose name is the child's name and a byte below `/`: `a` and `a!`, `docs` and `docs-old`, `src` and `src.bak`. A walk could stop inside the sibling's subtree before it reached the child's, and the child was then judged off the road. With `/d/a/sub` and `/d/a!` open to everyone, `ls /d` returned `/d/a!` alone, whole and paged, while `stat /d/a` and `glob` showed `/d/a`. The base and SQLite returned both. Reproduction: [repro/rev138c/road_order.py](repro/rev138c/road_order.py).

### 2. No test told that bug from its fix (minor, tests; fixed below)

All 253 tests of the five touched files passed with the bug and with the fix. Five other mutants were killed: the probe past the everyone walk dropped, `joined` dropped from `judged_by_rows`, the refusal of a folder joined outside the seal dropped, the widened legs' exclusion of granted rows dropped, and the walk's last step dropped.

### 3. A closure rebuild swallowed a refusal after deleting rows (minor, robustness; fixed below)

`_rebuild_member_closures` returned on a refused walk with the member's closure rows already deleted, and `remove_member` then committed. Reads stayed right, because a caller whose closure lacks a membership is sent to the walk. No input was found that reaches the refusal.

### 4. A plan pin asserted a plan shape (minor, test durability; fixed below)

`_read_once` required every plan node on the grants to name the key. At 2,500 grants a principal in a table of 1,000,000 rows every version sometimes read the key through a bitmap, whose heap node names no index.

### 5. The grants read is index-only (question, scale; noted in the docstring)

Until a vacuum marks the grants' pages all-visible, the read fetches one heap block per grant row: 50,749 blocks for 50,000 grants over 100 principals before, 837 after. Rights change a few times a day, so this is a window after a bulk change of grants and not a steady state.

### 6. Found on the base as well, and left

- `tree` with no statistics: 9,438,119 blocks at 1,000 grants over 4,000 files on the head; on the base the same call ran past 90 seconds and was stopped.
- A generic plan of `search` reads the entries whole in its everyone leg, on both heads.
- Search costs about 8 blocks per grant range on both heads: at 10,000 grants one statement and 86,053 blocks on the head against 109 statements and 75,676 blocks on the base.

## Clean, executed

- The judge against every verb, the 8-piece threshold, and the same worlds on SQLite, as under the verdict.
- Locks: with a writer paused before its commit inside a grant, a revoke, `add_member`, `remove_member` and `set_posture`, every read returned in 0.01 to 0.05 seconds.
- Plans on four versions, as under the verdict. Two reads of the entries whole were seen: the listing's read of a directory holding a third of the table, which reads only what it returns, and the search leg of finding 6.
- A caller of 1 or of 8 grants, PostgreSQL 19: `ls /` is 2 statements and 23 blocks against 3 and 10 to 12; a paged `ls` of a directory is 7 statements against 17, and 136 blocks against 91 with custom plans and against 4,079 with generic ones.

## Clean, by reading

- The legs of the visible set are disjoint: the everyone leg leaves out the sealed region, and the joined leg is disjoint from the rest because a folder joined outside the seal sends the caller to the bound path.
- The statement reads the grants at the levels the resolver accepts for the verb. No write verb reaches a statement that reads them.
- The resolution and the statements of one verb share one snapshot. The cache key changes on every closure change, and closure writes serialize behind the revision bump.
- The schema and the bounds are bound or quoted, never interpolated, and the schema is part of a compiled statement's cache key.

## Not reached

The memory of a multirange of 50,000 grants (no spill was seen); the cost of the fallback on a directory with many children whose first row beneath is trashed; a restore beneath a trashed directory; vector-only search; the vector write row's claim of index randomness; SQLite benchmark counts beyond the result files.

## Fixed on the branch

- **Finding 1.** The statement compares the end of the child's subtree with the stop, not the child's own path (`d730bcfb`). A stop that equals that end is a sibling's key past everything beneath the child, so the comparison stays strict. The three `rights_ls_users` rows measure the same statements and blocks before and after: 7 statements; 375, 669 and 1,858 blocks. The benchmark's `/users` holds no names that interleave this way, so only the test exercises the corrected case.
- **Finding 2.** `test_a_walk_stopped_inside_a_later_siblings_subtree_leaves_the_hidden_child_before_it_unsettled` lists four directories whose children are `a`, `a!`, `a-`, `a.b`, `a-!`, `a-.` and `a0`, two for the owner's walk and two for the everyone walk, whole and at 1, 2 and 7 a page, against the same listing settled by the base's road check. Before the fix it failed in all 16 combinations on PostgreSQL. Putting either old comparison back fails it.
- **Finding 3.** A closure that cannot be recomputed refuses the removal, and the transaction rolls back with the rows it deleted (`0ff33b7d`). The test that pinned the swallowed refusal now asserts the refusal and that the memberships and the closure rows stand unchanged.
- **Finding 4.** The pin reads a bitmap heap scan over bitmap index scans of the key as a read of the key, and still refuses a read of the grants whole, a read through any other index, a read per candidate, and loops other than one per principal (`a638e78c`). With index scans turned off for the run the old pin failed and the new one passed; with bitmap scans off as well the new one failed on the whole read. The listing's plan pin takes the same reading.
- **Finding 5.** The docstring of `_held_where` says what the read costs before and after a vacuum (`417f9034`).
- **The gate.** The nine rows of the trade are entered in `bench/accepted.py`, each bounded about a tenth above its measured value. The four first-call rows and the two `glob` rows were accepted after this review and are entered beside them, the two `glob` rows for now, until the base is measured again on a snapshot built the same way. With the fifteen entries `compare --strict-gate` against the base passes on both engines.

The five touched test files pass on SQLite (235) and on PostgreSQL 16, 17, 18 and 19 (20 each on the engine leg). The result files stay those of `fb642216`; the fixes change no statement the benchmark sends except the two comparisons of finding 1.

## Left as found, and why

- **The listing returns every child.** Dropping the hidden children inside the statement would need a page to report where its read stopped. It is the largest cost left against the stored rows (about 410,000 bytes received against 6,225) and is a change of its own.
- **`glob` and the SQLite listing keep the base's road check.** A glob's candidates are not one directory's children, and two hand-written SQLite forms of the listing statement cost more steps than the base on both directories measured.
- **The vector leg is still sent the caller's pieces on PostgreSQL**, a statement a clause. It is a question of ranked search under a filter and is specified with the search changes stacked on this one.
- **The findings under 6** are the base's and are written as specs of their own.
