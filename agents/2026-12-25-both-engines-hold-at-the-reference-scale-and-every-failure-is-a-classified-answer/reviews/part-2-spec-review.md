# Spec review: An error line and its flag agree about a retry, and a time carries its zone

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 2](../part-2-an-error-line-and-its-flag-agree-about-a-retry-and-a-time-carries-its-zone.md), an uncommitted draft over `0b0dbfda` whose SHA-256 begins `6276322f8712`, whole; [the plan](../plan.md), whole; [part 4](../part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md) where it names part 2; [the source on the refusal line](../../2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly/spec.md); the saved outputs of the part's probes; and the tree. Six questions came with it, and no answer, summary or expected verdict. Three things were run. (1) The side probe, again: 73 calls and 16 advisories, with the sides the text states. (2) The saved prototype on a copy of the tree, with one shell line that changes a file and then meets its deadline, sent twice, and one `exec` over a storage whose transport fails (H1, H2). (3) Seventeen whole test files on that copy, SQLite legs, one at a time, and three nodes of two more files, where the saved run had taken single nodes: five test functions that no table of the spec names fail (M2). The source of `tower-http` 0.6.2, a common layer of Rust web servers, was read for what sends a 408 (H3). The box was 45 minutes and every step was reached in it, but for the items under "Not reached" at the end of "Checked and found clean". Labels: EXECUTED means a command ran for this review; READ means the file cited was read; INFERRED means reasoning. A path with no folder is under `src/vfs/`.

## Questions put to the review, answered first

1. **The sides of the producers.** Of the 28 marked false, three can be cleared by the same call: `kernel_store/sessions.py:554`, `:803` and `:806`, once the row has been closing for an hour (READ, `kernel_store/sessions.py:525-528`; `tests/kernel_store/test_sessions.py:1140-1153` does it). False is still the better advice there, and the reason given is not the true one (L2). Of the 20 that become true, two repeat a change: `shell/budgets.py:254` and `:256` (EXECUTED, H1). Of the six that "choose their kind", `programs/words.py:300` does the same for a program (H1). The choice at `storage/dispatch.py:145` marks an `exec` that may have run as true (EXECUTED, H2).
2. **An MCP call that may have run.** The carriers are covered along every path that was followed from `transport.py` and `owner.py`: the timeout after the send, a cancelled command, a dropped connection, a withheld reply, an unreadable one and a JSON-RPC error (READ). Two holes are left. 408 is sent after a server has begun the tool, by ordinary timeout layers (H3). And a tool that ran, whose blocks could not be saved, answers with a warning copied from the failed write, flag and all (M1). For 429 no ordinary server was found that sends it after beginning the tool; it is a limit judged before the work, so true stands (INFERRED).
3. **Readers of an exact kind.** In `src/vfs` the four places are enough. The others that match a child of `unavailable` exactly are `kernel_store/store.py:884`, which keeps its answer for `deployment` as for `unavailable` today, `mcp_servers/call.py:448`, which decision 7 widens, and `storage/slicing.py:136`, which no moved kind reaches (READ). In the tests, three functions that read a moved kind or its phrase are missing from the table (EXECUTED, M2).
4. **The `TypeDecorator`.** No statement, comparison or cached plan was found to change. Every use of a time column in `storage/backends/database/` is a comparison with a bound instant or with another time column, or the cast in `_typed_cell`; none does arithmetic on one (READ). The cached bulk statement is keyed by `repr(column.type)`, which differs for the new type (READ, `bulk.py:248`). `test_bulk.py`, `test_replays.py`, `test_trash.py`, `test_versions.py` and `test_session_changes.py` pass on SQLite under the prototype but for the moved kinds (EXECUTED). What does change is in the tests: two places ask `isinstance(column.type, DateTime)` (M2).
5. **The one never hint.** It misleads where the message names nothing to act on. There are at least seven such places, and one of them, `programs/caller_files.py:1023`, gives no detail at all, so the line would read "Unavailable — Do not send this call again unchanged; act on what the message says." It also reads as a prohibition on an advisory of a search that succeeded (L1).
6. **Buildable as one green pull request.** The producers' tables leave no place to guess, and the probe that holds them runs. The table of changed tests does not: a builder who trusts it meets five more red functions (M2). With that and the Highs closed, it is one pull request.

## Decisions, one line each

- 1, three child kinds: holds, on the plan. The four places are right.
- 2, `deployment`: holds; the seven places and their line numbers are right (READ).
- 3, `corrupt`: holds; it agrees with part 4.
- 4, the default follows the kind, and `ValueError` for `never` with true: holds. No call of `classified` in `src/` or `tests/` names a kind of class `never` with `True` (EXECUTED, a walk of the syntax trees).
- 5, the line and the class follow the flag: holds, on the plan; it names the archived rule it reverses. The hint's words are L1.
- 6, the stated sides: its rule is right, "or must not be sent twice" included, and three producers break it (H1, H2). Two reasons are not what the code does (L2, L3).
- 7, the MCP carriers: holds but for 408 (H3) and the save's warning (M1).
- 8, an advisory states its flag: holds, with the reason. It cannot see an advisory made with `model_copy`, which is how M1 passes it.
- 9, `UTCDateTime`: holds, on the zone probe. Seventeen columns is right.
- 10, the words: holds.

## Acceptance criteria, countable as written

- Tests 1 to 6: countable; each walks a table or a tree and would fail before its code.
- Tests 7 to 13: countable; each reads a kind, a flag and the end of a line. Test 7 lacks `exec` (H2). Test 11 pins the wrong answer for 408 (H3). No test covers a shell line or a program stopped part way (H1).
- Tests 14 to 19: countable, on the engines they name. On Postgres with asyncpg test 14 passes before the code, which the spec's own table shows; it fails first on SQLite.
- The changed tests: not complete (M2).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, and the reason that it cannot be cut is right: the default alone would mark a closed file system for a retry.
- Dependencies: none. Parts 3, 4 and 5 wait on it, as the plan says.

## Scale and the production posture

Nothing the part adds grows with a batch but one Python call for each time bound or read: two for each row of a 10,000-file write, 20,000 in all, and no statement (INFERRED from the text's own arithmetic, which is right). No lock is added. The faster insert path lost on asyncpg is lost by five tables that hold no row for a file or a chunk (EXECUTED by the part's probe, READ here). The flag is itself a cost at 150,000 calls a day: a wrong true is a loop, and in H1 and H2 the loop writes.

## Constitution and AGENTS.md checks

The part changes errors and a column's type, and touches none of the five primitives. It adds no sixth. No numpy, no designed cap, no fallback in Python, no clock in a test, and no document named in a docstring. The `ValueError` of decision 4 refuses a defect of vfs's own code and never a caller's input, so it is no validation by assertion.

## Premortem

1. An agent's line appends to a file, runs into its deadline, is told "retry: transient" and `retryable=True`, and appends again until its budget ends. H1.
2. A tool server behind a timeout layer answers 408 for every slow call. Each one began, and each is marked for a retry. A payment or a message goes out twice. H3.
3. The pull request goes red in tests nobody listed, and the page test is made green by hand in the wrong place. M2.

## Findings, most severe first

**H1. A shell line or a program that was stopped part way is marked for a retry, and a retry repeats what it changed** (decision 6, "a deadline or a cancellation before the work was done, or after it was stopped", and "Six choose their kind while running"). EXECUTED on the prototype: the line `echo landed >> /log; while true; do cat /log >/dev/null; done` with a deadline of 8,000 ms answers `vfs.timeout`, `retryable=True`, "Retry with a longer deadline or a narrower scope. (retry: transient)". Sent again as the flag says, it leaves `landed` in the file twice. `shell/budgets.py:254` and `:256` serve a line cancelled or past its deadline while it ran, and what a line did before then stands. A program is the same: `programs/words.py:300` builds the error of `End.deadline`, and "a program that is stopped leaves each file it had closed" (READ, `programs/caller_files.py:18-21`). Today both flags are false, so this part would make the error new. It breaks the rule decision 6 states, and it contradicts `tool_input.py:314`, where a tool that may still be running is false. Consequence if built: the flag teaches a double change on the most used surface an agent has. Fix text, for decision 6, after the paragraph "Two choose":

> **A shell line and a program choose by whether they had started.** `ended_fact` in `shell/budgets.py` gains the keyword `started: bool = True` and passes `retryable=False if started else None` for `cancelled` and for `timeout`. `_timed_out` in `shell/host.py:684`, the answer of a line stopped before its machine was made, passes `started=False`. `_error_of` in `programs/words.py:300` passes `retryable=False if ended.end is End.deadline else None`, so a run whose deadline passed before it started keeps true. Reason: what a line or a program changed before it was stopped stands, and the same line sent again changes it again.

The bullet "a deadline or a cancellation before the work was done, or after it was stopped" becomes "a deadline that passed before the work began: `mcp_servers/batch.py:334`, `tool_input.py:320`". "The other 26" becomes 23, "20 become true" becomes 18, "Six choose" becomes "Five choose", with `words.py:300` out of the list, and the side probe moves with them. Scope names `shell/budgets.py`, `shell/host.py` and `programs/words.py`. `documentation/reference/shell.md:424` gains "What the line changed before then stands." Tests: `tests/shell/test_budgets.py::test_a_line_stopped_part_way_is_not_marked_for_a_retry`, over the deadline and the cancellation, with a file appended to first, and its twin stopped before its machine was made, whose flag is true; `tests/programs/test_words.py::test_a_program_stopped_part_way_is_not_marked_for_a_retry`, with the twin that never started.

**H2. An `exec` whose transport failed is marked for a retry** (decision 6, "Two choose"). `retryable=op not in WRITE_GATED_OPS` treats every other operation as a read. `exec` is in `EXEC_OPS` and in no other set, "not a namespace mutation, not a read" (READ, `ops.py:129-141`), and `dispatch_storage` sends it to a storage that declares it (`storage/dispatch.py:114-117`). EXECUTED on the prototype: a storage whose `exec` ran once and then lost its transport answers `vfs.unavailable.backend`, `retryable=True`. A storage "runs the thing once for each call it is sent; the verb takes no request key" (READ, `storage/protocol.py:608-609`), so a second send runs it twice. No storage in the tree is behind a wire, but the protocol and `TransportError` are public. Fix text, for decision 6:

> `storage/dispatch.py:145`, a transport that failed under a call to a storage, passes `retryable=op not in WRITE_GATED_OPS | EXEC_OPS`: a read can be sent again, a change may have landed, and a thing that `exec` runs may have run.

Test 7 becomes "over `read`, `write` and `exec`". Choice 5 gains "or an `exec`".

**H3. HTTP 408 is sent after a server has begun the tool** (decision 7, "In each of those the server says that it did not take the request"). That is the definition of 408 in the standard and not what ordinary servers send. `TimeoutLayer` of `tower-http`, the timeout layer of Rust's axum servers, answers 408 when the handler has run past its time: "If the request does not complete within the specified timeout it will be aborted and a `408 Request Timeout` response will be sent" (READ, `src/timeout/service.rs:39` and `:97-114` of 0.6.2: the timer is polled beside the running handler). The handler is the tool. So a slow tool that has already sent its message is answered 408, with no JSON-RPC body, and reaches exactly the branch at `transport.py:847`. The decision's own title says that such a call is never marked. Consequence if built: the one true answer to a sent call repeats the calls most likely to have done something. Fix text:

> The branch of `classify_call_error` for a status from 400 to 499 (`transport.py:847`) passes `retryable=obs.is_session_expired() or status == 429`. An expired session was not found and a rate limit is judged before the work, so in each the server did not take the request. 408 stays false: a timeout layer sends it for a handler that ran too long, so the tool may have run.

`_TRY_AGAIN_STATUSES` goes. In test 11, 408 moves from `test_a_call_the_server_did_not_take_is_marked_for_a_retry` to `test_a_call_that_was_sent_is_not_marked_for_a_retry`. "Not checked" gains: "That no server sends 429 after beginning a tool is INFERRED."

**M1. A tool that ran is answered with a warning that says to send the call again** (decision 7's title; decision 8). Where a reply's blocks could not be saved, `mcp_servers/call.py:389` puts `write_outcome.failures[0].model_copy(update={"severity": Severity.warning})` on the answer of a call that ran and was settled. The flag is the write's own. A store that failed gives true (`storage/backends/database/core.py:274`), so the line on a tool's successful answer reads "Retry shortly … (retry: transient)" (READ). Obeying it runs the tool again. `base.py:3827` is the same case for a verb's output, and decision 6 marks it false for that reason. The lint of decision 8 reads calls of `classified` and cannot see it. Closes with this sentence in decision 7, and its test:

> The warning of a reply whose blocks could not be saved (`call.py:389`) is copied with `retryable` false as well as its severity: the tool ran, and the same call would run it again.

Test: `tests/mcp_servers/test_call.py::test_a_reply_whose_blocks_were_not_saved_is_not_marked_for_a_retry`, over a write that failed with a true flag.

**M2. Five test functions and a support file that the change breaks are named nowhere** (Tests, "Changed"; Scope). EXECUTED on the prototype, with whole files where the saved run took single nodes. Closes with these rows in the table, each marked *:

> | Test | What moves |
> |---|---|
> | `tests/models/test_rows.py::TestDDL::test_every_instant_keeps_sub_second_precision_and_its_zone_on_every_engine` | It picks its columns by `DateTime` and finds none; it picks them by `UTCDateTime`. New test 18 is this one made to name the type, and is not a second test. |
> | `tests/documentation/test_record_pages.py::test_every_columns_type_key_and_null_rule_are_the_tables`, for the rights and the trash history | `type_word` in `tests/support/pages.py` has no word for the type. `TYPE_WORDS` gains `(UTCDateTime, "time")`; its `DateTime` row stays for the kernel's tables. |
> | `tests/storage/database/test_schemas.py::test_every_refusal_reads_as_a_sentence_with_and_without_a_schema_name` | Its two "Unavailable: " become "Deployment cannot serve: ". |
> | `tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together` | Its first touch of an inconsistent store is `corrupt`. |
> | `tests/storage/database/test_trash.py::TestStoredTrashRetention::test_trash_days_warning_latch_missing_meta_legacy_schema_and_int_subclass` | `corrupt` |

The evidence that closes it for good is one run of every test file that names `DateTime`, `ErrorKind.unavailable` or "Unavailable: " on the prototype, a file at a time, with its output saved.

**L1. The never hint sends an agent to a message that says nothing** (decision 5). "Act on what the message says" is empty beside "storage listing cursor did not advance" (`cursor.py:218`), "source returned no body during copy" (`pairs.py:672`), "rungs_at failed" (`views.py:154`), "incomplete rungs_at response" (`views.py:157`), "file read failed" (`tool_input.py:709`), "the call was not sent" (`mcp_servers/call.py:299`) and no detail at all (`programs/caller_files.py:1023`). On an advisory such as "no embedding provider is configured; the lexical leg alone answered", it forbids a search that worked. One constant can serve them all if it gives its reason and a way out. Fix text, in decision 5, in "The outcome wanted" where the closed file system is quoted, and in the reason beneath:

> `_NEVER_HINT: Final = "The same call sent again would answer the same, or repeat a change; act on what the message says, or report it."`

And in decision 6's row of storages that broke their contract: "`programs/caller_files.py:1023` gains the detail `the storage answered a window without the bytes asked for`." And in decision 7's row for `call.py:299`: "its detail becomes `the call was not sent: no call of this file system is in progress`, and `tests/mcp_servers/test_claim.py`'s test of it moves with the words."

**L2. The reason given for a session's removal is not what the code does** (decision 6, the row of `kernel_store/sessions.py:554`, `:803`, `:806`). None of the three is a session half made, and the same call can finish the removal: a row left closing for `SESSION_CLOSE_GRACE`, one hour, is taken on by the next `remove_session` (READ, `kernel_store/sessions.py:525-528`, `session_records.py:68`). Until then it answers busy. Fix text, for the row:

> the removal is committed and its ending is not; the detail names `destroy`, which ends it. The same call is refused as busy for an hour before it can finish the ending, so "retry shortly" would be a loop.

**L3. One producer is described as another** (decision 6, the last bullet). `mcp_servers/fanout.py:226` is no search that no server answered in time. It is an exception of any class out of the question of rights, "the rights question failed" (READ, `mcp_servers/fanout.py:224-227`). Its side holds, by the rule for an unknown cause. Fix text: move `mcp_servers/fanout.py:226` to the first bullet, after `views.py:151`, and delete the last bullet.

## Checked and found clean

- **The counts.** 73 calls, 16 advisories, 28, 26, 9, 8 and 2 are what the probe prints on this tree (EXECUTED). The six advisories of decision 8 are the ones that take the default.
- **The other producers marked false** were read one at a time. A closed file system, a mount point in the way, a fork that is stored, stored text that is not UTF-8, a missing provider and the advisories on committed writes each fit the rule.
- **The other producers that become true** were read too. The race at `/tmp` and at `/home`, a file whose body went after its `stat`, the questions of rights and the advisories of the retention pass each fit it.
- **`slice_rows`** keeps its meaning: both producers of undecodable text pass false and stay `unavailable`.
- **`_run_claim_commit`** is right for `in_doubt`: a claim is keyed by the call's own id, and nothing was sent.
- **The kinds that choose while running**, but for `words.py:300`: `rewind.py:919`, `shell/host.py:756`, `mcp/testing.py:454` and `replays.py:495` can choose no kind of class `transient`, and `base.py:4366` chooses between two of class `never` (READ).
- **The plan and part 4** agree with the part on names, places and kinds. Each choice to confirm takes a side with its reason, and none waits for a ruling before the build.
- **Green under the prototype, whole files on SQLite** (EXECUTED): `test_facts.py`, `test_results.py`, `test_pages_support.py`, `test_budgets.py`, `test_session_management.py`, `test_session_changes.py` of `tests/base`, `test_session_folder.py`, `test_sessions.py` and `test_calls.py` of `tests/kernel_store`, `test_replays.py`, `test_embed.py`, `test_versions.py`, `test_bulk.py`, `test_claim.py`. `test_engine.py`, `test_store.py`, `test_trash.py` and `test_schemas.py` fail as listed, but for M2. One node of `tests/shell/test_host_components.py` failed once in a loaded run and passed alone, and is no finding.
- **Not reached.** The Postgres legs of the changed tests, `tests/base/test_dispatch.py` as a whole file, which did not end inside its limit on a loaded machine, and the MCP carriers as running code, since the prototype does not hold them.

## Disposition

2026-12-25, after round 1. Every finding was checked against the tree and taken. Two probe files are new: [what a call stopped part way is told](../probes/part-2/part_2_what_a_call_stopped_part_way_is_told_output.md), on the tree and on a prototype that now holds decisions 6 and 7, and [which tests change over whole files](../probes/part-2/part_2_which_tests_change_over_whole_files_output.md).

- **H1**: taken in decision 6, Scope, the docs, choice 7 and tests 20 and 21. `ended_fact` gains `started`, `_timed_out` passes it false, and `_error_of` reads `End.deadline`. The counts are 23, 18 and five, and the side probe is moved with them. Two departures. The line's test is in `tests/shell/test_host.py`, where the helper and the clock that move a deadline without waiting are. The cancellation is asked of `ended_fact` itself, because a cancelled call raises and answers no line. `programs.md:187` gains its sentence as well as `shell.md:424`.
- **H2**: taken in decision 6, test 7 and choice 5, with the fix text as written. EXECUTED on the prototype: `stat` true, `write` and `exec` false.
- **H3**: taken in decision 7, test 11 and Not checked. `_TRY_AGAIN_STATUSES` is gone, 408 is false, and an expired session and 429 stay true.
- **M1**: taken in decision 7 and test 22, which is in `tests/mcp_servers/test_reply.py`, beside the test of a failed save, and not in `test_call.py`. The other eight places that make a warning with `model_copy` were read for the same fault. Decision 11 rules them, choice 8 lists the one that could go the other way, and test 23 holds it.
- **M2**: taken in the table of changed tests, test 18 and Scope. The run asked for was made over 181 files on SQLite and 12 on Postgres 16.16, one at a time. It confirms the five rows and finds four more test functions, now in the table: three in `tests/storage/database/test_sqlite_vec.py` and one in `tests/storage/database/test_slices.py`. The Postgres nodes that were only read before were run and fail as listed.
- **L1**: taken in "The outcome wanted" and decisions 5, 6 and 7, with the fix texts as written. `test_claim.py`'s test asserts no words today, so it gains them and the flag.
- **L2**: taken in decision 6 with the fix text.
- **L3**: taken in decision 6. The producer is in the first bullet and the last bullet is gone.

## Round 2

Dated 2026-12-25, the last round, by a fresh reader that did not write the spec. The amended text, whose SHA-256 begins `f0a6cf12e91c`, was read whole from the working tree against round 1, its Disposition, the plan, and the places where parts 3, 4, 5 and 7 quote it. `src/` and `tests/` are as at `0b0dbfda`. Five things were run. (1) The side probe: 73 calls, 16 advisories, and 28, 23, 9, 8, 3 and 2 as the text counts them. (2) The stopped-call probe, on the tree and on a copy with both saved diffs: both blocks of the saved output came back. (3) `classify_call_error` on that copy, over nine statuses, each with and without a JSON-RPC error body. (4) Each keyed verb but `mkdir`, `mkedge` and `rmedge`, sent twice with one key on SQLite, on the tree and on the copy, and the line of every kind of class `refresh` with each flag, on the tree (L4). (5) `tests/shell/test_refusal_words.py` and `tests/base/test_session_guard.py`, whole, on the copy: green. The box was 45 minutes and every step was reached in it. The labels are those of the first paragraph.

- **H1: closed.** A line stopped part way is false and ends `never`; one stopped before its machine was made is true, and so for a program (EXECUTED). `_timed_out` is reached only where no machine was made (READ, `shell/host.py:733-752`), and `End.not_started` only before the run's task is made (READ, `programs/limits.py:357-365`).
- **H2: closed.** `stat` true, `write` and `exec` false (EXECUTED). `WRITE_GATED_OPS` holds the grant writes as well as the mutations, so `grant`, `set_posture` and the membership verbs are false too (READ, `ops.py`).
- **H3: closed.** Of 400, 401, 404, 408, 425, 429, 499, 500 and 503, only 404 for an expired session and 429 are true, and only with no JSON-RPC error body (EXECUTED).
- **M1: closed.** The copied warning is false (EXECUTED). The other warning such an answer can carry, that of the claim's settlement, comes from `record_after`, which decision 6 marks false (READ, `kernel_store/claims.py:92`).
- **M2: closed.** Every failed case of the saved run over 181 files on SQLite and 12 on Postgres was matched to a row of the table (READ).
- **L1, L2, L3: closed**, with their fix texts.

**The departures, judged.**

- **The line's test is in `tests/shell/test_host.py`, and the cancellation is asked of `ended_fact`: sound.** `_answered` and `_Clock` are there and already stop a line after its write (READ, `test_host.py:999`, `:1051`). A cancelled call raises out of `_driven` (READ, `shell/host.py:793-795`).
- **The test of the unsaved blocks is in `test_reply.py`: sound.**
- **Decision 11, a kept warning keeps its own flag: sound.** Nine is the right count of the places that lower a severity to `warning` with `model_copy` (READ, every `model_copy` in `src/vfs`). The warning names the path and the kind of the verb that failed, and that verb can be sent alone. The error of a stopped line is separate, and false. Choice 8 lists the other side.
- **A line stopped between its machine and its first command is false: sound**, the side that repeats nothing.

**The questions of this round.**

1. Of the 28, the three of `kernel_store/sessions.py` can still be cleared by the same call after an hour, and the text now says so and why false stands. Of the 18 that now become true, none repeats a change: the races at `/tmp` and `/home` end with the verb's own try rolled back, and the advisories name a pass that the same call goes on with (READ).
2. Yes. Every path from `transport.py` and `owner.py` to `classified` that may follow a send carries false, or is `in_doubt`, whose class is `refresh` (READ). 408 is false. For 429 no counterexample was found, and the text labels it INFERRED.
3. None was found. `kernel_store/store.py:884` matches `schema_mismatch` exactly, and the only producer that leaves that kind is the mount's encoding probe, which the kernel store never calls (READ). `exceptions.py:100` gives an unmapped kind the base class, as it gives `unavailable` today (READ).
4. None was found. The cast at `writes.py:1034` is the one test of the type in `storage/backends/database/`. No expression there does arithmetic on a time, and the bulk plan takes its processor from the column's type, under a key that holds the type (READ). Every keyed answer compared equal on the copy (EXECUTED).
5. No. The new words give a reason and a way out, and both producers with nothing to say gained a detail.
6. Yes. The one place that would stop a builder who follows the text to the letter is L4.

**L4 (new, Low). Two more of the new tests pass before the code** ("Each new test is written first and seen to fail, but test 23"). Test 4: every kind of class `refresh` prints `(retry: refresh)` with either flag today (EXECUTED), because the line reads the contract. Test 16: a kept answer already equals the first one, times included (EXECUTED on SQLite: a keyed `grant` and a keyed `delete` hold UTC in both answers), as the text's own table says of "a keyed `grant` sent again". Both are worth having: the first holds the rule that `refresh` ignores the flag, and the second holds the removal of `_utc`. A builder told to see them fail would look for a fault that is not there. Fix text, for the first line of Tests:

> Each new test is written first and seen to fail, but tests 4, 16 and 23, which hold what is so today: that a `refresh` kind keeps its line, that a kept answer's time equals the first answer's once `_utc` is gone, and decision 11. On Postgres with asyncpg test 14 passes before the code too; it fails first on SQLite.

**A note, and no finding.** A server that answers an expired session with 404 and a JSON-RPC error body is false, since `is_session_expired` asks for no such body (EXECUTED). That is the safe side and today's reading of the reply.

Not reached: the Postgres legs, which were read from the saved run and not run again; and the lint of decision 8, which no prototype holds.

Disposition of round 2, on 2026-12-25: **L4** is taken in the first paragraph of Tests with its fix text, and with one addition: test 15 is named beside test 14, since the zone probe shows every time it asks for as UTC on asyncpg today, so it too passes there before the code and fails first on SQLite. That a `refresh` kind prints one line with either flag was run again on the tree and holds. Nothing is left open; no third round is held.

## Verdict

Not yet: H1, H2 and H3, each a flag that tells a caller to repeat a change, and M1 and M2. On the draft whose SHA-256 begins `6276322f8712`.

2026-12-25, round 2, on the amended draft whose SHA-256 begins `f0a6cf12e91c`: Fit to build. H1, H2, H3, M1, M2 and L1 to L3 are closed. L4 stands, and its fix text is a write-in.
