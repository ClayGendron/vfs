# A builtin of the shell prints its own manual and is named a builtin

A spec, written out in full on 2026-12-06 from the draft of that day and two rulings of that day. It is not reviewed, and nothing is built. It was checked against `dev` at `57c61c88`, whose tree is the tree of this branch's base, `a8861e6e`; every `path:line` below is at that tree. It carries ruling 53 of [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), which is ruling 7 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), and with it the part of roadmap decision D64 that ruling reverses. It is one pull request: the mechanism (`type`, `command`, `builtin`, `which`, `help`, `--help` and `man`) and a manual for each of the 35 command words of the shell's own, which this spec calls the builtins of vfs. Manuals for the builtins of bash itself are cut to [a spec of their own](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md).

## The outcome wanted

`type grep` prints `grep is a shell builtin`, as bash prints for `cd`. `command -v grep` prints `grep`, and `which grep` prints nothing and exits 1, since no file holds `grep`. `grep --help`, `sort --help`, `cat --help` and `search --help` each print that command's manual and exit 0, and `help sort` and `man sort` print the same manual. `help` alone lists every builtin of the shell, one a line with the first line of its description, then the builtins of bash that have no manual here. Nothing of this calls a verb: a manual is text the shell already holds.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of the spec for `exec`). A command word is a spelling of a verb (`cat` for `read`, `grep -r` for `grep`, `search`) or a text utility of the shell (`sort`, `head`), and neither is at a path or run by a verb.
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7, ruling 53 of the write-up). A spelling of a verb and a text utility are builtins of the shell: `type grep` answers "grep is a shell builtin", as bash answers for `cd`, and the builtin's own `--help`, or `help NAME`, prints its manual. A manual file for every command word in `/.vfs/bin`, and a second served directory of manuals, were offered and not taken.

## Builds on

- **The shell machine, built on `dev`.** Its builtins of bash are the table `BUILTINS` (`crates/vfs-shell/src/machine/builtins.rs:21`) and are run by `builtins::run` (`builtins.rs:115`). A word that is no function and no builtin of bash goes to `run_program` (`crates/vfs-shell/src/machine/exec.rs:1076`, `:1094`), which runs a name of the table `sh.programs` (`crates/vfs-shell/src/machine/shell.rs:317`) in the library when its kind is `Library`, and asks the host with one `Start` request when its kind is `Host` (`crates/vfs-shell/src/machine/mod.rs:93`).
- **The library's programs, built on `dev`.** `programs::NAMES` (`crates/vfs-shell/src/programs/mod.rs:21`) holds 25 names and `programs::run` (`mod.rs:30`) runs them. Their option readers are the ones the option-reader draft lists: `getopt` in `crates/vfs-shell/src/programs/pure.rs:79`, the loops in `text.rs`, `files.rs` and `grep.rs`, and `sed`'s own.
- **The vfs host, built on `dev`.** `run_line` starts the machine with the library's names less the host's (`library_programs`, `src/vfs/shell/host.py:198`) and the host's eleven names (`PROGRAMS`, `src/vfs/shell/programs.py:760`) as `host_programs` (`host.py:252`). `_start` answers a `Start` (`host.py:561`). `grep` and `find` are host names that hand a form they do not serve back to the library (`programs.py:268`, `:483`). The nine verbs with no Unix name print `USAGE[name] + _HELP[name]` for `--help` (`programs.py:55`, `:68`, `:831`).
- **The WebAssembly wire and the native binding, built on `dev`.** The start document carries `programs` and `host_programs` (`crates/vfs-shell-wasm/src/wire.rs:68`, `:401`); the binding builds the `Config` from keyword arguments (`crates/vfs-core/src/shell_binding.rs:95`); the stub is `src/vfs/_native.pyi:85`.
- **The corpus, built on `dev`.** `tests/shell/cases/` holds bash's records; a deliberate difference keeps bash's record, gains `<name>.shell.json` and a line of `tests/shell/deltas.txt`, and `crates/vfs-shell/tests/corpus.rs:44` holds that list exact (`tests/shell/README.md`).
- **`exec`, specified and not built.** Its decision 8 has the shell find on `PATH` a command word that is no function, no builtin, no spelling of a verb and no text utility, and start it by one call of `exec`. This spec does not wait for it, and it does not search `PATH`: today no command word is at a path. When `exec` lands, `type`, `command -v` and `which` gain the file answer for what `PATH` finds, beside the builtin answer this spec gives.
- **The option-reader draft, specified and not built** ([its spec](../2026-12-04-the-shell-has-one-option-reader/spec.md)). This spec does not wait for it: it adds `--help` to each reader as that reader reads long options today. Whichever lands second carries the other's change into its readers.
- **The rest of the program table, specified and not built** ([its spec](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md)). Each name it adds to `programs::NAMES` needs a manual under decision 7, and the test of decision 15 fails until it has one. Whichever lands second writes those manuals.
- **wasiverse, ruled a core dependency on 2026-12-06** (ruling 73). Which programs stay built into the shell and which come from wasiverse, run by `exec` at a path, is not ruled. A name that moves out of `programs::NAMES` stops being a builtin under decision 1 and takes its manual with it.

## Terms

- **Builtin.** A command word the shell runs itself, at no path. Two kinds: a builtin of bash (`cd`, `echo`, the table `BUILTINS`) and a builtin of vfs (a name of `sh.programs`: a spelling of a verb or a text utility). Rulings 1 and 2 make the second kind builtins.
- **Manual.** A builtin's own text in the layout of decision 6, printed by `NAME --help`, `help NAME` and `man NAME`.

## What the code does today

Run on 2026-12-06 through `fs.cli` as a named caller on an open file system, by [the probe](probes/what_the_shell_answers_today.py) (EXECUTED; its full output was read):

| The line | Its answer |
|---|---|
| `type grep sort search cd` | `grep is /usr/bin/grep`, `sort is /usr/bin/sort`, `search is /usr/bin/search`, `cd is a shell builtin` |
| `type -t grep; type -p grep; type -P grep` | `file`, then `/usr/bin/grep` twice, status 0 each |
| `command -v grep sort search; command -V grep` | `/usr/bin/grep`, `/usr/bin/sort`, `/usr/bin/search`, `grep is /usr/bin/grep` |
| `which grep sort cd` | `/usr/bin/grep`, `/usr/bin/sort`, status 1 |
| `builtin grep x /dev/null` | status 1, `builtin: grep: not a shell builtin` |
| `help`, `help cd` | status 1, `help: not supported in this shell` |
| `man grep` | status 127, `man: command not found` |
| `grep --help` | status 2, `unrecognized option '--help'`, a usage line and "Try 'grep --help'" |
| `cat --help` | status 1, `invalid option -- 'h'` and "Try 'cat --help'" |
| `sort --help` | status 2, `invalid option -- '-'` and "Try 'sort --help'" |
| `seq --help` | status 1, `option '--help' is not supported` |
| `which --help` | status 2, `unrecognized option '--help'` |
| `find --help` | status 1, ``unknown predicate `--help'`` |
| `sed --help` | GNU sed's own help text, status 0 |
| `search --help` | its usage line, a description and its option, status 0 |
| `cd --help`, `type --help` | status 1, `cd: --help: No such file or directory`, `type: --help: not found` |

So of the 34 names of `sh.programs` (23 library names and 11 host names on the vfs host, EXECUTED), the nine verbs with no Unix name and `sed` print a manual, and the other 24 refuse `--help` in four different ways, each telling the caller to try the option it just refused. Every path `type`, `command -v` and `which` print is invented: `/usr/bin/grep` is no file (`builtins.rs:2001`, `:2069`, `pure.rs:843`, READ).

## The problem

An agent asks a shell what a command is and how to use it, with `type`, `command -v`, `which`, `--help`, `help` and `man`. Today the shell answers the first three with a path that does not exist, and the last three not at all for most names, while telling the agent to try `--help`. Under ruling 2 the truthful answer is the one bash gives for its own builtins, and the manual must exist for that answer to be useful. At the reference deployment's 150,000 verb calls a day, a wrong answer here is paid as wasted lines by every agent that learns the shell by asking it.

## Decisions

### What a builtin is

1. **A builtin of vfs is a name of `sh.programs`, whatever its kind.** The machine needs no second table: the host already names every command word it serves, and `Library` or `Host` says only who runs it. A name the host does not mount is not a builtin of that line. The reason is ruling 1: nothing in `sh.programs` is at a path.
2. **`type` names a builtin of vfs as bash names a builtin.** In `type_builtin` (`builtins.rs:1936`) the branch for `sh.programs` (`:2000`) is removed and the builtin branch (`:1985`) fires when `is_builtin(name) || sh.programs.contains_key(name)`, so a name both a builtin of bash and of vfs is printed once. `type grep` prints `grep is a shell builtin`; `type -t grep` prints `builtin`; `type -a grep` prints the builtin line once, after any function of that name. No answer of `type` names a path.
3. **`type -p` and `type -P` answer as bash answers them.** With `-p` a name is looked up as usual and only a file is printed, so a keyword, a function or a builtin prints nothing and counts as found: status 0. With `-P` only a file counts, and no command word is a file, so every name prints nothing and the status is 1. Today both flags skip every kind but the invented file (`builtins.rs:1945`). This makes the corpus case `builtin-type/type-p-of-builtin-prints-nothing` pass, and it leaves `tests/shell/known_failures.txt:53`.
4. **`command -v` and `command -V` name a builtin of vfs as a builtin.** In `command` (`builtins.rs:2022`) the branch for `sh.programs` (`:2067`) joins the builtin branch (`:2061`): `command -v grep` prints `grep` and `command -V grep` prints `grep is a shell builtin`. `command grep ...` runs it as today.
5. **`builtin NAME` runs a builtin of vfs.** The `builtin` arm (`builtins.rs:245`) accepts a name of `sh.programs` and runs it through `run_program`, passing over a function of that name, as it runs `echo` past a function today. Otherwise `type grep` would call `grep` a builtin that `builtin grep` refuses.

### The manual

6. **Every manual has one layout, GNU's, in vfs's own words.**
   - Line 1 is `Usage: NAME ` and the synopsis; a second form follows on a line that begins `  or:  NAME `.
   - Then the description: its first line is one sentence of at most 68 columns, which `help` lists (decision 11); more lines may follow.
   - Then, after one blank line, the options served, in the order GNU's `--help` lists them, short form before long: each line is two spaces, the forms, and the text from one column shared by every option of that manual, at least two spaces past the forms; forms too wide for the column put their text on the next line at the column. A value is named as GNU names it (`-k, --key=KEYDEF`). An option accepted with no effect says `accepted and ignored`. The last option line is `      --help` and `print this manual and exit`.
   - Then, when a form GNU's program knows is not served, one blank line and a paragraph that begins `Not served: ` and lists each such form, short and long, in GNU's order, separated by `, ` and ended by `.`, wrapped at 80 columns with continuation lines indented two spaces. `--version` is never listed, since it is answered as today. A builtin with no GNU counterpart (the nine verbs, `help`, `type`, `command`) lists what bash or its own design leaves out, or has no such paragraph.
   - Every line is ASCII, at most 80 columns, with no trailing space, and the manual ends in one newline.
   The reason: GNU's layout is the one agents have read most, and the `Not served` paragraph is the choice taken below (choice 2): an agent is told before it tries a form that is refused. The words are written for vfs, not copied from GNU's sources, as the bash-refusals spec's decision 10 already had it for `help`.
7. **A manual lives beside its builtin's code.** For a library program it is a `const` named `MANUAL` (or `<NAME>_MANUAL` where one module holds several programs) in the same module as the program's function, and `programs::manual(name) -> Option<&'static str>` in `crates/vfs-shell/src/programs/mod.rs` maps each name of `NAMES` to it. For a verb with no Unix name it is `MANUALS[name]`, a new public `dict[str, str]` in `src/vfs/shell/programs.py` that replaces `_HELP`; `USAGE` stays, since a misuse prints its line, and `MANUALS[name]` begins with `USAGE[name]`. `grep` and `find` have no entry in `MANUALS`: the library runs every form of theirs the host does not, so the library owns their manual. For `help`, `type` and `command` it is a `const` beside each in `crates/vfs-shell/src/machine/builtins.rs`, exposed as `builtins::manual(name)`; the module, private today (`crates/vfs-shell/src/machine/mod.rs:8`), becomes `pub(crate)`.
8. **The host hands the machine its own builtins' manuals when a line starts.** `Config` (`crates/vfs-shell/src/machine/mod.rs:103`) gains `manuals: Vec<(String, String)>`, the manual of each `Host` name the host holds one for. The start document carries it as `"manuals":[[NAME,TEXT],...]` (`wire.rs:401` encodes it, `wire.rs:68` decodes it, and a document without it decodes to none); the binding takes `manuals: Vec<(String, String)> = Vec::new()` after `host_programs` (`shell_binding.rs:95`) and the stub gains `manuals: list[tuple[str, str]] = ...`; the shell keeps `manuals: Rc<BTreeMap<String, String>>` beside `programs`; `run_line` passes `manuals=list(MANUALS.items())`. The reference host in `crates/vfs-shell/src/host/memory.rs` passes none. The reason: the machine must list and print every manual with no request, and the nine manuals live with their Python code (decision 7); a request per manual would make `help` cost eleven host calls.
9. **One function finds a manual.** `programs::manual_of(sh, name)` in `crates/vfs-shell/src/programs/mod.rs` answers, in order: the host's manual for a name of `sh.programs`; the library's `programs::manual(name)` for a name of `sh.programs`; `builtins::manual(name)` for `help`, `type` and `command`; otherwise none. `help`, `man` and every library program's `--help` read it, so the three print one text.
10. **`NAME --help` prints the manual on standard output and exits 0, and is read where each reader reads its options.** A word `--help` that a program's reader reaches as an option prints `manual_of` for its name and ends the program, status 0, with nothing on standard error and no file read. Where the reader resolves a long option by its unique prefix (`pure.rs`'s `getopt`, `sed`), `--he` does the same. A `--help` that a reader takes as an option's value (`grep -e --help`, `head -n --help`, `find . -name --help`) is that value, as with GNU. The readers to change, each by one branch:
    - `pure.rs`: `getopt` (`:79`) for `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which`; the entry `unserved("help")` in each `Forms` (`:252`, `:319`, `:369`, `:495`, `:759`, `:805`) becomes a served long option, and `WHICH` (`:825`) gains it;
    - `text.rs`: `cat` (`:51`), `head` and `tail` (`head_tail_options`, `:211`), `wc` (`:460`), `cut` (`:637`), `sort` (`:1060`), `uniq` (`:1289`), `tr` (`:1545`) and `tee` (`:1696`);
    - `files.rs`: `ls` (`:51`), `cp` and `mv` (`copy_or_move`, `:509`), `rm` (`:681`), `mkdir` (`:913`) and `touch` (`:966`, which reads no option loop today and gains one check of its option words); `find` reads `-help` and `--help` as a primary in its expression parser (`primary`, `:264`), as GNU's `find` does, and prints its manual when the expression holds one, before it reads any file;
    - `grep.rs`: the long-option branch (`:62`);
    - `sed.rs`: the `help` arm (`:326`) prints the manual; the manual replaces `USAGE` (`:50`) and `BUGS` (`:93`), so a misuse that prints the usage after its message (`:268`, `:1880`) prints the manual, as GNU's `sed` prints its whole usage there.
    The nine verbs with no Unix name print `MANUALS[name]` from `_getopt` (`programs.py:831`). On the vfs host `grep --help` and `find --help` reach the host first, which hands them back (`_grep_form` and `_find_expression` answer `None` for a word they do not know), so the library prints them: one `Start`, no verb.

### `help`, `man` and `which`

11. **`help` with no operand lists the builtins.** Standard output, status 0, exactly:
    - the line `Builtins of this shell; 'help NAME' or 'NAME --help' prints one's manual.`, then a blank line;
    - one line for each name that `manual_of` answers or that `sh.programs` holds, in byte order: the name padded with spaces to a column of the longest such name plus 2, at least 10, then the first line of the manual's description (the first line after line 1 that does not begin `  or:  `), or `(no manual)` for a name with none;
    - a blank line, the line `Builtins of bash, run as bash 5.3 runs them, with no manual here:`, and the names of `BUILTINS` less those listed above, in byte order, separated by one space and wrapped before a name that would pass column 80.
    On the vfs host the first list has 38 lines: the 35 builtins of vfs with `help`, `type` and `command`.
12. **`help NAME...` prints each manual, in order, and exits as bash's `help` exits.** For each NAME, matched exactly: a manual from `manual_of` is printed on standard output; a builtin of bash without one prints `bash: line N: help: NAME: a builtin of bash, with no manual here` on standard error, and a keyword of bash prints the same with `a keyword of bash`; any other NAME prints ``bash: line N: help: no help topics match `NAME'.  Try `help' to list the builtins.`` on standard error. The status is 0 when at least one NAME printed a manual and 1 otherwise, as bash's `help` returns. A word before `--` that begins with `-` and is not `-` is an option: a first word `--help` prints `help`'s own manual with status 2, as bash's builtins answer `--help`; `-d`, `-m`, `-s` and any cluster of only those letters print `bash: line N: help: WORD: not supported in this shell`; any other prints `bash: line N: help: WORD: invalid option`; both then print `help: usage: help [NAME]...` and exit 2. The `help` arm moves out of the refusal list at `builtins.rs:338`.
13. **`type --help` and `command --help` print their manuals with status 2.** A first word `--help` prints the manual and returns 2, as bash's builtins do; brush, which is tested against bash, pins the same status and pins that `cd --help` prints what `help cd` prints (the reference clone of brush at `cb5e642`, `brush-core/src/builtins.rs:139` and `brush-shell/tests/cases/compat/builtins/cd.yaml:183` and `:201`, READ, MIT license). Every other builtin of bash answers `--help` as today; [the cut spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) gives them manuals.
14. **`man` is a library program in `pure.rs`, added to `programs::NAMES`.**
    - `man NAME...` prints `manual_of` for each NAME on standard output, in order, and exits 0.
    - A NAME with none prints `No manual entry for NAME` on standard error, and the status is 16 when any NAME had none, as man-db's is.
    - A first operand of digits only, before a NAME, is a section and is ignored: `man 1 sort` prints `sort`'s manual.
    - `man` with no NAME prints `What manual page do you want?` and `For example, try 'man man'.` on standard error, status 1, as man-db does.
    - `--help` prints `man`'s manual, status 0; `--` ends options; any other word that begins with `-` and is not `-` prints `man: option 'WORD' is not supported`, status 1, since the shell serves none of man-db's options and listing sixty forms tells an agent nothing more than one line.
    So `man NAME` prints what `help NAME` prints whenever `help NAME` prints a manual (choice 3).
15. **`which NAME` prints nothing for a builtin and exits 1** (choice 1). `which` (`pure.rs:834`) no longer prints `/usr/bin/NAME` (`:843`): no command word has a file, so each NAME prints nothing and the status is 1 when any NAME was given. With no NAME it prints nothing and exits 0, as today. When `exec` lands, `which` prints what its `PATH` search finds.

### The manuals of this pull request

16. **The 35 builtins of vfs and `help`, `type` and `command` each have a manual in the layout of decision 6, and four are fixed here word for word.** The four are those this spec adds or makes, with descriptions at column 16:

```text
Usage: help [NAME]...
Print the manual of each builtin NAME, or list the builtins.

With no NAME, list each builtin that has a manual, with the first line of
its description, then the other builtins of bash. Each NAME is matched
exactly. 'NAME --help' and 'man NAME' print the same manual.

      --help   print this manual and exit

Not served: -d, -m, -s.
```

```text
Usage: type [-afptP] NAME...
Print what each NAME is: a keyword, a function or a builtin.

No command word of this shell is a file, so no NAME is found as one.

  -a           print every reading of NAME, not only the first
  -f           accepted and ignored: a function is still read
  -p           print nothing, as no NAME is a file; exit 0 when NAME is found
  -P           look for NAME as a file on PATH, which finds none: exit 1
  -t           print one word for NAME: keyword, function or builtin
      --help   print this manual and exit
```

```text
Usage: command [-pVv] NAME [ARG]...
Run NAME with each ARG and pass over a function of that name.

With -v or -V, run nothing and say what each NAME is instead.

  -p           accepted and ignored
  -v           print each NAME that is a keyword, a function or a builtin
  -V           print what each NAME is, as type does
      --help   print this manual and exit
```

```text
Usage: man [SECTION] NAME...
Print the manual of each builtin NAME, as 'help NAME' prints it.

A SECTION of digits before the first NAME is read and ignored. A NAME with
no manual prints 'No manual entry for NAME' and makes the status 16.

      --help   print this manual and exit

Not served: every other option of man.
```

`which`'s is:

```text
Usage: which NAME...
Print the file each NAME runs, and exit 1 when a NAME runs none.

A command word of this shell is a builtin, which is at no path, so which
prints nothing for it and exits 1. 'type NAME' says what NAME is.

      --help   print this manual and exit

Not served: -a, -s.
```

For each of the other 30, the parts come from fixed sources, so writing one is transcription and no decision:

| Part | Its source |
|---|---|
| The synopsis | GNU's own `Usage:` line for that program (coreutils, grep 3, sed 4.9, findutils 4.10); for a verb with no Unix name, `USAGE[name]` as it stands |
| The description | What the program does here, in one sentence of at most 68 columns, then any difference from GNU that the reference page states for it (`documentation/reference/shell.md`, "The Programs"), such as `ls -l`'s columns or `seq`'s 64-bit integers |
| The options | Exactly the forms the program's reader accepts at this commit, read from the reader, in GNU's order; a form the reader accepts with no effect (`sort -S`, `sort -T`, `cat -u`, `grep --color`) says `accepted and ignored` |
| `Not served` | Every option form of GNU's `--help` for that program, at its current release, that the reader refuses, read from GNU's manual for the program; none for the nine verbs |

As an example of the layout, `sort`'s manual from its reader (`text.rs:1060` to `:1140`, READ) and GNU sort's option list (INFERRED from GNU coreutils' documentation; the build checks it):

```text
Usage: sort [OPTION]... [FILE]...
Write the lines of each FILE, or of standard input, in sorted order.

  -b                     ignore leading blanks
  -d                     compare only blanks, letters and digits
  -f, --ignore-case      fold lower case to upper case
  -g                     compare as general numbers
  -h                     compare human numbers, such as 2K and 1G
  -M                     compare month names
  -n, --numeric-sort     compare as numbers
  -r, --reverse          reverse the order
  -V                     compare as version numbers
  -c, -C                 check that the input is sorted; report a disorder
  -k, --key=KEYDEF       sort by a key: F[.C][OPTS][,F[.C][OPTS]]
  -o FILE                write to FILE, not to standard output
  -s                     keep lines with equal keys in their input order
  -S SIZE, -T DIR        accepted and ignored
  -t, --field-separator=SEP
                         separate fields by SEP, not by blanks
  -u, --unique           print one line of each run of equal lines
  -z                     end each line with a NUL byte, not a newline
      --help             print this manual and exit

Not served: --ignore-leading-blanks, --dictionary-order,
  --general-numeric-sort, -i, --ignore-nonprinting, --month-sort,
  --human-numeric-sort, -R, --random-sort, --random-source, --sort,
  --version-sort, --batch-size, --check, --compress-program, --debug,
  --files0-from, -m, --merge, --output, --stable, --buffer-size,
  --temporary-directory, --parallel, --zero-terminated.
```

The nine verbs' manuals keep their present words (`programs.py:55`, `:68`) in the layout: the blank line before the options and the `--help` line are added, and each first description line longer than 68 columns is shortened; the longest today is 94 (EXECUTED).

### The words

17. **The documentation calls every command word of the shell a builtin** (choice 4). "Spelling of a verb" and "text utility" are used where the difference matters, as when a builtin's cost is its verb's; "program" is kept for what `exec` runs. Docstrings this change touches use the same words: `ProgramKind::Host` (`crates/vfs-shell/src/machine/mod.rs:98`), which says `type` and `command -v` "name it as a program"; the module docstrings of `src/vfs/shell/host.py`, `src/vfs/shell/programs.py`, `crates/vfs-shell/src/programs/mod.rs` and `pure.rs` (`which`). Identifiers keep their names (`ProgramKind`, `programs`, `PROGRAMS`, `host_programs`); [a spec of its own](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md) renames them.
18. **`src/vfs/shell/programs.py` may pass its line ceiling.** It stands at 976 lines of the 1,000 `tests/lint/test_code_shape.py:93` holds; the nine manuals add about 30. If it passes, its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30`) is raised to its count in the same commit (ruling 74). The manuals stay beside their code; they are not moved to a module of their own.

## Cost

Nothing here reads or writes storage, takes a lock or adds a statement.

- **Per line (per verb call, the reference deployment's 150,000 a day at most).** The start document grows by the nine verbs' manuals: about 2,200 bytes, from today's 1,636 bytes of `USAGE` and `_HELP` (EXECUTED) plus a blank line and a `--help` line each (INFERRED). The module decodes them once a line. The build records the exact byte count and the `fuel_used` of the line `true` before and after, as counts, in its pull request. At 150,000 lines a day that is about 330 MB of text copied in-process a day, against a module that is instantiated once a line already (INFERRED).
- **The module.** The library's manuals are read-only data in the module: about 26 manuals of 1 to 2.5 KB, about 50 KB (INFERRED), against a module memory budget of 256 MiB and a wheel budget of 50 MB (`scripts/ci.sh:25`).
- **Per call of `help`, `man` or a library program's `--help`.** No request to the host, no verb. `help` builds 38 lines plus the bash list from tables in memory.
- **Per call of `--help` on a host name.** One `Start`, as any start of that name costs today; no verb. It counts one against `verb_calls`, which counts every request a line sends.
- **`type`, `command -v`, `which`.** No request, as today.

## Left as it is

- **`PATH` is not searched.** No command word is at a path until `exec` lands; `exec`'s decision 8 adds the search, and with it the file answers of `type`, `command -v` and `which`.
- **`hash`** stays a no-op that returns 0 (`builtins.rs:262`).
- **The other builtins of bash** answer `--help` and are listed by `help` without a manual; [their own spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) writes their manuals.
- **`help -d`, `-m`, `-s`, and a NAME read as a pattern or a prefix,** as bash's `help` reads one, are not served; bash's `help ec` prints `echo`'s help, and here it matches nothing.
- **`--version`** answers as today: `sed` prints its version text, and the others refuse it.
- **`type -f`** stays ignored, as `tests/shell/known_failures.txt` already records for `builtin-type/type-function-shadowing-builtin`.
- **`command -v` with a name not found among names found** keeps its status, as the known failure `builtin-type/command-v-several-names` records.
- **A host tool named as a builtin is refused at registration** (ruling 70) by the host-tool spec, which needs the set of builtin names in Python. This spec does not export `BUILTINS` from the extension; that spec adds the export when it is built.

## Tests

Each is written before the code it pins and seen failing for the reason named. Each counts output bytes, lines, statuses or requests; none reads a clock.

1. `crates/vfs-shell/tests/manuals.rs::every_builtin_prints_one_manual_three_ways` (new file): for each name of `programs::NAMES` on the reference host, `NAME --help`, `help NAME` and `man NAME` give equal standard output, statuses 0, 0 and 0, and empty standard error, and line 1 begins `Usage: NAME `. 26 names.
2. `manuals.rs::every_manual_keeps_the_layout`: for each name of `programs::NAMES` and for `help`, `type` and `command`, the standard output of `help NAME` on the reference host, 29 manuals, keeps the layout: every line is ASCII, at most 80 columns and has no trailing space; the first description line is at most 68 columns; the options paragraph follows one blank line and ends with the `--help` line; a `Not served: ` paragraph, where present, is last and ends with `.`; the text ends in one newline.
3. `manuals.rs::help_lists_every_builtin_once`: on the reference host, the first list of `help` has one line per name of `programs::NAMES` plus `help`, `type` and `command`, 29 lines, each name once and in byte order; the second list holds each other name of `BUILTINS` once; no line passes 80 columns; status 0.
4. `manuals.rs::a_builtin_of_the_library_is_named_a_builtin`: the line `type sort; type -t sort; type -a sort; command -v sort; command -V sort; type -p sort; echo $?; type -P sort; echo $?; type -p echo; echo $?` prints exactly `sort is a shell builtin\nbuiltin\nsort is a shell builtin\nsort\nsort is a shell builtin\n0\n1\n0\n`.
5. `manuals.rs::builtin_runs_a_builtin_of_the_library_past_a_function`: `sort() { echo f; }; printf 'b\na\n' | builtin sort` prints `a\nb\n`.
6. `manuals.rs::help_answers_a_builtin_of_bash_a_keyword_and_an_unknown_name`: `help cd`, `help if` and `help nosuch` each print their line of decision 12 on standard error, nothing on standard output, status 1; `help sort cd` prints `sort`'s manual and status 0.
7. `manuals.rs::help_type_and_command_take_help_as_bash_does`: `help --help`, `type --help` and `command --help` each print that manual on standard output with status 2; `help -d sort` and `help -x` print their two lines of decision 12 and status 2.
8. `manuals.rs::man_answers_as_man_db`: `man 1 sort` equals `help sort`; `man cd` prints `No manual entry for cd\n` with status 16; `man` alone prints its two lines with status 1; `man -k sort` prints `man: option '-k' is not supported\n` with status 1.
9. `manuals.rs::a_help_word_that_is_a_value_is_read_as_the_value`: `printf 'a --help b\n' | grep -e --help` prints the line, status 0; `head -n --help` prints `head: invalid number of lines: ‘--help’` on standard error, status 1, and not the manual; `find . -name --help` prints nothing, status 0.
10. `manuals.rs::a_manual_asks_the_host_nothing`: the lines `help`, `help sort`, `sort --help`, `man sort`, `type sort` and `which sort` send zero requests to the reference host (`outcome.requests` empty); with `grep` mounted as a `Host` name that is handed back, `grep --help` sends exactly one `Start`.
11. `crates/vfs-shell/src/programs/mod.rs` unit test `every_name_has_a_manual`: `manual(name)` is some for each of `NAMES` and none for a name outside it.
12. `crates/vfs-shell/src/programs/pure.rs` unit test `the_unserved_forms_are_named_in_the_manual`: for each `Forms` of `pure.rs`, each short letter of `unserved` and each long `unserved(...)` but `version` appears in that program's `Not served` paragraph.
13. `crates/vfs-shell-wasm/tests/wire_roundtrip.rs::a_start_carries_the_hosts_manuals`: `encode_start` of a `Config` with two manuals decodes to the same two; a start document with no `manuals` decodes to none.
14. Changed: `crates/vfs-shell/tests/laws.rs:399`, renamed `a_name_the_host_starts_is_a_builtin_to_type_and_is_asked_of_the_host_each_time`, expects `grep is a shell builtin\ngrep\n4\n2\nshout is a shell builtin\n3\n` and the same count of `Start` requests; `crates/vfs-shell/tests/standing_programs.rs:241`, renamed `which_names_no_file_for_a_builtin`, expects `which ls sed` to print nothing with status 1 and `which nosuch ls` the same.
15. `tests/shell/test_programs.py::test_every_builtin_prints_one_manual_three_ways` (replaces `test_each_program_prints_its_help_and_exits_zero`, `:494`): on the vfs host through `fs.cli`, for each name of `library_programs()` and `PROGRAMS`, 35 names with `man`, `NAME --help`, `help NAME` and `man NAME` give equal standard output, each with status 0 and empty standard error, and line 1 begins `Usage: NAME `.
16. `test_programs.py::test_a_verbs_manual_is_the_one_the_host_hands_the_machine`: for each of the nine, `help NAME` prints `MANUALS[name]` exactly, and `MANUALS[name]` keeps the layout as test 2 checks it: ASCII, lines of at most 80 columns, a first description line of at most 68, and the `--help` line last.
17. `test_programs.py::test_help_lists_the_builtins_of_the_vfs_host`: the first list of `help` has 38 lines, one per name of `library_programs()` and `PROGRAMS` and for `help`, `type` and `command`.
18. `test_programs.py::test_a_manual_calls_no_verb`: with every verb of the file system spied, the line `help; help search; man grep; sort --help; search --help; grep --help; type grep; which grep` calls no verb (the spy's list is empty).
19. Changed: `test_programs.py:225`, renamed `test_grep_and_find_are_builtins_to_type_on_the_vfs_host`, expects `grep is a shell builtin\nfind is a shell builtin\nsearch is a shell builtin\nglob\n`.
20. The corpus: `tests/shell/cases/programs/which/names-programs.shell.json` holds the shell's answer, standard output `status=1\n`, empty standard error, status 0, and `tests/shell/deltas.txt` gains the line `programs/which/names-programs a builtin of the shell is at no path, so which names no file for it`; `builtin-type/type-p-of-builtin-prints-nothing` leaves `tests/shell/known_failures.txt`. `corpus.rs` holds both lists exact.

## Scope

One pull request, green at its end.

In:
- `crates/vfs-shell/src/machine/builtins.rs` (`type`, `command`, `builtin`, `help`, the three manuals), `crates/vfs-shell/src/machine/mod.rs` (`Config.manuals`, the `ProgramKind` docstring), `crates/vfs-shell/src/machine/shell.rs` and `exec.rs` (`Shell.manuals`, filled where `programs` is, `exec.rs:118`, `:150`).
- `crates/vfs-shell/src/programs/mod.rs` (`NAMES` gains `man`, `manual`, `manual_of`, the `--help` helper), `pure.rs` (`getopt`, `which`, `man`, their manuals), `text.rs`, `files.rs`, `grep.rs`, `sed.rs` (each reader's `--help` and each manual).
- `crates/vfs-shell/src/host/memory.rs` (the config's empty `manuals`), `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `src/vfs/_native.pyi`.
- `src/vfs/shell/programs.py` (`MANUALS` replaces `_HELP`, `_getopt` prints it, the module docstring), `src/vfs/shell/host.py` (`run_line` passes `manuals`, the module docstring), `tests/lint/allowlist.py` if decision 18 applies.
- The tests above, the corpus files of test 20, `documentation/reference/shell.md`.

Out:
- Manuals for the other 58 builtins of bash, and their `--help`: [their spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md).
- Renaming `ProgramKind`, `programs`, `host_programs` and `PROGRAMS`: [its spec](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md).
- The `PATH` search and the file answers of `type`, `command -v` and `which`: the spec for `exec`, decision 8.
- One option reader and the long forms it would serve: the option-reader draft.
- The served directory `/.vfs/bin` and the meta root: the specs for `exec` and for the meta root.

## What the docs must say

`documentation/reference/shell.md`:
- "The Programs" becomes "The Builtins". It opens by saying that every command word the page lists is a builtin of the shell, at no path: `type NAME` prints `NAME is a shell builtin`, `command -v NAME` prints `NAME`, and `which NAME` prints nothing and exits 1. `NAME --help`, `help NAME` and `man NAME` print its manual, which lists the forms served and, last, the forms GNU's program knows that the shell does not serve. `help` alone lists the builtins. The sentence "`which` names `/usr/bin/NAME` for each program the shell runs" goes. `man` joins the list of names.
- "The verbs with no Unix name" says "builtins" where it says "programs", and that each prints its manual with `--help`.
- "The Language" says that bash's own builtins run as bash runs them and have no manual here yet, so `help cd` says so.
- "How Closely It Follows Bash" takes its counts from the corpus test's report after the change: one more case passes and one more is a deliberate difference.

The glossary gains no term: the page defines "builtin" where it uses it. `scripts/docs.sh check` is the docs gate for the page and the docstrings, in the pull request's CI.

## Earlier decisions this reverses

- **D64, in part, and [the program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), its outcome and decisions 3 and 10**, for the shell's own command words: `cat /.vfs/bin/grep` reading a shipped manual, `command -v grep` printing `/.vfs/bin/grep`, and `type name` printing `name is <path>` for them. A builtin is at no path and prints its own manual. Its rules for files found on `PATH` stand for what `exec` runs.
- **[The standing-table spec](../2026-11-21-the-shell-runs-the-standing-program-table/spec.md), its `which` (line 39), built on `dev`:** `/usr/bin/NAME` for each name of the line's table. `which` now prints nothing for a builtin.
- **[The bash-refusals spec](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md), decision 10, in part:** "A table program's absolute name (`/usr/bin/grep`) runs it." No builtin has a path to run it by. Its line on `help`, the shell's own text since bash's would be copied, stands and is carried by decision 6.
- **The answer of `type`, `command -v` and `which` built on `dev`**, the invented `/usr/bin/NAME` (`builtins.rs:2001`, `:2069`, `pure.rs:843`).
- **`sed --help`'s text**, which reproduced GNU sed's own help and bug-report line (`sed.rs:50`, `:93`); `sed`'s manual is written for vfs in the common layout.

## Not checked

- What an agent does when `which grep` prints nothing and exits 1. Recorded shell lines were not searched for `which X >/dev/null` or `type -P X` used as a test of presence, which now fail where `command -v X` succeeds.
- GNU's option lists were not gathered for the 26 library programs; the `sort` example's list is from knowledge of GNU coreutils, not read from a source, and the build reads each from GNU's manual.
- bash 5.3's status for a builtin's `--help` was not run here: Docker was not started. It is read from brush's code and its compatibility cases, which are run against bash.
- The start document's growth and its fuel were estimated, not measured; the build measures them.
- The exact width of the longest synopsis and description of the 30 manuals not written here.
- Whether `man NAME` is typed often enough to warrant serving `man -k`.

## Choices to confirm

1. **`which NAME` for a builtin.** Options: nothing printed and status 1, with `type` and `command -v` as the truthful forms; or a path printed so an agent's habit of `which grep` succeeds, a path nothing can read. Taken: nothing and status 1, the recommended side. It is the answer `which` gives on Linux for a builtin with no file, and a path that does not exist is the defect this spec removes.
2. **Where a manual's text lives.** Options: beside each builtin's code, printed by `--help` and by `help NAME`, in GNU's layout, with a form GNU knows and the shell does not serve listed as not served; or one table in one place. Taken: beside the code, the recommended side, carried by decisions 6 to 9; the nine verbs' manuals are handed to the machine with each line (decision 8) so they can stay with their Python code.
3. **`man`.** Options: `man NAME` prints what `help NAME` prints; or `man` stays unknown. Taken: the first, the recommended side (decision 14).
4. **The word in the documentation.** Options: "builtin" for both kinds, with "spelling of a verb" and "text utility" where the difference matters and "program" kept for what `exec` runs; or "program" kept for the shell's command words. Taken: "builtin", the recommended side (decision 17).

## One line

A command word of the shell is a builtin and says so: `type` names it one, `which` finds no file for it, and `--help`, `help` and `man` print its manual, which the shell already holds, so asking costs no verb.
