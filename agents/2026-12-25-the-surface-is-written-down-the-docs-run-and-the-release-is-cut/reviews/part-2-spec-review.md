# Spec review: a readable row reports its owner and nothing shows an entry's id

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 2](../part-2-a-readable-row-reports-its-owner-and-nothing-shows-an-entrys-id.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `e837c3210f96`), with [the plan](../plan.md) whole, [part 5](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md) at its decisions 8, 9 and 11, parts 3, 4, 7 and 8 at the lines that name this part, [the source](../../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md) at its decisions 7 and 11 to 15 and its choices, story K9 of [the roadmap](../../../context/standards/roadmap.md), the four saved outputs under [the part's probes](../probes/part-2/), and the tree. No summary of the spec, no account of how it was written and no expected verdict was given. Four throwaway probes were run on in-memory SQLite, outside the repository: a replacing copy whose source, and then whose occupant, changes on every attempt (both refusals print a stored entry's 26-character id); one success and one second call of the eleven verbs and fronts the saved probe left out (no id in any of the 22 payloads); 24 lawful ids put through the quoting that decision 15 reuses (each one shell word that reads back as the id); and a generator that fails inside `write` (the exception is raised, nothing is stored). `tests/mcp/test_reply.py` was started over the writer's scratch copy and was stopped at ten minutes with no outcome, on a loaded machine; that says nothing about the product. The time box was 45 minutes. All thirteen steps were reached. Not done: no Rust was compiled, the writer's Postgres probe was read and not run again, and the whole suite was not run. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Does anything an agent receives still show an internal id?** Yes: two refusals of `copy` with `replace=True`. `topology.py:1142` says "a rival write changed <id> under the replacing copy" of the source, and `topology.py:1159` says it of the occupant. Both reach the caller as `vfs.conflict`, retryable (EXECUTED). This is H1. Nothing else was found. A search of every formatted string and every `data=` in `src/vfs` that names an id found those two, `topology.py:1072`, and the maintenance warnings of decision 13 (EXECUTED). `write`, `edit`, `search`, `traverse`, `exec`, `cli`, the edge verbs and the grant verbs showed none (EXECUTED). A rewind's refusals name a path and a reason, and the number in the name it moves a file aside to is a change row's and not an entry's (READ, `src/vfs/rewind.py:690-707`, `:916-919`). One road is not closed and was not reached: the engine's own words (L6).
2. **Can a caller below `read` learn an owner?** No road was found. Every builder shapes a row through `observe_for` or `bare_observation`, or through the walk's bare node, and none of them copies a field outside `LIST_FIELDS` (READ, `reads.py:352-356`, `:1166-1177`; `traverse.py:88`). A plain `observe` is called only where there is no view. A trash row takes the same path (READ, `listings.py:721`). A merge joins two rows answered to one caller. A row handed to a chained verb holds only what its holder put on it. The shell reads the mask, so a bare row prints `?`.
3. **Does code read `owner_id__1`, or rely on the smaller `wanted`?** No. The label appears nowhere in `src/vfs`. In `mappings_by_path`, `wanted` goes to `_entry_projection` alone; the guard and the row's mask take `fetched` (READ, `reads.py:221-232`). Decision 8 changes no result.
4. **Do decisions 14 to 17 name every place in the Rust?** All but one, and some tests. `crates/vfs-shell/src/machine/test.rs:63` takes `Reply::Stat` apart field by field with no `..`, so it does not compile once the reply gains a field, and Scope does not name it. The other matches end in `..`. Three Python tests that hold the tuples are not named either. L1.
5. **Can tests 12 and 13 be written as described?** Test 12 can, on SQLite, where its file runs, and it fails before the code. It covers one of three messages (H1). Test 13 can, but it passes on `dev`, because no verb shows an id except a copy that loses (L4).
6. **Is the owner always one shell word?** Yes. The 24 ids tried, `-`, `?`, `'-'`, quotes, a back-quote and `$HOME` among them, each read back as one shell word (EXECUTED for `%N`; decision 15's own line covers a lone `-`). White space other than the plain space is no part of a lawful id, nor is an empty text (EXECUTED). It is one word to a shell and not to `awk`, which splits a quoted id at its space. The spec claims no more than the first.

The five standing questions: (a) a builder would guess in the places of L1, L3 and L4, and nowhere that decides behaviour. (b) One fact is false, and a decision rests on it: H1. (c) Test 15 speaks of a refusal where part 5 raises (L5); nothing else contradicts the plan or a sibling. (d) Costs are multiplied and bounded. (e) Tests 4, 7, 11 and 13 pass before the code (L4); each counts, and none reads a clock.

## Decisions, one line each

- 1, no row carries `entry_id`: holds, on the plan's choice 1 and Article 3; the reversal of K9 is named.
- 2, the field and its place: holds (READ, `src/vfs/models/entry.py:602-603`, `:904-915`).
- 3, served by default: holds on both engines (READ, the two saved outputs).
- 4, at the `read` rung: holds.
- 5, `None` in the mask: holds.
- 6, a mutation's row has none: holds; the verbs that answer with a `Change` are ten and not nine (L2).
- 7, a row no stored entry backs: holds.
- 8, each column once: holds.
- 9, the merge and the mount point: holds.
- 10, the wire: holds.
- 11, the refusal is part 5's: holds (READ, part 5's decision 8).
- 12, the conflict names nothing: the rule is right, on `result_errors.py:475-480`; it reaches one message of three (H1).
- 13, four places keep the id: false as counted (H1).
- 14, one value of three cases: holds; an exhaustive match is not named (L1).
- 15, the words: hold.
- 16, the line of `ls -l`: holds; two older assertions stop meaning anything (L3).
- 17, `%U`: holds; one sentence of the page would stay false (L3).

## Acceptance criteria, countable as written

- Tests 1 to 5: countable. Test 4 passes on `dev`, and says so.
- Tests 6 to 11: countable. Test 11 counts statements.
- Test 12: countable; one message of three (H1).
- Test 13: countable once the list of verbs is settled (L4).
- Tests 14 and 15: countable; test 15 names the wrong form of failure (L5).
- Tests 16 to 22: countable; the lists of tests that change are short (L1).

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end, across Python and three crates.
- Dependencies: parts 4 and 5 of the plan, both written and unbuilt, named so. Part 5's decisions 8 and 11 state the shapes relied on, but for L5.

## Scale and the production posture

- One stored column in a select list already sent, per verb call: 150,000 a day, no statement added (READ, the saved counts on both engines). A judged read selected it already.
- A 10,000-path `stat` is three statements with or without it, chunked by the membership budget.
- The write path, the index passes and the locks are untouched, so no read waits on anything new.
- The shell holds at most a page of 1,000 owners, and a reversed listing counts what it holds. The queue of `ls -lR` does not count its names today and will not count its owners: a profile that exists, and a note.

## Constitution and CLAUDE.md checks

Entry and Mount are read, and no primitive is added. Article 3 is served better by decision 1 than by K9 as worded. No numpy, no designed cap, no `assert` that validates, no clock in a test, and no document named in a comment. The two wire functions on `Owner` keep the rule in one place.

## Premortem

1. An agent runs `cp` over a busy file, loses four times and is shown a 26-character key, after a release that said none is shown. H1.
2. The build meets a compile error and red tests outside its list. They are loud and cheap. L1.
3. An assertion that `..` never shows open rights goes on passing whatever is printed. L3.

## Findings, most severe first

1. **H1. Two more refusals of `copy` show an entry's id** ([What the code does today](../part-2-a-readable-row-reports-its-owner-and-nothing-shows-an-entrys-id.md#what-the-code-does-today), decisions 12 and 13, test 12, Scope). The spec says that one refusal shows an id and changes one message. A replacing copy raises the same signal at `src/vfs/storage/backends/database/topology.py:1142`, for the source, and at `:1159`, for the occupant, each with the id in it. EXECUTED: with the row's version bumped before each guarded read, `copy(replace=True)` answers `vfs.conflict`, retryable, "Conflict: copy kept losing to concurrent changes: a rival write changed <26 characters> under the replacing copy", in both cases after four attempts. Consequence if built: the outcome, the title and the plan's row for this part are false, for the form of copy that meets a rival most often, and tests 12 and 13 stay green. What the design should be: the rule of decision 12 applied to all three. Fix text:
   - In "What the code does today", in place of "One refusal of a served verb shows an internal id": "Three refusals of `copy` show an internal id, and all are `vfs.conflict`, retryable, after four attempts. A copy to a new path ends 'a rival write changed <26 characters> under the copy' (`topology.py:1072`). A copy with `replace=True` ends 'a rival write changed <26 characters> under the replacing copy', with the source's id (`topology.py:1142`) or the occupant's (`topology.py:1159`)." "The one message that shows an internal id is" in The problem becomes "The three messages that show an internal id are".
   - In decision 12, its first bullet gains: "The two messages of a replacing copy, at `topology.py:1142` and `topology.py:1159`, become `a rival write changed the source under the replacing copy` and `a rival write changed the destination under the replacing copy`. The caller named both files, so neither word tells it anything new."
   - Test 12 becomes three cases of one test: "The second and third cases wrap `topology._read_guarded_body` in the same way over a `copy(replace=True)`. One bumps the source before each call. The other holds two files of one body and bumps the occupant before each second call. Each asserts its own sentence, no stored id and neither path."
   - In Scope, "`topology.py`: one message" becomes "three messages".

2. **L1. The lists of what changes miss one source file and three tests** (decision 14, Scope, "Existing tests that change"). `crates/vfs-shell/src/machine/test.rs:63` names every field of `Reply::Stat` and has no `..`. `tests/shell/test_file_times.py:44` unpacks a six-part reply. `tests/shell/test_host.py::test_stat_and_list_replies_carry_the_bit` compares whole child tuples and the tail `[4:]` of a stat (READ). The third case of test 22's own test, the unknown kind `symlink`, is a tuple of the old length, so it would fail for its length and not for its kind. Consequence if built: a compile error and red tests the build did not expect. Fix text, in Scope: "`machine/test.rs`, whose `FileFacts` match takes `owner: _`". Fix text, under the existing tests: "`tests/shell/test_file_times.py::test_a_stat_answers_with_its_time_in_microseconds` and `tests/shell/test_host.py::test_stat_and_list_replies_carry_the_bit` take the new last element, and the `symlink` case of `test_shell_machine_rejects_short_or_unknown_reply_shapes` gains it, so that it still fails for its kind. `crates/vfs-shell/tests/listing_pages.rs` builds one `Entry`, which gains `owner`."

3. **L2. Ten verbs answer with a `Change`, not nine** (decision 6, test 8). `accept_body` does too (EXECUTED, `ANSWERS`). Fix text, in decision 6: "the ten verbs that answer with one, `accept_body` among them". Fix text, in test 8: add `accept_body` to the list.

4. **L3. Two assertions go empty and one sentence stays false** (decisions 16 and 17, What the docs must say). `tests/shell/test_refusal_words.py:816` and `crates/vfs-shell/tests/file_operands.rs` assert that `drwxrwxrwx directory ..` is not printed. With an owner between the two words, that text can never be printed, so both pass whatever `ls` does. And `documentation/reference/shell.md:177` says "No other time and no owner is carried", which the listed edits leave in place, as does the module comment of `inspect.rs:10-12`. Fix text, under the existing tests: "The two assertions that `drwxrwxrwx directory ..` is absent become assertions that no line begins with `drwxrwxrwx directory` and ends with ` ..`." Fix text, for line 177: "The sentence 'No other time and no owner is carried, so ...' becomes 'No other time, no numeric id and no group is carried, so `%x`, `%z`, `%u`, `%G` and the other sequences are refused.' The module comment of `inspect.rs` says the same."

5. **L4. Some tests pass before the code, and test 13 does not settle its verbs** (Tests). The section says that each test fails before the code. Tests 4, 7, 11 and 13 pass on `dev`: there is no owner to leak, an unknown column changes no count, and no plain refusal holds an id (EXECUTED for test 13's verbs). Test 13 takes "each verb of `AGENT_OPS` that the storage serves", which leaves out `exec`, while "Not checked" says it covers every one. On `dev`, `traverse` from a missing path and `grants` of one answer success, so neither is a refusal (EXECUTED). Fix text, for the section's first line: "Each is written first. Tests 4, 7, 11 and 13 hold what is already so and pass before the code; every other fails before it." Fix text, for test 13: "It covers all 23 verbs of `AGENT_OPS`, `exec` included, through a file system. Where a missing path is no refusal, as for `traverse` and `grants`, the refused call passes an argument of the wrong type."

6. **L5. Test 15 speaks of a refusal's kind where there is none** (test 15). Part 5's decision 11 lets the error of a caller's own generator out of `write`, as today (READ; EXECUTED on `dev` with another bad value: `ValidationError` is raised by the router and by a storage, and nothing is stored). Fix text, in place of the test's last sentence: "The `pydantic.ValidationError` that the generator raises comes out of `write`, as part 5's decision 11 states; the test asserts that it names `entry_id`."

7. **L6. The engine's own words are a road that decision 13 does not mention** (decision 13). An unforeseen statement failure puts the driver's text in the message (READ, `core.py:263-275`), and asyncpg appends a `DETAIL` line that names the key of a broken constraint (READ, `asyncpg/exceptions/_base.py:168-175`). An id there would be written as a uuid, which test 13's search for the 26-character form would not see. No call that reaches it was found (INFERRED). Fix text, at the end of decision 13: "A failure vfs did not foresee answers with the engine's own words. On Postgres those may name the key of a broken constraint, an entry's id among them, written as a uuid. No verb is known to reach one, and this part does not change it."

## Checked and found clean

- Every other `path:line` that was opened is as the spec says: `entry.py:174`, `reads.py:116`, `:139`, `:231-232` and `:352`, `test_reads.py:297`, `rights.py:228`, `result_errors.py:475-480`, `writes.py:410` and `:787`, `inspect.rs:61`, `edges.py:654-661`, `segments.py:269-287`, `retention.py:212-214` and `ops.py:286`.
- The saved outputs hold what the text cites from them, on both engines.
- The doubled column, its cause and its cure.
- The WebAssembly wire, the binding, the memory host and `glob.rs`: each place that builds a reply or a child is named.
- The test in `rest_programs.rs` that refuses `%U` is of `date`, and does not change.
- Both manual edits agree with `the_manuals_of_stat_and_ls_name_what_the_programs_serve`, so long as `%U` stands before the first full stop.
- The seven choices to confirm. Each names its options and its reason. Choice 2 says plainly which direction is hard to reverse, and follows the plan's rung.
- Parts 3 and 8 state the owner column and the glossary entry as this part does.

## Disposition

2026-12-25, after round 1. Every finding was checked in the tree first, and none was wrong. The new probe is [`what_a_replacing_copy_and_the_other_verbs_show.py`](../probes/part-2/what_a_replacing_copy_and_the_other_verbs_show.py), with [its output](../probes/part-2/what_a_replacing_copy_and_the_other_verbs_show_output.md).

- **H1**: taken in "What the code does today", The problem, decision 12, test 12, Scope and choice 5: three messages show an id and all three change, with the sentences the finding gives. The three refusals were reproduced on SQLite and on Postgres 16.16, and the three new sentences were read back from a scratch copy, on SQLite, with no id in the payload. Test 12 has three cases, each red on `dev`.
- **L1**: taken in decision 14, Scope, test 22 and the list of existing tests. A fourth Python test was found and is named beside the two of the finding: `tests/shell/test_listing_pages.py::test_a_page_answers_with_the_key_of_the_next`, which compares whole child tuples.
- **L2**: taken in decision 6 and test 8, which name `accept_body` and speak of ten verbs.
- **L3**: taken in the list of existing tests and in "What the docs must say", with the words the finding gives. The module comment of `inspect.rs` also names `%U` among the served sequences.
- **L4**: taken in the first line of Tests and in test 13, and widened. Tests 14 and 15 pass before this part's code too, once part 5 has landed, and tests 5 and 10 are red only between two decisions; the text says so. Test 13 covers the 23 verbs, `exec` included. `grant` and `revoke` of a missing path are no refusals either, so they take the wrong type as `traverse` and `grants` do. The probe makes all 46 calls, and none shows an id on either engine.
- **L5**: taken in test 15, with the sentence the finding gives.
- **L6**: taken at the end of decision 13, with the finding's sentence. Test 13 also searches for the uuid form.

## Round 2

Dated 2026-12-25, the last round. A fresh reader read the amended text whole from the working tree (SHA-256 beginning `811b83d16445`), against round 1, its Disposition, the plan, part 5 at its decisions 8, 9 and 11, and the tree, which holds no change under `src/`, `crates/` or `tests/` since `0b0dbfda`. Probes, all on in-memory SQLite: the new probe run again, over the checkout's three copies and over its scratch copy with the three new messages; one `delete` and seven lines of `cli` searched for every stored id, over a listing, a move, a copy, a refusal, `stat` and the trash (no id in any payload); the writer's scratch copy that serves the owner, under one test of the replay codec and six whole test files; and an answer kept for a `request_key` before the field, read back after it. Not done: no Rust was compiled, Postgres was not run and its saved output was read, and the whole suite was not run. The labels are those of the first paragraph. The time box was 45 minutes and every step was reached.

**The questions, answered on the amended text.**

1. **Does anything still show an internal id?** Nothing was found. The three messages are the only formatted strings in `src/vfs/storage` that put an entry's id in an agent's refusal (EXECUTED, a search of each f-string, each `raise StaleSnapshot` and each `miss=`). With the new words, the three copies and the 46 calls show none (EXECUTED). `exec`, the edge verbs and the grant verbs are among the 46. A page's key, `next_after`, is a path. Rewind was answered in round 1, and its code is unchanged.
2. **Can a caller below `read` learn an owner?** No road was found, and the amendment opened none. `Unshown` is the default of the new type. `_owner_of` reads the mask, so a bare row prints `?` (READ).
3. **Does decision 8 change a result?** No. `wanted` goes to `_entry_projection` alone (READ, `reads.py:221-232`).
4. **Is every place in the Rust named?** Yes, by reading. `machine/test.rs:63` was the one match missing, and it is named. The matches in `redirect.rs`, `glob.rs`, `builtins/mod.rs`, `nav.rs` and `files/mod.rs` end in `..`. The builders are the binding, the wire, the memory host, `glob.rs` and two test files, all named (READ).
5. **Can tests 12 and 13 be written as described?** Yes. The probe is both of them, but for the assertions. All three cases of test 12 are red on `dev`, with four attempts each (EXECUTED). Test 13 passes on `dev`, and the text now says so. Both stand in a file that runs on SQLite; the same calls were made on Postgres 16.16 by the saved probe (READ).
6. **Is the owner always one shell word?** Yes, as round 1 found; the rule did not change. The first character `~`, a lone `-` and a `?` are each quoted (READ, `inspect.rs:430-446`, and decision 15's own line).

**Round 1's findings.**

- **H1: closed.** The three messages, decision 12, The problem, test 12 and Scope agree with each other and with the tree. The new sentences were read back word for word, retryable, with no id and no path (EXECUTED).
- **L1: closed as worded.** The Rust match, the four Python tests and `listing_pages.rs` are named. One more Python test was found, which is L7 below.
- **L2: closed.** Ten verbs, `accept_body` among them, in decision 6 and in test 8.
- **L3: closed.** The new form of the two assertions can fail, and line 177 of the shell page and the module comment are corrected.
- **L4: closed.** The first line of Tests says which tests pass before the code and why.
- **L5: closed.** Test 15 says what part 5's decision 11 says.
- **L6: closed.** asyncpg does append the `DETAIL` line (EXECUTED, its source printed), and the text says that no verb is known to reach one.

**The departures, judged.** The fourth Python test, `test_a_page_answers_with_the_key_of_the_next`, does compare whole child tuples, so naming it is right. Giving `grant` and `revoke` a path of the wrong type, as `traverse` and `grants` get, is right: all four then refuse with `vfs.invalid` (READ, the saved output). "The source" and "the destination" in a replacing copy name what the caller named itself, and break no contract of the message.

**L7 (new, Low). One more existing test goes red, and it asks a question the text does not answer** ("Existing tests that change", Cost). It is allowed here because the amendment rewrote that list. `tests/storage/database/test_replays.py::test_the_codec_has_a_rule_for_every_field_an_answer_can_carry` holds a rule for each field of each row, and says it breaks "until the codec is read for it". EXECUTED over the scratch copy: it fails, with `owner_id` missing from six row types. The codec keeps the answer of a call sent with a `request_key`, and its layout has a number, `_FORMAT`, 4 (READ, `src/vfs/storage/backends/database/replays.py:92-93`). A builder would have to guess whether that number moves. It should not. An answer kept before the field reads back after it, with no owner and the name out of the mask (EXECUTED). A moved number would make every such answer read as damaged, and its caller would be told not to send the call again. The kept answer writes its nulls, so each row of it grows by 16 bytes before compression (EXECUTED), which "Per file write: nothing" leaves out. No other surprise was found: 481 tests of `test_result_laws.py`, `test_results.py`, `test_render.py` and `test_versions.py` under `tests/results/`, `tests/models/test_rows.py` and `tests/test_call_log_text.py` passed over the same copy. Fix text, in three places:

- Under "Existing tests that change", a new item: "`tests/storage/database/test_replays.py::test_the_codec_has_a_rule_for_every_field_an_answer_can_carry` goes red over the scratch copy. Its `_ENTRY_ROW_RULES` gains `"owner_id": "text"`. `_FORMAT` in `replays.py` stays 4: an answer kept before this part reads back with no owner and the name out of its mask, and a new number would make each such answer read as damaged. A new test beside it, `test_an_answer_kept_before_the_owner_reads_back`, takes the encoded answer of a `write` with one row, removes the row's `owner_id` key, and decodes it to an equal answer."
- In Cost, "Per file write: nothing. No statement of a write changes." becomes "Per file write: no statement changes. The answer kept for a call sent with a `request_key` holds its nulls, so each row of it grows by 16 bytes before compression, 160 KB for a batch of 10,000 files."
- In Not checked, "Tests 1 and 3 above went red as expected." gains "So does the test of the replay codec named above, found in the second review."

A note, with no fix for this part: the plan still says that one refusal prints an entry's id (`plan.md`, "What the tree holds on dev"). There are three. The plan's rule for this part is unchanged, so nothing is decided on the old count.

Disposition of round 2, on 2026-12-25: **L7** is taken, with the finding's text, in Cost, in Not checked and in Tests, where the amended test and the new one are numbered 23 and 24 instead of standing in the list of existing tests; the rule that `_FORMAT` stays 4 is written as decision 18 and named in Scope, so that it is decided and not only tested; each fact was run again ([probe](../probes/part-2/what_a_kept_answer_does_with_the_owner.py), [output](../probes/part-2/what_a_kept_answer_does_with_the_owner_output.md)); the note on the plan's count of refusals is handed to the plan; no third round is held.

## Verdict

Not yet: H1. Two refusals of a replacing copy still show an entry's id. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `e837c3210f96`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`, SHA-256 beginning `811b83d16445`: Fit to build. H1 and L1 to L6 are closed. L7 is a write-in and its fix text stands as given.
