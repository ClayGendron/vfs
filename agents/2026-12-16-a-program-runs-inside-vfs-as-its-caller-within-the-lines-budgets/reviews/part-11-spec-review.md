# Spec review: `node` and `bun` run a stored JavaScript program as its caller, and one stored file imports another

Round 1 of at most 2, 2026-12-22, by a fresh reading that had no part in the text. The text read is [part 11](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md) at `d1594fb9`, judged against [the plan](../plan.md), [part 6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) in full, and the lines of parts [2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), [3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md), [5](../part-5-a-run-is-bounded-by-the-lines-budgets.md), [9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) and [10](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) it leans on. [Part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) still held its text of 2026-12-18. No summary, reasoning or expected verdict was offered. This file replaces the review of an earlier text, which git holds and which was not read. The box was 25 minutes and every step was reached inside it.

Three probes were run outside the repository, on wasiverse 0.1.0 at `08726512`, Linux x86_64, Python 3.13. The first ran the saved run probe again, with the same results, and then some forty further cases of what the program does. The second ran imports and `bun:sqlite` over the write prototype of part 4 ([a_prototype_write_half_over_vfs_verbs](../probes/release-0.1.0/a_prototype_write_half_over_vfs_verbs.py)), so over real verbs. The third ran a script and `bun test` in a folder where a second caller holds `add`. Labels: EXECUTED means it was run for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Is anything stated about the JavaScript program false?** Yes, four things. `bun` does not read every file as TypeScript (M1). The rule of the two module forms is wider than a `.cjs` and a `.mjs` (M2). An error thrown in an ES module file prints no stack (L1). `bun test` does not run "every" such file the caller can read, and stops at the first it cannot (M5). The import table, the statuses, the figures of fuel, the module lists, the eight error codes and the two `ValueError`s are right (EXECUTED).
2. **Do the names match part 6?** The constant, the files, the double and the marker do. The test it says it replaces does not (M4).
3. **Is each test named, at the right layer, and would it fail?** Named and at the right layer, yes. Each would fail with 127 before the line. The pages' claims beyond the two module lists have no test (M6).
4. **Do the pages say what a caller needs, and nothing false?** M1, M2 and M5 are false lines on the page. M3 leaves out the fact a caller in a shared folder most needs.
5. **Is anything left undecided?** One promise is left to the build's result: a stored `bun:sqlite` database (M7). It works, so it can be decided now.

## Decisions, one line each

- **1, one line of code.** Holds, and has its reason. It does not say what happens when `js` is the last name of the constant, nor the count of `/bin` (M4).
- **2, no row of keywords.** Holds. Both refusals were seen (EXECUTED).
- **3, vfs reads no word.** Holds (EXECUTED for `--inspect`, `-` and `-Xhost-results` in the saved probe; READ, wasiverse `crates/wasiverse/src/lower.rs`, `check`).
- **4, no resolver, hint or warning.** Holds for a bare name. For a path it disagrees with part 6 decision 16 (L2).
- **5, the program's differences stay.** Holds.
- **6, an imported file runs as the starter.** Holds, and matches part 9 decision 17.
- **7, two ways to plant a file.** The two ways are right (EXECUTED). The reason is false (M3).
- **8, `bun test` with no file.** The choice holds. Its description is not what happens (M5).
- **9, modules promised.** Holds. The reason "a short one can be held by a test" is carried out for half of the page (M6).
- **10, the size of text.** Holds: 4 MiB of ASCII cost 19,251 million, and 4 MiB of two-byte characters 13,487 million (EXECUTED), so the figure is the worse case.

## Acceptance criteria, countable as written

- Every test names a file and a node, and states a status, a text or a count. None names a clock.
- `test_the_javascript_words_are_served`: countable; what it replaces is wrong (M4).
- `test_a_run_costs_a_counted_number_of_verb_calls`: countable, and its counts can be written down now (L3).
- `test_a_run_ends_at_its_budgets`: the lowered fuel is not named (L4).
- `test_a_stored_sqlite_database_is_written_and_read_back`: conditional as written (M7).
- `test_the_modules_the_page_names_are_the_programs`: countable, and it needs a fixed form on the page to read (M6).
- The rest: countable as written.

## The diagram and the scope

- **Diagram**: none. [The template](../../templates/spec.md) has no section for one and no part of this work holds one, so this is a note and not a finding.
- **Scope**: one landing, green at its end.
- **Dependencies**: parts 2 to 6, none built, each named with the shape relied on and the order. Part 10 and this part share a test that only part 10 names (L5).

## Scale and the production posture

- The part adds no statement, loop, lock or structure to vfs. Four rows of `/bin`, written once. Clean.
- What grows is a program's file calls, bounded by part 5's 10,000 verb calls and 160,000 file calls. No designed cap.
- The arithmetic holds: ten imports make 23 calls by exact name and 83 without. Each is one verb over the prototype (EXECUTED: 5 verbs for a script and one exact import from `/work`, 11 with no extension, 13 for a missing name).
- `bun:sqlite` writes the whole database for each transaction. The text names it honestly and does not count it (M7).

## Constitution and AGENTS.md checks

- Article 1: the part composes the Entry and adds no sixth thing. Articles 2 to 5: not touched beyond parts 3 to 6.
- No numpy, no cap, no pure-Python path, no clock in a test. The page and its tests change with the code. Clean.

## Premortem

1. A caller shares a folder at `add`, thinking the scripts in it safe because nobody else may change them, and runs another caller's file. M3.
2. An agent writes types in a `.js` file, runs it by `bun` as the page says it may, and is refused. M1.
3. The build of this part deletes part 6's test whole, and Python's words are listed early with no test to say so. M4.

## Findings, most severe first

### M1. `bun` does not read every file as TypeScript

[What the docs must say](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#what-the-docs-must-say) has "`bun` reads every file as TypeScript; the others do so by the extension". EXECUTED: `const n: number = 41` in `s.js`, in `s.mjs`, and in an `m.js` imported by another file each ended 1 with a `SyntaxError` under `bun`. It ran in a `.ts` file, in `-e` and from standard input. The transpiler takes the language from the file's name (READ, wasiverse `guests/js/src/transpile.rs:14`), and an imported file is transpiled by extension alone (`guests/js/c/bootstrap.js`, `__load_module_source`). wasiverse's own manual of `bun` makes the same false statement, and `cat /bin/bun` will show it. Fix text for the page:

> Types are read in a file that ends `.ts`, `.tsx` or `.jsx`, under all four words, and in `bun -e`, `bun -p` and a program `bun` reads from standard input. A `.js` or `.mjs` file that holds types is a `SyntaxError`, under `bun` too, although its manual says otherwise. An import with no extension never finds a `.jsx` file.

Under Left as it is, add: "the manual of `bun`, which says that every file is treated as TypeScript". In `test_one_stored_file_imports_another` or beside it, add `test_types_are_read_by_the_extension_and_in_bun_code`: a `.ts` under `node` runs, a `.js` with types under `bun` exits 1, and `bun -e` with types runs.

### M2. The rule of the two module forms is stated for two extensions and holds for more

The text says that an `import` of a `.cjs` and a `require` of a `.mjs` each end with a `SyntaxError`, and that `await` works in "a `.js` that requires nothing". EXECUTED: an `import` of an `x.js` that sets `module.exports` also fails, "Could not find export 'default'"; `import "./x.cjs"` with no name ends in a `ReferenceError`; a `.js` whose only `require(` stands in a comment is run as CommonJS and its `await` is a `SyntaxError`. What decides is how a file is reached, and for the first file its text (READ, `bootstrap.js`, `runScriptFile`). An agent will meet the `.js` case first, since most stored CommonJS is `.js`. Replace the first and sixth bullets with:

> - **A file is read by the way it is reached, and the two module forms do not cross.** `import` reads any file but JSON as an ES module, and `require` reads any as CommonJS, whatever its extension. So an `import` of a file that uses `module.exports`, `.js` or `.cjs`, and a `require` of a file that uses `export`, each end 1.
> - **The first file is an ES module if it ends `.mjs`, and CommonJS if it ends `.cjs`.** Any other is CommonJS where its text holds `require(`, `module.exports` or `exports.`, in a comment too, and no line that begins with `import` or `export`. `package.json` is not read. `await` outside a function works only in an ES module, and in `-e` code only where a line begins with `import` or `export`.

The page's lines on the two forms and on `await` follow this text. `test_one_stored_file_imports_another` gains one case: `import x from "./x.js"` of a file that sets `module.exports` exits 1.

### M3. A caller who may only add files can plant code, and the text says otherwise

[Decision 7](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#what-stored-code-can-be-imported) gives as its reason that "whoever can plant such a file can already write to the folder". A caller at the rung `add` may create files and may not change another's. EXECUTED over real verbs: a second caller at `add` was refused a write to `/work/x.js` with `vfs.permission_denied`, then stored `/work/x`. The first caller's `require("./x")` ran `/work/x` and not `x.js`. So planting gives a caller something their rung denies them. The page's advice, "a folder only the caller may write to", does not name the rung either. The behaviour is wasiverse's and may stay; the text must say what it is. Replace the reason of decision 7 with:

> Reason for leaving them: both are Node's own order, and vfs adds no resolver (decision 4). The price is that a caller at `add`, who may not change `x.js`, can still take its place in a run of another caller by storing `x`. An import by exact name closes both ways, since a name that is there is the only one asked for. The page says so, and says to run code only in a folder where no one else holds `add` or more.

In decision 8 and on the page, "a folder only the caller may write to" becomes "a folder where no one else holds `add` or more". Add the leak test `test_a_caller_at_add_can_plant_a_file_and_an_exact_import_is_safe`: the second caller at `add` is refused `/shared/x.js` and stores `/shared/x`; `require("./x")` runs the planted file, and `require("./x.js")` runs the first caller's.

### M4. The test this part "replaces" also pins two other programs and the count of `/bin`

[Tests](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#tests) says `test_the_javascript_words_are_served` replaces part 6's test that the words are withheld. Part 6 has one such test, `test_the_served_words_are_24_and_the_words_of_unserved_programs_are_withheld`. It also holds that Python's words are withheld, that `sed` is the shell's, that `UNSERVED_PROGRAMS` holds three names, and that `/bin` holds 136 entries. Part 6 says parts 8, 9 and 11 "each change it". Built as written, those checks are lost or the count fails. Decision 1 also leaves out part 6's rule that the last of the three parts deletes the constant. Fix text for the test:

> `test_the_javascript_words_are_served`, new: four `ShippedWord`s that name `js`, each with its own word's manual. Part 6's `test_the_served_words_are_24_and_the_words_of_unserved_programs_are_withheld` is changed and not removed: JavaScript's four words leave the withheld ones, `js` leaves `UNSERVED_PROGRAMS`, the served words are 4 more and `/bin` holds 4 entries more, 140 where part 9 has not landed and 142 where it has, and its name carries the new number.

Add to decision 1: "Where `js` is the last name in the constant, this change deletes it and its use in `_programs_ready`, as part 6 decision 3 says." Scope then names `src/vfs/base.py` for that case.

### M5. `bun test` with no file stops at the first file it may not read, and takes hidden folders and `node_modules`

[Decision 8](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#what-stored-code-can-be-imported) says it runs every `*.test.*` and `*.spec.*` file that the caller can read. EXECUTED: with one test file that was listed and not readable among three, the run ended 1 with "Permission denied", and no test ran and no count was printed. A folder that refuses its listing is met by the same unguarded walk (READ, `bootstrap.js`, `walkFiles`). The walk ran files in `node_modules` and in a folder whose name begins with a dot, and it never runs a `.cjs` (EXECUTED). A folder with no test file, or a word that names no test, answers 0 (EXECUTED: "0 pass, 0 fail"). Replace the decision's first sentence with:

> **`bun test` with no file named runs every `.ts`, `.tsx`, `.js`, `.jsx` and `.mjs` file whose name ends `.test` or `.spec` before that extension, in every folder under the run's directory, hidden ones and `node_modules` among them, whoever wrote it.** One such file, or one folder, that the caller can see and not read ends the run with 1 before any test runs. No test found answers 0.

`test_bun_test_runs_the_files_it_is_given_and_with_none_every_test_file_below` gains the refused file as a case, with status 1 and no "pass" line. Choice 1 is worded to match.

### M6. Most of what the page says is missing, and how the test reads the page, is held by nothing

Decision 9 gives as its reason that a short list "can be held by a test". The test named reads the two lists of modules alone. The list "What a Node user will miss first" is 14 names and four refusals that wasiverse can change at any release, and nothing fails when it does. The form in which the test finds a list on the page is not decided either. Fix text, to follow decision 9:

> The section holds four lists, each a bullet that begins with a fixed label in bold: **Modules it has**, **Modules it refuses**, **Names it lacks**, **Calls it refuses**. A test takes the names in backticks from the bullet of each label. `console.log`'s `%s` and SHA-1 are told in a sentence and held by a case of their own.

Widen the test to `test_the_names_the_page_lists_are_the_programs`: each module is had or refused as listed; each lacking name is absent, by `typeof` or by the property of its object; each refused call throws or rejects with "not available in the sandbox". Three more lines of the page need a case. An `await` that nothing settles exits 0 and prints nothing after it, in `test_how_a_run_ends`. A `#!` line runs in an ES module and exits 1 in CommonJS. The caller's words after `-e` begin at index 3, in `test_the_words_and_the_input_reach_the_program`.

### M7. Whether a stored database opens is left to the build, and it can be decided now

[Not checked](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#not-checked) lets the build choose between two tests and two pages by what part 4's guard does. EXECUTED over the prototype of part 4's guard and real verbs: one `bun` run made a table and a row in `/work/t.db`, a second read 42 and added a row, and a run that never closed its database left one that a third could read. No journal stood beside either file. The first run made 23 verb calls, 6 writes and 2 deletes among them, for two transactions. Replace the bullet of Not checked with:

> `bun:sqlite` on a stored database was run over the prototype of part 4's guard, and not over part 4 as built: 23 verb calls for a table and a row, 6 of them writes and 2 deletes. If the guard as built refuses it, that is a fault of part 4 and is mended there.

Save the probe beside its output under `probes/release-0.1.0/` so that the text can cite it. The page's line gains: "a transaction makes about ten verb calls, a version of the whole database, and a deleted journal; and each run that opens a database shows one warning, for `/dev/urandom`". The journal's place in the trash and the warning are INFERRED, from part 9 decision 18 and from part 3 decision 21 with part 6 decision 16, so the test asserts them.

### L1. No stack is printed for an error in an ES module file

"1 for an uncaught error or rejection, whose text and stack go to standard error" is true of `-e` and CommonJS. EXECUTED: a `throw` in a `.mjs`, and a rejection, printed `Error: boom` and nothing else, so no file or line is named. Fix text: "whose text goes to standard error, with a stack where the error was thrown in `-e` code or a CommonJS file. An error thrown in an ES module file names no line." The page says it with the statuses.

### L2. A path that is not found leaves a warning of vfs's

Decision 4 says a failed import is no error of vfs's in the `Run`, and that vfs adds no warning. After nine absent `stat`s the program makes one `read` of the missing path. Part 3 decision 21 keeps a refused `read`, and part 6 decision 16 shows it as a warning (READ). Fix text, at the end of decision 4: "An import by a path that is absent or refused does leave one warning in the `Run`, the refused `read` that ends the search, as any refused read does (part 6 decision 16). A bare name leaves none, since no file is asked for." The same line belongs in `test_a_file_the_caller_may_not_read_cannot_be_imported`.

### L3. "File calls" in the Cost table are not wasiverse's file calls

Part 5 defines a file call as one operation wasiverse counts. By that count an import is a `stat`, an open, a read or more, and a close. The table counts the calls of a provider that answers by path. Those equal the verb calls over a handle provider (EXECUTED, the counts above). Fix text: "verb call" for "file call" in the Cost table and in the bullet under it, and in Tests: "The table above was counted over a provider that answers by path, and each call is one verb: 3 for a script in its folder, 2 more for an exact import, 8 more with no extension, 10 more for a folder, and 10 more for a missing name."

### L4. The lowered fuel of a test is not named

A start spends 47 million, so a fuel below that never reaches the loop and still answers 137. Fix text: "a loop under a fuel of 100,000,000, after a line it printed, answers 137 and keeps the line". The loop ended at that figure (EXECUTED).

### L5. The test this part shares with part 10 is not named

Part 10 decision 17 leaves `test_a_node_script_runs_by_its_first_line` to whichever of the two lands second. Fix text, under Builds on: "Part 10 may land before or after. Where it is on `dev` first, this part writes its `test_a_node_script_runs_by_its_first_line`, with an ES module, since a `#!` line in a CommonJS file is a `SyntaxError`."

### L6. Two small gaps of the page

- After `bun run s.js` the caller's words also begin at index 3 (READ, the saved run probe). The page names `-e` alone. Fix text: "where `process.argv` begins after `-e` and after `bun run`".
- The error for a package has no `code` (EXECUTED: `undefined`), so the common check for `MODULE_NOT_FOUND` fails. Fix text, after the line on codes: "The error for a package, or for a module that does not exist, has no `code`; test its message."

## Checked and found clean

- The outcome's three commands print what the text shows (EXECUTED, outside vfs).
- The import table: the saved output read against it, and four of its rows run again over real verbs with the same calls.
- The two module lists and the nine refusals are the program's own tables (READ, `bootstrap.js`, `BUILTINS` and `REFUSED_MODULES`). `node:` before a refused name is refused the same way (EXECUTED).
- The eight error codes (READ, wasiverse `guests/js/c/fs_io.c:37-45`).
- `catch` does not catch the end of memory, for one large allocation and for many (EXECUTED).
- `node`, `bun`, `js` and `qjs` have no row in the shell's table of hints, so none is owed a removal (READ, `src/vfs/shell/unavailable.py`). `npm` and `npx` are there as cited.
- `test_an_imported_file_has_the_rights_of_who_started_the_run` is a true leak test, with a control.
- A note: a second match, such as a planted `x.ts` beside `x.js`, stops another caller's run and runs nothing. It is a nuisance and no leak.
- A note: choices 1 and 2 take the side that can be reversed. Nothing found asks for the other.
- Not reached: Postgres, macOS and Windows, a session, a real run under part 5's meter, and JSX beyond one element.

## Disposition

Answered on 2026-12-22 in the text of part 11. Every finding is taken. Each claim marked EXECUTED above was run again by a saved probe, with the same result but for the points noted.

- **M1**: taken. The page's line, the entry under Left as it is, and `test_types_are_read_by_the_extension_and_in_bun_code` are in. The run probe holds the seven cases.
- **M2**: taken with the review's two bullets, and the case of an `import` of a `.js` that sets `module.exports`.
- **M3**: taken. Decision 7 has the reason given, decision 8 and the page name the rung `add`, and the leak test is in. The verbs probe holds the case.
- **M4**: taken. The new test stands beside part 6's, which is changed and not removed; decision 1 and Scope hold the deletion of the constant and `_programs_ready`. Added: where this part lands last, the changed test asserts the words and the count alone.
- **M5**: taken. Added: the code outside a test in the files before the refused one has already run, since the files are run in turn; and the walk makes two `stat` calls for each folder.
- **M6**: taken as decision 10, with the four labelled lists, the wider test and the three further cases. Added: each name of the third list is written as an expression a test can hand to `typeof`, so `fs` callbacks and streams became `fs.readFile` and `fs.createReadStream`.
- **M7**: taken. The probe is saved as [a_javascript_run_over_vfs_verbs](../probes/release-0.1.0/a_javascript_run_over_vfs_verbs.py) beside its output. The journal's place in the trash is now EXECUTED. A transaction after the first made eight verb calls, so the page says "eight or more" and not "about ten". The warning is still INFERRED, and the test asserts it.
- **L1**: taken. Added: the stack of an error in a CommonJS file names `<input>` and a line two too high, so it names no file either.
- **L2**: taken, for a named caller. The test asserts the warning.
- **L3**: taken. The Cost table and the test count verb calls, and the counts are written down.
- **L4**: taken.
- **L5**: taken, under Builds on.
- **L6**: taken, both.

## Round 2

2026-12-22, the last round, on the text of part 11 in the working tree over `d1594fb9`, with parts 2, 3, 4 and 6 as they stood beside it. The box was 15 minutes, and it was kept. One more probe was run outside the repository, on wasiverse 0.1.0 over the write prototype of part 4: the names and calls of decision 10, a walk of `bun test` over a folder held at `list`, and a save refused at its close. The output of `a_javascript_run_over_vfs_verbs` was read against the text and was not run again.

### The earlier findings

- **M1**: closed.
- **M2**: closed.
- **M3**: closed. The saved probe shows the plant and the exact import that avoids it.
- **M4**: closed. The counts, 139 and 141, agree with part 6 decision 6, the test's name with part 6's, and `served_words` with part 6 decision 2. The disposition's `_programs_ready` is out of date, and the spec's text is right.
- **M5**: closed but for two details, L7 and L8 below.
- **M6**: closed. Each of the 12 names is `undefined` by `typeof` in an ES module that imports `fs`; each of the five calls names the sandbox; `console.log("%s", 1)` prints `%s 1` (EXECUTED).
- **M7**: closed. The test's claim of no warning agrees with part 3 decision 21 and part 6 decision 16 (READ). The disposition's last sentence is out of date, and the spec's text is right.
- **L1 to L6**: closed.

### M8. A save refused at its close shows a JavaScript program no error, and the page says it shows `EIO`

New to this round, and missed in the first. [What the docs must say](../part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md#what-the-docs-must-say) says that an error's `code` is `EIO` for a write refused because the file changed. The probe behind that line refused the write itself, over a provider that answers by path. In vfs the save is made when the file is closed, and the program does not look at what `close` answers (READ, wasiverse `guests/js/c/fs_io.c:193`). EXECUTED over real verbs: a program read `t.txt`, another caller changed it between the open and the close, and `writeFileSync` returned with no error. The run printed "no error" and exited 0, and the file held the other caller's text. Only a change made before the open is shown as `EIO`. Parts 4 and 6 already say that `node` can exit 0 when a save was refused, so this page would contradict its neighbour on a lost save. Fix text, for the end of the second sentence of "Files and modules", in place of "a write refused because the file changed among them (EXECUTED)":

> and `EIO` for any other. A file that changed before the program opened it to write is refused with `EIO`. **A save refused later, when the file is closed, shows the program no error: `writeFileSync` returns, the run can exit 0, and the file is not saved.** The warning in the `Run` is the only sign, so read the warnings.

Add to "What the program does": "**A refusal at the close of a file is not seen.** `writeFileSync` returns and the run can exit 0 with nothing saved (EXECUTED, part 4's prototype). Part 4 decision 23 keeps the refusal, and part 6 shows it as a warning." Under Left as it is, "Four facts" becomes "Five facts", with: "an error for a refused `close`, which the program now drops". Add the test `test_a_save_refused_at_its_close_exits_0_and_leaves_a_warning`: a second caller changes the file between the open and the close; the status is 0, the `Run` holds one `vfs.conflict` warning at the path, and the other caller's text stands.

### L7. A folder the caller may only list does not stop `bun test`

Decision 8 says that one folder the caller can see and not read ends the run with 1. The line came from the first round's fix text, and it is wrong. A folder held at `list` is listed, and a run over one with no test file in it exited 0 with its tests passed (EXECUTED). Fix text: "One such file that the caller can see and not read, or one folder whose listing is refused, as by a policy, ends the run with 1 before any test runs".

### L8. The verbs of the walk are not two `stat` calls for each folder

That count is of a provider that answers by path. Over verbs the walk made one `stat` for each entry, and for each folder one `read` and one `ls` more (EXECUTED). Fix text for decision 8: "The walk makes one `stat` for each file and folder. For each folder it makes one `read` more, and one `ls` for each page of its names". The Cost bullet that says each call the import probe counted is one verb still holds, since it speaks of imports.

Disposition of round 2, on 2026-12-22: M8, L7 and L8 were applied with their fix text, in "What the program does", decision 8, "Left as it is", Tests and "What the docs must say". No third round is held; the amended text is built.

## Verdict

Not yet: M8 stands. It is a line of the page, a line of the facts and one test, with fix text above, and it changes no decision. M1 to M7 and L1 to L6 are closed; L7 and L8 are write-ins.
