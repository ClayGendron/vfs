# Spec review, second read: A file carries one stored executable bit: `chmod` sets and clears it, every verb that copies, moves or rewrites the file keeps it, and `stat`, `ls -F` and `test -x` show it

Reviewed: [the spec](../spec.md) at `cf037b4a` on the branch `a-file-carries-its-executable-bit`, by one reader that did not write it and was given no summary of it. Read with it: [the first review](2026-12-06-spec-review.md) at `aae6fe18`; the rules of the autonomous pass this read belongs to; `agents/templates/review.md`; `AGENTS.md`; the [`exec` spec](../../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md) at its decision 4 and its Not checked; `documentation/reference/access-levels.md`; `documentation/reference/planned-api/policies-and-steps.md:86-94`; `README.md:68-76`; and the live tree at every line below. Not read: any account of how the spec was revised; its section "Answers to the review" was read only after each finding was checked against the code. Probes run: the spec's two probes, `probes/values_update.py` and `probes/batch_statements.py`, from the main checkout at `a8861e6e` (EXECUTED); the bind arithmetic for one column more (EXECUTED by hand from the probes' figures); every `path:line` below (READ). Not reached: the Postgres legs, which this read did not run.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

Branch: the work branch is 58 commits ahead of `origin/dev` and 48 behind it (EXECUTED, `git rev-list --left-right --count HEAD...origin/dev`); the spec states its tree equals `dev` at `57c61c88`, which is `origin/dev`'s head (EXECUTED, `git rev-parse origin/dev`).

## Questions put to the review, answered first

1. **Rights: every way a caller can state or change the bit, its rung, and whether a caller below `contribute` can change another's bit by it.** READ, each against its code; no door is open.
   - `chmod`: `Needs("contribute")`, judged by `gate.targets(..., "modify")` with the owner floor (decision 7, 9). Below `contribute` on another's file: refused, `permission_denied`, or `not_found` where the caller cannot see it (`rights.py:735-770`).
   - `write` that creates: `Needs("contribute", create="add")` (`ops.py:171`); a fresh name at `add` may state the bit, which makes the caller's own new file. Not another's.
   - `write` that overwrites: an occupied row at `contribute` with the owner floor at the gate (`backend.py:762-766`) and again on the plan's own read by `admit_staged` (`authorized.py:316-325`). Below `contribute`: `permission_denied`.
   - Append: judged at `add` on an occupied target (`ADDITIVE_WRITE`, `ops.py:201-209`; `backend.py:759`; `append_rows` judges a staged update "at *primary*, the rung the caller's gate was judged at", `writes.py:350-352`). The spec closes it: an append that states the bit is `invalid` at the router by `OnlyWith("append", True, "executable", None, ...)`, whose meaning "`param == value` demands `other == allowed`" holds (`params.py:107-114`), and at the storage seam beside "an append takes one file" (`backend.py:747-749`). The router already refuses `append` with `entries` (`params.py:593`), so the keyword is the router's only append door. No door left.
   - Create-only write (`if_absent=True`, or every file `ABSENT`): `ADDITIVE_WRITE` (`backend.py:757-759`); its files are `exclusive` and arbitrate with `DO NOTHING` (`writes.py:632-646`), so a lost race answers `exists` and lands nothing.
   - `copy` onto a new path: `create="add"` at the destination, `passing="read"` on the source (`ops.py:177`); the new rows are fresh, owned by the writer (`topology.py:520-547`). Onto an existing path: the gate judges it at `read_write`, and the transfer never replaces an occupant in any case, `exists` (`topology.py:150-152`, `:202-205`). A rival create racing the copy raises `StaleSnapshot` on the unique key and the fresh ladder answers (`topology.py:548-553`). No door.
   - `move`, `restore`, `delete`: `read_write` (`ops.py:172-176`); none states a bit; a move keeps the row's columns (`topology.py:356-368`).
   - Batch forms: a `write` batch is judged per entry by the same gate and committed whole (`protocol.py:55-67`); `copy`, `move`, `delete`, `restore` batches are judged per pair or target; a `chmod` batch per target, whole. One refusal refuses the mount's batch.
   - The race the brief names: a caller at `add` creates a path, stating the bit, while another caller creates the same path. On Postgres the plain create arbitrates with `ON CONFLICT DO UPDATE` and lands on the rival's row (`writes.py:640-650`); `admit_landed` then reads every row a create landed on and judges it at `write`'s primary, `contribute`, with the owner floor (`authorized.py:328-350`), raising `StaleSnapshot(BEYOND_RIGHTS)`, which ends the attempt and drives the call again; the second gate sees the rival and refuses it. The SQLite catch-retry arm absorbs into the rival (`writes.py:794-797`) and the same `admit_landed` judges it, since an absorbed entry keeps the rival's `entry_id`, which is not in `minted` (`writes.py:520-540`). On SQLite a file write opens `BEGIN IMMEDIATE` before its first read (`backend.py:1419-1427`, `dialects.py:617-622`), so the gate and the insert run under one write lock and a rival create lands wholly before the gate (judged at `contribute`) or wholly after (the rival judged by `admit_landed`). The reasoning holds on both engines; the spec's race test runs on Postgres alone and the SQLite half is unstated (L3).
2. **A `chmod` to the value the file holds: decided without a read the caller's rights would not allow, and its answer for a path the caller cannot see.** READ. Decision 9 locks the rows (step 2), runs the ladder (step 3), and only then compares the stored bit in the update (step 6); nothing the lock read is returned before the ladder passes, as a write tells "unchanged" only after its rights check (`writes.py:474-476`). A caller who passes holds `contribute` or the owner floor, and an owner may always read their own file (`access-levels.md`, "Files the Caller Created"), so the row's reported bit tells nothing the caller could not read. A path the caller cannot see answers `not_found`, as an absent one, from the ladder; the system actor's misses answer from step 4. The lock comes before the ladder, unlike an append, whose gate runs before its lock (`backend.py:762-781`, `writes.py:361-362`): a caller with no rights can hold a row lock on a hidden row for a few statements before it is refused. That is held to a commit and costed under the per-lock rule; noted under "Checked and found clean".
3. **Statement counts at a 10,000-file batch on both engines.** EXECUTED: the probes reproduce today's figures at `a8861e6e`: a create of 10,000 files is 8 inserts into `vfs_entries`, seven of 32,684 binds and one of 31,228; a SQLite overwrite is one `executemany` `UPDATE`; the Postgres `VALUES`-join row is 22 binds, fixed 0 on the guarded arm and 1 on the clobber arm, reserve 8, 1,486 and 1,485 rows a statement, 7 statements; one bind more gives 1,421 rows and 8 statements on both arms. INFERRED from the budget of 32,700: an insert row of 27 binds gives `(32,700 - 2) // 27 = 1,211` rows and 9 inserts. A `chmod` of 10,000 targets is one lock and one update per chunk of 32,668 keys, the update carrying at most 32,668 ids and three binds of its own (`:x`, `:now`, the `+ 1`), under 32,700. A copy of a 10,000-file tree goes from 24 binds a row to 25 and stays at 8 inserts (INFERRED from `topology.py:523-541`). Every figure holds.
4. **One pull request, green at its end.** Holds, with write-ins. The 26th verb: every table that compares itself with `ALL_OPS`, `MUTATING_OPS`, `WRITE_GATED_OPS`, `METHOD_ATOMICITY`, `PARAMS` or `VERB_RUNGS` is named and was read at its line; two tests that pin the capability set as a literal are not (L2). The Rust side: the new `Reply::Stat` and `Entry` fields force edits to four files the Scope does not list (L1). The reinstall of the extension, the Rust tests and clippy, the corpus records with Docker under a three-minute deadline and the fallback that leaves the cases out and writes them as a spec of their own, the Postgres legs (`test-dialects.yml:67`, `:116`) and the docs workflow are named; the gate's wording runs two whole-suite commands that this pass keeps off the shared machine and leaves out `cargo fmt --check` (L5). No cut is needed.

## Decisions, one line each

1. The column: holds, on `rows.py:423-424`, `:470`.
2. Read and write never stored: holds, on D66 and ruling 13.
3. Format 30, refused, no migration: holds, on `rows.py:138` and `engine.py:865-873`.
4. `Entry.executable: bool | None` and `ENTRY_UNSTATED_FIELDS`: holds; the drift test it amends is at `tests/models/test_rows.py:127-134` (READ).
5. The reads return it, `LIST_FIELDS` unchanged: holds, on `reads.py:114-117`, `:137`.
6. `chmod`: holds; its signature follows `delete` and `restore` (`base.py:1129-1187`).
7. `contribute` and the owner floor, and every other door: holds (question 1).
8. Version plus one, idempotent, no key, served at `/mcp/verbs`, a `Mutation` step: holds; the index pass's flag flip is version-guarded, so a `chmod` that lands inside a pass leaves that file for the next (L7).
9. `modes.py`, lock then ladder: holds (question 2).
10. `SupportsModes`: holds, on `protocol.py:784-811` and `base.py:3072-3075`.
11. A storage with no bit refuses a stated bit: holds, on `base.py:2632-2650`.
12. `write` carries the bit, an append states none: holds (question 1).
13. One added case, the arbitration split: holds, on `writes.py:614-660`; the catch-retry arm needs no split, since it absorbs into an update that carries `COALESCE`.
14. `copy` carries, `move`, `delete`, `restore` keep: holds, on `topology.py:97-113`, `:356-368`, `:520-547`.
15. No bit on version rows: holds.
16. `chmod` a library program, flushed first: holds, on `exec.rs:1927-1933` and `programs/mod.rs:147-158`.
17. The forms and the rule: holds.
18. `test -x`: holds, on `test.rs:85-86`.
19. `ls -F`: holds; the Scope misses files (L1).
20. Wire defaults: holds, on `shell_binding.rs:659-677` and `wire.rs:195-198`.
21. Line baselines by ruling 74: holds.

## Acceptance criteria, countable as written

Each criterion is a named test that counts statements, rows, transactions, requests or states, and none names a clock. One count needs its definition on SQLite: "one lock" (L4).

## The tests and the scope

- Scope: one pull request, green at its end once L1 and L2 are written in; the compiler and the two failing pins would find them in the build.
- Depends on: nothing unbuilt. Read after it: the `exec` spec and the second cut. Owed a line, unbuilt and not edited here: the rewind, cross-mount copy, rest-of-the-program-table, unavailable-programs, replay, keyed, request-key, serve, wire-adapter and policy specs, each named under "Earlier decisions this changes" (READ).

## Scale and the production posture

- Per file write: one bind more a row; 9 inserts in place of 8 for a 10,000-file create; 8 `VALUES`-join updates in place of 7 on Postgres for a 10,000-file overwrite; one `executemany` on SQLite; at most one insert more a depth layer for a mixed batch. Bounded by `rows_per_statement` and `statement_budget` (EXECUTED and INFERRED, question 3).
- Per verb call: one boolean more a returned row; no statement.
- Per index visit: nothing for a file already stamped; one more visit for a file whose pass a `chmod` lands inside (L7).
- Per `chmod`: one lock and one update per 32,668 targets, plus the gate's reads.
- Per lock: row locks from the second statement to the commit, no table lock; a read never waits (WAL on SQLite, snapshots on Postgres).
- Per corpus: one boolean on about 10,450,000 rows, no index.

## Constitution and AGENTS.md checks

- Primitives: `Entry` gains a field and a verb acts on it; no sixth primitive.
- Articles touched: one envelope, classified refusals; holds.
- Posture: the 10,000-file batch is pinned on both engines; no unbounded statement; no numpy; no designed cap; reads never wait; counts, never clocks.

## Premortem

1. The build changes the `Stat` reply and `Prog::stat`, and four files outside the Scope stop compiling; the build widens the Scope without a record: L1.
2. `DatabaseStorage` gains `SupportsModes` and two literal capability pins go red with no row named: L2.
3. A later change to SQLite's write transaction opens the race the Postgres test pins, and no SQLite test notices: L3.

## The first review's findings, re-read against the code

- H1, an append at `add` sets another's bit: answered. Decision 12's value rule and storage refusal, decision 7's list of doors, tests `test_write_refuses_executable_with_append` and `test_a_caller_at_add_cannot_change_anothers_bit`. READ, confirmed against `params.py:107-114`, `:582-596` and `backend.py:747-759`.
- M1, the verb tables: answered, with two literal pins missed (L2). READ, confirmed at `test_sync.py:342`, `test_authority.py:36`, `:95`, `test_authorized.py:82`, `:181`, `:401`, `:442`, `test_atomicity.py:63`, `:105`, `test_ladder.py:547`, `test_dispatch.py:1612`, `test_protocol.py:145-148`, `:403-407`, `test_render.py:511`.
- M2, the keyed count, the replay row, `/mcp/verbs`, the policy page: answered in decision 8 and under "Earlier decisions this changes"; the page's counts, 16 under `Mutation` with `RewindStep`, become 17 (READ, `policies-and-steps.md:88-92`). Confirmed.
- M3, the corpus records and Docker: answered under Scope, with a deadline and a fallback; the recorder takes a prefix (`scripts/shell_record.py:77`) and has its own case and batch deadlines (`:50`, `:58`, `:71`). Confirmed; one reason given is false (L6).
- M4, the `exec` spec's citation of decision 5: answered by the text kept under "Left as it is" and the owed line; the `exec` spec cites it at its decision 4 and its Not checked (READ). Confirmed.
- L1, the Postgres overwrite count: answered; EXECUTED, confirmed.
- L2, a target the lock did not find: answered in decision 9 step 4 and a test; `gate.targets` returns nothing for a whole gate (`rights.py:739-740`). Confirmed.
- L3, `updated_at`: answered in decision 8. Confirmed.
- L4, the gate: answered, with the `slow` mark; the wording conflicts with the pass's rules (L5).
- L5, a cross-mount copy to a storage with no bit: answered under "Earlier decisions this changes". Confirmed.
- L6, pages: answered; `_check_placement` checks the package `vfs` alone (`scripts/docs_export.py:67`, `:114-118`), so `SupportsModes` in `vfs.storage` needs no page, as `SupportsMutation` has none (READ). Confirmed.
- L7, the flush and the native decoders: answered in decisions 16 and 20. Confirmed.
- L8, a test not where it was said: the clause is dropped; `tests/shell/test_host.py` pins no `entries` reply but a missing path's (READ). Confirmed.

## Findings, most severe first

1. **L1. Four Rust files the new reply fields force are not in the Scope** ([Scope](../spec.md#scope)): READ, `machine/expand.rs:1925-1932` builds an `Entry` for `.` and `..`; `programs/grep.rs:227` and `programs/text.rs:23` call `Prog::stat`, whose tuple decision 19 widens; `crates/vfs-shell-wasm/tests/wire_roundtrip.rs:94-104` builds a `Reply::Stat` and an `Entry`. Fix text: "The Scope's Rust files add `crates/vfs-shell/src/machine/expand.rs`, `crates/vfs-shell/src/programs/grep.rs`, `crates/vfs-shell/src/programs/text.rs` and `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`; the round-trip test gains a `Stat` and an `Entry` with `executable: true` and one decoded without the field as `false`."
2. **L2. Two literal capability pins are not named** ([Tests](../spec.md#tests)): READ, `tests/storage/test_memory.py:25-51` and `tests/storage/database/test_reads.py:813-837` compare `capabilities()` with a literal set of 24 ops, and fail once `DatabaseStorage` is `SupportsModes`; `tests/support/grants_contract.py:88-106`, `ANONYMOUS_CALLS`, has no completeness check and gains no row by itself. Fix text: "`tests/storage/test_memory.py::test_capabilities_pin_the_landed_set` (`:22`) and `tests/storage/database/test_reads.py::test_the_derived_capability_set_is_whole` (`:811`) gain `\"chmod\"`; `ANONYMOUS_CALLS` in `tests/support/grants_contract.py` gains `\"chmod\": lambda s: s.chmod(path=Path(\"/pub/readme.md\"), executable=True, authority=ANON)`, so an anonymous `chmod` on a private mount is pinned `unauthenticated`."
3. **L3. The SQLite half of the create race is unstated** ([Tests](../spec.md#tests)): the two race tests run over `ENGINE_LEGS`, which is Postgres alone (`tests/support/server_schemas.py:52-54`). Fix text: "On SQLite a file write opens `BEGIN IMMEDIATE` before its first read (`backend.py:1419-1427`), so the gate and the insert run under one write lock: a rival create lands wholly before the gate, which judges it at `contribute`, or wholly after, where `admit_landed` judges the rival. No rival can be staged at the seam there, and `test_a_write_at_add_that_states_the_bit_over_anothers_file_is_refused` pins the serial order on SQLite."
4. **L4. "One lock" has no definition on SQLite** ([Tests](../spec.md#tests)): `lock_rows` renders `FOR UPDATE` as nothing on SQLite (`dialects.py:647-659`), so the lock there is a plain `SELECT` among the gate's. Fix text: "`test_chmod_of_ten_thousand_files_is_one_lock_and_one_update` counts the `UPDATE` statements on `vfs_entries` on every leg, and the lock as the `SELECT ... FOR UPDATE` on Postgres and as the `SELECT` of `vfs_entries` whose columns include `executable` on SQLite; the gate's reads are not counted."
5. **L5. The gate's wording** ([Scope](../spec.md#scope)): it lists `scripts/ci.sh` and `scripts/docs.sh check` beside the local commands, which this pass keeps off the shared machine, and leaves out `cargo fmt -p vfs-shell -p vfs-shell-wasm --check`, which CI runs (`.github/workflows/test.yml:41`); CI runs `cargo test` for `vfs-shell` and `vfs-shell-wasm` and not for `vfs-core` (`test.yml:44`). Fix text: "Locally: the reinstall after the Rust edits, `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`, `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings`, `cargo fmt -p vfs-shell -p vfs-shell-wasm --check`, the test files changed, `ruff check`, `ruff format --check`, `ty check` and `tests/lint`. In CI, which is the gate: the whole suite on every Python version, the Postgres legs, the Rust job and the `Docs site` workflow."
6. **L6. The recorder's reason is false** ([Tests](../spec.md#tests)): the recorder chowns the working tree to user 1000 before each case (`scripts/shell_record.py:57`), so a seed file is the case's own. Fix text: "Each case makes its own files, so no case depends on the seed world."
7. **L7. A `chmod` inside an index pass** ([Cost](../spec.md#cost)): the pass flips its flags guarded on the version it scanned (`indexing.py:895-965`), so a `chmod` committed between a pass's scan and its flip leaves that file dirty for the next pass, as a move does. Fix text, in Cost's index line: "A `chmod` that lands between an index pass's scan and its version-guarded flip leaves that one file for the next pass, as a move does; a file already stamped is never visited for it."

## Checked and found clean

Every decision against the code it cites; the rights walk of question 1 on both engines; the order of lock, ladder and comparison in decision 9; the probes' figures (EXECUTED); the copy's row width; `PATH_STATEMENT_SIDES` for `modes.py`; the seams, which are named in place and kept in no registry (`seams.py`); `chmod` absent from `src/` and `crates/` today, and from `REFUSED_PROGRAMS` and `UNKNOWN_PROGRAMS` (EXECUTED, a search); the docs placement check's scope; the Postgres CI legs; the choices, each with its sides named and the additive side taken. Noted, not a finding: `chmod` locks before its ladder, so a caller with no rights may hold a row lock on a hidden row for a few statements before its refusal; the span is a commit's, a read never waits on it, and judging locked rows is why the order was chosen.

## Disposition

Awaits the answers.

## Verdict

Fit to build: no High and no Medium; every finding of the first review is answered in the code it cites, and the seven Lows are write-ins. On `cf037b4a`.
