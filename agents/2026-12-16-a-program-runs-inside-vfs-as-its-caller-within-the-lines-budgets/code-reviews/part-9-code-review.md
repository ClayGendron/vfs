# Code review of "`python3` runs as a fork of one image with every package loaded, and one stored file imports another"

2026-12-22, round 1. A fresh review of one commit, `640150a2`, against [part 9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) with its `## Built` section. The tree was a detached worktree, clean at the commit before and after. Mutations and fixes were tried in a copy of the tree. The method is five lenses in order, each finding tried against its own refutation, then the Security lens.

EXECUTED at the commit, with a full program store, on two workers: `tests/programs/test_python_image.py`, `tests/programs/test_python_runs.py`, `tests/programs/test_words.py`, `tests/test_cli.py`, `tests/test_serve_options.py`, `tests/test_url.py`, `tests/test_sync.py` and `tests/shell/test_lookup.py`, 521 passed. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs`, `src/vfs/cli.py`, `src/vfs/command_line.py` and `tests/programs`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `640150a2` Run python3 as a fork of one image that has every package loaded.
- 29 files: `src/vfs/programs/image.py` (new), the Python row and `python_refusal` in `src/vfs/programs/words.py`, the keyword in `base.py`, `sync.py` and `url.py`, the command and the flag in `cli.py`, `command_line.py`, `serve_options.py` and `mcp/command.py`, their tests, and four pages.

## Acceptance criteria against evidence

- Decisions 1 to 3, the image and its command: met. EXECUTED: the command made a file of 98,054,833 bytes with mode 0600 in 12 s and exited 0. A folder of mode 777, a directory as the path and a path in `/proc` each exited 78 with one line. A blank path and no path exited 64.
- Decision 4, the load: met, but for a thread that cannot start (M2). EXECUTED: the first caller cancelled during a making left it running and gave its place back, and two later runs used that one making. A loop that closed while it waited did no harm to the synchronous file system that waited next. A process whose run passed its deadline during a real making ended in 3.3 s, status 0.
- Decisions 5 and 6, the file: met, but for an image of another program (L1). EXECUTED through `Snapshot.load`: a file cut short, empty, with one byte changed, of random bytes, with a header too long, with a memory size of 1 TiB, of another library, a named pipe, a directory, a file of another user, a parent or a grandparent of mode 777 or 775, a parent of another user and a linked parent were each refused. Each refusal is a `ValueError`, so an image is made. The file is opened once and checked by its handle (READ, wasiverse `crates/wasiverse-core/src/platform/posix.rs:628-653`), so it cannot be swapped between the check and the read. A folder with the sticky bit, such as `/tmp`, is accepted, where another user cannot replace the file.
- Decision 7, nothing survives: met. EXECUTED: a run replaced `numpy.sum`, `pandas.read_csv` and `json.loads`, changed a pandas option, `sys.path`, a variable, the seed and the directory, and left a file open. The next caller's run saw none of it. SQLite's `random()` and `randomblob`, `uuid1`, `uuid.getnode`, temporary names, `faker`, `scipy.stats`, `sympy` and `networkx` each differed in two runs. A walk of every loaded module found seven generators made before the image, and each gave another number in each fork.
- Decisions 8 to 11, the row and the refusals: met, EXECUTED. With `program_runs` at 1 a second run waited and then ran, and no place stayed held. A fifth run beside four was not tried, for the machine's memory.
- Decisions 12 to 17, imports: met. EXECUTED: relative imports, a package with `__init__.py`, a folder with none, a path added to `sys.path`, and a stored `pandas.py` that was not run, even after `importlib.reload` or after pandas was dropped from `sys.modules`. After one caller imported `helper.py`, a caller who holds nothing at it was told that there is no such module, and one who may only list it met "Permission denied"; neither saw its text.
- Decision 18, matplotlib: met. EXECUTED: a `matplotlibrc`, a style and a font list planted where the image's private folder was, `/tmp/.home-wasiverse/.matplotlib`, changed nothing. Unknown fonts, PNG, PDF and SVG wrote the files asked for and no other.
- Decision 20, the counted calls: met by its test.
- The docs: true where they were run, but for a stored database (H1, M1), and silent on one step (L3).

## Findings, most severe first

- **H1 (Contract: breach; critical). After one refused save of a stored database, a Python run that only reads it erases the other caller's save, with status 0 and no warning. `to_sql` and `read_sql` of pandas meet it.** `documentation/reference/programs.md`, the section "Python", which says nothing of it, beside "A program never erases a change it did not see". It is the harm of H1 in the [review of part 11](part-11-code-review.md). It is Python's too.
  - EXECUTED, with two ordinary Python runs and no other writer: `ann` opens `t.db`, reads, and waits two seconds. `bob` inserts 100 and commits, status 0. `ann` inserts and commits: "disk I/O error", status 1, with a `vfs.conflict` warning. `t.db-journal` is left, and the stored rows are 1 and 100. The next `select` exits 0 and prints 1 alone, and the stored rows are then 1 alone.
  - EXECUTED: the same with `DataFrame.to_sql` as the refused save and `pandas.read_sql` as the read.
  - EXECUTED with `pragma journal_mode=memory` and `pragma cache_spill=off`: no journal is left and the read finds both rows, for two runs at once and for `to_sql`.
  - The second pragma is needed for `os._exit` alone. EXECUTED over 60,000 rows: a run that ended by `SystemExit` or by an exception inside a transaction left the stored bytes as they were, with neither pragma, with the first, and with both. One that called `os._exit(0)` left "database disk image is malformed" with neither and with the first, and the bytes as they were with both.
  - **The fix**, text and one test. A heading `### A Stored Database in Python`, after "What a Script Leaves":

    > **Warning: a script can erase another caller's save of a stored SQLite database, with status 0 and no warning, unless each script that writes it runs two pragmas first.** Run them on the connection before anything else, and hand that connection to pandas:
    >
    > ```python
    > db = sqlite3.connect("t.db")
    > db.execute("pragma journal_mode=memory")
    > db.execute("pragma cache_spill=off")
    > frame.to_sql("t", db, if_exists="append", index=False)
    > ```
    >
    > Without them, a save that is refused because another caller saved first leaves `t.db-journal` beside the database. The next script to open the database, even for `read_sql`, writes the old pages back over the other caller's save. A refused save is the error "disk I/O error": open the database again and repeat the change.

    The sentence in "Files" about `sqlite3` and `bun:sqlite`, which part 11's follow-up adds, then names Python's `sqlite3` module and pandas too.
  - **The test**, run in both forms: `test_a_refused_to_sql_leaves_no_journal_to_undo_the_other_callers_save`. `fs.write` is patched so that another caller's database, rows 1 and 100, lands in front of the run's own `write` of `/work/t.db`. The run with both pragmas and `to_sql` exits 1, `read_sql` prints `[1, 100]`, and `/work` holds `t.db` alone. Without the pragmas `read_sql` printed `[1]`.
- **M1 (Contract: gap, in text). Python locks a stored database with a folder beside it, `t.db.lock`. A run stopped inside a transaction leaves it, and then no Python run can open the database again. And a caller who may only read the folder cannot read the database at all.** The same section. Both answer "database is locked" after five seconds, which names nothing the caller can mend.
  - EXECUTED: a run stopped at its fuel, and one stopped at its deadline, each after one `insert` that was not committed, left `/w/t.db.lock`. Every later read and write by Python failed. `rmdir t.db.lock` put it right. The two pragmas of H1 do not change it. The `sqlite3` word neither makes nor heeds the lock.
  - EXECUTED: with `/ro` at `read`, `sqlite3.connect("t.db").execute("select a from t")` fails with "database is locked" and a `vfs.permission_denied` warning at `/ro/t.db.lock`. `sqlite3.connect("file:t.db?immutable=1", uri=True)` reads both rows. It also reads past a lock that was left, and past a journal that was left, and changed nothing stored.
  - **The fix**, two paragraphs in the section of H1:

    > **To read a stored database, open it as one that does not change**: `sqlite3.connect("file:t.db?immutable=1", uri=True)`. That works in a folder you may only read, where a plain `connect` ends in "database is locked", and it writes nothing.
    >
    > **A script stopped in the middle of a transaction leaves a folder, `t.db.lock`, and every later script is told "database is locked".** When no script is using the database, remove it with `rmdir t.db.lock`. The `sqlite3` word does not look at that lock.
- **M2 (Contract: breach). Where the image's thread cannot start once, no later run of Python in that process ever ends but at its deadline.** `src/vfs/programs/image.py`, `_shared`. The future is kept in `_images` before `Thread.start`, which raises `RuntimeError` where the machine or the container is at its limit of threads. Nothing then settles the future and nothing removes it. Decision 4 says that a failure "is not kept, so the next run tries again".
  - EXECUTED, with one start of the thread refused: the first run answers 126, "the host's log holds the cause", and the log holds nothing. The second and the third answer 124 at their deadline, though a thread could start again. Each held a place all that time, so with the default of 4 places the other programs wait too. Only a restart ends it.
  - **The fix**, EXECUTED on a copy. In `_shared`, the future is kept after its thread has started, still under the lock:

    ```python
            future = Future()
            # Running from the start, so a waiter's cancel never reaches the work or another waiter.
            future.set_running_or_notify_cancel()
            try:
                threading.Thread(target=_settle, args=(key, future, work), name=IMAGE_THREAD, daemon=True).start()
            except RuntimeError as exc:
                logger.warning("the image of Python could not be made: %s: %s", type(exc).__name__, exc)
                raise
            _images[key] = future
    ```

    `_settle` removes a failed future under the same lock, so it cannot run ahead of the last line.
  - **The test**, seen failing at the commit and passing with the fix: `test_a_thread_that_cannot_start_is_not_kept`. `threading.Thread.start` raises for `IMAGE_THREAD` once; the run answers 126 with one record on `vfs.programs.image`; the next run exits 0.
- **L1 (Contract: gap). A file that holds the image of another program is taken as good, and every run of Python then fails.** `src/vfs/programs/image.py`, `_loaded`. `check()` compares an image with the program that made it, so one made from `js` passes. EXECUTED: each run answers `vfs.internal`, 126, with a traceback in the log, and no image is made in its place. Decision 5's outcome, that Python works where the file does not serve, is lost. The host's own mistake is the only way there.
  - **The fix**, EXECUTED on a copy: after `image.check()`, `if image.origin.program != "python": raise SnapshotMismatch(f"it was made by {image.origin.program!r} and not by 'python'")`, with `SnapshotMismatch` imported from wasiverse. `ImageDouble` gains `program="python"` in its `origin`. The existing tests of the file pass with both.
  - **The test**, seen failing at the commit and passing with the fix: `test_an_image_of_another_program_is_made_again`, over `_made_again` with a double whose `origin.program` is `js`.
- **L2 (Tests: survived mutants). Three lines can be changed with every test on doubles green.** 22 mutations were made, and 19 were caught. The code is right in each of the three.
  - `src/vfs/url.py`: `kernel_from_url` that drops `python_image` is seen by nothing, since `test_the_path_is_made_absolute_as_the_file_system_is_made` reads the loads alone. `vfs serve` and `vfs sh` build their file system there, so each process would make its image in memory. **What closes it**, seen failing under the mutation: `assert double.makings == []` as that test's last line.
  - `daemon=True` made `daemon=False`: a process that ends during a making would wait ten seconds for it. **What closes it**: `ImageWork` also records `threading.current_thread().daemon`, and `test_the_image_is_loaded_on_a_thread_of_its_own` asserts it.
  - `except BaseException` in `_settle` made `except Exception`: a panic of wasiverse's Rust reaches Python as a `BaseException`, and would leave the future unsettled, as in M2. **What closes it**: a case of `test_a_failed_making_answers_126_and_the_next_run_tries_again` whose double raises a subclass of `BaseException`. The row's own `except Exception` would let that one through to `End.failed`, so the case asks only that the next run exits 0.
- **L3 (Contract: gap, in text). The production page does not say that a new image needs a restart.** `documentation/how-to/take-vfs-to-production.md`, "Make the Image Python Starts From". A file is read once a process, and a refused one is remembered as refused for the life of it (departure 2 of `## Built`). A host that reads the `WARNING`, mends the file and sees no change is told nothing. **The fix**, after "An image that another release made is refused.": "Each process reads the file once, so restart the application after you make the file again."

## Departures of `## Built`

- A script that asks for too much memory meets `MemoryError`, status 1: right, and the page says so. EXECUTED: blocks of 50 MiB without end ended in `MemoryError`, and the host process peaked at 1,218 MiB over the whole script of runs, one run at a time. The host stays protected.
- A refused file is remembered: right. A file that fails its check does not mend itself, and reading 98 MB again at each run would cost every caller a second. An `OSError` that would have passed is remembered too, and costs one making of about ten seconds and no correctness. It needs L3's sentence.
- The other four are sound.

## Scale

One making serves every run that waits, on a thread that is no worker of a pool, and no lock is held during it. A tight loop ended at its fuel in 2.2 s, output without end at 16 MiB, plain recursion in `RecursionError`, recursion with the limit lifted in a trap and 134, a sleep at the deadline with 124, and 1 MiB of input that was never read did no harm. EXECUTED. That four waiting Python runs hold every place during a load is decision 4's stated price.

## Ownership

`image.py` owns the image, `words.py` the row, and the command is a thin caller of `save_python_image`. Nothing is misplaced. The journal and the lock of H1 and M1 belong to wasiverse's build of SQLite, and join the asks part 11's review names.

## Security

- **No caller can name the image.** It is an argument of the constructors, a flag and a variable. `kernel_from_url` takes it as a keyword and not from the query of the URL, and no verb, tool or word carries it. READ.
- **What a run reached**, EXECUTED for a caller with nothing at `/sec`: `open`, `os.listdir`, `pathlib`, `shutil.copy`, a loader pointed at the file, and a folder added to `sys.path` each found nothing. `/etc/passwd`, `/proc/self/environ`, a path through `/usr/local/lib/../..` and a `file://` address reached no file of the host. A write into `/usr/local/lib` was refused. Sockets, `urllib`, `ctypes`, `subprocess`, `os.fork`, `multiprocessing` and a thread each failed. The variables were the caller's and the runtime's own.
- **The image holds no caller's data.** It is made with no mount and no variable of vfs's, and what names a path in it names the runtime's private folder. EXECUTED by the walk of loaded modules.
- H1 is an integrity matter: the erased save is recorded against the caller who only read.

## Not reached

Postgres; macOS and Windows; a run inside a session; an image made on another machine; five runs at once; the rendered docs site. Of the spec's "Not checked", a run through a real budget and part 4's writes was checked.

## Disposition

2026-12-22, for round 1. Nothing here was reviewed again.

- **H1: guarded, not cured.** "A Stored Database" is now under "Files" and serves `sqlite3`, `bun:sqlite` and Python; "Python and a Stored Database" has the suggested code and points to it, and so does "Files and Modules" of JavaScript. `test_a_refused_to_sql_leaves_no_journal_to_undo_the_other_callers_save` was seen failing without the pragmas, and `test_a_script_that_quits_in_a_large_transaction_leaves_the_database_whole` with the first alone. `test_without_the_pragmas_read_sql_erases_another_callers_save` holds the harm as it stands. The cure is asked of wasiverse in item 8 of [the plan](../plan.md).
- **M1: closed as written, in text.** The two paragraphs are in "Python and a Stored Database". `test_a_script_stopped_in_a_transaction_leaves_a_lock_that_rmdir_takes_away` and `test_a_database_in_a_folder_the_caller_may_only_read_is_read_as_unchanging` hold them. The lock joins item 8 of the plan.
- **M2: fixed as written.** `test_a_thread_that_cannot_start_is_not_kept` was seen failing before the fix.
- **L1: fixed as written, with "made from" for "made by" in the message.** `test_an_image_of_another_program_is_made_again` was seen failing before the fix.
- **L2: closed.** The path's test now asserts that no image was made; the thread's test asserts a daemon, seen failing under `daemon=False`; and `test_a_making_that_panics_is_not_kept` was seen failing under `except Exception`.
- **L3: closed as written.**

## Verdict

Does not land yet: the page sends a script to a stored SQLite database with no word that a refused save lets the next reader erase another caller's (H1), or that a stopped run locks it for good (M1), and one thread that cannot start stops Python for the life of the process (M2). Text, five lines of code and a test each close them. The rest is Low.

## Round 2

2026-12-22, over `edd52d5f`, the fixes to round 1: `src/vfs/programs/image.py`, the two pages, the tests of Python, of its image and of JavaScript, `tests/support/programs.py`, `tests/support/stored_databases.py`, and decisions 4, 5 and 21 and `## Built` of the spec. The commits of parts 6 and 11 between `640150a2` and it were not judged. EXECUTED at the commit, on two workers: `tests/programs/test_python_image.py`, `tests/programs/test_python_runs.py`, `tests/programs/test_words.py`, `tests/documentation/test_programs_page.py`, `tests/test_cli.py` and `tests/test_url.py`, 223 passed. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs`, `tests/programs` and `tests/support`. `tests/programs/test_javascript_runs.py`, the whole suite, the engine legs and the docs gate were not run.

### Round 1's findings

- **H1: guarded, not cured, as the Disposition says.** EXECUTED again, two ordinary Python runs over one database and no other writer, by `sqlite3` alone and by `to_sql` with `read_sql`. Without the pragmas, in both forms: the late save exits 1 with "disk I/O error", `t.db-journal` stands, and the next read exits 0 and erases the row 100. With them, in both forms: no journal, and the read finds the rows 1 and 100.
  - The three tests are sound. The first two assert the refusal, the conflict at the path and the other caller's bytes before they read, so neither can pass because no race took place. The one that holds the harm asserts the erased row and the changed bytes, and its docstring says what to do when it goes red. The third holds the second pragma, by the bytes stored after `os._exit`.
  - The account under "Files" reads without earlier knowledge: what to run first, then what a journal is, then why. "A journal that already stands" tells the two kinds apart by what ended the run that left it, and by whose save is newest where that is not known. It gives each kind its own act.
- **M1: closed, but for L4 below.** Both paragraphs are true as far as they go, and their two tests hold them: the lock left at the fuel, `rmdir`, the word `sqlite3` that does not heed it, and the read in a folder that is only readable.
- **M2: closed.** With the future kept before its thread starts, `test_a_thread_that_cannot_start_is_not_kept` fails with 124. With the log line taken out it fails too. EXECUTED.
- **L1: closed.** With the check of the program taken out, `test_an_image_of_another_program_is_made_again` fails. EXECUTED.
- **L2: closed.** Each of the three tests fails under its mutant, EXECUTED: `kernel_from_url` that drops the image, `daemon=False`, and `except Exception` in `_settle`. The last takes a minute to fail, since each of its two runs waits out the default deadline; it is quick while green.
- **L3: closed.** The sentence is on the production page.
- **The spec** agrees with the code and the pages in decisions 4, 5 and 21 and in `## Built`. Item 8 of the plan has the two asks.

### New finding, left by the fix of M1

- **L4 (Contract: gap, in text). The read the page recommends can answer with half of a change that was never committed, with status 0 and no warning, where a journal of the second kind stands.** `documentation/reference/programs.md`, "Python and a Stored Database", the paragraph "To read a stored database, open it as one that does not change". `immutable=1` reads no journal, so it repairs nothing. The text came from round 1 of this review.
  - EXECUTED: a table of 60,000 rows; a script without the pragmas updates every row and calls `os._exit(0)`. `t.db-journal` and `t.db.lock` stand. The recommended read exits 0 and counts 46,894 new rows and 13,106 old ones. After `rmdir t.db.lock` a plain `connect` repairs the database, and both ways of reading then count 60,000 old rows. So what is stored is not harmed, and the page's advice to leave such a journal is right.
  - It is Low because it needs a program that wrote without the pragmas and ended inside a large transaction, and the next plain open puts it right.
  - **The fix**, two sentences at the end of that paragraph: "It repairs nothing either. Where a `t.db-journal` stands beside the database, do first what [A Stored Database](#a-stored-database) says of it, or the read can show half of a change that was never finished." Decision 21's line on a reader takes the same: "It reads no journal, so it does not repair a database that a program left in the middle of a transaction (EXECUTED)." No test is asked for.

### Verdict

Lands, with the two sentences of L4 added to the page. Every finding of round 1 is closed, and H1's harm is guarded by the page and held by tests until wasiverse cures it.

### Disposition of round 2

2026-12-22. Round 2 was the last round for this part. L4 was closed as written: the page's paragraph on reading a stored database says that such a read repairs nothing and points at the account of a standing journal, and decision 21 says the same of a reader.
