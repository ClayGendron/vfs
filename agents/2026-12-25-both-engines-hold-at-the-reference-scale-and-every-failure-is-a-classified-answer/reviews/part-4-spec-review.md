# Spec review: a change of stored format says which side is older, and a store can be migrated

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 4](../part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md) as an uncommitted draft over `0b0dbfda`, SHA-256 beginning `e43034f91b3d`, whole, with [the plan](../plan.md) whole, [the format number and its digest](../../2026-12-06-the-schema-format-number-is-pinned-to-the-tables-it-names/spec.md) whole, story D2 of [the roadmap](../../../context/standards/roadmap.md), the lines on the format number in [the release plan](../../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md), the copy of the old schema record, and the tree at `0b0dbfda`. Six questions came with it, and no summary, no answer and no expected verdict. The saved outputs of the spec's four probes were read. The digest probe was run again under three values of `PYTHONHASHSEED`: it gave `05e169209ecc6c84` and `129e741dce8342c3` each time. A throwaway probe on SQLite made five damaged stores and mounted an older store with and without a posture; what it showed is in questions 2 and 3. A three-way merge of two edits of the two constants gave a conflict. No probe ran on Postgres for this review. The box was 45 minutes and every step was reached.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is one digest the same on every Python and SQLAlchemy?** On every leg CI runs, yes as far as reading shows; across the allowed range, not proven, and decision 4 covers it. CI runs Python 3.11 to 3.15 and installs with `uv sync` from a lock file that holds SQLAlchemy 2.0.52 alone (READ, `.github/workflows/test.yml:60`, `:72`, `uv.lock:4090`). The digest does not follow the hash seed (EXECUTED). The text is built by SQLAlchemy's compiler from names and types, and nothing in it reads the interpreter's version (INFERRED). No version from 2.0.46 to 2.0.51 was run. A respelling there would fail one test with words that say to set the digest alone, and would touch no store, since nothing in `src/` reads the digest.
2. **Does decision 9 miss a damaged store, and is `vfs_entries` the right table?** The table is right: a store's names are its rows, and a file with no row there can be reached by no path. Two stores are missed (EXECUTED, on the code of today, with decision 9 read over it). The first has its `vfs_meta` **table** gone, with the other single rows and the root, and one file left. It is served today, and decision 9 would still serve it, because the meta table is then new and the statement is never sent (L2). The second has every row of `vfs_entries` gone and two rows of `vfs_versions` left. It is served as a new store. No name is left to lose, so that is harmless, and L2 has it named. The unique violation caught the other three.
3. **Is the window between two steps acceptable, and is it plain?** It is acceptable. A store between two steps is whole, at a real format, and the number is true. A first touch then is refused, changes nothing and is not remembered, and the `migrate()` that its message names waits its turn and finds the work done. One transaction for the whole path would hold every table's lock for the sum of the steps. It is not plain enough: the text says it in one clause under Cost, and the page for a host does not say it (L3).
4. **Do the two sentences of decision 19 read as one advice?** No. With no path the message says "no migration leads from {found}, so re-provision the mount", and the added sentence says that only the system actor may migrate it. In 0.1.0 no step is registered, so every older root would answer that pair (L1).
5. **Does the kernel's different kind hold up?** Yes. The plan gives `corrupt` to a mount's store and gives the kernel's refusal the direction alone. The two readers branch on the kind: under another kind the behind writer would try its rows again a kind at a time, and a claim would answer plain `vfs.unavailable` and lose the message (READ, `src/vfs/kernel_store/store.py:884`, `src/vfs/mcp_servers/call.py:448`). The remedy differs too, since a kernel store holds no file. One thing does not hold: the new hint says that the message tells which side is older, and here it does not (L4).
6. **Is a written rule enough for the test of a step?** No. After 0.1.0 a step whose statements are wrong, or are two empty tuples, passes every test the spec names: `missing_steps` reads the numbers, and the shape test reads the fields. The migrated store then has the new number over tables of another shape, and the first statement that meets the difference fails (M1).

The standing questions. (a) A builder would guess at one small place, the retry around the proof of the database (L5). (b) Every citation of the tree that was checked holds, and so does each saved output against the text that cites it. (c) No contradiction with the plan or the release plan was found; the old record's home is a named departure. (d) and (e) are answered under their sections.

## Decisions, one line each

- 1, the digest on the line after the number: holds. EXECUTED: two edits that agree on 46 and differ in the digest conflict. The conflict stands on the digest's line, and the number's line merges to 46 without a word, so it is decision 4's message that tells the second branch to add one. It does.
- 2, the statements of `create_all`, sorted: holds, on the digest probe, run again.
- 3, computed by tests alone: holds.
- 4, the words of the failure: holds.
- 5, `COMMITTED_FORMAT_VERSION`: holds, and agrees with the release plan's second step.
- 6, one module: holds; `kernel_store/store.py` already imports from that package (READ).
- 7, `direction` and three messages: holds, on story D2, criterion 1.
- 8, a number that is no format is `corrupt`: holds, on the answers probe.
- 9, no store re-made over its files: holds for the case it names; L2 for the one beside it.
- 10, 11 and 12, a step is text for each engine: hold. No table declares a foreign key and no connection turns them on (READ, a search of `src/`), so a SQLite step may drop and rebuild a table inside its transaction with no cascade.
- 13, `EngineHost.migrate()`: holds, but for L5.
- 14, one transaction for each step: holds, on the step probe.
- 15, a bare commit: holds; it is the plan's rule for part 3.
- 16, a role that owns no table: holds, on the step probe.
- 17, first touch never migrates: holds.
- 18, a method and no verb: holds. A bare verb is a form [the naming page](../../../documentation/maintainers/how-we-name.md) allows where the action is the verb.
- 19, who may migrate: holds as a rule; L1 for its words.
- 20, the kind's hint: L4.
- 21, the kernel store: holds.
- 22, the page for a host: holds; L3 for two facts it lacks.
- 23, the rules of a change: M1.

## Acceptance criteria, countable as written

- `tests/models/test_rows.py` and `test_kernel_rows.py`: countable. Each compares a digest or counts digests.
- `tests/storage/database/test_migrations.py`: countable. It counts `CREATE` and `ALTER` statements, log records and steps, and reads columns and indexes. No test holds a registered step to the tables of a new store (M1).
- `tests/storage/database/test_engine.py`: countable. Each case is served or refused otherwise today (READ, the answers probe's output), so each fails before its code, but for `test_tables_made_empty_beforehand_are_provisioned`, which keeps today's behaviour and is meant to pass.
- `tests/storage/test_cancelled_call.py`, `tests/base/test_migrate.py`, `tests/kernel_store/test_store.py`: countable.
- `tests/test_version.py`: countable. `packaging` is already in the development group (READ, `pyproject.toml:96`).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end.
- Dependencies: part 2 of the plan, drafted in the plan and not built. The kinds and the moves it is relied on for are in the plan's table "What each part owns", in the same words (READ).

## Scale and the production posture

- A healthy first touch sends no statement more. A pass that writes the meta row sends one, bounded by `LIMIT 2`.
- `migrate()` rides on a release and is a person's act. No statement of its own grows with rows or with a batch, so a 10,000-file batch meets nothing new.
- A step's cost is per corpus, 10,000,000 rows or 100,000,000, and is left to the step that has it. None is registered.
- A step holds the first-touch point and its tables until its commit. The departure from "a read never waits" is named with its reason, and the reason holds: no build of either format is meant to be reading.

## Constitution and AGENTS.md checks

- Primitives: the part works on the store beneath a Mount and adds no sixth.
- No numpy, no designed scale cap, no fallback in Python, no `assert` that validates, no clock in a test.
- No comment or docstring is told to name a document.

## Premortem

1. The first change of a table after 0.1.0 ships a step that forgets an index or a default on one engine. Every test is green, and a deployment of 10,000,000 files is stamped with the new number over the wrong tables. M1.
2. A host reads "re-provision" and "only the system actor may migrate it" in one error, tries the second, is refused, and drops a store that an intermediate release could have carried. L1.
3. A host's start code mounts with `posture=`, so it can never reach the `migrate()` that the page tells it to call. L3.

## Findings, most severe first

1. **M1. A registered step is held to the tables of a new store by a sentence and by no test** (decision 23, Tests). Decision 22 promises that every store of a released format has a path to every later one. The tests check that a step exists, moves one and names both engines. None checks where it leads, so a wrong or empty step is green. Consequence if built: a migrated store carries the new number over other tables, on the one path that exists to keep a deployment's files. Closes with: a test that reads `MIGRATIONS` and compares, shown able to fail in this part. Fix text, as decision 24: "**The statements of every committed format are kept, and a test migrates each to the tables of a new store.** `tests/fixtures/stored_formats/<number>/sqlite.sql` and `postgresql.sql` hold what `create_statements` gives, in the order sent, for the default family with no schema. `uv run python -m tests.support.stored_formats <number>` writes them. From the committed format on, a folder stands for the committed number and for every later number below the current one: the release commit adds the first, and a bump adds the one it leaves. `test_every_committed_format_has_its_statements` fails naming the missing folder, by a function called for the tree and for `(45, 46, ())`. `test_every_committed_format_migrates_to_the_tables_of_a_new_store`, both engines, runs each folder's statements in an empty database, writes the meta row with that number, calls `migrate()`, and compares columns with their types, nullability and defaults, keys, unique and check constraints and indexes, by name and not by position, with those of a new store. Its comparison is a function, called also for a store whose `ix_vfs_entries_live_name` was dropped: after a step that makes the index again it finds no difference, and after a step of no statements it names the index. While `COMMITTED_FORMAT_VERSION` is `None` there is no folder. Reason: the shape of a released store cannot be read from the tree once the tables move." In decision 23, the rule on the change's own test then keeps its last clause alone: "The change brings a test that a file written before it is still served, on both engines."
2. **L1. An older root with no path is told to re-provision and to migrate in one message** (decision 19). Consequence if built: until a step is registered, every named caller of `migrate("/")` on an older root reads two opposite remedies. Fix text for the added sentence: "A store of an older format cannot judge a caller. Where the message names migrate(), only the system actor may call it: pass authority=Authority.system()." And in the tests: "`test_an_older_root_with_no_path_is_told_one_remedy`: the text says to re-provision, and speaks of `migrate()` only on the condition that the message names it."
3. **L2. A store that lost its meta table with its other single rows is still made again over its files** (decision 9). EXECUTED: it is served today, and the decision sends no statement where the pass made the table. Fix text, in place of "Where the insert succeeds over a table this pass did not make" and of "A store with a new meta table never sends the statement": "Wherever the pass's own insert of the meta row succeeds, a new meta table included, one statement more is sent before the commit. A new store sends it once in its life." In Cost: "No statement is added on a store that is healthy. A new store sends one more, beside 160 on SQLite and 128 on Postgres." In the tests, `test_a_store_without_its_meta_row_is_not_made_again_over_its_files` runs also with the meta table dropped; the refusal then leaves no meta table. Under "Left as it is": "A store whose `vfs_entries` holds no row, whatever other tables hold, is provisioned as a new one: no name is left to lose."
4. **L3. The page for a host lacks two facts that its order of work depends on** (decision 22). EXECUTED: `add_mount` of an older store with `posture=` raises `MountError`, since the posture is set on the store before it is mounted; without `posture` it succeeds. READ: a first touch on Postgres waits on the advisory lock with no limit (`src/vfs/storage/backends/database/core.py:299`), and between two steps it is refused. Fix text, two items under the order of work: "Mount an older store without `posture=`, migrate it, and set the posture afterwards: a posture is written to the store, and an older store refuses it." and "Start the new processes when every `migrate()` has returned. One started earlier waits while a step runs, for as long as the step takes on Postgres, and is refused as `store_older` between two steps. It has changed nothing, and its next call after the last step is served."
5. **L4. The new hint is false for a kernel store whose number is no format number** (decisions 20 and 21). That answer keeps the kind and has no direction, and the hint would say that the message tells which side is older. Fix text for the hint: "Do what the message says: upgrade vfs, or migrate, re-provision or drop what it names. A retry cannot help." And for the docstring of `ErrorKind`: "`data` holds `found` and `expected`, and `direction` where `found` is a format number."
6. **L5. The retry around the proof of the database, and the re-arm after a later failure, are left to guess** (decision 13). `_first_touch` runs its proof under `with_retry` today (READ, `engine.py:341`), and the decision puts only `_migration_step` there. Fix text: "`_prove_database` runs under `with_retry` too, once, before the first step. `_rearm()` is called when a step has committed, whether or not a later one fails."

## Checked and found clean

- READ: `engine.py:693`, `:706` to `:715`, `:729` and `:746`; `result_errors.py:369` to `:374`; `store.py:1031` to `:1043`; `base.py:1008` to `:1028`; `protocol.py:1177`; `test_rows.py:278`; `cursor_contract.py:154`; `test_versions.py:303`; `test_trash.py:3898`; and the number 45 at `rows.py:166` of the branch of pull request 140. Each says what the spec says.
- READ: after part 2 moves the text encoding, `src/` builds `vfs.unavailable.schema` in two places alone, the mount's first touch and the kernel's.
- READ: the tests at format 37 look for "re-provision the mount" in the message, and the words for an older store with no path keep it.
- READ: no test pins the hint that decision 20 changes.
- READ: the names the release plan expects of this part are the names the spec gives.
- A note: two rows in the kernel's meta table keep today's retryable answer. The spec speaks of the number alone there, and nothing but damage by hand makes a second row.
- A note: `migrate()` on a store whose meta table has no row succeeds with nothing done, and the next call then refuses the store as `corrupt`.
- The three departures from the source and the four earlier decisions reversed are each named with a reason. The five entries under "Choices to confirm" each take the additive side.

## Disposition

2026-12-25, after round 1.

- **M1**: taken in decision 24, decision 23, the outcome wanted, Tests, Scope and Cost. Every format from the committed one on is kept, and a test migrates each to the tables of a new store. A second test runs today, over the tree's own statements, and shows that the comparison names a dropped index after an empty step. Proved by a new probe, `probes/part-4/what_the_kept_statements_of_a_format_rebuild.py`, on SQLite and on Postgres 16. Departures from the fix text: one JSON file for each number in place of two SQL scripts, because a statement on Postgres holds a semicolon; the native vector family is kept too; the insert of the meta row is kept with the statements; the command takes no number; and the current number has a file as well, so `(45, 46, ())` names 45 and 46. A bump then writes its own file and never has to recover the statements of the format it left. Decision 6 now says that a step with an empty entry for an engine is a step, and one with no entry is not.
- **L1**: taken in decision 19 with the fix text, and in Tests as `test_an_older_root_with_no_path_is_told_one_remedy`.
- **L2**: taken in decision 9, Cost, Tests and "Left as it is" with the fix text. Added: the unique violation leaves without a commit too, since today it leaves an empty meta table behind. Proved on both engines by a new probe, `probes/part-4/what_the_count_of_names_refuses.py`.
- **L3**: taken in decision 22 with the fix text. The refused posture was run again in the same probe.
- **L4**: taken in decision 20 with the fix text for the hint and the docstring.
- **L5**: taken in decision 13 with the fix text, and in Tests with one test for the retried proof and one for a second step that fails.

## Round 2

Dated 2026-12-25, the last round, by a fresh reader that wrote neither the spec nor round 1. The amended text was read whole from the working tree, SHA-256 beginning `70568372d3b5`, against round 1, its Disposition, the plan's lines on part 4, and the saved outputs of the two new probes. The count probe, the kept-format probe and the digest probe were run again, on SQLite and on Postgres 16, and each gave its saved output word for word. Three throwaway probes were run: damage of several sorts put to the comparison of decision 24 on SQLite, the same with the fix of L6, and the lists that the command would write after a column is added with no bump. The box was 45 minutes and every step was reached. The labels are those of the first paragraph.

**The round-1 findings.**

- **M1: closed.** Decision 24 keeps each format and tests where its path leads. EXECUTED: the kept statements make a store with no difference from a new one on SQLite and on both Postgres families, and an empty step after a dropped index is named. `test_a_step_that_leads_to_other_tables_is_named` runs before there is any file, so the guard is shown able to fail in this part's own pull request. Three write-ins are left: L6, L7 and L8.
- **L1: closed.** The added sentence is conditional, and a message with no path names no `migrate()` (READ, decisions 7 and 19).
- **L2: closed.** EXECUTED on both engines: the store with its meta table dropped is refused by the count, and no meta table is left behind.
- **L3: closed.** Both facts are in decision 22. EXECUTED: the posture is refused and the plain mount succeeds.
- **L4: closed.** The hint and the docstring hold for a kernel store with no direction.
- **L5: closed.** The proof is under `with_retry`, `_rearm()` follows each committed step, and each has a test.

**The questions, on the amended text.**

1. One digest on every version: as round 1 found. It is not proven outside the locked version, and decision 4's words cover a respelling. The kept formats add no such risk, since the test compares what the database holds and not the text sent (READ).
2. The count of `vfs_entries`: the table is right, and both damaged stores that round 1 named are settled, one refused and one stated under "Left as it is".
3. The window between two steps: acceptable, and now plain in decision 22 and in Cost.
4. The two sentences: one advice.
5. The kernel's kind: the difference holds, and the hint is true of it.
6. A written rule for a step: no longer the only guard. With L6 and L7 taken, a step that leads to other tables fails a test on both engines. What a step does to the meaning of stored values is still held by the written rule and the change's own test, which is as far as a comparison of tables can go.

**The departures, judged.**

- **JSON in place of SQL scripts: sound.** EXECUTED: one statement in each Postgres list holds a semicolon.
- **The native family is kept too: sound.** Its one more index is on Postgres alone (EXECUTED, 77 against 76).
- **The insert of the meta row is kept: sound.** EXECUTED: a time under a `TypeDecorator` over `DateTime(timezone=True)`, the shape part 2's `UTCDateTime` is taken to have, is written as a literal by both dialects.
- **The command takes no number: sound as to the number, not as to the file** (L7).
- **The current number has a file too: sound.** Each bump writes its own, so nothing is recovered from history.
- **The unique violation leaves without a commit: sound.** The rows of a rival that won are read before that branch, so a race is still adopted (READ, `engine.py:725`).

**L6 (new, Low). On SQLite the comparison does not see a column's collation, a foreign key, a trigger, or a table left behind under another name** ([decision 24](../part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md#what-is-written-down)). The text lists collation "where the engine records them". SQLite records it in the table's own statement, and `pragma_table_xinfo` does not give it. EXECUTED: a store whose `vfs_entries.path` was made `COLLATE NOCASE` showed no difference, and neither did one with a foreign key, one with a trigger, or one with a table `old_entries`. A SQLite step often has to make a table again, which is where each of these is lost or left. Consequence if built: such a step is stamped with every test green. Fix text, after "and the range type.": "On SQLite it also reads what the pragma of the columns does not give: whether a table's statement holds `COLLATE`, each table's foreign keys, and the triggers. It takes every table whose name does not begin with `sqlite_`, and not those named `vfs` alone, so a table that a step left behind is named." EXECUTED: with the first three added, the stores with a collation, a foreign key and a trigger were named, and a new store showed no difference; no kept statement holds `COLLATE` on SQLite, `REFERENCES` or `TRIGGER`. The table left behind was not tried with the fix (INFERRED). And in the tests: "`test_the_comparison_names_each_sort_of_difference`, SQLite: a column made `COLLATE NOCASE`, a foreign key, a check, a trigger and a table left behind are each named."

**L7 (new, Low). The command can write over a released format** (decision 24). EXECUTED: with a column added and the number left alone, the lists differ and are still those of number 45, so the command would replace `45.json`. With the digest set alone as well, every test the part names is green, the number has not moved, and a released store is served with a column missing (INFERRED). Decision 23 forbids the edit in words. Fix text, for "The command.": "It refuses to write over a file that stands, and says: add one to SCHEMA_FORMAT_VERSION; where this format was never released, delete the file and run the command again." And in the tests: "`test_the_command_writes_over_no_kept_format`: with the folder in `tmp_path`, a second run fails and the file is unchanged."

**L8 (new, Low). The release's list of steps does not name the kept format** (Scope, Out). [Part 11 of the release plan](../../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md), decision 26, puts `COMMITTED_FORMAT_VERSION` in the release commit and says nothing of the file (READ, line 214). The commit is then red, which is safe, but the reader of the list is not told why. Fix text, at the end of the bullet on setting the constant: "Its decision 26 names the constant alone. `test_every_committed_format_has_its_statements` fails in the release commit until the file is there, and its message gives the command: uv run python -m tests.support.stored_formats."

**Notes.** The count of decision 9 belongs before `_adopt`, which sets the mount's identity on the host; the store is refused either way, since `_ready` is set later (READ, `engine.py:580`, `:1020`). The values of the kept meta row are not listed; any values that the table's checks allow serve, and the kept-format probe shows a set that is the same at each run.

Not reached: Postgres 15, 17, 18 and 19, which are not on this machine; the comparison on Postgres was not put to the damage of L6.

Disposition of round 2, on 2026-12-25: L6 is taken in decision 24, Tests and "Not checked" with the fix text, and proved by a new probe, `probes/part-4/what_the_comparison_of_two_stores_names.py`, on SQLite and on Postgres 16, the table left behind included; the departure is that triggers are read on Postgres too, where the same probe showed them missed, so the new test runs on both engines. L7 is taken in decision 24, decision 23 and Tests with the fix text, and the command is named as the function `write_kept_format`, so that the test can give it a folder. L8 is taken in Scope and in the message of the test, with the fix text; the sentence that the release plan's part 11 should carry is handed on, since that file is not changed here. Both notes are taken: decision 9 puts the count before `_adopt`, and decision 24 lists the values of the kept meta row. No third round is held.

## Verdict

Not yet: M1. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `e43034f91b3d`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`, SHA-256 beginning `70568372d3b5`: Fit to build. M1 and L1 to L5 are closed. L6, L7 and L8 are write-ins that carry their fix text.

2026-12-25, after round 2, with no review held of it: two sentences were added to the account of `migrate` under "Running the steps". Part 3's decision 14 claims a shared-memory database in `_first_touch`, and `migrate` proves the database without a first touch, so as written it made no claim. `migrate` now makes the same claim.
