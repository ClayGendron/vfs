# Spec review: The index of a mount is built with one call from either face

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 2](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) whole, as an uncommitted draft over `0b0dbfda` with a SHA-256 that begins `90c954e8e402`, then [the plan](../plan.md) whole, choice 4 of [the grep pattern spec](../../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), finding L7 of [check.md](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md), the saved outputs of the part's probes, and the tree. Six questions came with it, and no answer and no expected verdict. One throwaway probe of four cases was run, in memory and on a SQLite file. (a) A deleted file keeps its live path in the index's records, and `rungs_at` answers `read_write` for the trash address of a file whose live path is `none`. (b) An embedder whose `estimate_tokens` raises makes `rebuild` raise, with the file's text in the exception. (c) A pass on a storage that was never opened answers with the driver's text in the message. (d) A landed test double of a runner refuses a `words_apart` keyword. The spec's probes were not run again. The box was 45 minutes, every step was reached inside it, and Postgres was not run. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Do decisions 6, 9 and 10 cover every record and exception?** Not all. Hidden paths and entry ids are covered: the segment, edge, orphan and refused-chunk records are the only ones that name a file or an id today, and the link, grammar, flag, rendering and lease records hold counts and vfs's own words (READ, `maintenance.py`, `segments.py:265-288`, `edges.py:652-662`, `retention.py:209-217`, `indexing.py:304-337`). Outside words still get out by two roads in an answer (M2) and by one raised exception (M3).
2. **Can decision 10 be built as written?** Nearly. The keyword reaches every runner, retention and the reclaim of kept answers included, and `set_posture`, `destroy` and the rest pass nothing and stay as they are (READ, `backend.py:1163`, `:1178`, `:2165`, `:2485-2540`). Five landed test doubles do not take the keyword, and no table names them (M1). The catch gives the lease back: `_held_index_lease` releases in a `finally` inside the call, through a runner that answers and does not raise (READ, `maintenance.py:328-347`).
3. **Are two 16-digit quarters sound?** Yes. The tests at `test_indexing.py:2219` and `:2237` compare halves, and those in `test_grep.py:2101-2146` alter a whole half, so all hold (READ). The plan gives no other part the hash. The price is stated in decision 12, but the page for operators tells only part of it (L4).
4. **Does the order inside `_run_pass` give right addresses and judgements?** Mostly. A mount below the root is judged in its own coordinates and stamped once. A mount removed or replaced meanwhile is answered under the path that was asked for, which is right. A deleted file is judged rightly, and is named by the live path it had and not by its address in the trash (L1). A file system closed meanwhile leaves the check of deeper mounts nothing to read (L2).
5. **Does the move leave `grep` as it is?** Yes, if `grep` passes `digits` by position. The one test that replaces the function takes positional arguments alone (READ, `test_grep.py:2151`), so a keyword fails it (L3). The refusal, the redrive and the name in `grep`'s module do not change.
6. **May a pass run on a read-only or masked mount?** Yes. The removal follows the mount's own stored `trash_days`, as every rebuild's does, and the docstring says so. The caller picks the time and nothing else. Choice 6 names the other side.

The questions asked of every review. A builder would guess at the in-doubt commit and first touch (M2), and at who is asked about for a call with no authority (L5). The facts about the tree hold, but for the list of tests that must change (M1). Nothing contradicts the plan: decision 9 departs from its sentence on a provider's words, says so, and gives a reason that holds (READ, `embed.py:487-538`). Costs are multiplied and bounded. The tests count and read no clock.

## Decisions, one line each

- 1, one helper after `install_extensions`: holds (READ, `base.py:1008-1028`); L5.
- 2, a refusal is an answer: holds.
- 3, no index is `unsupported`: holds, and is the plan's ruling.
- 4, masks do not stop a pass: holds.
- 5, the host's names: holds (READ, `unavailable.py:20-29`).
- 6, the filter: holds; L1 for a trash address.
- 7, paths beneath a deeper mount: holds; L2.
- 8, `data["paths"]` takes its mount: holds (READ, `result_errors.py:533-584` changes `path` and two keys alone).
- 9, the contract on producers: holds as a rule; its table lacks two producers (M2).
- 10, a driver's failure: does not hold in full (M1, M2, M3).
- 11, the command: holds. Its tests replace the root storage's method, which the face still calls (READ, `test_cli.py:113-127`).
- 12, two quarters: holds; L4.
- 13, the flag in the same statement: holds; L3.
- 14, one warning: holds. A pointer whose row is gone reads as not current, but a rebuild published meanwhile raises the redrive before any answer (READ, `search.py`, the two checks of the generation).

The six choices to confirm name their other sides, and each takes the side that is additive or cheaper to reverse.

## Acceptance criteria, countable as written

- `tests/base/test_index_passes.py`: countable; calls, kinds and absent strings.
- `tests/results/test_maintenance.py` and `test_indexing.py`: countable.
- `test_search.py`, `TestIndexOptions`: countable; rows, records and statements.
- The four files under the storage tests: countable; they lack the cases of M2 and M3.
- `tests/test_sync.py` and `tests/test_cli.py`: countable.
- None reads a clock, and each would fail before its code.

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, green at its end once M1 is answered.
- Dependencies: none unbuilt. Parts 3, 4, 6 and 9 share files, and the order is given.

## Scale and the production posture

- `search` gains no statement, and one `CASE` for each live generation, on 15,000 searches a day.
- The question of rights is once a pass, about 100 a day, in chunks of the membership budget (READ, `rights_reads.py:140-145`).
- The refused paths stop at 4,096. Drift records grow with the damage, as today, and the spec says so.
- No lock is added, and no read waits on a writer.

## Constitution and AGENTS.md checks

The part works on Mount and Entry and adds no sixth primitive. There is no numpy, no scale cap, no validating assertion and no clock. The new module gets its rung in `LAYERS`, and no comment is told to name a document.

## Premortem

1. The build binds the keyword, and landed tests fail in files the spec never named, one by waiting for an event that never comes: M1.
2. A caller reads a driver's text in a message, from a commit in doubt or a database that would not open: M2.
3. An embedder with a real tokenizer meets a text it will not count, and the caller's traceback quotes the file: M3.

## Findings, most severe first

1. **M1. Five landed doubles of the runners break, and the table does not name them** ([decision 10](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md#10-a-drivers-failure-in-a-pass-is-an-answer-with-the-drivers-text-in-words), [Tests](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md#tests)). `_maintenance()` binds `words_apart` on the runners it hands over. Five tests replace a runner by a function of the operation, the body and the answer alone (READ, `test_indexing.py:222`, `:646`, `:1653`, `:1684`; `test_statistics.py:616`). Called with the keyword, such a double raises `TypeError` (EXECUTED). At `:1684` the heartbeat task dies and the test waits on its event with no end (INFERRED). Consequence if built: a red suite the spec says is green. Closes with this row in the table of landed tests that must change: "| `test_indexing.py`, the doubles `labelled`, `writes_between_slices`, `stalled_write` and `landing`; `test_statistics.py`, the double `spied` | each takes `**kwargs` and hands it on, since a pass now calls its runners with `words_apart` |".
2. **M2. A driver's text still reaches a message by two roads, and is lost on two more** ([decisions 9 and 10](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md#9-what-a-passs-record-may-hold-is-a-contract-on-its-producer)). (a) A commit in doubt: `CommitInDoubt.context` is the driver's own text, and that branch of `classify_failure` returns before the driver's error is looked up and carries no data (READ, `commits.py:79`, `core.py:256-258`). "The driver error's type name" does not say what to do there. (b) First touch: every runner asks `ensure_ready` first, which classifies by itself. A pass on a storage never opened answered "First touch failed: file is not a database" (EXECUTED). For a mount below the root the storage above judges the rights, so the pass can be the first call its own storage gets (READ, `mounts.py:259-264`, `:418`). (c) The reclaim of kept answers builds its warning from another record's message alone, so the text is dropped for the system actor too (READ, `replays.py:436-440`), against "an operator loses nothing". (d) `_land` does the same with the state it stores for a refused rendering (READ, `maintenance.py:571-572`). Consequence if built: the outcome's sentence that a driver's words reach the system actor alone is false. Closes with these texts:
   - In decision 10, after its first bullet: "This holds in every branch. For a commit in doubt the type name and the text are those of the exception's cause, and the record gains `data["words"]`. `ensure_ready` gains the same keyword and hands it to `classify_failure`, so a first touch that fails inside a pass keeps the rule. A `StaleSnapshot` holds vfs's own words, which stay in the message."
   - In the table of decision 9: "| the reclaim of kept answers, `replays.py:438` | the warning copies `data["words"]` of the record it quotes |" and "| a refused landing, `maintenance.py:571` | the stored `render_detail` takes the message and, where there are any, the words after it, as today; no record of the pass carries it |".
   - In Tests, `test_a_drivers_text_reaches_the_system_actor_alone` gains the cases `[damaged_body]`, `[commit_in_doubt]`, `[first_touch]` and `[reclaim]`.
3. **M3. An embedder's own method can raise out of the pass and quote a file** ([decision 10](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md#10-a-drivers-failure-in-a-pass-is-an-answer-with-the-drivers-text-in-words)). `embed_page` calls the provider's `estimate_tokens` outside its handling, in `truncated_for` and `token_batched` (READ, `embed.py:172`, `:195-199`, and `embed_page`). An estimator that raised made `rebuild` raise `ValueError: disallowed special token in 'ZEBRA salary 90000'` (EXECUTED). The catch of decision 10 names driver errors and `OSError`, so it does not take this one. No provider that vfs ships raises there, but the protocol is public and a real tokenizer can. Consequence if built: a caller with no read of the file sees its text in a traceback. Closes with this bullet in decision 10: "What a provider raises while it counts tokens ends the page as its failure, as what `embed_documents` raises does. `embed_page` runs `truncated_for` and `token_batched` inside that handling. The step then stops with the warning of a stopped embedding, the type name in the message and the text in `words`." And this test in `test_embed.py`: "`test_an_estimator_that_raises_stops_the_step_and_is_an_answer`". Part 3 owns the embed step otherwise, so the change is these two calls.
4. **L1. A deleted file is named by its old live path, and a trash address would be judged wrongly** (decision 6). A drift record of a deleted file gave `/hr/pay.md` (EXECUTED). Its judgement is right there. `rungs_at` reads a trash path literally: `/.vfs/trash/hr/pay.md` answered `read_write` where `/hr/pay.md` answered `none` (EXECUTED). No record names a trash address today, but the contract is for later producers too. Fix text, under "Paths": "Each path is judged at `address_of(path).stored`, since `rungs_at` does not read a trash address as the file's own place. A file deleted before or during the pass is named by the live path it had, as the storage names it today."
5. **L2. The table read for deeper mounts is not named** (decision 7). After a close the table is empty, and `covering_local` hides nothing. Fix text: "The table read is the one that stands when the pass ends. Where it is empty, because the file system closed meanwhile, a successful answer names no path."
6. **L3. A keyword breaks the one double of `live_generations`** (decision 13). Fix text, in place of "`grep.py` imports them, so the tests that replace `grep_module.live_generations` still work": "`grep.py` imports them and passes `digits` by position, since the test that replaces `grep_module.live_generations` takes positional arguments alone."
7. **L4. The operators' page tells less than the price** (What the docs must say). Every index built before this part needs the rebuild, whatever its tokenizer, and a scheduled `refresh` is refused until then. Fix text, for step 9: "after an upgrade that changes the index's options, this release among them, run `fs.rebuild` once for each mount: until then `search` answers with a warning and `refresh` is refused."
8. **L5. The caller of a pass that names no authority is not said** (decision 1, step 6). Fix text: "The caller judged in decision 6 is `caller_for(authority, self._default_authority, op=verb)`, the one that step 2 judges, so a file system whose default is the system actor gets the whole answer."

## Checked and found clean

- The first paragraph, the outcome, the problem, the scope, what is reversed, and the pages named, each of which exists.
- What the code does today: both faces, the command, `search` reading no options, and the saved outputs against the text that cites them.
- The count of refused chunks stays the mount's, which tells a caller that hidden files were refused. The plan rules it.
- The reason a host can start no grammar worker holds no path, by its own contract (READ, `grammar.py:212-215`).
- `vfs.engine_error` holds codes and never text (READ, `failures.py`), and the refusal of a role or a schema at first touch carries no driver's text (READ, `schemas.py:156-174`).
- A `MountError` of step 2 can carry a driver's text, as `install_extensions` does today. It is the refusal of another question, and Out leaves those.
- The part is wide for one pull request, but its two outcomes share the pass and its words, and the plan made the cut.

## Disposition

2026-12-25, after round 1. The facts of M2, M3 and L1 were run again and saved in [where_outside_words_still_leave_a_pass](../probes/part-2/where_outside_words_still_leave_a_pass.py) ([output](../probes/part-2/where_outside_words_still_leave_a_pass_output.md)).

- **M1**: taken in the table of landed tests that must change, with the row as written. One row more was needed: the keyword of M2 on `ensure_ready` breaks two doubles of it that take no argument, `tests/support/storage_contract.py:4009` and `tests/base/test_mounts.py:975`. Both are named.
- **M2**: taken in decisions 9 and 10, Tests and Scope. (a) A commit in doubt gives the type name and the words of its cause. One departure: where it has no cause, as in the landed double of `test_trash.py`, they are those of the exception itself. (b) `ensure_ready` gains the keyword. (c) The reclaim copies `words`. (d) The stored `render_detail` keeps the words after the message, and the form `message (words)` is fixed. The four cases of the test are named, and `test_render.py` gains one test for (d).
- **M3**: taken in decision 10, Tests and Scope. One addition: the batches are made a list inside the handling, since a count that failed at a later batch left two coroutines unawaited (EXECUTED).
- **L1**: taken in decision 6 under "Paths", with a test.
- **L2**: taken in decision 7, with a test. The text adds that this holds for the system actor too.
- **L3**: taken in decision 13 as written.
- **L4**: taken in "What the docs must say", step 9, as written.
- **L5**: taken in decision 6, whose filter it governs, and not in decision 1, step 6, which points there; with a test.

## Round 2

Dated 2026-12-25, the last round. The amended text, whose SHA-256 begins `ebaa72e66a92`, was read whole from the working tree against round 1, its Disposition and the tree, by a fresh reader. The branch head has moved to `609f1f52`, and `src/` and `tests/` are as at `0b0dbfda` (EXECUTED, `git diff`). The box was 45 minutes and every step was reached. Three probes were run. (a) The saved probe [where_outside_words_still_leave_a_pass](../probes/part-2/where_outside_words_still_leave_a_pass.py) was run again and gave the same output. (b) On Postgres 16, a connection that the server refuses in the middle of a rebuild, stood in for by asyncpg's own `CannotConnectNowError`, was raised out of `rebuild` with the server's text, and the lease stayed held. (c) After `add_mount` and the question of rights, the storage of a mount below the root had been asked for its first touch 0 times; and `covering_local` answered `/kb` for a covered live path and for a covered trash path, and `None` after a close. The labels are those of the first paragraph.

- **M1: closed.** The five doubles are named. The two added doubles of `ensure_ready` are the right two, and no other is missing: the doubles in `test_replays.py`, `test_rights.py`, `test_trash.py`, `test_session_changes.py` and `test_session_folder_purge.py` are met through callers that pass no keyword, `_record_read` among them (READ).
- **M2: closed.** All four roads are in decisions 9 and 10 and in Tests. A pass can be the first call of its storage, as the text says (EXECUTED).
- **M3: closed.** The `try` covers both places where tokens are counted, and nothing else in the step calls the provider's estimator (READ, `embed.py`, `maintenance.py`).
- **L1, L2, L3, L4, L5: closed.** `address_of` gives the live place of a trash path (EXECUTED), and an empty table hides nothing by itself (EXECUTED), so decision 7 is right to say what is done then.

**The departures, judged.**

- **The words of a doubt with no cause are its own: sound.** `driver_origin` answers the exception itself where it wraps nothing, and the landed double in `test_trash.py` raises it with no cause (READ).
- **The batches are a list before the first request: sound.** It holds references to at most 4,096 rows already in memory.
- **`message (words)` in the stored `render_detail`: sound.** The column's cut still applies, and the landed test at `test_render.py:701` has a refusal with no words, so it stands (READ).
- **After a close no path is named, for the system actor too: sound.** It errs on the side that names nothing false, and only a pass that had already ended well meets it.
- **L5 is in decision 6 and not in step 6: sound.** Step 6 points there.

**The six questions, again on the amended text.** 1: every record is covered. One raised exception is not, and the text describes it too narrowly (L6). It quotes no file. 2: yes; the keyword defaults to false, so no other verb's answer changes. The lease is given back on every road the catch takes, and not where the server refuses the connection, as today (L6). 3: yes, and the price is now on the operators' page. 4: yes. 5: yes. 6: yes, for the reason of round 1.

**L6 (new, Low). A refused connection is raised at any point of a pass, and not at first touch alone** ([Scope, Out](../part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md#scope), decision 10, the outcome). The amendment says that first touch raises the driver's unwrapped error and that it is raised before any row is read. A pool that opens a connection later in the pass meets the same error. It is no `SQLAlchemyError` and no `OSError`, so the catch of decision 10 lets it out, and the release of the lease is refused with it (EXECUTED). It is what `storage.rebuild()` does today, its text names a server and never a file's text (INFERRED), and part 3 of the other half makes it a `SQLAlchemyError`, which this catch then takes. So it is a sentence to mend and no change of design. Fix texts:

- The last bullet of Out becomes: "A connection that the server refuses with the driver's own unwrapped error, at first touch or at any later point of a pass. It is raised unchanged, as for every verb today, unless first touch meets it as a refused privilege (READ, `engine.py:349-353`). The lease then stays held until its five minutes pass. Its text speaks of the connection and quotes no file. Part 3 of [the other half of spec 9](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) makes it a `SQLAlchemyError`, which the catch of decision 10 then answers. Whichever of the two lands second gives the new branch of `classify_failure` the keyword `words_apart`."
- In the outcome, "reach the system actor alone" becomes "reach the system actor alone in an answer".

Not reached: no code of the part was built, and the leak test's Postgres leg was not tried.

Disposition of round 2, on 2026-12-25: **L6** is taken in Scope, Out, and in the outcome, with both fix texts as written but for two things: the labels of their evidence are added, and the lease is said to stay held only where the pass already holds it, since first touch comes before the claim; decision 10 now names the one failure its catch leaves out, the docstrings and Not checked follow, and the fact was run again and saved in [what_a_connection_refused_mid_pass_does](../probes/part-2/what_a_connection_refused_mid_pass_does.py) ([output](../probes/part-2/what_a_connection_refused_mid_pass_does_output.md)), where a refused privilege in the middle of a pass is raised in the same way; no third round is held.

## Verdict

Not yet: M1, M2 and M3, on the draft whose SHA-256 begins `90c954e8e402`. The design is sound, no High stands, and each finding carries the text that closes it.

Round 2, 2026-12-25: Fit to build, on the draft whose SHA-256 begins `ebaa72e66a92`. M1, M2, M3 and L1 to L5 are closed. One Low, L6, stands and carries its fix text.
