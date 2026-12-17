# Spec review: a caller has a home at `/home`, and is shown its own part of everyone else's, the second round

Reviewed: [part 18](../part-18-a-caller-has-a-home-and-is-shown-its-own-part-of-everyone-elses.md), at commit `be6af1d4`, on 2026-12-17, the text that answers [the first review](part-18-plan-review.md). The review was made by a reader that wrote neither the part nor its answers. The answers in the part and the Disposition of the first review were checked against the part and against the lane's tree, where parts 2 to 12 and 17 are built, and were not taken as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at the lines that name part 18 (32, 88, 135, 136, 163, 214, 232, 249, 304, 312); in the lane's tree: `src/vfs/storage/backends/database/rights.py` at `resolve_authority`, `_sealed_resolution`, `grant_refusal` and `grant_refusal_for_posture`; `src/vfs/authority.py` at `owner_subject`; `src/vfs/storage/backends/database/backend.py` at `write`, `mkdir`, `move`, `copy`, `restore`, `set_posture`, `keep_session_folders`, `make_session_folder`, `_make_folder`, `_seal_tmp`, `_execute_file_write` and `_mutate`; `src/vfs/storage/backends/database/replays.py` at `kept`; `src/vfs/storage/backends/database/session_folders.py` at `folder_state`; `src/vfs/storage/backends/database/trash.py` at `posture_below_open`, the destroy plan (`:650-665`), the slice (`:700-712`) and `_any_below_open`; `src/vfs/storage/backends/database/retention.py` at the orphan and history slices; `src/vfs/storage/backends/database/trash_history.py` at `remove_expired`; `src/vfs/storage/backends/database/descent.py` at `outside_tmp`; `src/vfs/storage/protocol.py` at `SupportsSessionFolders`; `src/vfs/base.py` at the construction of the folder keeper (`:645-660`) and `_route_grant`; `src/vfs/shell/host.py` at `ENVIRONMENT`, `HOST_SET`, `START_STATE`, `run_line`'s env overlay (`:340-360`), `run_session_cli`, `_line_run` (`:570-590`) and `_with_tmpdir`; `tests/shell/test_session_lines.py:226-245`; `tests/base/test_exec_scripts.py:1000-1016`; `tests/shell/test_host.py:44-55`, `:119`, `:142` and the shell corpus's cases that read `HOME` or `~`. Not read: any summary of the part or of its answers, any account of how either was written, any expected verdict; none was offered. The procedure is [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md), in the shape of the reviews beside this file; the skill's step 7 asks for a Mermaid diagram and the parts under `agents/` carry none, so it is not applied. Probe B, a scratch script outside the lane, run through the lane's wrapper (`vfs.__file__` under the lane): as `ann` on a fresh file system, `glob('/*')` answered no row, `tree('/')` and `ls('/')` answered `/bin`, `/dev`, `/mcp` and `/trash`; as the system, `mkdir /home` and `set_posture('/home', 'read_write')` succeeded and `grants('/home')` then listed a stored everyone row at `/home` at `read_write` beside the one at `/`. The time box was 45 minutes and was kept; not reached: any Postgres run, any prototype of the compiled row, the make or `HOME`, the docs app, and the constitution.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds. READ `authority.py:402-413`; the session-owner contrast (`owner_id_of`) is stated and true.
2. Decision 2: holds, and answers the first round's M1. READ `rights.py:463-502`: the rows can be added between `_grant_rows` and `Resolution.compile`, before `sealed_at(TMP_ROOT)` and before `cache.put`, and the key is the subjects; where `keep_homes` lives and how a root that is not a database storage is treated is unsaid: L2.
3. Decision 3: the layer, the check, the make and the verbs are now decided, and answer the first round's H4; two gaps stand: the try that finds `/home` unsealed "writes nothing and ends", which in the shape of `_make_folder` commits a success that a keyed write keeps (M1); and a call whose destination is the home itself, "at or beneath", collides with the make it triggered (M2).
4. Decision 4: the seal by the built protocol in transactions of its own answers the first round's H1 (READ `backend.py:2096-2103`, and the posture row is the test, as `folder_state` tests `/tmp`'s, `session_folders.py:88-90`); the bound beside `outside_tmp` answers H2 (READ `trash.py:660`, `:709`); the claim that a named caller's `destroy` of a trash path beneath a home is refused holds (READ `trash.py:1585-1600`); the claim that the orphan and history slices read no path holds (READ `retention.py:143`, `:242`, `trash_history.py:141-165`: they reclaim orphaned bodies and the delete log). The exemption leaves a posture a host sets beneath `/home` refusing every named pass: L1. The claim that a posture row of any level stops the seal holds: EXECUTED, probe B, a `read_write` posture is a stored row.
5. Decision 5: holds; the probe's answers were run again by the first round.
6. Decision 6: the refusal in `_route_grant` is buildable where the tree has it: READ `base.py:4471-4510`, the router holds the authority and already refuses beneath `/tmp`; answers M2 of the first round.
7. Decision 7: holds for `ls` and `tree`; `glob` answers no view row today (EXECUTED, probe B), so the bare `/home` in `glob` is new behaviour whose patterns are unsaid: L3.
8. Decision 8: the Python-only mechanism answers H3 of the first round and is buildable: READ `host.py:582` is the one place a line's env is assembled, and `run_session_cli` (`host.py:453-494`) builds the kept state; two tests outside the Scope pin `HOME=/` for a named caller and that `unset HOME` is kept across a session's lines, and the overlay that `run_line` documents for a handed env is reversed for `HOME`, none named: M3.
9. Decision 9: holds; `HOME` with `False` needs the host to know the root keeps homes: L2.
10. Decision 10: holds.
11. Decision 11: one landing; holds once M3's files are in the Scope.

## Acceptance criteria, countable as written

1. `tests/test_paths.py`, `home_of`: countable.
2. The grants conformance row, first write: countable; `tests/support/grants_contract.py` and `tests/support/statements.py` exist.
3. The same row, races and a host's posture: countable; two first writes by one caller assert one home and not that both writes succeed (L4).
4. The same row, the verbs and the 10,000-entry write: countable; no case of a destination that is the home itself (M2) and no keyed first write (M1).
5. `tests/storage/database/test_rights.py`: countable, the pair included.
6. `tests/base/test_homes.py`, retention: countable, the twin of `tests/base/test_session_folder.py`'s case included.
7. The shared drive: countable against the probe's output with part 2's four view rows.
8. The grant verbs and `set_posture`: countable.
9. Before a home is made: countable; `glob '/*'` is countable once L3 says which patterns answer the bare rows.
10. A share to a group: countable.
11. The three listing tests: countable and named.
12. `tests/shell/test_host.py`: countable; `tests/shell/test_session_lines.py` and `tests/base/test_exec_scripts.py` go red and are not named (M3).
13. `homes=False`: countable.
14. The gates: `scripts/ci.sh`, `scripts/docs.sh check` and the Postgres leg; no crate gate is needed, since nothing in `crates/` changes.

## The diagram and the scope

- Diagram: none; the parts under `agents/` carry none, and the step is not applied.
- Scope: one landing. Not whole as written: `tests/shell/test_session_lines.py` and `tests/base/test_exec_scripts.py` pin `HOME=/` for a named caller (M3). The shell corpus of `tests/shell/test_host.py` runs as the principal `agent` with `HOME=/home/agent` (READ `tests/shell/test_host.py:47-48`, `:119`, `:142`), and `home_of("agent")` is `/home/agent`, so the corpus's cases that read `HOME` or `~` answer as recorded by that coincidence alone; a note, no finding.
- Depends on: part 2, built (EXECUTED, probe B: `ls /` answers its four view rows); the session work, built; part 17, built. No crate change, so the lane's borrowed extension suffices.

## Scale and the production posture

- The home rows in a compile: per compile that misses the cache; one tuple for each subject, no statement. Holds.
- The check for a home: per file write beneath a caller's home, about 1,050,000 a day at the centre; one indexed point read in the write's own transaction, bounded whatever the batch. Holds, and the part allows that it may fold into rows the write already reads.
- The make: once per caller, 1,000 over a deployment's life. Holds.
- The seal: once per root storage, a posture write in its own commit; by `labels.py` every create on the mount waits for that one commit and no read does. Holds the rule that a lock other callers need is held for the length of a commit.
- `set_posture` beneath `/home`: refused to all but the system, so the posture writer's lock stays a host's act a few times a day. Holds.
- The bound of a named caller's retention pass: per pass, one more term on a path each statement already reads. Holds.
- Reads: no statement added; bare rows cost none; no read waits on a writer. Holds.
- A 10,000-entry batch beneath an unmade home: one make, one seal at most once per root, then the batch as today. Holds.
- Both engines: nothing was run on Postgres; the part's "Not checked" names the race of two creations on Postgres, which L4 asks a test to hold.
- No designed cap: none.

## Constitution and AGENTS.md checks

- Primitives: Namespace and Entry, through a compiled grant row and stored directories. No sixth primitive. The constitution was not opened, so no article is claimed as checked.
- AGENTS.md: count never clock in every test named; "a lock other callers need is held for the length of a commit" holds for the seal; "a read never waits on a writer" holds; imports at the top hold for the move of `owner_segment`.
- Form: impersonal; one line a paragraph; no open question outside "Choices to confirm", each with a side taken.

## Premortem

The part was built as written and failed. The three most likely ways, each INFERRED from what was read and run.

1. A host's agent writes its first file with a `request_key`; the try finds `/home` unsealed, returns an empty success as `_make_folder` does, the keyed answer is kept and committed, and the call run again after the seal replays that empty answer: the file is never written and the caller is told it was. This is M1.
2. The build lands and `scripts/ci.sh` is red on `tests/shell/test_session_lines.py` and `tests/base/test_exec_scripts.py`, which the Scope never named, and the fix chosen at the gate is whichever edit makes them pass. This is M3.
3. A caller runs `mkdir ~` before writing anything, or restores its deleted home from `/trash`; the make fills the destination first and the verb answers `vfs.exists` for a directory the caller never saw. This is M2.

## Findings, most severe first

1. **M1. The try that finds `/home` unsealed is not said to answer no success, and in the shape it cites a keyed write keeps an empty answer** (decision 3, "the transaction writes nothing and ends, `/home` is sealed by decision 4, and the call runs again"). READ: `_make_folder` answers its unsealed try with `unchanged`, an empty success, which `_mutate` commits (`backend.py:2051-2094`, `:2297-2350`); that make is unkeyed. A write is run as `fenced(self._replays.kept(recorded(fn, filing, ...), keyed))` (`backend.py:2165-2175`), and `kept` writes the answer's pages for every success, in the same transaction as the key's claim (`replays.py:382-409`); `recorded` files a session's change. So a try that ends with a success writes the key's kept answer and the call run again replays it, and the write is lost while the caller is answered success. Consequence if built in the precedent's shape: a keyed first write on a fresh root is silently dropped. Evidence that closes it: decision 3 says the unsealed try answers no success, so its transaction rolls back with the key's claim and any filing (or that the posture read and the seal run before the write's transaction, at the cost of a statement the Cost then names); and a test in the grants conformance row: a first `write` with a `request_key` on a root whose `/home` is unsealed writes its file, and the same call with the same key then answers the same rows. Can be answered by the text alone.
2. **M2. A call whose destination is the home itself is left to the build** (decision 3, "the call writes at or beneath that home", and "`write`, `mkdir`, and `move`, `copy` and `restore` at a destination at or beneath it"). INFERRED from decision 3 and the probe's run: the make writes the home row first, so a `mkdir` of an unmade home without `exist_ok`, a `restore` of a caller's deleted home to its own path, and a `copy` or `move` onto the home path then find a live row at their destination and answer `vfs.exists`; while without the make each is judged at `/home`, where the caller holds nothing, and refused (the probe: `mkdir /home/ann` answered `vfs.not_found` at `/home`). Neither is said, and the Tests name no such case. Consequence if built: the builder decides whether `mkdir ~` succeeds, whether a deleted home can be restored by its owner, and what a `cp -r dir ~` answers. Evidence that closes it: decision 3 states the outcome for a destination equal to the home, for example "A call whose destination is the home itself makes it by that call: `mkdir` of an unmade home is the make, answered as a `mkdir` that made it; `restore`, `copy` and `move` whose destination is the home itself are judged at `/home` as today and refused, and a caller's deleted home comes back by restoring what was beneath it, which makes a new home", and a test for each verb named.
3. **M3. Two test files outside the Scope pin `HOME=/` and a kept `unset HOME`, and the reversals they hold are not named** (decision 8; Scope; Tests; "Earlier decisions this reverses"). READ: `tests/shell/test_session_lines.py:234-236` asserts a session of `ann` prints `$HOME` as `/`; `tests/shell/test_session_lines.py:240-244`, "an unset of a host variable is kept", asserts that after `unset HOME` the next line of the session finds `HOME` unset, which decision 8 reverses, since the host sets `HOME` again on every line; `tests/base/test_exec_scripts.py:1013` asserts `HOME` is `/` for `ANN` through `exec`. READ `host.py:350-357`: `run_line` documents that a handed env's entries "overlay `ENVIRONMENT`", which decision 8 reverses for `HOME`, and `ctx.cli` of a tool hands such an env. Consequence if built: the gate is red on files the build was not told to change, and the three behaviours change with no decision naming them. Evidence that closes it: the Scope and the Tests name the two files with their new expectations (`$HOME` is the caller's home; after `unset HOME` the next line finds the caller's home, while within the line it stays unset); "Earlier decisions this reverses" gains "an `unset HOME` is kept by a session" and "a handed env's `HOME` overlays the start environment (`run_line`, `host.py:350`)"; and `run_line`'s docstring is named under the docs. Can be answered by the text alone.
4. **L1. A posture a host sets beneath `/home` turns off every named caller's retention pass** (decision 4). READ `trash.py:889-903`: the exemption leaves out one row, the one at the exact prefix; decision 6's own test has the system set a posture at `/home/ann`, and with it `posture_below_open` refuses every named caller's `destroy()` at a trash head, though the bound keeps the pass from anything beneath `/home`. At `/tmp` this cannot arise, since every grant verb beneath `/tmp` is refused. Fix text, in decision 4 in place of "the posture row at `/home` is left out of `posture_below_open`": "the posture rows at and beneath `/home` are left out of `posture_below_open`, since a named caller's pass reaches nothing there".
5. **L2. Where `keep_homes` lives, and how the kernel and the host know a root keeps homes, is unsaid** (decisions 2, 8 and 9). READ `protocol.py:825-860` and `base.py:645-660`: `keep_session_folders` is a member of `SupportsSessionFolders`, which every storage in the tree implements (`DatabaseStorage` and its three subclasses); "it is called on a root that keeps session folders and on one that does not" reads as a root that is no `SupportsSessionFolders`, which would then hold the rule, the make and the seal. Decision 8 sets `HOME` from the authority alone, while decision 9 makes it `/` with `homes=False`. Fix text, in decision 2: "`keep_homes` is a member of a protocol of its own, `SupportsHomes`, which `DatabaseStorage` implements; the kernel calls it where `homes` is true and its root storage is one, and keeps the fact; where the root is not one, the file system behaves as with `homes=False`." And in decision 8: "the host reads that fact from the router, and sets `HOME` to `/` where the file system keeps no homes."
6. **L3. Which `glob` patterns answer the bare rows is unsaid** (decision 7; Tests, before a home is made). EXECUTED, probe B: `glob('/*')` answers none of part 2's view rows, so `/home` in `glob` is not the views' rule. Fix text, in decision 7 in place of "`glob '/*'` answers `/home` where `ls /` does": "`glob` answers the bare `/home` and the caller's bare home for every pattern that matches their paths, as `ls` lists them, merged in path order under the page's frontier; the view rows are not answered by `glob`, as today."
7. **L4. The race of one caller's two first writes asserts the home and not the writes** (Tests, the same row; "Not checked", the Postgres race). Fix text, in the Tests: "two first writes by one caller at once, of two different files, both succeed and leave one home, on every leg, the Postgres leg included".

## Checked and found clean

- Every answer of the first round was checked against the part and the tree: H1 by decision 4's seal and the posture-row test; H2 by the bound beside `outside_tmp`, which leaves the index's bound as it is, and the claim about `_any_below_open`, which holds; H3 by decision 8 in Python, with `host.py:582` the one place a line's env is assembled; H4 by decision 3's layer, check, make and verbs; the first round's M1 by a row per subject; its M2 by the refusal in `_route_grant`; its M3 by the three listing tests and `tree`; its Lows by the restated cites, the probe's `ls /`, the winner of `HOME` and `ls /` with `homes=False`.
- Cites spot-checked in the lane and found as stated: `rights.py:413`, `:463-502`, `:1110-1151`, `:1188-1199`; `backend.py:1578-1584`, `:2051-2103`, `:2297`; `trash.py:660`, `:709`, `:889-903`, `:1585-1600`; `retention.py:143`, `:242`; `descent.py:345`; `host.py:167-182`, `:453-494`, `:779-784`; `base.py:4471-4510`.
- A stored `read_write` posture is a row, so "a posture row of any level a host set at `/home` stops the seal" holds (probe B).
- The shell corpus survives decision 8 because it runs as `agent` with `HOME=/home/agent`; noted under the scope.
- The plan's lines on part 18 (135, 136, 163, 214, 249, 304) agree with the restated decisions.
- A note with no rank: the measurement of many single-file grants applies to a caller who is shared many files; the part names it and leaves it, which the plan rules.

## Disposition

Answered on 2026-12-17 in the part, in its section "Answers to the second review of 2026-12-17"; every finding was checked against the lane's tree, held, and was answered by the text, with no ruling.

- M1: decision 3 says the try that finds `/home` unsealed answers no success, so it rolls back with the key's claim and any filing, and why it differs from `_make_folder`; the Tests gain a keyed first write sent twice and a session's first write that files one change.
- M2: decision 3 says only `mkdir` makes a home at its own path; `write`, `copy`, `move` and `restore` whose destination is the home itself make none and are judged at `/home` and refused; a deleted home comes back by restoring what was beneath it; a test for each verb.
- M3: decision 8, the Scope, the Tests, the docs and "Earlier decisions this reverses" name `tests/shell/test_session_lines.py`, `tests/base/test_exec_scripts.py`, `run_line`'s overlay and the kept `unset HOME`, with their new expectations.
- L1: decision 4 leaves the posture rows at and beneath `/home` out of `posture_below_open`; `plan.md` says the same.
- L2: decision 2 makes `keep_homes` the member of `SupportsHomes`, which `DatabaseStorage` implements; a root that is not one behaves as `homes=False` (decision 9); decision 8 reads the kernel's fact from the router.
- L3: decision 7 names the `glob` patterns that answer the bare rows and keeps the view rows out of `glob`; the Tests name three patterns.
- L4: decision 3 and the Tests say both of one caller's first writes succeed, on every leg, Postgres included.

The answers are not reviewed again.

## Verdict

Not yet: M1, M2 and M3. On `be6af1d4`.
