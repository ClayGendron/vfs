# Spec review: A close during a planning hop answers one refusal

Reviewed: [the spec](../spec.md), the draft of 2026-11-21 as committed on `dev` at `bd9bc4d1`, then its amendment of 2026-12-04. Read with it: [AGENTS.md](../../../AGENTS.md), [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [how we code](../../../context/standards/how-we-code.md), [testing](../../../context/standards/testing.md), and the live tree at `bd9bc4d1`, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict. Probes run: one script, kept outside the repository, that holds a scoped `glob` or `grep` at one of two points (the planning hop, through `vfs.fanout.call_offloaded`; the storage's read after its first touch, through `DatabaseStorage._rows`), closes the router, releases the hold and prints the errors, on `InMemoryStorage` and on a SQLite file. Not reached: Postgres. The light form of the review was used, in a box of 20 minutes.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Which hop is the call in when the close lands, and how does it reach a closed storage?** Not the planning hop. READ: `_glob_dispatches` and `_grep_dispatches` already look at the mount table after `planned_scope` returns and answer `None`, which `_route_fanout` turns into one `_closed_error` (`src/vfs/base.py:2303`, `:2386`, `:2169-2170`). EXECUTED: with the planning hop held, the close landed and the hop released, both verbs on both storages answer one error, "the filesystem is closed". The call reaches the storage when the hop ends before the close: its root probe (`stat`) and its mount call (`glob` or `grep`) pass the gate at the top of `_call_storage` (`src/vfs/base.py:3010`) and are inside the storage when `close()` disposes its engine (`src/vfs/base.py:559-583`). READ: a `DatabaseStorage` verb runs its first touch, then opens its session (`src/vfs/storage/backends/database/backend.py:1401-1427`); after a dispose the session draws a new connection, which for `InMemoryStorage` is a new empty `:memory:` database. EXECUTED: with the storage's read held after its first touch, the call answers `backend_unavailable` "stat failed: Cannot operate on a closed database." and `unavailable` "glob failed: no such table: vfs_principal_revisions" (the same for `grep`).
2. **Does a `DatabaseStorage` on a SQLite file show the same second error?** No. EXECUTED: the same held read on a SQLite file answers its result with no error, since the new connection opens the same file. It shows a different defect: the storage's pool holds one connection after `close()` returned. That is written as [a draft spec of its own](../../2026-12-04-a-storage-closed-under-a-call-holds-no-connection-after-close/spec.md) and is not built here.

## Decisions, one line each

1. The draft held no decisions; its two "Choices left open" were open questions (H1). The amendment decides both: decision 1, the refusal is decided in `_call_storage` when the storage answers, with the storage-side option recorded as not taken and why; decision 2, the storage's error funnel is left as it is, with the funnel option recorded as not taken and why. Both hold, on the evidence of question 1 and on `Result.merge`'s dedup (`src/vfs/results/envelope.py:621-625`, READ).
2. Decision 3, every verb is covered: holds. READ: every storage call of every verb passes `_call_storage`, and a success is never replaced.
3. Decision 4, `base.py` does not grow: holds as a ruling; the lint holds it (`tests/lint/allowlist.py:27`).

## Acceptance criteria, countable as written

1. `test_a_close_while_the_storage_reads_answers_one_refusal[glob|grep]`: countable, one error of one kind and one message; EXECUTED red on `bd9bc4d1`; the landed form lets the root probe finish before the close, since a close under a statement in flight can strand it (EXECUTED, 3 of 600 runs), and is red on `bd9bc4d1` with the storage's `unavailable` "no such table".
2. The racing test's 300 runs: countable, a count of failures.

## The tests and the scope

- Scope: one pull request, green at its end: one method of `src/vfs/base.py`, one function moved to `src/vfs/permissions.py`, one size entry, one test file.
- Depends on: nothing unbuilt.

## Scale and the production posture

- Per verb call, one dict truthiness test per storage call after it answers; no statement, no lock, no await. Nothing grows with input. A read never waits on a writer.

## Constitution and AGENTS.md checks

- Primitives: Mount (the table the check reads); no sixth thing.
- Posture: no numpy, no designed cap, imports at the top, no `assert` that validates, counts and never clocks; the tests wait on events and are bounded by the run's deadline.

## Premortem

1. The replaced failure hides a real storage failure that coincides with a close: accepted, since the caller is told the file system closed, which is true, and a success is never replaced (decision 3).
2. Two refusals that differ only in path or severity are not merged: the router's refusal carries no path and is minted the same for every branch; the scoped fan-out merges named branches plainly. EXECUTED through the deterministic tests once built.
3. `base.py` grows past its entry: decision 4.

## Findings, most severe first

1. **H1. Open choices** (Choices left open): two choices were left to the build. Fix text: the two decisions now under Decisions 1 and 2.
2. **M1. The window named is wrong** (The problem, Not checked): the draft placed the close in the planning hop, which is already guarded. Closes with: the probe of question 1, now under What the code does today and The problem.
3. **M2. Tests not named** (Tests): the reproduction had no file or node. Closes with: the node ids under Tests.
4. **L1. A file-backed storage** (Not checked): answered by question 2; the leak it found is a draft spec of its own.
5. **L2. No cost stated** (absent): Fix text: the Cost section as now written.

## Checked and found clean

The outcome wanted, the scope's exclusion of the close timeout and the statistics pass, and the claim that the racing test's assertion stays as it is.

## Disposition

- H1: fixed: Decisions 1 and 2 decide both choices, each naming the option not taken and why. READ, confirmed.
- M1: fixed: What the code does today and The problem name the dispatch window with the executed probe. READ, confirmed.
- M2: fixed: Tests names the two node ids of the reproduction, and says why the planning-hop hold is a probe and not a test (its mutant, the check after the hop deleted, survives: EXECUTED). READ, confirmed.
- L1: fixed: Not checked and Scope state the SQLite-file result and link the new draft. READ, confirmed.
- L2: fixed: Cost states one dict test per storage call, no statement, no lock. READ, confirmed.

## Verdict

Not yet: H1, M1, M2. On `bd9bc4d1`.

2026-12-04, re-read on the amended draft: Fit to build.
