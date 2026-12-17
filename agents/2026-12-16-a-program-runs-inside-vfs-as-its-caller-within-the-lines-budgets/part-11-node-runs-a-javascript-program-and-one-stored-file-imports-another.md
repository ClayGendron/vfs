# `node` runs a stored JavaScript program as its caller on QuickJS-ng, not Node.js, and one stored file imports the file beside it

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-11-spec-review.md), "Not yet" both times) and amended on 2026-12-17 to answer both, the second review's fix text written in; nothing is built. Checked against `eace1796` of `claude/dreamy-clarke-8bngqn` and wasiverse's `wasiverse-build` at `b79f2eb`. It is part 11 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), with [part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) as its model. **wasiverse's JavaScript program has never been built or run in this environment**: its build needs a download host not reachable here. So every fact about it is READ in wasiverse's sources with its file and line, or INFERRED, reasoning where QuickJS-ng's own source would settle it; none is EXECUTED. EXECUTED names a probe under [probes/part-11/](probes/part-11/), beside its output: [the vfs probe](probes/part-11/part_11_what_vfs_answers_today_for_node_bun_qjs_and_js.py); [the absent probe](probes/part-11/part_11_what_wasiverse_does_with_a_javascript_word_whose_files_are_absent.py), against the built wheel with the Python set alone; and the review's [walk probe](probes/part-11/review_what_a_walk_from_a_folder_finds_that_its_caller_never_named.py), re-run.

## The outcome wanted

A caller keeps a JavaScript program in vfs and runs it, from a line or from Python, over its own files.

```
$ cd /work
$ cat report.mjs
import { total } from "./helpers.mjs";
import fs from "node:fs";
const rows = JSON.parse(fs.readFileSync("sales.json", "utf8"));
fs.writeFileSync("out.json", JSON.stringify(total(rows)));
$ node report.mjs                      # one exec of /bin/node; each file call a verb as the caller
$ node -v
wasiverse-js 0.1.0 (QuickJS-ng 0.18.0 + OXC; sandboxed node compatibility)
$ node -e 'require("node:child_process")'
Error: node:child_process is not available in the sandbox      # the program's own error and its stack, status 1
```

The same from Python: `await fs.exec("/bin/node", ["report.mjs"], cwd="/work", authority=alice)`.

`node` is QuickJS-ng with Node and Bun interfaces, not Node.js; `./helpers.mjs` is read as the caller; every file call is a verb judged as the caller, and the run ends at the line's budgets.

## Builds on

- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build: served words (decision 1), `run_word` and its refusals (9, 10), `PROGRAM_KEYWORDS` and `CLOSED_KEYWORDS` (11, 12), `argv` (13), `cwd` (14), the environment (15), input gathered whole (8), the `Run` (16).
- **[Part 7](part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md)**: each word's manual (decision 2); `node --help` prints it (10).
- **[Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)**: a `#!` line reaches `run_word` with argv `[argument?, path, *words]` (decision 8); its decision 17 gives its node test to whichever part lands second.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `memory_bytes` (decision 6), `verb_calls` (7), `hold_bytes` (11), `ENDS` and a program's own out-of-memory (23, 24). **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: the marker `programs("js")` (decision 22), the gate holding every program (24 to 26). **Parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: each file call one verb as the caller, the errno table, `/dev/stdin` answering `EINVAL` (part 3 decision 25), `rename` as amended on 2026-12-17 (part 4 decision 16).
- **[Part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md)**: decisions 5, 6 (as widened on 2026-12-17), 13 and 18, re-decided by none of this part's.
- **wasiverse at `b79f2eb`, READ**: `artifacts.toml:55-72` and `guests/js/` (`c/main.c`, `c/fs_io.c`, `c/host_door.c`, `c/bootstrap.js`, `build.sh`). **222**: the start step entering `cwd`, one `stat` but at `/` (decisions 7, 8). **224**: `js` and `qjs` share a manual, `node` and `bun` have their own, `DIFFERENCES` names the implementation and the classes refused (decisions 5, 9).
- **wasiverse's specification 226**, reviewed, not built: 1, no search path; 2, a relative name resolves against the importing file, as given, then `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.json`, `/index.ts`, `/index.js`, `-e` from `cwd`; 3, a bare name refused, `Cannot find module`, no file call, a command-line script a path; 4, two matches refused, the exact name and a file over an index winning; 5, `.json` parsed; 6, no `.js`-to-`.ts` mapping.
- **The plan's choice 3, as it stands**: no second JavaScript host; this part waits for the program's first build.
- **The order**: after part 6, which reaches `dev` with part 7; independent of part 9; beside or after part 10 (its decision 17). 222 decision 8 rebuilds the `js` guest and part 2 decision 24 holds every program on the gate, so the release part 2 pins holds a built `js`; if it cannot be built, every part's gate waits, not this part alone (the plan's choice 3).

## What this part asks of wasiverse

1. **Specification 226 built, in the release part 2's decision 1 pins, which is the first release that holds a built JavaScript program run by 226's criteria 1 and 2.** Evidence: the resolver of `b79f2eb` reads a bare name (READ, `guests/js/c/bootstrap.js:1059-1065`, `:1079`, `:1093`), takes `.ts` before `.js` (`:1042-1052`) and compiles an imported `.json` (`:1080`). While it is not met, decision 12 holds.
2. **A `#!` first line in a file the program runs as CommonJS is read as a comment, as Node reads it.** Evidence: READ, `bootstrap.js:1129-1133`, `:1102-1104`: a CommonJS file, and every `require`d file, is wrapped in `new Function(…, code)`; INFERRED from the language, where a hashbang is a comment only at the start of a Script or Module, that a `#!` there is a `SyntaxError`. While it is not met, such a script fails in the program's words, status 1, and the page says to write a `#!` script as an ES module.
3. **A word beginning `-` that the program does not take is refused as an unknown option, with no file call.** Evidence: an unknown first word is run as a script path (READ, `bootstrap.js:1195-1208`), so `node --inspect x.js` looks for `/work/--inspect`. While it is not met, the page lists the words taken and says any other is read as a file name.

wasiverse's repository is changed by its own work; this part edits nothing there.

## Terms

The plan's and parts 2 to 10's hold. **The JavaScript program**: the catalogue program `js`, run by `node`, `bun`, `qjs` and `js` (the JavaScript words). **An import**: an `import` or a `require` naming a module. **A relative name**: one beginning `.` or `/`; **a built-in**: a module the program holds, with or without `node:` (`bootstrap.js:1013-1036`); **a bare name**: any other.

## What the code does today

### vfs

EXECUTED, the vfs probe, `alice` holding `read_write` at `/work` under the posture `none` at `/`:

- `exec` of `/bin/node`, `/bin/bun`, `/bin/qjs` and `/bin/js` answers `vfs.not_found`, 127; typed in a line each is "command not found", 127, with no hint (`npm` and `npx` keep theirs, `src/vfs/shell/unavailable.py:69`); a `#!` line naming one answers 126, "bad interpreter"; `add_tool` named `node` is taken, which part 6 decision 4 refuses.

### wasiverse, the built wheel

EXECUTED, the absent probe:

- The four words resolve to `js`: `exec_model` `command`, `has_host_door` true, `supports_snapshots` false.
- `run_async` of each raises `ArtifactsMissing` with no provider call, socket or host path: part 5's `files_gone`.
- `run_async` rejects `local_imports=` with `TypeError` and takes `results=True` for `node`; `snapshot` is a `bool` without effect for `js` (READ, `_runner.py:908-909`).
- **`-Xhost-results` and `-Xhost-results=figures` as a leading word are refused with `ValueError` for `node` and for `perl`**, (`_results.py:45-52`, `_runner.py:959`). Part 9 decision 6, widened on 2026-12-17 from this fact, refuses them for every program by wasiverse's scan, so `node -Xhost-results x.js` answers `vfs.invalid`, 2, before a place, and `node -e 1 -Xhost-results` reaches the program.

### What the JavaScript program provides, READ

QuickJS-ng 0.18.0 with a bootstrap defining Node and Bun interfaces (`main.c:1`, `:420-421`); no V8, libuv or npm.

| Area | Provided | Not provided |
|---|---|---|
| Language | ES modules and CommonJS (`bootstrap.js:1129-1136`); TypeScript, TSX and JSX transpiled by OXC by the file's extension, and always under `bun` (`:1127`) | `import.meta.url` and `import.meta.dirname`: the loader sets no `import.meta` (`main.c:269-295`), so an ES module names its own folder by `process.argv[1]` alone; `__dirname`, `__filename`, `module` and `exports` exist in a file run as CommonJS only; `require` is a global in an ES module too; an `import` of a `.cjs` compiles it as an ES module and a `require` of a `.mjs` fails, so the two kinds do not cross (`bootstrap.js:1079-1108`) |
| Globals | `console` with `log`, `info`, `debug`, `dir`, `warn`, `error` (`:291-298`); `process`, `Buffer`, `TextEncoder`, `TextDecoder`, `atob`, `btoa`, `URL`, `URLSearchParams`, `structuredClone` of plain values, `crypto.getRandomValues` and `randomUUID`, `performance.now`, `queueMicrotask`, `setTimeout`, `setImmediate` and their clears, `require`, `Bun` | `setInterval`, `global`, `console.table`, `console.time`, `%s` substitution, `process.on`, `process.nextTick`, `AbortController`, `EventTarget`; `process.hrtime()` answers `[0, 0]` and `process.exit()` exits 0 whatever `exitCode` holds (`:804`, `:810`); `Buffer`'s integer read and write methods, and its `slice` copies (`:161-224`); `fetch` exists and rejects (`:360-362`) |
| Built-ins, `node:` optional | `fs`, `fs/promises`, `path`, `process`, `buffer`, `url`, `util`, `crypto` (md5, sha256, sha512, HMAC), `zlib` (synchronous gzip and deflate), `assert`, `assert/strict`, `events`, `querystring`, `os`; `bun:sqlite`, `bun:test`, `wasiverse:host` (`:1013-1031`) | refused: `child_process`, `net`, `http`, `https`, `dgram`, `tls`, `dns`, `worker_threads`, `cluster` (`:1001-1011`); absent: every other, `stream`, `readline`, `timers`, `vm` and `module` among them |
| `fs` | synchronous and promise forms of whole-file read, write and append, `existsSync`, `stat`, `lstat`, `readdir`, `mkdir` (recursive too), `unlink`, `rmdir`, `rename`, `copyFile`, `rm` (`:535-599`) | callbacks, descriptors (`openSync`, `readSync`), streams, `watch`, `withFileTypes` (`:557`); `node -` reads a file named `-` |
| `process` | `argv` (the word, then the words as given), `env`, `cwd()`, `chdir()`, `exit(n)`, `exitCode`, `stdout.write`, `stderr.write`, `stdin.readAllSync()` (`:799-815`) | `stdin` as a stream; an absolute `argv[1]` |
| Files | wasi-libc's `open` then `read` to the end, `stat`, `opendir`, `mkdir`, `unlink`, `rmdir`, `rename` (`fs_io.c:96-290`); an error carries `code` for eight errnos and `EIO` for any other (`fs_io.c:32-48`) | links, times, permissions |
| Time | `setTimeout` runs after the program's own code, the instance sleeping until it is due, a host step wasiverse caps at its deadline and one sleep at a day (`bootstrap.js:339-358`, `fs_io.c:377-395`, `:382`; `_runner.py:730-739`) | |
| Ends | 0; 1 for an uncaught exception or an unhandled rejection, its message on standard error (`main.c:422-444`); `exit(n)` as `n & 255` (`fs_io.c:338`); a non-zero `exitCode` (`main.c:446-453`) | |
| Limits of its own | the JavaScript stack, 2 MiB, so deep recursion is a catchable `RangeError` (`main.c:387-389`); an 8 MiB WebAssembly stack (`build.sh:96`) | no heap limit: QuickJS's allocations are bounded by the run's memory alone (`main.c:380-402`) |

## The problem

A caller typing `node script.js` expects Node.js and is not told it is QuickJS-ng; the forms, imports, their cost and what runs unnamed are undecided, and none of it has run here.

## Decisions

### The row

1. **`PROGRAM_KEYWORDS["js"]` is `MappingProxyType({})`.** A run of a JavaScript word is handed exactly part 6's keywords and the budget's. Reason: no keyword of `run_async` applies to this program alone (READ, `tests_wasiverse/public_api.txt:70`): `snapshot` and `local_imports` are Python's, `import_path` is closed (part 6 decision 12), `results` and `figures` send values to the host, which the plan leaves out, though wasiverse takes `results=True` for `node` (EXECUTED, the absent probe), and `determinism` would fix every caller's clock and seed (part 9 decision 4). Empty, not absent, since part 6 decision 12 and the plan's seam say parts 9 and 11 each add one row.
2. **The run's memory is part 5's `memory_bytes`, 256 MiB, and no figure is the JavaScript program's own.** The program sets no heap limit (READ, `main.c:380-402`); a failed allocation is QuickJS's `InternalError: out of memory`, status 1 uncaught (part 5 decision 24). A whole-file read holds the file about four times at once (READ, `fs_io.c:96-134`, `bootstrap.js:536-540`). The text codecs are JavaScript loops (READ, `bootstrap.js:30-78`): `utf8Decode` appends a character at a time, and `Buffer.from`, `TextEncoder.encode` and a hash of a string push each byte to an array first, so decoding and encoding cost fuel and memory in proportion to the bytes; P5 and P6 measure them, and the reference page gives the measured size a run reads and parses at the defaults. No size is promised before then; a host raises `module_memory_bytes` and `fuel`. Reason: part 5 bounds a program by the line's budget and adds no keyword (its decision 3); P5 and P6 can overturn it.

### What each word runs

3. **vfs reads no word of a JavaScript run, and each form is the program's** (part 9 decision 5's rule; READ, `bootstrap.js:1171-1211`, `guests/js/README.md:9`):

    | The words | What runs | Its relative imports resolve from | Verb calls before the program's own |
    |---|---|---|---|
    | `node FILE [args]`, `qjs …`, `js …` | `FILE`, a path from `cwd`, tried as given and then with the candidates of 226 decision 2; CommonJS if it ends `.cjs`, or, not ending `.mjs`, uses `require(`, `module.exports` or `exports.` and has no line beginning `import` or `export`; else an ES module (READ, `bootstrap.js:1129`); an imported file is always an ES module | `FILE`'s folder | 2 `stat` and 1 `read` a MiB of `FILE` |
    | `bun FILE`, `bun run FILE` | the same, transpiled as TypeScript whatever its extension | `FILE`'s folder | the same |
    | `-e CODE`, `--eval CODE`; `-p`, `--print` | `CODE`; `-p` prints its value | `cwd` | none |
    | no words | the program read from standard input; empty input exits 0 | `cwd` | none |
    | `bun test [FILES]` | each file's `bun:test` cases; with none, every `*.test.*` and `*.spec.*` file under `cwd` | each file's folder | one `stat` an entry and a listing a folder of the tree under `cwd`, with no `FILES` (decision 16) |
    | `-v`, `--version` | one line naming QuickJS-ng 0.18.0, 0 | | none |
    | `--help` | the manual, by part 7 decision 10 | | none |
    | any other word beginning `-`, but `-Xhost-results` and `-Xhost-results=figures` among the leading words, which part 9 decision 6 refuses | read as `FILE` (item 3 of the asks) | | up to 9 `stat` and a refused `read` |

    Every form pays 222 decision 7's `stat` of `cwd` where it is not `/`. `process.argv` is `[word, *words]`, so `process.argv.slice(2)` is a script's words, as in Node, and under `-e` `process.argv[1]` is `-e`, where Node's holds the first word after the code; under `bun run FILE` it is `["bun", "run", FILE, *words]`, so `slice(2)` begins with `FILE`, where Bun's begins with the words. Reason: a second parser in vfs could disagree.
4. **`qjs` and `js` are this program, not QuickJS's own `qjs`, and `bun` differs from `node` in three things alone.** `qjs` and `js` behave as `node`: there is no `std` module, `os` is Node's `os` and not QuickJS's (READ, `bootstrap.js:1027`), and there is no `--std`, `-m` or `-I` (`:1175`). `bun` adds `run`, `test` and TypeScript for every file and every `-e`. Reason: the words are aliases of one program.
5. **Standard input is the gathered input, whole, read by `process.stdin.readAllSync()` or as the program.** `fs.readFileSync(0)` reads a stored file named `0` in `cwd`, and `/dev/stdin` answers `EINVAL` (part 3 decision 25); neither reads the input. There is no stream form. Reason: input is gathered whole (ruled 2026-12-16; READ, `fs_io.c:75-94`, `bootstrap.js:813`, `:1182-1185`).

### What vfs says `node` is, and what an unsupported thing answers

6. **vfs says what `node` is in two places and adds nothing to a run.** The manual is wasiverse's text as part 7 serves it (224 decisions 5, 9), and `documentation/reference/programs.md` gains "JavaScript" ("What the docs must say"). vfs adds no hint and no warning. Reason: a manual is one pinned text a word naming no embedder (224 decision 12); a warning on every run is noise every caller pays.
7. **An unsupported thing answers the program's own error and status, never a vfs error.** A refused built-in throws `Error: <name> is not available in the sandbox`; an absent module `Cannot find module '<name>'` with 226 in the pin, and before it the error of a failed read of that name in `cwd`; an absent global a `ReferenceError`; an absent method a `TypeError`; `fetch` a rejected promise; `Bun.spawn`, `Bun.serve` and `Bun.$` throw (READ, `bootstrap.js:1068-1070`, `:1089-1090`, `:945-949`, `:994-997`). Uncaught, each is status 1 with its message on standard error, `success` true, no error (part 6 decision 16). Reason: the program's words name what failed in a JavaScript author's terms; vfs has no second parser (decision 3).
8. **A run's status is the program's: 0, 1 for an uncaught exception or rejection, `exit(n)` as `n & 255`, or a non-zero `exitCode`; part 5's table for every other end.** A trap the program does not catch is part 5's `trapped`, 134. Reason: Node also answers 1 for an uncaught exception; part 5 decision 23 owns every end that is not an exit.

### Imports

9. **A stored file imports another by 226's rule alone, and vfs adds no search path.** A relative name resolves from the importing file's folder (226 decision 2), code from `-e` and standard input from `cwd`, `FILE` from `cwd` (226 decision 3); a bare name reads nothing; there is no `node_modules` search (226's scope; the plan's "left out"). vfs passes no `import_path` (part 6 decision 12), and the program reads no variable that names code: it reads `HOME` alone, for `os.homedir()` (READ, `bootstrap.js:794`), so `NODE_PATH` and `NODE_OPTIONS` change nothing; a `package.json` is never read (READ, `bootstrap.js:1039-1065`). Reason: ruled 2026-12-16, JavaScript loads the file beside it by its own language's rule; 226 decision 1.
10. **An imported file runs with the rights of the caller who started the run, whoever wrote it.** This is part 9 decision 13, unchanged. The reach is narrower than Python's: with 226 built, and outside `bun test` with no files (decision 16), a run reads code only from a file a relative name or one of its candidates names: never a bare name (226 decision 3) and never a `.json` as code (decision 5); two files among the six extensions, or two index files, are refused (decision 4), but a file named exactly as written runs before every candidate, and a file before a folder's index, so a writer of the folder can plant `helper` beside `helper.js`, or `lib.js` beside `lib/`, and it runs in their place, as in Node. With `-e` and standard input a relative name resolves from `cwd`, so whoever may write `cwd` writes what `./x` names. Reason: a check by writer would be a second rights model no verb has (part 9 choice 2).
11. **A program's start and each import cost a counted number of verb calls, each judged as the caller, pinned in a test once the program runs.** READ from `bootstrap.js:1039-1057`, `:1085-1097`, `:1123-1137` and 226 decisions 2 to 4, checked by P1: `FILE` named with its extension costs 2 `stat` and 1 `read` for a file of up to 1 MiB, and one `read` more a MiB (part 3 decisions 9, 11); an import named with its extension the same; an import with no extension one `stat` for each candidate that is absent and two for each that exists (`existsSync`, then `statSync`, `:1053-1054`), at most 18 for the nine candidates of 226 decision 2, 11 for a folder's `index.js`, and its reads; a built-in and a bare name none; a file is read once a run by each of the two caches, an ES module's and `require`'s, and the file named on the command line, in neither, again if imported. `-e` and standard input cost none at `/`. Every form adds 222 decision 7's `stat` of `cwd` elsewhere. Where P1 measures other counts, the test and the Cost carry those; an import costing more `stat` calls than its candidates allow returns this part for amendment. Reason: the plan's Cost rule.
12. **If the pinned release does not hold 226, the four words still run by part 6, and the tests of 226's refusals wait.** Without it, `programs.md` states the resolver's hazards: a bare name reads that file in `cwd`, or beside the requiring file under `require`; a planted `helper.ts` runs in place of `helper.js`; an imported `.json` is compiled as code (READ, the asks' item 1); an absent built-in such as `node:stream` is a bare name, which reads a stored file of that name in `cwd` (EXECUTED, the walk probe: vfs stores `/shared/node:stream`). `test_a_stored_file_imports_the_file_beside_it` is written on every pin, with the cases the resolver of `b79f2eb` and 226 agree on: an ES module importing `./helpers.mjs`, CommonJS requiring `./helper.cjs` and a folder `./lib/` holding `index.js` alone, and `-e` resolving `./helper.cjs` from `cwd` (READ, `bootstrap.js:1039-1041`, `:1063`, `:1093`, `:1124`). Its extensionless `.ts`, its `.json` both ways, `test_a_bare_or_ambiguous_name_reads_nothing_and_runs_nothing` and the extensionless counts land with the commit that moves part 2's pin to a release holding 226. Reason: vfs cannot change what the program reads, only what it promises; unlike Python without 223 (part 9 decision 18), the relative import works on the pin, so its test is not withheld.

### What a run reaches and leaves

13. **Each `fs` call is parts 3 and 4's verbs, as the caller.** `readFileSync` is one `read` a MiB (part 3 decision 11); `writeFileSync` one `stat` and one `write` at its close (part 4 decisions 1, 9); `appendFileSync` one `write(append=True)` (part 4 decision 18); `renameSync` part 4 decision 16 as amended on 2026-12-17; a recursive `mkdirSync` one `stat` an ancestor and a `mkdir` each missing one (READ, `bootstrap.js:522-534`). An error's `code` names eight errnos, and every other, part 4's `ESTALE` and part 5's `EDQUOT` among them, is `EIO` with its own text in `message` (READ, `fs_io.c:32-48`).
14. **`os.tmpdir()` is `/tmp` whatever `TMPDIR` names, and vfs hands nothing to change it.** A temporary file is a write at `/tmp/…` as the caller (READ, `bootstrap.js:793`). Reason: the function reads no environment.
15. **`bun:sqlite` reads and writes a stored database as any file, and `:memory:` makes no file call.** Its SQLite uses the `unix-none` VFS with no write-ahead log (READ, `build.sh:70-78`), so a transaction writes and deletes a journal and commits the whole body at its sync (part 4 decision 1); a body over `hold_bytes`, 64 MiB, answers `EFBIG`, and a file another run changed meanwhile `ESTALE` (part 4 decision 12), an I/O error to SQLite.
16. **`bun test` with no files walks the whole tree under `cwd` as the caller and runs every test file it finds, whoever wrote it; `verb_calls` ends a large walk.** `Bun.Glob.scanSync` walks the same way. One `stat` an entry and a listing a folder (READ, `bootstrap.js:919-929`, `:1141-1145`); in a tree of more than about 10,000 entries the run answers 137 at `verb_calls` (part 5 decision 7). Each file the walk finds whose name ends `.test.` or `.spec.` and one of `ts`, `tsx`, `js`, `jsx`, `mjs` is run as the caller, whoever wrote it (READ, `:1139-1150`): in a shared folder, another caller's test file; at `cwd` `/`, the default of a direct call, every readable test file of the namespace (EXECUTED, the walk probe: `alice`'s walk of `/shared` finds `bob`'s `lib/planted.test.js`). The walk also enters `/trash`. A test file deleted at the root is a child of `/trash` and runs as the caller; an entry deleted below a folder is listed there at a trash path deeper than a child, the name a program is handed for it is its last name (part 3 decision 14), and that name joined to `/trash` answers `vfs.not_found` (EXECUTED, [the trash probe](probes/part-3-trash/part_3_what_a_listing_of_the_trash_names_and_which_of_those_names_answer.py): `/trash/top.spec.js` reads, `/trash/shared/gone.spec.js` is listed, `/trash/gone.spec.js` is not found). `walkFiles` then throws `ENOENT` at its `lstat` before any test file runs, and the run ends with status 1 (INFERRED, `bootstrap.js:922-924`, `:1139-1150`); P13 runs both cases. vfs does not prevent it: refusing is choice 1's other side. The reference page says to name the files, or run it in a folder only the caller may write, never at `/`. Reason: the walk is the program's; vfs bounds it by the line's budget, caps nothing, and states what runs.
17. **Nothing of one run reaches the next.** Each run is a new instance (the plan's choice 9), and `Math.random` is seeded from WASI's `random_get` at each start (READ, `bootstrap.js:5-27`). A file a run writes is the caller's file and outlives it.
18. **The door answers "host door is not enabled in the sandbox" until part 13 passes `tools=`.** `wasiverse:host`'s `call` throws that error (READ, `host_door.c:59-61`). Reason: part 6 decision 12 gives `tools=` to part 13 alone.

### The build

19. **The build starts by running these probes on the first release holding the built program, before any code; each goes under `probes/part-11/`, and a result that differs returns this part for amendment.** Each runs through `run_async` with part 9's prototype provider, `programs("js")` installed:

    | Probe | What it runs | Decisions it can overturn |
    |---|---|---|
    | P1 | `node /work/x.mjs`, `node x.mjs` at `cwd="/work"`, `-e`, standard input, an import with and without its extension, a CommonJS `require`: the provider calls and verb calls of each | 11, the Cost |
    | P2 | one line of each row of "What the JavaScript program provides" | 3, 4, 6's page |
    | P3 | each unsupported thing of decision 7, and `node --inspect x.js` | 7 (a trap or a `ValueError` there would be part 5's end, not the program's), item 3 of the asks |
    | P4 | 226's criteria 1 and 2 through vfs: relative, extensionless, `.json` both ways, bare, ambiguous | 9, 10, 12 |
    | P5 | the least `memory_bytes` that runs `console.log(1)`, `readFileSync` of a 10 MiB UTF-8 file with `"utf8"`, `Buffer.from` of a 10 MiB string and `JSON.parse` of the file; a 300 MiB allocation at 256 MiB | 2 (exit 1, not a trap) |
    | P6 | fuel of `console.log(1)`, of a tight loop, and of `readFileSync` of 1 MiB and 10 MiB with `"utf8"`; `setTimeout(f, 60000)` under a 1 s deadline | 2, 8 |
    | P7 | `writeFileSync`, `appendFileSync`, `renameSync` over a file, `mkdirSync` and `rmSync` recursive: their rows | 13 |
    | P8 | `bun:sqlite` on a stored file: a transaction, its journal, a second run changing the file between | 15 |
    | P9 | `process.stdin.readAllSync()` with gathered input; `fs.readFileSync("/dev/stdin")` | 5 |
    | P10 | each status of decision 8, `exit(300)` and a top-level `await` in a `.mjs` | 8 |
    | P11 | a `#!/usr/bin/env node` file as an ES module and as CommonJS; `#!/usr/bin/node -e` | item 2 of the asks; decision 20; part 10's node test |
    | P12 | a run by `alice` of `bob`'s `/shared/main.mjs` importing `./helper.mjs` | 10 |
    | P13 | `bun test` with no files at `cwd="/"`, once with a test file deleted at the root in the trash and once with one deleted from `/shared`: the names `readdir` hands for `/trash`, and whether any test file runs | 16, the Security, the docs |

    P4 runs first, since it decides which half of decision 12 is built; then P11, on which part 10's test and the plan's outcome rest; then P1, whose counts the Cost and the counted test take; then P5 and P6; the rest in any order. Reason: a READ decision first meets the program here, and is changed in this text before the code, never by it.
20. **The pull request follows part 6 and lands on a release holding the built program; `test_a_node_script_runs_by_its_first_line` is written here where part 10 is on `dev`.** Its refusal tests land by decision 12. Part 10's node test is a file the program takes as an ES module: it ends `.mjs`, or uses no `require`, `module.exports` or `exports.` (READ, `bootstrap.js:1129`). Where P11 shows an ES module's `#!` line is not skipped either, item 2 widens to every file, the test is not written, the plan's outcome line for `./summarise.mjs` is to be struck, and part 10 is unchanged: it serves the word, whose run fails in the program's words, and its decision 12 gives what `node` does with a file to this part. Through part 10's argv, `#!/usr/bin/node -e` evaluates the script's path as code (INFERRED, `:1195-1208`). Reason: the plan's order, "226, and a first build of the JavaScript program, by part 11"; part 10 decision 17.

## Cost

The multiplier is the verb call, with the plan's 1,500 runs a day, under the *assumption* that each run imports five files by full name and reads and writes one file. All figures are READ, to be replaced by P1's.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The start | per run | 2 `stat` and 1 `read`, and 1 `stat` of `cwd` | 4 verb calls; 6,000 a day |
| Five imports | per run | 5 × (2 `stat` + 1 `read`) | 15; 22,500 a day |
| A read and a write | per run | 1 `read`; 1 `stat`, 1 `write` | 3; 4,500 a day |
| The whole | per run | 22 verb calls | 33,000 a day, inside the plan's 75,000 |
| An extensionless import | per import | at most 18 `stat` and its reads, 11 for a folder's index (decision 11) | in proportion to the imports |
| `bun test` with no files | per run | one `stat` an entry, a listing a folder, each test file's reads | at most `verb_calls`, 10,000 |
| `bun:sqlite` | per transaction | a journal `write` and `delete`, the database's `write` | the body whole, at most `hold_bytes` |
| Memory and fuel | per place | not measured; the codecs in proportion to the bytes (decision 2) | 16 places × 256 MiB at most, inside part 5's sum; `fuel` a run |

No lock or transaction is held across a run, nothing is added to a write, an index pass or a rebuild, and no size is capped: the line's budgets bound a run.

## Security

A program and every file it imports are code a caller wrote, run as the caller who started the run.

- **Reaches**: the caller's files at `/`, each call a verb judged as the caller. **Cannot reach**: a host directory, function or environment (part 6 decision 12); a process or socket; the door, until part 13.
- **Prevented with 226 in the pin**: a bare name, two candidates of one name, two index files and a data file running as code (decisions 9, 10).
- **Not prevented, by vfs or by 226**: an imported file runs with the starter's rights whoever wrote it; a file named exactly as written, or beside a folder, planted by a writer of the folder runs in the candidate's place (decision 10); `bun test` with no files runs every test file under `cwd`, another caller's in a shared folder and, at `/`, every readable test file of the namespace, a test file deleted at the root among them, unless an entry deleted below a folder ends the walk first (decision 16); without 226, decision 12's hazards. vfs states each and keeps a run's reach the caller's (choice 1); the host's answer is a folder only the caller may write, and named files for `bun test`.

## Tests

Each is seen failing first, counts or states, and reads no clock. In `tests/programs/test_javascript.py`, with part 6's doubles of `wasiverse.catalog` and `run_async`:

- `test_the_js_row_is_empty`: `PROGRAM_KEYWORDS["js"]` is empty; `exec` of `/bin/node` with `env=None` hands the double exactly part 6's keyword names and the budget's, and `env` exactly `ENVIRONMENT`.
- `test_each_javascript_word_runs_the_js_program_under_its_own_word`: each word with `-e 1`, `run a.ts`, `test` and `-v` reaches the double as given; piped input arrives as `stdin` bytes, none as `None`.

In `tests/programs/test_javascript_runs.py`, marked `programs("js")`, `alice` at `/work`, `bob` sharing `/shared`, the posture `none` at `/`. A change made during a run is made by a router that wraps the kernel and, on the run's first `read` of the file, writes it as `bob` before answering; no test sleeps or waits on a clock:

- `test_a_stored_program_reads_and_writes_as_its_caller_typed_and_called`: the outcome's run, typed and by `exec`: one `exec` row, a `read` and a `write` beneath it.
- `test_a_stored_file_imports_the_file_beside_it`, on every pin: an ES module, CommonJS with a folder's `index.js`, and `-e` resolving from `cwd`; the extensionless `.ts` and `.json` both ways by decision 12.
- `test_a_bare_or_ambiguous_name_reads_nothing_and_runs_nothing`, by decision 12: a bare name beside a stored file, `./helper` matching two files, and a `.json` holding a statement each fail with no code run.
- `test_a_file_the_caller_may_not_read_is_the_programs_own_error`: a read and an import under `/private` each exit 1 with `ENOENT`, no byte shown, the refusal in the `Run`.
- `test_a_run_is_ended_by_its_budget`: loops over `fuel`, `verb_calls` and `output_bytes` answer 137; an hour's `setTimeout` under a 1 s deadline 124.
- `test_an_imported_file_runs_with_the_rights_of_who_started_the_run`: P12's case, `alice`'s run reading her file through `bob`'s `helper.mjs`, `bob`'s refused.
- `test_a_start_and_each_import_cost_a_counted_number_of_verb_calls`: decision 11's counts as P1 measured them, at `cwd` `/` and `/work`.
- `test_an_unsupported_thing_is_the_programs_own_error`: `require("node:child_process")`, `setInterval`, `fetch` and `Bun.spawn` each exit 1 with the program's message, `Run.errors` empty.
- `test_each_word_and_status_is_the_programs`: `bun run`, `bun test`, `qjs`, `js -p`, `node -v`; `node -Xhost-results x.js` answers `vfs.invalid`, 2; a throw, a rejection, `exit(300)`, `exitCode = 4` and a top-level `await` answer 1, 1, 44, 4 and 0.
- `test_standard_input_is_read_whole_and_nothing_survives_a_run`: `readAllSync` returns piped lines whole; `/dev/stdin` throws `EIO`; a global set by one run is absent in the next.
- `test_bun_test_with_no_files_runs_every_test_file_under_cwd_as_the_caller`: in a tree of 30 entries, none a test file, the run makes 30 `stat` and one listing a folder, and under `verb_calls` 10 answers 137; at `cwd="/shared"` `alice`'s run runs `bob`'s stored `x.test.js`; at `cwd="/"`, with `/top.spec.js` deleted and nothing else in the trash, it runs `/trash/top.spec.js`; with `bob`'s `/shared/gone.spec.js` deleted as well, the run exits 1 with `ENOENT` naming `/trash/gone.spec.js` and runs no test file, each as P13 measured.
- `test_a_refusals_code_names_eight_errnos_and_eio_for_the_rest`: under `verb_calls` 3, by `node -e` at `/`, the fourth `readFileSync` throws `code` `EIO` and the run answers 137; a write over a file changed by `bob`'s write made by that router throws `EIO` with `ESTALE`'s text in `message`.
- `test_tmpdir_and_the_door`: with `TMPDIR=/work/tmp`, `os.tmpdir()` prints `/tmp`; `require("wasiverse:host").call("x")` exits 1 with `host door is not enabled in the sandbox`.
- `test_bun_sqlite_writes_a_stored_database_through_the_guard`: P8's case; a transaction leaves the database changed and no journal; `bob`'s write made by that router answers `SQLITE_IOERR`, exit 1.
- `test_a_node_script_runs_by_its_first_line`, part 10's, by decision 20: an ES module with `#!/usr/bin/env node` printing `process.argv.slice(2)`.

## Scope

In: `tests/programs/test_javascript.py`, `tests/programs/test_javascript_runs.py`; `documentation/reference/programs.md`; the probes of decision 19. One line of `src/vfs/programs/words.py`, the empty row; the four words are part 6's. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate. It waits on part 6 and on a release holding the built JavaScript program, and for 226's refusal tests on 226 (decision 12).

Out: `node --help`, part 7; the `#!` reading, part 10; the door, part 13; part 6's refusals, part 9 decision 6's among them; a `node_modules` search and a package layout, the plan's "left out"; a second JavaScript host, the plan's choice 3.

## What the docs must say

`documentation/reference/programs.md` gains "JavaScript":

- First: the four words run QuickJS-ng 0.18.0, not Node.js, with no npm or `node_modules`, and `qjs` is not upstream `qjs`.
- The table of what the program provides, decisions 3, 5, 8, 9 (with 226 decision 6 on naming a `.ts` neighbour) and 13 to 15, and the measured size a run reads and parses at the defaults (decision 2).
- What runs as the caller unnamed, as the Security section states it: an imported file whoever wrote it; a planted exact name or file beside a folder; every test file `bun test` with no files finds, another caller's and at `/` the trash's, so name the files or use a folder only the caller may write; until 226, decision 12's hazards.
- Until asks 2 and 3 are met: a `#!` script is written as an ES module; a `#!` line takes no option but `bun`'s `run`, any other is read as the script's path, and `-e` or `-p` there evaluates the path as code.

## Not checked

- **The JavaScript program was never built or run here**, since its build needs a host this environment cannot reach. Every row of the table and figure of decisions 2, 3, 11 and the Cost is READ; decision 19's probes first run them.
- QuickJS-ng's source, not in `downloads/`, was not read: a `#!` line skipped in an ES module, top-level `await`, `import.meta`, `with { type: "json" }`, `Intl`, `WebAssembly`, and an allocation failure always an exception, are INFERRED.
- Fuel and memory of a start, a whole-file read and the codecs; SQLite's journal through part 4's write half; the program's Rust half (`guests/js/src/`, OXC), not read; the manuals of `node`, `bun` and `js` (224), not written; 222, 224, 226 and parts 6 and 10, none built; Postgres, where this part issues no statement.

## Choices to confirm

1. **What `bun test` with no files may run.** The side taken: every test file under `cwd` the caller may read, stated (decision 16). It is the wider side, not the cheaper to reverse: a refusal lifted later breaks no caller. It is taken because the walk runs only files the caller may read and could run by naming each, which no rule of vfs refuses, and nothing is released. The other side has `run_word` refuse `bun` whose words are exactly `["test"]`, `vfs.invalid`, 2, "bun test: name the test files; a walk of cwd runs every test file another caller stored", before a place, one comparison read as part 9 decision 6 reads its flags; it leaves `bun test FILES` and a walk the program makes itself untouched.
2. **What the import half does without 226.** The side taken: the words run, the page states the hazards, the refusal tests wait (decision 12). The other side keeps the words out of `/bin` until then, changing part 6's served words.
3. **Where vfs says what `node` is.** The side taken: the manual and the reference page (decision 6). The other side warns on every run.

## One line

`node`, `bun`, `qjs` and `js` run wasiverse's QuickJS-ng program, not Node.js, with an empty row: the program takes its own forms and refuses what it lacks in its own words, a stored file imports the file beside it and runs as the caller who started the run, as does every test file `bun test` finds, a start costs two `stat` calls and a `read`, every figure of the program is READ until decision 19's probes run it, and 226's refusals wait on its pin.
