# The shell runs the rest of the program table

A draft, written on 2026-12-04 when `agents/2026-11-21-the-shell-runs-the-standing-program-table/spec.md` was cut to its first landing, and amended and built on 2026-12-09. Built: `rg`, `date`, `sleep`, `timeout`, `whoami`, `hostname`, `uname`, `xargs`, `env` running a command, `stat`, `file` and `tree`, a `Wait` request on every host, and the `user` value on both hosts. Not built: `ls -l`'s columns (decision 7, moved to a later landing with the mode column), `date -r` and `stat`'s time sequences (no row time reaches the machine), the streaming of `xargs`'s input, `env -i` and `env -u` (refused in words, status 125), `timeout -v`'s `sending signal TERM to command ‘X’` line (the time runs out silently), `date`'s `%g %G %U %V %W %+` and its `E`, `O` and `#` modifiers (refused in words, status 1), a refused word reached through `xargs`, `env` or `timeout` classified as it is when typed (it prints `refused:` and carries no classified error, as through `command`; through `xargs` its status 2 becomes 123), and a builtin's exclusion from the commands `xargs`, `env` and `timeout` run (they run `echo`, `exit` and the other builtins, where GNU's run only a program and report `exit` not found). Unchecked against the oracle and recorded as found: `tree nosuch` exits 0 after `[error opening dir]`, and `which` with no operand exits 0. Not reviewed before the build; code-reviewed on 2026-12-09, its findings answered in the review's disposition.

Reversed on 2026-12-09: the decision to serve `rg` was reversed before the pull request, and `rg` was removed. The `rg` built here listed every directory beneath its root and read every file, so its cost followed the size of the tree, not what matched; `grep -r` is served from the index. `rg` answers 127 with a hint to `grep -r`, by decision 8 of [the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md).

## The outcome wanted

The programs of the table in `context/specifications/archive/167-the-shell-pipeline-core/spec.md` that landing 1 left out run in the shell: `date`, `whoami`, `hostname`, `uname`, `sleep`, `timeout`, `env` running a command, `stat`, `file`, `tree`, `rg` and `xargs`; and `ls -l` prints the columns the `ls` verb returns.

## Builds on

- Landing 1: `programs/pure.rs`, its option reader and its misuse convention, and `ls -l` printing the kind column.
- The `value` request (`Request::Value`), which the vfs host answers for `time` and `random` only and refuses as `unsupported` for any other name (`_value` in `src/vfs/shell/host.py`); the reference host does the same.
- `agents/2026-11-22-a-file-carries-its-executable-bit/spec.md`, a draft whose decision 4 puts `ls -l`'s columns where GNU puts them; not reviewed.
- [The spec for a builtin's own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), amended to its fourth review on 2026-12-09 and not built, which governs where the two meet. Its part A writes a stub manual for each of this spec's eleven names under its list `PENDING` (its decision 5), and its part B writes their texts from the option list each new program's file states in its docstring. This build adds no stub and no text, and edits no file under `crates/vfs-shell/src/manuals/`; each new program's module docstring states the options it serves.

## The problem

- Each program named above answers 127 at `bd9bc4d1`. `date`, `sleep` and `uname` alone are five of the 28 lines of the weighted sample that do not run.
- `ls -l` prints only each entry's kind, since the `List` reply carries `name` and `kind` and the vfs host drops every other column of the verb's rows.

## Decisions

### 1. Host values come only through the `value` request, from the vfs host, never from the real machine.

A line stays a function of its replies, and nothing may leak the server's host name, user, environment or clock beyond what the vfs host chooses to give. Decided 2026-12-09: the hosts gain three value names. `user`: the vfs host answers the admitted actor's `sub`, so the anonymous principal prints `anon`; the reference host answers `agent`. `hostname` and `system`: the vfs host answers `vfs` for both, the reference host `reference`. The names come from the host, not from constants of the machine, because the machine's source names no host (`crates/vfs-shell/tests/source_rules.rs`). `time` stays.

### 2. What each program prints.

- `date`: from `time`, in UTC, GNU's default form `Tue Nov 14 22:13:20 UTC 2023`; `+FORMAT` with `%a %A %b %B %c %C %d %D %e %F %h %H %I %j %k %l %m %M %n %N %p %P %q %r %R %s %S %t %T %u %w %x %X %y %Y %z %:z %Z %%`, each number and word taking GNU's flags `-`, `_`, `0` and `^` and a width up to 4,096, a composite such as `%F` only `^`, and a letter GNU does not know printed as written; a flag, modifier or conversion it does not serve is refused as `date: the format ‘%#a’ is not supported`, status 1, never printed literally; `-u`; `-d` with `@N`, `now`, `today`, `yesterday`, `tomorrow`, `YYYY-MM-DD [HH:MM[:SS]]` and `N UNIT [ago]`; `-I[FMT]`; `-R`; its options read by the library's one option reader, so a cluster (`-ud @0`), `--` and a unique prefix of a long name (`--rfc-e`) read as GNU's. When the host refuses `time`: `date: the clock is not available`, status 1. Decided 2026-12-09: `-r FILE` is refused as not supported, since the `Stat` reply carries no `updated_at`; carrying it is the same four-layer wire change as decision 7 and lands with it. `TZ` other than UTC is not read: every time is UTC.
- `whoami`: `user`. When refused: `whoami: cannot find name for user ID 1000`, GNU's text, status 1.
- `hostname`: the `hostname` value, `vfs` on the vfs host; `localhost` when refused. An operand is refused with GNU's `you must be root to change the host name`, status 1.
- Decided 2026-12-09: `uname -s` and `-o` print the `system` value, `-n` the `hostname` value (each `vfs` on the vfs host, `unknown` when refused), `-r` the shell crate's version (`0.1.0`), `-v` `shell`, `-m` `wasm32`, and `-p` and `-i` `unknown`, left out of `-a` as GNU leaves them. `uname -s` does not claim to be Linux: a script that branches on `Linux` would then run Linux-only commands that do not exist here.

### 3. `sleep` asks its host to wait, and the line's deadline bounds the wait.

Decided 2026-12-09, replacing "ends at once": the machine had no way to wait on its host, and a machine that busy-reads `time` would hold a pool worker for the wait. So the smallest honest design is a request that waits: `Request::Wait { millis }`, answered `Done`, counted as no verb call. The vfs host waits with `asyncio.sleep` on the event loop, holding no pool worker and no machine; a wait that reaches the line's deadline stops there and the line ends with status 124 and a `timeout` fact, so no `sleep` outlives its call. The reference host answers at once and moves its clock by the wait, so `time` after `sleep 2` is two seconds later and tests never wait. `sleep` takes GNU's operands: decimal numbers with `s`, `m`, `h`, `d`, `inf`, summed; an option after an operand is read as an option, as GNU's getopt reads it, so `sleep -1` is `invalid option -- '1'`. Decided 2026-12-09 after review: the vfs host answers the waits of one step together, as the stages of a pipeline sleep at once, and every other request of the step one after another in order; `sleep 2 | sleep 2` waits two seconds. At about 20 verb calls a second at peak, a waiting line costs a coroutine, not a worker.

### 4. `timeout DURATION COMMAND` bounds what the command waits on the host's clock.

Decided 2026-12-09, and moved after review: a `timeout` opens a bound on the shell that runs its command, which that command's fork and everything it starts copy, and a sibling pipeline stage never sees; `machine/bounds.rs` owns it. Each bound holds the milliseconds its command may still wait, shared by the copies. A `sleep` inside the command waits at most what the bounds above it allow and marks a bound it ends at; `xargs` stops starting commands once a bound is reached; `timeout` then exits 124 (143 with `--preserve-status`). A command's verb calls and work are not on the host's clock and are bounded only by the line's deadline, which ends the whole line with 124. Its own misuse exits 125 and a command not found 127, as GNU's. `-s`, `-k`, `--foreground` and `-v` are accepted.

### 5. `env NAME=VALUE... COMMAND`, `timeout` and `xargs` run a command the way the machine runs a utility.

Decided 2026-12-09: `machine/children.rs` runs an argument vector in a fork of the caller's shell: a builtin, a library program or a host program by its first word, never a function, as GNU's utilities cannot run a function. The vector is never parsed as shell text. A name nothing answers to is reported by the program that asked: `xargs: failed to run command ‘X’`, `env: ‘X’`, `timeout: failed to run command ‘X’`, each 127, GNU's texts from the pinned image; a path to a file or a directory is `Permission denied`, 126. `xargs` serves `-n`, `-I`, `-0`, `-d`, `-r`, `-t` and `-P` (accepted, serial), default command `echo`, 128 KiB of arguments a batch, empty input for each child, status 123 for a failed child, 124 for a child exiting 255, 127 for a missing command. `-I` reads each line with the same quote and backslash rules as the blank split, keeping a line's inner blanks, and builds each command as it runs it, so memory holds one command beside the input; `-n` and `-I` given together keep the later one with GNU's warning, and `-n1` after `-I` keeps the replacement. Decided 2026-12-09: `xargs` reads its whole input before the first child, charged to the line's memory, not the streaming planner of `agents/2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md`; the program-context boundary and `find -exec` of that spec are not built.

### 6. `stat`, `file` and `tree` print from `stat`, `ls` and the bytes; `rg` is the library's own search.

`stat -c` with `%n %N %s %F %%`, `%N` quoting a name only where a shell would read it otherwise, as coreutils' shell-escape style does, and a short default form of the name, size and kind; a time, owner or mode sequence is refused, since none is carried. `file` names `directory`, `empty`, `ASCII text`, `Unicode text, UTF-8 text` or `data` from the bytes, `-b`, `--mime-type`. `tree -L -a -d -I -P --noreport`. Decided 2026-12-09: `rg` is a library program with ripgrep's flags and its non-terminal output grammar (no heading, no line numbers unless `-n`, `PATH:` when more than one file can be searched), over the same matcher as the library's `grep`, not mapped to the host's served `grep -r`: the served form prints GNU's grammar, and mapping one into the other is a later cost question. It skips hidden names and reads no ignore file.

### 7. `ls -l` prints every column the `ls` verb returns.

Not in this landing (2026-12-09): a later landing builds the long format together with the mode column.

## Tests

- `crates/vfs-shell/tests/rest_programs.rs` over the reference host: `rg` (expected text from ripgrep's documented non-terminal output, since ripgrep is not in the recorder's image), `date`, `sleep`, `timeout`, `whoami`, `hostname`, `uname`, and the forms of `xargs`, `env`, `stat`, `file` and `tree` the corpus does not reach. `file` and `tree` are not in the image either.
- Recorded cases: `programs/xargs/{batches-and-replacement, statuses, runs-programs-over-files, replacement-quotes-and-texts}`, `programs/env/runs-a-command`, `programs/timeout/runs-a-command`, `programs/stat/{format-name-size-kind, quoted-names}`, `programs/date/flags-and-option-forms`, `programs/sleep/option-after-an-operand`.
- After review, in `rest_programs.rs`: `timeout 5 sleep 4 | sleep 9` and its reverse ask waits of 4 and 9; `timeout 1 xargs -n1 sleep <<< '2 bad'` starts no second command; a child exiting 255 gives 124 and GNU's sentence; `tree` prints its `.` root line. In `test_host_values.py`, over a fake clock the host's waits move: `sleep 2 | sleep 2` moves it two seconds, and under a three-second deadline `sleep 2 | sleep 2; echo piped` prints `piped` and exits 0.
- `tests/shell/test_host_values.py`: `whoami` prints the admitted principal, no value names the server, `sleep` waits on the host with no verb call, a wait past the deadline ends the line at the deadline with 124, and `timeout` bounds the wait it asks for; the host's `sleep` is replaced so no test waits.
- `crates/vfs-shell/tests/measured_corpus.rs`: the weighted floor rises from 72 to 75; the line of `sleep` and `date` still names `docker`.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: the `Wait` request round-trips.

## Scope

The crate's library (new files `programs/{rg,clock,identity,run,inspect}.rs`), `machine/children.rs`, `machine/bounds.rs`, the `Wait` request in the machine, the WebAssembly wire, the native binding and both hosts, and the `user` value on both hosts.

## One line

The rest of the program table runs from values the vfs host gives, and `sleep` waits on the host, never in the machine, bounded by the line's deadline.
