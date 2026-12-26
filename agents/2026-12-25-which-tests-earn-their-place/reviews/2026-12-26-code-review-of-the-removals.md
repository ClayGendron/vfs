# Code review of The suite asks each question once

A fresh review of the built change that takes about 4,000 repeated tests out of the suite, made by a reader with no part in writing it. The spec is [The suite asks each question once](../spec.md), and it rests on [the verification study](../studies/01-the-verdicts-that-hold-save-a-sixth-of-the-python-step-and-little-on-postgres.md). The range is `97974fc51..e2428c702`, ten commits, on a clean tree. It was reviewed against a second checkout of `97974fc51` that held the old tests. Faults were planted in a scratch copy of `src/`, never in the tree under review. No time box was set. EXECUTED means a command was run for this review and the text reports its result. READ means the file was read and nothing was run. INFERRED means reasoned from the other two. No Postgres server was at hand, so every Postgres path here is read, not run; the continuous integration of the pull request ran them.

## Scope

- **Nothing outside the tests' reach is touched.** `git diff --stat` over `src`, `crates`, `.github`, `scripts`, `pyproject.toml`, `tests/conftest.py` and `tests/support/server_schemas.py` is empty. EXECUTED.
- **The counts of the spec are right.** SQLite collects 13,517 tests where it collected 17,504, asyncpg 1,606, and psycopg 863 where it collected 1,165. EXECUTED.
- **Every removed id was compared with section 4 of the study, not a sample.** The rows' own id lists in `spikes/01/rows.py` and `final.py` were used. EXECUTED. An id outside an allowed row belongs, on reading, to a test that stays under another name, with other parameters, or folded into a loop.

| Leg | Ids gone | Ids new | Gone in an allowed row | Gone in no allowed row |
|---|---|---|---|---|
| SQLite | 4,233 | 246 | 4,018 | 240 |
| asyncpg | 157 | 24 | 136 | 24 |
| psycopg | 305 | 3 | 303 | 3 |

- **No id of a refuted or an open row is gone.** EXECUTED.
- **The names to be kept are kept.** Traverse seeds 13, 28 and 39; the 10,000-pair copy proof (`tests/base/test_policies.py:568`); `test_classifier_redrive_mode_raises_for_any_miss` (`tests/storage/database/test_coherence.py:778`); the two tests of the old family and index names (`tests/storage/test_protocol.py:279` and `:289`); both `non_wire_kind` tests (`tests/mcp/test_schemas.py:756` and `:769`); and `test_admits_cli_returns_false_for_verbs_selection` (`tests/mcp/test_serve.py:1460`). EXECUTED by search.
- **The conditions were read in the whole diff of `tests/`.** Each moved assertion that a condition names was found in the test that stays. One example: the exact data of a refused Postgres role is now asserted in `tests/storage/database/test_engine.py:1051-1055`. READ.

## Acceptance criteria against evidence

| Claim of the spec | Evidence | Holds |
|---|---|---|
| Only a verified row is acted on | the census above | yes |
| A moved assertion moves whole | the diff, READ; 95 faults below | yes, but for H1, where the row called the two tests the same and they are not |
| A fold's failure names the case or the seed | the folds, READ | all but two loops, L2 |
| A new contract test cannot miss the in-memory class unseen | three probes, EXECUTED | no, M1 |
| The in-memory class asks the marked tests and no other; psycopg asks six contracts and its marks | `tests/storage/test_legs.py`, 15 passed, EXECUTED | yes |
| Every line of `src/vfs` is covered | the 3.13 job on the reviewed commit: 100.00% of 48,144 lines, 13,505 passed, 12 skipped, READ in its log | yes |
| The suite still fails for each fault the study showed the rest to catch | 11 ledger faults replayed and 95 others planted, EXECUTED | all but the one hole of H1 |

## Findings, most severe first

### H1 (High). A storage can be mounted beneath `/bin` and no test fails

- **Where.** `tests/base/test_mounts.py:1370`, the assertion `assert reserved in str(refused_mount.value)`. The removed test is `test_no_storage_is_mounted_at_bin` (`tests/base/test_mounts.py:1452` at `97974fc51`), row `04-bin-mount`.
- **The contract.** `add_mount` refuses a path at or beneath a reserved name at the root, `/bin` among them (`src/vfs/base.py:842`).
- **The failure.** The reserved-name refusal (`src/vfs/base.py:868`) was made to let `/bin` through. With a real root storage, the system authority then adds a mount at `/bin/x`, and `fs.mounts()` lists it. A second fault, which refuses the reserved names themselves and lets every path beneath them through, leaves the same hole. EXECUTED.
- **What the suite says.** Under the first fault, 7,419 tests that remain pass: `tests/base`, `tests/mcp`, `tests/mcp_servers`, `tests/kernel_store`, `tests/scripts`, `tests/lint`, the conformance file and the files at the top of `tests/`. Under the second, five files of mount tests pass. At `97974fc51` the removed test fails under each fault: `[/bin]` raises another error, and `[/bin/x]` raises none. EXECUTED.
- **Why the test that stays is not the same.** It takes the same two paths, but its root is a `RecorderStorage`, which keeps no tools. Another check then refuses the path, "no tool is kept by this file system's root storage", with the same kind and the same empty list of calls. The word `bin` is found in the message because the path is in it. The study tried this row by coverage alone.
- **Fix.** In `test_add_mount_refuses_every_reserved_root_name_with_zero_statements`, write `assert f"/{reserved} is a reserved root name" in str(refused_mount.value)`. With that line the test passes on the clean source, and its `/bin` and `/bin/x` cases fail under the first fault. EXECUTED on a scratch copy. Putting the removed test back does as well.
- **Refutation tried.** A wider run was made to find another test that fails, and none did. The behaviour is reached through the public method and stated in its docstring.

### M1 (Medium). A contract test that one connection answers differently can be added with no mark, and the check passes

- **Where.** `tests/support/legs.py:40` (the names looked for) and `:102` (`silent_on_one_connection`). Decision 6 of the spec, the docstring of `legs.py` and `context/standards/testing.md` all say that such a test is named.
- **The failure.** Three tests with no mark were added to a scratch copy of `HistoryContract`. Each passes on the SQLite file and does not in memory, and the check named none of them; a control that calls `asyncio.gather` was named. EXECUTED.
  1. A test holds a session of the storage's own factory open while it writes: in memory it hangs.
  2. A test closes and starts the storage again through a helper imported from another module: in memory it answers `not_found`.
  3. A test closes through a helper that calls a second helper in the same module: in memory it answers `not_found`.
- **What it costs.** The author of such a test sees green, and the in-memory backend is never asked. No contract test of today was found to escape. READ.
- **Fix.** Follow helpers through every level and into modules under `tests.support`, methods of the contract included, and add `session_factory`, `first_touch` and `installed` to `ONE_CONNECTION_TELLS`. Otherwise, say in the docstring, in `testing.md` and in decision 6 that the scan reads the body and one level of helpers in the same module, and that a held session is not seen.

### M2 (Medium). Three pages and one docstring still say that the lint holds rules it no longer holds

- **Where.** `context/README.md:87` says that `tests/lint/` "holds every one of these shapes", and "Labels on claims" is one of them (`:81`). `context/research/README.md:41` says that the lint holds "the presence of at least one label on every memo dated 2026-10-29 or later". `context/specifications/README.md:52` says that the ratchet "may only shrink". `tests/lint/allowlist.py:5` says that "an entry that admits more than the file holds fails".
- **The failure.** A new memo with no label, a new intention with none of its sections, and an allowance raised by seven were put into a scratch copy of the tree. All 42 lint tests pass. The lint of `97974fc51` fails three, one for each. EXECUTED.
- **Why it matters.** An author who trusts the page takes a green gate for a check that was not made. The rules may well be worth dropping, since `context/` takes no new work; the pages must then say so.
- **Fix.** Either put back `test_new_memos_label_their_claims` and `test_the_marker_allowlist_only_shrinks` with `memo_label_errors`, or change the four texts: in `context/README.md`, "holds every one of these shapes but the labels on claims, which a review checks"; in `context/research/README.md`, drop the words on labels; in `context/specifications/README.md`, "may only shrink, which a review checks"; in `allowlist.py`, drop the clause.

### L1 (Low). A test written in the body of a thinned class never runs

- **Where.** `tests/support/legs.py:86-88`. `thinned` walks the whole `__mro__`, the class itself included, so a test defined on `TestMemoryConformance` or `TestPostgresPsycopgConformance` is replaced by `None`. pytest reports nothing. EXECUTED: a test that asserts `False` on a thinned class is `None` after the decorator. No such test exists today.
- **Fix.** Walk `cls.__mro__[1:]`, so that a class keeps its own tests.

### L2 (Low). Two folded loops do not name the case when nothing is raised

- **Where.** `tests/base/test_install_extensions.py:62-65` and `tests/base/test_session_turns.py:186-189`. The loop holds `with pytest.raises(...)` with no case named, so "DID NOT RAISE" does not say which value was let through. Decision 3 says that a failure names the case. READ.
- **Fix.** Put `pytest.fail(f"no error for {path!r}")` as the last line inside the `with` block, or keep the cases as parameters: there are four and three.

### L3 (Low). An older schema is refused under one test that is about something else

- **Where.** `tests/storage/database/test_engine.py:486`, `test_version_mismatch_refuses_loudly`, tries the format plus one only. A source that accepts older formats is caught by `test_trash_days_validation_and_classified_failure` alone, a test of the trash period. EXECUTED.
- **Fix.** Run `test_version_mismatch_refuses_loudly` for `SCHEMA_FORMAT_VERSION - 1` as well.

### L4 (Low). The list of language cases asked of a store is kept by hand, and nothing holds it

- **Where.** `tests/shell/host_cases.txt:3`, "A new case that touches a file is added here". `tests/shell/test_host.py:124` refuses a name with no case, and nothing names a case that touches a file and is not on the list. READ.
- **Fix.** Say in the comment that a review checks it, or add a test that lists the cases with a redirection or a file test that the list leaves out.

## Lenses

### Contract

The study's section 4 is the contract of a removal. Three claims of the change were found broken: H1 against the study's "Verified", M1 against decision 6, and L2 against decision 3. M2 is a document that the change left false.

Ledger. Checked: the census of ids, the names to be kept, the conditions, the counts, the edits of `testing.md` and `how-we-code.md`. Clean: all but the findings. Not reached: the seconds the study gives for each row.

### Scale

No statement, builder or loop of `src/` is changed. The 10,000-row proofs were looked for by name: the write formula, the `chmod` of 10,000 keys, the home beneath 10,000 entries, the copy across mounts and the 10,000-pair proof all stay. The statement counts lost middle sizes and kept both ends.

Ledger. Checked: the scale tests that remain. Clean: all. Not reached: nothing.

### Tests

**The planted faults.** 95 faults were chosen without the list of 52 that the spec replays, where a removal was most likely to leave a hole. EXECUTED.

| Area | Planted | Caught by what remains | Missed now and before | Missed only now |
|---|---|---|---|---|
| The one connection, close, first touch, glob, grep, deletes, purges, versions paging, key sets | 20 | 18 | 2 | 0 |
| Traverse, rights, membership, replay, grep and index, directory bumps | 23 | 19 | 4 | 0 |
| Fan-out, preconditions, the closed kernel, sessions, authority, owner folders, the shell's host, MCP servers, mounts | 32 | 25 | 5 | 2 |
| Dialect pins, the call table, tokens, hops, eager imports, errors merged twice | 9 | 9 | 0 | 0 |
| `serve` beside a transport value, media budgets, exception classes | 11 | 11 | 0 | 0 |
| All | 95 | 82 | 11 | 2 |

- **The two missed only now are one hole, H1.**
- **Two caught faults are hangs.** A lock not given back when a gate's entry fails, and a dispose that does not wait, each stop the run for more than nine minutes. A hang is counted as caught.
- **Five faults passed the first files tried and were caught by a wider run.** Three are a closed kernel answering `mkedge`, the grant verbs, and a search of named paths; they are held by `tests/base/test_session_handle.py:216` and `tests/base/test_search_merge.py:375`. One is a named mount whose failure becomes a warning, held by `tests/base/test_tools.py`. One is `mkdir` over a directory that exists, held by `tests/shell/test_host.py`.
- **The eleven missed at both commits are not this change's.** They are: a longer bound on a glob; the widest version of a page; a path prefix compared with no slash; a mount reached from above that fails the call; live and deleted answers of one search merged with no note; an MCP list page with no entry; a session member typed `object` that returns the kernel's store; a traverse seed named by its road; a create judged by the road; a tree page's key in the replay's record; and a grep that fetches past its time. Some may change no answer.

**Folds.** Each loop stops at its first failure and hides the rest. The seeds and cases are named in the message, but for L2, so a second run finds the next. For the seeded oracles that is enough. For the tables of refusals it costs one more run for each fault. READ.

**Boundaries of the thinned lists.** The caps, the caps plus one, and the values under a cap are kept wherever the code compares, but for these, none of which rises to a finding: `test_hops_follow_the_call_total` lost the empty batch; the page sizes of `ls` and `tree` lost the limit larger than the listing; the write just under 256 KB is gone where the one at the limit stays. READ. The two edges of the media budgets were planted and caught. EXECUTED.

**The legs.** Setting a test to `None` hides nothing that pytest would report: the tests are inherited, a hidden one was never the class's own, and `test_legs.py` compares the exact sets. L1 is the exception. The in-memory class asks 11 tests, 16 with their parameters. The psycopg class asks the storage, integrity, history, replay, vid and cursor contracts whole and 25 marked tests, on lists bound as parameters, row counts, bulk inserts and error codes. The statement shapes it no longer asks run on asyncpg. The psycopg paths are read, not run; its job on the reviewed commit passed with 852 tests.

**The ledger.** Eleven changed rows were replayed: V1, V3, D21, E13, H17, T7, T15, T52, T56, T57 and T58. Each named killer exists, and each fault is caught by a test the row names or by one beside it in the same file. EXECUTED. P12 is rightly retired: `_whole_matches` is not in `src/vfs`. The other changed rows are READ.

Ledger. Checked: every removed id, the whole diff, 95 faults, 11 ledger rows. Not reached: a fault for every one of the 148 rows the study tried by coverage alone. H1 is one of those rows, so another may hold a hole of the same kind.

### Ownership

Layer map: no module of src/vfs touched; ladder unchanged, the file changed elsewhere: twelve tests gone and eight ladder cases folded into one.

Size: no module of src/vfs touched; allowlist unchanged.

`tests/support/legs.py` holds the marks and the scan, and the marks sit on the contract tests, where an author sees them. That is the right owner. The removed lint rules are these, in plain words. EXECUTED by search for the pages that state them.

| Rule that went | Is it stated elsewhere, and is it still held |
|---|---|
| A new research memo labels a claim EXECUTED, READ or INFERRED | stated in `context/README.md:81` and `context/research/README.md:9` and `:41`; **held by nothing**, M2 |
| The allowance of open questions only shrinks, and only for documents older than the process | stated in `context/specifications/README.md:52` and `tests/lint/allowlist.py`; **held by nothing**, M2. A document over its allowance still fails |
| An intention has its seven sections in order, with a numbered "Done when" | stated in `context/intentions/README.md`; **held by nothing**. That folder takes no new work |
| No name in the kernel store holds the word "sweep" | stated as built in `context/standards/roadmap.md`, decision D56; **held by nothing** |
| The standards pages say certain words and not others: `fail_under = 100`, the release flags, "never lands while", "Blocks the release", "that audit's record", no `uvx` and no `uv pip` | the pages still say them; **nothing holds the pages to it**. The 100% itself is held by `pyproject.toml`. No page says that a lint reads the words |
| The process pages name each stage, hold a diagram and the review templates, and say that STATUS is frozen | the pages still say them; **nothing holds them to it**, and no page says that a lint does |
| No module builds the old `Result(`, names `Observation` or reads `.observations`, with the test of that pattern | stated in no standard; not held by a lint. A removed name fails at import |
| Neither `src/` nor the README names `/.agents` | stated in no standard; not held |
| The README says that neither face can be mounted | the refusal is held by the mount tests; the sentence by nothing |
| The review skills write to `context/reviews/` and have a Security section | held: moved into `test_the_review_rubric_names_the_two_checks` |
| The unwrap script exists | held: `tests/lint/test_context_shape.py` still imports and runs it |

`AGENTS.md` says that `tests/lint/` holds the shapes of `context/`: dated, headerless, one line a paragraph and no open question. All four are still held. It also says that it holds the absence of spec numbers in `src/`, and that is held too.

Ledger. Checked: the placement of the marks, each removed lint test, the four declarations of the ladder and the size gate. Clean: all but M2. Not reached: nothing.

### Adversarial

Attacks beside the planted faults: three tests with no mark and a control (M1); a test in a thinned class's own body (L1); three breaches of the lint at each commit (M2); a mount at `/bin`, `/bin/x`, `/mcp/x`, `/dev/x` and `/home/x` over two kinds of root (H1); a named mount whose `grep` alone fails; and a closed kernel asked to search named paths. EXECUTED.

Ledger. Broke: H1, M1, M2, L1. Held: the fan-out rules and the closed kernel. Not reached: a server of either driver.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The boundaries read are the caller's rights at a storage, the session's folder, the identity a token states, the transport of the MCP server, the credentials in errors, and the reserved names at the root. The blocks read are the removed tests of each.

- **One removed test was the only holder of a boundary: H1.** `/bin` is where tools are found and run. A storage mounted beneath it puts its files among them. The caller must still hold `read_write` at that point, so this is a fault that a later change could let in and not a way past the rights. There is no fault in `src/` today: the refusal is in place.
- **Visibility.** Three of the four planted leaks of a hidden entry through a walk are caught, as is a gate that reads one page of a region. The fourth is missed at both commits. EXECUTED.
- **Identity.** A key replayed by another caller, a token of a reserved kind, a name with a separator or an invisible character, and a reserved audience are each caught. EXECUTED.
- **The server.** A keyword that would override `authority`, `token_verifier`, `allow_anonymous` or `allow_open` of a transport value is caught for each, and so is a system default authority. EXECUTED.
- **Secrecy.** A session member that returns the kernel's store is caught by `tests/base/test_session_handle.py:200`. A credential put through `json.dumps` is refused in a test that stays (`tests/test_credentials.py:58`). The refusals to a Postgres role still name no database, role or server version; READ, not run.

Records: none beyond H1.

## Standards checks

- Tests first: the change is of tests alone. The new mechanism's own tests fail when a mark or the thinning is taken away, by the spec's account, and a control with no mark was seen to be named. EXECUTED for the control.
- The constitution: no conflict found. READ.
- The production posture: no builder, budget or lock is touched, and both engines keep every contract whole. EXECUTED for SQLite by `tests/storage/test_legs.py`, which holds it for Postgres as well.
- The patterns standard: `how-we-code.md` and `testing.md` state the marks; `testing.md` overstates the scan, M1.
- Tooling: `ruff check`, `ruff format --check` and `ty check` are at zero, and `tests/lint` with `tests/storage/test_legs.py` pass, 57 tests. EXECUTED. Every check run on `e2428c702` ended in success, but for `extension-kept`, which is skipped: `test` on 3.11 to 3.15, `conformance` on Postgres 15 to 19 and on psycopg, `lint`, `quick`, `shell`, the engines and the extension builds. EXECUTED by reading the check runs.

## Disposition

- **H1: fixed.** The assertion asks for the words of the reserved-name refusal, and `test_no_storage_is_mounted_at_bin` is back beside it. Both faults of the finding were planted: each now fails both tests. The finding's cause was answered as well: every row tried by coverage alone was proven by a planted fault, 10 rows, or put back, 138 rows. The spec's As built lists the ten.
- **M1: fixed, with two changes to the fix text.** The scan follows helpers to any depth, into any module under `tests`, and into the contract's methods. The three tests of the finding are cases of `tests/storage/test_legs.py`, seen red first. `installed` is a tell. A bare `session_factory` is not, since it would name about 100 tests that only read rows; a call of the storage inside such a session is. `first_touch` is not, since only a close makes it matter and a close is named. The docstring of `legs.py`, `testing.md` and decision 6 say what source does not show.
- **M2: fixed by putting the lint tests back.** The four texts are true as they stood, and none was edited. Two lint tests stay out, each folded into another; the spec names them.
- **L1: fixed.** `thinned` leaves a class its own tests, and a test holds it, seen red first.
- **L2: fixed.** Both loops name the case that raised nothing.
- **L3: fixed.** The mismatch is asked of an older and of a newer format. A source that accepts an older one now fails there.
- **L4: fixed in words.** The comment in `host_cases.txt` says that no test names a case left out and that a review looks for it.

## Verdict

Does not land yet: H1 leaves the refusal of a mount beneath `/bin` held by no test, and one line in `tests/base/test_mounts.py` puts it back. M1 and M2 each need the check widened or the words made true. The rest of the removal stands: every removed id is in a row the study allows or lives on in a test that stays, and 82 of 95 new faults are caught, 11 more being missed before the change as well.

## Re-read

Dated 2026-12-26. Read: `git diff e2428c702..HEAD` at `aa22ca48d`, and the whole difference of `tests/` from `97974fc51`. No file under `src/`, `crates/`, `.github/` or `scripts/` differs from `97974fc51`. EXECUTED.

Does not land yet: H1 and the three other findings the first review called for a fix are closed, but three thinned lists each let one planted fault through that the full list caught. Asking the dropped cases again in those three tests closes them.

### New findings

The rank follows the rule set for this re-read: a fault that survives only after the change is High. H2 alone touches a rights boundary. H3 and H4 have a small effect, and all three need a fault that singles out one case in a body that all the cases share. `src/` is right today for each.

- **H2 (High). Row `04-tmp-rights`: `tests/base/test_session_folder.py`, `test_no_right_is_stored_at_or_beneath_tmp`.** The full list asked four operations at five paths; the thinned list asks 8 of the 20 pairs, and `set_posture` at `/tmp` itself is not one. A gate at `src/vfs/base.py:5105` that lets that pair through stores a posture over every session's folder. It passes 909 tests of `tests/base`, the sync face, the session folders and the storage's rights, and 316 tests chosen across `tests/` by the words posture, chmod and tmp; `[/tmp-set_posture]` fails at `97974fc51`. EXECUTED. Fix: ask every operation at every path again, 12 cases.
- **H3 (High). Row `06-hints`: `tests/mcp/test_schemas.py`, `test_tool_annotations_hints_match_op_kind`.** Only `search` is asked on a revision other than `2025-06-18`. An `exec` tool described on another revision as neither destructive nor open to the world passes all 1,271 tests of `tests/mcp`; `[exec-2025-03-26]` fails at `97974fc51`. EXECUTED. The study's condition was met as written: the condition is what was too weak. Fix: one test that loops over the verbs on each revision and names both.
- **H4 (High). Row `06-schema-copies`: `tests/mcp/test_schemas.py:209`, `test_output_schema_returns_independent_object_on_structured_revisions`.** Only `chmod` on `2025-06-18` is asked. A schema for `cli` that is handed out without a copy passes all 1,271 tests of `tests/mcp`; `[cli-2025-06-18]` fails at `97974fc51`. EXECUTED. A caller that changes it then changes the schema of every later tool. Fix: one test that loops over every name and structured revision and names both.
- **L5 (Low). `tests/support/legs.py:50`.** `asyncio.as_completed([...])` over two calls of a storage is not a tell, and the docstring does not say so. No contract uses it or `asyncio.wait` today. EXECUTED. Fix: add `as_completed` and `wait` to `ONE_CONNECTION_TELLS`.

### The High

A refusal that lets `/bin` and all beneath it through, one that lets only what is beneath through, and one that lets only `/bin` itself through each fail `test_add_mount_refuses_every_reserved_root_name_with_zero_statements`. Closed. EXECUTED.

### The ten rows that stay out

All ten were replayed as 23 faults, one to three a row, and every one is red. Row 10, the contracts of the psycopg class, was replayed by dropping its first and its last contract in a scratch tree. EXECUTED.

### The 76 rows with a condition and no fault

- **Proof by construction: a fold that loops over every case.** `04-fork-refused`, `04-trash-address`, `05-listing-seeds`, `07-errno`, `08-kinds-words` and their like ask every case they asked before and name it in the assertion. A loop stops at its first failing case, which the message names. READ.
- **Proof by construction: an assertion that moved.** `01-judgements`, `01-profile-constants`, `04-rmdir-evidence`, `06-manual` and their like carry the assertion into the test that stays, word for word or stronger. The diff shows each. READ.
- **Resting on coverage: a case kept in a thinned list.** Coverage cannot tell two cases of one shared body apart, so one case is taken to stand for the rest. `04-tmp-rights`, `04-keys-faces` and `04-policy-trash` are of this kind, and so are rows outside the 76, such as `05-garbage`, `05-members`, `06-hints` and `06-schema-copies`. This is the kind that H2, H3 and H4 come from.

115 new faults were planted for the thinned and conditional rows: 50 in the rules of `src/vfs/params.py`, and 65 named for a row. About 30 of the 76 rows have at least one. Limits, reserved names, identities, rights, error kinds, older formats, pages and deadlines are among them. A fault that passed its targeted files at `aa22ca48d` was run at `97974fc51` in the same files, and one that failed there was run at `aa22ca48d` in a wider set. EXECUTED.

| Outcome | Faults |
|---|---|
| caught at `aa22ca48d` | 105 |
| missed at both commits, so not this change's | 7 |
| missed only after the change: H2, H3, H4 | 3 |

The 7 missed at both commits: the refusal of an empty or repeated entry in `edge_types_not` and one missing-parameter message, in `params.py`; a version bump that would touch a deleted row; a walk that the deadline cut and that does not say so on one path; an empty later page from an MCP server; a trash address under a deep mount, in a policy step; and `grep` reading on past its deadline. They were run in targeted files alone, so another file may hold one.

For the 76 rows only: H2 is the one row where a fault survives. The rows with no fault planted are of the first two kinds or were read.

### The legs check

A helper two modules away, by name and through its module, a `gather` over a comprehension and a `create_task` in a comprehension are each named. A contract's method called through `getattr`, and a method of another object, are not, and the module's docstring says that source does not show them. EXECUTED.

Both departures from the fix text are sound. A session waits for ever in memory only when the storage is called inside it, which is what is now named. `first_touch` starts a storage again only after a close, and a close is named. READ.

### Lint

Every rule that a README, `AGENTS.md` or a standards page states is held again; none was found that is not. A breach of each of nine rules was planted in a scratch tree and nine tests failed; a tenth, the missing unwrap script, stops the run at collection. The two tests that stay out live on in the test each was folded into. EXECUTED.

### Checks

- `ruff check`, `ruff format --check` and `ty check` are at zero over `src/` and `tests/`. EXECUTED.
- Every check run at `aa22ca48d` ended in success, but for `extension-kept`, which is skipped: `test` on 3.11 to 3.15, `conformance` on Postgres 15 to 19 and on psycopg, `lint`, `quick`, `shell`, the engines and the extension builds. None of the three known races fired. EXECUTED by reading the check runs.
- Not run: the whole suite, and any test on a Postgres server. The Postgres-only paths were read.

### Disposition of the re-read

- **H2: fixed.** All 20 pairs of an operation and a path are asked. The fault of the finding was planted: `[/tmp-set_posture]` alone fails.
- **H3: fixed.** One test loops over every verb on every annotated revision and names both. The fault of the finding was planted and fails it.
- **H4: fixed.** One test loops over every name on every structured revision and names both. The fault of the finding was planted and fails it.
- **The kind the three share: answered.** The two other lists of the 76 that rested on coverage, `04-keys-faces` and `04-policy-trash`, ask every case again, and so do 11 small lists outside the 76 that had fewer faults than cases dropped. The large thinned rows stay, and the spec lists the faults planted for each.
- **L5: fixed.** `as_completed` and `wait` are tells, each with a case of `tests/storage/test_legs.py`, seen red first.

## Second re-read, 2026-12-26

Does not land yet: two of the 23 thinned rows let a fault through that the base catches. `02-traverse-seeds` (H5) and `01-grants-oracle-sqlite` (H6) go back. H2, H3, H4 and L5 are fixed.

Read as a fresh diff: `git diff aa22ca48d..3cfcf9141`. The base is `97974fc51`. Nothing changes under `src/`, `crates/`, `.github/` or `scripts/`. EXECUTED.

### H5. High: a dropped seed is the only test of a rule of the minimal walk

Row `02-traverse-seeds`; `tests/storage/database/test_traverse.py`, `test_the_digraphs_of_every_shape_agree_with_the_oracles`.

- **The fault.** In the articulation search of `src/vfs/storage/backends/database/traverse.py:843`, `low[above] = min(low[above], low[node])` becomes `min(low[above], discovered[node])`: a low point no longer travels up through more than one node. EXECUTED.
- **At the base** seed 116 alone fails, of 232 tests in the file. EXECUTED.
- **At `3cfcf9141`** all 61 tests of the file pass. So do 151 tests of the traversal, the topology, the edges, the results, the shell's engines, the conformance contracts and `tests/base`. EXECUTED.
- **What it would let in.** A node on a cycle is taken for one whose removal cuts the graph, and the minimal walk keeps nodes that it should drop. READ.
- **Why the list missed it.** The comment on the 18 kept seeds says that they reach every kind of walk and meeting that 200 seeds do. The kinds were measured by coverage and by twelve faults, and the travelling low point is not among them.
- **Fix.** Restore `range(12, 200)` for the seeds and remove the comment. Adding 116 alone closes this fault, and leaves the other 169 dropped seeds with no proof.

### H6. High: on SQLite no remaining test holds the lower bound of a caller's range beside a name that sorts below `/`

Row `01-grants-oracle-sqlite`; `tests/storage/database/test_grants_read.py:224` and `:590`, the two oracle tests over random worlds, which lost SQLite. Both faults are caught at the base by the `siblings` layout alone, whose names hold bytes that sort around `/`.

- **First fault.** In `_branches` of `src/vfs/storage/backends/database/ranges.py`, the lower bound of an open range is written with a second `/`. A file under a grant whose name begins with a byte below `/`, such as `.env` or `-x`, is then hidden from the caller who holds the grant. At the base `test_a_view_that_reads_grants_admits_what_the_pointwise_oracle_admits[sqlite-siblings]` fails. EXECUTED.
- **Second fault.** In `_beneath` of `src/vfs/storage/backends/database/rights.py`, the lower bound of the SQLite form is the directory itself in place of the directory and `/`. A row the caller may see at `/d-x` then counts as lying beneath `/d`, and a listing shows the name of the hidden directory `/d`. At the base `test_a_listing_names_the_children_and_the_roads_the_pointwise_oracle_names[sqlite-siblings]` fails. EXECUTED; the consequence in the listing is READ.
- **At `3cfcf9141`** both pass 176 tests of the grants, ranges, roads, listing bounds and rights files. The first then passes 402 more tests (labels, callers' rights, ranged reads, search, `grep`, homes and grant routing) and 146 SQLite conformance tests that name rights. The second passes 413 more tests and 285 SQLite conformance tests. EXECUTED.
- **Why it is a leg of its own.** SQLite reads its ranges through `json_each` with bounds of its own, and Postgres through `unnest`, so the Postgres legs that stay do not run these lines. The docstring of the listing test says that the other tests of the file hold SQLite's listings; the second fault shows that they do not. READ.
- **Fix.** Ask both tests on SQLite again, in both layouts: four tests, about 25 seconds together on a loaded machine. Restore `EITHER_ENGINE`, the assertions on `env_var is None`, and the docstrings.

### The three faults of the first re-read

Each was planted again at `3cfcf9141`. EXECUTED.

| Fault | What fails | What the message names |
|---|---|---|
| H2, `set_posture` at `/tmp` | `test_no_right_is_stored_at_or_beneath_tmp[/tmp-set_posture]` alone, of 53 | the parameters |
| H3, the hint of `exec` on an older revision | `test_tool_annotations_hints_match_op_kind` alone, of 227 | `('exec', '2025-03-26')` |
| H4, the `cli` schema handed out without a copy | `test_output_schema_returns_independent_object_on_structured_revisions` alone, of 227 | `('cli', '2025-06-18')` |

### The four rows that became loops

A fault for one middle case was planted in each of the four. Each is red and names its case: `('ls', '2025-11-25')`, `('grep', '2025-11-25')`, `('ls', '2025-03-26')` and `ls`. Earlier cases that pass do not hide it. EXECUTED.

A loop stops at its first failing case. The cases after it are not asked in that run, where the parameters of the base would have reported each. No fault goes unseen for it: a fault in several cases shows them one run at a time. This is a cost in diagnosis and not in protection. READ.

### The 23 thinned rows that stay

| Outcome | Rows | Which |
|---|---|---|
| cleared by reading | 12 | `03-memory`, `07-language`, `07-occupied`, `01-grants-self`, `01-destination-1000`, `03-edit-equals`, `02-name-glob-20000`, and the five `01p-*` |
| cleared by a new fault that a remaining test catches | 8 | `03-plan-store`, `06-versions-text`, `06-two-files`, `06-version-lines`, `07-grep-cases`, `02-unrendered`, `03-destroy-rungs`, `04-page-sizes` |
| lets a fault through only after the change | 2 | `02-traverse-seeds` (H5), `01-grants-oracle-sqlite` (H6) |
| not reached | 1 | `03q-psycopg` |

**Cleared by reading.**

- `03-memory`: no verb has a branch on the in-memory store. The store is told apart at `core.py:171`, at `engine.py:557` and `:875`, and in the pool arguments of `drivers.py`. What is left is a verb that opens a second session while it holds one, which waits for ever in memory alone. The base called 37 storage verbs in memory, and a recorder on the tests that stay saw all 37 called there. READ, and EXECUTED for the count.
- `07-language`: of the 226 cases dropped, one sends the vfs host a request, `builtin-printf/time-format-negative-epoch-before-1970`, and it asks for the time, which `test_values_that_are_not_functions_of_the_line` pins. The others never reach the code this test is for. A clock that answers `0` is missed at both commits. EXECUTED.
- `07-occupied`: the shell's host has no branch on the engine. READ.
- `01-grants-self`: on SQLite `grants_read` and `listing_read` return nothing (`rights.py:925`, `:1035`), so the test compared SQLite with itself. READ.
- `01-destination-1000`, `02-name-glob-20000`: a size alone, with a smaller and, for the first, a larger size kept. READ.
- `03-edit-equals`: `staging.py`, `writes.py` and `write_checks.py` do not ask whether the actor is the system. READ.
- `01p-loosened`: `hold_postures` (`labels.py:276`) compares one stamp and knows neither the shape of a change nor its direction; the test of the tightening asks each shape. Read, not run.
- `01p-member`: the fence of `authorized.py` compares the stamps of the caller's names and knows no verb; the test of a revoke asks every verb. Read, not run.
- `01p-ranged`: `reads.py:220` takes the profile's slice or the whole body, and has no other branch on the engine. Read, not run.
- `01p-isolation`: plain writes already run at `READ COMMITTED` (`dialects.py:551`), so the variant that went ran the same thing. Read, not run.
- `01p-synchronous`: a value is judged by membership in a set that `test_dialects.py:82` pins. Read, not run.

**Cleared by a fault.** EXECUTED for each.

- `03-plan-store`: seven faults of the plans, one or more for each of its five tests, are red in `test_statistics.py`, `test_refresh.py`, `test_reads.py` and `tests/models/test_rows.py`. An eighth, the hint for the live index dropped, is missed at both commits.
- `06-versions-text`, `06-two-files`, `06-version-lines`: the key of one of two files dropped, a text-only revision given a structured answer, and a page of one row given no key are each red. The revision reaches a page at `reply.py:826` alone. The third is red in `tests/mcp/test_inverse.py`, in a wider run.
- `07-grep-cases`: the 48 cases dropped send no kind of request that a kept case does not, but for the read of an empty file. A fault for that read is red.
- `02-unrendered`: the hint of the count dropped is red.
- `03-destroy-rungs`: the middle rung `read` let through is red, by a retention pass. The code compares with `read_write` alone (`trash.py:911`, `:1613`).
- `04-page-sizes`: the number is used once, in `len(kept) > limit` (`paging.py:77`). A fault at the limit 1,000 is red. A fault that names the dropped number 100 is not; no line of the code tells 100 from the kept numbers, so the row is cleared by the reading.

**Not reached: `03q-psycopg`, about 274 tests on a Postgres server.** Docker was stopped, so nothing of it was run. The five places where vfs branches on the driver were read, and the spec's four faults cover them: `bulk.py`, `replays.py:447`, `dialects.py:977` and `:1015`, `kernel_store/store.py:438` and `:492`, and `url.py`. What a driver decides with no branch in vfs, above all how it types a bound value, cannot be cleared by reading. SQLAlchemy writes a cast for most bound types with either driver, which narrows the risk. READ.

A measure of it: the contracts of the conformance class were run on SQLite with every statement recorded. The contracts that the psycopg leg no longer asks send 554 kinds of statement, and 63 of those are sent by no contract it still asks. They are most of all reads of deleted rows, and reads filtered by a caller's rights. Postgres words some of these otherwise, so the number is an estimate. EXECUTED on SQLite.

**The residual risk once H5 and H6 are answered** is therefore one row not reached: contracts on psycopg alone that the asyncpg leg still asks whole. A fault would have to be in how psycopg handles a statement and spare asyncpg. The 12 rows cleared by reading carry no fault of this re-read for a dropped case.

### The faults

87 faults were planted, in scratch copies of `src/`. EXECUTED.

| Outcome | Faults |
|---|---|
| caught at `3cfcf9141` | 58 |
| missed at both commits in the same files, so not this change's | 25 |
| missed only after the change: H5, and two for H6 | 3 |
| missed only after the change, and names a number the code does not know: the limit 100 | 1 |

Of the 25, 16 are of the walk, and some of those leave its answers as they were: an articulation search that is stricter than it need be, and leaves stripped once or twice.

### Checks

- `ruff check`, `ruff format --check` and `ty check` are at zero over `src/` and `tests/`, and the 26 tests of `tests/storage/test_legs.py` pass. EXECUTED.
- Every check run of pull request #154 at `3cfcf9141` ended in success, but for `extension-kept`, which is skipped: `test` on 3.11 to 3.15, `conformance` on Postgres 15 to 19 and on psycopg, `lint`, `quick`, `shell`, the engines and the extension builds. No known race fired. EXECUTED by reading the check runs.
- Not run: the whole suite, and any test on a Postgres server.

### Disposition of the second re-read

- **H5: fixed.** `range(12, 200)` is back, under the name the test had, and the comment is gone. The fault of the finding fails `[116]` alone, of 231 tests.
- **H6: fixed.** Both oracle tests ask SQLite again in both layouts, with their assertions and docstrings as they were. The first fault fails `[sqlite-siblings]` of the view's test alone, and the second `[sqlite-siblings]` of the listing's test alone.
- **The loops that stopped at the first failure: fixed.** Each of the four asks every case, collects what failed and prints one line for each. A fault in two verbs was planted for each, and each message names both.
- **`03q-psycopg`: not reached, and accepted as the residual risk.** The spec says so, and what a fault there would have to be.

## Third re-read, 2026-12-26

Lands. H5, H6 and the loops are fixed, and `03q-psycopg`, the one row not reached before, was reached: 96 faults in what psycopg decides, and none passes only after the change.

Read as a fresh diff: `git diff 3cfcf9141..ac3e7c5ec`. It touches three test files, the spec and this file. `src/` is that of the base.

### The faults of the second re-read

Each was planted again at `ac3e7c5ec`. EXECUTED.

| Fault | What fails |
|---|---|
| H5, the low point that does not travel up | `test_two_hundred_random_digraphs_agree_with_the_oracles[116]` alone, of 231 |
| H6, the lower bound of an open range | `test_a_view_that_reads_grants_admits_what_the_pointwise_oracle_admits[sqlite-siblings]` alone, of 18 |
| H6, the lower bound of the road's read | `test_a_listing_names_the_children_and_the_roads_the_pointwise_oracle_names[sqlite-siblings]` alone, of 18 |
| The `grep` and `cli` schemas shared, on two revisions | one test, whose message names `('grep', '2025-11-25')` and `('cli', '2025-06-18')` |
| The hints of `ls` and `write` turned on one revision | one test, whose message names both |

### `03q-psycopg`: where vfs differs by driver

There is one `DialectProfile` for Postgres, and no field of it differs by driver. No isolation option, no connection option, no cast and no type adapter in `src/vfs` names psycopg. SQLAlchemy writes a cast for most bound types on both drivers. READ. The places that do differ, with the psycopg test that stays and fails when the place is wrong:

| Place | What differs on psycopg | The test that stays |
|---|---|---|
| `url.py:103`, `:113` | the driver is accepted; its missing module is named | `test_kernel_from_url_and_rebuild_on_postgres[psycopg]`; `tests/test_url.py` without a server |
| `bulk.py:96` | Core's executemany in place of `COPY` | `test_a_call_inside_the_lifetime_is_kept[postgres_psycopg]`, among others |
| `bulk.py:129`, `:169` | the rows Core is handed, as mappings and as tuples | the same; `test_a_literal_glob_beneath_a_directory_finds_its_row` |
| `bulk.py:230`, `:256` | bytes and the statement cache of the two other modes | none needed: psycopg never takes those modes |
| `dialects.py:978` | the name the driver gives the SQLSTATE | `test_first_writes_at_once_leave_one_home_and_one_posture` (40001); `test_a_second_send_waits_its_bound_then_answers_conflict[psycopg]` (55P03) |
| `dialects.py:874` | whether an error is a lost connection | none, before or after |
| `core.py:177` | no cleanup of an abandoned connection, since the dialect has no `terminate` | none, before or after |
| `replays.py:447`, `store.py:492` | the row count is -1 once the cursor is closed | `test_upsert_rows_counts_six_and_ten_thousand_rows_on_every_driver[postgres_psycopg]` for the store |
| 33 lines of `src/vfs` that a psycopg test makes read a row count | the driver's count | below |
| `versions.py:1111` | one executemany and its total, in place of a statement a row | none, before or after: no test reaches it on psycopg at either commit |

`writes.py:944`, `writes.py:1278` and `serialized.py:229` also ask whether the driver counts an executemany, and both drivers leave before that by `RETURNING`. READ.

### `03q-psycopg`: what was run

One Postgres 19 server ran in Docker. The whole psycopg leg of the base, 1,165 tests, ran once with a recorder: 1,154 passed and 11 skipped. The recorder kept, for each test, each row count read and where, each error code, each bound type with its cast, and each statement. 864 of those tests are asked at `ac3e7c5ec` under the same name, and it asks three more under new names. EXECUTED.

- **Row counts.** Every line that a removed test makes read a row count is also reached by a test that stays. One value is not: a count above one at `rights.py:2017`, where the code asks only whether the count is above zero.
- **Error codes.** Every code that psycopg raised (40001, 55P03, 23505, 23502, and an error with none) was raised in a test that stays, and in no removed test.
- **Bound values.** Every pair of a cast and a Python type that a removed test binds is bound by at least 12 tests that stay, lists of paths, bytes and the missing value included.
- **Statements.** 78 of 1,455 kinds are sent by removed tests alone. They are other `WHERE` clauses over the same columns, with the same kinds of bind, and the asyncpg leg sends them all. This replaces the estimate of 63 made on SQLite.

96 faults were planted, each at one place and seen by the psycopg tests alone. A fault first met the tests that stay and reach its place, and then, if it passed, the removed tests that reach it, run at the base. EXECUTED.

| Outcome | Faults |
|---|---|
| caught by a psycopg test that stays | 76 |
| missed by the tests that stay and by the removed ones | 20 |
| missed only after the change | 0 |

The faults: at each of the 33 lines a row count of -1; at the lines in the storage also a count of zero, and a one where the count was zero; where the count was above one, a one; each error code lost; the name of the SQLSTATE lost; 40001 no longer retried; psycopg refused by the URL; `COPY` taken on psycopg; the last row of a bulk insert lost, by each road and by table; a list one short, a byte string one short, a time without its microseconds, a true bound as false, and a float cut to a whole number.

The 20 that no test catches at either commit are not this change's:

- **Nine are a count of -1 or a count turned to one that the code takes on purpose** (`0 <= rowcount`, `rowcount == 0`), at `acceptance.py:429`, `backend.py:1904` and `:1931`, `replays.py:433` (two), `retention.py:201`, `serialized.py:165`, `trash.py:1679` and `labels.py:630`. At each of these lines a count of zero in place of the true one is caught.
- **Four are the answer of `rights.py:2017`**, whether a removal cleared a pair. No psycopg test, kept or removed, notices it.
- **Three are rows lost** from the frequencies and the postings of the word index and from the groups' closure.
- **Four are errors:** the codes 23505 and 23502 lost, a lost connection not recognised, and the cleanup of an abandoned connection fitted to a driver that has none.

### Finding

- **L6. Low: the spec still says that `03q-psycopg` was not reached.** `agents/2026-12-25-which-tests-earn-their-place/spec.md`, in rule 4, in As built and in the table of the 21 rows. Fix: say that it was cleared by faults, 76 of 96 caught and none missed only after the change, and leave out the open risk.

### Residual risk

No thinned row is left unreached. What remains is of two kinds, and both are small.

- psycopg could mishandle one of the 78 kinds of statement that only the asyncpg leg sends now, while it handles the same binds in every other statement. Nothing in vfs treats those statements apart.
- What no psycopg test held before is still not held: the 20 faults above, `versions.py:1111`, and the codes for a missing schema, a missing right and a value too large, which no psycopg test raises.

### Checks

- Every check run of pull request #154 at `ac3e7c5ec` ended in success, but for `extension-kept`, which is skipped: `test` on 3.11 to 3.15, `conformance` on Postgres 15 to 19 and on psycopg, `lint`, `quick`, `shell`, the engines and the extension builds. No known race fired. EXECUTED by reading the check runs.
- Not run here: the whole suite, and the asyncpg leg.

### Disposition of the third re-read

- **L6: fixed.** The spec's rule 4, its As built and its table of the thinned rows that stay now say that `03q-psycopg` was cleared by faults on a server, with the counts and the two kinds of risk that remain.
