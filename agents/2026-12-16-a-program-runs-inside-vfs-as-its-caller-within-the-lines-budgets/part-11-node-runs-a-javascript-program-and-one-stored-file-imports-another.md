# `node` and `bun` run a stored JavaScript program as its caller, and one stored file imports another

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0, which holds the JavaScript program, and for the ruling that JavaScript installs no package. It is part 11 of [the plan](plan.md). It was reviewed twice on 2026-12-22 ([the review](reviews/part-11-spec-review.md)) and amended to answer every finding of both rounds. It was built on 2026-12-22. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output: the import probe is `how_one_javascript_file_imports_another`, the run probe `what_a_javascript_run_is_handed_and_answers`, the names probe `which_node_and_bun_names_exist`, and the verbs probe `a_javascript_run_over_vfs_verbs`. The first three ran wasiverse alone over a provider that keeps each call. The fourth ran over vfs's own verbs, through the prototype of part 4's provider and write guard, and [its figures over the built code](#built) are at the end.

## The outcome wanted

A caller keeps a JavaScript or TypeScript program in vfs and runs it, from a line or from Python, over its own files.

```
$ cd /work
$ cat report.mjs
import fs from "node:fs";
import { total } from "./helpers.mjs";
const rows = JSON.parse(fs.readFileSync("sales.json", "utf8"));
fs.writeFileSync("out.json", JSON.stringify(total(rows)));
$ node report.mjs
$ echo '[1, 2]' | node -p 'JSON.parse(require("fs").readFileSync(0, "utf8")).length'
2
$ node -e 'require("lodash")' 2>&1 | head -1
Error: Cannot find module 'lodash'
```

- **`./helpers.mjs` is read as the caller**, and so is every other file: each call is a verb, and the run ends at its budgets (parts 3 to 6).
- **`node`, `bun`, `js` and `qjs` are one program**, wasiverse's `js`. It is not Node.js, and it is not Bun. It offers a part of what each offers.
- **No package can be installed.** A bare name that is no built-in fails in the program's own words.

## Builds on

- **Decided 2026-12-22**: JavaScript has the `node` and `bun` programs' own APIs and installs no package. Nothing here waits on wasiverse.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: the program store; the process's one `Wasiverse`, behind `shared_wasiverse()` in `src/vfs/programs/store.py` (its decision 7), which this part's tests and doubles go through as every call does; and the test marker `programs("js")` (its decisions 16 and 17).
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: each file call one verb as the caller, and the write guard.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, as the plan amends it: 20,000,000,000 of fuel, 512 MiB of memory for a program, and the status of each end.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, as the plan amends it: the words as entries of `/bin`, the one call of `run_async`, and the table of each program's keywords. Part 6 keeps back the JavaScript words by `UNSERVED_PROGRAMS = frozenset({"js", "python", "sed"})` in `src/vfs/programs/words.py` (its decision 3), and `/bin` holds 135 entries when it lands, with every program downloaded (its decision 6). It never serves the word `utils` (its decision 4).
- **wasiverse 0.1.0**, as released.

The build order is parts 2 to 6 and then this one. [Part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) may land before or after it. [Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) may too. Where part 10 is on `dev` first, this part writes its `test_a_node_script_runs_by_its_first_line`, with an ES module, since a `#!` line in a CommonJS file is a `SyntaxError`.

## Terms

- **The program**: wasiverse's `js`: QuickJS-ng 0.18.0, with a part of Node's and Bun's interfaces written over it, OXC to strip TypeScript, and SQLite 3.54.1.
- **A bare name**: a module name that does not begin with `./`, `../` or `/` and is not `.` or `..`.
- **CommonJS**: the older module form, with `require` and `module.exports`. An **ES module** uses `import` and `export`.
- **Fuel**: wasiverse's count of the instructions a run has done.

## The problem

After part 6 the program is in the store and no word reaches it. Switching the words on takes one line. What needs work is saying what a caller gets. An agent that types `node` expects Node.js, and it will reach for `lodash`, `process.stdin.on`, `setInterval` and a large JSON file. Each of these fails, some of them without a clear message. The page must say so, and tests must hold what it says.

## What the program does

EXECUTED by the import probe:

| The program asks for | What happens | Calls beyond the start |
|---|---|---|
| `./m.mjs`, `./x.js`, `./d.json`: the exact name | the file runs; JSON is parsed as data and never run | 1 `stat`, 1 `read` |
| `./x`, no extension | the one match among `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.json` | 7 `stat`, 1 `read` |
| `./x`, a folder | `index.ts` or `index.js` in it | 9 `stat`, 1 `read` |
| `./x`, two matches | refused: "it matches /work/x.ts and /work/x.js; name the file with its extension" | 7 `stat` |
| `./x`, nothing | `open '/work/x': No such file or directory` | 9 `stat`, 1 `read` |
| the same file a second time | the module already loaded | 1 `stat` |
| a bare name, or `node:stream` | `Cannot find module 'lodash'`, status 1, though `lodash.js` and `node_modules/lodash/index.js` are stored | none |
| `node:http` | `node:http is not available in the sandbox`, status 1 | none |
| `fs`, with a stored `fs.js` and `node_modules/fs` | the built-in | none |

`-e` starts with no call at `/` and one `stat` elsewhere. A script adds one `stat` and one `read`. A name in a file resolves from that file's folder, and a name in `-e` or in standard input from the run's directory.

EXECUTED by the run probe and the names probe, but where a line says READ:

- **A file is read by the way it is reached, and the two module forms do not cross.** `import` reads any file but JSON as an ES module, and `require` reads any as CommonJS, whatever its extension. So an `import` of a file that uses `module.exports`, `.js` or `.cjs`, and a `require` of a file that uses `export`, each end 1.
- **The first file is an ES module if it ends `.mjs`, and CommonJS if it ends `.cjs`.** Any other is CommonJS where its text holds `require(`, `module.exports` or `exports.`, in a comment too, and no line that begins with `import` or `export` (READ, `guests/js/c/bootstrap.js:1569-1584`). `package.json` is not read. `await` outside a function works only in an ES module, and in `-e` code only where a line begins with `import` or `export`.
- **Types are read by the file's name.** A `.ts` file runs under all four words, and so do `bun -e` and a program `bun` reads from standard input. A `.js` or `.mjs` file that holds types is a `SyntaxError`, under `bun` too, whether it is the first file or an imported one. An import with no extension never finds a `.jsx` file.
- **`process.argv` is the word and then its words as typed**: `["node","s.js","a b"]`. After `-e CODE` the caller's words begin at index 3, where Node's begin at 1. After `bun run s.js` they begin at 3 too.
- **Standard input is read whole**, by `readFileSync(0)`, `readFileSync("/dev/stdin")` or `process.stdin.readAllSync()`. `process.stdin.on` is a `TypeError`.
- **Timers and promises settle before the run ends.** A top-level `await` that nothing settles ends the run with 0, and the code after it never runs. Node answers 13.
- **Statuses**: 0; `process.exit(n)` as `n & 255`; `process.exitCode`; 1 for an uncaught error or rejection, whose text goes to standard error, with a stack where the error was thrown in `-e` code or a CommonJS file. An error thrown in an ES module file names no line, and the stack of a CommonJS file names `<input>` and a line two too high. `process.exit()` answers 0 whatever `exitCode` holds.
- **A `#!` line runs in an ES module and is a `SyntaxError` in a CommonJS file.**
- **Turning bytes into text is slow.** `readFileSync(p, "utf8")` costs about 4,800 million of fuel for each MiB. So 4 MiB of ASCII ran inside the default fuel, and 5 MiB ended "out of fuel". 4 MiB of two-byte characters cost 13,486 million. The decoder is a loop of JavaScript, one byte at a time (READ, wasiverse `guests/js/c/bootstrap.js:62-86`). Writing 10 MiB of text cost 693 million, and hashing 10 MiB of bytes 1,444 million.
- **An allocation past the memory ends the run with 1**, `InternalError: out of memory`, and `catch` does not catch it.
- **An error of a path import has a `code`, `ENOENT`. The error for a package, or for a module that does not exist, has none.**
- **A refusal at the close of a file is not seen.** `writeFileSync` returns and the run can exit 0 with nothing saved (EXECUTED, part 4's prototype). Part 4 decision 23 keeps the refusal, and part 6 shows it as a warning.
- **A start costs 47 million of fuel, 9 MiB and about 17 ms.**

## Decisions

### What vfs adds

1. **The one line of code: `js` leaves `UNSERVED_PROGRAMS` in `src/vfs/programs/words.py`.** Where `js` is the last name in the constant, this change deletes the constant and its use in `served_words`, in the same file, as part 6 decision 3 says. `/bin` then holds 4 entries more, 139 where part 9 has not landed. They are `node`, `bun`, `js` and `qjs`, there where the program is downloaded, each a shipped word of the catalogue with wasiverse's own manual. Reason: the plan gives the four words to this part, and every other step is part 6's.
2. **The program has no row in part 6's table of keywords.** Reason: `local_imports=True` and `results=True` are each refused with `ValueError` for it (EXECUTED by a command, not kept as a probe), it finds the files beside it by its own rule, and a start of 17 ms needs no snapshot.
3. **vfs reads no word of a JavaScript run.** `run`, `test`, `-e`, `-p` and `-v` are the program's. An option it does not know, `--inspect` or `-`, is read as a file name and ends 1. `-Xhost-results` is a file name to it too (EXECUTED, the run probe). wasiverse refuses that flag for `python` alone (READ, `crates/wasiverse/src/lower.rs:270-280`), so vfs has nothing to refuse here.
4. **vfs adds no resolver, search path, install step, hint or warning.** A failed import is the program's own error, on standard error, with status 1, and it is no error of vfs's in the `Run`. An import by a path that is absent or refused does leave one warning in the `Run` of a named caller, the refused `read` that ends the search, as any refused read does (part 3 decision 21, part 6 decision 16). A bare name leaves none, since no file is asked for. Reason: a second rule would make one program behave differently in vfs and in wasiverse. The shell's hints for `npm` and `npx` stay as they are (`src/vfs/shell/unavailable.py:69`).
5. **vfs does not put right the program's differences from Node.** It does not raise the fuel, change a status or rewrite a `#!` line. Reason: each belongs to wasiverse's program, and a file whose bytes vfs changed before it ran would not be the file stored.

### What stored code can be imported

6. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** This is part 9's decision 17, for the same reason. The reach is narrower than Python's: nothing is imported but a path written in the code, and no built-in's name can be taken.
7. **Two ways to plant a file remain, and the page names both.** A file named exactly as the import is written comes before every name with an extension: a stored `x` ran in place of `x.js`. A file comes before a folder: `x.js` ran in place of `x/index.js` (EXECUTED). Reason for leaving them: both are Node's own order, and vfs adds no resolver (decision 4). The price is that a caller at `add`, who may not change `x.js`, can still take its place in another caller's run by storing `x`: a second caller was refused `/work/x.js`, stored `/work/x`, and the first caller's `require("./x")` ran it (EXECUTED, the verbs probe). An import by exact name closes both ways, since a name that is there is the only one asked for. The page says so, and says to run code only in a folder where no one else holds `add` or more.
8. **`bun test` with no file named runs every `.ts`, `.tsx`, `.js`, `.jsx` and `.mjs` file whose name ends `.test` or `.spec` before that extension, in every folder under the run's directory, hidden ones and `node_modules` among them, whoever wrote it.** One such file that the caller can see and not read, or one folder whose listing is refused, as by a policy, ends the run with 1 before any test runs, though the code outside a test in the files before it has run. No test found answers 0. vfs leaves that as it is. The walk makes one `stat` for each file and folder. For each folder it makes one `read` more, and one `ls` for each page of its names, and the run's budget of verb calls ends a large one. Reason: it runs only what the caller could run by name. The page says to name the files, or to run it in a folder where no one else holds `add` or more.

### What is promised

9. **vfs promises the modules, and points to the manual for the rest.** The page lists the modules that exist, those that are refused, and the missing names a Node user meets first. `node --help` and `cat /bin/node` give wasiverse's text. Reason: a full list copied into vfs would drift at each release, and a short one can be held by a test.
10. **The page's section holds four lists, each a bullet that begins with a fixed label in bold: Modules it has, Modules it refuses, Names it lacks, Calls it refuses.** The bullet holds nothing else in backticks, and a test takes the names from it. Every name of the third list is an expression whose `typeof` is `"undefined"` in an ES module that imports `fs`. `%s` in `console.log` and SHA-1 are told in a bullet after the lists and held by a case of their own.
11. **The page gives the size of text a run can read.** About 4 MiB at the default fuel, all files and standard input together. Past that it names two ways: read bytes and decode them in pieces with `String.fromCharCode.apply`, which took 2,150 million for 10 MiB and is right for ASCII alone (EXECUTED), or use another program, `jq` or `awk`, and `python3` once part 9 serves it. Reason: "out of fuel" on a 5 MiB file does not tell a caller why.
12. **The page warns that a refused save of a stored database can erase another caller's save later, and gives the two pragmas that prevent it.** Without `pragma journal_mode=memory` a refused save leaves SQLite's journal beside the database. The next run that opens the database, even to read it, writes the old pages back, with status 0 and no warning. Each `write` of it is lawful, since that run did read the version it replaces, so the write guard cannot see it. The pragma keeps the journal off the store. Alone it does a harm of its own: SQLite writes the changed pages of a transaction larger than its cache into the file before the commit, a program that ends by itself has its open files saved, and with no journal nothing puts those pages back, so the stored database is corrupt, with status 0 and no warning where the program exits or only ends. A second pragma, `pragma cache_spill=off`, keeps the changed pages in memory until the commit, so the page asks for both, as two calls of `run` in `bun`, and a transaction must then fit in the memory of the run. vfs sets no default: the cure for every program is wasiverse's build of SQLite. The word `sqlite3` does the same, and the page says so beside the rule it breaks. The pragmas do not disarm a journal that already stands. A journal left by a refused save is deleted before anyone opens the database; a journal left by a program that ended in the middle of a transaction without the pragmas is left alone, since the next open repairs the database with it and without it the database is lost; the page tells the two apart by the newest version of the database (EXECUTED over the build by commands, for `bun` and for `sqlite3`, not kept as a probe). `sqlite3` prints `memory` as its first line of output for the first pragma.
13. **The page names the options a write drops, and that descriptor 1 is a file name.** `writeFileSync` and `writeFile` read no third argument, nor does `copyFileSync`, so `{ flag: "a" }`, `{ flag: "wx" }` and `COPYFILE_EXCL` replace a file with status 0. Reason: every other difference the page lists fails loudly, and this one loses text and shows nothing.

## Cost

A run is priced by part 5, and this part adds no statement, lock or stored row but four small rows of `/bin`, written once.

| What | Multiplier | Figure |
|---|---|---|
| The start of a script | per run | 2 or 3 verb calls, 47 million of fuel, 9 MiB, about 17 ms |
| An import by exact name | per import | 2 verb calls |
| An import with no extension | per import | 8 verb calls, 10 for a folder |
| A file as text | per MiB | 4,800 million of fuel, a quarter of the default |

- Each `stat` of an absent name is one policy step and one row of the call log. A run that imports ten files makes 23 calls by exact names and 83 without extensions, so the page says to write the extension. The plan's assumption is 50 file calls a run. Each call the import probe counted is one verb: four of its rows, run over vfs's verbs, made the same calls (EXECUTED, the verbs probe).
- The reference deployment's median file is 4 KB, which decodes for 19 million, less than half of a start.
- Eight runs at once held the event loop for 9 ms at the longest (EXECUTED).

## Left as it is

Seven facts are wasiverse's to change, and none blocks this part. They belong among the plan's asks:

- the text decoder and encoder in compiled code, which would end the 4 MiB limit;
- a `#!` line skipped in a CommonJS file, as Node skips it, since most scripts for `#!/usr/bin/env node` use `require`;
- a top-level `await` that nothing settles answering 13 with a message, as a session of the same program already does (READ, wasiverse `crates/wasiverse-catalog/manuals/js.txt`);
- the manual of `bun`, which says that every file is treated as TypeScript. `cat /bin/bun` shows that line, and the page corrects it;
- an error for a refused `close`, which the program now drops;
- a journal kept in memory and no spill of the cache (`journal_mode=memory` and `cache_spill=off`) by default in its build of SQLite, which would end the harm of decision 12 for `bun:sqlite` and `sqlite3` both; the first alone would store a corrupt database for a program that ends inside a large transaction;
- the third argument of `writeFileSync`, `writeFile` and `copyFileSync`, read as Node reads it.

## Tests

Each is written and seen failing before the line of decision 1, and counts or states, never times.

- `tests/programs/test_words.py`:
    - `test_the_javascript_words_are_served`, new: four `ShippedWord`s that name `js`, each with its own word's manual.
    - Part 6's `test_the_served_words_are_23_and_the_words_of_unserved_programs_are_not_listed` is changed and not removed: JavaScript's four words leave the ones not listed, `js` leaves `UNSERVED_PROGRAMS`, the served words are 4 more and `/bin` holds 4 entries more, and its name carries the new number. Where this part lands last, no program is unserved and the constant is gone, so the test asserts the words and the count alone.
- `tests/programs/test_javascript_runs.py`, marked `programs("js")`, over a file system on SQLite in memory, with one caller holding `read_write` at `/work` under a posture of `none`, and a second caller sharing `/shared`:
    - `test_a_stored_program_reads_and_writes_as_its_caller`: the outcome's `report.mjs`, typed in a line and by `exec`; `out.json` is the caller's, and each file call is a row of the call log under the `exec`.
    - `test_one_stored_file_imports_another`, a parameter for each: an ES module by exact name; `require("./x")` finding `x.js`; `import "./x"` finding `x/index.js`; JSON by `import` and by `require`; a `.ts` under `bun`; an `import` of a `.js` that sets `module.exports`, which exits 1; `-e`, and standard input, from the run's directory.
    - `test_types_are_read_by_the_extension_and_in_bun_code`: a `.ts` under `node` runs, a `.js` with types under `bun` exits 1, and `bun -e` with types runs.
    - `test_a_package_is_never_found`: for each of the four words, a bare name exits 1 with "Cannot find module", with `lodash.js` and `node_modules/lodash/index.js` stored; neither runs, no file call names either, and the `Run` holds no error of vfs's.
    - `test_a_name_that_matches_two_files_is_refused`, and `test_a_stored_file_never_takes_the_name_of_a_built_in`.
    - `test_an_imported_file_has_the_rights_of_who_started_the_run`, the leak test: the second caller's `/shared/helper.mjs` reads a file only the first may read. It gives its text in the first caller's run and none in the second's, which exits 1.
    - `test_a_caller_at_add_can_plant_a_file_and_an_exact_import_is_safe`, a leak test: the second caller, at `add` on `/shared`, is refused a write to the first caller's `/shared/x.js` and stores `/shared/x`; the first caller's `require("./x")` runs the planted file, and `require("./x.js")` runs its own.
    - `test_a_file_the_caller_may_not_read_cannot_be_imported`, for a file the caller may list and for one it holds nothing at: status 1, no byte of it on either stream, and one warning in the `Run`, the refused `read`.
    - `test_a_run_costs_a_counted_number_of_verb_calls`: the start, an exact import, one with no extension, a folder and a missing name. The counts are 3 for a script in its folder, 2 more for an exact import, 8 more with no extension, 10 more for a folder, and 10 more for a missing name.
    - `test_the_words_and_the_input_reach_the_program`: `process.argv` of a script, of `bun run` and of `-e`, whose caller's words begin at index 2, 3 and 3; and piped bytes by each of the three ways to read them.
    - `test_how_a_run_ends`, a parameter for each: `exit(3)` 3, `exit(300)` 44, `exitCode = 4` 4, a throw and a rejection 1 with the text on standard error alone, a syntax error 1, and an `await` that nothing settles 0 with nothing printed after it.
    - `test_a_first_line_runs_in_an_es_module_and_not_in_commonjs`: `node s.mjs` with a `#!` line exits 0, and `node s.cjs` with one exits 1.
    - `test_timers_and_promises_settle_before_the_run_ends`, by the order of four printed lines.
    - `test_a_run_ends_at_its_budgets`: a loop under a fuel of 100,000,000, after a line it printed, answers 137 and keeps the line, and a timer of an hour under a deadline of a second 124.
    - `test_a_mebibyte_of_text_is_read_within_the_default_fuel`.
    - `test_bun_test_runs_the_files_it_is_given_and_with_none_every_test_file_below`: the second caller's file under `/shared` among them; one failing test answers 1; and one test file the caller can list and not read answers 1 with no "pass" line.
    - `test_a_stored_sqlite_database_is_written_and_read_back`: one `bun` run makes a table and a second reads it. No journal stands beside it, one is in the trash, and neither run's `Run` holds a warning.
    - `test_a_refused_save_of_a_database_leaves_no_journal_to_undo_the_other_callers`, for `bun` and for `sqlite3`: another caller's save lands in front of the run's own, whose run began with the two pragmas; a later read finds the other caller's row.
    - `test_a_program_that_ends_in_a_large_transaction_leaves_the_database_whole`, a parameter for a throw, `process.exit(0)` and the last line: `sqlite3` fills a table of 60,000 rows, `bun` runs both pragmas, begins, changes every row and ends; the stored bytes are what they were and no journal stands. With the first pragma alone the bytes differ (seen failing so).
    - `test_without_the_pragma_a_read_erases_another_callers_save_of_a_database`, for both words: the harm as it stands. It goes red when wasiverse or vfs cures it, and the page's warning then goes.
    - `test_a_write_takes_no_flag`, a parameter for each option of decision 13, `test_a_write_to_descriptor_1_stores_a_file_of_that_name`, and `test_a_save_refused_at_its_open_is_told_to_the_program_and_is_no_warning`.
    - `test_a_save_refused_at_its_close_exits_0_and_leaves_a_warning`: a second caller changes the file between the open and the close; the status is 0, the `Run` holds one `vfs.conflict` warning at the path, and the other caller's text stands.
    - `test_nothing_of_one_run_reaches_the_next`: a global set in one run is absent in the next.
    - `test_the_names_the_page_lists_are_the_programs`: the four lists of decision 10 are read from `documentation/reference/programs.md`. Each module is had or refused as listed, each lacking name is `undefined`, and each refused call throws or rejects with "not available in the sandbox". SHA-1 is "Unsupported hash algorithm", and `console.log("%s", 1)` prints `%s 1`.

The tests of runs go through `exec` and `cli`, so through part 6's one call of `shared_wasiverse().run_async`; none makes a `Wasiverse` of its own. They are not marked `slow`, since a start takes milliseconds. The one that decodes a MiB is.

## Scope

In: the one line of `src/vfs/programs/words.py`, or the constant and its use in `served_words` there where this part lands last; `tests/programs/test_words.py`; `tests/programs/test_javascript_runs.py`; `documentation/reference/programs.md`; `documentation/reference/shell.md`; one row of `documentation/how-to/take-vfs-to-production.md`.

Out: a package manager or a resolver, ruled out on 2026-12-22; the `#!` line, part 10; calling a verb through `wasiverse:host`, part 13, until which it answers "this session has no tools"; `node --help` and the manual, part 6; the status of each budget, part 5; a JavaScript session or snapshot, which no part opens.

## What the docs must say

`documentation/reference/programs.md`, which part 6 makes, gains a section "JavaScript":

- **What it is.** The four words run wasiverse's JavaScript program on QuickJS-ng. It is not Node.js and not Bun, and `qjs` is not QuickJS's own command. Types are read in a file that ends `.ts`, `.tsx` or `.jsx`, under all four words, and in `bun -e`, `bun -p` and a program `bun` reads from standard input. A `.js` or `.mjs` file that holds types is a `SyntaxError`, under `bun` too, although its manual says otherwise. An import with no extension never finds a `.jsx` file.
- **No package can be installed.** There is no `npm`, no `bun install` and no search of `node_modules`. A library is used by storing its files and importing them by path, and only if it needs nothing but the modules below.
- **Modules it has**: `assert`, `assert/strict`, `buffer`, `crypto`, `events`, `fs`, `fs/promises`, `os`, `path`, `process`, `querystring`, `url`, `util`, `zlib`, `bun:sqlite`, `bun:test`, `wasiverse:host`.
- **Modules it refuses**: `child_process`, `cluster`, `dgram`, `dns`, `http`, `https`, `net`, `tls`, `worker_threads`.
- **About modules**: `node:` before one of Node's names is optional. Any other name is "Cannot find module". The `Bun` object is a global under all four words, and there is no module named `bun`.
- **Names it lacks**, the first a Node user will miss: `setInterval`, `process.nextTick`, `process.stdin.on`, `fs.readFile`, `fs.createReadStream`, `fs.openSync`, `console.table`, `Intl`, `AbortController`, `import.meta.url`, `global`, `Buffer.prototype.readUInt32LE`.
- **Calls it refuses**: `fetch`, `Bun.serve`, `Bun.spawn`, `Bun.spawnSync`, `Bun.$`.
- **Two more differences**: `console.log` replaces no `%s`, and `crypto` has no SHA-1.
- **Files and modules**: the rules of "What the program does", with one line each for the order of names, the two module forms, and writing the extension to save calls. An error's `code` is Node's for eight kinds and `EIO` for any other. A file that changed before the program opened it to write is refused with `EIO`. **A save refused later, when the file is closed, shows the program no error: `writeFileSync` returns, the run can exit 0, and the file is not saved.** The warning in the `Run` is the only sign, so read the warnings. The error for a package, or for a module that does not exist, has no `code`; test its message.
- **Input, arguments and ends**: `fs.readFileSync(0, "utf8")` for standard input; where the caller's words begin in `process.argv` after `-e` and after `bun run`; the statuses, and that an error thrown in an ES module file names no line; that an `await` nothing settles ends quietly with 0; where `await` may stand outside a function.
- **Sizes**: decision 11.
- **Whose code runs**: decisions 6 to 8, in plain words: write the exact name of a file to import, and run code only in a folder where no one else holds `add` or more.
- **A stored database**: the warning of decision 12 first, then that `bun:sqlite` opens one by its path, that each transaction is a new version of the whole database, and that `:memory:` is for scratch work. The same advice for `sqlite3` stands in the section "Files".
- **Writes**: decision 13.

`documentation/reference/shell.md` names the four words where part 6 lists the programs a line can run, and its row for `npm` and `npx` links to the section.

`documentation/how-to/take-vfs-to-production.md` gains JavaScript's row in the table of part 6's Security section, of the words a host closes together: `/bin/js`, `/bin/node`, `/bin/bun` and `/bin/qjs`. The section "JavaScript" links to that table and does not repeat it.

## Earlier decisions this reverses

The text of 2026-12-16 as amended on 2026-12-18: decision 22, that a package is imported by its name; decision 23, that no JavaScript word is served until a release holds that rule; decision 12, on a release that lacks the import rules; its decision 19's fourteen first probes, answered above; decision 21's test that a program answers through vfs byte for byte as through wasiverse, left out because it would test wasiverse against itself; and decision 5, that `readFileSync(0)` reads a file named `0`.

## Not checked

- No JavaScript run was made through a session.
- Whether Python's `sqlite3` module does the harm of decision 12; it was not run here.
- The harm of decision 12 through Python's `sqlite3` module and through `perl`.
- The names probe asked for a chosen list of names. It is not a list of everything Node has.
- JSX beyond one element, and TypeScript beyond type annotations.
- macOS and Windows.

## Choices to confirm

1. **What `bun test` with no file named may run.** The side taken: every test file under the directory, as the program does it, and 1 where one of them cannot be read (decision 8). The other side refuses it without a file, which protects a caller in a shared folder and departs from `bun`. A refusal can be added later.
2. **Whether JavaScript gets more fuel than other programs.** The side taken: no, one figure for every program, and the page states what it allows. The other side raises it for `js` so that a 20 MiB file can be read as text, at about 100,000 million of fuel, some 25 seconds of one core at the "about five seconds" part 5 reads for the default. It would also let a loop run five times as long. A compiled decoder in wasiverse makes the question go away.

## One line

`node`, `bun`, `js` and `qjs` become entries of `/bin` by one line of code; a stored program imports the file beside it by path and as its caller, no package can be installed, and tests hold what the reference page says the program has.

## Built

Built on 2026-12-22. Departures: none in what a caller sees. The one line of decision 1 is the whole change of `src/`, and `UNSERVED_PROGRAMS` is `{"python", "sed"}` after it. Joined on the branch with part 9, which had taken `python` out of the constant, it is `{"sed"}`: 29 words of eight programs are served, and `/bin` holds 141 entries.

Runs over the parts as built made the calls the verbs probe counted, but for a stored database that is read again. A table and a row take 23 verb calls, 6 of them writes and 2 deletes, as the prototype did. A run that reads the row, adds one and counts them takes 18 where the prototype took 19, and 17 without the count, and one that only reads takes 8 where it took 9: each is one `read` of the database fewer (EXECUTED on the build by [a_javascript_run_over_the_built_provider](probes/a_javascript_run_over_the_built_provider.py), [its output](probes/a_javascript_run_over_the_built_provider.txt) beside it; the 17 by [the code review](code-reviews/part-11-code-review.md)). The probe counts the verb calls a program makes of the caller's files, and not the `exec` that started it. The guard as built refuses none of it.

A run that opens a database leaves no warning for `/dev/urandom`, which `test_a_stored_sqlite_database_is_written_and_read_back` holds.

An import of a file in a folder the caller holds nothing at leaves its warning at the folder, the first name that is not there for that caller, and not at the file. The program says "No such file or directory" there, and "Permission denied" of a file the caller may list.

The page says that an import with no extension takes 8 verb calls, and it gives no figure of fuel. `test_a_mebibyte_of_text_is_read_within_the_default_fuel` holds the fuel of a MiB between a fifth and a quarter of the default, so the 4 MiB the page gives stays true.

The three ways to read input, a program read from standard input, `bun test` over a file it cannot read, and `%s` and SHA-1 are each a test of their own.

`test_a_save_refused_at_its_close_exits_0_and_leaves_a_warning` puts the other caller's save in front of the run's own `write`, since a policy may call no verb.

Closed after the same review: a refused save of a stored database left a journal, and the next run that read the database erased another caller's save. The page had recommended `bun:sqlite` with no word of it. Decision 12 is the warning, and three tests hold it: that the pragmas prevent the harm, that the harm stands without them, and that a program ending inside a large transaction leaves the database whole. The second round of the review found the first pragma alone to store a corrupt database in that last case, and the advice to delete any standing journal to destroy a database that the journal would have repaired; the second pragma and the two kinds of journal on the page close both. A run stopped at its fuel stores nothing, with the pragmas or without (EXECUTED by the review). The cause is in SQLite's journal over a store that saves a file whole, and it is not cured here. Three `bun` runs at once, each adding a row without the pragma, can also exit with an error after their row was saved, so a retry can add it twice (EXECUTED by the review).

Decision 13 and its bullets are of the same review. Two sentences of the section "Files", which part 6 wrote, are corrected: "A program never erases a change it did not see" has its exception, and a file that could not be opened to write leaves no warning, since the program is told.

`bun test` from `/` exits 1 at `/bin/:`, "Invalid argument", and runs no test (EXECUTED by the review).
