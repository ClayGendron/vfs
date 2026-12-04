# Spec review: The edit verb is pinned to its definition by an oracle

Reviewed: [the spec](../spec.md), at `17503cf5` on the branch `the-derived-verbs-are-pinned-to-their-definitions-by-oracles`, whose `src/` is `dev` at `bd9bc4d1` (EXECUTED: `git rev-list --left-right --count HEAD...origin/dev` gives `6 0`). Read with it: [the review template](../../templates/review.md), [the spec template](../../templates/spec.md), `AGENTS.md`, [the derived-verbs spec](../../2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/spec.md), `tests/support/oracles/derived.py`, `tests/support/derived_contract.py`, `tests/support/vid_contract.py:330-400`, `tests/support/storage_contract.py:815-850` and `:3380-3450`, `src/vfs/storage/editing.py`, `src/vfs/storage/backends/database/writes.py:281-320` and `:1430-1463`, `src/vfs/storage/backends/database/backend.py:787-819`, `src/vfs/storage/backends/database/rights.py:734-765`, `src/vfs/results/envelope.py:295-320`. Not read: any summary of the spec, any account of how it was written, any expected verdict. The box was 45 minutes; it touches a verb's contract.

Probes run, each on the memory leg (SQLite in memory) and on Postgres 19 at `localhost:54320`, through a scratch script that builds two files of identical history under `/n` and `/o`, answers one with the native `edit` and the other with the oracle as decision 1 states it, and compares decision 2's fields: (a) every case of decision 3 at the system actor, at a `read_write` holder, at a `read` holder, at a `list` holder and at a caller holding nothing, 70 rows an engine; (b) decision 5's rival of another body and decision 6's rival of the same body; (c) a `write` of an equal body under a stale vid and under `ABSENT`; (d) `read`, `stat`, `edit`, `delete`, `write`, `ls` and the trash view's `ls` and `tree` at a `read` and a `list` holder, on a deleted file and on a path never written. Not reached: Postgres 15 to 18; the SQLite-file leg was not probed apart from the build's own rows.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1 (the oracle's steps): holds on both engines, at every caller who holds `read_write` (EXECUTED, probe a: 28 of 28 rows agree on each engine); the bytes step's refusal is not decided word for word (L2), and the directory row is answered by the oracle's `read`, which refuses a directory `wrong_kind` itself, never by `edited_entry` (L3).
2. Decision 2 (what is compared): does not hold as written at a caller holding nothing, where both sides refuse `not_found` at the first hidden ancestor (`/n`, `/o`) and name the file under `data["vfs.target"]` (EXECUTED, probe a), so "its path the side's own file" is false (L1); it compares no refusal `data` but `conflict`'s, so a mutation that drops the bytes step keeps the kind and goes unseen (M2).
3. Decision 3 (the cases): every row answers as the decision says, on both engines (EXECUTED, probe a), including `unchanged` at version 1 for two edits that restore the body and `conflict` naming the row's version and vid for a stale vid with an edit that would miss.
4. Decision 4 (vid and text rows only at `read_write` holders): holds; at a `read` holder the vid rows differ (`permission_denied` against `conflict`), which decision 6 does not list (M1).
5. Decision 5 (a rival of another body): holds on both engines: the oracle's `write` answers `conflict` with `data` naming the rival's version 2 and vid, and a read afterwards returns the rival's body (EXECUTED, probe b).
6. Decision 6 (two differences): the second holds on both engines, `unchanged` at the rival's version 2 (EXECUTED, probe b; probe c shows the cause: a `write` of an equal body under a stale vid answers `unchanged`). The first is narrower than the native's departure (M1).
7. Decision 7 (no `src/` change): holds; nothing probed needs one (INFERRED from probes a to d).

## Acceptance criteria, countable as written

1. `test_edit_equals_read_then_a_guarded_write` over decision 3's rows: countable, a parametrized node per row on three legs.
2. `test_the_oracle_refuses_a_rival_write_between_its_read_and_its_write`: countable.
3. The two tests of decision 6: countable, but the first lists four rows of a departure that has ten (M1).
4. "Each is seen red by a mutation of the oracle": countable for the vid step and the `if_vids` step; not as written for the bytes step, which no row tells apart while a bytes file has no rendering (M2).

## The tests and the scope

- Scope: one pull request, tests only: one function in `tests/support/oracles/derived.py` and rows in `tests/support/derived_contract.py`.
- Depends on: the derived-verbs spec's `tree` landing, on the open branch `the-derived-verbs-are-pinned-to-their-definitions-by-oracles` and not on `dev`; the vid series, built on `dev` (READ: `src/vfs/storage/protocol.py:203`, `:216`; `src/vfs/vid.py:33`; `src/vfs/results/envelope.py:308`, each where the spec cites it). The build stacks on the open branch.

## Scale and the production posture

- Nothing grows with input: a test-only oracle over one path, two reads and one write a call; no statement, loop or structure is added to `src/`.

## Constitution and AGENTS.md checks

- Primitives: Entry and Revision (the vid and version a write requires and moves), composed through the seam; no sixth thing.
- Posture: no numpy, no designed cap, no clock, no pure-Python fallback; the oracle is a reference that ships in no wheel.

## Premortem

1. The parity rows compare refusal paths verbatim and go red at the caller holding nothing, where the path is the hidden ancestor: L1.
2. The named difference lists four rows, so the native moving its rung judgment after the trash or the vid on six other rows goes unseen: M1.
3. The bytes step is dropped in a refactor and no row goes red, since the read of an unrendered bytes file has no content and `edited_entry` answers the same kind: M2.

## Findings, most severe first

1. **M1. The first difference is ten rows, not four** ([Decisions](../spec.md#decisions), decision 6): below `read_write` the native `edit` judges every target with a stored row the caller may name, live or in the trash, at the verb's rung before the miss, the vid, the bytes, the text and the kind (READ: `backend.py:803` calls `gate.targets(session, targets, "modify")`, and `rights.py:745-746` judges a tombstone the caller holds `list` or `read` on); probe a shows ten rows where the two sides answer differently, the same on both engines: at a `read` holder, an edit that misses, a NUL result, `old` equal to `new`, a bytes file, a directory, a deleted file, a stale vid and `ABSENT`; at a `list` holder, a directory and a deleted file. The deleted file is a departure the spec does not name: the native answers `permission_denied` where `read` answers `not_found` (EXECUTED, probe d). It discloses nothing: the trash view's `ls` and `tree` name the deleted file to the same `read` and `list` holders (EXECUTED, probe d), so it needs no fix under `src/`. Closes with: decision 6's first difference restated over the ten rows, a named test that counts them, and a named test that pins the deleted file beside the trash view that names it.
2. **M2. The bytes step has no teeth** ([Tests](../spec.md#tests)): a `read` of a bytes file awaiting its rendering returns no content (READ: `tests/support/storage_contract.py:3372`), so an oracle without the bytes step answers `wrong_kind` through `edited_entry` and the kind compared is the same (EXECUTED, probe a: the bytes row's refusal carries `data` `{"kind": ...}` only when `edited_entry` builds it). Closes with: refusal `data` compared for `wrong_kind` and `invalid`, and a row on a bytes file whose rendering a rebuild has made, where the oracle without the bytes step would write the rendering back as text.
3. **L1. A refusal's path at a caller holding nothing** ([Decisions](../spec.md#decisions), decision 2). Fix text: "each refusal's `kind`, and its `path` and any `data["vfs.target"]` read below its own side's directory, so that the first hidden ancestor of a caller holding nothing compares as itself".
4. **L2. The oracle's bytes refusal** ([Decisions](../spec.md#decisions), decision 1). Fix text: "a row with `source == "bytes"` is answered `wrong_kind` with the detail `binary body; replace the bytes through write` and no `data`, the native refusal word for word".
5. **L3. The directory row** ([Decisions](../spec.md#decisions), decision 3). Fix text: "a directory is refused `wrong_kind` by the oracle's `read`, with `data` `{"kind": "directory"}`, the same `data` the native `edited_entry` gives it".

## Checked and found clean

- Every line the spec cites under Builds on reads as cited at `17503cf5` (READ).
- The native keeps `owner_id` on an edit (`writes.py:1461`), and a replacing `write` leaves `owner_id` alone (READ: `_CLOBBER_COLUMNS`, `writes.py:112`, holds no `owner_id`), so the two sides cannot part on the owner; no seam verb returns it in any case (EXECUTED: `Observation` has no `owner_id`).
- The populated masks, sizes, versions and statuses of every result row agree, and `content`, `content_hash`, `mime_type`, `source` and `version` read afterwards agree, on every row probe a compared (EXECUTED).
- A `write` under `ABSENT` over a live file answers `exists`, not `conflict` (EXECUTED, probe c); the oracle's vid step refuses `ABSENT` itself before any write, so the oracle never meets it (INFERRED). A mutation that passes the read's vid through as `ABSENT` would go red on that kind.
- The rival tests run on Postgres without a held transaction: each seam verb commits its own (EXECUTED, probe b).

## Disposition

1. M1: fixed: decision 6's first difference now names the eight rows of a live target and the rung judgment's place in the code; the deleted file is a third named difference with its own test beside the trash view that names it; no `src/` spec is written, since nothing is disclosed. READ, confirmed.
2. M2: fixed: decision 2 compares refusal `data` for `wrong_kind` and `invalid`, and decision 3 adds a bytes file a rebuild has rendered. READ, confirmed.
3. L1: fixed: decision 2 carries the fix text. READ, confirmed.
4. L2: fixed: decision 1 carries the fix text. READ, confirmed.
5. L3: fixed: decision 1 carries the fix text. READ, confirmed.

## Verdict

Not yet: M1, M2. On `17503cf5`.

2026-12-04, re-read on the amended draft over `17503cf5`: Fit to build. The amendments were made in the same pass as this review, so this re-read is not independent of them; the code review of the build is the next reader that did not write them.
