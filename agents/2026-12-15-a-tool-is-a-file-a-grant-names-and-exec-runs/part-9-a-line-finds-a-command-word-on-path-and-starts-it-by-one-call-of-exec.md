# A line finds a command word on `PATH` and starts it by one call of `exec`

A draft, written on 2026-12-15 against `dev` at `c279eb26`. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decisions 5, 12, 14, 15, 17, 21, 26 and 30 are restated, with Scope, a test and two lines of "Not checked", with the facts on the call log and the session at the end of "What the code does today", and a place of the `lines` budget is no longer called a turn. The probes of parts 8, 9 and 10 were run again on the merged tree and printed what they printed before, so the statement counts this part quotes stand: four statements and a `BEGIN` for one `stat` of the candidates, and the rest. The restated decisions have not been reviewed; no choice is added. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-9-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 9 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decision 8 and rulings 1, 3, 7 and 13 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which are rulings 47, 49, 53 and 59 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), and from decisions 7 to 11 of [the views spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md). [A probe](probes/part_9_what_a_line_answers_for_a_name_and_what_one_stat_of_many_candidates_costs.py) was run on `dev` for the facts below, and [its output](probes/part_9_output.md) is beside it.

## The outcome wanted

In a line, a caller runs a tool or a stored script by typing its name.

```console
$ publish --target staging
published to staging
$ ./deploy.sh staging && echo done
done
$ PATH=/work/bin:$PATH; type deploy
deploy is /work/bin/deploy
$ bash notes.sh
```

- A registered tool is found by its bare name, since `/bin` is the default `PATH`.
- A word that holds a slash is run at that path, and a bare word is searched for in each directory of `PATH`.
- What is found is started by one call of `exec`, as the line's caller, so every rule of parts 5 and 8 holds for it.
- `type`, `command -v`, `which` and `hash` report the same file a command would run.
- `bash s.sh` and `sh s.sh` run a file the caller may read, with no bit asked for.
- A file the caller cannot list answers exactly as a file that is not there.

## Builds on

- **The shell of 0.1.0**, on `dev`: the machine, its requests to its host, and the host that answers each with a public verb.
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: `exec` of a stored file, and the way a script's shell is started. This part is built after it.
- **[Part 6](part-6-the-words-of-a-call-are-bound-to-the-tools-schema-by-one-table.md)**, drafted and not built: the binding of a tool's words, and the seam by which a line learns whether a call's words take connected input. A tool typed with options waits on it; a script does not.
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)** and **[part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: a tool's path, what `stat` answers for it, and its call. Part 4's decision 12 is relied on: "`executable` is true where the caller holds `contribute`". So is part 6's decision 11, "Connected input is bound to one property, or the call is refused", with the seam its "Left as it is" fixes: a line asks the catalogue whether a call's words take the input.

## Terms

- **A command word**: the first word of a simple command, after its assignments.
- **A builtin**: a command word the shell runs with no file: a builtin of bash, a program of the shell's library, or a program the host resolves. `is_shell_builtin` says which (`crates/vfs-shell/src/machine/builtins/mod.rs:102-104`).
- **A candidate**: one full path at which a command word might be a file.
- **Runnable**: a candidate that is a file, carries the executable bit, and may be read by the caller.
- **Directly connected**: a command whose input is a pipeline's earlier stage or its own redirect, which the machine marks `piped` (`crates/vfs-shell/src/machine/exec/command.rs:510`).
- **A request**: one question the machine asks its host, such as `Stat` or `Start` (`crates/vfs-shell/src/machine/mod.rs:324`).

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe, in the directory `/work`, which held `s.sh` with the bit.

- **`PATH` is set and never searched.** A line starts with `PATH=/usr/bin:/bin` (`src/vfs/shell/host.py:151-156`). Run: `s.sh`, and `s.sh` with `/work` put first on `PATH`, each answered 127, "command not found".
- **A word with a slash is refused before the host is asked.** `run_program` answers 127, "No such file or directory", for any name that holds a slash (`crates/vfs-shell/src/machine/exec/command.rs:664-672`). Run: `./s.sh` and `/work/s.sh one` each answered so.
- **Any other word that is no builtin is put to the host by `Start`**, with its name, its words, the directory and `piped` (`command.rs:680-685`). The host runs its own program, hands the word to the library, refuses it from one of two tables, or answers not found (`src/vfs/shell/host_components.py:215-238`). `Start` carries no environment.
- **Three programs of the library start a command by a second dispatch.** `xargs`, `env` and `timeout` go through `children::run`, which answers a word with a slash from one `Stat` and sends a bare word by `Start` (`crates/vfs-shell/src/machine/children.rs:38-92`). Run by the review: `env ./s.sh`, `timeout 5 ./s.sh` and `xargs ./s.sh` answered 126, "Permission denied", for a file with the bit.
- **An ordinary directory may be made and filled by any caller who holds `add` above it.** Run by the review on a fresh file system: a caller with no name made `/bin` and wrote `/bin/git` with the bit, and another caller's `stat` answered it as a file that is executable and may be read.
- **One `stat` of many paths is refused whole for three kinds.** Run by the review: for a caller with no name, one candidate beneath a level below `list` answered `vfs.unauthenticated` and no row, a visible file among the candidates included; a policy that denies the `stat` refused the whole call with no path named; and a candidate that holds a control character, or a name longer than 255 bytes, refused the whole call as `vfs.invalid`.
- **The call log wraps a method by its name** over `LOGGED_METHODS` and writes that name as the verb (`src/vfs/call_log.py:116`, `:712-720`, `:1396-1404`).
- **Two tables hold names the host knows and never runs.** `curl` answers 126 with a reason; `python3`, `git` and others answer 127 with a hint (`src/vfs/shell/unavailable.py:63`, `:103-110`).
- **A program the host runs writes bytes in the order it made them**, a stream and its bytes (`src/vfs/shell/invocation.py:272-276`), and is fed its input only if it asks at its start.
- **`type`, `command` and `which` know no file.** Run: `type s.sh` answered "not found", status 1; `command -v s.sh` printed nothing, status 1; `type -P grep` printed nothing; `which grep s.sh` printed nothing, status 1 (`crates/vfs-shell/src/machine/builtins/control.rs:378`, `:484`; `crates/vfs-shell/src/programs/pure.rs:548`).
- **`hash` reads its options and does nothing** (`crates/vfs-shell/src/machine/builtins/mod.rs:281-287`). Run: `hash`, `hash s.sh`, `hash -t grep` and `hash -r` each printed nothing, status 0.
- **`bash` and `sh` are not found.** Run: `bash s.sh`, `sh s.sh` and `bash -c 'echo hi'` each answered 127.
- **The environment of a command holds the exported variables and its own assignments.** Run: after `export A=1; B=2`, the command `A=3 C=4 env` held `A` and `C` and not `B`.
- **A line reads its call's input at `/dev/stdin`.** Run: `cat < /dev/stdin` printed the input given to `cli`.
- **One `stat` answers many paths, and its statements do not grow with them.** Run, as a named caller on SQLite: one `stat` of 3, of 51 and of 501 candidates, one of them found, each issued four statements and a `BEGIN`. A candidate whose directory is absent or hidden answered `vfs.not_found` at that directory, and a found row held `kind`, `executable` and `can_read`. A set of seven candidates that found three rows of two kinds issued ten.

The facts below are of `29591618`, read in the merged tree.

- **A private coroutine can be logged under a verb's name.** `logged_as(name)` wraps a private kernel coroutine so each call of it is logged as the public method `name`, with that method's path shape; the coroutine takes that method's arguments by the same names (`src/vfs/call_log.py:727-738`, `:1414-1422`). `_session_cli` is logged as `cli` this way (`src/vfs/base.py:3035-3036`), so `fs.cli` and `session.cli` are two entries that each leave one row whose verb is `cli`.
- **A session's line has a router of its own.** `SessionGuard` implements the `Router` protocol and is the router of a line run through a session (`src/vfs/session_guard.py:11-13`, `:65`, `:214`; `src/vfs/base.py:3067-3069`).
- **`Run.saved` is built.** It is typed `tuple[SavedStream, ...]`, and "Only the kernel sets it" (`src/vfs/results/execution.py:67-82`, `:121-123`). `reply_cut` reads each entry's `stream` (`:305`), and `with_cut` replaces the field (`:326`). The verb `exec` empties it and then calls `_with_saved_output` (`src/vfs/base.py:3194-3197`), which returns a call made inside a line as it is (`:3085`).
- **A session keeps its shell's exported variables, `PATH` included.** A line through a session starts from the directory and exported variables the session stored, and the first starts from `ENVIRONMENT` (`src/vfs/shell/host.py:167`, `:317-358`). A line through a session also holds `TMPDIR`, the session's folder (`:586-591`).
- **A finished step carries an `end` object.** It holds the directory, the bytes counted and the exported variables (`crates/vfs-shell-wasm/src/wire.rs:335-351`, `:774-808`; `crates/vfs-shell/src/machine/mod.rs:562-584`). No request was added; `Start` and `Feed` are as at `c279eb26`.

## The problem

A stored script and a registered tool can each be run by `exec` from Python once parts 5 and 8 land, and neither can be typed. An agent in a line works by typing: it writes `deploy.sh`, marks it executable and types `./deploy.sh`, and the shell answers that there is no such file. A tool a host registered is listed at `/bin/publish` and cannot be called by `publish`.

The search must not become a second way to learn what a caller may not see. A bare word is tried in several directories, and a caller may be denied some of them.

## Decisions

### Which words are looked up

1. **A keyword, a function and a builtin are resolved as today, and only a word that is none of them is looked up.** A file never takes the place of a builtin: `grep` is the shell's own whatever `PATH` holds. The order for a bare word is: a keyword, a function, a builtin of bash, a program of the library, then `Start`, by which the host runs its own program or refuses a name by decision 2, and only for a name the host answers "not found" the lookup. Reason: rulings 47, 53 and 70.
2. **A name the host refuses outright is refused before the lookup, and a name it only hints at is looked up first.** `curl` and `wget` answer their line, status 126, at `Start`, as today, whatever `PATH` holds; part 4 refuses to register a tool under either. The names of the hint table, `git` and `python3` among them, are answered "not found" by `Start` and looked up as any word is, and the table's line is printed when nothing was found. Reason: a hint is for a miss, and part 4 lets a host register a tool named `git`; the hint table holds some seventy common words, `open`, `id`, `host` and `sync` among them, and a rule that put it first would keep every one of them from a host. What keeps a planted file from running under such a word is decision 5. It is choice 3.
3. **A word that holds a slash names one candidate.** A relative word is joined to the line's directory, and `..` is resolved as a path resolves it. No directory of `PATH` is tried.
4. **A bare word is tried in each directory of `PATH`, left to right.** The machine forms the candidates, since it holds `PATH`, the command's own assignments and the directory. An empty component, and a `PATH` that is empty or unset, mean the line's directory. A relative component is joined to the line's directory. Equal candidates are tried once, at their first place. `PATH=/x name` searches `/x` for that command alone. The candidates' bytes count against the line's `memory_bytes` as each is formed, twice over for the two copies the machine holds of each, and are given back once the lookup is answered, so a line whose candidates pass that budget ends with status 137 and no `Lookup` is sent; the module's memory is never the first bound a long `PATH` meets.
5. **The default `PATH` is `/bin`.** Reason: it is the one directory only a host can fill. `/bin` is a view of the root that the router answers from the catalogue, and no caller writes there, by part 2's decisions 3 and 8 and the ruling of 2026-12-15 on the root's layout; before that ruling this decision named `/.vfs/bin`, and `/bin` was an ordinary directory, as it is on `dev`. `/usr/bin` is still an ordinary directory that the first caller holding `add` at `/` may create and fill; on a default `PATH` a file written there under a common name would run as whoever typed the name, which lends the caller's rights to the file's writer. A caller, or a host through `env`, adds a directory it trusts. A `#!/usr/bin/env bash` line is read by part 8's decision 13 and needs no such directory. `command -p` searches this value: the host hands the default to the machine in its configuration, beside the environment, and `command -p` reads that value and not the variable, which a line may change. Through a session an exported `PATH` is kept from line to line, as every exported variable is at `29591618` (`src/vfs/shell/host.py:317-358`), so a directory a caller adds stays on `PATH` for the session's later lines. A session whose shell was stored before this part lands keeps `PATH=/usr/bin:/bin`; nothing is migrated, since that value still finds `/bin` and `/usr/bin` holds nothing. A session's first line starts from `ENVIRONMENT` (`:167`), so it takes the new default. It is choice 1.

### The lookup

6. **The machine asks one new request, `Lookup`, and the host answers it with one `stat`.** The request holds the candidates in order. The host calls the public verb `stat` once, as the line's caller, for all of them, with the columns `path`, `kind`, `executable` and `can_read`. The reply is `Found`, a list of the index of each candidate the caller can see with its kind, its bit and whether it may be read; or `Refused`, a status and a line; or `Error`. No directory is listed. Reason: one judged call whatever the length of `PATH`, and a directory of 10,000 files costs what a directory of one costs.
7. **The first runnable candidate is the one found.** For a bare word a directory is passed over, as bash passes it. Where no candidate is runnable, the first file the caller can see is remembered, and the command answers 126. Where no candidate is seen at all, the command answers 127.
8. **A candidate the caller cannot list is a candidate that is not there.** It is absent from the reply. This holds for a caller with no name: a candidate beneath a level below `list` is not there, whether or not a file is. The line's two streams, its status and its warnings are the same, byte for byte, as on a file system that never held it. Reason: the plan's rule that a hidden name leaves no trace.
9. **A lookup that could not finish is not a miss.** A candidate the path check refuses is left out by the host before the `stat` is asked, since `vfs.invalid` names no path; a word that leaves no candidate is a miss, 127. For a caller with no name the host asks one `stat` for each candidate, in order, and stops at the first that is runnable; a `vfs.unauthenticated` answer for a candidate counts it as not there. One `stat` of all of them cannot be used for such a caller: run, one closed directory refuses the whole call. Where a `stat` is refused whole with no candidate named, as by a policy, or where a storage could not answer, the reply is `Refused`: the command answers 126, the fact is kept as a warning of the line, and nothing runs. No later directory is used in place of one that could not be read. Reason: the answer is then not known for the earlier directories either, and a storage that is down must not hand the name to a later one.
10. **Nothing found is remembered.** Each use of a word looks it up again. Reason: a right at a path can be revoked between two commands of one line; a remembered path would have to be checked as the caller on every use, which is the same one `stat`. It is choice 2.
11. **A tool is found as a file is.** Part 4 answers `stat` of a tool's path by the caller's rung, with `executable` true where the caller holds `contribute`. So a tool the caller may call is runnable, one it may only read answers 126, and one it cannot list is not there.

### Starting what was found

12. **The machine asks one new request, `Execute`, and the host answers it with one call of `exec`.** The call is made through the line's router, by `exec_streams` (decision 17). The request holds the path found, the words, the directory, `piped`, the environment, `interpreter`, which is true for `bash FILE` and `sh FILE` alone, and a bound in milliseconds that `timeout` sets. It is answered `Started { input }`, after which the machine feeds it by `Feed` under the key of the `Execute` and takes `Output` as for a program the host runs, or `Refused { status, message }`. The call is made as the line's caller. It is gated, it is one step whose `via` is the line, and it leaves one row whose parent is the line's row. Reason: the `exec` spec's decision 8.
13. **What the lookup found is a place and never a right.** The call of `exec` proves the caller's rights again, by part 5 for a tool and by part 8 for a file. A file changed, or a right taken away, between the lookup and the call is answered by the call.
14. **The environment handed over is the command's.** It holds each exported variable and the command's own assignments, as `env` printed in its place would show. Through a session it includes `TMPDIR`, the session's folder, which the host sets for the line at `29591618` (`src/vfs/shell/host.py:586-591`). Reason: a new process on Linux is handed that and nothing else; run, the machine already keeps the two apart.
15. **Input is handed over only where it is directly connected.** For a tool, the host first asks the catalogue whether the words take input, by part 6. The question is one coroutine of the `Router` protocol, `exec_takes_input(path, args, *, authority)`, which answers true for a stored file and for a thing a storage runs, and for a path beneath `/bin` what part 6 gives after the caller's rung is proven; it is the name part 6's seam has. At `29591618` the `Router` protocol has two implementations, the kernel and `SessionGuard`, with its protocol `GuardedVerbs` (`src/vfs/session_guard.py:65`, `:214`), and both gain `exec_takes_input` and `exec_streams`; the guard hands each to the kernel with itself as the router. The host answers `Started` with `input` true where it is true and the command is `piped`. For a stored file, and for a thing a storage runs, directly connected input is gathered whole and handed over as `stdin`. A command whose input is not directly connected is handed `stdin=None`, and the input stays for the line's next reader. A script that must read the call's own input is typed `./s.sh < /dev/stdin`. The same holds inside a function, a group and a subshell that was given the pipe, since the mark is the command's own: in `cat data | f`, where `f` runs `./s.sh`, the script reads nothing unless it is typed `./s.sh < /dev/stdin` there. Reason: the bytes must be handed over before the thing starts, so a script in a `while read` loop would otherwise take the loop's input whether it reads or not. It is choice 5.
16. **Gathered input is bounded by `DEFAULT_STDIN_BYTES`, 16 MiB** (`src/vfs/shell/host_components.py:41`). Input past it is not handed over: the command answers 137, the fact is kept as `vfs.budget_exhausted`, and nothing runs. A tool's input keeps the bound part 5 gives it.
17. **Output reaches the line as bytes, in the order written.** Every route of `exec` ends in one private function of the kernel, below the call log's wrapper, which answers the writes in order as bytes, the status and the errors; part 8's route keeps the machine's writes in order for it. Two coroutines enter it: the verb `exec`, which makes a `Run` of the answer, and `exec_streams`, on the `Router` protocol (`src/vfs/shell/invocation.py`), which a line's host calls and which returns the answer as it is. Part 12's decision 22 adds to that answer the blocks a server's reply saved, beside the errors, and a line's `Run.saved` holds them. `Run.saved` is built at `29591618` with the type `tuple[SavedStream, ...]` and is set by the kernel alone (`src/vfs/results/execution.py:121-123`); holding a server's blocks there is part 12's amendment of built code in `src/vfs/results/execution.py`, the field's type and docstring, `reply_cut` and `with_cut` (`:288-327`), and not of an unbuilt spec. `_with_saved_output` is applied by the verb `exec` alone, after `saved` is emptied (`src/vfs/base.py:3194-3197`), and never by `exec_streams`. `exec_streams` is logged with the built decorator `@logged_as("exec")` (`src/vfs/call_log.py:727-738` at `29591618`), which gives it the path shape and the sampling of `env` that `exec` has; it does not join `LOGGED_METHODS`. The pattern is built: `_session_cli` is logged as `cli` the same way (`src/vfs/base.py:3035-3036`). A script started by a session's line runs with that line's router, the session's guard, so its verbs are guarded as part 8's decision 27 says. It and `exec_takes_input` are named in one new set of `src/vfs/ops.py`, `LINE_METHODS`, the router's coroutines that a line's host alone calls: neither is an op, neither is in a capability set, and neither is exported, documented as a verb or mirrored on the blocking face. Both entries are the one call: one gate, one step, one row whose verb is `exec`. A storage that declares `exec` answers text, which is written as its UTF-8 bytes. Reason: part 5's decision 20, "inside the kernel the two streams stay bytes, so a line can redirect them exactly".
18. **Output is written when the call returns, and not while the thing runs.** So `./slow.sh | head -1` waits for the script to end. Reason: `exec` answers once.
19. **`$?` is the thing's exit status, and a refusal prints one line in bash's words.**

    | What the call answered | The line prints, after "bash: line N: " and the word | Status |
    |---|---|---|
    | nothing found, a bare word | "command not found"; for a name of the hint table, the table's line | 127 |
    | `curl` or `wget` | the table's line, at `Start` and before any lookup | 126 |
    | nothing found, a word with a slash | "No such file or directory" | 127 |
    | a directory, a word with a slash | "Is a directory" | 126 |
    | a file without the bit, a file or a tool the caller may not run, a policy's denial | "Permission denied" | 126 |
    | another interpreter | "`<interpreter>`: bad interpreter: No such file or directory" | 126 |
    | a binary file | "cannot execute binary file: Exec format error" | 126 |
    | words a tool's grammar refuses | the lines part 6 gives | 2 |
    | any other failed call | the error's words | the status `exec` gives |

    Each refusal is kept as a warning of the line, as a builtin's is today. A script that does not parse prints its own shell's message. The row for another interpreter is vfs's own: run by the review, bash 5.2 prints "cannot execute: required file not found" with 127 for a `#!` line that names an absent file. The line keeps part 8's words and 126, since the file is there and the status is read from `vfs.wrong_kind`.
20. **`$0` of a script is its full path.** bash gives the word as typed. Reason: `exec` takes a path and no name, and a second name for one file is not added. It is choice 6.
21. **A script a line starts runs by part 8's decision 20.** It takes no second place of the `lines` budget, which the code calls `turns` (`lines.turns`) and which is not a session's turn; it runs under the line's ceilings and it ends at the line's deadline. It adds one to the depth of `exec`, by part 8's decision 7, so a script that runs itself ends with status 137 at a depth of `hop_budget`, and the machines alive in one chain are at most that number.
22. **The call is awaited inside the line's deadline and is cancelled with the line.** A change the thing had in flight may have landed, as for any verb a line awaits.

### What `type`, `command`, `which` and `hash` report

23. **Each reports what the lookup of decisions 3 to 9 finds, and runs nothing.**

    | The command | For a keyword, a function or a builtin | For a runnable file | For nothing found | For a lookup refused by decision 9 |
    |---|---|---|---|---|
    | `type name` | as today | "`name` is `<path>`" | "not found", status 1, as today | "type: `name`: `<words>`", status 1 |
    | `type -t name` | as today | `file` | nothing, status 1 | "type: `name`: `<words>`", status 1 |
    | `type -p name` | nothing | the path | nothing, status 1 | "type: `name`: `<words>`", status 1 |
    | `type -P name` | the path of a file, if one is found | the path | nothing, status 1 | "type: `name`: `<words>`", status 1 |
    | `type -a name` | as today, then each runnable file | each runnable file, in the order of `PATH` | "not found", status 1 | what was found before the lookup, then "type: `name`: `<words>`"; status 1 where nothing was found |
    | `command -v name` | as today | the path | nothing, status 1 | "command: `name`: `<words>`", status 1 |
    | `command -V name` | as today | "`name` is `<path>`" | "not found", status 1 | "command: `name`: `<words>`", status 1 |
    | `which name` | nothing, status 1, as today | the path | nothing, status 1 | "which: `name`: `<words>`", status 1 |

    A lookup refused by decision 9 is not a miss, so it is never reported "not found". The line goes to standard error in every form, after "bash: line N: " for a builtin of bash, and `<words>` are the words of the `Refused` reply, "Permission denied" for a policy's denial and the error's own words for a storage that could not answer, as a refused `stat` is said in its own words elsewhere in a line. The status is what a miss gives, since 1 is the only failure status these commands have, and the warning decision 9 keeps is kept.

    The first column is amended for a word of the shell by part 19's decision 16: once that part lists the word in `/bin`, `which` prints its path, and `type` still names it a builtin.

    A word with a slash is reported as itself where it is runnable. A file that is seen and is not runnable is not reported. `type -a` prints a file once where `PATH` names its directory twice; bash prints it twice.
24. **`command name` passes over a function and then resolves as any word does.** It reaches `run_program` today (`control.rs:543`), so it gains the lookup with no change of its own.
25. **`hash` remembers nothing and reports what is found now.** `hash name` looks the name up, prints nothing, and answers 0 where a runnable file is found and 1 with "not found" where none is. A name that is a function or a builtin is passed over: nothing is printed and the status is 0, as in bash. `hash -t name` prints the path, and for a miss prints "hash: `name`: not found", status 1. A lookup refused by decision 9 prints "hash: `name`: `<words>`" in place of "not found" for both forms, status 1, as decision 23 has it. `hash -r` does nothing, status 0. `hash` alone prints "hash: hash table empty" on standard output, as bash does for an empty table, status 0. Reason: decision 10.

### `bash` and `sh`

26. **`bash FILE [WORD...]` and `sh FILE [WORD...]` run a file the caller may read.** `bash` and `sh` become builtins of the machine and not programs of the host, so they hold the command's environment. The machine sends `Execute` with `interpreter` true and the file's path, joined to the line's directory; `bash name` reads `name` there and does not search `PATH`, where bash searches it for a bare name. The host answers that request itself, with no call of `exec` and no function of the kernel: it reads the file as the caller by part 8's read, and its second read for a body stored as bytes, each through the line's router, so through a session the read passes the session's guard and is remembered, and runs its text in a new shell, with the line's router, as part 8 runs a script through `_cli_run` and `_line_run`: the words become the positional parameters, the environment is the command's, and directly connected input is handed over. `$0` is `FILE` as typed. The bit is not asked for, and the `#!` line is not consulted. Reason: ruling 59, "`bash s.sh` needs `read` alone", as on Linux.
27. **It is no call of `exec`.** The steps a policy is shown are the `read` of the file and each verb of the script. Each verb of the script is a step whose `via` is a `Line` holding the script's text and its directory, as part 8's decision 21 gives, and a row whose parent is the line's row. No `ExecStep` is shown and no row of `exec` is left, so a policy that must stop a file from being run this way denies its `read` or reads the `Line`. It is choice 8. It adds one to the depth of `exec`, as a script does, so `bash s.sh` inside `s.sh` ends; the count is a context variable of `src/vfs/deadline.py`, the one module the kernel, the catalogue and a line's host each import. Reason: nothing is executed by its path; the caller ran text it may read, which it could also paste into a line.
28. **What part 8 refuses, `bash` refuses in bash's words.** A missing file is 127, "No such file or directory"; a directory is 126; a binary body is 126, "cannot execute binary file"; a text past `source_bytes` is 137.
29. **Every other form is refused, status 2, in words that name what to type.** `bash -c TEXT` answers "bash: -c: not taken; type the line itself". An option before the file, `bash -s`, and `bash` with no file each answer one line. It is choice 4.

### The wire

30. **The two requests and their replies are one definition in three places.** The native reference host, the Python binding and the WebAssembly wire share each request, each reply tag and the order of requests, as they do for `Start` (`crates/vfs-shell-wasm/src/wire.rs:419`). `Start` is unchanged: a program the host resolves is still started by it, and a bare word is asked of it before any lookup, by decision 1. `Feed` takes the key of a `Start` or of an `Execute`. The new requests leave the `end` object of a finished step as it is at `29591618` (`crates/vfs-shell-wasm/src/wire.rs:335-351`, `:774-808`).
31. **Each request draws one of the line's `verb_calls`.** A lookup is one and a call is one, and a `Feed` draws none, as today. So a bare word that reaches a file draws three, for the `Start` that missed, the lookup and the call, and a word with a slash draws two.

### Commands that start a command

32. **A command started by `xargs`, `env` or `timeout` is resolved as a command word is.** `children::run` and `run_program` call one function for the lookup and the call, so `env A=1 ./s.sh` runs the file with `A` in its environment. `timeout N CMD` hands the host the bound with the `Execute`, and the host ends the call at it with status 124; the machine is not stepped while the host awaits a reply, so it cannot end the call itself. The bound handed is what the tightest `timeout` has left, and the time each call took is spent from every `timeout` above it: the machine reads the host's monotonic clock, the `Value` named `clock`, before and after the call, and a call the host ended spends the whole bound it was handed. A bound with nothing left is reached, so `timeout 1 xargs -n1 ./s.sh` over scripts of 0.6 seconds starts two and exits 124, as GNU's does. A host that keeps no clock is charged nothing but the calls it ends. `find -exec` stays refused, as today. A command the three cannot start is refused in GNU's words, which report `execve`'s error and quote the word: a directory and a file without the bit give "Permission denied", a path through a file gives "Not a directory", and nothing found gives "No such file or directory", each 126 or 127 as the table of decision 19 has it. `xargs` and `timeout` print "failed to run command ‘WORD’: REASON" and `env` prints "‘WORD’: REASON". The table's "Is a directory" is bash's own word for a line and is not used by the three. A refusal the host answers keeps the host's words after the word.

## Cost

The multiplier is the verb call, about 150,000 a day and about 20 a second at peak. The share that are a typed file or tool is not known.

- **A builtin costs nothing more.** `cat`, `grep` and every verb's spelling are resolved inside the machine as today, with no lookup.
- **A command word that is no builtin costs one `stat` and, where something is found, one `exec`.** The `stat` is one step and one row. For a named caller it is four statements and a `BEGIN` where one file is found and the other directories are absent, and up to ten where several rows of two kinds are seen; the count follows what is seen and never the length of `PATH`: 3, 51 and 501 candidates each issued four. A word that is a typing error costs the one `stat`. A caller with no name costs one `stat` a candidate until a runnable one is found, which is one on the default `PATH`.
- **The call of `exec`** costs what part 5 gives for a tool and part 8 for a script.
- **No directory is listed**, so the cost does not grow with the files beside the one found.
- **Nothing is remembered**, so a line holds no table of paths, and a revoke costs nothing to honour.
- **Machines alive at once.** A line holds one chain of machines and never two side by side, since the host answers one request at a time and a machine is not stepped while a call it made is awaited; `./a.sh & ./b.sh &` runs them one after the other. A chain is at most as deep as the depth of `exec` allows. At the default ceilings one line holds at most 16 machines of 64 MiB, 1 GiB, and a file system at most that times its places of `lines`. A script that runs scripts in a loop is bounded in time by its line's deadline.
- **No lock and no transaction is held** by a lookup or across a call.

## Left as it is

- **The order in which a keyword, a function and a builtin are resolved**, and every builtin.
- **`Start`, `Feed` and the programs the host resolves.**
- **The constructs a line refuses.** `exec` as a command that replaces the shell, `source`, `.` and `eval` stay refused.
- **Installing a script.** A caller writes a file, sets its bit with `chmod`, and puts its directory on `PATH`, each by the ordinary verb under its ordinary right. There is no package manager and no write made on a read.
- **`/bin`**: what it lists is part 4's, and part 19's for a word of the shell. As this part was written no builtin had a path there; by the ninth ruling of 2026-12-15 each word of the shell has one, the word typed bare is still the shell's own by decision 1, and part 19's decision 16 amends the rows of decision 23 for `which`, `type -a` and `type -P` of such a word.

## Tests

Each is written and seen failing before the code.

- `crates/vfs-shell/tests/laws.rs::a_command_word_is_looked_up_after_a_function_and_a_builtin`: a function, a builtin and a file of one name; the prefix assignment of `PATH`; an empty component, an empty and an unset `PATH`; a relative component after `cd`; `command -p` after the line changed `PATH`; a slash word; equal candidates asked once. Each asserts the candidates of the `Lookup` request, in order, and that a host program and `curl` send no `Lookup`.
- `crates/vfs-shell/tests/laws.rs::type_command_which_and_hash_report_what_a_command_would_run`: each cell of decision 23's table and each form of decision 25, against the reference host.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs::lookup_and_execute_round_trip`: `Lookup` with `Found`, `Refused` and `Error`; `Execute` with `Started`, a `Feed` under its key, `Output` and `Refused`; the fields `interpreter` and the bound.
- `crates/vfs-shell/tests/laws.rs::xargs_env_and_timeout_resolve_a_command_as_a_line_does`: `env A=1 ./s.sh`, `xargs ./s.sh` and `timeout 5 ./s.sh` each send the `Lookup` and the `Execute` a typed word sends, and `find -exec` is refused.
- `tests/shell/test_lookup.py::test_a_script_is_run_by_its_path_and_by_its_name`: `./s.sh`, `/work/s.sh one` and `s.sh` with its directory on `PATH`; the streams, `$?`, and `$0`.
- `tests/shell/test_lookup.py::test_one_stat_answers_the_lookup_whatever_the_path`: a `PATH` of 50 directories and a directory of 10,000 siblings, and one case with a `PATH` that spans the catalogue and two mounts, counted; a spy on the storage counts one `stat` call, no `ls` and no `read` before the call of `exec`; the statements of the lookup are the same for 3 and for 50 directories. Marked `slow`.
- `tests/shell/test_lookup.py::test_a_hidden_candidate_answers_as_an_absent_one`: two file systems, one holding an executable in a directory the caller cannot list, earlier on `PATH`; the streams, the status, the warnings and the output of `type -a`, `which` and `hash -t` are equal, byte for byte. It runs for a named caller and for a caller with no name; for the second, a runnable file in a later directory still runs, and the lookup is one `stat` a candidate.
- `tests/shell/test_lookup.py::test_the_first_runnable_file_wins_and_an_unusable_one_is_126`: a file without the bit ahead of a runnable one; a file without the bit alone; a directory of the name; a slash word that names a directory.
- `tests/shell/test_lookup.py::test_a_lookup_that_failed_is_126_and_runs_nothing`: a storage that answers `vfs.unavailable` for the first directory, with a runnable file in the second; nothing runs and the fact is a warning. A policy that denies the lookup's `stat` answers the same. A word that holds a tab, and one longer than 255 bytes, answer 127.
- `tests/shell/test_lookup.py::test_a_right_taken_away_after_the_lookup_is_answered_by_the_call`: a policy that revokes the caller's `read` when it is shown the `stat`; the command answers 126 and no machine is made.
- `tests/shell/test_lookup.py::test_exec_from_a_line_is_one_step_and_one_row_beneath_the_line`: the step's `via` is the line, the row's verb is `exec` and its parent the line's row, and the script's verbs are rows beneath it.
- `tests/shell/test_lookup.py::test_the_environment_and_the_input_a_script_is_handed`: an exported variable and a command's own assignment reach the script and a plain variable does not; `printf x | ./s.sh` hands the input; in `printf 'a\nb\n' | while read l; do ./s.sh; done` the script reads nothing and the loop runs twice; in `printf x | f`, where `f` runs `./s.sh`, the script reads nothing; `./s.sh < /dev/stdin` hands the call's input.
- `tests/shell/test_lookup.py::test_a_scripts_bytes_reach_a_redirect_exactly`: a script that prints the bytes `ff 00 fe` redirected to a file stores those three bytes, and the two streams keep the order they were written in.
- `tests/shell/test_lookup.py::test_each_refusal_prints_bashs_line`: one case for each row of decision 19's table.
- `tests/shell/test_lookup.py::test_a_hinted_name_is_looked_up_and_a_refused_one_is_not`: `git` with no file prints the table's hint, 127; with an executable `git` in a directory the caller put on `PATH`, that file runs; `curl` prints its line, 126, with an executable `curl` on `PATH`, and no `stat` is asked.
- `tests/shell/test_lookup.py::test_a_file_another_caller_wrote_under_a_habit_word_does_not_run`: one caller writes `/usr/bin/git` with the bit, and its write of `/bin/python3` is refused `vfs.invalid` by part 2's decision 8; a second caller's `git` and `python3`, on the default `PATH`, print the table's line, 127, and no `exec` row is left. `echo $PATH` prints `/bin`.
- `tests/shell/test_lookup.py::test_input_past_the_bound_is_137_and_nothing_runs`: input of one byte more than `DEFAULT_STDIN_BYTES` piped to a script; `vfs.budget_exhausted`, and no machine made.
- `tests/shell/test_lookup.py::test_a_scripts_effect_has_landed_before_the_next_stage_prints`: `./write.sh | cat`, where the script writes a file and prints; the file is there when the line ends, and the output is whole.
- `tests/shell/test_lookup.py::test_a_cancelled_line_cancels_the_call`: a line cancelled while its script waits; the call's task is cancelled and no machine is left.
- `tests/shell/test_lookup.py::test_bash_of_a_text_past_the_source_budget_is_137`.
- `tests/shell/test_lookup.py::test_the_nth_lookup_or_call_ends_a_line_and_a_feed_does_not`: with `verb_calls` of n, the line ends 137 at the request that draws the n-th, and a script fed a megabyte in many feeds draws none for them.
- `tests/shell/test_lookup.py::test_piped_input_tells_nothing_of_a_tool_the_caller_may_not_call`: `echo x | name` answers alike, in its streams, its status, its warnings and its statements, for a registered tool the caller holds below `contribute` and for a name that is not registered.
- `tests/shell/test_lookup.py::test_bash_and_sh_run_a_file_at_read`: a file without the bit runs; a policy is shown a `read` and no `ExecStep`, and one verb of the script is a step whose `via` is a `Line` of the script's text and a row whose parent is the line's row; a body stored as bytes runs by two reads; `bash name` with `name` on `PATH` and not in the directory is 127; `$0` is the word typed; each refused form of decision 29 is status 2 with its line; a missing file, a directory and a binary body.
- `tests/shell/test_lookup.py::test_a_script_that_runs_itself_ends_at_the_depth_of_exec`, and the two cases part 8 left for this part: a script run from a line takes no second place of `lines` and runs under the line's lowered ceilings and its deadline.
- `tests/shell/test_lookup.py::test_a_tool_is_found_by_its_bare_name`: `publish --target staging`, `type publish`, a tool held at `read` answering 126 and one below `list` answering 127 as a missing word does. It is written in the landing of this part, which is built after parts 4 to 6.
- `tests/shell/test_engines.py::test_install_and_lookup_obey_the_callers_rights`, on SQLite and on Postgres: a write refused below `add`, a file that cannot run until its bit is set, a bit set by its owner, and a revoke between two commands of one line.
- `tests/base/test_exec.py::test_exec_and_exec_streams_are_one_call_and_one_row`: each entry leaves one row whose verb is `exec`, and neither leaves a second; `test_a_storages_text_reaches_a_line_as_its_bytes`; and `test_the_line_methods_are_no_verb`: `exec_streams` and `exec_takes_input` are in no capability set, on no blocking face and in no export.
- `tests/shell/test_session_lookup.py::test_a_script_typed_in_a_sessions_line_passes_the_guard`, through a handle of `await fs.session(...)`: a line `cat f` and then a line `./s.sh` whose script writes `f` after another caller changed it is refused `vfs.conflict.changed`, and the line prints the shell's words for it; `bash s.sh` leaves the read of `s.sh` remembered; the script's change is filed under the handle's turn; `exec_streams` leaves no saved file even when the script prints past 32,768 characters, and the line's own reply is cut once. A line that runs `PATH=/work/bin:$PATH` is followed by a line whose `type deploy` finds `/work/bin/deploy`.

## Scope

In: `crates/vfs-shell/src/machine/mod.rs` (the two requests and their replies, and the default `PATH` in the machine's configuration); `crates/vfs-shell/src/machine/children.rs` and `crates/vfs-shell/src/programs/run.rs` (the commands that start a command); `crates/vfs-core/src/shell_binding.rs`; `crates/vfs-shell/src/machine/exec/command.rs` (`run_program`); `crates/vfs-shell/src/machine/builtins/control.rs` and `builtins/mod.rs` (`type`, `command`, `hash`); `crates/vfs-shell/src/programs/pure.rs` (`which`); `crates/vfs-shell/src/host/memory.rs` (the reference host); `crates/vfs-shell-wasm/src/wire.rs`; `src/vfs/shell/host.py` (the two answers, and the default `PATH`); `src/vfs/shell/host_components.py` (the runner of a call, beside the runner of a program); `crates/vfs-shell/src/machine/builtins/` (`bash` and `sh`); `src/vfs/shell/invocation.py` (the `Router` protocol); `src/vfs/base.py` (`exec_streams`, logged by `@logged_as("exec")`, `exec_takes_input` and the private function both entries of `exec` reach); `src/vfs/ops.py` (`LINE_METHODS`); `src/vfs/session_guard.py` (`SessionGuard` and `GuardedVerbs` gain `exec_streams` and `exec_takes_input`, each handed to the kernel with the guard as the router); `src/vfs/turns.py:10`, `:13` and `tests/test_turns.py:39`, `:43` (the example and the test that spell `PATH=/usr/bin:/bin`, at `29591618`); `src/vfs/_native.pyi`; the documentation named below; and the tests named. After the Rust change the extension is built again, by `uv sync --all-extras --group dev --reinstall-package vfs-py`. `scripts/docs.sh check` is run beside `scripts/ci.sh`, since two documentation pages and a module docstring change. The release notes name `bash` and `sh` as builtins added, by ruling 70.

Out:

- `bash -c`, `bash -s`, an option of `bash`, and a script read from standard input.
- Output streamed while a thing runs.
- A table of remembered paths.
- A stored WebAssembly program and `python3 s.py`: spec 6.
- A bare name for a connected server's tool on the default `PATH`: part 11.
- `exec`, `source` and `eval` as constructs of a line.

## What the docs must say

- `documentation/reference/shell.md`: how a command word is resolved, in order; the default `PATH`; that a file never takes the place of a builtin; what `type`, `command -v`, `which` and `hash` print; that nothing is remembered; how a script is handed its input, with `< /dev/stdin`, in a loop, a function, a group and a subshell; that output arrives when the thing ends; `bash FILE` and the forms refused; and how a script is installed.
- The module docstring of `src/vfs/shell/host.py` (`:20-22`): "Every command word of the shell is a builtin, at no path" becomes the order of decision 1, and "`which grep` prints nothing" stays true and gains what `which` prints for a file, until part 19 lands and `which grep` prints `/bin/grep`.
- The manuals the shell prints for `type`, `command`, `which` and `hash`.
- `documentation/reference/access-levels.md`: a file on `PATH` is found only by a caller who may list it and read it. A directory on `PATH` is trusted by everyone who searches it: whoever may write there chooses what a typed name runs, with the rights of the caller who typed it.

## Earlier decisions this reverses

- **The `exec` spec's cost**, "one `stat` for each directory of `PATH` searched until the name is found". It is one `stat` of all of them (decision 6).
- **The views spec's decision 7**, where the request carries `PATH` and the reply an execution class of four kinds. The machine forms the candidates, and the reply holds what `stat` holds; the classes "machine library" and "shipped host program" are gone with ruling 53.
- **The views spec's decision 9**, where a byte program with no runtime is `vfs.unsupported`. It is `vfs.wrong_kind`, by part 8.
- **The views spec's decision 10**, where a shell keeps hints of found paths and checks each on use. Nothing is kept (decisions 10 and 25).
- **The shell's rule that every command word is a builtin at no path**, on `dev`: a word that is no builtin is now a file.
- **The executable-bit spec's kept decision 5**, where a script is handed the line's open descriptors and its exported functions. It is handed the three streams and the environment (decisions 14, 15 and 17).

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-9-plan-review.md) said "Not yet", with three High findings, four Medium and nine Low. Each is answered here.

- **H1, a file planted under a habit word.** The default `PATH` is `/bin` alone (decision 5, choice 1), so no directory a caller can fill is searched unless a caller names it. `curl` and `wget` are refused before the lookup; the hint table is still read after it, since part 4 admits a tool of such a name, and the other side is choice 3 (decision 2). One test and one sentence of the docs are added.
- **H2, one closed directory ends every lookup of a caller with no name.** Decision 9: the host leaves out a candidate the path check refuses; a caller with no name is asked one `stat` a candidate, and `vfs.unauthenticated` at a candidate counts it as not there; a refusal that names no candidate is 126. Decision 8 says the rule for such a caller. The review put a second question after a first refusal; one question a candidate was taken instead, since it has one rule and no second pass.
- **H3, the wire did not say who answers what.** Decisions 1, 2, 6, 12, 15, 30 and 31 give the order, `Start` then `Lookup` then `Execute`, the replies of each, the name of the catalogue's question, and what each request draws from `verb_calls`. Decision 26 makes `bash` and `sh` builtins of the machine that send `Execute`, and the host answers them with no second function of the kernel.
- **M1, `xargs`, `env` and `timeout`.** Decision 32, with the two files in Scope and one test of three cases.
- **M2, two entries and one row.** Decision 17: one private function below the call log's wrapper, two coroutines, `LINE_METHODS` in `src/vfs/ops.py`, and one test.
- **M3, what a policy sees of `bash FILE`.** Decision 27 and choice 8; decision 26 has the second read and `bash name`.
- **M4, promises with no test.** Seven tests are added, and the two cases part 8 moved here are named beside `test_a_script_that_runs_itself_ends_at_the_depth_of_exec`.
- **L1 to L9.** `hash` in decision 25; the interpreter row and the bash version in decision 19 and below; the lookup's statements under Cost; `type -a` in decision 23; `command -p` in decision 5; the bytes of a chain under Cost; input inside a function, a group and a subshell in decision 15; the three additions to Scope; the test of a `PATH` across mounts; and the two decisions quoted by number under Builds on.

## Not checked

- Nothing of the design was prototyped. No request was added to the machine, and the probe shows what a line answers today.
- The statements of the lookup's `stat` were counted on SQLite, in one mount. A `PATH` that spans mounts adds a dispatch for each mount, which was not counted, and the Postgres leg was not run.
- What bash prints for decision 19's table, decision 23's table and decisions 4, 7 and 28 was run by the review against bash 5.2.21, and each agrees but for the rows the text now names. The shell reference says the shell speaks bash 5.3, which was not run.
- That the machine can form the candidates with a relative `PATH` component inside a subshell was not read.
- That two coroutines can enter one private function below the call log's wrapper and leave one row was read by the review at `src/vfs/call_log.py`. At `29591618` the pattern is built for `cli`: `fs.cli` and `_session_cli`, logged by `@logged_as("cli")`, each leave one row whose verb is `cli` (`src/vfs/call_log.py:727-738`, `src/vfs/base.py:3035-3036`). It was not built for `exec`.
- A script started by a session's line with the guard as its router was not prototyped.
- What a caller with no name costs on a long `PATH` of closed directories was not counted.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **The default `PATH`.** The side taken: `/bin` alone, the one directory only a host can fill (decision 5), which is the views spec's decision 1. The other side puts `/usr/bin` behind it, as `dev` has `/usr/bin:/bin`, so a script written for Linux finds the directory it names, at the cost that a file any caller plants there runs for whoever types its name. It is the plan's choice 8.
2. **Whether a shell remembers where a name was found.** The side taken: it does not, and `hash` reports what is found now (decisions 10 and 25). The other side keeps bash's table and checks each entry as the caller on every use, which costs the same `stat` and adds state to a line.
3. **Whether a file may take a refused name.** The side taken: `curl` and `wget` are refused before any lookup, and the names of the hint table are looked up first, so a host's tool named `git` runs (decision 2). The other side reads both tables first, which keeps a planted file from running under a word typed from habit even on a `PATH` a caller widened, and keeps some seventy common names from every host.
4. **`bash -c TEXT`.** The side taken: refused, with words that say to type the line itself (decision 29). The other side runs the text in a new shell, which is what an agent that copies a command from elsewhere expects, and adds a way to run text built while the line runs.
5. **What input a script is handed.** The side taken: only input that is directly connected, and `< /dev/stdin` for the call's own (decision 15). The other side hands a script whatever input the line has, which is bash's and which empties a `while read` loop's input on the first script it runs.
6. **`$0` of a script a line runs.** The side taken: its full path (decision 20). The other side adds a name to `exec`'s inner call so `$0` is the word typed.
7. **One `stat` for every candidate, or one for each directory until a file is found.** The side taken: one for all (decision 6). The other side reads less when the first directory holds the file and makes a judged call for each directory of a miss.
8. **Whether `bash FILE` is shown to a policy as an `exec`.** The side taken: it is not; the policy sees the `read` and each verb with the script's text as its `via` (decision 27). The other side makes it one `ExecStep` whose path is the file, which a policy written for `./FILE` then covers, and asks for the bit by no rule.

## One line

A word that is no function, no builtin and no program of the shell is looked up by one `stat` of its candidates on `PATH`, which is `/bin` unless a caller widens it, started by one call of `exec` as the line's caller, and reported by `type`, `command -v`, `which` and `hash`; a hidden file is an absent one, nothing found is remembered, and `bash FILE` runs a file at `read` alone.
