# A finding program reads a list of paths when it is told to, and never reads standard input otherwise

A draft, written on 2026-12-06 and amended the same day after [its review](reviews/2026-12-06-spec-review.md). Decisions 8 and 9 are built, as the first pull request of "How it lands", and the rest as the second; what the second build found and changed is under "Found at the build". Checked against `dev` at `e975f5cf`. It serves no roadmap story by number; it states how the four finding programs of the shell chain, which was decided on 2026-12-06. It rests on the host programs of `src/vfs/shell/programs.py` and on the start and feed requests of the shell's machine, both built on `dev`.

## The outcome wanted

A line finds things in steps. Each step prints paths, one a line, and the next step is told to read them:

```bash
grep -rlF 'TODO(security)' /repo | search 'token expiry' --files-from=-
search -n 5 'session design' /docs | traverse inbound --files-from=-
search 'refund policy' /docs | grep -n '30 days' --files-from=-
{ search -n 3 billing; search -n 3 'outage postmortem'; } | traverse meet --files-from=-
glob -t d migrations | grep -l 'DROP TABLE' --files-from=-
```

Each step is one call of its verb, whatever the length of the list. `grep` prints in the order of its list, so a ranking survives a `grep` step; `glob` prints its rows sorted, `search` best first and `traverse` nearest first, as today. A step that is given a pipe and not told to read it says so and runs nothing. A loop that reads lines keeps every line: `grep -rl x /repo | while read f; do search q "$f"; done` runs once for each line.

## Builds on

- **The host programs, built on `dev`.** `glob`, `search` and `traverse` are programs the host runs, each one call of its verb, each printing absolute paths one a line (`src/vfs/shell/programs.py:589`, `:617`, `:639`). `grep -r` is served by one call of the `grep` verb for the forms the host reads (`src/vfs/shell/programs.py:268`), as [the indexed-verbs spec](../2026-11-21-the-shell-serves-the-indexed-verbs/spec.md) decided; its decision 3, that a form with no `-r` is the library's, stands.
- **The verbs' roots, built on `dev`.** `glob`, `grep` and `search` take `paths`, the roots to search beneath. A root that is a file is that file: `glob` returns the root's own row when the pattern matches it (`src/vfs/base.py:1443`), and `grep` searches a root that is a file (`src/vfs/base.py:1565`). `traverse` takes its starts as rows (`src/vfs/base.py:1743`).
- **The start and feed requests, built on `dev`.** The machine asks the host to start a program by name and then feeds it its standard input a chunk at a time (`crates/vfs-shell/src/machine/mod.rs:219`, `:226`; `crates/vfs-shell/src/programs/mod.rs:73`; [the shell's progress record](../2026-11-21-the-shell-speaks-bash/progress.md), "The program request"). The feed stays as built.
- **Built on `dev` as it stands.** Pull requests 115 (`a-builtin-prints-its-manual-and-is-named-a-builtin`) and 117 (`a-file-carries-its-executable-bit`) change the shell's crate and its reference host. This work relies on no decision of either, and merges `dev` when they land.
- **Beside `xargs`, in either order.** [The `xargs` spec](../2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md) is specified and not built. Its decisions 1 and 2 move the driver of a host program, `run_host` (`crates/vfs-shell/src/programs/mod.rs:73`), and keep the start and feed sequence, which this spec keeps too. A child `xargs` starts is started with `piped` false, and its input is empty. Its decision 6 serves `grep` with no `-r`; this spec does not. Decision 14 says why `xargs` cannot do this work for a step that ranks or walks.

## Terms

- **Finding program**: `glob`, `grep`, `search` or `traverse` in the shell.
- **List**: text holding paths, one a line, read by decision 2.
- **Root**: a path a finding verb looks at. A root that is a file is that file. A root that is a directory is everything beneath it.
- **Start**: a path `traverse` walks from.
- **Directly connected**: said of a program's standard input when the simple command that starts the program is itself a stage of a pipeline after the first, or carries its own redirection of standard input. Decision 9 defines it in full.

## What the code does today

Each of these was run on `dev` at `e975f5cf`, or on the branch of pull request 111 whose shell is the same, unless it says READ.

- **A finding program ignores a pipe.** `printf '/d/a.md\n' | search refund` printed `/e/c.md`, `/d/b.md` and `/d/a.md`: every mount was searched, and the pipe was dropped. No program of `PROGRAMS` is given standard input: the table's programs take the caller, the words and the directory (`src/vfs/shell/programs.py:760`), and the host runs one to its end at its start (`src/vfs/shell/host.py:572`).
- **A filter after a finding program reads names, not files.** `search refund /d | grep -l billing` printed nothing and exited 1: `grep` with no file searched the text of the path list.
- **A host program takes a chunk of the input of a loop around it.** `printf 'a\nb\nc\n' | while read f; do glob '*.md' /d >/dev/null; echo "$f"; done` printed `a` alone. The same line with `search refund /d` or `grep -rl refund /d` in the loop printed `a` alone. With `ls /d`, a library program, it printed `a`, `b` and `c`. The machine reads one chunk of the program's standard input, 64 KiB at most (`crates/vfs-shell/src/machine/io.rs:16`), with each request for the program's next write, and stops at its status (`crates/vfs-shell/src/programs/mod.rs:82`); the host reads none of the chunk (`src/vfs/shell/host.py:585`). So a short input is taken whole, and an upstream that writes more than a chunk ends 141: `seq 1 200000 | grep -rl refund /d; echo ${PIPESTATUS[@]}` printed `141 0`.
- **`</dev/null` guards the loop today.** The loop above with `glob '*.md' /d </dev/null` printed `a`, `b` and `c`, and `search refund /d </dev/null` printed its rows with status 0.
- **A program inside a group, a function or `command` is started like any other.** `echo /d/a.md | { search refund; }`, `f() { search refund; }; echo /d/a.md | f` and `echo /d/a.md | command search refund` each searched every mount. `command` starts a program through `run_program` (`crates/vfs-shell/src/machine/builtins.rs:2091`). READ for the last.
- **A list of file roots costs little more than one root, to 400 roots.** The build measured past 400 and found one more statement for each 200 roots; see "Cost". Over a store of 400 files, `search`, `grep` and `glob` with `paths` naming 1, 10, 100 and 400 files issued 14, 14, 14 and 17 statements, 15, 15, 15 and 16, and 10, 10, 10 and 11. `stat` over 10, 1,000 and 3,000 rows issued 5 statements each, returned the rows in the order given, and refused each missing row with its own `not_found`.
- **A served `grep` stats each operand in a call of its own** (`src/vfs/shell/programs.py:282`), serves no form without `-r` (`src/vfs/shell/programs.py:422`) and no form with `-` as an operand (`src/vfs/shell/programs.py:432`), and hands the line to the library when the verb answers with any error (`src/vfs/shell/programs.py:315`). READ.
- **`traverse` drops a start that is not there, without a word.** `traverse inbound /d/a.md /nope` printed `/d/a.md`, nothing on standard error, status 0. `search` and `glob` print the other roots' rows and the missing root's line, status 2.
- **A path holds no newline and no tab.** `resolve_path` refused `/a\nb`, `/a\tb` and `/a\rb` as control characters, and accepted `/a,b`, `/a:b` and `/a b`.
- **The line's own standard input is connected and empty by default.** `cli` takes `stdin: bytes = b""` (`src/vfs/base.py:1797`). READ.
- **The reference host's programs read their input from the feed.** `MemoryHost` runs `fn(args, input)` programs, and `crates/vfs-shell/tests/laws.rs::a_name_the_host_resolves_runs_as_the_host_answers` holds that `shout` upper-cases its piped input over at least three feeds (`crates/vfs-shell/tests/laws.rs:348`, `crates/vfs-shell/src/host/memory.rs:275`). READ.

## The problem

The four finding verbs cannot be chained in the shell, and the shell is where a line finds and acts. A step's output is paths, and no step can take paths as its input. The two lines a caller writes first are both wrong without a word: a pipe into `search` searches everything, and `grep` after `search` searches the names. A wrong answer that looks right is the worst outcome of a search, and at the reference deployment about 150,000 verb calls a day are made by callers that read only what a line prints.

The loop defect is separate and is found by the same reading. A line that reads names and runs a finding program for each loses every name after the first. Nothing is printed and the line exits 0.

## Decisions

1. **A list crosses between steps, and a finding program reads one only when told to, with `--files-from=FILE`.** Decided 2026-12-06. `FILE` is `-` for standard input, or a path of the file system. Rows do not cross a pipe, and no program guesses that its standard input is a list. Reason: `grep` reads standard input as text to search, so a guess would make one rule for `grep` and another for the rest; a list of paths works with `head`, `sort`, `grep -v` and every other text program; and a program that guesses must tell a pipe from the line's own input, which is connected and empty by default. Precedent: GNU `tar -T`, `rsync --files-from`, and `wc --files0-from`, which exists because a total cannot be taken over batches. The option is added to `glob`, `search`, `traverse` and `grep`. Each program finds it with its own option reader (`_getopt`, `src/vfs/shell/programs.py:809`; `_grep_form`, `:358`), so it is an option only where that reader reads one: never after `--`, and never as another option's value. It has no short form, and `_getopt` gains long options that map to no letter. `glob`, `search` and `traverse` read it as `--files-from=FILE` and as `--files-from FILE`, as getopt reads a long option that requires a value; `grep` reads `--files-from=FILE` alone, as its reader reads `--include=` and `--regexp=`, and the two-word form is the library's to refuse by decision 12c. It is given at most once; a second use is a misuse, `given more than once`, status 2. Departure, Article 3: GNU `grep` has no `--files-from`. The constraint is that a list is the only input a finding step can take; there is no expiry while the verbs take roots.
2. **A list is lines, and the path of a line is its text before the first tab.** Lines end at a newline; the last line needs none. Text after the first tab of a line is ignored. A line whose path is empty is skipped. Each path is made absolute from the program's directory as an operand is (`absolute`, `src/vfs/shell/programs.py:776`). A path seen before is dropped, and the first-seen order is kept. The bytes are decoded as UTF-8 with invalid bytes replaced, as a line's output is. Reason: the path gate refuses a newline and a tab in a path, so neither can be misread, where POSIX needs `-print0`; a comma, a colon and a space are legal in a path and separate nothing. The tab rule lets a program that prints a path and then other fields feed the next step unchanged, as `traverse -e` prints today. The function is `listed(data: bytes, cwd: str) -> list[tuple[str, str]]` in `src/vfs/shell/programs.py`: each path made absolute, with the path as the list wrote it.
3. **Each path of a list counts exactly as an operand typed in its place.** For `glob`, `grep` and `search` it is a root. For `traverse` it is a start. Operands typed on the line come first, then the list. Decided 2026-12-06: a root that is a file is that file, and a root that is a directory is everything beneath it, which is what the verbs' `paths` already mean. For `grep` that is the meaning of `-r`, so `--files-from` implies `-r`, for the listed paths and for the operands typed beside them. Reason: one rule serves "of these files" and "inside these directories", so neither needs a spelling of its own.
4. **A list with no path means nothing to look at, never everything.** When `--files-from` is given and the line names no root or start, the program calls no verb, prints nothing and exits 1. Decided 2026-12-06. Reason: `grep -rl x | search q --files-from=-` where the first step found nothing must answer nothing; the verbs read an empty `paths` as every mount (`src/vfs/params.py:167`), so the program must not pass an empty one. `traverse` answers its `missing start` misuse only when no start is typed and no `--files-from` is given.
5. **A path that is not there is reported, and the rest still answer, in all four programs.** `search`, `glob` and `grep` print `name: path: No such file or directory` on standard error as they do for a typed operand today, with the path as the list wrote it, print the rows of the other roots, and exit 2. `traverse` does the same, for a typed start and a listed one: a start that is absent from the walk's nodes is checked with one `stat` of the absent starts in its row form, and each one `stat` refuses is reported; a walk whose starts are all among its nodes makes no such call. Reason: a line of `grep`'s matches fed as a list, `/repo/a.py:12:text`, is a legal path that names nothing, and a silent drop would answer an empty search for a mistake. This changes `traverse inbound /d/a.md /nope` from status 0 to status 2.
6. **A file named by `--files-from=PATH` is read with one `read` of at most the bound and one byte.** The call is `read(PATH, range=(0, FILES_FROM_BYTES + 1))`, as the caller; the `Router` protocol's `read` (`src/vfs/shell/programs.py:148`) gains the verb's `range` (`src/vfs/base.py:847`). A refusal prints `name: PATH: reason` as `_reason` words it, exits 2 and calls no other verb. The body is read as a list by decision 2.
7. **A list is bounded by `FILES_FROM_BYTES`, 16 MiB.** The constant is in `src/vfs/shell/programs.py`. A list past it ends the program with `name: the list of paths is larger than 16 MiB; narrow the step before it`, status 2, and no verb is called. Reason: the list is held whole, since one ranking or one walk needs every path at once; 16 MiB is the line's default `output_bytes`, the most one line may print. It is a bound of bytes and not of paths: it admits about 280,000 paths of 60 bytes, the length of a path at the reference deployment's mean depth, and more of shorter ones.
8. **The host says, when it starts a program, whether the program reads its standard input, and the machine reads it only then.** `Reply::Started` gains `input: bool`. With `input` false the machine reads nothing from the program's standard input: each feed carries no bytes and says the input has ended. With `input` true the feed is as built, a chunk at a time. `Request::Feed` is unchanged. The Python host answers `input` true only for a finding program that asks, by decision 11; the reference host, `MemoryHost`, answers true for a program registered with `add_program` and false for one registered with `add_program_without_input`, so its law holds as written. Reason: this ends the loop defect at its cause, since a program that did not ask takes nothing; and it changes one field of one reply.
9. **A start says whether the program's standard input is directly connected.** `Request::Start` gains `piped: bool`. It is true when the simple command that starts the program is a stage of a pipeline after the first, the `lastpipe` stage included (`crates/vfs-shell/src/machine/exec.rs:479`, `:500`), or carries its own redirection of file descriptor 0 in any form (`<`, `<<`, `<<<`, `<&N`, `<>`). Three redirections are excepted, since each hands the program nothing to read: one from `/dev/null`, one that closes the descriptor (`<&-`), and one that opens descriptor 0 for writing (`0>file`, `0>>file`) or copies onto it a descriptor that cannot be read (`0>&1`, `<&1`). A copy of a descriptor that can be read counts whichever operator copies it (`<&3`, `0>&3`); a copy of a descriptor opened from `/dev/null` counts too (`3</dev/null <&3`), since the exception is made by the name the command itself redirects from, and the error falls on the side of a refusal. Where a command carries several redirections of descriptor 0, the last decides. It is false for the first stage of a pipeline, for a command with no pipe and no such redirection, and for every command inside a compound command, a function body, a subshell, a command substitution or `eval`, whatever the input of the thing around it. A program started through the `command` builtin is started by that simple command, and takes its mark. Mechanism: `run_stages` marks the child shell of a stage after the first whose command is simple; the simple command takes the mark, clearing it, before its words are expanded (`crates/vfs-shell/src/machine/exec.rs:966`), adds its own redirections, and holds the result for its own dispatch alone. Reason: a program inside `while read` inherits the loop's input and must not be told it was handed a pipe; the machine parses the line and knows which case holds, where a program on a real system can only ask whether its input is a terminal.
10. **`glob`, `search` and `traverse` refuse a directly connected input they were not told to read.** Decided 2026-12-06. Started with `piped` true and no `--files-from=-`, the program calls no verb, prints `name: standard input was not read; add --files-from=- to read paths from it` on standard error and exits 2. Reason: the answer that searches everything looks right and is wrong. `grep` is not changed: its standard input is text to search. The six programs that find nothing (`grant`, `revoke`, `grants`, `edit`, `mkedge`, `rmedge`) are not changed. Departure, Article 3: a Unix program that does not read its input ignores it. The constraint is that a dropped pipe answers everything; there is no expiry.
11. **A program takes one value, and asks for its input by answering that it reads.** `Invocation` is a `NamedTuple` in `src/vfs/shell/programs.py`: `words: list[str]`, `cwd: str`, `piped: bool`, `stdin: bytes | None`. Every program of `PROGRAMS` is `(caller: Caller, asked: Invocation) -> Ran | Reads | None`. A program started with `stdin` `None` whose own option reader finds `--files-from=-` answers `READS`, before it calls any verb. The host then answers the start with `input` true, gathers the feeds to their end or to `FILES_FROM_BYTES + 1` bytes, and calls the program again with the bytes; a program called with bytes never answers `READS` or `None`. Past the bound the host stops gathering, and the program ends by decision 7. A feed is a program's next output and counts no `verb_calls` (`src/vfs/shell/host.py:82`). Reason: the program's own reader decides, so no second reading of its words can disagree with it; and four positional values of two types are a hidden structure.
12. **`grep` reads a list in the forms its verb serves.** (a) `_grep_form` reads `--files-from=FILE` and, with it, takes `-r` as given (decision 3). (b) The roots are stated in one `stat` call that takes them as rows, where today each operand is one call (`src/vfs/shell/programs.py:282`); the `Router` protocol's `stat` gains the row form the verb has (`src/vfs/base.py:865`). (c) A form the host does not serve is handed to the library with its words unchanged, as today, before any input is read; the library's `grep` answers `--files-from` with `grep: --files-from is read only by the forms the index serves (-E -F -G -n -l -L -c -h -H -s -q -e -i --include --exclude); write it as --files-from=FILE, and give other forms their files as operands`, status 2, in place of its `unrecognized option` (`crates/vfs-shell/src/programs/grep.rs:92`). (d) A served line that carries `--files-from` never goes to the library, whether its list came from standard input or from a file: the library does not read the option, and would find the input spent. So the two cases that hand a served line back today end the program instead. When the verb's answer carries any error or warning, the matches it found are printed, in the list's order; each error and each warning is then printed on standard error, as `grep: path: reason` or `grep: reason`; and the status is 2, but with `-q` a match exits 0 before any error or warning is counted, as GNU's does and as the served form does today (`src/vfs/shell/programs.py:351`). An answer cut short by its time budget (`truncated`, `src/vfs/base.py:1577`) is one of these, and prints `grep: the search was cut short by its time budget; narrow the list`. And `--include` or `--exclude` with a root that is a file prints `grep: --include and --exclude need every listed path to be a directory`, status 2, and calls no `grep`. A served form prints each file's name as the list wrote it, in the list's order (`src/vfs/shell/programs.py:327`), so the order of a ranking is kept.
13. **`grep -L` is served.** `L` and `files-without-match` join the served options. Over roots that are files, the files printed are the roots the verb did not return, in the roots' order. Over a directory root the files beneath it are listed with one `glob` call, as `-c` lists them today (`src/vfs/shell/programs.py:321`). It exits as the library's does, which is not by what it prints: 0 when a line matched in any file, and 1 when none did, so `grep -L` that prints every file exits 1. Reason: "these files, but not the ones that say X" is said with `-L` over a list, and it is one call where the library would read every file.
14. **`xargs` is not the way to chain into `search` or `traverse`.** `xargs` splits a long list into several runs. That is right for `grep` and `cat`, which judge each file alone. It is wrong for a step that ranks or walks: each run would rank or meet on its own part. The manual of each finding program names `--files-from=-`, and the reference page says why.
15. **Every usage line, help text and misuse names the option.** `USAGE` and `_HELP` (`src/vfs/shell/programs.py:55`, `:68`) gain `[--files-from=FILE]` and its line, `read more PATHs from FILE, one a line; - is standard input`, with `START` in place of `PATH` for `traverse`. `GREP_USAGE` is unchanged, since it is GNU's.

## How it lands

Two pull requests, each green at its end.

1. **The machine.** Decisions 8 and 9: `Start`'s `piped`, `Started`'s `input`, on the machine, the reference host, the binding and the wire. The Python host answers `input` false for every program and ignores `piped`. This alone ends the loop defect.
2. **The programs.** Decisions 1 to 7 and 10 to 15.

## Cost

- **Per verb call.** A step with a list is one call of its verb; a served `grep` adds one `stat`, and a `traverse` with an absent start adds one. The statements of that call grow with the chunks of the list, never with each path. EXECUTED at the build on SQLite, over lists of 2,000, 4,000 and 6,000 file paths: `search` issued 39, 55 and 75 statements, `grep -l`, `grep -c` and `grep -L` 38, 58 and 78, `glob` 21, 31 and 41, and `traverse -n 5` 13 each. The storage reads a call's roots as the arms of one `OR`, 200 to a statement (`_PATTERN_ARM_CEILING`, `src/vfs/storage/backends/database/dialects.py:686`), and the counts show one such statement a chunk for `glob` and two for `search` and `grep`. So 1,000 more listed paths cost 5 to 10 more statements, each bounded, and a list of 10,000 paths costs 50 to 100. `stat` took 5 statements to 3,000 rows. This is the cost of many roots as the verbs are built, and this spec does not change it; [a short spec](../2026-12-06-a-root-that-is-a-file-is-read-by-membership/spec.md) states the change that would make a list of files one membership chunk.
- **In memory.** The host holds one list of at most 16 MiB, each path as written and as made absolute, and one mapping that drops repeats: about 100 MB for 280,000 paths of 60 bytes, for the length of one program. The machine holds one chunk of 64 KiB at a time, as today.
- **A `grep` form the host does not serve** takes no list (decision 12c), so no line reads one file a call past its `verb_calls`.
- **`search` over a long list.** A list of more than 5,000 entries is scored the wide way: the top chunks are scored first and their entries are kept or dropped as they are fetched, with a loud record when a probe runs short (`src/vfs/storage/backends/database/search.py:23`, `:166`). This spec does not change that; [the short spec beside it](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md) states the change.
- **No lock.** No statement is added, and no call waits on a writer.

## Left as it is

- **The Python verbs.** `paths` already takes a list of files and directories, and `traverse` already takes several starts. Nothing under `src/vfs/base.py` changes.
- **What the programs print.** Bare paths, one a line. A field after a tab, such as a score or a depth, is a later addition that decision 2 already reads past.
- **`traverse` prints its starts.** A start is a node at depth 0 and is printed, as today.
- **`find`.** It finds by name and takes no list.
- **`grep` with no `-r` and no list.** It is the library's, as the indexed-verbs spec decided.
- **A finding program with a typed list of operands and no pipe.** `search q /a /b` is unchanged.

## Tests

Each is written first and seen failing. A count of calls is taken by the spy of `tests/shell/test_programs.py` (`_spy`, `:48`), over a real file system.

The first pull request:

- `crates/vfs-shell/tests/host_input.rs`, against the reference host. `MemoryHost::add_program_without_input(name, program)` registers a program the host answers with `input` false. `piped` is true for `a | p`, `p < f`, `p < empty`, `p <<< x`, a here-document with a body and one without, `p <> f`, `p <&3`, `p </dev/null < f`, `p 0>/dev/null < f`, `a | command p` and `shopt -s lastpipe; a | p`. It is false for `p`, `p | a`, `p </dev/null`, `p <&-`, `p < f </dev/null`, `a | p </dev/null`, `a | p <&-`, `p 0>/dev/null`, `p 0>>out`, `p 0>&1`, `a | p 0>/dev/null`, `p < f 0>/dev/null`, `a | echo "$(p)"`, `a | while read l; do p; done`, `a | if true; then p; fi`, `a | { p; }`, `a | (p)`, `{ p; } < f` and `f() { p; }; a | f`. The forms `a | exec p`, `exec <f; p` and `a | eval p` are not held: the machine refuses `exec` and `eval` before any command runs (`crates/vfs-shell/src/syntax/parser.rs:32`), so no start is made. A host that answers `input` false leaves the input for the next reader, and one that answers true is fed it all.
- `crates/vfs-shell/tests/laws.rs::a_name_the_host_resolves_runs_as_the_host_answers` passes unchanged.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs` holds `Started { input: true }` and `Started { input: false }`, and a `Start` with `piped` of each value.
- `tests/shell/test_host.py::test_a_host_program_in_a_loop_leaves_the_loops_input`: the three lines of "What the code does today" print `a`, `b` and `c`; `::test_a_host_program_takes_none_of_a_pipe_it_does_not_read`: a group's `cat` after a served `grep -rl` reads the whole pipe, and `seq 1 200000 | glob '*.md' docs` leaves `PIPESTATUS` `141 0`; `::test_a_start_tells_the_host_whether_its_input_is_piped`: the `piped` of each start as the Python host receives it through the binding, true for a stage after the first and for a command's own input, false for a plain command, a group's body and an input from `/dev/null`.

The second pull request, in `tests/shell/test_programs.py`:

- `test_the_steps_of_the_outcome_wanted`: the five lines of "The outcome wanted" over a seeded store, each with its expected output.
- `test_a_list_is_read_as_operands`, a table over the four programs: the line with `--files-from=-` prints what the same line prints with the paths typed as operands (`-r` added for `grep`), and exits alike.
- `test_a_list_is_lines_and_a_tab_ends_a_path`: `listed` over blank lines, a last line with no newline, a tab and a field, a relative path, a repeat, and bytes that are not UTF-8.
- `test_the_option_is_read_by_the_programs_own_reader`: `grep -r -e --files-from=- /d` searches for that pattern and reads no input; `glob '*' -- --files-from=-` names a root; `search q --files-from -` reads the list, and `grep x --files-from -` is refused by the library; no one-letter option reads a list; a second `--files-from` is a misuse, status 2, in each of the four.
- `test_an_empty_list_finds_nothing_and_calls_no_verb`: each of the four with an empty pipe exits 1, prints nothing, and the spy counts no call.
- `test_a_path_that_is_not_there_is_reported_and_the_rest_answer`, over the four: status 2, the message names the path as the list wrote it, and the other rows print; `traverse` with every start present makes no `stat`.
- `test_a_step_with_a_list_is_one_call_of_its_verb`: a list of 2,000 paths into each of the four; the spy counts one call of the verb, and for `grep` one `stat`.
- `test_an_unread_pipe_is_refused`: `echo /d/a.md | search q`, `| glob '*'` and `| traverse inbound /d/b.md` exit 2 with decision 10's words and call no verb; `search q /d </dev/null` prints its rows, status 0; `echo x | grep -r x /d` is unchanged.
- `test_grep_keeps_the_order_of_its_list`: a list in an order that is not path order prints its matches in the list's order.
- `test_a_list_implies_r_for_grep`: `grep -n x --files-from=-` over a file and a directory prints what `grep -rn x file dir` prints.
- `test_grep_with_capital_l_prints_the_files_that_do_not_match`, over files and over a directory root, each line printing and exiting as the library's `grep -L` does; `test_grep_with_capital_l_over_a_list_prints_the_listed_files_that_do_not_match`.
- `test_a_form_grep_does_not_serve_names_the_forms_that_take_a_list`: `grep -w x --files-from=-` exits 2 with decision 12c's words and reads no input.
- `test_a_served_grep_that_cannot_answer_a_list_ends_with_its_reason`: the verb patched to answer an error; the verb patched to answer two matches and a `truncated` warning, which prints the two matches and the cut-short line; and `--include` over a listed file. Status 2 each, nothing handed to the library, for a list from standard input and for one from a file.
- `test_a_list_from_a_file_is_one_read_of_the_bound`: the spy sees one `read` with `range=(0, FILES_FROM_BYTES + 1)`; a list file that is not there; a list file past the bound.
- `test_a_list_past_its_bound_ends_the_program`: `FILES_FROM_BYTES` lowered by the test; status 2, no verb called, and the host gathered no more than the bound and one byte.
- `test_usage_and_help_name_the_option`, over `glob`, `search` and `traverse`.
- `test_a_path_the_path_gate_refuses_is_reported_and_reaches_no_verb`, over the four: a path with a control character beside a path that is there prints the gate's reason, the other rows, and status 2; alone it calls no verb.
- `test_a_grep_whose_paths_are_all_absent_calls_no_grep`: one `stat`, the message, status 2; with `-s`, no message.
- `tests/shell/test_budgets.py::test_a_grep_of_many_operands_is_two_verb_calls_and_stays_under_the_budget`: 2,000 operands are one `stat` and one `grep`, where each operand was a `stat` of its own.
- `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list`, on every engine leg, marked `slow`: `search`, `grep -l`, `grep -c`, `glob` and `traverse` through the shell with lists of 1,000, 2,000 and 3,000 file paths; each 1,000 more paths cost the same number of statements, and at most 10.

## Scope

In, as the two pull requests of "How it lands":

- `crates/vfs-shell/src/machine/mod.rs`, `exec.rs`, `shell.rs`, `builtins.rs` and `programs/mod.rs`: `Start`'s `piped`, `Started`'s `input`, the mark of a directly connected input.
- `crates/vfs-shell/src/host/memory.rs`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-shell-wasm/src/wire.rs`: the same request and reply on the reference host, the binding and the wire.
- `crates/vfs-shell/src/programs/grep.rs`: the words of decision 12c.
- `src/vfs/shell/host.py`: the start's answer, the gathering of the feed, its bound.
- `src/vfs/shell/programs.py`: `Invocation`, `READS`, `listed`, `FILES_FROM_BYTES`, the option on the four programs, the refusal of decision 10, `traverse`'s check of decision 5, `grep`'s decisions 12 and 13, the usage and help texts, the module docstring.
- `documentation/reference/shell.md` and a new how-to page.
- One line in the `xargs` spec's "Builds on", naming this spec and `run_host`.
- The tests above.

Out:

- **`search` scored exactly over a long list.** [A spec of its own](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md).
- **Fields after the path** (`--score`, `--depth`) **and rows as JSON** (`--json`). They wait for the shape of a row. Decided 2026-12-06: the one result type is split into an envelope, typed rows for each verb, and one type for what a program returns. That work has a spec of its own, on another branch, and it decides what a row holds on the wire.
- **A list for the `grep` forms the host does not serve** (`-v`, `-o`, `-w`, `-x`, context lines). `grep -w x $(search q)` gives those forms their files as operands today, and `xargs` will once it is built.
- **`xargs` and `comm`.** `xargs` has its spec. `comm` has none and is not needed: "and" is a list into the next step, "or" is `{ a; b; } | sort -u`, and "not" is `grep -L` over a list.
- **`cat --files-from`.** `cat $(... | head -3)` reads the top three today.

## What the docs must say

- `documentation/reference/shell.md`, "The verbs with no Unix name": the three usage lines with the option; a new subsection, "Steps", with the rules of decisions 2 to 5 and 10 in a table and the lines of "The outcome wanted"; why `xargs` is not the way into `search` and `traverse`; that a finding program inside `{ }`, `( )`, a loop or a function is not told its input is a pipe, is never refused, and reads that input only when it is given `--files-from=-`.
- `documentation/reference/shell.md`, "`grep -r` and `find`": `--files-from`, that it implies `-r`, the forms that take it, and `-L` among the served options.
- A new page, `documentation/how-to/find-things-in-steps.md`: ten uses, each as one line, with what each step hands the next; the two mistakes and what each now prints.
- The docstring of `src/vfs/shell/programs.py`: the list, and that a host program reads standard input only when it asks.

## Earlier decisions this amends

- **The program request** ([the shell's progress record](../2026-11-21-the-shell-speaks-bash/progress.md)): a program the host runs was given its standard input a chunk at a time, always. It is given it only when its host says the program reads it.
- **A served `grep` that cannot answer goes to the library** ([the indexed-verbs spec](../2026-11-21-the-shell-serves-the-indexed-verbs/spec.md)): it still does, except once a list has been read from standard input, where it ends with its reason (decision 12d).
- **`traverse` drops a start that is not there**: it reports it, status 2 (decision 5).

## Found at the build

What the second pull request found and did that the decisions above did not say. Each is built and tested.

- **Every path of the four programs passes the path gate before any verb sees it.** EXECUTED on `dev` before the build: `traverse inbound /d/a.md $'/d/\x01x'` raised `ValidationError` out of `cli`, since the program built a row from a path the model refuses. Each typed and listed path now goes through `resolve_path`, which never raises. A refused path prints `name: path: reason` (`grep` prints `No such file or directory`, as for any path that is not there), the other paths answer, and the status is 2. A line whose paths are all refused calls no verb.
- **`traverse` always hands its starts to the verb as rows**, one start or many, so one form is tested.
- **A list file stored as bytes is refused**: `name: PATH: not a text file`, status 2, from the one `read`, which names the text column alone.
- **`grep -L` exits as the library's does**, by whether a line matched and not by what it prints; decision 13 is corrected. When `-l` and `-L` are both given `-l` wins, whichever comes last, and `-L` wins over `-c`, as in the library.
- **The statement count grows with the chunks of a list.** The spec measured to 400 roots and said the count did not grow. "Cost" now holds the measured counts to 6,000, and the engine test pins the growth and is renamed.
- **A `grep` of many operands is one `stat`.** The budget test that counted one `stat` an operand now counts two verb calls for 2,000 operands.
- **The library's words for an unserved form name operands and not `xargs`**, since the shell has no `xargs` yet (decision 12c).
- **The programs are three modules.** `src/vfs/shell/programs.py` passed the 1,000-line ceiling of `tests/lint/`. `src/vfs/shell/invocation.py` holds what a program is called with and answers, `Invocation`, `Ran`, `READS`, `listed`, `read_list` and `FILES_FROM_BYTES` among them; `src/vfs/shell/served.py` holds `grep` and `find`; `programs.py` keeps the verbs with no Unix name and `PROGRAMS`. Where a decision above names one of these in `programs.py`, it is in its new module.

## Not checked

- The statement counts were measured on SQLite to 6,000 file roots, and `stat` to 3,000 rows, not on Postgres and not at 70,000. The engine test pins the growth on both engines; its Postgres leg runs in the pull request's checks and was not run before them.
- The host's memory at 280,000 paths is an estimate from the size of a Python string, not a measurement.
- How the wall of a walk shows on a `traverse` answer was not read; a start the walk's limit cut is checked by the `stat` of decision 5 and found present, so it is not reported.
- The wire of `crates/vfs-shell-wasm` was not read beyond its request and reply arms.
- Whether a process substitution whose command is a host program can be read by `grep -f` was not checked; a review of the shell reported that it cannot.

## Choices to confirm

- **`--files-from` implies `-r` for `grep`.** Side taken: imply it, since a listed directory is a root for every finding program. The other side asks for `-r` to be typed and hands a list with no `-r` to the library, one `read` a file.
- **A `grep` form the host does not serve takes no list.** Side taken: refuse with words that name the forms and say to give the files as operands. The other side hands the line to the library with the listed files as operands, which needs the machine to accept a hand-back after input was read. Serving it later changes a refusal into an answer.
- **A served `grep` that cannot answer a list ends with status 2.** Side taken: end with the reason. The other side is the same hand-back.
- **`traverse` reports a start that is not there.** Side taken: report, status 2, for typed starts too. The other side keeps the silent drop for typed starts and reports only listed ones.
- **The bound of a list, 16 MiB.** Side taken: the line's default `output_bytes`. The other side is a count of paths. Bytes are what the machine already budgets, and a count can be added.
- **`traverse` prints its starts.** Side taken: unchanged. The other side leaves the starts out, so that a start that is a directory is not a root of the next step. Leaving them out later is a change of output; keeping them now changes nothing.
- **A second `--files-from` is a misuse.** Side taken: refuse. The other side reads both lists. Allowing it later is additive.
- **A repeat in a list is dropped.** Side taken: drop, first seen kept. The other side passes repeats to the verb, which answers each root once anyway.
- **The names** `Invocation`, `READS`, `listed`, `FILES_FROM_BYTES`, `piped`, `input`.

## One line

A finding program of the shell takes `--files-from=FILE` and reads paths one a line as its roots or starts, in one call of its verb; it is handed standard input only when it asks, refuses a pipe it was not told to read, and no longer takes the input of a loop around it.
