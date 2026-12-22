# `node` and `bun` run a stored JavaScript program as its caller, and one stored file imports another

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0, which holds the JavaScript program, and for the ruling that JavaScript installs no package. It is part 11 of [the plan](plan.md). It is not reviewed, and nothing is built; [the review](reviews/part-11-spec-review.md) read an earlier text, which git holds. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe under [probes/release-0.1.0/](probes/release-0.1.0/), each beside its output: the import probe is `how_one_javascript_file_imports_another`, the run probe `what_a_javascript_run_is_handed_and_answers`, and the names probe `which_node_and_bun_names_exist`. All three ran wasiverse alone over a provider that keeps each call, not vfs.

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
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: the program store, and the test marker `programs("js")` (its decisions 16 and 17).
- **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: each file call one verb as the caller, and the write guard.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, as the plan amends it: 20,000,000,000 of fuel, 512 MiB of memory for a program, and the status of each end.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, as the plan amends it: the words as entries of `/bin`, the one call of `run_async`, and the table of each program's keywords. Part 6 serves no JavaScript word, by a constant that names the programs whose part has not landed.
- **wasiverse 0.1.0**, as released.

The build order is parts 2 to 6 and then this one. [Part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) may land before or after it.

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

EXECUTED by the run probe and the names probe:

- **The two module forms do not cross.** An `import` of a `.cjs` and a `require` of a `.mjs` each end 1 with a `SyntaxError`.
- **`process.argv` is the word and then its words as typed**: `["node","s.js","a b"]`. After `-e CODE` the caller's words begin at index 3, where Node's begin at 1.
- **Standard input is read whole**, by `readFileSync(0)`, `readFileSync("/dev/stdin")` or `process.stdin.readAllSync()`. `process.stdin.on` is a `TypeError`.
- **Timers and promises settle before the run ends.** A top-level `await` that nothing settles ends the run with 0, and the code after it never runs. Node answers 13.
- **Statuses**: 0; `process.exit(n)` as `n & 255`; `process.exitCode`; 1 for an uncaught error or rejection, whose text and stack go to standard error. `process.exit()` answers 0 whatever `exitCode` holds.
- **`await` outside a function works only in an ES module**: a `.mjs`, a `.js` that requires nothing, or `-e` code that holds an `import`.
- **A `#!` line runs in an ES module and is a `SyntaxError` in a CommonJS file.**
- **Turning bytes into text is slow.** `readFileSync(p, "utf8")` costs about 4,800 million of fuel for each MiB. So 4 MiB ran inside the default fuel, and 5 MiB ended "out of fuel". The decoder is a loop of JavaScript, one byte at a time (READ, wasiverse `guests/js/c/bootstrap.js:62-86`). Writing 10 MiB of text cost 693 million, and hashing 10 MiB of bytes 1,444 million.
- **An allocation past the memory ends the run with 1**, `InternalError: out of memory`, and `catch` does not catch it.
- **A start costs 47 million of fuel, 9 MiB and about 17 ms.**

## Decisions

### What vfs adds

1. **The one line of code: `js` leaves part 6's constant of programs whose part has not landed.** `/bin` then holds `node`, `bun`, `js` and `qjs` where the program is downloaded, each a shipped word of the catalogue with wasiverse's own manual. Reason: the plan gives the four words to this part, and every other step is part 6's.
2. **The program has no row in part 6's table of keywords.** Reason: `local_imports=True` and `results=True` are each refused with `ValueError` for it (EXECUTED by a command, not kept as a probe), it finds the files beside it by its own rule, and a start of 17 ms needs no snapshot.
3. **vfs reads no word of a JavaScript run.** `run`, `test`, `-e`, `-p` and `-v` are the program's. An option it does not know, `--inspect` or `-`, is read as a file name and ends 1. `-Xhost-results` is a file name to it too (EXECUTED, the run probe). wasiverse refuses that flag for `python` alone (READ, `crates/wasiverse/src/lower.rs:270-280`), so vfs has nothing to refuse here.
4. **vfs adds no resolver, search path, install step, hint or warning.** A failed import is the program's own error, on standard error, with status 1, and it is no error of vfs's in the `Run`. Reason: a second rule would make one program behave differently in vfs and in wasiverse. The shell's hints for `npm` and `npx` stay as they are (`src/vfs/shell/unavailable.py:69`).
5. **vfs does not put right the program's differences from Node.** It does not raise the fuel, change a status or rewrite a `#!` line. Reason: each belongs to wasiverse's program, and a file whose bytes vfs changed before it ran would not be the file stored.

### What stored code can be imported

6. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** This is part 9's decision 17, for the same reason. The reach is narrower than Python's: nothing is imported but a path written in the code, and no built-in's name can be taken.
7. **Two ways to plant a file remain, and the page names both.** A file named exactly as the import is written comes before every name with an extension: a stored `x` ran in place of `x.js`. A file comes before a folder: `x.js` ran in place of `x/index.js` (EXECUTED). Reason for leaving them: both are Node's own order, and whoever can plant such a file can already write to the folder.
8. **`bun test` with no file named runs every `*.test.*` and `*.spec.*` file under the run's directory that the caller can read, whoever wrote it.** vfs leaves that as it is. The walk makes one `stat` for each entry and one listing for each folder, and the run's budget of verb calls ends a large one. Reason: it runs only what the caller could run by name. The page says to name the files, or to run it in a folder only the caller may write to.

### What is promised

9. **vfs promises the modules, and points to the manual for the rest.** The page lists the modules that exist, those that are refused, and the missing names a Node user meets first. `node --help` and `cat /bin/node` give wasiverse's text. Reason: a full list copied into vfs would drift at each release, and a short one can be held by a test.
10. **The page gives the size of text a run can read.** About 4 MiB at the default fuel, all files and standard input together. Past that it names two ways: read bytes and decode them in pieces with `String.fromCharCode.apply`, which took 2,150 million for 10 MiB and is right for ASCII alone (EXECUTED), or use `python3` or `jq`. Reason: "out of fuel" on a 5 MiB file does not tell a caller why.

## Cost

A run is priced by part 5, and this part adds no statement, lock or stored row but four small rows of `/bin`, written once.

| What | Multiplier | Figure |
|---|---|---|
| The start of a script | per run | 2 or 3 file calls, 47 million of fuel, 9 MiB, about 17 ms |
| An import by exact name | per import | 2 file calls |
| An import with no extension | per import | 8 file calls, 10 for a folder |
| A file as text | per MiB | 4,800 million of fuel, a quarter of the default |

- Each `stat` of an absent name is one policy step and one row of the call log. A run that imports ten files makes 23 calls by exact names and 83 without extensions, so the page says to write the extension. The plan's assumption is 50 file calls a run.
- The reference deployment's median file is 4 KB, which decodes for 19 million, less than half of a start.
- Eight runs at once held the event loop for 9 ms at the longest (EXECUTED).

## Left as it is

Three facts are wasiverse's to change, and none blocks this part. They belong among the plan's asks:

- the text decoder and encoder in compiled code, which would end the 4 MiB limit;
- a `#!` line skipped in a CommonJS file, as Node skips it, since most scripts for `#!/usr/bin/env node` use `require`;
- a top-level `await` that nothing settles answering 13 with a message, as a session of the same program already does (READ, wasiverse `crates/wasiverse-catalog/manuals/js.txt`).

## Tests

Each is written and seen failing before the line of decision 1, and counts or states, never times.

- `tests/programs/test_words.py`, on part 6's double of the catalogue: `test_the_javascript_words_are_served`, four `ShippedWord`s that name `js`, each with its own word's manual. It replaces part 6's test that they are withheld.
- `tests/programs/test_javascript_runs.py`, marked `programs("js")`, over a file system on SQLite in memory, with one caller holding `read_write` at `/work` under a posture of `none`, and a second caller sharing `/shared`:
    - `test_a_stored_program_reads_and_writes_as_its_caller`: the outcome's `report.mjs`, typed in a line and by `exec`; `out.json` is the caller's, and each file call is a row of the call log under the `exec`.
    - `test_one_stored_file_imports_another`, a parameter for each: an ES module by exact name; `require("./x")` finding `x.js`; `import "./x"` finding `x/index.js`; JSON by `import` and by `require`; a `.ts` under `bun`; `-e`, and standard input, from the run's directory.
    - `test_a_package_is_never_found`: for each of the four words, a bare name exits 1 with "Cannot find module", with `lodash.js` and `node_modules/lodash/index.js` stored; neither runs, no file call names either, and the `Run` holds no error of vfs's.
    - `test_a_name_that_matches_two_files_is_refused`, and `test_a_stored_file_never_takes_the_name_of_a_built_in`.
    - `test_an_imported_file_has_the_rights_of_who_started_the_run`, the leak test: the second caller's `/shared/helper.mjs` reads a file only the first may read. It gives its text in the first caller's run and none in the second's, which exits 1.
    - `test_a_file_the_caller_may_not_read_cannot_be_imported`: status 1, and no byte of it on either stream.
    - `test_a_run_costs_a_counted_number_of_verb_calls`: the start, an exact import, one with no extension, a folder and a missing name. The table above is in wasiverse's calls, and the test pins what part 3's provider makes of them.
    - `test_the_words_and_the_input_reach_the_program`: `process.argv` of a script and of `bun run`, and piped bytes by each of the three ways to read them.
    - `test_how_a_run_ends`, a parameter for each: `exit(3)` 3, `exit(300)` 44, `exitCode = 4` 4, a throw and a rejection 1 with the text on standard error alone, a syntax error 1.
    - `test_timers_and_promises_settle_before_the_run_ends`, by the order of four printed lines.
    - `test_a_run_ends_at_its_budgets`: a loop under a lowered fuel answers 137, and a timer of an hour under a deadline of a second 124.
    - `test_a_mebibyte_of_text_is_read_within_the_default_fuel`.
    - `test_bun_test_runs_the_files_it_is_given_and_with_none_every_test_file_below`: the second caller's file under `/shared` among them, and one failing test answers 1.
    - `test_a_stored_sqlite_database_is_written_and_read_back`: one `bun` run makes a table and a second reads it, and no journal file stands beside it.
    - `test_nothing_of_one_run_reaches_the_next`: a global set in one run is absent in the next.
    - `test_the_modules_the_page_names_are_the_programs`: the page's two lists are read from `documentation/reference/programs.md`, and `require` of each name has it or refuses it as listed.

These tests are not marked `slow`, since a start takes milliseconds. The one that decodes a MiB is.

## Scope

In: the one line of `src/vfs/programs/words.py`; `tests/programs/test_words.py`; `tests/programs/test_javascript_runs.py`; `documentation/reference/programs.md`; `documentation/reference/shell.md`.

Out: a package manager or a resolver, ruled out on 2026-12-22; the `#!` line, part 10; calling a verb through `wasiverse:host`, part 13, until which it answers "this session has no tools"; `node --help` and the manual, part 6; the status of each budget, part 5; a JavaScript session or snapshot, which no part opens.

## What the docs must say

`documentation/reference/programs.md`, which part 6 makes, gains a section "JavaScript":

- **What it is.** The four words run wasiverse's JavaScript program on QuickJS-ng. It is not Node.js and not Bun, and `qjs` is not QuickJS's own command. `bun` reads every file as TypeScript; the others do so by the extension `.ts`, `.tsx` or `.jsx`.
- **No package can be installed.** There is no `npm`, no `bun install` and no search of `node_modules`. A library is used by storing its files and importing them by path, and only if it needs nothing but the modules below.
- **Modules it has**, with or without `node:` for Node's: `assert`, `assert/strict`, `buffer`, `crypto`, `events`, `fs`, `fs/promises`, `os`, `path`, `process`, `querystring`, `url`, `util`, `zlib`; and `bun:sqlite`, `bun:test` and `wasiverse:host`. **Modules it refuses**: `child_process`, `cluster`, `dgram`, `dns`, `http`, `https`, `net`, `tls`, `worker_threads`. Any other is "Cannot find module". The `Bun` object is a global under all four words, and there is no module named `bun`.
- **What a Node user will miss first**: `setInterval`, `process.nextTick`, `process.stdin.on`, `fs` callbacks and streams, `fs.openSync`, `console.table`, `Intl`, `AbortController`, `import.meta`, `global`, SHA-1, the integer reads of `Buffer`, and `%s` in `console.log`. `fetch`, `Bun.serve`, `Bun.spawn` and `Bun.$` are refused.
- **Files and modules**: the rules of "What the program does", with one line each for the order of names, the two module forms, and writing the extension to save calls. An error's `code` is Node's for eight kinds and `EIO` for any other, a write refused because the file changed among them (EXECUTED).
- **Input, arguments and ends**: `fs.readFileSync(0, "utf8")` for standard input; where `process.argv` begins after `-e`; the statuses; that an `await` nothing settles ends quietly with 0; where `await` may stand outside a function.
- **Sizes**: decision 10.
- **Whose code runs**: decisions 6 to 8, in plain words.
- **A stored database**: `bun:sqlite` opens one by its path; each transaction writes the whole file and makes and removes a journal, so `:memory:` is for scratch work.

`documentation/reference/shell.md` names the four words where part 6 lists the programs a line can run, and its row for `npm` and `npx` links to the section.

## Earlier decisions this reverses

The text of 2026-12-16 as amended on 2026-12-18: decision 22, that a package is imported by its name; decision 23, that no JavaScript word is served until a release holds that rule; decision 12, on a release that lacks the import rules; decision 19's fourteen first probes, answered above; decision 21's test that a program answers through vfs byte for byte as through wasiverse, left out because it would test wasiverse against itself; and decision 5, that `readFileSync(0)` reads a file named `0`.

## Not checked

- No probe ran through vfs's provider, a session or a budget of vfs's. One prototype did run `node s.mjs` with a sibling import inside vfs, over a path provider (EXECUTED, `words_ride_the_shipped_catalogue`).
- `bun:sqlite` on a stored database made 26 file calls for one table and one row, a read of `/dev/urandom` and one of the folder among them. It was not run through part 4's guard. If the guard refuses it, the test asserts `:memory:` alone and the page says a stored database cannot be opened.
- What part 3 answers for a path the caller may not see, and so whether the program says "Permission denied" or "No such file or directory". The tests assert the status and the absence of the text.
- A walk by `bun test` from `/`, where `/bin` and the trash are entries.
- The names probe asked for a chosen list of names. It is not a list of everything Node has.
- JSX, and TypeScript beyond type annotations.
- macOS and Windows.

## Choices to confirm

1. **What `bun test` with no file named may run.** The side taken: every test file under the directory that the caller can read, as the program does it (decision 8). The other side refuses it without a file, which protects a caller in a shared folder and departs from `bun`. A refusal can be added later.
2. **Whether JavaScript gets more fuel than other programs.** The side taken: no, one figure for every program, and the page states what it allows. The other side raises it for `js` so that a 20 MiB file can be read as text, at about 100,000 million of fuel, some 25 seconds of one core at the "about five seconds" part 5 reads for the default. It would also let a loop run five times as long. A compiled decoder in wasiverse makes the question go away.

## One line

`node`, `bun`, `js` and `qjs` become entries of `/bin` by one line of code; a stored program imports the file beside it by path and as its caller, no package can be installed, and tests hold what the reference page says the program has.
