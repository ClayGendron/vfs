# Brief: fix the review findings on pull request 138 of `claygendron/vfs`

You are the one fixer. Nobody else is using the machine. An independent review of the redesigned pull request
found one wrong-results bug and three small items. Fix exactly these, tests first, and nothing else.

## Where

- Checkout: `/tmp/claude-0/s/369549116152/scratchpad/wt/pr138`, branch `perf/arch-1-grant-materialization`,
  HEAD `3fc4493e`, clean, equal to the remote. CI is green on this head (14 checks, Postgres 15 to 19).
- Read first: `AGENTS.md` at the checkout root (the rules that bind every change: tests first, imports at the top,
  comments of at most 2 lines, no spec or story numbers in code or docstrings, count operations and never time,
  every shell command gets a timeout of about twice its estimate, `assert` narrows and never validates), and
  `context/standards/how-we-code.md`.
- The reviewer's scripts and logs: `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c/` (read only).
- Your scratch directory: `/tmp/claude-0/s/369549116152/scratchpad/agents/fix138c/`.

## The four fixes

**F1 (critical, wrong results). `src/vfs/storage/backends/database/roads.py`, `children_with_roads`, the lines
that build `past_own` and `past_open`.** They test `child > own_stop` and `child > open_stop`: whether the
child's own path sorts after the point a walk stopped. But a child's subtree (`c/...`) sorts after every sibling
whose name is `c` followed by a byte below `/` (space, `!`, `-`, `.`): `a` and `a!`, `docs` and `docs-old`, `src`
and `src.bak`. A walk can stop inside `a!`'s subtree before it reached anything under `a/`; `/d/a` sorts before
the stop, so no probe runs, the walk did not find it, and the verdict is FALSE where it should be TRUE or NULL.
`Rights.judged_by_rows` trusts FALSE, so a hidden directory on the road is dropped from `ls`, silently, while
`stat` and `glob` still show it.
- Reproduction (executed by the reviewer): `/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c/road_order.py`.
  World: root posture none; `/d/a/sub` open to everyone at read; `/d/a!` open at read; the caller holds one grant
  elsewhere. Head on Postgres: `ls /d` returns `['/d/a!']` (whole and at 1 and 2 a page). The base and SQLite
  return `['/d/a', '/d/a!']`.
- The fix the reviewer verified on a copy: test the end of the child's subtree, not the child:
  `child.concat(_ZERO) > own_stop` and the same for `open_stop`. Check the reasoning yourself before you apply
  it (a child is settled by a stopped walk only when its whole subtree lies before the stop), and check the
  boundary: a stop that equals `child || '0'` exactly.
- **Test first.** The present suite passes with and without the fix (the reviewer ran all 253 tests of
  `test_roads.py`, `test_grants_read.py`, `test_rights.py`, `test_ranges.py`, `tests/storage/test_grants.py` both
  ways). Write a test that compares `ls` against an oracle that does not use the statement (the base's road
  check, or the same listing on the bound path, or path-by-path `stat`), on worlds built to stop a walk with
  interleaved sibling subtrees: siblings `a`, `a!`, `a-`, `a.b`, `a0` where the hidden child sorts first and
  visible or open siblings use up the walk's steps; for the owner walk and for the everyone walk; whole, and at
  1, 2 and 7 a page. See it fail on the present code for the right reason, then fix. Put it where the existing
  oracle-backed listing tests live, in their style, running on both engine legs where they do.
- Correct the module docstring of `roads.py`: "a hidden child past the point a walk stopped" must say that it is
  the child's subtree that reaches past the stop.

**F2 is the test above.** After the fix, apply the reverse mutant (put `child > own_stop` back, then separately
`child > open_stop`) to a copy of the package and show your new test kills each. Never mutate the checkout: copy
`src/vfs` to your scratch directory and put the copy's parent first on `PYTHONPATH`.

**F3 (minor). `src/vfs/storage/backends/database/rights.py`, `_rebuild_member_closures`.** After deleting the
closure rows of the member and its descendants it calls `_closures`; when that returns a `ResultError` it
returns `None`, and `remove_member` commits with the rows deleted. Reads stay correct (the drift check sends
them to the walk), but the write has silently left the closure short. Make the refusal propagate so the
transaction rolls back and `remove_member` returns the classified error, the way the neighbouring code returns
refusals (read `remove_member_rows`, `add_member_rows` and how `_execute_write` treats an errors result, and
follow the existing pattern; do not invent a new one). Test first: force `_closures` to refuse (the existing
tests of the walk's depth refusal show how) and assert the write is refused and the closure rows are unchanged
afterwards. If you find the refusal truly cannot be made to propagate without a larger change, stop and report
that rather than building one.

**F4 (minor, test durability). `tests/storage/database/test_grants_read.py`, `_read_once`.** It asserts every
plan node on `vfs_grants` carries `Index Name == uq_vfs_grants_key`. At 2,500 grants a principal in a
1,000,000-row table, Postgres 16 to 19 sometimes choose a Bitmap Heap Scan over a Bitmap Index Scan on that key,
and the heap node carries no index name. The pin must keep saying what matters and stop saying what does not:
never a Seq Scan of the grants; the grants reached only through `uq_vfs_grants_key` (directly, or as the bitmap
index scan beneath a bitmap heap scan); no SubPlan; nothing per candidate; loops equal to the principals (and
to the points, in the scoped read). Do not weaken any of those. Show the loosened pin still fails on a statement
that reads the grants whole or per candidate (a mutant on a copy).

**F5 (docstring only). `ranges.py`, `_held_where`.** Add one or two sentences: the read is index-only, so it
costs about one heap block a grant row until a vacuum has marked the grants' pages all-visible, and the low
figure holds after it (measured: 50,000 grants over 100 principals, 50,749 blocks before, 837 after).

## Not to do

- No other change to source, tests, benchmark harness, `accepted.py`, `gate.py`, result files or the spec. The
  lead writes the spec note and the accepted entries.
- Do not touch `_opened_and_closures` or its drift legs.
- Do not run `uv sync`, `cargo build`, the whole suite, `scripts/ci.sh` or the benchmark's full run.
- Never edit, commit, fetch or push in `/home/user/vfs` or any other checkout. Do not push at all.
- Never `git checkout --`, `git restore` or `git stash` a file with uncommitted work.
- Post nothing to GitHub. Stop only processes you started.

## Running things

- `cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138 && uv run --no-sync pytest <files> -n 2 -p no:cacheprovider`.
- Postgres 16 at `postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`; 17, 18, 19 in Docker at ports 15417, 15418,
  15419, same role and database. Set `VFS_TEST_POSTGRES_URL` and add `-m postgres` for the engine leg. Always
  `PGPASSWORD=vfs` for `psql`. Do not stop the containers. Create only databases or schemas named `fx138c_*` and
  drop them when done. Do not touch `vfs_bench_tpl_*`.

## Before you hand back

1. The touched test files and `tests/storage/database/test_roads.py`, `test_grants_read.py`, `test_rights.py`,
   `test_ranges.py`, `tests/storage/test_grants.py`, on SQLite and on each of Postgres 16, 17, 18, 19: counts
   passed per version.
2. `uv run --no-sync ruff check src/ tests/`, `uv run --no-sync ruff format --check src/ tests/`,
   `uv run --no-sync ty check src/ tests/`, `uv run --no-sync pytest tests/lint -n 0 -p no:cacheprovider`.
3. Coverage of the files you changed is 100% from a run with `VFS_TEST_POSTGRES_URL` unset (the CI coverage leg
   has no server), using the project's own `--cov` configuration.
4. The six listing benchmark rows on Postgres did not get dearer by more than the probes the fix adds: re-measure
   `rights_ls_users_gdrive_50`, `_250`, `_1000` on Postgres with the harness (`bench/README.md`; environment
   `VFS_BENCH_LINUX_DIR=/tmp/claude-0/s/369549116152/scratchpad/deps/linux`,
   `VFS_BENCH_SNAPSHOT_DIR=/tmp/claude-0/s/369549116152/scratchpad/bench/snapshots`,
   `VFS_BENCH_PG_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/vfs`; write output only to your scratch
   directory) and give statements and blocks before and after. Before: 7 statements; 375, 669, 1,858 blocks.
5. Commit on the branch in small commits, each subject naming the change in words, no model name anywhere, in
   the style of `git log --oneline -8`. Leave the checkout clean. Do not push.

## What to return (your final message)

For each of F1 to F5: what you changed (`path:line`), the test and what it printed before and after, and the
mutant result. Then the per-version test counts, the lint, format, type and coverage results, the three benchmark
rows before and after, the commit list, and anything you found and did not fix. Short sentences. Report a failed
or skipped step plainly.
