# Spec review, third read: A mount with `schema=` on Postgres makes its schema at first touch when it is absent, and a role that may not make it is refused `unavailable` naming the schema and the privilege, never `internal`

Reviewed: the amendment of [the spec](../spec.md) in commit `5c086013`, read whole as `git diff 9c2c1a81 5c086013` over `spec.md`, by the reader of [the first review](2026-12-03-spec-review.md) and [the second read](2026-12-03-spec-review-second-read.md), who did not write the spec. The rest of the spec was not read again; the diff sent the read to `context/standards/constitution.md:93` and to [the drafted renderer spec](../../2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly/spec.md), whose existence alone was checked. Not read: any summary of the amendment. Probes run: one scratch script outside the repository, on a SQLite file at `bd9bc4d1`, recorded the engine's `rollback` and `commit` events and each `BEGIN` statement through a mount's first touch, fresh and reopened, and read the type of a kernel store's pool (EXECUTED: on both, three `rollback` events before the one `BEGIN IMMEDIATE`, then one `commit`; the store's pool is an `AsyncAdaptedQueuePool` with `checkedout`). No Postgres probe was needed. Not reached: the built two-pass code, which does not exist yet.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Do tests 11, 17, 25 and 28 now fail on a build that runs the step with the provisioning transaction still open, and pass on the right one?** Yes, on the mount and on the store. Three wrong shapes were tried against the wording. The step on the first pass's own open connection (the first review's H1) and the step on a second connection beside the open first pass each leave one connection checked out at the spy's call, so `checkedout() == 0` fails (INFERRED, decision 1 and the spy's wording). The step run before any first pass leaves no connection checked out, but no `BEGIN IMMEDIATE` (on SQLite) or `pg_advisory_xact_lock` (on Postgres) has yet been sent, so "a `rollback` event recorded after" that statement cannot hold (INFERRED). The right shape ends the first pass by the session's exit, which fires the engine's `rollback` event after the anchor and returns the connection, so both checks pass (INFERRED, decision 1; EXECUTED for the event and pool on today's code). The `rollback` check alone could be satisfied by the wrong shape: a first touch fires three `rollback` events before its first `BEGIN IMMEDIATE`, from the vector probe, the in-memory read and the file settings, which open sessions with `vfs_no_begin` (EXECUTED for the three events; their sources INFERRED from `engine.py:447-456`). The anchor "after the first pass's `BEGIN IMMEDIATE`" (tests 11 and 28) and "after the first `pg_advisory_xact_lock`" (tests 17 and 25) is what makes it bite; each of the four tests carries its anchor (READ). Test 28 names the store's engine, `store._engine_core().engine.sync_engine`, so the check reads the store's pool and not the mount's (READ).
2. **Does the "step ran" mark as a local leave nothing behind a refused call?** Yes as written: decisions 1 and 7 make it a local of one call of `_verify_or_provision` or `_verify_or_make`, passed to its second pass and never kept on the host or the store, so the next call starts unmarked and runs the step once (READ). No test pins the call after a refusal; L1 gives the one sentence that would.
3. **Did the amendment introduce anything a builder would have to guess?** No. How the mark reaches the second pass (an argument, or a loop of two iterations) is left open, and both have one observable behaviour, which the tests read (INFERRED). The outcome, Left as it is and One line now say "its `retryable` field false" and name Article 2's sentence at `constitution.md:93` (READ, the line as quoted). Test 16's added count, one `BEGIN IMMEDIATE` on a fresh first touch and on a reopen, is true of today's code (EXECUTED).

## Findings of the second read, closed or not

1. M1: closed. Tests 11, 17, 25 and 28 each check at the spy's call that the pool holds no checked-out connection and that a `rollback` event followed the first pass's anchor; the two checks together fail all three wrong shapes and pass the right one (question 1).
2. L1: closed in decisions 1 and 7.
3. L2: closed in test 16, and the count is true today (EXECUTED).
4. L3: closed; `base.py:3632-3636` with the decorator at `:3631`, also corrected in the M2 line of "Amended after the review".
5. L4: closed in the outcome, Left as it is, One line, with the follow-up draft linked and present (READ).
6. L5: closed in decision 1, which gives both reasons: a pool of one, and the wait H1 removed.

## Findings, most severe first

1. **L1. The call after a refusal is promised and not pinned** ([Tests](../spec.md), test 11): decision 1 says the call after a grant runs the step once, and test 11 stops at the refusal being returned. Fix text, appended to test 11: "With the patch then removed, the next `first_touch()` on the same storage calls `ensure_schema` once more and is served, so a refused call leaves no mark."

## Checked and found clean

- Every hunk of the diff: the outcome, the `has_schema` citation, decisions 1 and 7, Left as it is, tests 11, 16, 17, 25 and 28, the M2 line, the paragraph answering the second read, and One line. No other decision, test or count changed (READ).
- The anchors are statements the right build sends exactly once before the step: one `BEGIN IMMEDIATE` per first touch on SQLite (EXECUTED), and on Postgres one `pg_advisory_xact_lock` per pass, the first being the first pass's (READ, decision 1; `core.py:241-242`).

## Disposition

Awaits the answer to L1, which needs no further round.

## Verdict

Fit to build: M1 of the second read is closed by spy checks that fail every wrong shape tried and pass the right one, L1 to L5 are closed, and the one Low left carries its fix text. On `5c086013`.
