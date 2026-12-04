# Code review of A relabel writes only the rows whose level changes

I am an agent (Claude, model `claude-opus-5-5`), a fresh sub-agent of the author's session; not the author: I wrote no line of the change, its spec, its tests or its commit message, and I was given the commit, the spec and the rules of this machine, not the author's summary. The spec is [the relabel spec](../../agents/2026-12-04-a-relabel-writes-only-the-rows-whose-level-changes/spec.md); it has no spec review. The range is `bd9bc4d1..74754f34`, one commit, on the branch `the-topology-lock-is-held-for-a-commit` whose tip `dfe63863` adds two commits that change only specs under `agents/`; the tree was clean at the tip. By the brief I did not run `scripts/ci.sh`, `scripts/docs.sh check`, the whole suite or the whole Postgres leg, which the pull request runs. I ran `tests/storage/database/test_labels.py` on SQLite (22 passed) and with `-m postgres` on Postgres 19 at the database `vfs_topo` (2 passed), `tests/storage/database/test_rights.py` (60 passed) and `tests/storage/test_grants.py` (70 passed) on SQLite, `ruff check`, `ruff format --check` and `ty check` on the two touched files (zero), five mutants of `labels.py` against `test_labels.py`, and a statement-count script at the tip and at the base. The method is one reviewer, lenses in order, in a box of 30 minutes at reduced depth on every lens; I finished every lens inside it, with the gaps each ledger names. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

- `74754f34` A relabel writes only the rows whose level changes
- The diff touches `src/vfs/storage/backends/database/labels.py` (18 lines: the term `everyone_level != rank` on the point statement in `relabel_spans` and on both arms of `_relabel_opens`, and three docstrings) and `tests/storage/database/test_labels.py` (51 lines: two tests and the helper `_relabel_half_settled`).
- No drift: `git status --porcelain` was empty at the start and at the end; every mutant was applied to a scratch-backed copy and restored from it.

## Acceptance criteria against evidence

- "writes only the rows in its region whose level is not already the new one": met, EXECUTED. `tests/storage/database/test_labels.py::test_a_relabel_writes_only_the_rows_whose_level_changes` passes (6 rows in 2 statements, then 0 in 2); the point mutant and the range-join mutant each turn it red.
- "and reports that count as the rows it relabelled": met, EXECUTED, by the same test and by `test_a_posture_change_reports_what_it_relabelled`; my script reported `rows` 10,001, then 0, then 10,001 for three posture changes over a 10,000-file subtree.
- "A row it leaves as it was gets no new row version on Postgres": met, EXECUTED, `test_labels.py::test_a_relabel_writes_no_row_version_for_a_row_already_at_its_level[postgres]` on Postgres 19, 5 of 5 settled rows keep `xmin`.
- "Each statement stays a seek on the path index, chunked and bounded as before": met for the statement count and size, EXECUTED (my script: 2 relabel `UPDATE`s and at most 8 bound values a statement at both base and tip for a 10,000-row region); the access path rests on the spec's probe, which I READ and did not run.
- "seen in `test_labels.py` on SQLite and on the Postgres leg": met, EXECUTED. The generic floor's spelling of the term is pinned by no test (L1).
- Tests item 3, the landed files run again on both engines: met on SQLite for `test_labels.py`, `test_rights.py` and `test_grants.py`, EXECUTED; on Postgres for `test_labels.py` only; `tests/base/test_write_at_scale.py` and the other files' Postgres legs are left to the pull request's CI.

## Findings, most severe first

- L1 (Tests, survived mutant; minor): the generic floor's `everyone_level <> :rank` term is pinned by no test. `src/vfs/storage/backends/database/labels.py:612` (`where(ranges, changed)`): with `changed` dropped from the floor's arm only, `test_labels.py` passes 22 of 22 (EXECUTED); the floor would rewrite settled rows again, which costs writes but leaves no row at a wrong level, since every row in the region is still set to *rank*. Fix text: in `tests/storage/database/test_labels.py:72-74`, add `"vfs_entries.everyone_level != "` as a fourth fragment to each of the three `SPELLINGS` tuples; the rendered SQL holds it on all three (EXECUTED: SQLite `... AND vfs_entries.everyone_level != ?`, Postgres `... AND vfs_entries.everyone_level != %(everyone_level_1)s`, the floor `... AND vfs_entries.everyone_level != ?`).
- L2 (Contract, decay): a maintainers page still says a posture change to the level already held rewrites every row. `documentation/maintainers/mounts.md:38` says "A `set_posture()` to the level already held still rewrites every row beneath it, so a process that names its posture at every start would relabel the whole storage at every start." After this change it counts and seeks every range beneath the path and writes none of those rows (EXECUTED: the second relabel of a settled 10,000-row subtree reported `rows` 0 in 36 statements). The kernel's read-before-write is still worth it, since the scan remains. Fix text: "A `set_posture()` to the level already held still reads every row beneath it, a count and a seek of every range, though it writes none whose level is already right, so a process that names its posture at every start would scan the whole storage at every start."

## Lenses

### Contract

Register: the spec's outcome, its two decisions, its Tests and Scale sections, the commit message, the docstrings of `Relabel`, `relabel_spans` and `_relabel_opens`, the module docstring of `labels.py`, the `Relabeller` and `_settled` docstrings, and every reader of `Relabel.rows` and of the `relabel` field of `set_posture`'s result.

NULL: `everyone_level` is `Column("everyone_level", SmallInteger, nullable=False)` at `src/vfs/models/rows.py:464` (READ), and every writer supplies a value: the mint's row dict (`writes.py:1396`), the transfers (`topology.py:349`, `:417`, `:517`), the root row (`engine.py:570`) and the relabel itself; `trash.py` and `edges.py` only select it (READ). So `everyone_level != :rank` is never unknown and no row is skipped for being NULL.

Readers of the count: `backend.py:1393` puts `done._asdict()` in the result and sizes nothing from it; `test_labels.py:123`, `:143` and `:178-179`, `test_rights.py:346` and `tests/support/grants_contract.py:807` each assert an exact count of rows that change or a lower bound that still holds, and all pass (EXECUTED on SQLite). `Relabeller.step` decides "done" by `plan.batches` being empty and advances the mark's cursor to `end(batch.spans)`, never by a rowcount (READ, `labels.py:378-389`, `:431`), so a resumed relabel is unaffected by the count's new meaning. `_batched` sizes chunks from `_counted`, a separate count taken before the write (READ, `labels.py:400-402`). No page under `docs/`, `documentation/` or `docs-app/src`, and no MCP or shell face, names the `relabel` field (READ, by grep); the one page that describes a relabel's writes is L2.

Close-out: clean for the three docstrings, the commit message's counts (11 and 11 before, 6 and 0 after, reproduced by the tests), NULL, and every reader of the count. Finding L2. Not reached: the public `set_posture` docstring in `src/vfs/base.py` was grepped for "relabel" and holds no count claim; I did not read it whole.

### Scale

The term is a filter on rows the path seek already reads, bound once per statement. No loop, chunk size or statement count changes. EXECUTED with a `before_cursor_execute` spy on SQLite over a 10,000-file subtree, three `set_posture` calls (to `read_write`, again to `read_write`, then to `none`): at the base `bd9bc4d1` 50, 36 and 36 statements with 2 relabel `UPDATE`s each and at most 8 parameters in any statement; at the tip the same 50, 36 and 36, 2 and 2, and 8. The rows written fell from 10,001 to 0 on the second call. On Postgres, a row that fails the `WHERE` in the statement's snapshot is not locked and gets no version, so a settled region costs no WAL or dead tuples (EXECUTED through the `xmin` test).

Close-out: clean; no statement grows with the region, the count is unchanged from the base, and the chunk plan is unchanged. Not reached: the spec's `EXPLAIN` probe at `agents/2026-12-04-a-relabel-writes-only-the-rows-whose-level-changes/probes/relabel_plan.py` was READ, not run; the daily rebuild over 10,000,000 rows was not measured.

### Tests

Mutants of `labels.py`, each against `tests/storage/database/test_labels.py` on SQLite: term dropped from the point statement, killed (1 failed); dropped from the range join, killed (1 failed); dropped from the generic floor's `OR` form, survived (L1); comparison flipped to `==` on every statement, killed (7 failed); term applied to the wrong column (`media_width`), killed (7 failed). The point mutant is killed because `/h` is a point and is already at the rank on the second pass; the join mutant by the five settled files. The Postgres test pins the row-version claim directly through `xmin`.

The test `test_a_relabel_writes_only_the_rows_whose_level_changes` annotates its fixture as `InMemoryStorage` and passes it to a helper typed `DatabaseStorage`; `ty` is at zero on the file (EXECUTED), so I did not file it.

Close-out: finding L1. Not reached: mutants on the Postgres leg; the floor is exercised only on SQLite with `range_source=None`, which is the only way any test reaches it.

### Ownership

Layer map: `vfs.storage.backends.database.labels` on rung 6, under `vfs.storage`, counting `vfs.native` as rung 0; adds no import to `src/`; ladder unchanged.

Size: `src/vfs/storage/backends/database/labels.py` 606 to 612; allowlist unchanged.

The term is built once per statement form, beside the statement, in the one function every relabel goes through (`relabel_spans`, which `Relabeller._advance` and `rebuild_labels` call). Two copies of `changed = entry.c.everyone_level != rank` sit in `relabel_spans` and `_relabel_opens`; passing it from the first to the second would join two functions over one expression, which I do not ask for.

Close-out: clean; no misplacement or duplication worth a move.

### Adversarial

Charter 1, a row skipped where it should be written. The skip leaves a row unwritten only when its level already equals the rank, so the only way to leave a wrong level is a row that reads as at the rank in the relabel's snapshot and is changed to another level by a transaction that commits after it. On Postgres an `UPDATE` does not lock or recheck a row that fails its `WHERE` in the snapshot, so the old unconditional statement would have waited on such a writer (or, under the `REPEATABLE READ` pin, failed and retried) and overwritten it, where the new one passes it by. That writer cannot exist (INFERRED, from READ of `labels.py:37-61`, `authorized.py:228-235` and [the label memo](../research/2026-11-14-a-mint-must-prove-its-label-against-a-posture-change-committed-inside-its-window.md)): every writer of `everyone_level` other than a relabel stamps a label it read through `labels_for` or `posture_beneath`, both of which watch the everyone stamp, and every such attempt ends in `hold_postures` under a shared lock to its commit. A posture write takes the stamp first, so a minting or moving writer either committed before the posture row did, and so before any relabel chunk began, or meets the moved stamp at its hold and redrives under the new posture. A relabel chunk therefore never races a writer that will commit a stale label. The proof never relied on the relabel's write touching every row; the memo's contention run records the relabel's writes to folder rows as a cause of retryable conflicts on `base`, which the skip now reduces.

Charter 2, overlapping posture changes and a resumed relabel. Each plan reads its rank from the posture rows under the admin lock and is remade on any revision or cursor change (READ, `labels.py:365-403`); the skip compares against that rank, so a row left by an earlier posture at a level the later one also gives is correctly left. Resume uses the mark's cursor, never the rowcount (Contract ledger). SQLite has one writer, so no interleaving reaches it.

Charter 3, engines agree. SQLite and Postgres gave the same counts in the two tests (EXECUTED); the floor's rendered SQL holds the term (EXECUTED) and its behaviour test passes on SQLite (EXECUTED), though the term there is unpinned (L1).

Close-out: no executed failure. Not reached: a live two-session interleaving on Postgres of a relabel chunk against an uncommitted stale writer; charter 1's conclusion is INFERRED from the hold protocol, and the claim that such a writer would have been overwritten by the old statement is from Postgres's documented `UPDATE` semantics, not run here.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder, no artifacts. Boundary touched: access control, through the derived label that a partial caller's read is judged by (`rights.py:809-811`, `:1320`, `:1382`); the lower-trust principal is any caller whose read is filtered by `everyone_level >= need`, the action is a read after a posture change, the control is the relabel that brings every row to the posture's level together with the in-flight marks that compile the posture as a cover or a hole until it settles, and the sink is a row served at a wrong level. The SQL builders change by one bound comparison against an integer the code computes from `LEVEL_RANK`, never from caller input, so no injection surface is added. Blocks read in `ATTACK-CLASSES.md`: Access control, Business logic, Injection. Records: rejected, "a relabel that skips rows leaves a row more open than its posture": a skipped row is by construction at the target level, and no writer can commit a stale label after the posture commits (Adversarial, charter 1); rejected, "the term opens an injection": the rank is a bound integer. No confirmed or needs_validation record.

## Standards checks

- Tests first: not reproduced by restoring the base over the tip; the mutants that remove the term from the point and join statements stand in for the red run and turn the new SQLite test red (EXECUTED).
- The constitution (`context/standards/constitution.md`): no verb, result field or primitive changes shape; the `relabel` field keeps its keys and changes the meaning of `rows` to rows changed, which the spec declares; Article 1's primitives are not composed or manipulated.
- The production posture (`AGENTS.md`): no SQLite assumption, the term is portable SQL on all three spellings; no statement grows with batch size (EXECUTED count); budgets unchanged; no scale cap; no numpy.
- The patterns standard (`context/standards/how-we-code.md`): the new tests count rows, statements and kept `xmin`s, never time.
- Tooling: `ruff check`, `ruff format --check` and `ty check` at zero on both files (EXECUTED); imports at the top (`literal_column`, `relabel_spans`, `cover` and the `TYPE_CHECKING` import of `DatabaseStorage`); no `assert` added to `src/`; no spec number in a comment or docstring; the test comment is two lines.

## Disposition

- L1: fixed as written. Every `SPELLINGS` tuple now requires `vfs_entries.everyone_level != `, so the generic floor's term is pinned beside the two engines'.
- L2: fixed as written. The maintainers' mounts page says a posture change to the level already held reads every row beneath it and writes none whose level is already right.

## Verdict

Lands: nothing High or Medium stands; every relabel statement now skips only rows already at the target level, no NULL can reach the comparison, no writer can commit a stale label beside a relabel chunk, the statement count is unchanged, and the two Lows are a missing fragment in the spelling test and a stale sentence in the maintainers' mounts page.
