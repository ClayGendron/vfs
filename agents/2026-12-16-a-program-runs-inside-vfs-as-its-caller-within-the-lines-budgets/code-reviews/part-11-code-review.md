# Code review of "`node` and `bun` run a stored JavaScript program as its caller, and one stored file imports another"

2026-12-22, round 1. A fresh review of one commit, `5ea58d10`, over `1486d204`, against [part 11](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md) with its `## Built` section, whose [spec review](../reviews/part-11-spec-review.md) came before it. The tree was a detached worktree, clean at the commit before and after. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 40 minutes and was not used up. EXECUTED means it was run over the commit with wasiverse 0.1.0 and a full program store; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit: `tests/programs/test_javascript_runs.py` and `tests/programs/test_words.py`, 115 passed on two workers with none left out, and `tests/lint`, 58 passed. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs` and `tests/programs`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `5ea58d10` Serve JavaScript's words: node, bun, js and qjs run a program.
- 6 files, 592 lines added and 8 removed: one line of `src/vfs/programs/words.py`, `tests/programs/test_javascript_runs.py` (new), `tests/programs/test_words.py`, `documentation/reference/programs.md`, `documentation/reference/shell.md` and `documentation/how-to/take-vfs-to-production.md`.
- Part 6 is reviewed on its own and is not judged here, but for what JavaScript shows of the run. The counts of words and of names in `/bin` are settled when part 9 lands, so no count is a finding.

## Acceptance criteria against evidence

- Decision 1, the one line, and the four words with their manuals: met. `test_the_javascript_words_are_served`; and `--version`, `-v`, `--help`, `-h`, `--inspect`, `-`, `-e`, `--eval`, `-p`, `run`, no word with input and no word without it, under each of the four words, EXECUTED.
- Decisions 2 and 3, no row of keywords and no word read: met. `PROGRAM_KEYWORDS` is empty, READ. A flag the program does not know is read as a file name and exits 1, with one warning at that name, EXECUTED.
- Decision 4, no resolver or hint: met. `lodash`, `lodash/fp`, `@scope/x`, `#x`, `node:lodash`, `file:///work/q.js` and the empty name each answer "Cannot find module" and leave no warning; an absent path leaves one, EXECUTED.
- Decisions 6 and 7, the rights of an imported file and the planted name: met. The two leak tests, and 20 forbidden or host paths by `require` and by `import`, EXECUTED.
- Decision 8, `bun test`: met. From `/`, which the spec lists as not checked, it exits 1 at `/bin/:`, "Invalid argument", after 5 verb calls and runs no test, EXECUTED.
- Decisions 9 and 10, the four lists: met. `test_the_names_the_page_lists_are_the_programs`, EXECUTED.
- Decision 11, the sizes: met. 4 MiB of ASCII took 19,243 million of fuel and ended 0; 5 MiB ended 137; 5 MiB in pieces by `String.fromCharCode.apply` took 1,097 million, EXECUTED. `latin1` and `TextDecoder` are no way round it: both end 137 at 5 MiB.
- The costs: met. A table and a row took 23 verb calls and a read alone 8. A read and one row more took 17; the 18 of `## Built` is the probe's program, which asks a count after the insert (READ), one `stat` more. EXECUTED.
- What the docs must say: met but for a stored database (H1) and the ways to write that are not Node's (M1).

## Findings, most severe first

- **H1 (Contract: breach; critical). After one refused save of a stored database, the next run that merely reads it erases another caller's save, or corrupts the database.** `documentation/reference/programs.md:185`, the section "A Stored Database", offers `bun:sqlite` over a stored path with no word of this, and line 81 promises that "a program never erases a change it did not see". SQLite writes a journal beside the database before it changes it. Where the save of the database is then refused, the journal stays. The next run that opens the database takes the journal for its own and writes the old pages back over whatever is stored.
  - EXECUTED, one caller's save between another's read and write: `ann` inserts 9 while `carol` saves a database that holds 100. The run of `ann` exits 1, "disk I/O error", with a `vfs.conflict` warning, and the stored rows are `[100]`. A run that only reads then exits 0 with no warning, and the stored rows are `[]`. The versions are 1 by `ann`, 2 by `carol`, 3 by `ann`, who only read.
  - EXECUTED, no race at the loss: the journal stands after such a refusal, `carol` later saves a whole new database of 400 rows by one `write`, and the next read answers "database disk image is malformed". What is stored went from 135,168 bytes to 24,576 and is no database.
  - EXECUTED, three `bun` runs at once, 25 times, each adding a row: all 75 exited with an error, and 25 of their rows were stored. So a run says that it failed when its row was saved, and a caller that tries again adds it twice. No row that a run said it saved was lost in this test: the loss needs a save of the whole file by the other caller, as by `write`, an upload or a nightly batch.
  - The refutation tried: the version guard does its part, and each `write` of the rollback is lawful, since that run did read the version it replaces. The old text can be had from the versions. But nothing tells anyone to look: the run that erases exits 0 with no warning.
  - The word `sqlite3` does the same (EXECUTED, the first case), so the cause is not this commit's. This commit gives it a second door and a page that recommends it.
  - **The fix in this part**, EXECUTED: `pragma journal_mode=memory`, run first by every program that writes the database. A file is saved whole by one `write` at the commit, so the journal protects nothing here. With it the first case keeps `carol`'s row, the second reads 400 rows and is sound, 26 of the 75 runs at once exited 0 and exactly 26 rows were stored, and a table and a row take 11 verb calls in place of 23, a read and a row 10 in place of 17, with nothing in the trash. The section's text becomes:

    > `bun:sqlite` opens a database by its path, and each transaction saves a new version of the whole database. **Turn SQLite's journal off the disk before you write**, in every program that writes the database: `db.run("pragma journal_mode=memory")`. Without it SQLite keeps a journal file beside the database. When a save is refused because another caller saved first, that journal stays, and the next program to open the database, even to read it, writes the old pages back over the other caller's save. If a file such as `t.db-journal` stands beside a database and no program is running, delete it before you open the database. A refused save is the error "disk I/O error": open the database again and repeat the change. Use `:memory:` for scratch work.

  - **The test**, seen failing without the pragma (`undefined` read in place of 100) and passing with it: `test_a_refused_save_of_a_database_leaves_no_journal_to_undo_the_other_callers`. A `bun` run makes `/shared/t.db`; the bytes of a second database with the row 100 are made from it by the standard `sqlite3` module's `serialize`; `fs.write` is patched so that `carol` saves them in front of the run's own `write` of `/shared/t.db`; the run that opens with the pragma and inserts 9 exits 1 with "disk I/O error"; a second run reads 100, exits 0 and has no warning.
  - **What the page cannot fix**: the pragma binds only the program that runs it, and a journal another program left still does the harm. A default of `memory` in wasiverse's build of SQLite would end it for `bun:sqlite` and `sqlite3` both, and belongs among the plan's asks. Until then the sentence at line 81 needs an exception for a database, with the same advice for `sqlite3`. That sentence and that word are part 6's.
- **M1 (Contract: gap; major). A Node program that adds to a file, or that refuses to replace one, replaces it, with status 0 and no warning, and the page does not say so.** `documentation/reference/programs.md`, "Files and Modules". The program's `writeFileSync` takes two arguments and drops the third (READ, wasiverse `guests/js/c/bootstrap.js:577-579`).
  - EXECUTED over a file that holds `one`: `fs.writeFileSync("log", "two\n", { flag: "a" })` leaves `two` alone. `{ flag: "wx" }`, which in Node fails where the file exists, replaces it. So do `fs.promises.writeFile` with `{ flag: "a" }` and `fs.copyFileSync(a, b, fs.constants.COPYFILE_EXCL)`'s value, 1. An encoding is dropped too: `writeFileSync(p, "aGk=", "base64")` stores the four letters.
  - It is Medium: the text is in the versions, and the behaviour is wasiverse's to change. But the page lists what a Node user meets first, and every item there fails loudly. This one loses text and shows nothing.
  - **The fix**: one bullet after "Two more differences": "**Options a write ignores**: `writeFileSync` and `writeFile` read no third argument, and `copyFileSync` none. `{ flag: "a" }` and `{ flag: "wx" }` replace the file, and an encoding is not applied. Add to a file with `appendFileSync`, ask `existsSync` before you make one, and hand over `Buffer.from(text, "base64")` for encoded text." The page test takes names from the bullets that begin with a list's label alone, so this one breaks none.
  - **The test**, seen passing: `test_a_write_takes_no_flag`, where `/work/log` holds `one` and `{ flag: "a" }` leaves `two` alone. It goes red when wasiverse mends it, and the bullet then goes. It belongs among the plan's asks as a sixth fact.
- **L1 (Contract: gap; minor). `fs.writeFileSync(1, text)` stores a file named `1` in the working directory and prints nothing.** The page tells that descriptor 0 is standard input, and Node's own way to print by descriptor 1 is common in scripts. EXECUTED: status 0, `/work/1` stored. `fs.writeFileSync("/dev/stdout", text)` throws `EACCES`, and there is no `fs.writeSync`. **The fix**, a bullet after "Standard input": "**Standard output** is written by `console.log` or `process.stdout.write`. No descriptor but 0 is known: `writeFileSync(1, text)` stores a file named `1`."
- **L2 (Contract: decay; minor). "Each change that was refused is a warning" is not true of a save refused at the open.** `documentation/reference/programs.md:83`, part 6's line, which JavaScript shows because `catch` hides the error. EXECUTED: `writeFileSync` and `Bun.write` to a file, or into a folder, that the caller may only read throw `EACCES`; caught, the run exits 0 with no warning. No save is lost in silence, since the program was told. **The fix**, in that line: "Each change that was refused is a warning, but for a file that could not be opened to write, which the program is told of."
- **L3 (Contract: decay; minor). `## Built` says a run that "reads the row and adds one takes 18", and that sentence describes 17.** EXECUTED: 17, with and without `close()`. The probe's program also asks a count at its end, which makes 18. **The fix**: "reads the row, adds one and counts them".

## Lenses

### Contract

Each sentence of the new section was read beside a run. True as written, EXECUTED: the order of names and the two refusals; the folder a name starts from, `process.chdir` notwithstanding; the two module forms and how the first file's form is chosen, a comment among the cases; types by extension under all four words, in `bun -e`, `bun -p` and `bun`'s input, and not in a `.js` under `bun` or `bun test`; a `#!` line in `.mjs`, in a `.js` with and without `require(`, and in a `.ts` that is CommonJS; `process.argv`; the statuses; the quiet end of an `await` that nothing settles; an allocation that `catch` does not catch; an error thrown in an ES module file that names no line.

An import cycle behaves as in Node: CommonJS sees the exports made so far, and an ES module that reads a name too early throws a `ReferenceError`. A module changed between two imports of one run is the one first loaded, as in Node. Both EXECUTED. A `package.json` with a `main` in a folder is not read: the folder is "Is a directory".

**A lost save always leaves its warning, but by H1.** EXECUTED, with another caller's save in front of the run's own: `writeFileSync` over a file and of a new one, `copyFileSync` and `Bun.write` each returned, exited 0, kept the other caller's text and left one warning, `vfs.conflict` or `vfs.exists`, that names the file. `appendFileSync` lost nothing: both texts are there. A save by a temporary file and `renameSync` threw `EIO` and left a warning. By rights: an append to a file the caller may only read returns and leaves a warning; a refused rename, removal and `mkdir` throw and leave one; a refused open throws and leaves none (L2). In a line the warning is on the answer after a pipe, `2>/dev/null`, `&&`, `$( )`, a subshell, `xargs` and `sh FILE`. It is in the answer's errors and not in its standard error, as the page's "the warning on the answer" says, so a line cannot test for it: `node ... && echo saved` prints `saved`.

### Scale

The change adds no statement, lock or loop. An import costs a fixed number of verbs, and each is charged to the run's budget. A program that asks after paths without end stopped at the deadline. `bun test` in a large tree ends at the budget of verb calls, as decision 8 says. Not reached: a server engine.

### Tests

The tests go through `exec` and `cli` and assert counts, states and stored text. The leak tests assert that the secret is absent from the whole answer. `test_a_save_refused_at_its_close_exits_0_and_leaves_a_warning` pins the conflict of an existing file; the case of a file made by both, clean above, is pinned by part 4 and not here, which is enough. The database test has one caller, so it cannot see H1. The page test reads the page itself, so a list that drifts goes red. No assertion reads a clock.

### Ownership

One name leaves one constant, and no logic is added. Nothing is misplaced. The seam that H1 shows is wasiverse's: SQLite's journal over a store that saves a file whole.

### Adversarial

About 250 runs. EXECUTED and clean:

- Bounds: a tight loop, a loop inside `try`/`finally`, promises without end, a timer that sets itself, a regular expression that backtracks and an exit handler that never ends each answered 137 at the fuel; a timer of days 124; output without end 137 at `output_bytes`; memory 1, `InternalError`; a deep recursion 1, `RangeError`.
- The doors to the host: `fetch`, `child_process`, `net`, `dns`, `Bun.spawnSync` and `Bun.$` are refused by name. `WebSocket`, `XMLHttpRequest`, `Worker`, `WebAssembly`, `process.binding`, `process.kill`, `process.dlopen`, `Bun.connect` and `Bun.listen` do not exist. `eval` and `new Function` run inside the same bounds.

## Security

The trust boundary is the caller's authority at each verb. No text of a file the caller may not read reached either stream, the errors or a stored file. It was tried by `require`, `import`, `readFileSync` with a string, a `Buffer`, a `URL` and an embedded NUL, `copyFileSync`, `renameSync`, `Bun.file`, `Bun.Glob`, `bun:sqlite` by path and by `attach`, `process.chdir`, `bun test`, and `..`, `//` and `/./` in the path. A file under a folder the caller holds nothing at and one that is absent give the program the same error. A parse error never quotes such a file, since the read is refused before the parse.

`process.env` holds `HOME`, `LC_ALL`, `PATH`, `PWD` and `TZ` alone, with a secret set in the host's environment. `/etc/passwd` and `/proc/self/environ` are not there. `load_extension` does not exist in the program's SQLite. The program's inner functions, `__fs_read` and its kin, are global names, and reach only what `fs` reaches (READ, `guests/js/c/fs_io.c`).

H1 is an integrity matter too: a caller at `read_write` who leaves a journal beside a database can have the next caller who opens it write old pages over it, under that caller's name. The same caller could write the database itself, so no right is gained; the change is recorded against the wrong caller.

## Not reached

A run through a session; Postgres; macOS and Windows; the rendered docs site; JSX beyond one element, where `React is not defined` ends the run.

## Disposition

2026-12-22, on the working tree above `5ea58d10`. Every finding is taken.

- H1: guarded, not cured. "A Stored Database" opens with the warning and `pragma journal_mode=memory`, and the section "Files" gives the exception and the same advice for `sqlite3`. `test_a_refused_save_of_a_database_leaves_no_journal_to_undo_the_other_callers` was seen failing without the pragma. `test_without_the_pragma_a_read_erases_another_callers_save_of_a_database` holds the harm as it stands. Both run for `bun` and for `sqlite3`. Decision 12 and the facts left to wasiverse say the rest.
- M1: closed by the bullet "Options a write ignores" and `test_a_write_takes_no_flag`, over `a`, `wx`, `a` by a promise, an encoding and the value of `COPYFILE_EXCL`. Decision 13 holds it, and it joins the facts left to wasiverse.
- L1: closed by the bullet "Standard output" and `test_a_write_to_descriptor_1_stores_a_file_of_that_name`.
- L2: closed in the sentence, and held by `test_a_save_refused_at_its_open_is_told_to_the_program_and_is_no_warning`.
- L3: closed. `## Built` says 18 with the count and 17 without it, and says what the probe counts. The probe over the built provider is kept beside its output.

## Verdict

Does not land yet: the page sends a caller to store a SQLite database in a way that erases or corrupts another caller's save (H1), and it does not say that a write to add replaces the file (M1). Both are closed in this part by text and one test each. The rest is Low.
