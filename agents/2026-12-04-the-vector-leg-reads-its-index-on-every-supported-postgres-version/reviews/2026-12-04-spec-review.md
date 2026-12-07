# Spec review: The vector leg reads its index on every supported Postgres version

Reviewed: [the spec](../spec.md), an uncommitted draft over `673430b5`. This review was not made by a fresh reader: it was written in the same work that wrote the spec, against the `spec_review` checklist, and is recorded as such; a fresh reader's review before the pull request is still owed under AGENTS.md. Read with it: [probe 1](../probe-01-what-it-shows.py) and [its output](../probe-01-before.txt), [probe 2](../probe-02-the-inner-shape-against-today.py) and [its output](../probe-02-output.txt), [the draft on stable answers](../../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), [the hybrid pin's spec](../../2026-12-04-the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index/spec.md), [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the constitution](../../../context/standards/constitution.md), [AGENTS.md](../../../AGENTS.md), and the live tree. Probes run: the cited lines `search.py:578-683`, `backend.py:690-693`, `dialects.py:430` and `dialects.py:537-552`, `tests/lint/test_code_shape.py:83` were read and say what the spec says; the inner read was compiled through SQLAlchemy on the Postgres and SQLite dialects; the inner read was planned on Postgres 15 and 16 at 2,000 files, the size test 1 names. Not reached: Postgres 17 and 18.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds, on probe 2's plans on 15, 16 and 19 (EXECUTED in the work, output READ) and the profile fact at `dialects.py:430` (READ); it keys on a declared profile fact and not on a server version, as AGENTS.md asks.
2. Decision 2: holds, on probe 2's 100 of 100 equal statements on 19 against 49 of 100 for a plain inner cut (READ); the option not taken is named with its count.
3. Decision 3: holds; the deepen test at `search.py:661` compares each list's length with the window, and the outer cut keeps each list at most the window, so the deepen rule reads as before (READ, INFERRED).
4. Decision 4: holds, on probe 2's filtered rows, about 1,040 chunk rows read per statement on each version (READ).
5. Decision 5: holds; SQLAlchemy renders `FETCH ... WITH TIES` for SQLite as well, which SQLite would refuse, so the branch on the profile is required and not a preference (EXECUTED, compiled).
6. Decision 6: holds; `search.py` is 990 lines against a ceiling of 1,000 and holds no baseline entry (READ).
7. Decision 7: holds as a statement of the consequence; see L2 for the edge case it should name.
8. Decision 8: holds; see L1 for the docs gate.

## Acceptance criteria, countable as written

1. Test 1: countable, a plan string per captured statement; the size 2,000 was not measured for the inner read when the draft was written (M1).
2. Test 2: countable, a compiled string.
3. Test 3: countable, a compiled string.
4. Test 4: countable, the existing pass and recall counts on three servers.
5. Test 5: countable, the existing SQLite tests.

## The diagram and the scope

The diagram: none; the spec template under `agents/` carries no Architecture section, and the change adds no component.

The scope: one landing, two source files and their tests, green at its end.

The dependencies: the hybrid pin's spec, built on pull request 74's branch, on which this branch is cut; no unbuilt dependency.

## Scale and the production posture

Each vector statement gains one subquery and one bind; no list grows with batch size, and the allow-list chunk stays sized by `membership_budget` with its 32-bind reserve (READ). The rows read per call move from every chunk to the window and its edge's ties on 15 and 16 (EXECUTED in the work). A tie group at the edge is read whole by the inner read, as by today's incremental sort on 17 to 19; the outer cut keeps the rows sent to the client at the window (INFERRED).

## Constitution and CLAUDE.md checks

The spec composes the Entry and Candidate primitives already in the leg and adds no first-class thing. No numpy, no scale cap, no version branch, counts and no clocks in every test named (READ).

## Premortem

1. The planner keeps the inner read off the index on 15 at the small store test 1 uses, so the test cannot pass after the change: M1.
2. asyncpg refuses the bound `FETCH FIRST ($n::INTEGER) ROWS WITH TIES` that SQLAlchemy renders, which probe 2 never sent, since it wrote the window's placeholder without a cast: the build's test 1 and the conformance pins run the compiled statement on a server, which closes it; a line under "Checked and found clean".
3. A store with many identical chunks, such as a thousand copies of one licence file, puts a large tie group at the edge: every version reads the group once, as 17 to 19 do today, and the client receives the window; a line under "Checked and found clean".

## Findings, most severe first

M1. [Tests](../spec.md#tests), test 1: the spec claims the test passes on 15 and 16 after the change at 2,000 files, but the inner read was measured only at 20,000. Evidence that closes it: the inner read planned on 15 and 16 at 2,000 files, through the index.

L1. [Not checked](../spec.md#not-checked): two docstrings under `src/vfs/` change and `scripts/docs.sh check` cannot run where the work is built. Fix text: "`scripts/docs.sh check` was not run: `bun` is not installed where the work was built; the two docstrings changed keep the shape of their neighbours."

L2. [Decisions](../spec.md#decisions), decision 7: under `relaxed_order` the index walk can return a row out of distance order, and then a row at the edge's distance can come after a nearer one. Fix text, appended to decision 7: "Under `relaxed_order` the walk can return rows slightly out of distance order; the inner cut stops at the first row whose distance differs from the k-th row's, so a tied row returned after such a row is not kept, on every version, whether today's incremental sort keeps the same row in that case is under Not checked."

## Checked and found clean

- The deepen rule, the per-clause merge and `_nearest` read the same lists as before, each at most the window long (READ, `search.py:651-683`).
- `EXACT_VECTOR_SCAN` still makes the pin exact after the change: with index scans off the inner read is a sort with ties kept and the outer order is today's (INFERRED).
- The bound `FETCH` is sent by the compiled statement in test 1 and in both pins on three servers, so a driver refusal fails the build's own tests (INFERRED).
- A large tie group: bounded at the client by the outer cut, read once in the engine as on 17 to 19 today (INFERRED).
- No sentence names a person or uses the first or second person; every paragraph is one line (READ).

## Disposition

M1: fixed: the inner read was planned on 15 and 16 at 2,000 files through `ix_vfs_chunks_embedding` for the plain and the wide statement, recorded in the spec's measured section. READ, confirmed.

L1: fixed: the fix text is under Not checked. READ, confirmed.

L2: fixed: the fix text is appended to decision 7. READ, confirmed.

## Verdict

Not yet: M1, the size of test 1 is not measured for the inner read.

2026-12-04, re-read on the amended draft over `673430b5`: Fit to build.
