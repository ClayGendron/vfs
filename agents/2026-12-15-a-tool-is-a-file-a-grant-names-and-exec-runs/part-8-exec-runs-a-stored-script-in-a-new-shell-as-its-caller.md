# `exec` runs a stored script in a new shell, as its caller

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-8-plan-review.md)); this text answered every finding of that review. It was reviewed a second time that day, "Not yet" ([the second review](plan-reviews/part-8-plan-review-2.md)), and this text answers every finding of the second, as the section "Answers to the second review of 2026-12-15" names. It has not been reviewed a third time, and nothing is built. It is part 8 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 3 to 6 and 9 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which carry rulings 48, 49, 52 and 59 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), and from the text [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md) keeps as "the draft's decision 5: how a script starts". [A probe](probes/part_8_what_a_new_shell_takes_and_what_read_gives_for_a_script.py) was run on `dev` for the facts below, and [its output](probes/part_8_output.md) is beside it.

## The outcome wanted

A file stored in the tree with the executable bit is run by naming its path.

```python
await fs.write(path="/count.sh", content='#!/bin/bash\nls "$1" | wc -l\n', executable=True, authority=ann)
run = await fs.exec("/count.sh", ["/"], authority=ann)
run.stdout     # "1\n"
run.exit_code  # 0
```

- The script runs as the caller. Each file it reads, lists or changes is a public verb called as the caller, judged as any call of that verb is.
- The script lends its caller nothing. A caller who may not read a file cannot read it by running a script that another caller wrote.
- A caller needs `read` at the path, and the file needs the bit. Without the bit the answer is exit status 126.
- A file the shell cannot run answers 126 in bash's words: a binary file, a script for another interpreter, a directory.
- The call is one step a policy judges and one row of the call log, and each verb the script calls is a row beneath it.

## Builds on

- **The verb `exec`**, on `dev`: its signature, its gate, its step and its table of statuses (`src/vfs/base.py:2440-2496`).
- **The executable bit**, on `dev`: a column of every file's row, set by `chmod` and by a write, and read by `stat` and by `read`.
- **The shell of 0.1.0**, on `dev`: one machine for each line, started by `run_line` (`src/vfs/shell/host.py:214`), whose every file access is a public verb called as the line's caller.
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: the selection of a path the kernel's catalogue serves, which is made before this part's. This part does not wait on it: until part 5 lands there is no catalogue to select.
- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: the media type of a WebAssembly module, which this part does not read.
- Nothing of the session spec is relied on.

## Terms

- **A stored file**: a row of kind `file` on a storage, as against a tool, which is no row.
- **The bit**: the executable bit of a stored file, the column `executable`.
- **The source of a body**: the column `source` of a file's row, `text` or `bytes`, which says which of `content` and `data` holds the body.
- **The `#!` line**: a first line that begins with the two bytes `#!`, which names the interpreter a file is written for.
- **A machine**: one instance of the shell's WebAssembly module, which runs one text from its start to its end.
- **A turn**: one of the places of a file system's `lines` budget, which bounds how many machines run at once.
- **A hop**: one unit of a call's hop budget (`src/vfs/base.py:3718-3737`), 16 by default.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe.

- **`exec` runs nothing on a shipped storage.** The route hands the call to a storage that declares `exec`, and no shipped storage does (`src/vfs/base.py:2496`). Run: `exec` of a script with the bit, of one without it, of a WebAssembly module, of a directory and of a missing path each answered `vfs.unsupported`, status 126. `capabilities()` held `read` and did not hold `exec`.
- **A mount's capabilities are what its storage declared, less what its mounter masked** (`src/vfs/mounts.py:130-134`).
- **One `read` gives the bit, the source, the size and a bounded part of the text.** Run: `read` with the columns `content`, `executable`, `source` and `size_bytes` and a range of 12 bytes answered the bit, `text`, 165 and the first 12 bytes. For a body of bytes the same call answered the bit, `bytes`, the size and no body, and a second `read` of the column `data` with a range answered the bytes. Run: that second read may ask `executable`, `source` and `size_bytes` beside `data`, and for a body of text it answers them with no body and no error.
- **`read` answers each failure with its own kind.** Run: a missing path and a path the caller holds below `list` answered `vfs.not_found`; a path held at `list` answered `vfs.permission_denied`; a caller with no name held below `read` answered `vfs.unauthenticated`, at a missing path as at a file; a directory answered `vfs.wrong_kind`. A deleted file was read at its trash path, with its bit.
- **A read costs a named caller three statements and the system one.** Run, counted on SQLite, transaction control left out, for a plain read and for the ranged reads of decisions 8 and 12 once the storage is warm; the first ranged read of a process issues statements of its own.
- **A body's source follows how it was written.** Run: a write that gave `data=b"echo hi\n"` stored the source `bytes`; a line's redirect of the same text stored `text`, and a redirect of bytes that are no text stored `bytes`.
- **The machine takes a name and words.** `ShellMachine` has the keywords `name` and `args` (`src/vfs/_native.pyi:103-122`), and `run_line` passes `"bash"` and no word (`src/vfs/shell/host.py:269-270`). Run: a machine started on a script's text under the name `/work/s.sh`, with two words, input and one more variable, printed `$0` as the name, `$#` as 2, each word, the directory, the variable and the line read from input, wrote to standard error, and ended with the script's `exit 3`.
- **A line's text is parsed whole before anything runs.** Run: a text whose second line does not parse printed nothing and answered `vfs.invalid.syntax`, status 2. A text of 1,400,000 bytes answered `vfs.budget_exhausted`, status 2, against the budget `source_bytes` of 1,048,576.
- **A line holds three descriptors and exports no function.** Run: `echo a >&3` answered "3: Bad file descriptor"; `exec 3>/out.txt` and `source` are refused constructs; after `export -f f` the environment held no entry for the function. A variable that is exported is in the environment, and one that is not is absent.
- **A line never runs as the system actor** (`src/vfs/shell/host.py:259-261`). Run: `vfs.invalid`, status 2.
- **A line takes a turn, and a line run from inside a line that holds the same turns takes none** (`src/vfs/shell/host.py:201`, `:281-296`).
- **`cli` takes no hop.** Run: on a file system built with `hop_budget=1`, a line's `ls` answered. `ls`, `stat`, `tree` and a search take one each, and `read` takes none (`src/vfs/base.py:3718-3737`). The budget counts the kernels a call passes through (`src/vfs/base.py:183-185`) and is 16 where a file system names none (`:384`).
- **A line with no hop left does not name the budget.** Run, with the call's budget set to none left: `cat` answered; `ls /work` printed "No such file or directory", status 2, with no error in the answer; `[ -f ]` and `test -d` of paths that exist answered false, with status 0 and no warning; a redirect printed "Invalid argument"; a pattern was left unexpanded with status 0. The shell asks `stat` before most of what it does and keeps no fact of a refused one (`src/vfs/shell/host.py:618-622`). No shipped route leaves a line without a hop today.
- **A failed answer's status is read from its first fatal error** (`src/vfs/results/execution.py:279-304`, `:323-326`), unless the answer carries a status other than 0. A line's failed answer carries 2 for a text that does not parse, for a refused construct and for a budget spent before the start, and the host prints each of those lines under the constant name `bash` (`src/vfs/shell/host.py:401`, `:439`); run by the review.

## The problem

A script is the cheapest program an agent can write, and the tree already stores it and its bit. Nothing runs it. An agent that writes `deploy.sh` and marks it executable must paste its text into `cli` to run it, and a second caller who is given the file cannot run it by name.

The danger of running it is authority. A script that ran with more than its caller holds would be a way to read what a grant withholds. So the design has one rule: the kernel reads the file as the caller and runs its text as the caller, and nothing of the file selects any other authority.

## Decisions

### Who runs the file

1. **The kernel runs a stored file where the storage that holds it does not declare `exec`.** The selection for a call of `exec` is made in this order, after the argument gate and the resolution of the path. A path the kernel's catalogue serves goes to the catalogue, by part 5. A mount that masks `exec` answers `vfs.unsupported`, 126. A storage that declares `exec` is handed the call, as today. A mount whose storage serves `read` has the file run by the kernel, as this part says. Any other mount answers `vfs.unsupported`, 126. A mount serves `read` where its `caps` hold `read`. Once the kernel is chosen, the order is: the system's refusal, the refusal of `arguments`, the depth of `exec`, the policies, the read, the bit, the size, the kind, the turn, the machine. Each refusal is answered before anything after it is done. Reason: the `exec` spec's decision 3, "whoever serves the path runs it".
2. **The kernel that was called runs the script, in its own namespace.** The paths a script names are paths of the file system the caller called. Reason: `cwd` is a path of the caller's namespace (`src/vfs/storage/protocol.py:567-585`), and a relative word in the script resolves from it.
3. **`capabilities()` holds `exec` while a mount serves `read` and does not mask `exec`.** Reason: the set says what the kernel can answer, and it can now run a stored file. `verb_tools` reads the set (`src/vfs/mcp/schemas.py:236`), so a served vfs lists `exec` from this landing; whether it stays listed and what `serve` checks at its start are part 10's.
4. **The system actor runs no script.** A call as the system answers `vfs.invalid`, status 2, in the words a line's refusal has today, before the file is read. A call from inside a policy's consultation that names another authority is refused as every routed verb's is (`src/vfs/base.py:2681`). Reason: a script's verbs are judged as its caller, and the system is judged by nothing; the rule is the line's, unchanged.
5. **A stored file has no schema.** `arguments={...}` answers `vfs.invalid`, status 2, and runs nothing. The words are handed to the script as they are, `--help` and `--json` included. Reason: the `exec` spec's decision 7.

### What is proven, and in what order

6. **The call is one `ExecStep`, and the policies are asked before the file is read.** The step holds the path, the words, the input, the directory and the environment, as today. Reason: a policy judges a call on what the caller asked, as for every verb.
7. **A script that runs a script is bounded by a count of its own, and a script's verbs keep their hops.** Each call of `exec` that the kernel or its catalogue answers adds one to the depth of `exec` for as long as it runs. The depth is a context variable of `src/vfs/deadline.py`, where the kernel, the catalogue and a line's host can each read it, and part 7's decision 9 counts a tool that runs a tool in the same one. A call that would take the depth past the file system's `hop_budget`, 16 where none is named, answers `vfs.budget_exhausted`, status 137, and reads nothing. The count is given back at the call's return, so it bounds depth and never the number of scripts run one after another. A file system built with a `hop_budget` of 0 or below runs no script: the first call is past the ceiling. `src/vfs/deadline.py` gains `current_exec_depth()`, which reads the count, and the context manager `exec_depth()`, which adds one and gives it back; the part built first adds them and parts 7 and 9 use them. No hop is taken: a script's `ls`, its tests and its redirects have the hops its caller had. Reason: a script that runs itself must end. The hop budget counts the kernels a call passes through, and a script enters none. And a hop taken from a script would make the innermost script wrong in silence: run, a line with no hop left answers false to `[ -f ]` of a file that exists and names no budget. The `exec` spec's decision 4 drew on the hop budget itself, and this is choice 7.
8. **The file is read by one call of the public verb `read`, as the caller.** It asks the columns `content`, `executable`, `source` and `size_bytes` and a range from 0 whose length is the lesser of `source_bytes` plus one and 2,147,483,647, the longest a `read` takes. The read is a step the policies judge and a row of the call log whose parent is the row of `exec`. The read's `via` is the call's own: `None` for a direct call, and the line for a call a line made. Reason: the proof of `read` is then the read itself, with no second reading of rights; and a policy that denies a caller the file's text denies its running.
9. **A read that fails is the call's failure, with the read's own kind.** The error of `read` is carried as the error of `exec`, and the status is read from its kind by the table `exec` has.

    | What `read` answers | Status of `exec` |
    |---|---|
    | `vfs.not_found`: no such path, or a named caller holds less than `list` | 127 |
    | `vfs.permission_denied`: the caller holds `list` and not `read` | 126 |
    | `vfs.unauthenticated`: a caller with no name who holds less than `read`, whether or not the path holds anything | 126 |
    | `vfs.wrong_kind`: a directory | 126 |
    | any other kind | as the table of `exec` reads it |

10. **A file without the bit answers `vfs.permission_denied`, status 126, and runs nothing.** The message is "Permission denied: the file does not carry the executable bit". It is answered only to a caller the read admitted. Reason: ruling 52; bash's words and status for the same file; and a caller who may read the file may see its bit by `stat`.
11. **A script longer than `source_bytes` answers `vfs.budget_exhausted`, status 137, and runs nothing.** A body is past the budget when `size_bytes` is greater than `source_bytes`, or when the row carries no `size_bytes` and the body fetched is longer than `source_bytes`. No more than `source_bytes` plus four bytes is fetched, since a range of text ends on a character. An empty file with the bit runs and answers 0. The checks run in the order of decisions 10, 11 and 12: the bit, then the size, then the kind. So a file without the bit answers 126 whatever its size, and a WebAssembly module longer than `source_bytes` answers 137 until spec 6 reads the kind first. A row whose `executable` is not `True` carries no bit. Reason: the machine refuses a longer text, and the kernel answers before it starts one.

### What kind of file it is

12. **A file is run by its kind, read from its first bytes.**

    | The body | What happens |
    |---|---|
    | text with no `#!` line | the shell runs it |
    | text whose `#!` line names the shell, by decision 13 | the shell runs it |
    | text whose `#!` line names anything else | `vfs.wrong_kind`, 126: "`<interpreter>`: bad interpreter: No such file or directory" |
    | bytes that are UTF-8 text and hold no NUL byte | read as text, by the three rows above |
    | any other bytes, a WebAssembly module included | `vfs.wrong_kind`, 126: "cannot execute binary file: Exec format error" |

    A body whose source is `bytes` is fetched by a second `read`, since one read cannot name both body columns with a range. The second read asks `data`, `executable`, `source` and `size_bytes` with the same range, and decisions 10 to 12 are applied to its row alone, so a body of bytes is run from one read. The second read is a call of the public verb as the caller, a step the policies judge and a row beneath the row of `exec`, with the call's own `via`. A row whose `source` is not `bytes` is read as text from `content`. A row that carries no `content`, and after the second read no `data`, with a `size_bytes` other than 0, answers `vfs.wrong_kind`, 126, "cannot execute: the storage returned no body", and runs nothing. Where that row's source is `text`, the file was rewritten between the two reads: the call answers `vfs.conflict`, status 126, and runs nothing. A second read that fails is the call's failure, by decision 9. One byte-order mark at the start of a body is dropped before the first line is read and before the text is handed to the shell, so `#!` behind it is a `#!` line; bash on Linux runs such a text as it stands, and a Python file saved with the mark would then be run as bash. Reason: the `exec` spec's decision 4; a script uploaded with `data=` is still a script; and a module answers 126 until spec 6 runs it.
13. **The shell is named by a `#!` line of exactly this shape.** After `#!` come optional blanks, then a path whose last name is `bash` or `sh`, or a path whose last name is `env` followed by blanks and the one word `bash` or `sh`. Blanks may follow, and nothing else. So `#!/bin/bash`, `#!/bin/sh`, `#!/usr/bin/env bash`, `#! /usr/local/bin/bash` and `#!/usr/bin/env sh` name the shell. `#!/bin/bash -e` does not, and is answered by the rule for a further word below. A line that ends in a carriage return does not, as on Linux. Seven rules make the shape exact. A blank is a space or a tab. The line is the bytes after `#!` up to the first newline or the end of the body. The path begins with `/`, so `#!bash` does not name the shell. A line that names the shell and holds any further word, `--` and `env -S bash` included, answers "bad interpreter: a word after the shell's name on the `#!` line is not taken; set the option with `set` on the next line", which stands for `-e` as for every other word. For a path whose last name is `env`, the words after it that begin with `-` are passed over. Where the first word left is `bash` or `sh`, the line names the shell, and it holds a further word where a word was passed over or a word follows. Where the first word left is any other word, that word is `<interpreter>`. Where no word is left, `<interpreter>` is the path of `env`. For any other path, `<interpreter>` in row 3 of decision 12 is the first word of the line. It is cut to 127 bytes and shown through the escapes a caret line uses (`_shown`, `src/vfs/results/execution.py`), so a carriage return reads `/bin/bash\x0d`. A `#!` line with no word answers "bad interpreter: the `#!` line names nothing". `dash`, `ash`, `zsh` and `ksh` do not name the shell. Reason: an option dropped in silence changes what a script does after a failure, and a refusal that names the fix does not. It is choice 1.
14. **`sh` is the same shell.** A script written for `/bin/sh` is run by the one machine, which is bash. Reason: there is one shell, and a second mode is not built.

### How the script starts

15. **A script starts a new machine on the file's text.** `run_line` gains the keywords `name` and `args`, and the kernel passes the file's full path and the call's words. So `$0` is the path, `$1` onward are the words, and an error of the script reads "`/work/s.sh`: line 3: ..." as bash's does. The machine prints its own errors under the constant `bash` today, whatever name it is given: the name reaches `$0` and one message of `getopts` alone (`crates/vfs-shell/src/machine/exec/mod.rs:139`, `crates/vfs-shell/src/machine/builtins/control.rs:164`). This part changes the machine to print each of them under its name, so a line's errors read as they do and a script's begin with its path. It is choice 8. The lines `run_line` prints itself, for a text that does not parse and for a spent budget, are printed under the name it was given, where they carry the constant `bash` today. Reason: the executable-bit spec's kept decision 5, "as a new bash process does, and not in a subshell"; and once part 9 lets a line run a script, an error printed under one constant cannot be told from an error of the line that ran it.
16. **The script is parsed whole before any of it runs.** A script that does not parse answers `vfs.invalid.syntax`, status 2, and changes nothing, where bash would have run the lines above the error. Reason: the machine's rule for every text, which makes a broken script safe to send twice.
17. **It starts in `cwd`, with the input given.** `cwd` is taken as `cli` takes it and is not checked to exist. `stdin=None` and `stdin=b""` both start the script with no input, so its first read finds the end. Reason: a machine has one input, and a script cannot tell an input that is not connected from one that is empty, as a process started with `/dev/null` cannot.
18. **`env` is the whole environment of the new shell.** A mapping is exactly the variables the script starts with, each exported, with `PWD` added. A `PWD` the mapping names is replaced by `cwd`. `env=None` starts the script with the environment a line starts with (`src/vfs/shell/host.py:151-156`). Reason: a script run from Python with no environment named then runs as the same text does through `cli`. It is choice 3.
19. **Nothing else of a caller's shell reaches the script.** A script is handed no variable that was not exported, no function, no option and no alias. An exported function is not passed, since a line's environment holds none. No descriptor beyond the three exists in a line, so none is passed. Reason: run, each is so on `dev`; the executable-bit spec's kept text named exported functions and open descriptors, and neither exists to hand over.
20. **The script runs under the file system's budgets, as a `cli` call that names no `limits` does.** It takes a turn of `lines` before its machine is made, and the wait spends its deadline. Called from inside a running line, it takes no second turn, it runs under that line's ceilings where the line lowered them, and it ends at that line's deadline if that is sooner. `run_line` binds its ceilings and its deadline in a context variable beside the one that holds its turns, and the kernel reads it. For each budget the script runs under the lower of the called file system's own and the running line's, and its deadline is the sooner of the two. The deadline of a script started at the top is made when the turn is asked for, after the policies and the read, as part 5's decision 17 has a tool's. A script starts with its caller's ceilings and not with what its caller has left of them; the deadline and the depth of `exec` bound the whole. Reason: a line that was lowered must not raise its budgets by naming a file.

### What the script may do, and what comes back

21. **Every effect of the script is a public verb called as the caller.** Each is gated, judged by the policies and logged, and its row's parent is the row of `exec`. Each step's `via` is a `Line` holding the script's text and its directory. The machine is no call of `cli` and leaves no row of its own. Reason: the `exec` spec's decision 5.
22. **Nothing a caller stores selects another authority.** The kernel reads no owner, no mode beyond the bit and no mark of the file to decide whom the script runs as. Reason: ruling 52, "a script runs as the caller".
23. **The answer is the shell's answer, made this call's own.** It holds what the script wrote to the two streams, its exit status, its `statuses` and `fuel_used`, and as warnings each thing vfs refused inside it; its `ops` is `("exec",)`. A script that ran and exited 3 is a successful call with status 3. The order of writes between the two streams is not kept, as for any `Run`.
24. **A script the shell did not run to its end is a failed call, and its status is read by the table `exec` has.** The arm reads the status from the first fatal error of the shell's answer, for every answer that failed, before `run_of`, which keeps a failed answer's status when it is not 0. So a text that does not parse is 2; a construct the shell refuses, `source` or `exec` with a redirection, is `vfs.unsupported`, 126, where a line answers 2; a budget spent before the start (`fuel`, `tokens`, `depth`, `source_bytes`, `memory_bytes`) is 137, where a line answers 2; a budget spent while running is 137, a deadline 124 and a cancel 130. Reason: one published table says how `exec` reads a kind, and a caller reads one table.
25. **A refusal made before a machine is started writes nothing to the streams.** The error holds the kind, the path and the words. A script that does not parse was handed to a machine, and its standard error holds that shell's message. The same holds for a construct the shell refuses and for a budget spent before the start or while running: standard error holds the shell's line, which begins with the script's path by decision 15, and standard output what the script had written. A line that made the call prints bash's line from them, which is part 9's.
26. **The text of the last read is the text run.** A body of text is read once and a body of bytes twice, by decision 12. A change to the file after the read does not reach the running script. A call sent twice runs twice.
27. **A call through a session is the same call with the session's authority.** What the session's guard, its turn and its shell do for the verbs a script calls is decided with the session spec, as part 7's decision 6 says for a tool.
28. **No path is tested for itself.** A deleted script is run from its trash path, `/trash/<path>` by part 17, where `read` answers it, with the bit its row keeps. Reason: the plan's rule that no verb tests for itself whether a path lies beneath one of the root's views.

## Cost

The multiplier is the verb call, about 150,000 a day and about 20 a second at peak. The share that are `exec` of a script is not known.

- **Before the script starts**: one policy step and one log row for `exec`, and one `read`, which is one more step, one more row and three statements for a named caller. A body stored as bytes adds a second `read`. The bit and the kind cost no statement: they are columns and bytes of that read.
- **The body fetched** is at most `source_bytes` plus four bytes, 1,048,580 by default, whatever the file's size. A call that waits for a turn holds its script's text for the wait.
- **One machine** is made on the shell's pool, as for a line, and holds no worker while a verb is awaited.
- **Each verb the script calls** costs what it costs in a line: its statements, one step and one row.
- **Machines alive at once.** The `lines` budget counts the lines and scripts started at the top. A script run from inside a line takes no turn, so the machines alive are bounded by the turns only at the top, and each holds at most `memory_bytes`; what a line or a tool can start side by side beneath one turn is part 9's figure and part 7's. Nothing in this part alone lets a script run a script; part 9 does.
- **No lock and no transaction is open while a script runs.** The read has returned before the machine is made, and each verb of the script opens and closes its own.
- **Nothing is added to a write, an index pass or a rebuild.**

## Left as it is

- **`SupportsExec` and a storage that declares it.** Such a storage is handed the call and judges the caller itself, as today.
- **The bit**: how it is stored, set and shown.
- **`cli`**: its signature, its budgets and its statuses. A line that is refused before its start still answers 2.
- **The machine.** No instruction, builtin or budget of the shell changes. The name its errors are printed under does (decision 15). It is started with a name and words it already takes.
- **A `Run`'s streams are text.** A script that writes bytes that are no text has them replaced in the answer, as a line's are.
- **`VERB_RUNGS`**: the row for `exec` stays `read` (`src/vfs/ops.py:375`), which is a stored file's rung.
- **A storage that wraps a kernel.** None is shipped. One that declares `exec` is handed the call by decision 1 and would run a script beneath it in the wrapped kernel's namespace, with a `cwd` that names the outer one. Such a storage must not declare `exec` only because the kernel it wraps runs stored files: a script run there acts in the wrapped namespace, where the outer mount's `permissions` and its masks other than `exec` do not bind. The docstring of `capabilities()` says so.
- **The hop budget and what a line does with none left.** The budget counts kernels and this part takes none from it. That a line with no hop left reads a refused `stat` as an absent path is a fact of the shell on `dev` that no shipped route reaches; it is written up as [a spec of its own](../2026-12-15-a-line-reads-a-stat-it-was-refused-as-a-path-that-is-absent/spec.md).

## Tests

In `tests/base/test_exec_scripts.py`, on a file system in memory, unless a line says otherwise. Each is written and seen failing before the code.

- `test_a_script_with_the_bit_runs_as_its_caller`: the outcome's script; the streams, the status and `ops`.
- `test_a_script_reads_its_name_its_words_its_directory_and_its_input`: `$0`, `$#`, each word with a blank inside it kept whole, `pwd`, and a line read from `stdin`; with `stdin=None` and with `b""` the read finds the end.
- `test_a_script_lends_its_caller_nothing`: a script written by one caller, which reads a file the second caller holds nothing at, is run by the second caller, who holds `read` at the script: the script's `cat` prints "No such file or directory", the answer holds a `vfs.not_found` warning, and standard output holds nothing of the file. With `list` at the file the words are "Permission denied" and the warning is `vfs.permission_denied`.
- `test_each_verb_of_a_script_is_judged_and_logged_beneath_exec`: a recording policy is shown the `ExecStep`, the `read` of the file, and each verb of the script with `via` a `Line` of the script's text; the log holds a row for each, whose parent is the row of `exec`.
- `test_a_policy_that_denies_the_step_reads_nothing`: a policy that denies the `ExecStep`; a spy on the root storage counts zero calls.
- `test_a_policy_that_denies_the_read_of_the_file_denies_its_running`: a policy that denies the `ReadStep`, which it is shown with the range, the four columns and the call's own `via`; `vfs.permission_denied.policy`, 126, and no machine made.
- `test_exec_from_inside_a_consultation_runs_nothing`: a policy that calls `exec` of a script as a named caller and as the system; each `vfs.invalid`, and no machine made.
- `test_a_script_on_a_second_mount_runs_in_the_namespace_of_the_kernel_called`: a script stored on a storage mounted at `/m`, run with `cwd='/'`, reads `/work/a.txt` of the root and `m/b.txt` of the mount by a relative word.
- `test_the_refusals_of_a_stored_file`, one case for each row: a missing path, 127; a path below `list`, 127 with the answer a missing path gives; at `list`, 126; a caller with no name below `read`, `vfs.unauthenticated`; a directory; a file without the bit; a module with the WebAssembly magic bytes; bytes that are no text; `#!/usr/bin/python3`; `#!/usr/bin/env python3`; `#!/bin/bash -e` and `#!/usr/bin/env -S bash -e`, each in the words of the rule for a further word; `#!/bin/sh -u`; `#!/bin/bash --`; `#!/usr/bin/env -i bash`; `#!/usr/bin/env` alone, whose `<interpreter>` is the path of `env`; `#!bash`; `#!/bin/dash`; `#!` alone; a first line of a megabyte; `#!/bin/bash` followed by a carriage return, whose words show `\x0d`. Each asserts the kind, the status, the words of decision 13, empty streams, and that no machine was made, counted by a spy on `extension().ShellMachine`. A caller with no name is answered the same at a missing path. A file without the bit that is longer than `source_bytes` answers 126, and a module longer than it answers 137.
- `test_the_shapes_of_a_first_line_that_name_the_shell`: each shape of decision 13 runs, with a space and with a tab as the blank, and behind one byte-order mark.
- `test_a_script_stored_as_bytes_runs`: a body written with `data=` runs, and the storage is asked two reads; a recording policy is shown two `ReadStep`s, and the log holds two rows of `read` beneath the row of `exec`; the same body behind a byte-order mark runs. A storage double whose row carries no body and a `size_bytes` of 5 answers `vfs.wrong_kind`, 126, and no machine is made.
- `test_a_file_rewritten_between_the_two_reads_runs_nothing`: a storage spy rewrites the body as text after the first read, and in a second case clears the bit: `vfs.conflict` and `vfs.permission_denied`, each 126, and no machine made.
- `test_a_script_past_the_source_budget_is_137_and_is_not_fetched_whole`: a file of twice `source_bytes`; the read asked a range of the budget and one byte, and no machine was made.
- `test_a_script_that_does_not_parse_runs_nothing`: a write on the first line and a syntax error on the last; status 2, `vfs.invalid.syntax`, and the file the first line names does not exist.
- `test_a_script_the_shell_did_not_run_reads_its_status_from_the_table_of_exec`: a file system built with `tokens` of 3, 137; a script that holds `source`, 126; a syntax error, 2; each asserts that standard error begins with the script's path.
- `test_an_error_of_a_script_is_printed_under_its_path`: a script whose third line is an unknown command, whose fourth writes to descriptor 3 and whose fifth is `cd` to a missing directory; each line of standard error begins "`/work/s.sh`: line" and its number; the same text through `cli` begins `bash:`.
- `test_a_script_that_exits_three_is_a_successful_call`: `success` is true, `exit_code` is 3, `statuses` holds the pipeline and no error is fatal.
- `test_an_empty_script_exits_zero`: an empty text and an empty body of bytes.
- `test_a_cwd_that_does_not_exist_starts_the_script`: `pwd` prints it and a relative `cat` answers "No such file or directory".
- `test_a_call_sent_twice_runs_twice`: a script that appends one line; two calls, two lines.
- `test_the_environment_of_a_script`: with `env=None` the script prints the line's default `HOME` and `PATH`; with a mapping it prints those variables and `PWD` and no other; a mapping that names `PWD` prints `cwd` for it.
- `test_the_system_runs_no_script` and `test_arguments_for_a_stored_file_are_invalid`: each `vfs.invalid`, 2, with zero calls on the storage.
- `test_the_depth_of_exec_is_counted_apart_from_the_hops`: on a file system built with `hop_budget=1`, the script's `cat` answers, its `ls` lists, its `[ -f ]` of a file that exists is true and its `echo x > f` writes; three scripts run one after another each answer; and the depth read by `current_exec_depth()` inside the script is 1 and after the call 0. A call entered at a depth equal to the budget is 137 and reads nothing, with zero calls on the storage. On a file system built with `hop_budget=0` the first call is 137.
- `test_a_script_run_counts_the_statements_of_one_read`: for a named caller, the statements issued before the script's first verb are the three of a `read`. One read of another file is made first, since the first ranged read of a process issues statements of its own.
- `test_a_script_takes_a_turn_and_runs_under_the_budgets_of_the_file_system`: on a file system built with `verb_calls` of 3, a script that calls four verbs ends 137; with `lines` of 1 held by a waiting line, a script waits and ends 124 at its deadline.
- `test_a_mount_that_masks_exec_runs_no_script`, `test_a_storage_that_declares_exec_is_still_handed_the_call` and `test_capabilities_hold_exec_where_a_mount_serves_read`.
- `test_a_deleted_script_runs_from_its_trash_path`.
- `test_a_change_to_the_file_does_not_reach_the_running_script`: the script overwrites its own file and then prints; the text read first is what runs.
- `test_every_face_runs_a_script`: the four faces, each a `Run`.
- `test_a_script_started_inside_a_running_line_takes_no_turn_and_the_lower_budgets`: a storage double mounted at `/hook` whose `read` awaits `exec` of a script, reached by a line's `cat /hook/x`. On a file system built with `lines` of 1 the script runs and does not wait. In a line whose `verb_calls` is lowered to 3, a script that calls four verbs ends 137. In a line whose deadline has passed, the script ends 124. Part 9 writes the same two cases through its own route. This part also pins the context variable in `tests/shell/`: inside a line run with lowered `limits`, the variable holds those ceilings and that deadline, and after the line it holds nothing.
- In `tests/shell/`: `run_line` with `name` and `args` starts the machine under them and prints its own lines under the name, and without them is unchanged.
- In the tests of `crates/vfs-shell`: a machine started under a name prints each of its error lines under that name, and one started under `bash` prints what it prints today.
- The existing `tests/base/test_exec.py::test_exec_where_nothing_serves_the_path_is_unsupported_with_status_126` is kept for a mount whose storage serves neither `exec` nor `read`.
- These assert that a file system whose storage serves `read` has no `exec`, or answers it `vfs.unsupported`, and are rewritten to the new set and the new answer: `tests/base/test_gates.py:148`, `:158`, `:160`, `:168`, `:170` and `:178`; `tests/base/test_mounts.py:1090` and `:1105`; `tests/base/test_mount_admin.py:104` and `:401-405`; `tests/base/test_exec.py:164-194`. `test_capability_snapshot_is_taken_at_mount_time_not_live` is moved to a capability other than `exec`. `tests/mcp/test_serve.py:1125` and `tests/mcp/test_command.py:824` assert 22 tools and become 23 with `exec` among them, `tests/mcp/test_serve.py:1174` becomes 22, and `test_verbs_endpoint_reflects_mounted_exec_capability` is rewritten to a root that masks `exec`, 22, and one that does not, 23.

## Scope

In: `src/vfs/deadline.py` (the context variable of the depth of `exec`, `current_exec_depth()` and `exec_depth()`); `src/vfs/base.py` (the selection for `exec`, the depth of `exec` counted and given back, `capabilities()` and its docstring, and the docstrings of `exec` and of `hop_budget`); `src/vfs/steps.py` (the words of `ExecStep` for `stdin` and `env`); `src/vfs/shell/host.py` (`name` and `args` on `run_line`, the context variable of a running line's ceilings, and the function that runs a script's text under the file system's budgets); a new `src/vfs/shell/scripts.py` (the reading of a first line, the kind of a body, and the refusals of decisions 10 to 13); `crates/vfs-shell/src/machine` (each error line printed under the machine's name), with the crate's tests and the rebuild of the extension; the documentation pages named below; the six test files named under Tests whose cases are rewritten; and the tests named. `scripts/docs.sh check` is run, since docstrings and pages change, and `scripts/ci.sh` runs the crate's tests and builds its WebAssembly module (`scripts/ci.sh:62-65`).

Out:

- A line that runs a file by its name or its path, `bash s.sh`, and what a line prints for a refusal: part 9.
- A stored WebAssembly program and `python3 s.py`: spec 6.
- Whether `exec` stays listed at `/mcp/verbs` and the startup check of `serve`: part 10.
- An argument on the `#!` line, an exported function, and a descriptor beyond the three.
- A second mode of the shell for `sh`.
- A request key for `exec`: ruling 56.

## What the docs must say

- The docstring of `exec` (`src/vfs/base.py:2451-2482`): the sentence "Nothing else runs anything in this release" becomes what the kernel runs: a stored file with the bit, as the caller, in a new shell; the order of the proof; and the rows of decision 9 and 12 beside the table of statuses.
- The docstring of `hop_budget` (`src/vfs/base.py:315`): the same number bounds how deep one `exec` may run another. The hop budget's own docstring (`:3718-3731`) is unchanged, since no hop is taken.
- The docstring of `capabilities()` (`src/vfs/base.py:835-840`): the set also holds `exec` wherever a mount serves `read` and does not mask `exec`, which no mount's own `caps` shows; and a storage that wraps a kernel does not declare `exec` on that ground.
- The docstring of `exec` (`src/vfs/base.py:2457-2460`) and the words of `ExecStep` (`src/vfs/steps.py:715`, `:719`) for `stdin` and `env`: what each `None` means for a stored file.
- `documentation/reference/shell.md`: a section on running a stored script through `exec`: what it needs, how it starts, that it is parsed whole, what the first line may say, that `sh` is the same shell, and that an error of a script is printed under the script's path where a line's is printed under `bash`. A policy on `ExecStep` is shown the path and the words and not the text, which is read after the policy answers; a policy that must judge the text judges each step the script makes, whose `via` holds it.
- `documentation/reference/glossary.md:112`: "Set, the file may be run by naming it" gains what running needs: `read` at the path, and the bit.
- `documentation/reference/access-levels.md:47`: the bit "is not a right" stays, and gains: running a file needs `read` and the bit. A script acts as whoever runs it. Running a file another caller wrote gives that file the runner's rights for the run, and nothing of the rights of the caller who wrote it.
- `documentation/how-to/expose-over-mcp.md:75`: `exec` is among the verbs listed. It runs a stored script in the shell, so a surface served as verbs alone reaches the shell through it; `tools=` without `exec`, or `exec` masked on every mount that serves `read`, keeps it out; a mask on the root alone leaves a script on another mount running, and its verbs reach the root. Part 10 carries the same page.

## Earlier decisions this reverses

- **The executable-bit spec's kept decision 5**, where a new shell "starts from the line's exported variables and exported functions, its working directory and its open descriptors". The variables and the directory stand, as `env` and `cwd`. Exported functions and descriptors beyond the three are not passed, since a line has neither (decision 19).
- **The `exec` spec's decision 4**, where "the WebAssembly magic number starts the stored-program host where it is installed". Until spec 6 a module answers 126 (decision 12).
- **The `exec` spec's decision 4**, where a first line of `#!/bin/bash`, `#!/bin/sh` or `#!/usr/bin/env bash` starts the shell. The shapes are widened to any directory and to `env sh`, and an argument is refused in words (decision 13).
- **The docstring of `cli`**, where a budget spent before the start is status 2. It stands for `cli`; through `exec` the same refusal is 137, and a refused construct is 126 (decision 24).
- **The docstring of `exec`**, where `env=None` hands none and `stdin=None` is told from `b""`. Both stand for a storage that declares `exec`; for a stored file `None` is a line's environment and no input (decisions 17 and 18).
- **The `exec` spec's decision 4**, where "the existing hop budget bounds a script that runs a script". The same number bounds it, counted as the depth of `exec` and not taken from the hops (decision 7).

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-8-plan-review.md) ended "Not yet", with one finding ranked High, four Medium and thirteen Low. Each is answered in the text above, and none is left open. The review first read the part one commit before decision 25 was made clearer, and read that decision again as amended.

- **H1, what a script loses under the hop.** Decision 7 takes the other side the review put: the depth of `exec` is counted on its own, with `hop_budget` as its ceiling, and a script's verbs keep their hops. Part 7's decision 9 and part 9's decisions 21 and 27 are moved to the same count. What a line does with no hop left is under "What the code does today", in the probe, and in a spec of its own. Choice 7.
- **M1, a body of bytes read twice.** Decisions 12 and 26, with the review's text: the second read is judged alone, and a body rewritten as text between the reads answers `vfs.conflict`. One test.
- **M2, where a failed shell's status is read.** Decisions 15, 24 and 25: the arm reads the status before `run_of`, a refused construct is 126, and the shell's own lines begin with the script's path. One test.
- **M3, six promises with no test.** Tests holds each.
- **M4, the shape of a `#!` line.** Decision 13, with the review's six rules, and a case for each in the two tests of first lines.
- **L1 to L13.** The range's cap (decision 8); a caller with no name at a missing path (decision 9); the order of the bit, the size and the kind, and a row with no size (decision 11); a byte-order mark, dropped (decision 12); the lower of each budget and the start of the deadline (decision 20); three docstrings, the gate and two reversals (docs, Scope, reversals); the tests the landing turns red (Tests); the three runs missing from the probe, now in it (probe, Tests); the bound on machines and the text held for a turn (Cost); the read's `via` and the order of the refusals (decisions 1 and 8); the two cases moved to part 9 (Tests); what the docs say of a runner's rights, a policy and a surface of verbs alone (docs); and a storage that wraps a kernel (Left as it is).

## Answers to the second review of 2026-12-15

[The second review](plan-reviews/part-8-plan-review-2.md) read the text above at `f093edf6` and ended "Not yet", with one finding ranked High, two Medium and eight Low. It found the first review's High closed, with M1 and M3, and M2, M4 and three of the Lows closed in part. Each finding is answered in the text above, and none is left open.

- **H1, an error of a script is not printed under its path.** The first of the two texts the review gave is taken: the machine prints each of its errors under the name it was started with (decision 15), which is a change to the shell's Rust crate. "Left as it is", Scope and the docs say so, and two tests are named, one through `exec` and one in the crate. The other side keeps the machine and prints `bash:` for a script, and it is choice 8.
- **M1, two sets of words for one line, and `env`.** Decision 13 holds one set of words for a further word, and a seventh rule for a path whose last name is `env`. The test of refusals holds the three cases.
- **M2, a running line's ceilings built here and tested nowhere.** The test is written in this part, through a storage double whose `read` awaits `exec`, with the review's text. The cut is not moved.
- **L1 to L8.** The three assertions of `tests/mcp/` and the test of the endpoint (Tests, Scope); the words of the leak test (Tests); choice 6; the docs sentence on a mask (docs); a `hop_budget` of 0 and the two names in `src/vfs/deadline.py` (decision 7, Scope, Tests); a mapping that names `PWD` (decision 18, Tests); a row with no body (decision 12, Tests); and the second read as a step and a row (decision 12, Tests).

## Not checked

- Nothing of the design was prototyped. The probe started a machine under a name by patching the one call that builds it, which shows what the machine does with a name and words and nothing about the route.
- What a machine costs to start, in time or in memory, was not measured.
- The second `read` of a body of bytes was run for one small body. That a range bounds what a storage fetches for a large one was shown by the probe of part 6 and not run again.
- Whether `size_bytes` of a text body is its length in UTF-8 bytes for every body was read from one body of 165 bytes.
- The Postgres leg was not run. The arm is the kernel's and issues no statement of its own.
- How the context variable of a running line's ceilings behaves across the shell's pool was not run.
- The share of verb calls that are `exec` of a script is not known.
- The depth of `exec` was not prototyped. What a line does with no hop left was run, and is the reason the count is its own.
- A file rewritten between the two reads of a body of bytes was not run; that the second read answers a body of text with no body and no error was.
- Whether a `stat` refused for a reason other than a spent hop, a storage that cannot be reached or a deadline, reads as an absent path in a line was not run.
- The change to the machine was not prototyped. The constant was counted by a search of `crates/vfs-shell/src`, which found it in 14 files, and no line of the crate was changed.
- Whether a storage double's `read` can await `exec` inside a running line was run by the second review's probe and not by this part's.
- The text as revised for the second review has not been reviewed a third time.

## Choices to confirm

1. **An argument on the `#!` line.** The side taken: `#!/bin/bash -e` is refused, 126, in words that name the fix (decision 13). The other side honours a cluster of the options `set` takes by starting the shell with them, which runs more scripts as written and adds a list of options to keep true to bash.
2. **A script stored as bytes.** The side taken: bytes that are UTF-8 text with no NUL byte run, at the cost of a second read (decision 12). The other side calls every body of bytes a binary file, which is one read and refuses a script uploaded with `data=`.
3. **What `env=None` starts a script with.** The side taken: the environment a line starts with (decision 18). The other side is an empty environment, which is what the docstring's "`None` hands none" says for a storage.
4. **The kind of the refusal for a file without the bit.** The side taken: `vfs.permission_denied`, told apart by its words (decision 10). The other side adds a child kind, which a program can test and which is one more name of the vocabulary.
5. **Whether the system actor may run a script.** The side taken: it may not, as it may run no line (decision 4).
6. **What a script run from inside a line may spend.** The side taken: its caller's ceilings anew, bounded by the caller's deadline and the depth of `exec` (decision 20). The other side draws on what the caller has left, which needs the machine to report and take a remaining count for each budget.
7. **What bounds a script that runs a script.** The side taken: a depth of `exec` counted on its own, whose ceiling is `hop_budget`, so a script's own verbs keep the hops its caller had (decision 7). The other side is the `exec` spec's decision 4 as written, one hop of the existing budget, at the cost that the innermost script's tests and listings fail without naming the budget, and that a file system built with `hop_budget=1` runs scripts that can read and cannot list.
8. **The name an error of a script is printed under.** The side taken: the script's path, as bash prints it, which changes each error line of the shell's Rust crate to print under the machine's name (decision 15). The other side leaves the crate as it is and prints every error under `bash`, which is no change to the shell and cannot tell an inner script's error from its caller's; it would also reverse the executable-bit spec's kept decision 5.

## One line

`exec` of a stored file reads it once as the caller, asks for the bit, and runs its text in a new shell as the caller, under the file system's budgets and to a bounded depth; anything the shell cannot run answers 126 in bash's words.
