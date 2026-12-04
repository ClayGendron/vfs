# Spec review: Every written file reports its recorded hash, and replacing a damaged body preserves the evidence

Reviewed: [the spec](../spec.md) as the draft committed at `a4111181` on the branch `every-written-row-reports-its-hash-and-no-verb-launders-a-damaged-body`, which stacks on the open pull request of [the checked read](../../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md) and is 12 commits ahead of `origin/dev` at `bd9bc4d1`. The reviewer is the build's own reader and did not write the draft; no summary of it, account of its writing or expected verdict was given. Read with it: the checked read's spec including "As built" and "After the code review", [AGENTS.md](../../../AGENTS.md), the [deletes spec](../../2026-11-24-a-deleted-row-gives-up-its-path/spec.md) for its state, and the live tree read-only. Probes run against the worktree tree: `git merge-base --is-ancestor` on the three dependency branches; `grep` and reads of `writes.py`, `serialized.py`, `topology.py`, `staging.py`, `versions.py`, `models/rows.py`, `models/version.py`, `models/entry.py` and `tests/lint/allowlist.py` at the lines cited below. The box was 20 minutes; all thirteen steps were reached, with steps 3 and 5 read at the depth of the landing cut proposed below. Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning.

## Decisions, one line each

1. Populate the recorded hash on every returned file observation: holds; zero added statements, since `_fetch_committed` selects `content_hash` (READ, `src/vfs/storage/backends/database/writes.py:447`) and `final_rows` gains one column in a statement it already runs (READ, `serialized.py:289`); its reason is stated.
2. A transfer reports the stamp it carried: the reporting half holds today, since a copy carries `content_hash` among `_COPIED_COLUMNS` (READ, `topology.py:94-110`); the SQLite raw-octet half changes how a body is copied and belongs with the write-side checks (INFERRED).
3. Verify each edit target before replacement: sound in reason; today an edit over a damaged body succeeds and hashes the damaged text into the new version (READ, `writes.py:1419-1455`, no check of the pre-image).
4. Keep matching off the event loop: sound; rests on decision 3.
5. An append checks what it extends: sound in reason, but its "authorized create at a free name ... with no check of a former occupant" rests on the deletes spec, which is unbuilt in this tree: an append still brings a deleted file back (READ, `writes.py:345-347`).
6. Prove an apparent no-op: sound; the shortcut it closes is `_same_material` (READ, `staging.py:569-582`) and the mint's identical-hash skip (READ, `versions.py:147`).
7. Capture the displaced identity before changing material: sound; depends on the same deletes-spec shape as decision 5 for a former occupant.
8. Archive the recorded hash and warn once per damaged pre-image replaced: sound; rests on decision 9's nullable column.
9. A nullable history hash: needed; the column is `nullable=False` (READ, `src/vfs/models/rows.py:536`) and `Version.content_hash` is `str` (READ, `src/vfs/models/version.py:114`); `SCHEMA_FORMAT_VERSION` is 28 (READ, `rows.py:137`).

## Acceptance criteria, countable as written

Each test bullet names a file and node id and counts statements, hashes, hops, rows or warnings; none names a clock (READ, spec "Tests").
`test_each_returned_file_carries_the_recorded_hash` is countable and fully in decision 1.
`test_transfer_preserves_a_fault` mixes decision 1's reporting with decision 2's raw-octet copy; the reporting half needs a node of its own for a first landing (INFERRED).
The remaining six bullets are countable and all belong to decisions 3 to 9.

## The diagram and the scope

Diagram: none, and the agents spec template asks for none for a change inside one backend module family; not a finding (READ, sibling specs carry none).
Scope: not one landing. Decision 1 and the reporting half of decision 2 add no statement and no schema change and stand alone; decisions 3 to 9 add a proof select, a whole-call redrive, a schema format bump and a history mint change, and decisions 5 and 7 rest on an unbuilt spec (INFERRED from the reads above).
Dependencies: the write preconditions, landed; the vid specs, landed (`origin/write-requires-a-vid` and `origin/edit-requires-a-vid` are each one merge commit ahead of `HEAD`, their code is in the tree, `required_refusal` at `topology.py:186` and the vid check at `writes.py:1433`, EXECUTED and READ); the checked read, landing 1 built on the stacked branch and not yet on `dev` (READ, its "As built"); the deletes spec, reviewed and unbuilt (READ, its header; EXECUTED, its branch is merged as a document only).

## Scale and the production posture

Decision 1: one 64-character column per returned file, already in the snapshot for writes and in the final re-read for transfers; per write zero added statements; per 10,000-file batch zero added statements; bounded by the existing `membership_budget` of `rows_by_path` (READ, `serialized.py:285-290`).
Decision 6: one proof select per page of candidate no-ops, chunked by `byte_chunked` and `membership_budget`; the cost of a million apparent matches a night is named honestly (READ, spec "Cost").
Decision 7: a whole-call redrive on a lost create; bounded by the existing retry budget (INFERRED).
No designed cap, no table lock, no per-row statement (READ).

## Constitution and AGENTS.md checks

Primitives: Entry and Revision (the history row); no sixth thing (INFERRED).
No numpy, no fallback, count never clock in every test bullet (READ).
Line budget: `writes.py` sits at its exact baseline of 1,455 (READ, `tests/lint/allowlist.py:31`), so a landing that grows it must move code out or raise the entry; the spec's scope already says so for the edit staging.

## Premortem

Built as one landing, it waits on the deletes landing for decisions 5 and 7 and the reporting fix every caller can use now does not ship: M1.
A builder follows the cited line numbers and edits the wrong seams; half of them have moved since `27f3d24d`: M2.
A caller reads a transfer's returned hash as proof the body is sound: decision 2 already says the hash is recorded, not verified; the docstrings must carry it (checked and found clean, in the spec's "What the docs must say").

## Findings, most severe first

M1. [Scope](../spec.md#scope) is two landings, and the second rests on the unbuilt deletes spec. Built whole, the landing waits on that spec and carries a schema bump, a proof select and a redrive in one change. Closed by a "Landings" section: landing 1 is decision 1 and decision 2's reporting half, with `test_each_returned_file_carries_the_recorded_hash` and a transfer-reporting node; landing 2 is the rest, built after the deletes landing.
M2. [What the code does today](../spec.md#what-the-code-does-today) and [Builds on](../spec.md#builds-on) cite `27f3d24d`: the vid branches it says to build after have landed, the checked read it calls unbuilt is built on the stacked branch, and the line numbers for `_fetch_committed`, `_finish`, `final_rows`, `observe_final`, `_same_material`, the edit and append seams and the trash callers have moved. Closed by bringing each fact to `a4111181` with the lines given above.
L1. Decision 1 should say where the mask rule lives. Fix text: "One helper in `serialized.py` builds a written row's observation, adding `content_hash` to the mask of a content-bearing kind whatever its value, so `writes.py`, `topology.py` and nothing else call it."

## Checked and found clean

The claim that creation reported a null hash today holds: neither arm of `_finish` passes `content_hash` (READ, `writes.py:496-512`), and `observe_final` passes none (READ, `serialized.py:293-311`).
`Observation`'s mask defaults to the non-null supplied fields, so a null hash needs the explicit mask the spec names (READ, `src/vfs/models/entry.py:489-511`).
The trash callers build `PendingRow` and call `observe_final` (READ, `trash.py:337-359`); keeping their envelope needs only a defaulted field and a flag.
Repeated write targets already observe the final staged material, so decision 1's "describe the final material of their path" needs no new code (READ, `writes.py:490-505`).
The history column is not nullable and the model requires a string, as decision 9 says (READ, `rows.py:536`, `version.py:114`).

## Disposition

M1: fixed: the spec now carries "Landings"; landing 1 is decision 1 and the reporting half of decision 2, landing 2 holds decisions 2's raw-octet copy and 3 to 9 and is built after the deletes landing. READ, confirmed.
M2: fixed: "Builds on" and "What the code does today" are brought to `a4111181` with the current lines. READ, confirmed.
L1: fixed: decision 1 names the helper and its one rule. READ, confirmed.

## Verdict

Not yet: M1 (the unit is two landings, the second resting on the unbuilt deletes spec) and M2 (the dependency states and the cited lines are stale).
2026-12-04, re-read on the amended draft on branch `every-written-row-reports-its-hash-and-no-verb-launders-a-damaged-body`: Fit to build, for landing 1.
