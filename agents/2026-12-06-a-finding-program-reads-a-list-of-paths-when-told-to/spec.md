# A finding program reads a list of paths when it is told to, and never reads standard input otherwise

A draft, written on 2026-12-06. It is not reviewed, and nothing is built. Checked against `dev` at `e975f5cf`. It serves no roadmap story by number; it states how the four finding programs of the shell chain, which was decided on 2026-12-06. It rests on the host programs of `src/vfs/shell/programs.py` and on the start and feed requests of the shell's machine, both built on `dev`.

## The outcome wanted

A line finds things in steps. Each step prints paths, one a line, and the next step is told to read them:

```bash
grep -rlF 'TODO(security)' /repo | search 'token expiry' --files-from=-
search -n 5 'session design' /docs | traverse inbound --files-from=-
search 'refund policy' /docs | grep -n '30 days' --files-from=-
{ search -n 3 billing; search -n 3 'outage postmortem'; } | traverse meet --files-from=-
glob -t d migrations | grep -rl 'DROP TABLE' --files-from=-
```

Each step is one call of its verb, whatever the length of the list. The order of the lines is the order of the step before, so a ranking survives a step that does not rank. A step that is given a pipe and not told to read it says so and runs nothing. A loop that reads lines keeps every line: `grep -rl x /repo | while read f; do search q "$f"; done` runs once for each line.

## Builds on

- **The host programs, built on `dev`.** `glob`, `search` and `traverse` are programs the host runs, each one call of its verb, each printing absolute paths one a line (`src/vfs/shell/programs.py:589`, `:617`, `:639`). `grep -r` is served by one call of the `grep` verb for the forms the host reads (`src/vfs/shell/programs.py:268`).
- **The verbs' roots, built on `dev`.** `glob`, `grep` and `search` take `paths`, the roots to search beneath. A root that is a file is that file: `glob` returns the root's own row when the pattern matches it (`src/vfs/base.py:1443`), and `grep` searches a root that is a file (`src/vfs/base.py:1565`). `traverse` takes its starts as rows (`src/vfs/base.py:1743`).
- **The start and feed requests, built on `dev`.** The machine asks the host to start a program by name and then feeds it (`crates/vfs-shell/src/machine/mod.rs:219`, `:226`; `crates/vfs-shell/src/programs/mod.rs:73`).
- **Waits for two open branches, for their files only.** Pull requests 115 (`a-builtin-prints-its-manual-and-is-named-a-builtin`) and 117 (`a-file-carries-its-executable-bit`) change the shell's crate and its reference host. This work is built on `dev` after both have landed, so that it merges cleanly; it relies on no decision of either.
- **Does not wait for `xargs`.** [The `xargs` spec](../2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md) is specified and not built. Decision 14 says why `xargs` cannot do this work for a step that ranks or walks.

## Terms

- **Finding program**: `glob`, `grep`, `search` or `traverse` in the shell.
- **List**: text holding paths, one a line, read by decision 2.
- **Root**: a path a finding verb looks at. A root that is a file is that file. A root that is a directory is everything beneath it.
- **Start**: a path `traverse` walks from.
- **Directly connected**: said of a program's standard input when the program is a simple command that is itself a stage of a pipeline after the first, or that carries its own redirection of standard input. Decision 9 defines it in full.

## What the code does today

Each of these was run on `dev` at `e975f5cf` unless it says READ.

- **A finding program ignores a pipe.** `printf '/d/a.md\n' | search refund` printed `/e/c.md`, `/d/b.md` and `/d/a.md`: every mount was searched, and the pipe was dropped. No program of `PROGRAMS` is given standard input: the table's programs take the caller, the words and the directory (`src/vfs/shell/programs.py:760`), and the host runs one to its end at its start (`src/vfs/shell/host.py:572`).
- **A filter after a finding program reads names, not files.** `search refund /d | grep -l billing` printed nothing and exited 1: `grep` with no file searched the text of the path list.
- **A host program drains the input of a loop around it.** `printf 'a\nb\nc\n' | while read f; do glob '*.md' /d >/dev/null; echo "$f"; done` printed `a` alone. The same line with `search refund /d` or `grep -rl refund /d` in the loop printed `a` alone. With `ls /d`, a library program, it printed `a`, `b` and `c`. The machine feeds a host program its standard input a chunk at a time until that input ends (`crates/vfs-shell/src/programs/mod.rs:82`), and the host takes each chunk and reads none of it (`src/vfs/shell/host.py:585`).
- **A list of file roots costs what one root costs.** Over a store of 400 files, `search`, `grep` and `glob` with `paths` naming 1, 10, 100 and 400 files issued 14, 14, 14 and 17 statements, 15, 15, 15 and 16, and 10, 10, 10 and 11.
- **A served `grep` stats each operand in a call of its own** (`src/vfs/shell/programs.py:282`), and serves no form without `-r` (`src/vfs/shell/programs.py:422`) and no form with `-` as an operand (`src/vfs/shell/programs.py:432`). READ.
- **A path holds no newline and no tab.** `resolve_path` refused `/a\nb`, `/a\tb` and `/a\rb` as control characters, and accepted `/a,b`, `/a:b` and `/a b`.
- **The line's own standard input is connected and empty by default.** `cli` takes `stdin: bytes = b""` (`src/vfs/base.py:1797`). READ.

## The problem

The four finding verbs cannot be chained in the shell, and the shell is where a line finds and acts. A step's output is paths, and no step can take paths as its input. The two lines a caller writes first are both wrong without a word: a pipe into `search` searches everything, and `grep` after `search` searches the names. A wrong answer that looks right is the worst outcome of a search, and at the reference deployment about 150,000 verb calls a day are made by callers that read only what a line prints.

The loop defect is separate and is found by the same reading. A line that reads names and runs a finding program for each loses every name after the first. Nothing is printed and the line exits 0.

## Decisions

1. **A list crosses between steps, and a finding program reads one only when told to, with `--files-from=FILE`.** Decided 2026-12-06. `FILE` is `-` for standard input, or a path of the file system. Rows do not cross a pipe, and no program guesses that its standard input is a list. Reason: `grep` reads standard input as text to search, so a guess would make one rule for `grep` and another for the rest; a list of paths works with `head`, `sort`, `grep -v` and every other text program; and a program that guesses must tell a pipe from the line's own input, which is connected and empty by default. Precedent: GNU `tar -T`, `rsync --files-from`, and `wc --files0-from`, which exists because a total cannot be taken over batches. The option is added to `glob`, `search`, `traverse` and `grep`. It is given at most once; a second use is a misuse, `given more than once`, status 2.
2. **A list is lines, and the path of a line is its text before the first tab.** Lines end at a newline; the last line needs none. Text after the first tab of a line is ignored. A line whose path is empty is skipped. Each path is made absolute from the program's directory as an operand is (`absolute`, `src/vfs/shell/programs.py:776`). A path seen before is dropped, and the first-seen order is kept. The bytes are decoded as UTF-8 with invalid bytes replaced, as a line's output is. Reason: the path gate refuses a newline and a tab in a path, so neither can be misread, where POSIX needs `-print0`; a comma, a colon and a space are legal in a path and separate nothing. The tab rule lets a program that prints a path and then other fields feed the next step unchanged, as `traverse -e` prints today. The function is `listed(data: bytes, cwd: str) -> list[str]` in `src/vfs/shell/programs.py`.
3. **Each path of a list counts exactly as an operand typed in its place.** For `glob`, `grep` and `search` it is a root. For `traverse` it is a start. Operands typed on the line come first, then the list. Decided 2026-12-06: a root that is a file is that file, and a root that is a directory is everything beneath it, which is what the verbs' `paths` already mean. Reason: one rule serves "of these files" and "inside these directories", so neither needs a spelling of its own.
4. **A list with no path means nothing to look at, never everything.** When `--files-from` is given and the line names no root or start, the program calls no verb, prints nothing and exits 1. Decided 2026-12-06. Reason: `grep -rl x | search q --files-from=-` where the first step found nothing must answer nothing; the verbs read an empty `paths` as every mount (`src/vfs/params.py:167`), so the program must not pass an empty one. `traverse` answers its `missing start` misuse only when no start is typed and no `--files-from` is given.
5. **A path of the list that is not there is reported as a typed operand's is, and the rest still answer.** `search` and `glob` print `name: path: No such file or directory` on standard error through `_report` (`src/vfs/shell/programs.py:939`), with the path as the list wrote it, print the rows of the other roots, and exit 2. Reason: a line of `grep`'s matches fed as a list, `/repo/a.py:12:text`, is a legal path that names nothing, and a silent drop would answer an empty search for a mistake.
6. **A file named by `--files-from=PATH` is read with one `read`, as the caller.** A refusal prints `name: PATH: reason` as `_reason` words it, exits 2 and calls no other verb. The body is read as a list by decision 2.
7. **A list is bounded by `FILES_FROM_BYTES`, 16 MiB.** The constant is in `src/vfs/shell/programs.py`. A list past it ends the program with `name: the list of paths is larger than 16 MiB; narrow the step before it`, status 2, and no verb is called. Reason: the list is held whole, since one ranking or one walk needs every path at once; 16 MiB is the line's default `output_bytes`, the most one line may print, and holds at least 16,000 paths of the longest length a path may have.
8. **The machine hands a host program its standard input whole, and only when the host asks for it.** The host answers a start with a new reply, `Input { most }`, when the program's words name `--files-from=-`. The machine then reads the program's standard input to its end, or to `most + 1` bytes, and sends the start again with the bytes. In every other case the machine reads nothing from the program's standard input. `Request::Feed` loses its `data` and `eof`, which nothing reads once this is built; it keeps `program`. Reason: this ends the loop defect at its cause, since a program that did not ask is given nothing; and the host stays what it is, a program run to its end at its start with everything it needs in hand. The host decides with `reads_input(name, words)`, true for a finding program whose words hold `--files-from=-` or `--files-from` followed by `-`.
9. **A start says whether the program's standard input is directly connected.** `Request::Start` gains `piped: bool` and `stdin: Option<Vec<u8>>`. `piped` is true when the program is started as a simple command that is a stage of a pipeline after the first, or that carries its own redirection of file descriptor 0 (`<`, `<<`, `<<<`). It is false for the first stage of a pipeline, for a command with no pipe and no such redirection, and for every command inside a compound command, a function body or a subshell, whatever that compound command's own input is. Reason: a program inside `while read` inherits the loop's input and must not be told it was handed a pipe; the machine parses the line and knows which case holds, where a program on a real system can only ask whether its input is a terminal.
10. **`glob`, `search` and `traverse` refuse a directly connected input they were not told to read.** Decided 2026-12-06. Started with `piped` true and no `--files-from=-`, the program calls no verb, prints `name: standard input was not read; add --files-from=- to read paths from it` on standard error and exits 2. Reason: the answer that searches everything looks right and is wrong. `grep` is not changed: its standard input is text to search. The six programs that find nothing (`grant`, `revoke`, `grants`, `edit`, `mkedge`, `rmedge`) are not changed.
11. **The programs take one value in place of their words and directory.** `Invocation` is a `NamedTuple` in `src/vfs/shell/programs.py`: `words: list[str]`, `cwd: str`, `piped: bool`, `stdin: bytes | None`. Every program of `PROGRAMS` is `(caller: Caller, asked: Invocation) -> Ran | None`. Reason: four positional values of two types are a hidden structure, and nine of the eleven programs read only two of them.
12. **`grep` reads a list as operands, and is served by its verb where the form allows.** The host removes the option, appends the list's paths to the operands, and reads the form as it reads any other. Three things change so that a list is served in one call. (a) The roots are stated in one `stat` call that takes them as rows, where today each operand is one call (`src/vfs/shell/programs.py:282`); the `Router` protocol's `stat` gains the row form the verb has (`src/vfs/base.py:865`). (b) A form with no `-r` is served when every root is a file; with a directory among them it is handed to the library, which prints GNU's `Is a directory`. (c) A form the host does not serve is handed to the library with the words rewritten, the option gone and the paths as operands after `--`, through `Reply::Library { args }`; the library then reads each file with a call of its own, bounded by the line's `verb_calls`. A served form prints each file's name as the list wrote it, in the list's order (`src/vfs/shell/programs.py:327`), so the order of a ranking is kept.
13. **`grep -L` is served.** `L` and `files-without-match` join the served options. Over roots that are all files, the files printed are the roots the verb did not return, in the roots' order. Over a directory root the files beneath it are listed with one `glob` call, as `-c` lists them today (`src/vfs/shell/programs.py:321`). Reason: "these files, but not the ones that say X" is said with `-L` over a list, and it is one call where the library would read every file.
14. **`xargs` is not the way to chain into `search` or `traverse`.** `xargs` splits a long list into several runs. That is right for `grep` and `cat`, which judge each file alone. It is wrong for a step that ranks or walks: each run would rank or meet on its own part. The manual of each finding program names `--files-from=-`, and the reference page says why.
15. **Every usage line, help text and misuse names the option.** `USAGE` and `_HELP` (`src/vfs/shell/programs.py:55`, `:68`) gain `[--files-from=FILE]` and its line, `read more PATHs from FILE, one a line; - is standard input`, with `START` in place of `PATH` for `traverse`. `GREP_USAGE` is unchanged, since it is GNU's.

## Cost

- **Per verb call.** A step with a list is one call of its verb, and one more `stat` call for a served `grep`. The statements of that call do not grow with each path: measured at 14 to 17 for `search` from 1 to 400 file roots. The membership statements of a list are chunked by the storage's `membership_budget`, as every list of keys is; a list of 16,000 paths is one chunk on both engines.
- **In memory.** One list of at most 16 MiB is held by the machine while it is read and by the host while the program runs, for one program at a time in a pipeline stage. The machine's `memory_bytes` budget covers the machine's copy.
- **`search` over a long list.** A list of more than 5,000 entries is scored the wide way: the top chunks are scored first and their entries are kept or dropped as they are fetched, with a loud record when a probe runs short (`src/vfs/storage/backends/database/search.py:23`, `:166`). This spec does not change that; [the short spec beside it](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md) states the change.
- **No lock.** No statement is added, and no call waits on a writer.

## Left as it is

- **The Python verbs.** `paths` already takes a list of files and directories, and `traverse` already takes several starts. Nothing under `src/vfs/base.py` changes.
- **What the programs print.** Bare paths, one a line. A field after a tab, such as a score or a depth, is a later addition that decision 2 already reads past.
- **`traverse` prints its starts.** A start is a node at depth 0 and is printed, as today.
- **`find`.** It finds by name and takes no list.

## Tests

Each is written first and seen failing.

- `tests/shell/test_programs.py::test_a_list_is_read_as_operands`, a table over `glob`, `search`, `traverse` and `grep`: the line with `--files-from=-` prints what the same line prints with the paths typed as operands, and exits alike.
- `tests/shell/test_programs.py::test_a_list_is_lines_and_a_tab_ends_a_path`: `listed` over blank lines, a last line with no newline, a tab and a field, a relative path, a repeat, and bytes that are not UTF-8.
- `tests/shell/test_programs.py::test_an_empty_list_finds_nothing_and_calls_no_verb`: each of the four with an empty pipe exits 1, prints nothing, and the router double counts no call of the verb.
- `tests/shell/test_programs.py::test_a_listed_path_that_is_not_there_is_reported_and_the_rest_answer`: status 2, the message names the path as the list wrote it, and the other rows print.
- `tests/shell/test_programs.py::test_a_step_with_a_list_is_one_call_of_its_verb`: a list of 2,000 paths into each of the four; the router double counts one call of the verb, and for `grep` one `stat`.
- `tests/shell/test_programs.py::test_an_unread_pipe_is_refused`: `echo /d/a.md | search q`, `| glob '*'` and `| traverse inbound /d/b.md` exit 2 with decision 10's words and call no verb; `echo x | grep -r x /d` is unchanged.
- `tests/shell/test_programs.py::test_grep_keeps_the_order_of_its_list`: a list in an order that is not path order prints its matches in the list's order.
- `tests/shell/test_programs.py::test_grep_without_r_is_served_over_files_and_handed_back_over_a_directory`.
- `tests/shell/test_programs.py::test_grep_L_prints_the_listed_files_that_do_not_match`, and over a directory root.
- `tests/shell/test_programs.py::test_a_form_grep_does_not_serve_reads_the_listed_files`: `grep -w x --files-from=-` prints what `grep -w x a b` prints.
- `tests/shell/test_programs.py::test_a_list_from_a_file_is_one_read`, and a list file that is not there.
- `tests/shell/test_programs.py::test_a_list_past_its_bound_ends_the_program`: `FILES_FROM_BYTES` lowered by the test; status 2 and no verb called.
- `tests/shell/test_host.py::test_a_host_program_in_a_loop_leaves_the_loops_input`: the three lines of "What the code does today" print `a`, `b` and `c`.
- `tests/shell/test_host.py::test_a_statement_count_does_not_grow_with_the_list`: `search`, `grep` and `glob` with lists of 2,000 and 4,000 file paths on SQLite issue statement counts within one membership chunk of each other.
- `crates/vfs-shell/tests/host_input.rs`: against the reference host, `piped` is true for `a | p`, `p < f` and `p <<< x`, and false for `p`, `p | a`, `a | while read l; do p; done`, `a | { p; }`, `a | (p)` and `f() { p; }; a | f`; a host that answers `Input` receives the whole input and one that does not leaves the input unread for the next reader.
- `tests/shell/cases`: the five lines of "The outcome wanted", in the corpus's form.
- The Postgres leg runs `tests/shell/test_host.py::test_a_statement_count_does_not_grow_with_the_list` through the engine fixtures.

## Scope

In, as one pull request that is green at its end:

- `src/vfs/shell/programs.py`: `Invocation`, `listed`, `reads_input`, `FILES_FROM_BYTES`, the option on the four programs, the refusal of decision 10, `grep`'s decisions 12 and 13, the usage and help texts, the module docstring.
- `src/vfs/shell/host.py`: the `Input` reply, the second start, the simpler feed.
- `crates/vfs-shell/src/machine/mod.rs`, `exec.rs`, `shell.rs` and `programs/mod.rs`: `Start`'s two fields, `Reply::Input`, `Reply::Library { args }`, `Feed` without input, the mark of a directly connected input.
- `crates/vfs-shell/src/host/memory.rs`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-shell-wasm/src/wire.rs`: the same requests and replies on the reference host, the binding and the wire.
- `documentation/reference/shell.md` and a new how-to page.
- The tests above.

Out:

- **`search` scored exactly over a long list.** [A spec of its own](../2026-12-06-a-list-of-paths-handed-to-search-is-scored-exactly-at-any-length/spec.md).
- **Fields after the path** (`--score`, `--depth`) **and rows as JSON** (`--json`). They wait for the shape of a row. Decided 2026-12-06: the one result type is split into an envelope, typed rows for each verb, and one type for what a program returns. That work has no spec yet, and it decides what a row holds on the wire.
- **`xargs` and `comm`.** `xargs` has its spec. `comm` has none and is not needed: "and" is a list into the next step, "or" is `{ a; b; } | sort -u`, and "not" is `grep -L` over a list.
- **`cat --files-from`.** `cat $(... | head -3)` reads the top three today.

## What the docs must say

- `documentation/reference/shell.md`, "The verbs with no Unix name": the three usage lines with the option; a new subsection, "Steps", with the rules of decisions 2 to 5 and 10 in a table and the lines of "The outcome wanted"; why `xargs` is not the way into `search` and `traverse`.
- `documentation/reference/shell.md`, "`grep -r` and `find`": `--files-from`, the form with no `-r` over files, and `-L` among the served options.
- A new page, `documentation/how-to/find-things-in-steps.md`: ten uses, each as one line, with what each step hands the next; the two mistakes and what each now prints.
- The docstring of `src/vfs/shell/programs.py`: the list, and that a host program reads standard input only when it asks.

## Not checked

- The statement counts were measured on SQLite to 400 file roots, not on Postgres and not at 2,000 or 16,000. The test of the last decision pins them.
- `exec.rs` was read where a pipeline gives a stage its input (`:479`) and where a program is started (`:1094`); where a redirection of a simple command is applied was not read, and the mark of decision 9 may need a field on `Shell` that a compound command clears.
- The wire of `crates/vfs-shell-wasm` was not read beyond its two request arms.
- Whether a process substitution whose command is a host program can be read by `grep -f` was not checked; a review of the shell reported that it cannot.

## Choices to confirm

- **The bound of a list, 16 MiB.** Side taken: the line's default `output_bytes`. The other side is a count of paths. Bytes are what the machine already budgets, and a count can be added.
- **`traverse` prints its starts.** Side taken: unchanged. The other side leaves the starts out, so that a start that is a directory is not a root of the next step. Leaving them out later is a change of output; keeping them now changes nothing.
- **A second `--files-from` is a misuse.** Side taken: refuse. The other side reads both lists. Allowing it later is additive.
- **A repeat in a list is dropped.** Side taken: drop, first seen kept. The other side passes repeats to the verb, which answers each root once anyway.
- **`grep` with no `-r` is served over files.** Side taken: serve. The other side hands every such form to the library, one `read` a file, which costs a call a path of the list.
- **A form `grep` does not serve reads each listed file.** Side taken: hand the rewritten words to the library, bounded by `verb_calls`. The other side refuses the form. Serving more of `grep`'s options from the verb later narrows this case without changing an answer.
- **The names** `Invocation`, `listed`, `reads_input`, `FILES_FROM_BYTES`, `Input { most }`, `piped`.

## One line

A finding program of the shell takes `--files-from=FILE` and reads paths one a line as its roots or starts, in one call of its verb; it is handed standard input only when it asks, refuses a pipe it was not told to read, and no longer drains the input of a loop around it.
