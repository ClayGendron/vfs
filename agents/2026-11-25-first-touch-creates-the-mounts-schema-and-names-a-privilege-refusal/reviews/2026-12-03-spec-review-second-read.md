# Spec review, second read: A mount with `schema=` on Postgres makes its schema at first touch when it is absent, and a role that may not make it is refused `unavailable` naming the schema and the privilege, never `internal`

Reviewed: [the spec](../spec.md) as amended in commit `8d593100`, read whole, with the amendment read whole as `git diff c048a1bd 8d593100` over the work directory, by the same reader as [the first review](2026-12-03-spec-review.md), which did not write the spec or the amendment. Read with it: the two new probes, [p06](../probes/p06_a_schema_step_committed_first_makes_a_rival_wait_one_commit.py) and [p07](../probes/p07_the_lines_a_retryable_led_renderer_would_change.py); [archived spec 057](../../../context/specifications/archive/057-result-envelope/spec.md) rule 7; [unit 167-3](../../2026-11-25-the-verb-renderer-is-bounded-never-silent-and-marks-kind-and-rank/spec.md) at lines 127 and 191; [unit 177-2](../../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md) test 18; the live tree at `bd9bc4d1`, read-only. Not read: any summary of the amendment; the brief named the questions to settle and carried no answer. Probes run: `p06` (EXECUTED, Postgres 19.0: case 1, the rival waited on `Lock:transactionid` while the holder had sent only its step, then raised 23505, rolled back, found the schema present and made its table; case 2, a first touch begun inside another's open provisioning body found the schema present, sent no schema statement, was seen waiting during 0 of 5 table statements and committed first; 0 `vfs_p_` schemas left); `p07` (EXECUTED: 23 of 23 listed producer sites render a changed line under a renderer led by `retryable`, none where `retryable` is true, none for a `refresh` kind); one scratch check outside the repository that a SQLite file mount's pool is an `AsyncAdaptedQueuePool` whose `checkedout()` reads 0 after first touch (EXECUTED); and a re-read of every citation the amendment changed (READ, listed under "Checked and found clean"). Not reached: Postgres 15 to 18, psycopg, a managed Postgres, the built two-pass code, which does not exist yet.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is H1's answer stated so that it can be built one way only, on the mount and on the store?** Nearly. Decision 1 fixes the order for the mount (first pass to the meta-table test, leave by the session's exit, `ensure_schema` in a session of its own with no execution options, a second pass from the top that never leaves), decision 6 fixes `ensure_schema`'s body and its order of reading a `DBAPIError`, and decision 7 gives the store the same shape with its own names (READ, spec decisions 1, 6, 7). One choice is left: where the mark "the step has run in this call" lives. Kept as state of the host or the store, a mark set before a refusal would skip the step at the next call after a grant, and that call would meet 3F000 at `create_all` and answer decision 11's "does not exist" for a schema the step should have made (INFERRED). That is L1.
2. **Does any caller still wait longer than a commit?** No. The step takes no advisory lock and its transaction holds one `SELECT` and one `CREATE SCHEMA`; a rival waits for that commit alone (EXECUTED, `p06` case 1), and a first touch begun inside another's provisioning body does not wait (EXECUTED, `p06` case 2). The advisory lock of the first pass is held from the lock statement to the session's exit, the meta-table test between: a commit's length (INFERRED, decision 1 and `engine.py:511-516`).
3. **Does the roll-back-and-run-again add a statement, a lock or a retry where no step is due?** No, as written. `schema_step_due` is a pure function of the profile and the schema (decision 6), read after the meta-table test that runs today, so SQLite, the floor and a mount without `schema=` keep today's one pass, and a provisioned mount never reaches the test because its meta table is present (READ, decisions 1 and 14; `engine.py:516`). The leave is a return, not a raise, so `with_retry` sees no failure and adds no attempt (READ, `core.py:176-189`). No test pins the no-added-pass half; that is L2.
4. **What can the new shape break?** Four cases were read. Two first touches racing: each first pass releases the lock at its exit, both steps may run, the loser's 23505 is benign, and the second passes serialize on the lock and the later one finds the meta table at `READ COMMITTED` (READ, `dialects.py:425`, `:496-508`; EXECUTED, `p06`). A first touch that fails after the step: the empty schema stays and the next first touch uses it, pinned by test 24 (READ). A close during the step: the step's session is its own, a connection checked out across a dispose finishes or fails as today's provisioning does, and the next first touch finds the schema present or absent (INFERRED, `core.py:249-256`). The advisory lock released between passes: what a rival provisions in the gap is read by the second pass's meta-table test, which is today's arbitration (INFERRED). One build the tests do not stop: a store that calls `ensure_schema` while its provisioning transaction is still open, which is H1's shape again; that is M1.
5. **Does leaving M1 of the first review out hold?** Yes. The landed contract derives the retry class from the kind, not from the wire (READ, archived spec 057 line 33); `tests/results/test_results.py:471-479` pins the flag as orthogonal to the class and `tests/results/test_render.py:82-91` pins a non-retryable `unavailable` line ending "(retry: transient)" (READ); a renderer led by `retryable` changes the line of every one of the 23 producer sites `p07` lists (EXECUTED), of which the sites spot-read hold as cited (READ, `src/vfs/shell/host.py:293-295`, `maintenance.py:749-750`, `store.py:255-257`, `indexing.py:493-502`); unit 167-3 keeps the hint "as on `dev`" (READ, its lines 127 and 191) and unit 177-2 pins a `(retry: refresh)` line (READ, its test 18). "Left as it is" states what the line reads and why. Two sentences elsewhere still promise more than the text face delivers; that is L4.

## Decisions, one line each

1. Decision 1: holds; the lock is a commit's length (EXECUTED, `p06`); the mark's home is open (L1); the reason for leaving rather than running the step on a second connection is not given (L5).
2. Decision 2: holds, unchanged.
3. Decision 3: holds, unchanged.
4. Decision 4: holds, unchanged; citations now `dialects.py:144-155` and `test_engine.py:83-98` (READ).
5. Decision 5: holds, on `p06` case 1; the savepoint is rightly dropped, since the step's transaction holds nothing else; L1 of the first review is answered.
6. Decision 6: holds; the five signatures are given; `Callable[[], AsyncSession]` matches `SerializedSessions.__call__` (READ, `oneconnection.py:73`); L2 of the first review is answered with the `profile` parameter left to 179-5, which reads it.
7. Decision 7: holds as stated; its order is not pinned by a test that fails on the wrong build (M1).
8. Decision 8: holds; "the refused first touch leaves no schema" is true because the step's own transaction is rolled back (READ, decision 6).
9. Decision 9: holds; a schema the step made stays, pinned by test 24.
10. Decision 10: holds, unchanged.
11. Decision 11: holds; "dropped between the step and the provisioning pass" is the case the new gap opens, and it answers as stated.
12. Decision 12: holds; `envelope.py:276`, `:285` (READ).
13. Decision 13: holds; `core.py:191-217` (READ).
14. Decision 14: holds; `schema_step_due` false on both engines (READ, decision 6).
15. Decision 15: holds, unchanged.
16. Decision 16: holds, unchanged.
17. Decision 17: holds; `roadmap.md:522` (READ).
18. Decision 18: holds; `test_store.py:340-341`, `:351`, `:946` (READ).
19. Decision 19: holds; its reason now rests on `backend.py`'s baseline of 1,565 (READ, `allowlist.py:28`).
20. Decision 20: holds for this unit built first; the four `classified(` sites and the `profile` parameter are left to 179-5 in words that name the parameter, the callers and test 29.
21. Decision 21: holds; this unit now changes the two existing `is None` lines itself (READ, `server_schemas.py:66`, `:88`), and 157-2's rebase drops its two lines.

## Acceptance criteria, countable as written

1. Tests 1 to 10: countable; 3 to 8 now count sessions, `execute`, `commit` and no `begin_nested`, matching decision 6's body.
2. Test 11: countable; it pins one call, the refusal passed through unchanged and zero calls on a reopen; "after one transaction" does not say the transaction has ended when the spy is called (M1).
3. Tests 12 to 16: countable; test 14 now names the adapter's class for 3F000 (L6 of the first review answered); test 16 counts schema statements only, not transactions (L2).
4. Test 17: countable, and fails on H1's shape on the mount: a step inside the provisioning transaction records no commit between the schema statement and the first `CREATE TABLE` (INFERRED).
5. Tests 18 to 22: countable, unchanged.
6. Test 23: countable; "one or two schema statements" admits both outcomes of the race and is deterministic; "exactly one engine counts the `CREATE TABLE`" fails a build whose second pass takes no lock, at the race's mercy (INFERRED).
7. Test 24: countable, and fails on H1's shape: the step's schema would be rolled back with the tables (INFERRED).
8. Tests 25 and 26: countable as outcomes; neither fails if the store runs its step inside its open provisioning transaction (M1).
9. Test 27: countable; it now runs in `absent_schema` and checks the schema is still absent (L3 of the first review answered); it fails on a store without the step, which would answer 3F000 retryable with no data (INFERRED).
10. Test 28: countable; on SQLite with `schema_step_due` patched true it drives the leave and the second pass and pins one call, zero on a reopen and the refusal raised unchanged with no table made; it covers the leave's lines without pinning that the leave happened before the step (M1).
11. Test 29: countable once 179-5 is built; left to that build in words.

## The tests and the scope

- Scope: one pull request, green at its end; In adds nothing beyond the first draft but the two existing harness lines of decision 21 and `_verify_or_make`; Out now names the rendered line's rule as a spec of its own.
- Depends on: every dependency is stated as it stands at `bd9bc4d1`; the engine-ownership change is pull request 27's merge `e063e0cc`, on `dev` (EXECUTED, `git merge-base --is-ancestor`), and `cf70c5fc`, which the first review let stand, names no object (EXECUTED, `git cat-file`); the split and the store are on `dev` through pull request 57 (`f115f05a`, `fb1a75d2`, `3e3d46b2`, `42ebe354`, each EXECUTED as an ancestor of `bd9bc4d1`).

## Scale and the production posture

- Per verb call, per process start of a provisioned mount or store, per file write, per index visit, per batch: zero added (READ, Cost; decisions 1 and 14).
- Per new schema: one first pass (lock statement, meta-table test, rollback), one `SELECT`, at most one `CREATE SCHEMA` and its commit, then today's pass; twice where a mount and its store both reach it (READ, Cost).
- Per refused call: four statements and two rollbacks, on a path that fails today (READ, Cost).
- Per lock: the catalog row for one statement and a commit; the advisory lock of the first pass for a meta-table test; no read waits on either (EXECUTED, `p06`; INFERRED for the first pass).

## Constitution and AGENTS.md checks

- Primitives: Mount alone; no sixth thing.
- Article 2: the field `retryable` is now true to the refusal; the text line keeps the kind's "(retry: transient)", stated under Left as it is with its reason, without naming the article's "retry blindly" sentence (L4).
- AGENTS.md: the lock rule "held for the length of a commit" now holds (EXECUTED, `p06`); no numpy, no cap, imports at the top, counts never clocks.

## Premortem

1. The store's build calls `ensure_schema` from inside its open provisioning transaction, every listed test passes, and the store's first touch again holds the schema's row through its body, or on a pool of one waits on itself. Became M1.
2. A host whose first call was refused by decision 8 grants `CREATE`, and the next call answers "the schema does not exist" because the mark that the step ran outlived the refused call. Became L1.
3. A fresh SQLite mount takes two `BEGIN IMMEDIATE` transactions because the leave tests only the meta table, and no test counts transactions. Became L2.

## Findings, most severe first

1. **M1. No test fails if the store, or the mount, runs the step while its provisioning transaction is still open** ([Decisions](../spec.md), decisions 1 and 7; [Tests](../spec.md), tests 11, 25, 26 and 28): test 17 stops H1's shape on the mount (INFERRED), but on the store tests 25 to 28 pass with the step inside the provisioning transaction (on its connection, H1's wait, or on a second connection, two connections at once), and test 11's "after one transaction" does not say the transaction has ended. The leave is decision 1's whole answer to H1, and the template asks every promised behaviour to be pinned. Closes with: tests 11 and 28 also asserting, inside the spy at its call, that the engine's pool holds no checked-out connection (`engine.sync_engine.pool.checkedout() == 0`, which a SQLite file mount's `AsyncAdaptedQueuePool` reports, EXECUTED) and that a rollback was recorded on the engine after the first pass's `BEGIN`; or a Postgres store test in the shape of `p06` case 2 that holds a raw connection's uncommitted `CREATE SCHEMA` open and finds the store's first commit waiting on it with no table statement sent.
2. **L1. Where the step's mark lives is not decided** ([Decisions](../spec.md), decisions 1 and 7): "the step has not run in this call" and "marked as run" admit a host or store attribute, which would outlive a refused call. Fix text: "The mark is a local of one call of `_verify_or_provision` (of `_verify_or_make` on the store), passed to its second pass; it is never state of the host or the store, so every first touch that finds the meta table absent runs the step once."
3. **L2. No test pins that a first touch with no step due takes one pass** ([Tests](../spec.md), test 16): a build that leaves whenever the meta table is absent passes every test and costs every fresh SQLite mount a second `BEGIN IMMEDIATE`. Fix text, added to test 16: "and each fresh first touch records exactly one `BEGIN IMMEDIATE` on the engine, as today."
4. **L3. One amended citation is off by one** ([What the code does today](../spec.md)): the Postgres `has_schema` is `base.py:3632-3636` (`@reflection.cache` at `:3631`, the `return` at `:3636`), not `:3631-3635` (READ). Fix text: "`.../sqlalchemy/dialects/postgresql/base.py:3632-3636`".
5. **L4. The outcome and the One line say "never retryable" without saying which face** ([The outcome wanted](../spec.md), [One line](../spec.md), [Left as it is](../spec.md)): the field is false and the text line says "(retry: transient)". Fix text, in the outcome after "`retryable` false": "(the field; the text line keeps its kind's hint and class, as Left as it is says)", and in Left as it is: "This leaves the text face short of the constitution's Article 2 sentence against a pattern that makes an agent retry blindly, for these refusals as for the 23 landed ones; the field and the detail are what an agent should read."
6. **L5. Decision 1 does not say why the step waits for the first pass to end rather than running beside it** ([Decisions](../spec.md), decision 1): a step on a second connection while the first is open would also hold the row for one commit. Fix text: "The first pass ends before the step begins so that first touch holds one connection at a time: a pool of one, the store's or a host's, would otherwise wait on itself."

## Checked and found clean

- H1 of the first review: answered; the lock is a commit's length (EXECUTED, `p06`), Cost and the outcome say so, and test 24 pins the empty schema a late failure leaves.
- M1 of the first review: answered by a reasoned "left as it is", which the cited contract, tests, probe and sibling drafts bear out (READ; EXECUTED, `p07`).
- M2 of the first review, spot-checked at `bd9bc4d1` (READ unless marked): `dialects.py:461-464`, `postgres.py:37-99` and `:49-57`, `core.py:115`, `:154-189`, `:191-217`, `:215-216`, `:233-242`, `:244-247`, `engine.py:160`, `:238-255`, `:252-255`, `:240-241`, `:282-286`, `:498-499`, `:503-541`, `:516-517`, `:519-526`, `:540`, `dialects.py:822-838`, `:875`, `:841-851`, `:425`, `:496-508`, `:786-796`, `store.py:163`, `:714-736`, `:715-716`, `:724-728`, `:738-760`, `:762-764`, `:794-803`, `:835-843`, `envelope.py:276`, `:285`, `kinds.py:76`, `:194-198`, `test_code_shape.py:52-77`, `:83`, `test_sqlite_vec.py:37-43`, `test_store.py:340-341`, `:351`, `test_engine.py:215-220`, `asyncpg.py:1010-1021`; the line counts 849, 849, 940 and 1,565 (EXECUTED, `p01`). Three facts the first review had wrong are corrected by the amendment and confirmed: `cf70c5fc` names no object (EXECUTED), the permission-denied member is `kinds.py:76` with its contract at `:194-198`, not `:74` and `:192-196`, and the store test's role helper is at `:340-341` and `:351`. The amendment's own `base.py:3631-3635` is L3.
- L1 to L6 of the first review: each answered where the amendment says (READ, decisions 5, 6, Left as it is, tests 14, 27, 28 and the Tests paragraph).
- The harness helpers of decision 18 and the two-line change of decision 21: names, cleanup and reading of an empty variable are decided; the leg's per-test roles follow the store test's precedent.
- The 23505 now arrives without a savepoint: `ensure_schema` catches it on its own transaction, which holds nothing else, and test 6 counts zero commits for it.

## Disposition

Awaits the answers.

## Verdict

Not yet: M1 (no test fails if the step runs while a provisioning transaction is still open, on the store above all). On `8d593100`.
