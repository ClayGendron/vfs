# A builtin of the shell prints its own manual and is named a builtin

A spec, written out in full on 2026-12-06 from the draft of that day and two rulings of that day, and written a second time the same day to answer [its review](reviews/2026-12-06-spec-review.md), whose verdict was "Not yet". It is not built. It was checked against `dev` at `57c61c88`, whose tree is the tree of this branch's base, `a8861e6e`; every `path:line` below is at that tree. It carries ruling 53 of [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), which is ruling 7 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), and with it the part of roadmap decision D64 that ruling reverses. It is one pull request: the mechanism (`type`, `command`, `builtin`, `which`, `help`, `--help` and `man`) and a manual for each of the 35 command words of the shell's own, which this spec calls the builtins of vfs. Manuals for the builtins of bash itself are cut to [a spec of their own](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md), and what `sed --version` prints to [another](../2026-12-06-what-a-builtin-prints-for-version/spec.md).

## The outcome wanted

`type grep` prints `grep is a shell builtin`, as bash prints for `cd`. `command -v grep` prints `grep`, and `which grep` prints nothing and exits 1, since no file holds `grep`. `grep --help`, `sort --help`, `cat --help` and `search --help` each print that command's manual and exit 0, and `help sort` and `man sort` print the same manual. A manual is true of what the caller's line serves: on the vfs host `grep --help` lists `--include` among the forms served with `-r`. `help` alone lists every builtin of the shell, one a line with the first line of its description, then the builtins of bash that have no manual here. Nothing of this calls a verb, and a line that prints no manual pays nothing for the manuals: not a byte of its start and not an instruction of its fuel.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of the spec for `exec`). A command word is a spelling of a verb (`cat` for `read`, `grep -r` for `grep`, `search`) or a text utility of the shell (`sort`, `head`), and neither is at a path or run by a verb.
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7, ruling 53 of the write-up). A spelling of a verb and a text utility are builtins of the shell: `type grep` answers "grep is a shell builtin", as bash answers for `cd`, and the builtin's own `--help`, or `help NAME`, prints its manual. A manual file for every command word in `/.vfs/bin`, and a second served directory of manuals, were offered and not taken.

## Builds on

- **The shell machine, built on `dev`.** Its builtins of bash are the table `BUILTINS` (`crates/vfs-shell/src/machine/builtins.rs:21`) and are run by `builtins::run` (`builtins.rs:115`). A word that is no function and no builtin of bash goes to `run_program` (`crates/vfs-shell/src/machine/exec.rs:1076`, `:1094`), which runs a name of the table `sh.programs` (`crates/vfs-shell/src/machine/shell.rs:317`) in the library when its kind is `Library`, and when its kind is `Host` sends the host one `Start` request with the name, its words and the working directory (`exec.rs:1110`). The host answers `Started`, `Library` (hand it back), `Refused` or an error; after `Started`, `programs::run_host` sends a `Feed` for each chunk of standard input and reads each `Output` reply until one carries the status (`crates/vfs-shell/src/programs/mod.rs:73`). This is the request and reply decision 8 uses.
- **The library's programs, built on `dev`.** `programs::NAMES` (`crates/vfs-shell/src/programs/mod.rs:21`) holds 25 names and `programs::run` (`mod.rs:28`) runs them. Their option readers are the ones the option-reader draft lists: `getopt` in `crates/vfs-shell/src/programs/pure.rs:79`, the loops in `text.rs`, `files.rs` and `grep.rs`, and `sed`'s own.
- **The vfs host, built on `dev`.** `run_line` starts the machine with the library's names less the host's (`library_programs`, `src/vfs/shell/host.py:198`) and the host's eleven names (`PROGRAMS`, `src/vfs/shell/programs.py:760`) as `host_programs` (`host.py:252`). `_Host._start` answers a `Start` (`host.py:561`) and `_Host._feed` each `Feed` (`host.py:585`). `grep` and `find` are host names that hand a form they do not serve back to the library (`programs.py:268`, `:483`). The nine verbs with no Unix name print `USAGE[name] + _HELP[name]` for `--help` (`programs.py:55`, `:68`, `:831`).
- **The verb budget, built on `dev`.** `verb_calls` counts every request a line sends but a clock reading and a program's next output (`host.py:83`): a `Start` counts, a `Feed` does not.
- **The corpus, built on `dev`.** `tests/shell/cases/` holds bash's records; a deliberate difference keeps bash's record, gains `<name>.shell.json` and a line of `tests/shell/deltas.txt`, and `crates/vfs-shell/tests/corpus.rs:44` holds that list exact (`tests/shell/README.md`).
- **`exec`, specified and not built.** Its decision 8 has the shell find on `PATH` a command word that is no function, no builtin, no spelling of a verb and no text utility, and start it by one call of `exec`. This spec does not wait for it, and it does not search `PATH`: today no command word is at a path. When `exec` lands, `type`, `command -v` and `which` gain the file answer for what `PATH` finds, beside the builtin answer this spec gives.
- **The option-reader draft, specified and not built** ([its spec](../2026-12-04-the-shell-has-one-option-reader/spec.md)). This spec does not wait for it: it adds `--help` to each reader as that reader reads long options today. Whichever lands second carries the other's change into its readers, and the test of decision 19 fails until it does. That spec's Builds on names this one, in this pass.
- **The rest of the program table, specified and not built** ([its spec](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md)). Each name it adds to `programs::NAMES` needs a manual under decision 7, and tests 1, 11 and 15 fail until it has one. Whichever lands second writes those manuals. That spec's Builds on names this one, in this pass.
- **wasiverse, ruled a core dependency on 2026-12-06** (ruling 73). Which programs stay built into the shell and which come from wasiverse, run by `exec` at a path, is not ruled. A name that moves out of `programs::NAMES` stops being a builtin under decision 1 and takes its manual with it.

## Terms

- **Builtin.** A command word the shell runs itself, at no path. Two kinds: a builtin of bash (`cd`, `echo`, the table `BUILTINS`) and a builtin of vfs (a name of `sh.programs`: a spelling of a verb or a text utility). Rulings 1 and 2 make the second kind builtins.
- **Manual.** A builtin's own text in the layout of decision 6, printed by `NAME --help`, `help NAME` and `man NAME`.
- **Form.** One spelling of an option as a caller types it: `-k`, `--key=KEYDEF`, `-name PATTERN`.

## What the code does today

Run on 2026-12-06 through `fs.cli` as a named caller on an open file system, by [the probe](probes/what_the_shell_answers_today.py) (EXECUTED; its full output was read, and the review reproduced it line for line):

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

Two more facts the decisions rest on:

- **The host and the library do not serve the same forms of `grep`.** On the vfs host `grep -r --include='*.md' needle /docs` is served by the host (`programs.py:382` to `:392`) and prints its match with status 0, while the library's reader refuses `--include` (`grep.rs:62` to `:95`), so `grep --include='*.md' needle` without `-r`, which is handed back, prints `unrecognized option` with status 2 (EXECUTED by the review). Every form the host's `find` serves, the library's `find` serves too (`files.rs:280` to `:305`, READ).
- **Two readers accept a form they do not serve.** `touch` reads no option but `-c` and `--no-create` and passes over every other option word (`files.rs:966`), and `tee` takes any word but `-a`, `--append`, `-i` and `-p` as a file name (`text.rs:1696`), so `tee --help` writes a file named `--help` (READ).
- **The fuel of a line today.** On the vfs host `true` spends 406,221 instructions, the same on a second run; `printf 'b\na\n' | sort` spends 526,135 and `search --help` 545,381 (EXECUTED through `fs.cli`, `LineResult.fuel_used`). The review measured that carrying the nine manuals in the start document would add about 331,658 to `true`, about 83% (EXECUTED by the review), which decision 8 does not do.

## The problem

An agent asks a shell what a command is and how to use it, with `type`, `command -v`, `which`, `--help`, `help` and `man`. Today the shell answers the first three with a path that does not exist, and the last three not at all for most names, while telling the agent to try `--help`. Under ruling 2 the truthful answer is the one bash gives for its own builtins, and the manual must exist for that answer to be useful. A manual that is wrong is worse than none: one that lists `--include` as not served sends an agent to walk a tree file by file where one call would do. At the reference deployment's 150,000 verb calls a day, a wrong answer here is paid as wasted lines by every agent that learns the shell by asking it, and a manual carried on every line would be paid on all of them.

## Decisions

### What a builtin is

1. **A builtin of vfs is a name of `sh.programs`, whatever its kind.** The machine needs no second table: the host already names every command word it serves, and `Library` or `Host` says only who runs it. A name the host does not mount is not a builtin of that line. The reason is ruling 1: nothing in `sh.programs` is at a path.
2. **`type` names a builtin of vfs as bash names a builtin.** In `type_builtin` (`builtins.rs:1936`) the branch for `sh.programs` (`:2000`) is removed and the builtin branch (`:1985`) fires when `is_builtin(name) || sh.programs.contains_key(name)`, so a name both a builtin of bash and of vfs is printed once. `type grep` prints `grep is a shell builtin`; `type -t grep` prints `builtin`; `type -a grep` prints the builtin line once, after any function of that name. No answer of `type` names a path.
3. **`type -p` and `type -P` answer as bash answers them.** With `-p` a name is looked up as usual and only a file is printed, so a keyword, a function or a builtin prints nothing and counts as found: status 0. With `-P` only a file counts, and no command word is a file, so every name prints nothing and the status is 1. Today both flags skip every kind but the invented file (`builtins.rs:1945`). This makes the corpus case `builtin-type/type-p-of-builtin-prints-nothing` pass, and it leaves `tests/shell/known_failures.txt:53` (READ: that case's record, made by bash 5.3, expects `status=0 out=[]` for `type -p echo` and for `type -p if`; EXECUTED on bash 3.2.57 here: `type -p echo` exits 0).
4. **`command -v` and `command -V` name a builtin of vfs as a builtin.** In `command` (`builtins.rs:2022`) the branch for `sh.programs` (`:2067`) joins the builtin branch (`:2061`): `command -v grep` prints `grep` and `command -V grep` prints `grep is a shell builtin`. `command grep ...` runs it as today.
5. **`builtin NAME` runs a builtin of vfs.** The `builtin` arm (`builtins.rs:245`) accepts a name of `sh.programs` and runs it through `run_program`, passing over a function of that name, as it runs `echo` past a function today. Otherwise `type grep` would call `grep` a builtin that `builtin grep` refuses.

### The manual

6. **Every manual has one layout, GNU's, and its words are vfs's.**
   - Line 1 is `Usage: NAME ` and the synopsis; a second form follows on a line that begins `  or:  NAME `.
   - Then the description: its first line is one sentence of at most 68 columns, which `help` lists (decision 11); more lines may follow.
   - Then, after one blank line, the options served: each line is two spaces, the forms, and the text from one column shared by every option of that manual, at least two spaces past the forms; forms too wide for the column put their text on the next line at the column. An option accepted with no effect says `accepted and ignored`. A form served only with another says so (`with -r`). The last option line is `      --help` and `print this manual and exit`.
   - Then, when a form of GNU's program is not served, one blank line and a paragraph that begins `Not served: ` and lists each such form, short and long, separated by `, ` and ended by `.`, wrapped at 80 columns with continuation lines indented two spaces. `--version` is never listed: [its own spec](../2026-12-06-what-a-builtin-prints-for-version/spec.md) decides it. A builtin with no GNU counterpart (the nine verbs, `help`, `type`, `command`) lists what bash or its own design leaves out, or has no such paragraph.
   - Every line is ASCII, at most 80 columns, with no trailing space, and the manual ends in one newline.
   **What is interface and what is prose.** A manual holds two kinds of text. The interface, which a caller types or matches, follows GNU's spelling because a caller's line must work unchanged: the program's name, its operands in GNU's notation (`[OPTION]... [FILE]...`), each option's spelling and the name of its value (`--key=KEYDEF`), and the error messages a program prints. The prose, which is every description sentence and every option's text, is written from what the builtin does here, read from its code and its tests, with no GNU or bash manual open. GNU's manuals are read for one thing only: the list of option forms that exist, for the `Not served` paragraph. No line of prose is copied or paraphrased from GNU's or bash's text. The reason: AGENTS.md's rule that prior art is read and never copied, and the bash-refusals spec's decision 10, which already gave `help` the shell's own words for that reason. GNU's layout is kept because it is the one agents have read most, and the `Not served` paragraph is choice 2: an agent is told before it tries a form that is refused.
7. **A manual lives beside the code that serves the name, and a host that serves a name prints its own.**
   - For a library program it is a `const` named `MANUAL` (or `<NAME>_MANUAL` where one module holds several programs) in the same module as the program's function, and `programs::manual(name) -> Option<&'static str>` in `crates/vfs-shell/src/programs/mod.rs` maps each name of `NAMES` to it.
   - For a verb with no Unix name it is `MANUALS[name]`, a new public `dict[str, str]` in `src/vfs/shell/programs.py` that replaces `_HELP`; `USAGE` stays, since a misuse prints its line, and `MANUALS[name]` begins with `USAGE[name]`.
   - For `help`, `type` and `command` it is a `const` beside each in `crates/vfs-shell/src/machine/builtins.rs`, exposed as `builtins::manual(name)`; the module, private today (`crates/vfs-shell/src/machine/mod.rs:8`), becomes `pub(crate)`.
   - **The rule for a name both a host and the library know.** The host answers that name's `--help` itself. When the host serves a form the library's reader refuses, it prints a manual of its own, which lists every form the line serves through either and, in `Not served`, only the forms neither serves; when it serves no such form, it hands `--help` back and the library's manual is printed. On the vfs host that makes `grep` print `MANUALS['grep']`, the library's options with `--include=GLOB` and `--exclude=GLOB` added as served with `-r` and taken out of `Not served`, and `find` hand back, since the host's `find` serves no form the library's does not (READ, `files.rs:280` to `:305`). The rule holds for any host and any name: a manual is true of what the caller's line serves. The test of decision 19 runs each form a manual lists on the host that prints it, so a host manual that calls a served form not served, or the reverse, fails it.
8. **The machine asks the host for a manual only when a line prints one, by the request it already uses.** No manual is carried in `Config`, the start document, the binding or the stub: a line that prints no manual sends and decodes not one more byte, and spends not one more instruction. When `help`, `man` or `NAME --help` needs the manual of a `Host` name, the machine sends the host the `Start` request it sends for any host name, with the words `["--help"]`, and reads the replies as `run_host` reads them, but into a buffer, not onto standard output:
   - `Started`, then `Output` replies read by `Feed` with no input and end of input until one carries a status: a status of 0 makes the standard output read the manual; any other status, or an answer that is no `Output`, is no manual;
   - `Library`: the library's manual, `programs::manual(name)`;
   - `Refused` or an error: no manual.
   The buffer is held to the line's memory budget (`hub.fits`), as `stdin_all` holds its bytes (`mod.rs:205`). One function does this, `programs::host_manual(sh, name)` in `crates/vfs-shell/src/programs/mod.rs`. The host's side needs nothing new: the nine verbs and `grep` answer `--help` from `MANUALS`, and `find` hands it back. The reason: a manual is asked for on a small share of lines, and every line would otherwise pay to carry nine texts; the review measured that at about 83% of the fuel of `true`.
9. **One function finds a manual.** `programs::manual_of(sh, name)` in `crates/vfs-shell/src/programs/mod.rs` answers, in order: for a `Host` name of `sh.programs`, `host_manual`; for a `Library` name of `sh.programs`, `programs::manual(name)`; for `help`, `type` and `command`, `builtins::manual(name)`; otherwise none. `help` and `man` read it. A library program's `--help` prints `programs::manual(name)`, and a host name's `--help` is answered by the host, so the three ways print one text by construction.
10. **`NAME --help` prints the manual on standard output and exits 0, and is read where each reader reads its options.** A word `--help` that a program's reader reaches as an option prints the manual and ends the program, status 0, with nothing on standard error and no file read. Where the reader resolves a long option by its unique prefix (`pure.rs`'s `getopt`, `sed`), `--he` does the same. A `--help` that a reader takes as an option's value (`grep -e --help`, `head -n --help`, `find . -name --help`) is that value, as with GNU. The readers to change, each by one branch:
    - `pure.rs`: `getopt` (`:79`) for `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which`; the entry `unserved("help")` in each `Forms` (`:252`, `:319`, `:369`, `:495`, `:759`, `:805`) becomes a served long option, and `WHICH` (`:825`) gains it;
    - `text.rs`: `cat` (`:51`), `head` and `tail` (`head_tail_options`, `:211`), `wc` (`:460`), `cut` (`:637`), `sort` (`:1060`), `uniq` (`:1289`), `tr` (`:1545`) and `tee` (`:1696`);
    - `files.rs`: `ls` (`:51`), `cp` and `mv` (`copy_or_move`, `:509`), `rm` (`:681`), `mkdir` (`:913`) and `touch` (`:966`); `find` reads `-help` and `--help` as a primary in its expression parser (`primary`, `:264`), as GNU's `find` does, and prints its manual when the expression holds one, before it reads any file;
    - `grep.rs`: the long-option branch (`:62`);
    - `sed.rs`: the `help` arm (`:326`) prints the manual; the manual replaces `USAGE` (`:50`) and `BUGS` (`:93`), so a misuse that prints the usage after its message (`:268`, `:1880`) prints the manual, as GNU's `sed` prints its whole usage there. `VERSION` (`:94` to `:107`) stays as it is; its own spec decides it.
    On the vfs host, `_getopt` (`programs.py:831`) prints `MANUALS[name]` for the nine verbs; `_grep_form` (`programs.py:358`) reads `--help` as an option, before `--` and not as the value of `-e` or `--regexp`, and `grep` answers it with `MANUALS['grep']`, status 0; `find` hands `--help` back as today (`_find_expression` answers `None`).
11. **A reader that accepts a form of GNU's program without serving it refuses it.** It prints `NAME: option 'FORM' is not supported` and exits with that program's misuse status, as `pure.rs` already does for its unserved forms (`pure.rs:177`). Found at this commit: `touch` refuses each option word but `-c` and `--no-create` (GNU's `-a`, `-d`, `-h`, `-m`, `-r`, `-t` and their long forms with this message, any other word with GNU's `invalid option` or `unrecognized option`), status 1; `tee` refuses each option word but `-a`, `--append`, `-i` and `-p`, status 1, so `tee --help` prints the manual and `tee --nosuch` no longer writes a file of that name. Any other found by the test of decision 19 is changed the same way. The reason: a manual's `Not served` paragraph is only true if the reader refuses what it lists, and a form taken silently, or as a file name, is the worst answer an agent can get.

### `help`, `man` and `which`

12. **`help` with no operand lists the builtins.** Standard output, status 0, exactly:
    - the line `Builtins of this shell; 'help NAME' or 'NAME --help' prints one's manual.`, then a blank line;
    - one line for each name that `manual_of` answers or that `sh.programs` holds, in byte order: the name padded with spaces to a column of the longest such name plus 2, at least 10, then the first line of the manual's description (the first line after line 1 that does not begin `  or:  `), or `(no manual)` for a name with none;
    - a blank line, the line `Builtins of bash, run as bash 5.3 runs them, with no manual here:`, and the names of `BUILTINS` less those listed above, in byte order, separated by one space and wrapped before a name that would pass column 80.
    On the vfs host the first list has 38 lines: the 35 builtins of vfs with `help`, `type` and `command`; the second holds 58 names. Reading the descriptions of the host's names costs one `Start` for each `Host` name (decision 8): 11 on the vfs host.
13. **`help NAME...` prints each manual, in order, and exits as bash's `help` exits.** For each NAME, matched exactly: a manual from `manual_of` is printed on standard output; a builtin of bash without one prints `bash: line N: help: NAME: a builtin of bash, with no manual here` on standard error, and a keyword of bash prints the same with `a keyword of bash`; any other NAME prints ``bash: line N: help: no help topics match `NAME'.  Try `help' to list the builtins.`` on standard error. The status is 0 when at least one NAME printed a manual and 1 otherwise. A word before `--` that begins with `-` and is not `-` is an option: a first word `--help` prints `help`'s own manual with status 2, as bash's builtins answer `--help` (decision 14); `-d`, `-m`, `-s` and any cluster of only those letters print `bash: line N: help: WORD: not supported in this shell`; any other prints `bash: line N: help: WORD: invalid option`; both then print `help: usage: help [NAME]...` and exit 2. The `help` arm moves out of the refusal list at `builtins.rs:338`. (READ: brush's `help.yaml` case "Help for known and unknown topics returns zero" at `cb5e642`, a case run against bash; EXECUTED on bash 3.2.57 here: `help echo nosuch` exits 0, `help nosuch` exits 1 with ``no help topics match `nosuch'``, `help -x` exits 2 with `-x: invalid option` and a usage line.)
14. **`type --help` and `command --help` print their manuals with status 2.** A first word `--help` prints the manual and returns 2, as bash's builtins do (READ: the reference clone of brush at `cb5e642`, `brush-core/src/builtins.rs:139`, which answers a builtin's `--help` on standard output with the status of a misuse, and `brush-shell/tests/cases/compat/builtins/cd.yaml:183` and `:201`, cases run against bash, which pin `cd --help` on standard output and equal to `help cd`; MIT license. Not run on bash 5.3: bash 3.2.57 here predates a builtin's `--help` and answers `cd --help` as an invalid option, EXECUTED). Every other builtin of bash answers `--help` as today; [the cut spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) gives them manuals.
15. **`man` is a library program in `pure.rs`, added to `programs::NAMES`.**
    - `man NAME...` prints `manual_of` for each NAME on standard output, in order, and exits 0.
    - A NAME with none prints `No manual entry for NAME` on standard error, and the status is 16 when any NAME had none.
    - A first operand of digits only is a section only when a NAME follows it, and is then ignored: `man 1 sort` prints `sort`'s manual. `man 1` alone reads `1` as a NAME, prints `No manual entry for 1` and exits 16.
    - `man` with no operand prints `What manual page do you want?` and `For example, try 'man man'.` on standard error, status 1.
    - `--help` prints `man`'s manual, status 0; `--` ends options; any other word that begins with `-` and is not `-` prints `man: option 'WORD' is not supported`, status 1, since the shell serves none of man-db's options and listing sixty forms tells an agent nothing more than one line.
    The messages and statuses are man-db's (INFERRED from man-db's documented messages and exit statuses; not run). So `man NAME` prints what `help NAME` prints whenever `help NAME` prints a manual (choice 3).
16. **`which NAME` prints nothing for a builtin and exits 1** (choice 1). `which` (`pure.rs:834`) no longer prints `/usr/bin/NAME` (`:843`): no command word has a file, so each NAME prints nothing and the status is 1 when any NAME was given. With no NAME it prints nothing and exits 0, as today. When `exec` lands, `which` prints what its `PATH` search finds.

### The manuals of this pull request

17. **The 35 builtins of vfs and `help`, `type` and `command` each have a manual in the layout of decision 6, and five are fixed here word for word.** The five are those this spec adds or rewrites whole, with option text at column 16:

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

A SECTION of digits before a NAME is read and ignored. A NAME with no
manual prints 'No manual entry for NAME' and makes the status 16.

      --help   print this manual and exit

Not served: every other option of man.
```

```text
Usage: which NAME...
Print the file each NAME runs, and exit 1 when a NAME runs none.

A command word of this shell is a builtin, which is at no path, so which
prints nothing for it and exits 1. 'type NAME' says what NAME is.

      --help   print this manual and exit

Not served: -a, -s.
```

The other 33 are the 24 library programs and the nine verbs, with `grep` written twice: once in the library, once in `MANUALS` for the vfs host (decision 7). Each part of each comes from a fixed source:

| Part | Its source |
|---|---|
| The synopsis | Interface: the program's name and its operands in GNU's notation (`[OPTION]... [FILE]...`), the same notation every GNU usage line and `USAGE[name]` already use; for a verb with no Unix name, `USAGE[name]` as it stands |
| The description | Prose: what the program does here, written from its code and its tests in one sentence of at most 68 columns, then any difference the reference page states for it (`documentation/reference/shell.md`, "The Programs"), such as `ls -l`'s columns or `seq`'s 64-bit integers |
| The options | Interface: exactly the forms the reader that prints the manual accepts, read from that reader, each with GNU's spelling and value name. Prose: each option's text, written from what the reader does with it; a form taken with no effect says `accepted and ignored` |
| `Not served` | Interface: every option form that GNU's program has in the release the corpus image holds, which the line refuses. The list of forms is the one thing read from GNU's documentation; no text is taken with it. None for the nine verbs |

The release behind `Not served` is the one in the image the corpus records name by digest, `debian@sha256:07a3205e...`, with which the records were made. The build reads each program's release by running `NAME --version` once in that image, or, where Docker cannot be started, from Debian's package index for that image, and records the releases in the pull request.

As an example of the layout, `sort`'s manual from its reader (`text.rs:1060` to `:1140`, READ). Its option texts are written from the reader's behaviour; its `Not served` list is INFERRED from knowledge of GNU sort's forms and is checked by the build against the release above:

```text
Usage: sort [OPTION]... [FILE]...
Write the lines of each FILE, or of standard input, in sorted order.

  -b                     skip the blanks at the start of each key
  -d                     compare only blanks, letters and digits
  -f, --ignore-case      compare letters without regard to case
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

The nine verbs' manuals keep their present words (`programs.py:55`, `:68`), which are vfs's own, in the layout: the blank line before the options and the `--help` line are added, and each first description line longer than 68 columns is shortened; the longest today is 94 (EXECUTED).

### The words

18. **The documentation calls every command word of the shell a builtin** (choice 4). "Spelling of a verb" and "text utility" are used where the difference matters, as when a builtin's cost is its verb's; "program" is kept for what `exec` runs. Docstrings this change touches use the same words: `ProgramKind::Host` (`crates/vfs-shell/src/machine/mod.rs:98`), which says `type` and `command -v` "name it as a program"; the module docstrings of `src/vfs/shell/host.py`, `src/vfs/shell/programs.py`, `crates/vfs-shell/src/programs/mod.rs` and `pure.rs` (`which`). Identifiers keep their names (`ProgramKind`, `programs`, `PROGRAMS`, `host_programs`); [a spec of its own](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md) renames them.

### Holding a manual to its reader

19. **A test runs every form each manual lists, on the host that prints it.** For each manual, the forms are read off its text: each form of each option line but `--help`, and each form of its `Not served` paragraph. Each form runs in a fresh world as one line, `NAME FORM [VALUE] TAIL`: VALUE is given when the form names a value (`KEYDEF`, `FILE`, `NUM`, `GLOB`), from a table in the test of one value per value name, and an unknown value name fails the test by name; TAIL is a fixed operand list per program from a table in the test (`grep`: `-r needle /w`; `sort` and `cat`: `/w/a.txt`; `find`: the form after `/w`; and so on), so that a form served only with another (`--include` with `-r`) is run with it. A form is refused when its standard error holds `invalid option`, `unrecognized option`, `is not supported`, `unknown predicate` or `ambiguous`. The test counts the served forms refused and the `Not served` forms accepted, and both counts must be 0. It runs in two legs: on the reference host for every library manual, and on the vfs host for every manual the vfs host prints, the nine verbs' and `MANUALS['grep']` among them. A `Not served` paragraph that holds no form, as `man`'s, is held by test 8 instead. The reason: decision 17 makes each manual's lists exactly what the line serves and refuses, and only running them keeps the text from drifting when a reader changes.
20. **`src/vfs/shell/programs.py` may pass its line ceiling.** It stands at 976 lines of the 1,000 `tests/lint/test_code_shape.py:93` holds; the nine manuals and `grep`'s add about 60. If it passes, its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30`) is raised to its count in the same commit (ruling 74). The manuals stay beside their code; they are not moved to a module of their own.

## Cost

Nothing here reads or writes storage, takes a lock or adds a statement.

- **Per line that prints no manual (the reference deployment's 150,000 lines a day at most).** Zero: the start document, the configuration and the binding are unchanged, so not one byte more is encoded or decoded and not one instruction more is spent. Today `true` spends 406,221 instructions on the vfs host (EXECUTED); the build measures it again on its branch with the same toolchain and records both counts in the pull request, and test 21 pins that the host's manuals cost such a line nothing. The design the review measured, the nine manuals carried on every line, would have added about 331,658 instructions and about 2,212 bytes to every line (EXECUTED by the review), about 5×10^10 instructions a day at 150,000 lines; it is not taken.
- **Per line that prints a manual.** A library name's manual: no request, read from the module's data. A host name's manual (`help search`, `man grep` on the vfs host, `search --help`): one `Start`, which counts one against `verb_calls`, and one `Feed`, which does not, as any start of that name costs today; no verb. `help` with no operand: one `Start` and one `Feed` for each `Host` name, 11 of each on the vfs host, 11 against a budget of 10,000. Today `search --help` spends 545,381 instructions (EXECUTED).
- **The module.** The library's manuals are read-only data: about 26 manuals of 1 to 2.5 KB, about 50 KB (INFERRED), against a module memory budget of 256 MiB and a wheel budget of 50 MB (`scripts/ci.sh:25`). Read-only data is laid into memory when the module is instantiated, which executes no counted instruction (INFERRED; the measurement above is the check).
- **`type`, `command -v`, `which`.** No request, as today.

## Left as it is

- **`PATH` is not searched.** No command word is at a path until `exec` lands; `exec`'s decision 8 adds the search, and with it the file answers of `type`, `command -v` and `which`.
- **`hash`** stays a no-op that returns 0 (`builtins.rs:262`).
- **The other builtins of bash** answer `--help` as today and are listed by `help` without a manual; [their own spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) writes their manuals.
- **`help -d`, `-m`, `-s`, and a NAME read as a pattern or a prefix,** as bash's `help` reads one, are not served: bash's `help ec` prints `echo`'s help (EXECUTED on bash 3.2.57 here), and here it matches nothing.
- **`--version`** answers as today: `sed` prints its version text (`sed.rs:94` to `:107`), and the others refuse it. What a builtin's `--version` prints is [a spec of its own](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- **`type -f`** stays ignored, as `tests/shell/known_failures.txt` already records for `builtin-type/type-function-shadowing-builtin`.
- **`command -v` with a name not found among names found** keeps its status, as the known failure `builtin-type/command-v-several-names` records.
- **A host tool named as a builtin is refused at registration** (ruling 70) by the host-tool spec, which needs the set of builtin names in Python. This spec does not export `BUILTINS` from the extension; that spec adds the export when it is built.

## Tests

Each is written before the code it pins and seen failing for the reason named. Each counts output bytes, lines, statuses, requests or instructions; none reads a clock. Every test below fails today; the two the review found passing today (its L4) are repaired so that each also pins a behaviour that is new.

1. `crates/vfs-shell/tests/manuals.rs::every_builtin_prints_one_manual_three_ways` (new file): for each name of `programs::NAMES` on the reference host, `NAME --help`, `help NAME` and `man NAME` give equal standard output, statuses 0, 0 and 0, and empty standard error, and line 1 begins `Usage: NAME `. 26 names. Fails today: `--help` is refused and `help` and `man` are not served.
2. `manuals.rs::every_manual_keeps_the_layout`: for each name of `programs::NAMES` and for `help`, `type` and `command`, the standard output of `help NAME` on the reference host, 29 manuals, keeps the layout: every line is ASCII, at most 80 columns and has no trailing space; the first description line is at most 68 columns; the options paragraph follows one blank line and ends with the `--help` line; a `Not served: ` paragraph, where present, is last and ends with `.`; the text ends in one newline.
3. `manuals.rs::help_lists_every_builtin_once`: on the reference host, the first list of `help` has one line per name of `programs::NAMES` plus `help`, `type` and `command`, 29 lines, each name once and in byte order; the second list holds each of the other 58 names of `BUILTINS` once; no line passes 80 columns; status 0.
4. `manuals.rs::a_builtin_of_the_library_is_named_a_builtin`: the line `type sort; type -t sort; type -a sort; command -v sort; command -V sort; type -p sort; echo $?; type -P sort; echo $?; type -p echo; echo $?` prints exactly `sort is a shell builtin\nbuiltin\nsort is a shell builtin\nsort\nsort is a shell builtin\n0\n1\n0\n`.
5. `manuals.rs::builtin_runs_a_builtin_of_the_library_past_a_function`: `sort() { echo f; }; printf 'b\na\n' | builtin sort` prints `a\nb\n`.
6. `manuals.rs::help_answers_a_builtin_of_bash_a_keyword_and_an_unknown_name`: `help cd`, `help if` and `help nosuch` each print their line of decision 13 on standard error, nothing on standard output, status 1; `help sort cd` prints `sort`'s manual and status 0.
7. `manuals.rs::help_type_and_command_take_help_as_bash_does`: `help --help`, `type --help` and `command --help` each print that manual on standard output with status 2; `help -d sort` and `help -x` print their two lines of decision 13 and status 2.
8. `manuals.rs::man_answers_as_man_db`: `man 1 sort` equals `help sort`; `man cd` and `man 1` print `No manual entry for cd\n` and `No manual entry for 1\n` with status 16; `man` alone prints its two lines with status 1; `man -k sort` prints `man: option '-k' is not supported\n` with status 1.
9. `manuals.rs::a_help_word_is_the_manual_as_an_option_and_the_value_as_a_value`: `grep --help` prints `grep`'s manual with status 0, and in the same test `printf 'a --help b\n' | grep -e --help` prints the line with status 0, `head -n --help` prints `head: invalid number of lines: ‘--help’` with status 1, and `find . -name --help` prints nothing with status 0. Fails today on its first line; the other three are the guards the change must keep.
10. `manuals.rs::a_manual_asks_the_host_once_or_not_at_all`: the lines `help sort`, `sort --help`, `man sort`, `type sort` and `which sort` send zero requests to the reference host (`outcome.requests` empty); with `shout` mounted as a `Host` name whose program prints a manual for `--help`, `help shout` sends exactly one `Start` and prints that manual, and with `grep` mounted as a `Host` name that is handed back, `help grep` sends exactly one `Start` and prints the library's manual.
11. `crates/vfs-shell/src/programs/mod.rs` unit test `every_name_has_a_manual`: `manual(name)` is some for each of `NAMES` and none for a name outside it.
12. `manuals.rs::every_listed_form_runs_as_its_manual_says` (decision 19, the reference-host leg): for each library manual, zero served forms refused and zero `Not served` forms accepted. It replaces the `pure.rs`-only check of the first pass.
13. `manuals.rs::touch_and_tee_refuse_what_they_do_not_serve` (decision 11): `touch -d x f` prints `touch: option '-d' is not supported` with status 1 and creates neither `x` nor `f`; `tee --nosuch < /dev/null` prints its refusal with status 1 and creates no file named `--nosuch`.
14. Changed: `crates/vfs-shell/tests/laws.rs:399`, renamed `a_name_the_host_starts_is_a_builtin_to_type_and_is_asked_of_the_host_each_time`, expects `grep is a shell builtin\ngrep\n4\n2\nshout is a shell builtin\n3\n` (today `laws.rs:414`) and the same count of `Start` requests; `crates/vfs-shell/tests/standing_programs.rs:241`, renamed `which_names_no_file_for_a_builtin`, expects `which ls sed` to print nothing with status 1 and `which nosuch ls` the same (today `:242`, `:244`).
15. `tests/shell/test_programs.py::test_every_builtin_prints_one_manual_three_ways` (replaces `test_each_program_prints_its_help_and_exits_zero`, `:494`): on the vfs host through `fs.cli`, for each name of `library_programs()` and `PROGRAMS`, 35 names with `man`, `NAME --help`, `help NAME` and `man NAME` give equal standard output, each with status 0 and empty standard error, and line 1 begins `Usage: NAME `.
16. `test_programs.py::test_the_vfs_hosts_manuals_are_the_ones_it_prints`: for each of the nine and for `grep`, `help NAME` prints `MANUALS[name]` exactly, and `MANUALS[name]` keeps the layout as test 2 checks it; `grep --help` lists `--include=GLOB` and `--exclude=GLOB` among its options and not in `Not served`.
17. `test_programs.py::test_every_listed_form_runs_as_its_manual_says_on_the_vfs_host` (decision 19, the vfs-host leg): for each of the 35 manuals the vfs host prints, zero served forms refused and zero `Not served` forms accepted. A `MANUALS['grep']` that listed `--include` as not served, or the library's manual printed for `grep` on the vfs host, fails it.
18. `test_programs.py::test_help_lists_the_builtins_of_the_vfs_host`: the first list of `help` has 38 lines, one per name of `library_programs()` and `PROGRAMS` and for `help`, `type` and `command`.
19. `test_programs.py::test_a_manual_on_the_vfs_host_costs_one_start_and_no_verb` (repairs the first pass's test 18, which passed today): with every verb of the file system spied and `_Host._start` counted, `help search` prints `MANUALS['search']`, calls no verb and starts once; `help` alone starts 11 times and calls no verb; `sort --help`, `man sort` and `type grep` start nothing and call no verb.
20. Changed: `test_programs.py:225`, renamed `test_grep_and_find_are_builtins_to_type_on_the_vfs_host`, expects `grep is a shell builtin\nfind is a shell builtin\nsearch is a shell builtin\nglob\n` (today `:229`).
21. `tests/shell/test_host.py::test_the_hosts_manuals_cost_a_line_that_prints_none_nothing` (decision 8): the lines `true` and `printf 'b\na\n' | sort` give equal `fuel_used` and an equal count of `_Host._start` calls with `programs.MANUALS` as built and with each of its entries replaced by a text of 65,536 bytes; and `help search` spends more instructions with the long text than with the built one, which shows the test can see a manual's cost. Fails today: `MANUALS` does not exist.
22. The corpus: `tests/shell/cases/programs/which/names-programs.shell.json` holds the shell's answer, standard output `status=1\n`, empty standard error, status 0, and `tests/shell/deltas.txt` gains the line `programs/which/names-programs a builtin of the shell is at no path, so which names no file for it`; `builtin-type/type-p-of-builtin-prints-nothing` leaves `tests/shell/known_failures.txt`. `corpus.rs` holds both lists exact. When the known failure leaves the list, `_sampled` in `tests/shell/test_host.py` samples every tenth of a list one longer, so the vfs host's sample of language cases shifts; a case that enters the sample and fails there is read in the pull request's CI.

## Scope

One pull request, green at its end. Green means, each in the pull request's CI: `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`; the extension reinstalled with `uv sync --all-extras --group dev --reinstall-package vfs-py` before the Python tests run, since every Python test here runs the rebuilt module; the Python suite, `ruff check`, `ruff format --check` and `ty check`; and `scripts/docs.sh check` for the reference page and the docstrings. Locally the build runs the small gate the pass's rules name: the test files it touches, the lint tests, and `cargo test -p vfs-shell`.

In:
- `crates/vfs-shell/src/machine/builtins.rs` (`type`, `command`, `builtin`, `help`, the three manuals), `crates/vfs-shell/src/machine/mod.rs` (`builtins` made `pub(crate)`, the `ProgramKind` docstring).
- `crates/vfs-shell/src/programs/mod.rs` (`NAMES` gains `man`; `manual`, `manual_of`, `host_manual`; the `--help` helper), `pure.rs` (`getopt`, `which`, `man`, their manuals), `text.rs`, `files.rs`, `grep.rs`, `sed.rs` (each reader's `--help`, each manual, `touch`'s and `tee`'s refusals).
- `src/vfs/shell/programs.py` (`MANUALS` replaces `_HELP` and holds `grep`'s, `_getopt` prints it, `_grep_form` reads `--help`, the module docstring), `src/vfs/shell/host.py` (the module docstring), `tests/lint/allowlist.py` if decision 20 applies.
- The tests above, the corpus files of test 22, `documentation/reference/shell.md`.

Not touched, though the first pass named them: `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `src/vfs/_native.pyi` and `crates/vfs-shell/src/host/memory.rs`, since no manual is carried at a line's start (decision 8).

Out:
- Manuals for the other 58 builtins of bash, and their `--help`: [their spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md).
- What `--version` prints, `sed`'s banner included: [its spec](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- Renaming `ProgramKind`, `programs`, `host_programs` and `PROGRAMS`: [its spec](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md).
- The `PATH` search and the file answers of `type`, `command -v` and `which`: the spec for `exec`, decision 8.
- One option reader and the long forms it would serve: the option-reader draft.
- The served directory `/.vfs/bin` and the meta root: the specs for `exec` and for the meta root.

## What the docs must say

`documentation/reference/shell.md`:
- "The Programs" becomes "The Builtins". It opens by saying that every command word the page lists is a builtin of the shell, at no path: `type NAME` prints `NAME is a shell builtin`, `command -v NAME` prints `NAME`, and `which NAME` prints nothing and exits 1. `NAME --help`, `help NAME` and `man NAME` print its manual, which lists the forms the line serves and, last, the forms GNU's program has that the line does not serve. `help` alone lists the builtins. The sentence "`which` names `/usr/bin/NAME` for each program the shell runs" goes. `man` joins the list of names: it is the builtin this change adds. No page of release notes exists before the first release, so this list carries it, and the first release's notes list it (ruling 70).
- "The verbs with no Unix name" says "builtins" where it says "programs", and that each prints its manual with `--help`.
- "The Language" says that bash's own builtins run as bash runs them and have no manual here yet, so `help cd` says so.
- "How Closely It Follows Bash" takes its counts from the corpus test's report after the change: one more case passes and one more is a deliberate difference.

The glossary gains no term: the page defines "builtin" where it uses it.

## Earlier decisions this reverses

- **D64, in part, and [the program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), its outcome and decisions 3 and 10**, for the shell's own command words: `cat /.vfs/bin/grep` reading a shipped manual, `command -v grep` printing `/.vfs/bin/grep`, and `type name` printing `name is <path>` for them. A builtin is at no path and prints its own manual. Its rules for files found on `PATH` stand for what `exec` runs.
- **[The standing-table spec](../2026-11-21-the-shell-runs-the-standing-program-table/spec.md), its `which` (line 39), built on `dev`:** `/usr/bin/NAME` for each name of the line's table. `which` now prints nothing for a builtin.
- **[The bash-refusals spec](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md), decision 10, in part:** "A table program's absolute name (`/usr/bin/grep`) runs it." No builtin has a path to run it by. Its line on `help`, the shell's own text since bash's would be copied, stands and is carried by decision 6.
- **The answer of `type`, `command -v` and `which` built on `dev`**, the invented `/usr/bin/NAME` (`builtins.rs:2001`, `:2069`, `pure.rs:843`).
- **`sed --help`'s text**, which reproduced GNU sed's own help and bug-report line (`sed.rs:50`, `:93`); `sed`'s manual is written for vfs in the common layout.
- **`touch` and `tee` taking an option they do not serve** without a word, or as a file name (decision 11).

## Answers to the review

- **H1.** Taken: decision 7's rule for a name both a host and the library know, `MANUALS['grep']` on the vfs host, `_grep_form` reading `--help` (decision 10), and tests 16 and 17, the second of which fails on a host manual that calls a served form not served.
- **M1.** Taken: decision 8 now asks the host only when a manual is printed, by the `Start` and `Feed` it already uses; the configuration, the wire, the binding and the stub are not touched. Cost states 406,221 instructions for `true` today and zero added, and test 21 pins it by count.
- **M2.** Taken: decision 19 and tests 12 and 17 run every listed form of every manual on both hosts; decision 11 makes two readers refuse what they would otherwise accept unlisted.
- **M3.** Taken: decision 6 draws the line between interface and prose and reads GNU's manuals for the list of forms alone; decision 17's table and the two `sort` option texts are rewritten to it; `sed --version` is [a spec of its own](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- **L1.** Taken: five fixed, 33 others. **L2.** Taken: `man 1` alone is a NAME (decision 15, test 8). **L3.** Taken: each claim about bash and man-db carries its label, with bash 3.2.57 run here where it answers. **L4.** Taken: tests 9 and 19 each pin a new behaviour beside the guard. **L5.** Taken: Scope names the whole gate. **L6.** Taken: the corpus image's releases (decision 17). **L7.** Taken: the option-reader and program-table specs name this one in their Builds on, in this pass. **L8.** Taken: the reference page carries `man` until release notes exist. **L9.** Taken: `mod.rs:28`.

## Not checked

- What an agent does when `which grep` prints nothing and exits 1. Recorded shell lines were not searched for `which X >/dev/null` or `type -P X` used as a test of presence, which now fail where `command -v X` succeeds.
- GNU's option lists were not gathered for the library programs; the `sort` example's list is from knowledge of GNU coreutils, not read from a source, and the build reads each from GNU's documentation for the corpus image's release.
- bash 5.3's status for a builtin's `--help` was not run here: Docker was not started, and bash 3.2.57 on this machine predates it. It is read from brush's code and its cases, which are run against bash.
- man-db's messages and statuses were not run.
- The fuel of `true` after the change is not measured until the build; zero added rests on no manual reaching the line's start, and on read-only data costing no counted instruction (INFERRED), which the build's measurement checks.
- Which readers besides `touch` and `tee` accept a GNU form they do not serve; the test of decision 19 finds them.
- The exact width of the longest synopsis and description of the 33 manuals not written here.
- Whether `man NAME` is typed often enough to warrant serving `man -k`.

## Choices to confirm

1. **`which NAME` for a builtin.** Options: nothing printed and status 1, with `type` and `command -v` as the truthful forms; or a path printed so an agent's habit of `which grep` succeeds, a path nothing can read. Taken: nothing and status 1, the recommended side. A `which` finds only files, and a path that does not exist is the defect this spec removes (INFERRED; the corpus records `which nosuch-program` printing nothing with status 1, READ).
2. **Where a manual's text lives.** Options: beside the code that serves the name, printed by `--help` and by `help NAME`, in GNU's layout, with a form GNU has and the line does not serve listed as not served; or one table in one place. Taken: beside the code, the recommended side, carried by decisions 6 to 9; a host's manuals stay in the host and are asked for only when printed (decision 8).
3. **`man`.** Options: `man NAME` prints what `help NAME` prints; or `man` stays unknown. Taken: the first, the recommended side (decision 15).
4. **The word in the documentation.** Options: "builtin" for both kinds, with "spelling of a verb" and "text utility" where the difference matters and "program" kept for what `exec` runs; or "program" kept for the shell's command words. Taken: "builtin", the recommended side (decision 18).
5. **A name both a host and the library know.** Options: the host answers its `--help`, with a manual of its own when it serves a form the library refuses, else by handing back; or the library's manual always, with the host's extra forms named in it as conditional; or the reference page alone saying what the host adds. Taken: the first (decision 7), as the review's H1 directs; it is the one where the printed text is true of the line on every host.
6. **How the machine reaches a host's manual.** Options: the `Start` and `Feed` it already sends, only when a manual is printed; the manuals carried in every line's start document; or a new request kind that fetches every manual at once. Taken: the first (decision 8), as the review's M1 directs: zero cost on a line that prints none, no change to the wire, and one `Start` a host manual, which `help` alone pays 11 times.
7. **A reader that accepts a GNU form without serving it.** Options: make it refuse the form as not supported; or list the form as `accepted and ignored` where that is true and leave the rest. Taken: refuse (decision 11), since `touch -d x f` creating `x` and `tee --help` writing a file are not "ignored", and the test of decision 19 cannot hold a manual true otherwise.
8. **`man 1` with no NAME.** Options: read `1` as a NAME, `No manual entry for 1`, status 16; or as a section with no NAME, the no-operand answer, status 1. Taken: the first (decision 15), the review's L2 text: a section is a section only before a NAME.

## One line

A command word of the shell is a builtin and says so: `type` names it one, `which` finds no file for it, and `--help`, `help` and `man` print its manual, true of what the line serves and fetched only when asked, so a line that asks costs no verb and a line that does not costs nothing.
