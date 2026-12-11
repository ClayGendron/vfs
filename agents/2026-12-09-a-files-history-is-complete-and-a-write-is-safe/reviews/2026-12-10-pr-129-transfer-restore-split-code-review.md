# Code review of the split of `transfer_rows` and `restore_rows` on their phases

A fresh reader that did not write the change reviewed the range `4dfa1698..f97a5b77`, 2 commits, on a clean tree at `f97a5b77` (`git status --porcelain` empty). The declared contract is finding M1 of [the follow-up code review](2026-12-10-pr-129-follow-up-code-review.md) and Q-4 of [the code style review](2026-12-10-pr-129-code-style-review.md): split the two functions on their phase boundaries, name the values each phase passes, and keep every answer, statement, lock and seam as it was. Method: a single pass with no parallel readers, the five lenses in order, each finding put through a refutation attempt before it was ranked, then the Security lens in guidance mode. The review was boxed at 60 minutes; where it stood at the end of the box is stated under Verdict. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning.

What was run: a differential harness written for this review (the base tree `4dfa1698` against the tip, same scenarios, answers, statements with their bind values, and stored state recorded), on SQLite and on Postgres 16.16 with pgvector 0.8.1; nine test files at the tip on SQLite and their Postgres leg; eleven hand-off mutants against a scratch copy of the tip; an `ast` measurement of both trees; `ruff check`, `ruff format --check`, `ty check` and `tests/lint`. What was left to the pull request's CI: the whole suite, `scripts/ci.sh`, the 100% coverage gate, `scripts/docs.sh check`, and every Python and Postgres version other than 3.13 and 16.

## Scope

- `72e67ea1` Split transfer_rows and restore_rows on their phases: `src/vfs/storage/backends/database/topology.py` (1,028 to 1,148 lines) and `src/vfs/storage/backends/database/trash.py` (1,207 to 1,357 lines). No file under `tests/` changes.
- `f97a5b77` Record the split of transfer_rows and restore_rows in the review and the work list: a Disposition line for M1 in the follow-up review and a status line in the work list.

Out of scope by the brief: behaviour that is the same at base and tip (noted as pre-existing where met), findings L1 to L3 of the follow-up review, and the public signatures of `transfer_rows` and `restore_rows`.

## Acceptance criteria against evidence

- **The answers are the same.** Met, EXECUTED. Every answer (`model_dump` of the result, errors, warnings and their order) was equal between base and tip in 2,280 scenarios on each engine (five callers: system, owner, a caller with partial grants, a caller with none, anonymous) and in 552 staged-rival variants on each engine. Pinned in the tree by `tests/storage/database/test_topology.py`, `tests/storage/database/test_trash.py` and `tests/storage/test_conformance.py`.
- **The statements, their order and their count are the same on SQLite and Postgres.** Met, EXECUTED. SQLite: 36,887 statements in 2,280 scenarios, all equal with their binds; in a second configuration with seam markers, 33 of 1,368 scenarios differ in bind order only, two runs of the base against each other differ in the same 33, and the second base run equals the tip in all 1,368 with every bind in place. Postgres: 38,123 statements and bulk-insert records in 2,280 scenarios; 2,258 scenarios equal, 22 differ only in the order of rows inside one statement's bind set, and two runs of the tip against itself differ in the same way and the same count (see the Adversarial lens). No statement was added, dropped or reordered.
- **The lock is first and is not held longer.** Met, EXECUTED and READ. The first statement after `BEGIN` in every recorded tip scenario is the read of `vfs_lock` (SQLite 1,254 of 1,254, Postgres 2,090 of 2,090); `serialize(session, tables.lock)` is the first call of both functions (`topology.py:350`, `trash.py:515`); the statement stream after it is the base's, so nothing was moved ahead of it and nothing was added behind it.
- **The seams fire at the same points and the same number of times.** Met, EXECUTED. With a marker recorded in the statement stream at each seam, base and tip agree on position and count: `transfer:post-snapshot` 610, `transfer:post-collect` 480, `transfer:after-postures` 462, `restore:post-resolve` 74 on Postgres; 602, 474, 457 and 74 on SQLite over three callers. `transfer:post-collect` has one call site at the tip (`topology.py:416`) where the base had two, and fires once per pair that reaches an apply, as before.
- **The order of the checks inside a pair and inside a target is the same.** Met, READ and EXECUTED. The exit trace under the Contract lens maps each of the 25 exits of the old transfer loop body and the 14 steps of the old restore body to its new line, in the old order. Across the five callers the run drew 506 `permission_denied`, 1,306 `unauthenticated` and 1,701 `not_found` errors, each equal to the base's in kind, message and position.
- **`admit(...)` raises where it raised.** Met, EXECUTED. In 552 variants a rival changed one row's label on the attempt's own session at `transfer:post-snapshot` or `transfer:post-collect`; 172 variants took two attempts and 380 took one, on base and tip alike, and the statement at which the first attempt stopped is the same statement in both trees.
- **The state carried between pairs is the same.** Met, EXECUTED, with one gap in the tree's own tests (finding L2). Eight of eleven mutants of the new hand-offs are killed by the tree's tests; two reachable ones survive them and one is judged equivalent; the scenarios that carry the state (chained pairs, a source an earlier pair grew, a self-transfer followed by a precondition on the same path, a missing source after an earlier landing) compared equal between base and tip.

## Findings, most severe first

No High and no Medium finding. Four Low findings; none changes behaviour.

**L1. Low. [`topology.py:410`](../../../src/vfs/storage/backends/database/topology.py) says every check runs before the pair's first write; a move still judges the rows beneath its source after its first write.** EXECUTED. The docstring of `_transfer_pair` reads "every check the ladder holds runs before the pair's first write", the docstring of `_apply_pair` says the same in other words, and the commit message of `72e67ea1` says the pair is "judged … and only then applied". `_rewrite_descendants` (`topology.py:868`) calls `admit` on the moved descendants and on the paths they land at, and it runs after the root claim, the edge repoint and, for a replacing move, the occupant's tombstone. In the staged-rival variant of the scenario `move:N:dir-free` (the rival removes the caller's rights on `od/sub/y.txt` at `transfer:post-collect`) statements 20 to 23 are the root claim and the repoint, statement 24 is the descendant read whose `admit` raises, and statement 25 is the `BEGIN IMMEDIATE` of the redrive. The behaviour is the base's and is safe (the raise rolls the attempt back); the sentence is new in this range and promises more than the code does. A reader who trusts it will place a new write in `_apply_move` believing no rights check can follow it. Refutation tried: the descendant check could be read as not "a check the ladder holds"; it is, since it judges `move_rung` and `create_rung` rows through the same `admit`. Fix: say that the ladder's checks on the source, the destination and the copied subtree precede the first write, and that a move judges the rows beneath its source, and each path they land at, after its root claim.

**L2. Low. [`topology.py:497`](../../../src/vfs/storage/backends/database/topology.py) and [`topology.py:574`](../../../src/vfs/storage/backends/database/topology.py): the two landings that are not marked mutated are pinned by no test in the files run.** EXECUTED. `_Landed.mutated` defaults to `True` (`topology.py:243`); a self-transfer passes `mutated=False` and a replacing copy passes `mutated=status != "unchanged"`, so that a later pair naming the same path with `if_vids` is not refused as "already moved or wrote". Two mutants that force `mutated` to `True`, one at each site, pass all 556 tests selected from `test_topology.py`, `test_trash.py`, `test_conformance.py`, `test_authorized.py` and `test_coherence.py`. Both states are reachable for copy: `[(a, a), (a, n)]` with `if_vids` naming `a`, and `[(a, same)]` unchanged followed by `(same, n)` with `if_vids` naming `same`. Run through the differential harness, the first mutant turns three scenarios that land at the tip (`copy:N:cond:self-then-cond`, `copy:R:cond:self-then-cond`, `copy:R:cond:self-twice-cond`) into `vfs.invalid` "if_vids names a source that an earlier pair in this call already moved or wrote", and the second does the same to two (`copy:R:cond:unchanged-then-cond-src`, `copy:R:cond:unchanged-then-self-cond`); base and tip agree on all five. The base carried the same rule inline and had the same gap, so the gap is pre-existing; it is ranked here because the range turns the rule into a default argument, which is the shape most easily lost in a later edit, and adds no test. The ranking table of the code review procedure places a surviving mutant under High; it is Low here because the rule and its gap are the base's and the range changes neither, and the differential run stands in for the missing pin for this landing only. Fix: two contract tests in `tests/support/storage_contract.py`, one per case above, each asserting the second pair lands.

**L3. Low. [`trash.py:780`](../../../src/vfs/storage/backends/database/trash.py), [`trash.py:880`](../../../src/vfs/storage/backends/database/trash.py), [`trash.py:925`](../../../src/vfs/storage/backends/database/trash.py): the in-place test of a restore claim is written three times.** READ. `str(c.dest) == c.row["path"]` appears negated in `_plan_restore` and plain in `_claim_restores` and `_rewire_restored`; the base wrote it twice. The three must agree or a claim is both restored in place and rewired, or neither. Fix: a property on `_RestoreClaim` (`in_place`), read at the three sites.

**L4. Low. [`trash.py:520`](../../../src/vfs/storage/backends/database/trash.py) and [`trash.py:525`](../../../src/vfs/storage/backends/database/trash.py): `restore_rows` appends to the list a `_Judged` tuple holds, through an alias.** READ. `errors = judged.errors` followed by `errors.append(plan)` changes the value the judging phase returned, which the split otherwise treats as finished. Nothing reads `judged.errors` afterwards, so there is no defect today. Fix: `errors = [*judged.errors, plan]`. Of the same family and not ranked separately: `_Transfer` is a frozen dataclass (`topology.py:173`) and `_Restore` a `NamedTuple` (`trash.py:404`) for the same role; `_execute_move` takes unpacked plan fields where `_execute_copy` and `_execute_replace_copy` take the plan; and `ledger.own` is handed down four levels as a mutable `set[str]` although the ledger's docstring says only `land` and `refuse` write it.

Notes, labelled pre-existing (the same at base and tip, not findings of this range):

- The subtree read of a directory copy or move carries no `ORDER BY`. Its row order decides which fresh id each copied row receives, the row order of every bulk insert, and the order in which the path rewrite's `executemany` takes its row locks. No answer and no stored state compared by path depended on it (EXECUTED); two transfers take `vfs_lock` first (READ), so the order is no deadlock risk between them (INFERRED); against a writer that locks several of the same rows without `vfs_lock` the exposure is INFERRED and was not staged.
- A batch move issues 14 statements per pair (28,010 for 2,000 pairs) and a batch copy 16 (32,013), on base and tip alike.
- The planner-statistics step on SQLite attaches a `vfs.unavailable` warning (SQLITE_BUSY) to a result on some runs and not others, at base and tip alike.
- The Disposition line for M1 says the 174 Postgres differences vanish "once the order in which the mount's indexes are created is held fixed". That holds for a harness that makes one mount per scenario; on one long-lived mount, with the index order fixed, two runs of the same code still differ in bind order in 22 of 2,280 scenarios (see the Adversarial lens). The commit message of `72e67ea1` says the statements are "the same … on Postgres 16" without that qualification.

## Lenses

### Contract

Method: [`.claude/skills/contract_review/SKILL.md`](../../../.claude/skills/contract_review/SKILL.md). Every changed function was compared old against new, and every exit of the old loop bodies was traced to its new home. All rows are READ; the differential run under the Adversarial lens is the executed check of the same table.

| # | Exit or step of the old body | Base lines | Tip lines |
|---|---|---|---|
| T0 | `serialize`, gate refusal, snapshot, seam `transfer:post-snapshot`, `now` | `topology.py` 203 to 214 | 350 to 360, 371 |
| T1 | source and destination overlap | 230 to 233 | `_judge_source` 454 to 456 |
| T2 | source missing, index kept for the missed-source hint | 235 to 248 | 458 to 469, `_Ledger.refuse` 310 to 312 |
| T3 | source is the root | 249 to 252 | 470 to 472 |
| T4 | `admit` of the source | 253 | 473 |
| T5 | source already moved or written, `if_vids` | 254 to 257 | 474 to 476 |
| T6 | stale source, reported once | 258 to 262 | 477 to 478, `refuse` 306 to 309 |
| T7 | self-transfer checks | 263 to 273 | `_judge_self` 488 to 495 |
| T8 | self-transfer lands, not marked mutated | 274 to 278 | 496 to 497 |
| T9 | destination parent error | 279 to 282 | `_judge_pair` 434 to 436 |
| T10 | occupant read and destination requirement | 283 to 284 | 437 to 438 |
| T11 | `_admit_occupant` refusal | 286 to 288 | 441 to 442 |
| T12 | replacing copy: fetch, `admit`, source body, seam | 289 to 293 | 445 to 447, seam at 416 |
| T13 | replacing copy refused | 306 to 308 | `_apply_replacing_copy` 568 to 569 |
| T14 | replacing copy lands | 309 to 318 | 570 to 574 |
| T15 | free destination under a precondition | 320 to 327 | `_judge_free_destination` 533 to 538 |
| T16 | destination inside the source | 328 to 332 | 539 to 541 |
| T17 | subtree fetch and copy `admit` | 333 to 335 | 542 to 544 |
| T18 | path budget | 336 to 339 | 545 to 547 |
| T19 | seam `transfer:post-collect` | 342 | `_transfer_pair` 416 |
| T20 | `destination_postures` | 343 | `_apply_pair` 558 |
| T21 | move: occupant tombstone error | 345 to 351 | `_apply_move` 582 to 593 |
| T22 | move: `_execute_move` error | 352 to 369 | 594 to 596 |
| T23 | move lands; descendant ids recorded | 370 to 373, 401, and 729 to 731 of the old `_rewrite_descendants` | 597 to 598, ids returned to `_Ledger.land` |
| T24 | copy: created-row `admit` refusal | 375 to 380 | `_apply_copy` 607 to 611 |
| T25 | copy lands | 381 to 401 | 612 to 616 |
| T26 | epilogue: errors, hints, changes | 402 to 418 | `transfer_rows` 384 to 401 |
| R1 | `serialize` | `trash.py` 419 | 515 |
| R2 | gate refusal | 420 to 421 | 516 to 517 |
| R3 | the three reads | 427, 428, 435 | `_read_reached` 691, 692, 699 |
| R4 | per target: verdict, permit, ladder answer, stale, parents, claim | 448 to 475 | `_judge_targets` 731 to 756 |
| R5 | minted-ancestor labels and the barred ancestor | 481 to 491 | `_plan_restore` 773 to 778, `_barred_ancestor` |
| R6 | plan for moved restores | 493 to 511 | 779 to 786 |
| R7 | live row beneath | 513 to 516 | 787 to 789 |
| R8 | hint and refusal | 517 to 523 | `restore_rows` 526 to 531 |
| R9 | seam `restore:post-resolve` | 527 | `_apply_restore` 854 |
| R10 | `now` | 528 | 855 |
| R11 | writes inside the savepoint | 531 to 560 | `_claim_restores` 881 to 891, `_restore_in_place` |
| R12 | guard refusal | 561 to 562 | 892, 857 to 858 |
| R13 | rehome, postings, repoint, version bump | 563 to 571 | `_rewire_restored` |
| R14 | final rows | 572 to 574 | 864 to 866 |

Contract ledger:

- The answers, statements, lock and seams are kept: confirmed, see the criteria above.
- One reading-level difference: the old `restore_rows` called `judging(session, create_rung)` even when errors already stood, the new one only when none do. `judging` reads `session.info` and returns a value; it issues no statement and raises nothing (READ), and the differential run shows no effect (EXECUTED). Not a finding.
- `_transfer_pair` and `_apply_pair` docstrings overstate the judge-then-apply order for a move: finding L1.
- The Disposition's numbers for the functions' size (87 lines at depth 2 from 247 at depth 5; 50 at depth 2 from 190 at depth 5) are confirmed by the `ast` measurement under Ownership (EXECUTED).

### Scale

Method: [`.claude/skills/scale_review/SKILL.md`](../../../.claude/skills/scale_review/SKILL.md). The multiplier is per file write and per batch. EXECUTED on SQLite, base against tip, 2,000 pairs or targets in one call: copy 32,013 statements in both, replacing copy 12,007 in both, move 28,010 in both, a refused move of 2,001 pairs 28,011 in both, restore of 2,000 targets 13 in both; the statement shapes are the same set in both. The range adds no statement, no `IN` list and no loop over batch input that was not there; the new per-pair objects (`_Transfer` is built once per call, one `_Landed` or `_Refusal` and one plan per pair) are a constant number of small allocations per pair (READ). The lock is held for the same statements. The per-pair statement count of a batch move and copy is noted above as pre-existing. Not run: a 10,000-pair batch and the Postgres leg of this count; both are INFERRED the same from the per-scenario statement equality on Postgres.

### Tests

Method: [`.claude/skills/test_review/SKILL.md`](../../../.claude/skills/test_review/SKILL.md). The range changes no test, which is right for a change that keeps behaviour; the question is whether the tests in the tree would catch a slip in the new hand-offs. Eleven mutants were applied one at a time to a scratch copy of the tip and run against `test_topology.py`, `test_trash.py`, `test_conformance.py` (SQLite and memory legs), `test_authorized.py` and `test_coherence.py`, stopping at the first failure. EXECUTED.

| Mutant | Result | Killed by |
|---|---|---|
| a move returns no descendant ids | killed | `tests/storage/database/test_topology.py::TestDestinationsAreJudged::test_a_move_pair_whose_source_an_earlier_pair_grew_is_refused_in_place` |
| a copy records its root id only | killed | `tests/storage/database/test_topology.py::TestDestinationsAreJudged::test_a_pair_whose_source_an_earlier_pair_grew_is_refused_in_place` |
| the stale source is reported for every pair | killed | `tests/storage/database/test_topology.py::TestReplacingTransfers::test_named_source_and_dest_preconditions_on_move_and_copy` |
| the missed-source index is off by one | killed | `tests/storage/test_conformance.py::TestMemoryConformance::test_move_batch_is_staged_atomic` |
| a replacing copy's warnings are dropped | killed | `tests/storage/database/test_topology.py::TestReplacingTransfers::test_replacing_copy_edge_branches_unverifiable_dialect_and_non_content_bytes` |
| restore skips the live-row-beneath check | killed | `tests/storage/test_conformance.py::TestMemoryConformance::test_restore_of_a_directory_with_a_live_row_beneath_is_exists` |
| restore ignores a barred ancestor | killed | `tests/storage/database/test_trash.py::TestSelectiveRestore::test_restore_handles_oracle_anonymous_ext_and_precedence` |
| a self-transfer is marked mutated | survived, 556 passed | finding L2 |
| an unchanged replacing copy is marked mutated | survived, 556 passed | finding L2 |
| a landing is not recorded as a prior destination | survived, 556 passed | judged equivalent, INFERRED: the test `src not in prior_dests` needs a source that an earlier pair wrote and that is then missing, which the duplicate and covered-source refusals reach first |
| restore skips member directories | killed | `tests/storage/database/test_trash.py::TestSelectiveRestore::test_selective_subdirectory_restore_excludes_earlier_deleted_files` |

Tests at the tip, EXECUTED, `-n 2 -p no:cacheprovider`:

- SQLite, 774 passed: `tests/base/test_copy_across_mounts.py` 20, `tests/base/test_dispatch.py` 349, `tests/storage/database/test_authorized.py` 54, `test_coherence.py` 39, `test_races.py` 7, `test_replays.py` 62, `test_rights.py` 67, `test_topology.py` 56, `test_trash.py` 120.
- Postgres 16.16, `-m postgres`, the same nine files, 176 passed: `test_races.py` 152, `test_replays.py` 16, `test_rights.py` 3, `test_authorized.py` 2, `test_coherence.py` 1, `test_dispatch.py` 1, `test_trash.py` 1.
- Postgres 16.16, `tests/storage/test_conformance.py -m postgres -k "move or copy or restore or transfer"`: 138 passed.
- `tests/lint`: 55 passed.

The claim of full line coverage of both modules was not reproduced; it is left to the coverage gate in CI.

### Ownership

Layer map: vfs.storage.backends.database.topology on rung 10, vfs.storage.backends.database.trash on rung 10; adds `dataclasses`, `typing.NamedTuple` and `typing.Protocol` (standard library, no rung) and `vfs.ops.Rung` under `TYPE_CHECKING` in place of `vfs.ops.Needs`; ladder unchanged.

Size: topology.py 1,028 to 1,148, trash.py 1,207 to 1,357; allowlist unchanged (`git diff 4dfa1698..f97a5b77 -- tests/lint` is empty).

Method: [`.claude/skills/ownership_review/SKILL.md`](../../../.claude/skills/ownership_review/SKILL.md), with an `ast` script over both trees. EXECUTED.

| Function | Span, base to tip | Code lines | Parameters | Nesting depth |
|---|---|---|---|---|
| `transfer_rows` | 247 to 87 | 217 to 53 | 13 to 13 | 5 to 2 |
| `restore_rows` | 190 to 50 | 159 to 19 | 15 to 15 | 5 to 2 |
| `_admit_occupant` | 28 to 25 | | 10 to 6 | |
| `_execute_copy` | 89 to 72 | | 15 to 4 | |
| `_execute_move` | 73 to 65 | | 13 to 6 | |
| `_execute_replace_copy` | 118 to 110 | | 10 to 3 | |
| `_rewrite_descendants` | 41 to 31 | | 9 to 5 | |
| `_plan_moved_restore` | 40 to 33 | | 8 to 4 | |

New helpers at the tip, as span, parameters, depth: `_transfer_pair` 9, 3, 1; `_judge_pair` 28, 3, 1; `_judge_source` 30, 3, 2; `_judge_self` 16, 4, 3; `_judge_free_destination` 24, 5, 2; `_apply_pair` 9, 4, 1; `_apply_replacing_copy` 11, 3, 1; `_apply_move` 22, 5, 1; `_apply_copy` 16, 5, 1; `_Ledger.land` 8 and `.refuse` 9; `_read_reached` 19, 4, 1; `_judge_targets` 54, 6, 4; `_plan_restore` 31, 2, 2; `_barred_ancestor` 17, 5, 3; `_apply_restore` 20, 4, 1; `_claim_restores` 24, 5, 3; `_restore_in_place` 15, 2, 2; `_rewire_restored` 19, 5, 1.

Is it a better shape? Yes, by what Q-4 asked for. The phases can be read in order from the two public functions: read, judge, plan, apply. The values each phase passes have names (`_Transfer`, `_Refusal`, `_Landed`, the three plans, `_Ledger`; `_Restore`, `_Reached`, `_Judged`, `_RestorePlan`). The state carried between pairs has one owner with two writers, `_Ledger.land` and `_Ledger.refuse`, where the base updated eight collections inline through one loop body (`own`, `mutated_own`, `prior_dests`, `reported_stale_src`, `source_misses`, `pending`, `errors`, `warnings`). Parameter lists of 15, 13 and 10 fall to 3 to 6. The two seam calls for `transfer:post-collect` are one. Judging precedes applying for every check but the one finding L1 names. The types sit in their group beside their user and the private functions under the trailing banner, comments are at most two lines, no import is function-local, and no comment cites a spec (EXECUTED by script and by `tests/lint`).

What it costs: 270 more lines across the two modules, 12 new private types and one union alias; `_judge_targets` is still 54 lines at depth 4 with 6 parameters and is the one helper that did not come down to the size of the rest; the in-place predicate is now written three times (finding L3); the two request types disagree on their kind (finding L4). The public signatures keep 13 and 15 parameters, which is out of scope. None of the costs argues against the split.

### Adversarial

Method: [`.claude/skills/adversarial_review/SKILL.md`](../../../.claude/skills/adversarial_review/SKILL.md), executed repros only. The harness imports the base tree from a `git archive` of `4dfa1698` and the tip from the checkout, fixes the id generator and the hash seed so both trees mint the same ids, builds one world per scenario (public, read-only, private, open and labelled trees, trashed rows, grants for one caller), and records for every call the answer, every statement with its binds, every bulk-insert row set (a Postgres `COPY` is invisible to the cursor hook) and the stored rows afterwards. Ids are compared by the path the row sits at.

| Charter | Engine | Scenarios | Statements | Result |
|---|---|---|---|---|
| Every verb shape, five callers | SQLite | 2,280 | 36,887 | 2,280 equal in answers, state and statements with binds |
| The same with seam and bulk markers | Postgres | 2,280 | 38,123 | 2,258 equal; 22 equal in answers and state, bind order differs inside one statement |
| The tip against itself | Postgres | 2,280 | 38,123 | 2,258 equal; 22 bind-order only |
| Seam markers, three callers | SQLite | 1,368 | 28,824 | 1,335 equal; 33 equal in answers and state, bind order differs |
| The same, the base against itself | SQLite | 1,368 | 28,824 | 1,335 equal; the same 33 scenarios differ in bind order only |
| The same, the second base run against the first tip run | SQLite | 1,368 | 28,824 | 1,368 equal in answers, state and statements with binds |
| The same, the tip against itself | SQLite | 1,368 | 28,824 | 1,357 equal; 11 bind-order only, a subset of the 33 |
| A rival relabels a row at a seam | SQLite | 552 | 20,849 | 552 equal; 172 took two attempts, 380 one, in both trees |
| The same | Postgres | 552 | 20,360 | 550 equal; 2 bind-order only |
| 2,000-pair batches and a 2,000-target restore | SQLite | 5 | 100,054 | equal counts and shapes |

Outcomes covered in the first row, counted per call: 288 landed and 2,007 refused; error kinds `exists` 205, `invalid` 341, `unaddressable` 18, `not_found` 1,701, `wrong_kind` 22, `conflict` 65, `permission_denied` 506, `unauthenticated` 1,306.

What each difference was. Every one of the differing scenarios copies or moves a directory (for example `copy:N:dir-free`, `move:N:dir-then-self-moved`, `copy:R:cond:dir-then-replace-child`). The statements that differ are the bulk inserts into `vfs_entries`, `vfs_segments`, `vfs_edges`, `vfs_versions`, `vfs_version_subjects` and `vfs_content`, the body read, the path rewrite's `executemany`, and the segment update; in each the same set of rows is bound in a different order. The source is the subtree read, which has no `ORDER BY`.

The author's explanation, checked. EXECUTED on Postgres: in 14 fresh processes with one storage each, the indexes of `vfs_entries` were created in the same order, the planner chose `ix_vfs_entries_live_children`, and the subtree's rows came back in the same order. With eight storages in one process there were eight index creation orders and two plans (`ix_vfs_entries_live_path` or `ix_vfs_entries_live_children`; the later-created of the two won the cost tie eight times of eight), and the row order followed the chosen index. The mechanism is confirmed for fresh mounts. It is not the whole account: with one mount and one index order, the tip against itself still differs in 22 scenarios on Postgres, and on SQLite, which has no such index race, the base differs from itself in 33 scenarios and the tip from itself in 11. The row order also moves with something that is not fixed between two runs of one tree. The cause was not established inside the box (INFERRED: the planner's statistics, which on SQLite a background task refreshes at a moment the calls do not wait for, and which on Postgres change as the table grows). Can an answer, stored state or lock order depend on it? Answers: no, in 2,832 compared scenarios per engine. Stored state: only in which fresh id a copied row receives; by path the state is equal. Lock order: the row locks of the path rewrite are taken in that order, behind `vfs_lock`, in base and tip alike; noted above as pre-existing.

The author's harness, read once after this one had run. It makes one mount per scenario, uses six callers including a call with no authority, runs 709 scenarios per caller, and records answers, statements with binds and the entry table. It has what this harness lacks: the no-authority caller, a fresh mount per scenario, and more scenario shapes. It could have missed what this one checked: where the seams sit in the stream, where an `admit` raises when a rival moves a label mid-attempt (without a staged rival no in-transaction `admit` fires behind the gate), the rows of a Postgres `COPY`, and whether the same code differs from itself. Neither found a difference in behaviour.

## Security

Method: [`.claude/skills/security-audit/SKILL.md`](../../../.claude/skills/security-audit/SKILL.md) in guidance mode; no run folder was made. The boundary the range touches is the caller's rights inside a serialized transfer and restore: which rows a caller may learn exist, which it may move, copy, overwrite or bring back. Attack-class blocks read: injection; access control; resource and file handling; cryptography and secrets; business logic; feature abuse and data leakage; chained vulnerabilities and trust boundaries.

Records: none confirmed. Candidates raised and rejected:

- An existence oracle from a reordered refusal (a caller without rights learning `exists` or `wrong_kind` where the base said `not_found`). Rejected, EXECUTED: the answers of the partial, the unprivileged and the anonymous caller are equal to the base's in all 1,368 of their scenarios, in kind, message and order.
- A write that survives a rights refusal, since a move's descendant check follows its root claim (finding L1). Rejected, EXECUTED: the `admit` raise aborts the attempt, the redrive begins a new transaction, and the stored state equals the base's in all 552 rival variants.
- Restore as a way around a barred ancestor or a live row. Rejected, EXECUTED: the three restore mutants are killed by the tree's tests and the 104 restore shapes per caller are equal to the base's.
- Injection through a new statement. Rejected, EXECUTED: the range issues no statement the base did not; the statement texts are equal.
- Resource growth with batch size. Rejected, EXECUTED: statement counts at 2,000 pairs are equal.
- Secrets, cryptography: not touched by the range (READ).

## Standards checks

- Tests first: not reproduced and not applicable in the usual form; the range adds no behaviour and no test, and the tree's tests pass unchanged at the tip. Finding L2 names the one hand-off they do not pin.
- Constitution ([AGENTS.md](../../../AGENTS.md)): imports at the top, file organization, comments of at most two lines and no spec citation in code hold in both files (EXECUTED by script and `tests/lint`, 55 passed). The work's documents are under `agents/` in the impersonal voice (READ).
- Production posture: no statement grows with batch size beyond the base's; both engines were run; no lock is held longer (EXECUTED).
- Patterns standard ([how-we-code.md](../../../context/standards/how-we-code.md)): the smells the split was asked to remove (a long method, long parameter lists, deep nesting) are removed in the two public functions; findings L3 and L4 name the residue (READ and EXECUTED by the `ast` script).
- Tooling: `ruff check src/ tests/`, `ruff format --check src/ tests/` and `ty check src/ tests/` are at zero at the tip (EXECUTED). `scripts/ci.sh` and `scripts/docs.sh check` were not run; a docstring changed under `src/vfs/`, so the docs gate is owed to CI.

## Disposition

- L1: fixed: the docstring of `_transfer_pair` now says that the checks on the source, the destination and its occupant run before the pair's first write, and that a move judges the rows beneath its source in `_rewrite_descendants` after that write. The change is the docstring alone, in the commit that adds this file. The message of `72e67ea1` keeps its wording, since a pushed commit is not rewritten.
- L2: fixed: `tests/support/storage_contract.py` gains `test_a_pair_that_changed_nothing_leaves_its_path_open_to_a_later_condition`, which runs on every engine leg of the conformance suite. It lands `[(a, a), (a, n)]` with `if_vids` naming `a`, with and without `replace`, and `[(a, same), (same, n)]` with `if_vids` naming `same` where the two bodies are equal. EXECUTED: with `mutated=True` forced at the self-transfer landing the test fails with "if_vids names a source that an earlier pair in this call already moved or wrote" at `/a.txt`; with it forced at the replacing-copy landing it fails with the same refusal at `/same.txt`; on the tree as it stands it passes on SQLite, in memory and on Postgres 16.
- L3: fixed: `_RestoreClaim.in_place` holds the predicate, and `_plan_restore`, `_claim_restores` and `_rewire_restored` read it.
- L4: fixed: `restore_rows` copies the judged refusals once, `errors = [*judged.errors]`, and the later copy is gone, so the value the judging phase returned is no longer written through an alias. The three notes of the same family (`_Transfer` a dataclass where `_Restore` is a `NamedTuple`, `_execute_move` taking unpacked plan fields, `ledger.own` handed down as a set) are not answered: none was ranked, and each is a change of shape across several helpers.

## Verdict

Lands. The split keeps behaviour: across 2,280 scenarios and 552 staged-rival variants on each of SQLite and Postgres 16, no answer, no stored state compared by path, no statement text, no statement count, no seam position and no lock position differs between base and tip, and the only differences seen (the order of rows inside one bind set of a directory copy or move) appear equally between two runs of one tree (the tip on Postgres, the base and the tip on SQLite). The four findings are Low: one docstring that promises more than a move does (L1), two reachable hand-offs no test pins (L2), and two small shape residues (L3, L4). None blocks the landing; L1 is worth fixing before the sentence is relied on.

Where the review stood at the end of the 60-minute box: all five lenses and the Security lens were completed inside it. Not reached: a 10,000-pair batch, and the batch statement count on Postgres; a staged writer against the row-lock order of the path rewrite (the pre-existing note); the cause of the row-order variation between two runs of one tree, which stays INFERRED; the no-authority caller that the author's harness has and this one lacks; the coverage figure; Postgres versions other than 16; the whole suite, `scripts/ci.sh` and `scripts/docs.sh check`, which are the pull request's CI.
