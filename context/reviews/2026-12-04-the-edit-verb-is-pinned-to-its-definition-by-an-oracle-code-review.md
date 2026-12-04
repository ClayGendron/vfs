# Code review of The edit verb is pinned to its definition by an oracle

The reviewer is a fresh sub-agent of the author's session; not the author: it wrote no line of the change, its spec, its spec review or its commit messages, and it was given the range and the spec, not the author's summary. The spec is [the edit-oracle spec](../../agents/2026-12-04-the-edit-verb-is-pinned-to-its-definition-by-an-oracle/spec.md), with [its spec review](../../agents/2026-12-04-the-edit-verb-is-pinned-to-its-definition-by-an-oracle/reviews/2026-12-04-spec-review.md) beside it; the same hand wrote the spec review and the build, so its "Fit to build" was treated as a claim to test. The range is `6e5e2775..9886cd32`, 3 commits (two of the change and the merge that brings the stacked branch's hang-guard fix), on branch `the-edit-verb-is-pinned-to-its-definition-by-an-oracle` in a worktree, and the tree was clean at `9886cd32`. `scripts/ci.sh` and the full suite were not run, by the brief. Re-ran: the 44 new cases a leg on the memory, SQLite-file and Postgres 19 legs, 132 passed (EXECUTED); `tests/lint`, passed (EXECUTED); `ruff check`, `ruff format --check` and `ty check` over the two touched test files, all at zero (EXECUTED). Method: one reviewer, lenses in order, then the Security lens; five mutations of `src/` and four of the oracle, each applied to a copy backed up under the session scratchpad, restored with `cp` and checked with `cmp`, with `git status` clean after each; a scratch probe of `edit`, `read`, `stat` and the trash view's `tree` on deleted paths at eleven caller and history shapes, on the memory leg and on Postgres 19. Box: 35 minutes; every lens finished. EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Scope

`d980f42a` spec: the edit oracle spec is reviewed, probed on both engines and amended

`c04a5f0c` tests: edit is pinned to a read, the shared edits and a guarded write by an oracle

`9886cd32` Merge branch 'the-derived-verbs-are-pinned-to-their-definitions-by-oracles' into the-edit-verb-is-pinned-to-its-definition-by-an-oracle

The diff touches `tests/support/derived_contract.py` (+298 −5), `tests/support/oracles/derived.py` (+77 −4), the spec (+13 −14) and its spec review (+74, new) under `agents/`. Nothing under `src/` changed: `git diff --stat 6e5e2775..9886cd32 -- src/` is empty (EXECUTED). No drift.

## Acceptance criteria against evidence

"`edit` of a file returns what a `read` …, the same edits applied … and a `write` that requires the vid the read returned would return … for a caller who holds … `read_write`": met for the 14 cases drawn, EXECUTED, `test_edit_equals_read_then_a_guarded_write[system-*]` and `[writer-*]` on three legs; four native mutations of this review's own go red there; the agreement cannot reach a defect in the edit semantics both sides share (M1).

"The composition, given a rival write of another body between its read and its write, is refused `conflict` and leaves the rival's body": met, EXECUTED, `test_the_oracle_refuses_a_rival_write_between_its_read_and_its_write`, red on three legs when the oracle's write drops `if_vids` (SQLite leg, EXECUTED).

"The three places where the composition answers other than the native `edit` are pinned as differences by named tests": met, EXECUTED, `test_below_read_write_the_native_edit_refuses_before_it_reads_the_text[*]` (8 cases), `test_below_read_write_the_native_edit_judges_a_deleted_file_the_trash_view_names[reader, lister]`, `test_the_oracle_answers_unchanged_to_a_rival_that_wrote_the_body_it_carries`; the second is narrower than its name (L1).

Decision 1, the oracle's steps in order: met, READ `tests/support/oracles/derived.py:128-164`; each step red under its own mutation of the oracle, EXECUTED on the SQLite leg: vid step dropped (6 red), bytes step dropped (3 red, the rendered row among them), media-type step dropped (2 red), no `if_vids` (1 red).

Decision 2, what is compared: met, READ `derived_contract.py:272-308`; refusal `data` compared for `wrong_kind` and `invalid`, `conflict` by version and own-file vid, paths read below each side.

Decision 3, the cases at two callers and the three rungs below: met, READ `derived_contract.py:174-197`, EXECUTED passing; the expected-answer column is the status or kind alone (M1).

Decision 4, vid and text rows only at `read_write` holders: met, READ `EDIT_ROWS`.

Decision 5, the rival of another body: met, as the second criterion.

Decision 6, the three differences: met as counted facts, EXECUTED; the deleted-file judgement holds on every caller shape probed (Security), with a scope narrower than stated (L1).

Decision 7, no code under `src/`: met, EXECUTED.

Tests line, "two mutations of the native `edit` under `src/`": not reproduced; this review's own five are in the Tests lens.

## Findings, most severe first

M1 (Tests, gap; one survived mutant) The parity rows cannot see a defect in the shared edit semantics, and the expected-answer column that is meant to catch "two that went wrong alike" does not reach one, `tests/support/oracles/derived.py:158` and `tests/support/derived_contract.py:174-190`, `:431-442`. Defect: the oracle calls the same `vfs.storage.editing.edited_entry` the native `_stage_edits` calls (READ, `src/vfs/storage/backends/database/writes.py:1452`), and through it `apply_edits`, `replace` and `Entry` validation, so both sides move together under any change there; the case's answer is a status or an error kind only, never the body, and no case asks for an `old` that matches more than once without `replace_all`. Failure, EXECUTED: `edited_entry` mutated to pass every edit with `replace_all=True` leaves all 132 new cases green on the memory, SQLite-file and Postgres 19 legs, and the 31 memory-leg conformance cases whose name holds `edit`; across `tests/` without Postgres only `tests/storage/database/test_writes.py::test_an_edit_call_matches_in_one_hop_with_a_budget_per_match` goes red, incidentally. Closes with: an ambiguous case (`EditOperation("o", "0")` on `hello world`, answered `invalid`) in `EDIT_CASES`; the expected body of each `updated` case asserted on both sides (`hi there`, `hell0 w0rld`, `hi world`); and the module docstring of `derived.py` saying that the shared edit semantics are the oracle's premise, pinned by `tests/storage/test_replace.py` and the native pins, not by the parity rows.

L1 (Contract, breach of scope) The second difference holds only for a deleted file whose directory is live, `tests/support/derived_contract.py:501-520` and the spec's decision 6. EXECUTED, memory leg and Postgres 19: a caller holding `list` on `/n`, after `/n/sub/gone.txt` and then `/n/sub` are deleted, gets `not_found` from `edit` on `/n/sub/gone.txt` while the trash view's `tree` names it; so does a caller holding `read` on a directory deleted whole. Neither discloses anything, but the test and decision 6 read as true of every deleted file. Fix text for decision 6 and the test docstring: "a deleted file whose directory is live: when the directory is deleted too, both answer `not_found`".

L2 (Contract, wording) The third difference's docstring says the write judging the vid first "would turn this into `conflict` as the native `edit` answers", `tests/support/derived_contract.py:528`; the native `edit` has no window for a rival, and the native answer it means is the `a-stale-vid-and-a-miss` row's. Fix text: "Guards: the write judging the vid before the body, which would answer `conflict`, as the native `edit` answers a stale vid". READ, confirmed.

L3 (Contract, gap in scope) The anonymous caller is in no row and no named difference: under posture `read` on `/n`, `edit` of a deleted `/n/gone.txt` answers `unauthenticated` and the oracle's `read` answers `not_found` (EXECUTED, both engines); the outcome's "a caller who holds `read_write`" excludes anonymous by implication only. Fix text for the spec's Not checked: "the anonymous caller, whom `edit` answers `unauthenticated` before any row is judged, where the oracle's `read` answers it as any caller below the rung".

## Lenses

### Contract

Read the spec, its spec review, both commit messages, the module docstring and `edit` docstring of `derived.py`, the docstrings and rows of `derived_contract.py`, and at the tip `DatabaseStorage.edit` (`backend.py:800-819`), `edit_rows` (`writes.py:281-320`), `_stage_edits` (`writes.py:1428-1463`), `_binary_target` (`writes.py:1217`), `required_refusal` (`staging.py:540-548`), `edited_entry` (`editing.py:30`) and `_Gate.targets` (`rights.py:734-765`). What the oracle shares with the code it pins: `edited_entry` and everything beneath it (M1); `stale_vid`, the one constructor the native also calls through `required_refusal` (READ), pinned by `tests/support/vid_contract.py` and compared here by version and own-file vid, so a wrong constructor moves both sides but the `data` assertions still read it (INFERRED); the bytes refusal's words, copied as a literal (`BINARY_DETAIL`) rather than imported, so a change to `_binary_target`'s words goes red (INFERRED, the `data` and kind are compared; the message is not); and the whole `write` path, which is the composition's own leg and not shared with `_stage_edits`'s `stage_update` call. The commit message's claims (three legs, two callers, three differences) match the code. Ledger: decisions 1 to 7 checked, clean apart from M1, L1 to L3. Not reached: Postgres 15 to 18.

### Scale

Tests only; no statement, loop or structure under `src/`. Each case builds one world of two directories and two files; nothing grows with input. Nothing asserts elapsed time. Ledger: clean; no finding.

### Tests

Native mutations, each against the 132 new cases on three legs, EXECUTED: the miss check skipped in `_stage_edits` (9 red: `system-a-missing-path`, `system-a-deleted-file`, `writer-a-deleted-file` on each leg; `writer-a-missing-path` stays green because the gate refuses a missing path at a named caller before `edit_rows`, READ `backend.py:803`); the old `content_hash` staged (24 red, every `updated` row at both callers on each leg); the bytes refusal removed (9 red, the rendered row and both `a-bytes-file` rows on each leg); the required-vid check skipped (12 red, both vid rows at both callers on each leg); `replace_all` forced inside `edited_entry` (0 red; M1). Oracle mutations, SQLite leg, EXECUTED: each of the four steps the spec names goes red (Acceptance criteria). Each parity row asserts the case's own answer on both sides beside the parity, so two sides wrong alike in status or kind fail (READ `derived_contract.py:440`); two sides wrong alike in body do not (M1). The comparison: the twins are built one after the other in one storage and share no row; vids are compared each against a `stat` of its own path, so the entry-minted vid cannot part them; the native call runs before the oracle's and touches only `/n`; `deleted_at` is never compared (READ, INFERRED). No test is skipped by hand; the rendered-bytes row asserts `SupportsRebuild` rather than skipping. Ledger: every test row of the spec exists and goes red under at least one mutation; gap M1.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

The oracle sits beside `tree` in the derived-verbs oracle module and the rows in the same mixin, as the spec says; `tests/support/derived_contract.py` grows from 247 to 540 lines and `tests/support/oracles/derived.py` from 173 to 246, neither under an allowlist entry (EXECUTED: the diff touches nothing in `tests/lint/`). `ReadWrite` restates the two protocols the oracle needs, the shape the seam's own capability protocols take. Ledger: placement clean; no finding.

### Adversarial

Attacks, EXECUTED: the five native mutations of the Tests lens; the deleted-path probe of the Security lens on two engines. Attack on the parity frame: a defect common to both sides passes parity by construction, so the only defence is the answer column, which M1 shows is thin. Attack on the refusal normaliser `_below`: a refusal path outside its own side is returned whole, so a native refusal that named the oracle's twin would differ and fail (READ `derived_contract.py:272-276`). Ledger: M1 found; nothing else.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundary: access control on the write path, a named or anonymous caller (lower trust) asking `edit` of a deleted path, the control the gate's target judgment (`rights.py:745-746`), the sink the refusal kind that tells `permission_denied` from `not_found`. Blocks read: Access control; Feature abuse and data leakage. Records: the change adds tests only and no production path, `rejected` as a new exposure. The spec's judgement that the native `permission_denied` on a deleted file discloses nothing was tested on eleven shapes, memory leg and Postgres 19 alike (EXECUTED): a file-level `read` grant on a deleted file, posture `read` on its directory at a named caller and at anonymous, `list` on `/n` with the file and then its directory deleted, `read` on a directory deleted whole, `list` on a directory moved after the file's deletion, a file deleted and rewritten under a file-level grant, `list` revoked after the deletion, and a grant on a deleted file asked of its hidden live directory and of a never-written sibling. Wherever `edit` answered `permission_denied`, either the trash view's `tree` named the path to the same caller or `read` of the path succeeded (the rewritten file; the hidden directory, which `read` answers `wrong_kind` and the trash view names); anonymous is answered `unauthenticated` throughout; the moved and revoked shapes answer `not_found` on every verb. No caller was found who gets `permission_denied` on a deleted path that no listing shows: `rejected`, with the scope of the shapes listed; no High about `src/`.

## Standards checks

Tests first: not reproduced; the native `edit` predates the change, so its red is the mutation table of the Tests lens.

The constitution: not read for this review; the diff composes `read` and `write` only in tests and changes no primitive.

The production posture: no statement under `src/`; the rows run on both engines; no scale cap; no numpy.

The patterns standard: the contract-mixin pattern of `VidContract` and the oracle-module pattern of `tree` are followed.

Tooling: `ruff check`, `ruff format --check`, `ty` at zero over the touched files (EXECUTED); no `assert` in `src/`; imports at the top; no comment added over two lines; no spec, ADR or story number in code or docstrings (EXECUTED, grep of the added lines); no test asserts elapsed time or skips by hand.

## Disposition

M1: fixed in `04db0a0b`: the case `an-old-that-matches-twice` (`EditOperation("o", "0")` on `hello world`, answered `invalid`, body unchanged) joins `EDIT_CASES` beside `replace-all` over two matches; every case that edits a file carries its body as a literal (`hi there`, `hello world`, `hell0 w0rld`, `hi world`) asserted on both sides; the module docstring of `derived.py` names the shared edit semantics as the oracle's starting assumption, pinned by those bodies and that case; `edited_entry` forced to `replace_all=True` turns the six `an-old-that-matches-twice` rows red, two a leg on the memory, SQLite-file and Postgres 19 legs (EXECUTED), and restored they pass. Reviewer's confirmation on `8bb01f69`, EXECUTED: the `replace_all` mutant of `edited_entry` turns exactly those 6 cases red (2 a leg, memory, SQLite-file, Postgres 19); a second mutant that drops the last character of every edited body turns 33 cases red, 11 a leg: the eight `updated` rows at both callers, where status and parity stay alike and the written-out body assertion is what fires, the two `the-body-restored` rows, by status, and the equal-body rival test; each file restored with `cp` and checked with `cmp`.

L1: fixed in `04db0a0b`: decision 6 and the test's docstring scope the difference to a deleted file whose directory is live, and say both answer `not_found` when the directory is deleted too. READ, confirmed, matching the probe of this review.

L2: fixed in `04db0a0b`: the docstring reads "Guards: the write judging the vid before the body, which would answer `conflict`, as the native `edit` answers a stale vid".

L3: fixed in `04db0a0b`: the spec's Not checked names the anonymous caller, whom `edit` answers `unauthenticated` before any row is judged, where the oracle's `read` answers it as any caller below the rung. READ, confirmed.

## Verdict

Does not land yet: M1, the shared edit semantics unreachable by the parity rows with an answer column too thin to catch two sides wrong alike, which closes with an ambiguous-match case, the expected body asserted on each `updated` case, and the oracle's docstring naming its shared premise.

2026-12-04, re-read on 8bb01f69: Lands: M1 is closed, since the double-match case and the written-out bodies turn red under two mutants of the shared edit semantics that parity alone let through, on the memory, SQLite-file and Postgres 19 legs; L1 to L3 read as their fix text, and nothing under `src/` changed.
