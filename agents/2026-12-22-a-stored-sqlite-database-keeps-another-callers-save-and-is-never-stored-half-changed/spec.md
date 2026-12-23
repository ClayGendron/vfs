# A stored SQLite database keeps another caller's save, and is never stored half-changed

A draft, written on 2026-12-22. It is not reviewed, and nothing is built. It was checked against `fd0e5b39`. It rests on spec 6, the work directory [a program runs inside vfs as its caller](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), which is on the branch `claude/bold-franklin-fj76za` and not on `dev`. It is the other side of choice 8 of that plan: the cure inside vfs. EXECUTED marks a fact that was run, by the source named beside it; READ marks one read in the cited file. "The probe" is [this directory's own](probes/what_sqlite_asks_of_its_two_files_and_what_the_rule_does.txt), which runs `bun`, `sqlite3` and Python over `CallerFiles` as built and over a prototype of the rule below.

## The outcome wanted

A program that changes a stored SQLite database needs no pragma to be safe. Where its save is refused because another caller saved first, the other caller's rows stay, whoever opens the database next. Where a program ends inside a transaction, the stored database is as it was before that transaction, and the run carries a warning.

## Builds on

- [Part 4](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) of spec 6, built on the branch: a file is held in memory and saved whole at a `sync` or a close, held to the version the run saw (`src/vfs/programs/caller_files.py:577`, `:587`, `:1126`).
- Parts 6, 9 and 11 of spec 6, built on the branch: the words `sqlite3`, `python3` and `bun`, and the pages and tests that guard the harm today.

## Terms

- **`X` and its journal**: `X` is a stored database, and `X-journal` the file SQLite makes beside it. The journal holds the old pages of `X` for as long as a transaction is unfinished. SQLite deletes it, empties it or blanks its first bytes to say that the transaction is over.
- **A hot journal**: one that SQLite finds at an open and takes as a sign of a crash. It writes the old pages back into `X`.
- **The magic**: the eight bytes `d9d505f920a163d7`, with which a journal that can be played back begins. SQLite writes them before it changes `X`.
- **A spill**: SQLite writes changed pages into `X` before the commit, because they no longer fit in its cache.

## What the code does today

- **A refused save leaves a hot journal.** `CallerFiles` stores the journal like any file. The commit saves `X`, and where another caller saved first the save is refused. The journal stays, and the next run that opens the database, even to read it, plays it back over the other caller's save, with status 0 and no warning (EXECUTED: H1 of [the code review of part 11](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/code-reviews/part-11-code-review.md) for `bun` and `sqlite3`, H1 of [the code review of part 9](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/code-reviews/part-9-code-review.md) for Python and pandas, and the probe for all three).
- **The same can happen inside one run.** A script that caught the refusal and opened the database again, up to three times, stored its own row and erased the other caller's. It ended with status 0 and the warning of the first refusal alone (EXECUTED, the probe).
- **A run that is stopped leaves the same journal, and no sign of it at all.** Where a run ends at its deadline or at a budget after the `sync` of its journal and before its save, and another caller saved in between, the journal stands with the magic beside the other caller's database. No save was refused, so the run carries no warning (EXECUTED, [the probe of a stopped run](probes/what_a_run_stopped_between_its_journal_and_its_save_leaves.txt), over `CallerFiles` with no program). It is the journal that the refused save leaves, and the next open plays that one back.
- **A hot journal is also what repairs a database.** A `bun` program that ended inside a large transaction had its spilled pages saved at the close, and the next open put them right from the journal (EXECUTED, round 2 of the review of part 11, H2, and the probe). Deleting that journal lost the database (EXECUTED, the same review, H3).
- **The guard is a page and two pragmas.** `documentation/reference/programs.md:215-231`, "A Stored Database", asks every program that writes a database to run `pragma journal_mode=memory` and `pragma cache_spill=off` first. The first alone stores a corrupt database in the case of H2. The pragmas bind only the program that runs them.
- **Two tests hold the harm as it stands**: `test_without_the_pragma_a_read_erases_another_callers_save_of_a_database` (`tests/programs/test_javascript_runs.py:506`) and `test_without_the_pragmas_read_sql_erases_another_callers_save` (`tests/programs/test_python_runs.py:306`). Each says that the page's warning can go when it goes red.
- **The journal costs verbs.** One row added took 16 verb calls by `bun`, 32 by `sqlite3` and 26 by Python (EXECUTED, the probe), and each transaction leaves a journal in the trash (`tests/programs/test_javascript_runs.py:453`).

## The problem

A caller loses rows that were saved, and nothing tells anyone to look: the run that erases them may only have read. The erased save is recorded under that reader's name. A page cannot prevent it, since one program that did not follow the page harms every caller who opens the database after it. The old text is in the versions, for whoever thinks to look.

## What the probe settles

The note in the review of part 11 left one reading to be proved: that a `sync` of `X` means a commit, and never a spill. It holds in each case run (EXECUTED, the probe):

- `bun`, `sqlite3` and Python each ask for a journal `sync`, then the writes of `X`, then one `sync` of `X`, and then remove the journal.
- With a table of 60,000 rows changed in one transaction, SQLite wrote to `X` over a thousand times before the commit and asked for no `sync` of it until the last write was done.
- A transaction that spilled and was rolled back asked for one `sync` of `X` too, after the old pages were back in it. What was saved was the bytes from before.
- A program that threw, or called `os._exit`, inside that transaction closed `X` first and the journal after it, with no `sync` of `X`.
- In each of these the journal began with the magic from before the first write of `X` until the transaction was over.

## Decisions

The rule is two halves, and neither may land alone. The first without the second stores the half-changed file of H2.

1. **A journal that a run makes beside a database it is writing is held in memory and never stored.** It is a file named `X-journal`, not there when it is opened, opened to write while the run has `X` open to write. Its `sync` and its close answer success and call no verb. The run's own later calls read it, ask after it and remove it as any body it holds. Reason: no other run can then find it, so none can play it back.
2. **`X` is not saved at a close while its journal begins with the magic.** The body is dropped, and the stored file is as it was. Reason: a journal in that state says that the transaction in `X` was not finished. A `sync` of `X` saves it as today, since that is the commit.
3. **The test of a journal is its first eight bytes, and not its name alone.** A body that is empty, or begins with eight zero bytes or with the magic, is a journal and is held. Any other is a file like any other, and is saved at its `sync` or close. Reason: a program that is not SQLite may write `notes` and `notes-journal`, and must lose neither. The prototype stored both (EXECUTED, the probe). An empty journal and one of zeros are how `journal_mode=truncate` and `persist` say that a transaction is over, so `X` is saved beside them (EXECUTED, the probe).
4. **A held journal goes with the last handle that writes `X`**, where it begins with the magic or is itself closed. One that is still open and does not begin with the magic becomes a file like any other. Reason: the journal is the undo of the body held in memory. Once that body is gone, `X` is what is stored, perhaps by another caller, and the journal must not be played over it. With this the script that tries again in one run keeps both rows (EXECUTED, the probe).
5. **A save that decision 2 withholds leaves one warning at `X`**, of the kind `vfs.cancelled`: "the file was not saved, because the program ended inside a transaction of SQLite". The close answers `ECANCELED`. Where a save of the same body was already refused, the refusal's own warning stands and no second is added. A transaction that wrote nothing into `X` leaves none, since nothing of the file was held back. Reason: `bun` and `os._exit` can end with status 0 there, and the warning is the only sign.
6. **Two constants name the format**, the suffix and the magic, in `src/vfs/programs/caller_files.py`, with a docstring that says SQLite's file format documents both. Reason: it is the one place where vfs knows a file format, and it should be found in one place.
7. **The bytes of a held journal count in `hold_bytes`**, until the journal is removed or goes with `X`. Reason: they are held as any unsaved body is, and an open journal counts there today.
8. **The same rule serves every program**, whether `sqlite3`, `bun:sqlite`, Python's `sqlite3` or pandas. Nothing reads which program runs.

## Two smaller rules, and why neither is enough

Each acts where a save of `X` is refused, so neither sees a run that was stopped before its save.

1. **A warning alone**: where a save of `X` is refused and the run made `X-journal`, one more warning says that the journal stands and would undo the other save. It tells the caller whose save was refused, and not the next reader, who does the harm.
2. **The journal deleted at the refusal**, at the version the run stored. It ends the harm of a refused save alone.

The rule above covers both ways in, since its first half never stores the journal, however the run ends (READ, decision 1).

## What the rule does not cover

- **A journal stored before the rule**, by an earlier release, an upload or a copy. It stands in the store, so it is not one the run made, and SQLite plays it back as today. The page keeps its paragraph on a journal that already stands.
- **`journal_mode=wal`.** None of the three programs has it today: each answered `delete` to the request (EXECUTED, the probe). A later build of SQLite that had it would write `X-wal`, which this rule stores as an ordinary file.
- **Python's lock, the folder `t.db.lock`.** A run stopped inside a transaction leaves it, and later Python runs answer "database is locked" (EXECUTED, M1 of the review of part 9). It stood in the probe after `os._exit`, with the rule and without it.
- **One transaction over two databases.** SQLite binds the two by a third file, named like `t.db-mj929515962`, which is stored and removed as today. Such a commit was whole in the probe. Each database is saved by its own `write`, so one can be saved and the other refused, as today.
- **A read that asks for `immutable=1`** reads no journal. Under the rule there is none to miss, but for one stored before it.

## The other cure

SQLite is part of the programs, so wasiverse can build it with `journal_mode=memory` and `cache_spill=off` as its defaults. Ask 8 of [the plan](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md) asks for it. Both settings are needed.

Both cures may be wanted. The defaults cover every host of wasiverse, and end the cost of a journal that is written and thrown away. They can be undone by one pragma in a program, and a large transaction must then fit in the program's own memory. The rule cannot be undone by a program, holds for a stored WebAssembly module that brings its own SQLite, and does not wait on a release. With both in place the rule has nothing to do in most runs and costs nothing.

## Cost

- **Per file call**: one lookup of a name in the run's own table at an open to write, a `sync` and a close. No verb, no statement and no lock is added.
- **Per transaction**: 4 verb calls fewer for one row, from 16 to 12 by `bun`, 32 to 28 by `sqlite3` and 26 to 22 by Python, and 12 fewer for a large change that spilled, from 34 to 22 (EXECUTED, the probe). Nothing goes to the trash.
- **Memory**: the journal is at most about the size of the pages changed, held under the run's `hold_bytes`. A change of every row holds the database twice, as it does today while the journal is open.

## Left as it is

A database is still saved whole at each commit, and a refused save is still "disk I/O error". The two pragmas go on working for a program that runs them.

## Tests

In `tests/programs/test_caller_files_writes.py`, over the provider with no program:

- A journal made beside a file open to write calls no `write` and no `delete`, is read back, answers `stat`, and is gone after `remove`.
- A close of `X` while the journal begins with the magic calls no `write`, answers `ECANCELED` and leaves one warning; a `sync` of `X` in the same state saves it.
- A journal that is empty, or begins with zeros, withholds nothing.
- `notes` and `notes-journal`, both text, are both stored, whichever is closed first.
- A journal that is there when the run opens it is served as it is today.
- The last close of `X` forgets the journal, and a second open of `X` finds none.
- The bytes of a held journal are counted, and given back when it goes.

On the real programs:

- `test_without_the_pragma_a_read_erases_another_callers_save_of_a_database` and `test_without_the_pragmas_read_sql_erases_another_callers_save` are turned round and renamed: with no pragma the later read finds the row 100, and the stored bytes are the other caller's.
- `test_a_program_that_ends_in_a_large_transaction_leaves_the_database_whole` and `test_a_script_that_quits_in_a_large_transaction_leaves_the_database_whole` gain a case with no pragma, which also asserts the warning. No journal stands in either.
- A script that catches the refusal and opens the database until it can save stores its row beside the other caller's.
- `test_a_stored_sqlite_database_is_written_and_read_back` finds nothing in the trash.
- A run stopped at its fuel inside a large transaction leaves the stored bytes as they were.
- A run stopped after the `sync` of its journal, with another caller's save in between, leaves that caller's bytes and no journal.

## Scope

In: `src/vfs/programs/caller_files.py`, its tests, the tests named above, and the pages below.

Out: Python's lock folder and the defaults of SQLite, both asked of wasiverse in ask 8 of the plan; a write of a range of a file, which would spare the save of a whole database; and any other file format.

## What the docs must say

`documentation/reference/programs.md`: "A Stored Database" and "Python and a Stored Database" lose the warning and the two pragmas, and say what a refused save and an unfinished transaction leave. So do the lines at `:205` and `:407`, and the exception at `:203`. The warning under the table of "The Words", and the one in Step 10 of `documentation/how-to/take-vfs-to-production.md`, go with them. The paragraph on a journal that already stands stays, for one stored before the rule.

One sentence there needs a word more, with or without this work. "Open the database again and repeat the change" is right for a new run. Inside one run the first open after a refusal answered "attempt to write a readonly database", and the one after it saved (EXECUTED, the probe). The open to write is refused while the run last saw an older version (READ, `src/vfs/programs/caller_files.py:1041-1050`), and SQLite then opens the file to read alone.

## Earlier decisions this reverses

- Decision 21 of [part 9](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md), "vfs mends nothing of a stored SQLite database".
- The side taken in choice 8 of the plan, and decision 12 of [part 11](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md), the warning of the page.

## Not checked

- Postgres. The probe ran on SQLite in memory, on Linux.
- A run through a session, and what a rewind does with a database.
- Two connections to one database inside one run.
- A commit over two databases of which one is refused.
- `vacuum`, and a change of the page size.
- pandas under the prototype. It uses Python's `sqlite3`, which was run.
- The prototype is a subclass that wraps private methods. It shows what the rule does and is not the code to build.

## Choices to confirm

1. **Whether vfs learns this one habit of one file format.** The side taken: it does. The rule adds no stored state and no name to the interface, so it can be taken out again whole once wasiverse's defaults are in a release. The other side keeps the page and waits for that release, and until then one program that did not follow the page can erase another caller's save.
2. **Whether a journal is known by its first bytes as well as its name.** The side taken: it is, decision 3. The name alone would be simpler, and would lose a text file named `notes-journal`.
3. **Whether the rule reaches `X-wal` too.** The side taken: no, since no program served today can make one.

## One line

A run's own `X-journal` is held in memory and never stored, and `X` is not saved at a close while that journal says a transaction is unfinished, so no later open can undo another caller's save and no half-changed database is stored.
