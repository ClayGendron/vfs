# The Shell

`cli` runs a line of bash inside the file system. Every file the line reads, lists or writes is a call of a public verb, made as the caller. So a line can do nothing that its caller could not do with the Python API.

```python
line = "grep -rn TODO /docs | sort | head -3"
result = await fs.cli(line, authority=alice)
print(result.stdout)
```

The result carries `stdout` and `stderr` as bash prints them for a call with no session, and cut by their shares through a [session](glossary.md#session), `exit_code` as bash would exit, and `statuses`, each top-level pipeline's `PIPESTATUS`. `Session.cli` runs a line as the session's authority. `VirtualFileSystem.cli` is the same call without `await`.

## How a Line Runs

A line is parsed whole before anything runs. A syntax error, a refused word or a spent parse budget fails the call, and nothing in the line runs.

The interpreter does no input or output of its own. It asks for every effect as a request, and vfs answers each request with one public verb:

| The line does | vfs calls |
|---|---|
| reads a file (`cat f`, `< f`, `$(<f)`) | `read` |
| tests or lists (`[ -f f ]`, `cd d`, `*.md`, `ls`) | `stat`, `ls` |
| writes (`> f`, `>> f`, `touch f`) | `write`, with `append` or `if_absent` |
| `mkdir`, `rm`, `cp`, `mv` | `mkdir`, `delete`, `copy`, `move` |
| `grep -r`, `find` | `grep`, `glob`, as described under *The Builtins* |

A line never runs as the system actor.

A line run through a [session](glossary.md#session) starts with `TMPDIR` set to the [session folder](glossary.md#session-folder), the one directory the session may always write in, so `sort big.txt > "$TMPDIR/sorted.txt"` needs no grant. An environment that names its own `TMPDIR` keeps it. A line run through no session has no `TMPDIR`, and for its caller `/tmp` is not there: on a storage that keeps session folders, a path beneath `/tmp` is reached only through the session it belongs to. A program refused beneath `/tmp` outside the caller's folder prints its usual words, and the next line of standard error names the folder: `bash: the temporary directory of this session is /tmp/ann/thread-7`.

Every line starts with `HOME` set to its caller's [home](glossary.md#home), such as `/home/ann`, so `~`, `~/notes.md` and a bare `cd` reach the one place the caller may always write. The home need not exist yet: `cd ~` works before anything is written there, and the first write beneath it, such as `echo draft > ~/notes.md`, makes it. A caller with no home (a set of subjects, or any caller where the file system keeps no homes) has `HOME=/`. The host sets `HOME` for every line, over any `HOME` the environment it is handed names, and a session never keeps one: an `export HOME=/x` or an `unset HOME` lasts the line, and the next line finds the caller's home again. A line still starts in the directory it is given, `/` by default, and not in the home.

`/dev` is a [view](glossary.md#view) listing the four streams a line knows: `null`, `stderr`, `stdin`, and `stdout`. `ls /dev` prints all four in byte order inside a line and at every face. Inside a line, redirections and operands on `/dev/null`, `/dev/stdin`, `/dev/stdout`, and `/dev/stderr` behave as in bash. Outside a line, `read /dev/null` returns an empty file and `read` of the other three is refused `vfs.invalid` because those streams belong to a line of the shell.

A redirection is opened as bash opens it, before its command runs, so a command never acts before vfs refuses its file. When the command only prints (`echo`, `:`, `true`, `printf` without `-v`, or `cat` reading an input its own redirection gives it), its file is judged with a `stat` and written with one `write` of all its bytes. Any other command could act first, so its file is opened with a `write` of no bytes, and what the command prints follows in a second `write`. Output past 8 MiB is written in more than one request. The output a line holds for its open files is written before a script, a tool or `bash FILE` runs, so what runs reads it, as in bash.

Each open of a file is one `read` of its whole body, judged under the caller's rights at that moment. So `cat f; cat f` reads twice, and the second `cat` sees an edit or a revoke made in between. Every chunk one open reads comes from the version that open saw. When bodies held for open files pass 128 MiB, the one read least recently gives way; its open reads it again, and is refused, with a `vfs.conflict` warning, if the file has changed since.

A directory is listed a page at a time: each page is one `ls` of 1,000 names, judged under the caller's rights at that moment, after the last name of the page before. A plain `ls` prints each page as it comes, in the byte order of its names, as GNU `ls` prints under `LC_ALL=C.UTF-8`, and asks for the next page only once its reader has taken the last. So `ls d | wc -l` over 10,000 names is ten `ls` calls, and `ls d | head -3` is one: once `head` has gone, `ls` asks no more and exits 141, as a writer ended by `SIGPIPE` does. A caller who loses the right to list between two pages sees only the names of the pages judged before, and `ls` prints `reading directory` and exits 2. `ls -r` prints its last name first, so it reads the whole directory before it prints; so do pathname expansion (`*`), `find`, `grep -r`, `rm -r` and `cp -r`. `ls -R` prints each directory as it comes and keeps the names of its subdirectories until the directory is done.

A write vfs refuses ends its writer: nothing more is sent to that file, and the command fails with status 1. A refusal found only as the line ends, as through `{fd}>`, is printed and fails the line with status 1.

A refused verb reads as the error a Unix tool would see:

| vfs refused it as | The line prints |
|---|---|
| `not_found` | `No such file or directory` |
| `exists` | `File exists` |
| `not_empty` | `Directory not empty` |
| `wrong_kind` | `Is a directory` or `Not a directory` |
| `permission_denied`, `unauthenticated`, `read_only` | `Permission denied` |
| `unsupported` | `Operation not supported` |
| `busy` | `Device or resource busy` |
| `unavailable` and every kind beneath it: the store or its backend failed, a body failed its check, a commit did not answer | `Input/output error` |
| `timeout` | `Connection timed out` |
| `budget_exhausted` (except `budget_exhausted.truncated`) | `Resource temporarily unavailable` |
| any other kind | `Invalid argument` |

A kind beneath one in the table reads as that one. The status stays the command's own, 1 for a failed redirection or `cat`. A write that answers `unavailable.in_doubt` may have landed: the line prints `Input/output error`, and the warning on the result says the write is in doubt, so read the file before you write it again. `rm -rf` of a mount point, or of a directory that holds one, prints `rm: cannot remove '/mnt': Device or resource busy`, exits 1 and removes nothing.

A test of a path, such as `[ -e f ]`, `test -e f` or `[[ -e f ]]`, prints nothing and exits 1 when `f` is absent, and does the same when vfs refused the `stat` that asked. A `stat` refused for any reason but `not_found`, `wrong_kind` or `invalid` is kept as a warning in the answer's `errors`. That warning is the only sign that tells a refused `stat` from an absent path.

The interpreter runs inside a WebAssembly module, in a runtime linked into vfs. The runtime is the wall around the line. It counts every instruction the line executes, holds the module's memory under a hard limit, and ends the line when its deadline passes or its call is cancelled. A fault inside the interpreter ends that line with an error; the process goes on. Each line runs in a fresh instance, one slice at a time on vfs's worker pool, so the event loop keeps serving other calls while a line computes.

## The Result

`success` says whether the line ran to its end as written. `exit_code` and `statuses` say how its commands fared. This is the contract of Python's `subprocess.run`: a program that exits 1 has still run.

So a command's non-zero status is not a failure of the call. `grep` with no match exits 1, and the call succeeds. A verb vfs refused inside the line, such as a `read` of a file that does not exist, is kept on the result as a warning, and the call still succeeds. Lines such as `cat f 2>/dev/null || touch f` and `rm -f tmp` meet a missing file on purpose and work as written.

```python
result = await fs.cli("cat /nope | wc -l", authority=alice)
assert result.success and result.exit_code == 0
assert result.statuses == ((1, 0),)
```

The call fails when the line did not run to its end: it did not parse, it holds a refused word, or a budget, the deadline or a cancel ended it. A caller who wants a failing command to fail the call checks `exit_code`, or starts the line with `set -e`.

| Field | What it holds |
|---|---|
| `stdout`, `stderr` | What the line printed to each stream, as UTF-8 text with invalid bytes replaced. Through a session, a stream past its share is its first whole lines and one marker line. |
| `saved` | The files that hold streams cut from this reply (`SavedStream`, standard output first) and binary blocks saved from connected MCP server tools (`SavedBlock`, in call and block order). Empty when no stream was cut and no binary block was saved through a session folder. |
| `exit_code` | `$?` of the line, as bash would exit; the statuses are listed below. |
| `statuses` | For each pipeline of the line's top level that set `PIPESTATUS`, in order, the `PIPESTATUS` bash reads right after it. A pipeline inside a loop, a function or a compound command adds no entry of its own, so the list is bounded by the line's text. A function definition, and a compound command that ran no pipeline, set none and add no entry. A job run with `&` adds none, and `wait` reports it. |
| `errors` | Why the line did not run to its end, and, as warnings, each distinct thing vfs refused inside it, once, with each name the line ran that vfs knows and never runs. Past 100 distinct refusals, the rest are counted in one `truncated` warning. |
| `fuel_used` | The instructions the line executed. |
| `ops` | Always `("cli",)`. |

`str(result)` prints the line's standard output, then its standard error, then its facts, then, under a line that did not parse, the place and a caret. `result.to_str(budget=N)` shares the budget between the two streams, keeps the printed lines of each that fit, ends each cut stream with one marker line, and then prints every fact and the caret's two lines.

A line run through a session returns at most 32,768 characters of its two streams. A stream of at most half of that is kept whole, and the other takes the rest; when both are longer than half, each takes half. So three lines of errors are still there beside two megabytes of output. A stream past its share keeps its first whole lines and ends with one marker line that names the file holding the whole stream:

```text
[output truncated: 76127 characters removed, 13229 rows remaining; stdout is saved whole in /tmp/ann/thread-7/output/k5v2p7m3q4x4c3d2n6b2r7t5wa.stdout.txt]
```

The file is in the session folder, under `output/`, and `tail -n 13229` of it prints exactly the rows the reply left out. It is saved before the reply is returned, by one ordinary `write` with the session's own rights, and it never replaces a file. A stream that holds a NUL is saved as bytes, and `cat`, `tail` and `sed -n` read it as it was printed. The file lives as long as the session, and only the session reaches it. When the save is refused, the reply is still cut, its marker says the stream was not saved and names the kind, and one warning is added. `exec` through a session is cut and saved by the same rule.

A line run through no session returns everything it printed and saves nothing. Where its reply is drawn with a budget, by `to_str(budget=N)` or over MCP, each marker ends "nothing was saved: narrow the command or redirect it to a file".

A line that does not parse fails with one `vfs.invalid.syntax` fact, exit status 2 and no statuses, and its standard error is the line bash prints. The fact's `data` says where and what:

| Key | What it holds |
|---|---|
| `line`, `column`, `offset` | The place: the line from 1, the byte within the line from 1, the byte within the whole text from 0. |
| `expected` | What the parser wanted there, a list: a token as bash spells it (`fi`, `do`, `)`, `'`, ...), or a class in angle brackets: `<command>`, `<compound command>`, `<word>`, `<name>`, `<pattern>`, `<end of command>`. |
| `incomplete` | `true` when the text ran out with a construct still open, where bash would read more: an unclosed quote, `ls \|`, an `if` with no `fi`. |
| `text`, `caret` | The source line around the place, at most 80 characters, and the place's index in it. |

```text
>>> print(fs.cli("echo )", authority=alice))
bash: line 1: syntax error near unexpected token `)'

ERROR: Does not parse: syntax error near unexpected token `)' — Fix the line where the caret points; the parser names what it expected there. (retry: never)
echo )
     ^
```

A control character in the shown text is written as its `\xNN` escape, and a format character, such as a bidirectional override, as its `\uNNNN` escape. A double-width character counts as one column, so the `^` may stand left of the place on a line that holds one. A refused word fails as `vfs.unsupported` with the place, and `data["construct"]` and `data["reason"]` name the word and why. A budget spent before the line starts fails as `vfs.budget_exhausted` with no place, and prints `bash: source budget of 1048576 exceeded`.

A budget that ends a running line prints one line on standard error, `bash: the line stopped at its verb_calls budget of 100`, and its fact's `data` holds the budget's name and size, `{"budget": "verb_calls", "limit": 100}`, so a caller can raise it by the right amount. The name is always the key `limits` takes, such as `output_bytes`; a limit no key sets, the native stack or a fixed cap on brace or glob expansion, is named with no size and no `limit`. What the line wrote before it stopped stays written.

`cli` is no mount's operation. It is not in `capabilities()`, and a mount's `deny_ops` refuses to name it. Each verb inside the line is judged and masked as its own operation, so a mount's mask holds inside a line as it holds outside one.

## The Language

The shell speaks bash 5.3: pipes, lists, redirections, here-documents, `for`, `while`, `until`, `if`, `case`, `select`, functions, `[[ ]]`, `(( ))`, arithmetic, indexed and associative arrays, the parameter operators, brace, tilde and pathname expansion, command and process substitution, the function substitutions `${ list; }` and `${| list; }`, `&` and `wait`, and bash's builtins. Where it still differs from bash, the case is named in the corpus's list of known failures, described at the end of this page.

These words are refused, because they have no meaning inside one call:

| Word | Why |
|---|---|
| `eval`, `source`, `.` | A line is parsed whole before it runs. |
| `exec` | A line cannot replace its own process. |
| `trap` | A line receives no signals. |
| `jobs`, `fg`, `bg`, `disown`, `suspend`, `coproc` | Job control does not reach past the call. |
| `alias`, `unalias` | Aliases are not expanded in a non-interactive shell. |

A builtin of bash prints its manual with `help NAME`, and with `NAME --help`, which exits 2 as bash's builtins do. `:`, `true`, `false`, `echo`, `test` and `[` read no option, so `echo --help` prints `--help`. A keyword that opens a construct, such as `if` or `[[`, has a manual that `help NAME` prints. A refused word has a manual too: `help eval` says that the shell refuses `eval`, why, and what to write instead.

## The Builtins

Every command word this page lists is a builtin of the shell. A builtin is a command word the shell runs itself. Some are bash's own, such as `cd` and `echo`. The rest are vfs's: a spelling of a verb, such as `cat` for `read` or `search`, or a text utility, such as `sort` or `head`.

Each of vfs's words is also listed in `/bin`, with no call of the host: `ls /bin` names `cat`, `grep`, `search`, `sort`, `trav` and the rest beside the host's tools, and `cat /bin/grep` prints what `grep --help` prints and runs nothing. Every builtin of bash but `.` is listed there too, such as `cd`, `export` and `exit`, and `cat /bin/cd` prints what `help cd` prints. `.` is bash's other name for `source`, and no entry can stand at `/bin/.`, so it is listed nowhere. `exec /bin/echo a` prints `a`: `exec` of a builtin's path runs that builtin in a new shell, so `exec /bin/exit 3` answers status 3 and `exec /bin/cd /x` changes nothing that outlives the call. A word typed bare is still the shell's own, and runs with no lookup and no call of `exec`; `/bin/grep x`, typed with its slash, is run at that path by `exec`, in a new shell, as any slash word is. So the shell answers for `grep` as bash answers for `echo`, which is a builtin and a file at once:

- `type grep` prints `grep is a shell builtin`, and `type -t grep` prints `builtin`.
- `type -a grep` prints `grep is a shell builtin`, then `grep is /bin/grep`; `type -P grep` prints `/bin/grep`.
- `command -v grep` prints `grep`.
- `which grep` prints `/bin/grep`, and `which cd` prints `/bin/cd`, since a builtin has a path too; `type cd` still prints `cd is a shell builtin`, and `type -a cd` adds `cd is /bin/cd`. `which if` prints nothing and exits 1, and so does `which grep` where `PATH` leaves `/bin` out.
- `builtin grep` runs `grep`, even past a function named `grep`.

Every caller, named or not, holds a word vfs ships as it holds a host's tool, by the rung the posture and the grants give it at the word's path: it is shown the word at `list`, and reads its manual and runs it at `read`. A word lends its caller nothing, since it calls the verbs as that caller. A grant or a revoke at a word's path is taken. Where no posture was set, every caller holds every word. Every caller's line asks one rights question of every word's path before its shell starts, and runs only the words the caller holds at `read`. A word it does not hold at `read` answers in its line as a host's tool at the same rung answers, by every route: typed bare, typed with its slash, with `--help`, or started by `xargs`, `env` or `timeout`, it exits 126, `Permission denied`, where the caller holds `list` there, and 127, `command not found`, where it holds nothing; `type`, `command -v` and `which` find nothing, and `help` and `man` print no manual for it. Its manual is then read by `read` of its path. Where that question cannot be answered, the line runs nothing and is answered the question's error. A builtin of bash is held by the same rights. One the caller does not hold at `read` answers as any word it does not hold: `cd /x; echo after` prints `cd: Permission denied`, or `cd: command not found`, and `after`, and the line goes on, as bash goes on after a command that failed. `builtin cd` and `command cd` meet the same refusal, and `type cd` finds nothing. A function the caller defines under the name still runs. Fifteen builtins are special, as POSIX names them: `break`, `:`, `.`, `continue`, `eval`, `exec`, `exit`, `export`, `readonly`, `return`, `set`, `shift`, `times`, `trap` and `unset`. A special builtin the caller does not hold stops the shell that runs it with status 126, after the same words, so `test -f /missing || exit 1; echo after` prints no `after` where `exit` is not held; inside `( ... )` it ends only the subshell. `.` is held exactly where `source` is, at `/bin/source`.

A word the line's tables do not hold is looked up on `PATH`, `/bin` by default, by a `stat` of each candidate as the caller, and run by `exec`. Where the entry found beneath `/bin` is a tool's whose function this process does not hold, written by another process of the same application that registers more tools, the command answers status 126 with `NAME: the tool is not available in this process` on standard error, and the line goes on to its next command as after any command that failed. An entry beneath `/bin` that is no tool's is a stored script, run as its caller.

These builtins run inside the shell and print what GNU coreutils, grep, sed and findutils print: `basename`, `cat`, `chmod`, `cp`, `cut`, `date`, `dirname`, `env`, `file`, `find`, `grep`, `head`, `hostname`, `ls`, `man`, `mkdir`, `mv`, `nl`, `printenv`, `rm`, `rmdir`, `sed`, `seq`, `sleep`, `sort`, `stat`, `tail`, `tee`, `timeout`, `touch`, `tr`, `tree`, `uname`, `uniq`, `wc`, `which`, `whoami` and `xargs`.

Each of these programs reads its options as GNU's getopt does. Flags may be clustered, as `-rn`. A value may be attached or the next word, as `-n5` or `-n 5`. `--` ends the options. A long option may be shortened to any unique prefix, and a prefix of several prints GNU's `option '--X' is ambiguous; possibilities:` and their names. A misuse prints GNU's words and exits with that program's status: 2 for `ls`, `grep`, `sort`, `printenv` and `which`, 125 for `env`, and 1 for the rest. A long option GNU's program knows and the shell does not serve prints `option '--X' is not supported`. A short one prints the same in `basename`, `dirname`, `seq`, `nl`, `printenv`, `env`, `which` and `chmod`, and GNU's `invalid option` in the rest. `head` and `tail` read GNU's legacy count, as `head -5` or `tail +3`, only as the first argument. `grep -NUM` is a context of NUM lines. `seq` and `tr` end their options at the first operand, as GNU's do. `seq` takes decimal integers that fit 64 bits, and says so for any other number, an infinity included. `env` with no argument prints what `printenv` prints; `env NAME=VALUE... COMMAND` runs the command with those variables exported to it alone. `touch` refuses `-d`, `-r` and `-t` with `option '-X' is not supported` and status 1, creating nothing; each took the option or its value as a file before.

Every builtin prints its own manual. `NAME --help`, `help NAME` and `man NAME` print one text and exit 0. A manual gives the synopsis and purpose, then the options the line serves; then, under `Not served`, the forms the shell knows and does not serve; and any option it does not list is refused. `help` alone lists every name that has a manual, in four groups: the commands, bash's builtins, the keywords and the refused words; `help -d` adds each name's purpose. `man 1 NAME` reads the section and ignores it, and a name with no manual exits 16. `NAME --version` prints `NAME (vfs shell)` and the shell's version; where the builtin serves a subset of a GNU program's options, a second line says so. No GNU banner, copyright or version number is printed. `--help` and `--version` are read as options, before any operand, by any unique prefix; read as an option's value, as in `grep -e --help`, they are that value. `xargs` and `timeout` answer them only as their first word, whole, and the verbs with no Unix name only whole. `help trav` and `man trav` print `traverse`'s manual. `printf` does not serve the hex floats `%a` and `%A`: each is an invalid format character, status 1.

`ls -l` prints each entry's mode in GNU's ten characters, then its kind, `file` or `directory`, in a column of nine characters, then its name: `-rw-rw-rw- file      notes.md`. It asks what a plain `ls` asks: one `stat` and one `ls`, never one call per entry; with `-a` it asks one `stat` more per directory listed, of its parent, for the mode of `..`. It prints no size, owner or time yet. The mode is described under *Modes* below. `ls -F` and `ls --classify` mark a directory with `/` and a file with the executable bit with `*`, as GNU does; `ls -p` marks only directories.

### Time, waits and names

`date` reads the clock of vfs, never the clock of the machine the line runs on. It serves `+FORMAT`, `-u`, `-d STRING` (`@SECONDS`, `YYYY-MM-DD [HH:MM[:SS]]`, `now`, `yesterday`, `tomorrow`, `N days ago` and the like), `-I[date|hours|minutes|seconds|ns]` and `-R`. A conversion takes GNU's flags `-`, `_`, `0` and `^` and a width, so `+%-d` prints `5`, not `05`. A flag or conversion it does not serve, such as `%#a` or `%U`, is refused in words with status 1, never printed as written. Every time is UTC. `-r FILE` prints the time the file last changed, its `updated_at` from a `stat` as the caller; where vfs keeps no time for it, `date` says so and exits 1. `-s` is not supported.

`sleep N` asks vfs to wait. The shell holds no worker while it waits. A wait that would run past the line's deadline ends there, and the line ends with status 124 and a `timeout` error. The stages of a pipeline wait together, so `sleep 2 | sleep 2` takes two seconds, as in bash. `timeout N COMMAND` bounds what the command and everything it starts wait — a `sleep` inside it or a tool or script started through `exec` stops at `N` seconds, and `timeout` exits 124. It never bounds another stage of the same pipeline. A builtin's verb calls are bounded by the line's deadline, not by `N`. `timeout` exits 125 for its own misuse, 127 when the command is not found, and 126 when the command cannot be run. `timeout -v` prints GNU's `sending signal TERM to command ‘X’` when `N` passes, naming the signal `-s` gave. A signal Linux does not know is refused with GNU's `invalid signal` and status 125, before the command runs; with `-s KILL` or `--preserve-status`, `timeout` exits 128 and the signal's number.

`whoami` prints the principal the line runs as. `hostname` prints `vfs`. `uname` prints `vfs` for the kernel name, the node name and the operating system, `wasm32` for the machine, `shell` for the kernel version, and the shell's version for the release. None names the server.

### `xargs`, `stat`, `file` and `tree`

`xargs` splits its input into arguments and runs one command for each batch. The command is a builtin, a program, or a runnable file on `PATH` (or at a slash path), never a function, and its arguments are never read as shell text. It serves `-n`, `-I`, `-0`, `-d`, `-r`, `-t` and `-P`. `-P` is accepted and the commands run one at a time. Each command reads empty input. With `-I`, each line is one item, read with the same quotes as the blank split. The status is 123 when a command failed, 124 when one exited 255, 126 when the command cannot be run, and 127 when the command is not found. `xargs` reads all of its input before it runs the first command. An unmatched quote prints GNU's words; the items before it still run, and the status is 1.

`stat -c` serves `%n`, `%N`, `%s`, `%F`, `%A`, `%a` and `%%`. `%N` quotes a name only where a shell would read it otherwise, as coreutils does. The kind and the size come from vfs. `%A` is the mode `ls -l` prints, and `%a` its octal digits, such as `666` for a file the caller may read and write. `%y` and `%Y` print the time the file last changed, as `-nt` reads it, and `-` and `0` where vfs keeps none, as GNU prints a birth time it does not know. No other time and no owner is carried, so `%x`, `%z`, `%U` and the other sequences are refused. `file` names a directory, an empty file, ASCII or UTF-8 text, or `data`. `tree` draws directories in name order, with `-a`, `-d`, `-L`, `-I`, `-P` and `--noreport`; a root that is missing prints `  [error opening dir]` and makes the status 2, as `tree` does.

### `chmod` and `test -x`

A file keeps one mode bit, the executable bit. `chmod` sets and clears it, one call of the verb `chmod` for each operand, as the caller. It takes every form GNU's `chmod` takes: an octal mode such as `755` or `+100`, and symbolic modes such as `+x`, `-x`, `u+x`, `a=rx`, `go+x`, `u=g`, `+X` and comma lists of them. The new bit is the owner's execute bit of the mode GNU would compute from `755` when the file has the bit and from `644` when it does not, with the umask at `022`. A mode that changes only read, write, group, other, setuid, setgid or sticky bits leaves the bit as it was, succeeds, and asks one `stat` instead. Who may read or write a file is decided by grants, not by bits, so `chmod 000 f` leaves `f` readable to whoever could read it.

`chmod -f`, `--silent` and `--quiet` silence the message for each file and still exit 1 when one failed. `-R`, `-c`, `-v`, `--reference`, `--preserve-root` and `--no-preserve-root` print `option '-R' is not supported`, with their own spelling, and exit 1. A missing file prints `cannot access`; a file the caller may not change prints `Operation not permitted`; a mount whose storage keeps no bit prints `Operation not supported`. A directory operand succeeds and changes nothing. A mode written as an option, such as `chmod -x f`, is the mode, as with GNU; GNU's warning when the umask kept such a mode from applying in full is never printed.

`test -x`, `[ -x ]` and `[[ -x ]]` are true for a file with the bit and for any directory. A caller who may only list a file sees no bit, so `test -x` is false for it.

### Modes

A mode is shown from what the caller may do at the moment of asking, never from stored bits. vfs stores no read or write bits: grants decide who may read and write. So the three triplets of a mode are always the same, as on a mount with no permission bits, and two callers may see different modes for one file.

| Letter | On a file | On a directory |
|---|---|---|
| `r` | a `read` of it by the caller would pass | always: the caller may list it |
| `w` | an overwrite by the caller would pass: `contribute`, or the caller owns it | a fresh name directly beneath it may be created: `add` there, never by owning the directory |
| `x` | the file carries the executable bit; on a tool under `/bin` or `/mcp/<server>/tools`, the caller holds `read` and may run it | always: who may list a directory may enter it |

`w` is never shown on a read-only mount, a mount that masks `write`, a path a permission map keeps read-only, or anything under a router view (such as `/trash`). An append needs only `add`, so `>>` can work on a file shown without `w`. A file the caller may only list is shown `----------`, and such a directory `dr-xr-xr-x`. One gap is known: a posture or a permission-map rule that closes a single name beneath a directory is not seen, so the directory shows `w` and a create at that one name is refused.

`test -r`, `test -w`, `[ -r ]`, `[ -w ]`, `[[ -r ]]` and `[[ -w ]]` answer the same `r` and `w` from one `stat`. `-O` and `-G` are true for anything that exists, for now.

`-nt` and `-ot` compare the time each file last changed, its `updated_at` from a `stat` as the caller, to the microsecond. Equal times are neither newer nor older. A file that exists is newer than one that does not, as in bash, and two files that do not exist are neither.

### `grep -r` and `find`

vfs serves `grep -r` and `find` from its indexed verbs, so a search of a large tree costs one call, not one call per file.

- `grep -r` is one `stat` of the paths it names and one call of `grep`. It is served with the options `-E`, `-F`, `-G`, `-n`, `-l`, `-L`, `-c`, `-h`, `-H`, `-s`, `-q`, `-e`, `-R`, `-v`, `-w`, `-x`, `-m`, and the context lines of `-A`, `-B`, `-C` and `-NUM`, their long forms, and `--include` and `--exclude`. A count is served written in digits, and `-m` above 0. A context line prints with `-` where a matching line has `:`, and `--` stands between groups that do not touch. `-w` is served for a plain word, whose first and last characters are a letter, a digit or `_`. `-i` is served for a pattern of ASCII that holds no `i`, no `k` and no bracket, since GNU folds `i` with the dotless `ı` and the indexed `grep` does not, and the indexed `grep` folds `k` with the Kelvin sign and GNU does not. `-c` and `-L` over a directory add one call of `glob`, to list the files that hold no match.
- `grep` with `--files-from=FILE` reads more paths from a list, by the rules under [Steps](#steps). The option implies `-r`, for the listed paths and for the paths typed beside them. It is read only in the served forms, and only written with `=`.
- `find` is one `stat` and one call of `glob` for each place it starts from. It is served with `-name`, `-iname`, `-path`, `-ipath`, `-wholename`, `-type f`, `-type d`, `-maxdepth`, `-mindepth`, `-true` and `-print`, joined by `-a`.

Any other form runs as the shell's own `grep` or `find`, which reads the tree with one `read`, `ls` or `stat` for each entry. That includes `grep`'s `-o`, `-b`, `-Z`, `-m 0` and `-w` of a pattern that is not a plain word, `find`'s `-o`, `!`, `-prune`, `-quit`, `-depth`, `-size` and `-newer` (each of which asks one `stat` of every entry visited, directories included; `-newer` reads each entry's `updated_at`, and an entry with none is newer than nothing), and a pattern construct the two matchers read differently, such as `\<`, `\w` or `[[:alpha:]]`. Either way the output is what the shell's own `grep` or `find` prints, in its order. Only the cost differs. A test or action of GNU's `find` that the shell does not serve, such as `-exec`, `-delete`, `-mtime` or `-printf`, prints `predicate '-X' is not supported` and exits 1 before it reads anything; for `-exec`, `-execdir`, `-ok`, `-okdir` and `-delete` it adds what to type instead, a pipe to `xargs -0` or to `while read`. `grep --help` prints one manual, the library's, and says in one paragraph which forms of `--include`, `--exclude` and `--files-from` only vfs serves; `grep --help` and `find -help` are answered by the shell's own program, which calls no verb. The shell's own `grep` knows no `--include` or `--exclude`, so a form of those that is not served ends in `option '--include=GLOB' is not supported`, as when a `--include` follows an `--exclude`.

The shell's own `grep` reads no list. A form that is not served and names `--files-from` prints which forms take a list and exits 2. Give such a form its files as operands: `grep -w refund $(search refund)`. A served `grep` that has read a list is never handed to the shell's own program. When its verb cannot answer for every path, it prints the matches it found, then each reason on standard error, and exits 2. With a list, `--include` and `--exclude` need every listed path to be a directory. `-c` with `--include` or `--exclude` is not served, with a list or without one, and ends in `is not supported`.

A search of a tree runs in one of three ways, and each has a limit on the work of one line, never on the tree:

| Way | Which lines | Limit |
|---|---|---|
| From the index | a pattern with a run of 3 characters the index can look up | none: an answer the verb cut short prints what it holds, says so in one line, and exits 2 |
| A scan of every file | a pattern with no such run, and `-v` | the roots hold at most 25,000 files, counted first by one `glob` |
| A walk by the shell's own program | the forms above that are not served | the roots hold at most 1,000 entries, counted the same way |

Over its limit a line is refused before it reads anything, in one line that says what to type instead, such as `grep: -o is not served from the index, and /docs holds more than 1,000 entries; name a smaller directory, or use -n to print the matching lines`; `grep` exits 2 and `find` 1. `-c` and `-L` over a directory print a line for each file beneath it, so they too stop at 25,000 files. The count is one page of `glob` whose limit stops just past the bound, so it costs the same whatever the directory holds. It is made as the caller, so a caller who sees part of a directory is counted on that part. A count that fails or is cut short refuses the line with the verb's words: `grep: could not count the files beneath ROOT: ...; name a smaller directory`. A misuse, and a line that names no directory, is never counted.

A served `grep -r` differs from GNU grep in four cases. No verb can tell the first two apart without reading every file:

| Case | GNU grep | A served `grep -r` |
|---|---|---|
| A file the caller may list but not read | prints `Permission denied` and exits 2 | leaves the file out, and `-c` counts it 0 |
| A body stored as bytes, not as text | matches its raw bytes and prints `Binary file ... matches` | never matches it |
| `-i` over text that holds the Kelvin sign `K` or the dotless `ı` | folds `ı` with `i`, and not `K` with `k` | folds `K` with `k`, and not `ı` with `i` |
| `-w` with a combining mark or a digit such as `²` beside the match | the mark and `²` end a word | a combining mark is part of a word and `²` ends one, as Unicode's `\w` has it; the shell's own `grep` has it the other way round |

A file the shell writes is stored as text when it is UTF-8. So the second case meets only bodies a caller wrote as bytes.

### The verbs with no Unix name

vfs runs these builtins itself. Each is one call of its verb, as the caller. Each takes its options as GNU tools do, prints its manual with `--help` and the shell's version with `--version`. A misuse prints its reason and a usage line, and exits 2. A refusal prints `name: path: reason`, and exits 1.

| Builtin | What it prints |
|---|---|
| `glob [-t f\|d] [-n MAX] [--files-from=FILE] PATTERN [PATH...]` | The matching paths, one a line, in path order. A trash entry comes right after the live row at its own path. |
| `search [-n LIMIT] [--files-from=FILE] QUERY [PATH...]` | The paths `search` ranks first, best first. With no `PATH`, the manuals of the tools the caller may read are ranked beside the files, and a tool's line is its path, such as `/bin/wc`. |
| `traverse [-e] [-m] [-d DEPTH\|all] [-t TYPE]... [-T TYPE]... [-n LIMIT] [--files-from=FILE] METHOD [START...]` | The nodes the walk reaches, nearest first; with `-e`, `SOURCE`, `TYPE` and `TARGET` for each edge, separated by tabs. |
| `grants PATH` | `PATH`, `PRINCIPAL` and `LEVEL` for each grant that decides access at `PATH`, separated by tabs. |
| `grant PATH PRINCIPAL LEVEL`, `revoke PATH PRINCIPAL` | Nothing, when the grant is given or removed. |
| `edit [-a] PATH OLD NEW` | Nothing, when the edit applies. `-a` replaces every `OLD`. |
| `mkedge -t TYPE SOURCE TARGET`, `rmedge -t TYPE SOURCE TARGET` | Nothing, when the edge is made or removed. |
| `skills [-n MAX] [--files-from=FILE] [PATH...]` | Each [skill](skill-format.md) the caller may read beneath each `PATH`, or every mount: the skill's directory, a tab, and its description on one line, in path order beneath each `PATH`. |
| `skills --check [--files-from=FILE] PATH...` | For each `PATH`, a `SKILL.md` or a directory that holds one, in the order given: `MANIFEST: ok`, or one line `MANIFEST: FIELD: WORDS` for each rule the manifest breaks. |

`glob`, `search` and `traverse` print absolute paths, and exit 0 when they print something, 1 when they find nothing and 2 on trouble, as `grep` does.

`skills` is the one of these that is more than one call: it asks `glob` for the files named `SKILL.md` a hundred at a time, beneath one `PATH` a call, and reads the first 8,192 bytes of each with one `read`, both as the caller. A file the caller may see and not read is left out, as is one that is no skill, one stored as bytes, and anything beneath `/tmp` or a view of the root, and none of them is mentioned. It exits 0 when it prints a skill, 1 when it prints none and 2 on trouble. `skills --check` exits 0 when every `PATH` is `ok`, 1 when any has a fault, and 2 on trouble, which outranks a fault. [The format of a skill](skill-format.md) lists every line the check prints.

A warning the verb returned is printed on standard error once, as `name: warning: reason`, and kept on the result: that binaries in scope are still pending a rendering, for one. It does not change the exit status, since the rows printed are the verb's answer.

`trav` is a short name for `traverse`: it runs `traverse`, as the caller, and names no verb of its own. A function named `trav` runs in its place.

### Steps

A line finds things in steps. Each step prints paths, one a line, and the next step reads them when it is told to, with `--files-from=-`. A step never reads a list it was not told to read.

```bash
grep -rlF 'TODO(security)' /repo |
  search 'token expiry' --files-from=-
search -n 5 'session design' /docs |
  traverse inbound --files-from=-
search 'refund policy' /docs |
  grep -n '30 days' --files-from=-
glob -t d migrations |
  grep -l 'DROP TABLE' --files-from=-
```

`glob`, `search`, `traverse` and `grep` take the option. `--files-from=-` reads the list from standard input, and `--files-from=FILE` reads it from a file of the file system, as the caller. These rules hold for all four:

| Rule | What it means |
|---|---|
| A list is lines | Each line is one path. Text after the first tab of a line is ignored, an empty line is skipped, and a path named twice counts once. A relative path is read from the directory the program runs in. |
| A listed path counts as a typed one | For `glob`, `search` and `grep` it is a place to look: a file is that file, and a directory is everything beneath it. For `traverse` it is a start. Paths typed on the line come first, then the list. |
| An empty list finds nothing | The program calls no verb, prints nothing and exits 1. A step never looks at every mount because the step before it found nothing. |
| A path that is not there is reported | The program prints `name: path: No such file or directory` on standard error, answers for the other paths, and exits 2. A path the file system cannot hold, such as one with a control character, is reported the same way with its reason, and by `grep` as `No such file or directory`. A path beneath a directory the caller cannot see is reported once, by that directory. This holds for a typed path too. |
| An answer cut short says so | A verb that stops at a budget before its answer is whole returns the rows it has. The program prints them, then `name: the answer is incomplete:` and the verb's words for what would shrink the work. It never prints a part as the whole. `glob` and `grep` then exit 2, since their answer is meant to be every match. `search` exits 2 when it stopped at its time budget. A `search` that reached one of its recall budgets, as it does while many files are written and not yet indexed, prints the line and exits 0 when it printed a path, and 2 when it printed none, since an answer cut short cannot say that nothing is there. This holds without a list too. `traverse` says nothing when its own `-n` cut the walk. |
| A pipe nobody asked for is refused | `glob`, `search` and `traverse` refuse a pipe or a redirected input they were not told to read. They print `name: standard input was not read; add --files-from=- to read paths from it`, call no verb and exit 2. |
| A list is at most 16 MiB | A longer list ends the program with `name: the list of paths is larger than 16 MiB; narrow the step before it` and status 2. That is about 280,000 paths of 60 bytes. |

`grep` prints in the order of its list, so a ranking survives a `grep` step. `glob` prints its paths sorted, `search` best first and `traverse` nearest first, with or without a list.

The refusal of a pipe is for a program that is itself a stage of a pipeline after the first, or that carries its own redirection of standard input. A finding program inside `{ }`, `( )`, a loop or a function is not told that its input is a pipe. It is never refused, and it reads that input only when it is given `--files-from=-`. So a loop that reads lines keeps every line:

```bash
grep -rl refund /docs | while read f; do
  search -n 1 policy "$f"
done
```

An input from `/dev/null`, a closed input and an input opened only for writing are not pipes. `grep` is never refused, since its standard input is text to search.

**A list is read whole, and a step with a list is one call of its verb.** One ranking and one walk need every path at once, so a list is never split into several runs. A program that splits a long list, as `xargs` does on other systems, would rank each part alone. A served `grep` adds its one `stat`, and a `traverse` adds one `stat` when a start is not among the nodes it reached. On a database the verb reads the listed paths 200 to a statement, so a list of 10,000 paths costs about 50 statements for each table the verb reads, never one for each path.

**A long list over a large store is slow, and says so when it is cut short.** Each of those statements of `search` and `grep` reads past every text file of the store, so the time of a step grows with the length of its list times the size of the store. Measured on SQLite on a laptop, 1,000 listed files took about 1 second over a store of 6,000 files and about 3 seconds over 30,000, and 6,000 listed files over 60,000 passed the verb's time budget of 10 seconds. A step that reaches the budget prints what it found and this line, and exits 2:

```text
search: the answer is incomplete: at the wall-time budget; narrow the query, add globs or ext filters, or scope with paths
```

A listed `glob` slows with the store too: 1,000 listed files took 0.4 seconds over 6,000 files and 2.6 seconds over 60,000. `glob`'s time budget covers matching its pattern, not reading the rows, so a listed `glob` whose rows take long to read runs to the line's deadline, which ends the line with status 124.

To shorten a step, hand it fewer paths, or name a directory in place of the files beneath it: a directory is one path, however many files it holds. A list of 64 KiB or more is split and checked off the event loop, so a long list does not stall the process's other callers while it is read.

### `cp`, `mv`, `rm` and `sed`

`cp` and `mv` overwrite an existing destination file by default — keeping the displaced file restorable in version history (`cp`) or the trash (`mv`) — unless `-n` (`--no-clobber`) is given; the last of `-n` and `-f` (`--force`) wins. A file `cp` crosses mount boundaries as a verified read and write; `mv` and `cp -r` across mounts exit 1 with `Invalid cross-device link`.

`rm` moves files and directories to the unified `/trash` view rather than destroying them: `ls /trash` lists deleted entries across every mount under `/trash/<path>`, and an `rm` is undone from there with `restore`. `rm` refuses an empty operand as a missing file, and an operand whose last component is `.` or `..` with `refusing to remove '.' or '..' directory`, before it looks anything up, as GNU rm does; with `-f` the empty operand is silent, and the `.` and `..` refusals are not. So `X=; rm -rf "$X"` removes nothing. `-i` asks before each removal and `-I` once, for more than three operands or any recursion; the question goes to standard error and the answer is one line of standard input, yes when it begins with `y` or `Y`. The last of `-f`, `-i` and `-I` wins. `rm -ri` removes each entry alone, deepest first, so a directory that still holds a kept child, or one that arrived meanwhile, fails `Directory not empty` and survives; when descent into a directory is declined, no directory above it is asked about.

`rm -r /`, and `//` or `///`, prints GNU's `it is dangerous to operate recursively on '/'` and its `--no-preserve-root` line, exits 1 and removes nothing; `--no-preserve-root` itself is not served. A lookup that fails for any reason but absence is never read as absence: `rm` and `rm -f` print `cannot remove` with the reason, exit 1 and remove nothing. A recursive removal whose host refused part of the tree, or that could not list or look at an entry beneath it, prints `cannot remove` for that entry and exits 1.

`cp` and `mv` check their operands before they ask for any transfer, in GNU's words. An empty source is `cannot stat '': No such file or directory`, and an empty destination never names the working directory. `mv` of `.`, `..`, the root or a path ending in `/.` or `/..` is `Device or resource busy`. A directory is never moved or copied into its own subtree. `-t DIR` and `--target-directory=DIR` need `DIR` to be a directory, even for one source, and refuse with `target directory 'DIR': Not a directory` or `No such file or directory` before anything is sent; an empty `DIR` is not found. A destination ending in `/` must be a directory too: `cp a b/` with `b` a file prints `cannot stat 'b/': Not a directory`, and with `b` missing `cp` and `mv` refuse with `Not a directory`, keeping both files. A lookup of a destination or of what stands at the target that fails for any reason but absence is refused with `cannot stat` and the reason, so `-n` and `-i` are never passed over; a directory at the target that cannot be listed is refused with `cannot overwrite` and the reason. A directory never replaces a file, a file never replaces a directory, and a moved directory replaces only an empty one; `mv -n` skips such a target quietly, as does `mv -n` onto an empty name; `cp -n` skips a file whose target is a directory and refuses a directory whose target is a file, as GNU 9.12 does. `cp -i` and `mv -i` ask `overwrite 'b'?` on standard error before they replace a target that exists; `cp -ri` onto a directory that exists merges into it, asking only about each file that exists there, as GNU does, while `mv -i` asks about the directory itself; and read the answer as `rm -i` does; a declined or unanswered question keeps the target and exits 1. The last of `-i` and `-n` wins, and for `mv` the last of `-f`, `-i` and `-n`; `cp -f` does not cancel `-i`. A file copied or moved onto a file that exists replaces it, as bash does. The `copy` and `move` verbs never replace, so the shell reads the source and writes it over the target as the caller, bytes as bytes and text as text: the target keeps its identity and gains a version, `cp` leaves its executable bit as it was and `mv` gives it the source's. `mv` onto a file that exists is that write and then a `delete` of the source, two calls and not one atomic step: when the delete is refused, both files stand, the target already replaced, and `mv` reports the reason and exits 1; a spent `verb_calls` budget between the two ends the line first, with both files standing. Only a target the shell looked at and found a file is replaced: a target that appears after that look, under `-n`, a declined `-i` or a plain `cp`, is kept, and the line prints `File exists` and exits 1. Each of those calls counts against the line's `verb_calls` budget and is judged against the caller's rights, so a caller who may not write the target or delete the source is refused as by any other verb. A directory copied or moved onto a directory that exists is refused whole with `File exists`, where GNU merges. Two differences from GNU are deliberate. `cp -r d ''` copies nothing and exits 1, where GNU copies `d`'s entries into the working directory. `cp -r d d/sub` copies nothing, where GNU copies `d` into `d/sub` until it meets the copy; both print `cannot copy a directory, 'd', into itself, 'd/sub'` and exit 1.

`sed --sandbox` refuses `e`, `r`, `R`, `w`, `W` and the `w` and `e` flags of `s` when the script compiles, before any file is read or written. It applies to the whole script wherever the option stands, where GNU sed exempts an `-e` that comes before it. `sed -i` replaces a file only when its edit ends at its last line or at `q` or `Q`; a fault discards the edit and leaves the file as it was. A refused backup or replacement stops that edit and every later one, with status 4.

### Other names

`awk`, `bun`, `jq`, `node`, `perl`, `python3`, `rg`, `sqlite3` and 21 more names are programs, each there when the host downloaded it: [The Programs a Line Can Run](programs.md) lists them. Where one is not there, its name answers as any unknown name does. `rg` reads a pipe only where `-` is its path, as in `cat log | rg x -`, and it reads every file beneath its folder, where `grep -r` reads the index.

`curl` and `wget` are refused outright before `PATH` is searched. Every other bare name that is no keyword, function, or builtin is looked up on `PATH` first, so a registered tool, a program the host downloaded or a script on `PATH` runs under that name; only when nothing is found does vfs answer with a hint from the table below:

| Name | What happens |
|---|---|
| `curl`, `wget` | Refused before lookup, exit 126: the line prints that network access is not available. |
| `git`, `sudo` | Exit 127 on a miss, `command not found`, and a hint at what does the work here. |
| Host tools: `uv`, `cargo`, `npm`, `npx`, `pip`, `make`, `gh`, `docker`, `psql`, `ssh`, `ps`, `top`, `su`, `chown`, `mount`, `id`, `clear`, and others of their kind | Exit 127 on a miss, `command not found`, and a hint that says why the program has no place inside a line. |
| `destroy`, `set_posture`, `add_member`, `remove_member`, `add_mount`, `remove_mount`, `update_mount`, `install_extensions` | Exit 127 on a miss, `command not found`, with the hint that the name is a developer's verb, left off the tools a line is given. |
| `scrub` | Exit 127 on a miss: storage maintenance is not done inside a shell line. |
| any other name | Exit 127, `command not found`. |

Each miss with a hint also leaves one `vfs.unrecognized` warning on the result, naming the program, so a caller can tell a program vfs does not run from a typo. A function of the same name runs in its place.

## A Tool's Options

When a [tool](glossary.md#tool) with a JSON Schema is called with words through `exec`, one table binds its options, positional operands, and connected input into the JSON argument object before strict validation and policies run. Every property answers to `--<exact-name>` and its lowercase hyphenated alias when uncontested (`--name value` or `--name=value`; `--` ends options; no one-letter options). `--help` as the first word prints the manual; `--json <object>` and `--json -` bypass word binding. Before choosing a row (for a property and for an array's `items`), a sole `null` alternative is set aside and one local `$ref` is followed, then rows are tried in order — enum or const, base64 string, then the table below:

| The property | The words and the value |
|---|---|
| a string | the word as it is, the empty word of `--x=` included; or `@path` (`@@` for literal `@`) as an option value |
| a base64 string | the word, which must be canonical base64; or `@path` as an option value |
| an integer | a decimal integer by JSON's grammar; kept exact |
| a number | a number by JSON's grammar; a whole spelling stays an integer; `NaN`, infinities, and overflows are refused |
| a boolean | `--x` is true, `--no-x` is false, `--x=true` and `--x=false`; a bare `true` or `false` directly after a boolean option is refused, naming `--x=false` and `--no-x` |
| an enum or a const | the member the word spells, by that member's type; a string member wins any tie |
| an array of scalars | each repeat of the option adds one item by the item's row, in order; a comma is data |
| any other array | each repeat of the option adds one item, written as one JSON value |
| an object, a model, a union of several types, or no type | one JSON value; a union takes the JSON value only where its JSON type matches an arm, and otherwise, where there is a string arm, the word itself |

## Running a Stored Script

`exec` runs a stored file as the caller, in a new shell or by the program its first line names, whenever the file's [mount](glossary.md#mount) serves `read`, does not mask `exec`, and its storage does not declare `exec` of its own. Running a stored file needs `read` at the path and the file's [executable bit](glossary.md#executable-bit): without the bit `exec` answers `permission_denied` with exit status 126; a missing path or one below `list` answers `not_found` (127); a path at `list` answers `permission_denied` (126); an unnamed caller below `read` answers `unauthenticated` (126); and a directory answers `wrong_kind` (126).

```python
await fs.write(
    path="/count.sh",
    content='#!/bin/bash\nls "$1" | wc -l\n',
    executable=True,
    authority=ann,
)
run = await fs.exec("/count.sh", ["/"], authority=ann)
```

Each script starts a fresh shell with `$0` set to the script's full path and `$1` onward set to `args`, in `cwd` (which is not checked to exist beforehand), with `stdin` (both `None` and `b""` give empty input), and with `env` (`None` gives a line's default environment; a mapping gives exactly those variables with `PWD` set to `cwd`, plus `TMPDIR` through a session unless the mapping names one; `HOME` is always the caller's home, or `/` for a caller with none). A stored file has no schema, so passing `arguments={...}` is refused as `invalid` (status 2). Words and an environment whose names and values together hold more than 64 MiB in UTF-8, the bound a tool's input has, are refused as `budget_exhausted` (status 137) before the file is read or a shell starts. A script never runs as the system actor, and never reads or changes a session's stored shell state. Through a [session](glossary.md#session), the kernel's read of the script and every verb the script calls pass the session's guard, so what the script reads is remembered and what it changes is held and filed under the handle's turn.

A script is parsed whole before any of it runs, so a syntax error changes nothing and answers `invalid.syntax` (status 2). Every diagnostic the shell prints for a script begins with the script's path (such as `/work/s.sh: line 3: ...`), where a `cli` line's diagnostics begin with `bash:`. A refused construct (`source`, `exec`, and the rest) answers `unsupported` (126), a parse or runtime budget answers `budget_exhausted` (137), and nested `exec` calls are bounded by `hop_budget` (137) without spending hops from the script's own verbs.

Before a machine starts, the kernel checks the executable bit, the `source_bytes` budget, and the file's kind. A body stored as bytes is read with a second bounded `read` and runs if it is valid UTF-8 with no NUL byte; binaries and WebAssembly modules answer `wrong_kind` (126). One leading UTF-8 byte-order mark is dropped before reading a `#!` line. A file with no `#!` line runs in the shell. A `#!` line has one of three outcomes: the shell runs the file, [a program's word](programs.md#a-script-that-names-its-program) runs it, or the answer is `wrong_kind` (126).

For the shell, the line must name a path starting with `/` whose last segment is `bash` or `sh`, or whose last segment is `env` followed by the single word `bash` or `sh`, with optional spaces or tabs and no further words (`#!/bin/sh` runs in the same bash shell). Any argument after the shell name (such as `#!/bin/bash -e` or `#!/usr/bin/env -S bash -e`) is refused with `wrong_kind` (126) telling the caller to use `set` on the next line.

For a program, the line names one of the [words a line can run](programs.md#the-words) by a path, with one option (`#!/usr/bin/awk -f`) or none (`#!/usr/bin/perl`), or by `env` and the name alone (`#!/usr/bin/env python3`). No shell starts. The word runs as one more `exec` of its entry in `/bin`, with the option, the script's full path and `args`, so the caller needs `read` at that entry too. A line that gives `env` more than the name, a line longer than 253 bytes, any other interpreter, and a trailing carriage return, or another trailing blank that is no space or tab, are each refused with `wrong_kind` (126).

A policy on `ExecStep` is shown the path and the words and not the text, which is read after the policy answers; a policy that must judge the text judges each step the script makes, whose `via` holds it.

## Command Lookup and Running Files

In a line, a command word is resolved in strict order:

1. A shell keyword (`if`, `while`, `[[`, and the rest).
2. A shell function defined in the line.
3. A builtin of bash, a builtin of the shell's library, or a builtin the host resolves (`grep`, `find`, `search`, `curl`, `wget`, and the rest). A file never takes the place of a builtin, whatever `PATH` holds.
4. A runnable file (a regular file carrying the executable bit that the caller may read): at that path directly when the word holds a slash (`./deploy.sh`, `/work/s.sh`), or in each directory of `PATH` from left to right for a bare word.

The default `PATH` is `/bin`, the directory that lists vfs's own words and the host's registered tools. Connected MCP servers' tools live under `/mcp/<server>/tools` and are not on the default `PATH`: run one by full path (`/mcp/maps/tools/geocode --query paris`) or add `/mcp/<server>/tools` to `PATH`. `command -p` always searches `/bin` even if the line changed `PATH`. An empty `PATH`, an unset `PATH`, or an empty component in `PATH` searches the working directory. When a file is found, it is started by one call of `exec` as the line's caller; `$0` of a script started this way is its full path. A command started by `xargs`, `env`, or `timeout` resolves the same way, and `timeout N CMD` cancels the `exec` call at `N` seconds with status 124.

Nothing found on `PATH` is remembered between commands: every use looks the word up fresh with one `stat` of the candidates (one per candidate for an anonymous caller), so a revoked grant takes effect immediately. The candidates count against the bytes the shell holds until their lookup is answered, so a `PATH` and a name long enough to pass that budget end the line with status 137 before anything is asked. A hidden file answers exactly as an absent one. A command the lookup answered but cannot run (nothing found, a directory, a file without the bit, a tool the caller may only list) prints bash's line, exits 127 or 126, and leaves no warning, since no verb failed. A lookup vfs refused, and an `exec` call refused or failed, leave that call's error as a warning, such as a policy's denial. `type`, `command -v`, `command -V`, `which`, and `hash` report the same runnable file a command would run:

- `type name` prints `name is /path/to/name`, `type -t name` prints `file`, `type -p name` and `type -P name` print the path, and `type -a name` prints every way `name` runs, then each runnable file once in `PATH` order.
- `command -v name` prints the path and `command -V name` prints `name is /path/to/name`.
- `which name` prints the runnable file path and prints nothing (status 1) for keywords and functions; for a word vfs ships or a builtin of bash it prints `/bin/name`.
- `hash` remembers nothing: `hash` alone prints `hash: hash table empty`, `hash name` checks `PATH` quietly (passing over functions and builtins), `hash -t name` prints the current path, and `hash -r` succeeds with no effect.

A lookup that could not finish is not a miss. When the `stat` of the candidates is refused whole, as by a policy, or a storage on `PATH` could not answer, each of these commands prints `NAME: WORD: REASON` on standard error in every form, for example `type: deploy.sh: Permission denied`, never `not found`. Its status is what a miss gives, 1 for one word, and the refusal is kept as a warning of the line.

Standard input is handed to a tool or stored script only when it is directly connected to that command — a pipeline's stage after the first (`printf x | ./s.sh`) or the command's own redirection (`./s.sh < /dev/stdin`). A command whose input is not directly connected receives no input (`stdin=None`), so a script inside a `while read` loop, a function, a `{ ...; }` group, or a `( ... )` subshell does not drain the enclosing pipe unless it redirects `< /dev/stdin` itself. Gathered input is capped at 16 MiB (status 137, `vfs.budget_exhausted`). Output from an `exec` call arrives as raw bytes in write order once the command finishes, not streamed while it runs, so `./slow.sh | head -1` waits for `./slow.sh` to end. When a connected MCP server's tool returns an image, audio, or binary resource block, standard output carries one line for it: `[<media_type>, <N> bytes, saved in <path>]` through a session on a root with session folders (and a `SavedBlock` in `Run.saved`), or `[<media_type>, <N> bytes, not kept: this call has no session folder]` when the call has no session folder.

`bash FILE [WORD...]` and `sh FILE [WORD...]` are builtins that run a readable file in a new shell at `read` alone, with no executable bit required, no `#!` line consulted, and no `exec` call (`$0` is `FILE` as typed). `FILE` is resolved from the working directory and `PATH` is not searched. Every other form (`bash -c TEXT`, `bash -s`, any option before `FILE`, or `bash` with no file) is refused with status 2 and a line naming what to type instead.

To install a script for use by name in a line, write the file, set its executable bit with `chmod +x`, and add its directory to `PATH`:

```bash
chmod +x /work/bin/deploy
PATH=/work/bin:$PATH
type deploy
deploy staging
```

## Exit Statuses

| Status | Meaning |
|---|---|
| 0 | The last command succeeded. |
| 1 to 125 | The last command's own status. |
| 2 | The line did not parse, or it holds a refused word. |
| 126 | vfs knows the name and will not run it. |
| 127 | A command was not found. |
| 124 | The line's deadline passed. |
| 130 | The line was cancelled. |
| 137 | A budget ended the line. |

The deadline bounds the whole call, not only the interpreter's own work: the wait for a turn among the router's running lines, the wait for a worker, each slice, and each verb the line calls. A line whose deadline has passed before it starts runs nothing. Once it passes, no further request is sent, and a verb still running is cancelled. The verb's storage settles that cancel before the call returns, so a database's cleanup can make the call return a little after the deadline. A write that committed before the stop stays committed, and the line still ends with status 124. A budget, a cancel or a fault that ends one job of the line ends the whole line, a job started with `&` included: nothing the line would do after it is asked of storage.

## Budgets

A line runs under budgets. A host sets them for every line on its router at construction, `AsyncVirtualFileSystem(shell_budgets={"verb_calls": 2_000})`, higher or lower than these defaults; a budget it leaves out keeps its default. A `cli` call may lower any of them but the module's memory and the two budgets of programs for one line, `fs.cli(line, limits={"verb_calls": 100})`, and never raise one: any other name, a value that is no plain integer, or a value above the host's fails the call as `invalid` with status 2 and runs nothing. Four budgets are the host's alone: the module's memory; `lines`, how many lines its router runs at once; `program_memory_bytes`, the memory of one run of a program such as Python or `jq`; and `program_runs`, how many programs its router runs at once. A **line turn** is the right to be one of them: a line holds one from its start to its end. A line that finds none free waits for one, first come first served, holding no worker and no memory and sending nothing; the wait counts against its deadline, never its instructions or its verb calls, and a line whose deadline passes while it waits ends with status 124 having done nothing. A `cli` call that names any of the four is `invalid`. A host that sets `lines` or `program_runs` below 1, or `program_memory_bytes` to 0 or above 4 GiB, is refused with `ValueError`. The lines of every router in a process run on one pool of their own, as wide as the machine has cores, so a line never delays a verb but only other lines. The line turns belong to one file system object, and another object has its own. A line that a router's verb or a program runs from inside a line runs on the turn of the line it is in. A script the line starts, by its path or as `bash FILE`, has the line's ceilings and a count of its own; it does not draw on what the line has left. Under a `verb_calls` of 100, two scripts may send 100 requests each. The deadline and `hop_budget`, how deep one script may start another, bound the line with all it starts. A budget spent while the line runs ends it with status 137; one spent before it starts (instructions, tokens, depth, source text, the bytes the shell holds) fails it with status 2. `vfs.shell.run_line` takes each of them, lower or higher. The shell is for an agent's lines, not for bulk work: a loop over ten thousand files is ten thousand verb calls, where the batch verbs (`write` with many entries, `copy` and `move` with many pairs) do the same work in one call.

A line may run a [tool](glossary.md#tool), and a tool may run a line. A line keeps its line turn while it waits for the tool, and a plain tool keeps its [tool place](../how-to/give-an-agent-a-tool.md#how-many-tools-run-at-once) while it waits for the line. So that neither ends up waiting for the other, **each call of a plain tool has one line turn of its own**, which nobody else can take. The lines the tool starts run on the shared line turns and on that one, whichever comes free first, and its other lines wait. A tool written with `async def` holds no tool place, so it has no line turn of its own. Its lines run on the shared ones, and where a line or a plain tool started it, on one more that belongs to that line or that plain tool. A file system therefore runs at most `lines` lines, one more for each plain tool in progress, and one more beneath each line that waits for an `async def` tool.

A line that waits for a slow tool still holds its line turn, and so does a line that waits for a program's place, the right to be one of the `program_runs`. So where many lines start slow tools or long programs, set `lines` higher, and `program_runs` with it where the host has the memory.

**The memory of the lines follows `lines` and `hop_budget` together.** `hop_budget`, which a host sets with `AsyncVirtualFileSystem(hop_budget=16)`, is how deep one script may start another. Each line, and each script beneath it, runs in a shell with memory of its own. A line stays in memory while it waits for the script it started, and a script takes no line turn. So the lines of a file system together hold at most `lines` × (`hop_budget` + 1) × the memory of one shell. One shell may hold `memory_bytes`, 64 MiB by default. At the defaults one line may hold 17 × 64 MiB, about 1.1 GiB, and the four lines a core about 4.3 GiB a core, or 17 GiB on a machine of four cores. The shell's module may take more than the bytes the shell counts, up to `module_memory_bytes`, 256 MiB, so the hard ceiling is four times those figures. A line that a tool starts on the turn beside the shared ones counts as one line more. To hold the memory down, lower `hop_budget`, `lines` or `memory_bytes`. `hop_budget` also bounds how deep tools may start one another, and how many file systems mounted in one another a call may pass through.

| Budget | Default |
|---|---|
| Source text | 1 MiB |
| Tokens | 100,000 |
| Nesting depth | 200 |
| Stages in one pipeline | 64 |
| Loop iterations in the line | 1,000,000 |
| Nested function calls | 256 |
| Compound commands and substitutions open inside one another | 1,000 |
| Bytes the shell holds at once | 64 MiB |
| Bytes written to standard output and error, which also bounds a file of saved output | 16 MiB |
| Verb calls: every request the line sends its host but a clock reading and a builtin's next output, and every verb a builtin the host runs (`find`, `grep -r`, `search`) calls, on one count; a script the line starts has a count of its own | 10,000 |
| Instructions executed (`fuel`) | 20,000,000,000, about five seconds of work |
| Memory of the module | 256 MiB |
| Wall time from the line's start to its end, its verbs and queue wait included (`deadline_ms`, host-configurable, lowerable by `cli(..., limits=...)`, minimum 1 ms) | 30,000 ms (30 s) |
| Lines one router runs at once (`lines`, set by its host only) | four a core of the machine |
| Memory of a program a line or an `exec` runs (`program_memory_bytes`, set by its host only) | 512 MiB |
| Programs one file system runs at once (`program_runs`, set by its host only) | 4 |

Moving bytes between the interpreter and vfs costs instructions too: about 270 for each byte `cat` reads, and about 1,100 for each byte `grep` searches. So under the default budget a line reads tens of megabytes, not more. A served `grep -r` moves what it matches, and a served `find` what its first `-name` matches, or every entry beneath its start when it has none; it holds all of it before the line reads the first, so `| head` does not make it stop early, as it does the shell's own `grep` or `find`. A form the shell's own `grep` or `find` runs reads every entry beneath its root, which bounds it to thousands of files a line.

The instruction count is a function of the line and its replies, and the result reports it as `fuel_used`. An arithmetic expression or a `[[ ]]` condition counts each link of a long chain, such as `1+1+1`, against the parse depth, so a chain thousands of links long is an error rather than a crash. A regular expression that cannot be matched within its own budget fails with status 2 and says so; it never answers "no match".

## How Closely It Follows Bash

The shell is tested against a corpus of 3,533 scripts, each recorded once by bash 5.3 and GNU coreutils in a pinned container image, 13 of them found by a differential fuzzer that runs generated scripts through the shell and through bash. A run compares standard output and the exit status exactly, and standard error as empty or not. 3,495 of the 3,533 pass; the other 38 are listed by name in `tests/shell/known_failures.txt`, and the corpus test fails when a listed case starts to pass or an unlisted one fails.
