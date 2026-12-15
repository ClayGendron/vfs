# `exec` runs a stored script in a new shell, as its caller

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 8 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 3 to 6 and 9 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which carry rulings 48, 49, 52 and 59 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), and from the text [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md) keeps as "the draft's decision 5: how a script starts". [A probe](probes/part_8_what_a_new_shell_takes_and_what_read_gives_for_a_script.py) was run on `dev` for the facts below, and [its output](probes/part_8_output.md) is beside it.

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
- **One `read` gives the bit, the source, the size and a bounded part of the text.** Run: `read` with the columns `content`, `executable`, `source` and `size_bytes` and a range of 12 bytes answered the bit, `text`, 165 and the first 12 bytes. For a body of bytes the same call answered the bit, `bytes`, the size and no body, and a second `read` of the column `data` with a range answered the bytes.
- **`read` answers each failure with its own kind.** Run: a missing path and a path the caller holds below `list` answered `vfs.not_found`; a path held at `list` answered `vfs.permission_denied`; a caller with no name held below `read` answered `vfs.unauthenticated`; a directory answered `vfs.wrong_kind`. A deleted file was read at its trash path, with its bit.
- **A read costs a named caller three statements and the system one.** Run, counted on SQLite, transaction control left out.
- **A body's source follows how it was written.** Run: a write that gave `data=b"echo hi\n"` stored the source `bytes`; a line's redirect of the same text stored `text`, and a redirect of bytes that are no text stored `bytes`.
- **The machine takes a name and words.** `ShellMachine` has the keywords `name` and `args` (`src/vfs/_native.pyi:103-122`), and `run_line` passes `"bash"` and no word (`src/vfs/shell/host.py:269-270`). Run: a machine started on a script's text under the name `/work/s.sh`, with two words, input and one more variable, printed `$0` as the name, `$#` as 2, each word, the directory, the variable and the line read from input, wrote to standard error, and ended with the script's `exit 3`.
- **A line's text is parsed whole before anything runs.** Run: a text whose second line does not parse printed nothing and answered `vfs.invalid.syntax`, status 2. A text of 1,400,000 bytes answered `vfs.budget_exhausted`, status 2, against the budget `source_bytes` of 1,048,576.
- **A line holds three descriptors and exports no function.** Run: `echo a >&3` answered "3: Bad file descriptor"; `exec 3>/out.txt` and `source` are refused constructs; after `export -f f` the environment held no entry for the function. A variable that is exported is in the environment, and one that is not is absent.
- **A line never runs as the system actor** (`src/vfs/shell/host.py:259-261`). Run: `vfs.invalid`, status 2.
- **A line takes a turn, and a line run from inside a line that holds the same turns takes none** (`src/vfs/shell/host.py:201`, `:281-296`).
- **`cli` takes no hop.** Run: on a file system built with `hop_budget=1`, a line's `ls` answered. `ls`, `stat`, `tree` and a search take one each, and `read` takes none (`src/vfs/base.py:3718-3737`).
- **A failed answer's status is read from its first fatal error** (`src/vfs/results/execution.py:279-304`, `:323-326`), unless the answer carries a status other than 0.

## The problem

A script is the cheapest program an agent can write, and the tree already stores it and its bit. Nothing runs it. An agent that writes `deploy.sh` and marks it executable must paste its text into `cli` to run it, and a second caller who is given the file cannot run it by name.

The danger of running it is authority. A script that ran with more than its caller holds would be a way to read what a grant withholds. So the design has one rule: the kernel reads the file as the caller and runs its text as the caller, and nothing of the file selects any other authority.

## Decisions

### Who runs the file

1. **The kernel runs a stored file where the storage that holds it does not declare `exec`.** The selection for a call of `exec` is made in this order, after the argument gate and the resolution of the path. A path the kernel's catalogue serves goes to the catalogue, by part 5. A mount that masks `exec` answers `vfs.unsupported`, 126. A storage that declares `exec` is handed the call, as today. A mount whose storage serves `read` has the file run by the kernel, as this part says. Any other mount answers `vfs.unsupported`, 126. Reason: the `exec` spec's decision 3, "whoever serves the path runs it".
2. **The kernel that was called runs the script, in its own namespace.** The paths a script names are paths of the file system the caller called. Reason: `cwd` is a path of the caller's namespace (`src/vfs/storage/protocol.py:567-585`), and a relative word in the script resolves from it.
3. **`capabilities()` holds `exec` while a mount serves `read` and does not mask `exec`.** Reason: the set says what the kernel can answer, and it can now run a stored file. `verb_tools` reads the set (`src/vfs/mcp/schemas.py:236`), so a served vfs lists `exec` from this landing; whether it stays listed and what `serve` checks at its start are part 10's.
4. **The system actor runs no script.** A call as the system answers `vfs.invalid`, status 2, in the words a line's refusal has today, before the file is read. A call from inside a policy's consultation that names another authority is refused as every routed verb's is (`src/vfs/base.py:2681`). Reason: a script's verbs are judged as its caller, and the system is judged by nothing; the rule is the line's, unchanged.
5. **A stored file has no schema.** `arguments={...}` answers `vfs.invalid`, status 2, and runs nothing. The words are handed to the script as they are, `--help` and `--json` included. Reason: the `exec` spec's decision 7.

### What is proven, and in what order

6. **The call is one `ExecStep`, and the policies are asked before the file is read.** The step holds the path, the words, the input, the directory and the environment, as today. Reason: a policy judges a call on what the caller asked, as for every verb.
7. **The call takes one hop for as long as the script runs, and gives it back at its return.** A call with no hop left answers `vfs.budget_exhausted`, status 137, and reads nothing. Inside a script a listing or a search has one hop fewer than its caller had, so on a file system built with `hop_budget=1` a script's `ls` answers `vfs.budget_exhausted`, and its `cat` answers. Reason: the `exec` spec's decision 4; a script that runs itself must end, and the budget bounds depth and never the number of scripts run one after another.
8. **The file is read by one call of the public verb `read`, as the caller.** It asks the columns `content`, `executable`, `source` and `size_bytes` and the range from 0 of one byte more than the budget `source_bytes`. The read is a step the policies judge and a row of the call log whose parent is the row of `exec`. Reason: the proof of `read` is then the read itself, with no second reading of rights; and a policy that denies a caller the file's text denies its running.
9. **A read that fails is the call's failure, with the read's own kind.** The error of `read` is carried as the error of `exec`, and the status is read from its kind by the table `exec` has.

    | What `read` answers | Status of `exec` |
    |---|---|
    | `vfs.not_found`: no such path, or the caller holds less than `list` | 127 |
    | `vfs.permission_denied`: the caller holds `list` and not `read` | 126 |
    | `vfs.unauthenticated`: a caller with no name who holds less than `read` | 126 |
    | `vfs.wrong_kind`: a directory | 126 |
    | any other kind | as the table of `exec` reads it |

10. **A file without the bit answers `vfs.permission_denied`, status 126, and runs nothing.** The message is "Permission denied: the file does not carry the executable bit". It is answered only to a caller the read admitted. Reason: ruling 52; bash's words and status for the same file; and a caller who may read the file may see its bit by `stat`.
11. **A script longer than `source_bytes` answers `vfs.budget_exhausted`, status 137, and runs nothing.** It is known from `size_bytes`, and no more than one byte past the budget was fetched. An empty file with the bit runs and answers 0. Reason: the machine refuses a longer text, and the kernel answers before it starts one.

### What kind of file it is

12. **A file is run by its kind, read from its first bytes.**

    | The body | What happens |
    |---|---|
    | text with no `#!` line | the shell runs it |
    | text whose `#!` line names the shell, by decision 13 | the shell runs it |
    | text whose `#!` line names anything else | `vfs.wrong_kind`, 126: "`<interpreter>`: bad interpreter: No such file or directory" |
    | bytes that are UTF-8 text and hold no NUL byte | read as text, by the three rows above |
    | any other bytes, a WebAssembly module included | `vfs.wrong_kind`, 126: "cannot execute binary file: Exec format error" |

    A body whose source is `bytes` is fetched by a second `read`, of the column `data` with the same range, since one read cannot name both columns with a range. Reason: the `exec` spec's decision 4; a script uploaded with `data=` is still a script; and a module answers 126 until spec 6 runs it.
13. **The shell is named by a `#!` line of exactly this shape.** After `#!` come optional blanks, then a path whose last name is `bash` or `sh`, or a path whose last name is `env` followed by blanks and the one word `bash` or `sh`. Blanks may follow, and nothing else. So `#!/bin/bash`, `#!/bin/sh`, `#!/usr/bin/env bash`, `#! /usr/local/bin/bash` and `#!/usr/bin/env sh` name the shell. `#!/bin/bash -e` does not, and answers 126 with the words "bad interpreter: an argument on the `#!` line is not taken; write `set -e` on the next line". A line that ends in a carriage return does not, as on Linux. Reason: an option dropped in silence changes what a script does after a failure, and a refusal that names the fix does not. It is choice 1.
14. **`sh` is the same shell.** A script written for `/bin/sh` is run by the one machine, which is bash. Reason: there is one shell, and a second mode is not built.

### How the script starts

15. **A script starts a new machine on the file's text.** `run_line` gains the keywords `name` and `args`, and the kernel passes the file's full path and the call's words. So `$0` is the path, `$1` onward are the words, and an error of the script reads "`/work/s.sh`: line 3: ..." as bash's does. Reason: the executable-bit spec's kept decision 5, "as a new bash process does, and not in a subshell".
16. **The script is parsed whole before any of it runs.** A script that does not parse answers `vfs.invalid.syntax`, status 2, and changes nothing, where bash would have run the lines above the error. Reason: the machine's rule for every text, which makes a broken script safe to send twice.
17. **It starts in `cwd`, with the input given.** `cwd` is taken as `cli` takes it and is not checked to exist. `stdin=None` and `stdin=b""` both start the script with no input, so its first read finds the end. Reason: a machine has one input, and a script cannot tell an input that is not connected from one that is empty, as a process started with `/dev/null` cannot.
18. **`env` is the whole environment of the new shell.** A mapping is exactly the variables the script starts with, each exported, with `PWD` added. `env=None` starts the script with the environment a line starts with (`src/vfs/shell/host.py:151-156`). Reason: a script run from Python with no environment named then runs as the same text does through `cli`. It is choice 3.
19. **Nothing else of a caller's shell reaches the script.** A script is handed no variable that was not exported, no function, no option and no alias. An exported function is not passed, since a line's environment holds none. No descriptor beyond the three exists in a line, so none is passed. Reason: run, each is so on `dev`; the executable-bit spec's kept text named exported functions and open descriptors, and neither exists to hand over.
20. **The script runs under the file system's budgets, as a `cli` call that names no `limits` does.** It takes a turn of `lines` before its machine is made, and the wait spends its deadline. Called from inside a running line, it takes no second turn, it runs under that line's ceilings where the line lowered them, and it ends at that line's deadline if that is sooner. `run_line` binds its ceilings and its deadline in a context variable beside the one that holds its turns, and the kernel reads it. A script starts with its caller's ceilings and not with what its caller has left of them; the deadline and the hop budget bound the whole. Reason: a line that was lowered must not raise its budgets by naming a file.

### What the script may do, and what comes back

21. **Every effect of the script is a public verb called as the caller.** Each is gated, judged by the policies and logged, and its row's parent is the row of `exec`. Each step's `via` is a `Line` holding the script's text and its directory. The machine is no call of `cli` and leaves no row of its own. Reason: the `exec` spec's decision 5.
22. **Nothing a caller stores selects another authority.** The kernel reads no owner, no mode beyond the bit and no mark of the file to decide whom the script runs as. Reason: ruling 52, "a script runs as the caller".
23. **The answer is the shell's answer, made this call's own.** It holds what the script wrote to the two streams, its exit status, its `statuses` and `fuel_used`, and as warnings each thing vfs refused inside it; its `ops` is `("exec",)`. A script that ran and exited 3 is a successful call with status 3. The order of writes between the two streams is not kept, as for any `Run`.
24. **A script the shell did not run to its end is a failed call, and its status is read by the table `exec` has.** A text that does not parse is 2, a deadline 124, a cancel 130 and a spent budget 137. A budget spent before the start, which a line answers with status 2, is 137 here. Reason: one published table says how `exec` reads a kind, and a caller reads one table.
25. **A refusal made before a machine is started writes nothing to the streams.** The error holds the kind, the path and the words. A script that does not parse was handed to a machine, and its standard error holds that shell's message. A line that made the call prints bash's line from them, which is part 9's.
26. **The text read once is the text run.** A change to the file after the read does not reach the running script. A call sent twice runs twice.
27. **A call through a session is the same call with the session's authority.** What the session's guard, its turn and its shell do for the verbs a script calls is decided with the session spec, as part 7's decision 6 says for a tool.
28. **No path is tested for itself.** A deleted script is run from its trash path where `read` answers it, with the bit its row keeps. Reason: the plan's rule that no verb tests a path beneath `/.vfs` for itself.

## Cost

The multiplier is the verb call, about 150,000 a day and about 20 a second at peak. The share that are `exec` of a script is not known.

- **Before the script starts**: one policy step and one log row for `exec`, and one `read`, which is one more step, one more row and three statements for a named caller. A body stored as bytes adds a second `read`. The bit and the kind cost no statement: they are columns and bytes of that read.
- **The body fetched** is at most one byte more than `source_bytes`, 1,048,577 bytes by default, whatever the file's size.
- **One machine** is made on the shell's pool, as for a line, and holds no worker while a verb is awaited.
- **Each verb the script calls** costs what it costs in a line: its statements, one step and one row.
- **Machines alive at once.** The `lines` budget counts the lines and scripts started at the top. A script run from inside a line takes no turn, so the machines alive are at most the turns times the hop budget, and each holds at most `memory_bytes`. Nothing in this part alone lets a script run a script; part 9 does, and its cost section carries the figure.
- **No lock and no transaction is open while a script runs.** The read has returned before the machine is made, and each verb of the script opens and closes its own.
- **Nothing is added to a write, an index pass or a rebuild.**

## Left as it is

- **`SupportsExec` and a storage that declares it.** Such a storage is handed the call and judges the caller itself, as today.
- **The bit**: how it is stored, set and shown.
- **`cli`**: its signature, its budgets and its statuses. A line that is refused before its start still answers 2.
- **The machine.** No instruction, builtin or budget of the shell changes. It is started with a name and words it already takes.
- **A `Run`'s streams are text.** A script that writes bytes that are no text has them replaced in the answer, as a line's are.
- **`VERB_RUNGS`**: the row for `exec` stays `read` (`src/vfs/ops.py:375`), which is a stored file's rung.
- **A storage that wraps a kernel.** None is shipped. One that declares `exec` is handed the call by decision 1 and would run a script beneath it in the wrapped kernel's namespace, with a `cwd` that names the outer one. What such a storage declares is written when one is.

## Tests

In `tests/base/test_exec_scripts.py`, on a file system in memory, unless a line says otherwise. Each is written and seen failing before the code.

- `test_a_script_with_the_bit_runs_as_its_caller`: the outcome's script; the streams, the status and `ops`.
- `test_a_script_reads_its_name_its_words_its_directory_and_its_input`: `$0`, `$#`, each word with a blank inside it kept whole, `pwd`, and a line read from `stdin`; with `stdin=None` and with `b""` the read finds the end.
- `test_a_script_lends_its_caller_nothing`: a script owned by one caller, which reads a file that caller alone may read, is run by a second caller who holds `read` at the script: the script's `cat` prints "Permission denied", and the refusal is a warning of the answer.
- `test_each_verb_of_a_script_is_judged_and_logged_beneath_exec`: a recording policy is shown the `ExecStep`, the `read` of the file, and each verb of the script with `via` a `Line` of the script's text; the log holds a row for each, whose parent is the row of `exec`.
- `test_a_policy_that_denies_the_step_reads_nothing`: a policy that denies the `ExecStep`; a spy on the root storage counts zero calls.
- `test_the_refusals_of_a_stored_file`, one case for each row: a missing path, 127; a path below `list`, 127 with the answer a missing path gives; at `list`, 126; a caller with no name below `read`, `vfs.unauthenticated`; a directory; a file without the bit; a module with the WebAssembly magic bytes; bytes that are no text; `#!/usr/bin/python3`; `#!/bin/bash -e`; `#!/bin/bash` followed by a carriage return. Each asserts the kind, the status, the words, empty streams, and that no machine was made.
- `test_the_shapes_of_a_first_line_that_name_the_shell`: each shape of decision 13 runs.
- `test_a_script_stored_as_bytes_runs`: a body written with `data=` runs, and the storage is asked two reads.
- `test_a_script_past_the_source_budget_is_137_and_is_not_fetched_whole`: a file of twice `source_bytes`; the read asked a range of the budget and one byte, and no machine was made.
- `test_a_script_that_does_not_parse_runs_nothing`: a write on the first line and a syntax error on the last; status 2, `vfs.invalid.syntax`, and the file the first line names does not exist.
- `test_an_empty_script_exits_zero`.
- `test_the_environment_of_a_script`: with `env=None` the script prints the line's default `HOME` and `PATH`; with a mapping it prints those variables and `PWD` and no other.
- `test_the_system_runs_no_script` and `test_arguments_for_a_stored_file_are_invalid`: each `vfs.invalid`, 2, with zero calls on the storage.
- `test_exec_of_a_script_takes_a_hop_and_gives_it_back`: with `hop_budget=0` the call is 137 and reads nothing; with `hop_budget=1` the script's `cat` answers and its `ls` is refused; and three scripts run one after another on that file system each answer.
- `test_a_script_run_counts_the_statements_of_one_read`: for a named caller, the statements issued before the script's first verb are the three of a `read`.
- `test_a_script_takes_a_turn_and_runs_under_the_budgets_of_the_file_system`: on a file system built with `verb_calls` of 3, a script that calls four verbs ends 137; with `lines` of 1 held by a waiting line, a script waits and ends 124 at its deadline.
- `test_a_mount_that_masks_exec_runs_no_script`, `test_a_storage_that_declares_exec_is_still_handed_the_call` and `test_capabilities_hold_exec_where_a_mount_serves_read`.
- `test_a_deleted_script_runs_from_its_trash_path`.
- `test_a_change_to_the_file_does_not_reach_the_running_script`: the script overwrites its own file and then prints; the text read first is what runs.
- `test_every_face_runs_a_script`: the four faces, each a `Run`.
- A script run from inside a line takes no second turn and runs under the line's lowered ceilings and its deadline. These two cases wait on part 9, which is what lets a line run a file, and are marked so.
- In `tests/shell/`: `run_line` with `name` and `args` starts the machine under them, and without them is unchanged.
- The existing `tests/base/test_exec.py::test_exec_where_nothing_serves_the_path_is_unsupported_with_status_126` is kept for a mount whose storage serves neither `exec` nor `read`.

## Scope

In: `src/vfs/base.py` (the selection for `exec`, the hop taken and given back, `capabilities()`, and the docstrings of `exec` and of the hop budget); `src/vfs/shell/host.py` (`name` and `args` on `run_line`, the context variable of a running line's ceilings, and the function that runs a script's text under the file system's budgets); a new `src/vfs/shell/scripts.py` (the reading of a first line, the kind of a body, and the refusals of decisions 10 to 13); the documentation pages named below; and the tests named.

Out:

- A line that runs a file by its name or its path, `bash s.sh`, and what a line prints for a refusal: part 9.
- A stored WebAssembly program and `python3 s.py`: spec 6.
- Whether `exec` stays listed at `/mcp/verbs` and the startup check of `serve`: part 10.
- An argument on the `#!` line, an exported function, and a descriptor beyond the three.
- A second mode of the shell for `sh`.
- A request key for `exec`: ruling 56.

## What the docs must say

- The docstring of `exec` (`src/vfs/base.py:2451-2482`): the sentence "Nothing else runs anything in this release" becomes what the kernel runs: a stored file with the bit, as the caller, in a new shell; the order of the proof; and the rows of decision 9 and 12 beside the table of statuses.
- The docstring of the hop budget (`src/vfs/base.py:315`, `:3718-3731`): `exec` of a stored file takes a hop for as long as the script runs.
- `documentation/reference/shell.md`: a section on running a stored script through `exec`: what it needs, how it starts, that it is parsed whole, what the first line may say, and that `sh` is the same shell.
- `documentation/reference/glossary.md:112`: "Set, the file may be run by naming it" gains what running needs: `read` at the path, and the bit.
- `documentation/reference/access-levels.md:47`: the bit "is not a right" stays, and gains one sentence: running a file needs `read` and the bit, and the script acts as its caller.
- `documentation/how-to/expose-over-mcp.md:75`: `exec` is among the verbs listed, until part 10 says otherwise.

## Earlier decisions this reverses

- **The executable-bit spec's kept decision 5**, where a new shell "starts from the line's exported variables and exported functions, its working directory and its open descriptors". The variables and the directory stand, as `env` and `cwd`. Exported functions and descriptors beyond the three are not passed, since a line has neither (decision 19).
- **The `exec` spec's decision 4**, where "the WebAssembly magic number starts the stored-program host where it is installed". Until spec 6 a module answers 126 (decision 12).
- **The `exec` spec's decision 4**, where a first line of `#!/bin/bash`, `#!/bin/sh` or `#!/usr/bin/env bash` starts the shell. The shapes are widened to any directory and to `env sh`, and an argument is refused in words (decision 13).
- **The docstring of `cli`**, where a budget spent before the start is status 2. It stands for `cli`; through `exec` the same refusal is 137 (decision 24).

## Not checked

- Nothing of the design was prototyped. The probe started a machine under a name by patching the one call that builds it, which shows what the machine does with a name and words and nothing about the route.
- What a machine costs to start, in time or in memory, was not measured.
- The second `read` of a body of bytes was run for one small body. That a range bounds what a storage fetches for a large one was shown by the probe of part 6 and not run again.
- Whether `size_bytes` of a text body is its length in UTF-8 bytes for every body was read from one body of 165 bytes.
- The Postgres leg was not run. The arm is the kernel's and issues no statement of its own.
- How the context variable of a running line's ceilings behaves across the shell's pool was not run.
- The share of verb calls that are `exec` of a script is not known.
- No spec review was run on this part.

## Choices to confirm

1. **An argument on the `#!` line.** The side taken: `#!/bin/bash -e` is refused, 126, in words that name the fix (decision 13). The other side honours a cluster of the options `set` takes by starting the shell with them, which runs more scripts as written and adds a list of options to keep true to bash.
2. **A script stored as bytes.** The side taken: bytes that are UTF-8 text with no NUL byte run, at the cost of a second read (decision 12). The other side calls every body of bytes a binary file, which is one read and refuses a script uploaded with `data=`.
3. **What `env=None` starts a script with.** The side taken: the environment a line starts with (decision 18). The other side is an empty environment, which is what the docstring's "`None` hands none" says for a storage.
4. **The kind of the refusal for a file without the bit.** The side taken: `vfs.permission_denied`, told apart by its words (decision 10). The other side adds a child kind, which a program can test and which is one more name of the vocabulary.
5. **Whether the system actor may run a script.** The side taken: it may not, as it may run no line (decision 4).
6. **What a script run from inside a line may spend.** The side taken: its caller's ceilings anew, bounded by the caller's deadline and the hop budget (decision 20). The other side draws on what the caller has left, which needs the machine to report and take a remaining count for each budget.

## One line

`exec` of a stored file reads it once as the caller, asks for the bit, and runs its text in a new shell as the caller, under the file system's budgets and one hop; anything the shell cannot run answers 126 in bash's words.
