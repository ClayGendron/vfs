# A builtin of the shell prints its own manual

Held on 2026-12-06 after a third review, "Not yet" ([the review](reviews/2026-12-06-spec-review-3.md): one High, two Medium, each with fix text), and not built. The three reviews each found another way a builtin reads its options that a manual cannot be pinned to: twelve library readers refuse a long form with a message that names another letter, a cluster such as `mkdir -pm 755 d` still makes a directory `755`, and `grep --max-count 1` reads the value as a file name. Each answer added reader changes to a spec that prints manuals. The order recommended is [the shell has one option reader](../2026-12-04-the-shell-has-one-option-reader/spec.md) first, then this spec on top of it: with one reader and one declared option table for each builtin, the manual's option list and the reader are taken from the same table and cannot differ. The text below is not amended to the third review.

A spec, written out in full on 2026-12-06 when [the spec that names a command word a builtin](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md) was cut into two pull requests to answer its second review. It is the second of the two and is built on the first. Its decisions, tests and choices were reviewed twice as part of that spec, in [its first review](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/reviews/2026-12-06-spec-review.md) and [its second](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/reviews/2026-12-06-spec-review-2.md), both "Not yet"; this text answers both, and the table under "Numbers from the earlier passes" maps each number those reviews cite to its number here. It is not built. It was checked against `dev` at `57c61c88`, whose tree is the tree of the branch's base, `a8861e6e`; every `path:line` below is at that tree. It carries the half of ruling 53 of [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) (ruling 7 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md)) that prints a builtin's manual. It is one pull request: `--help`, `help`, `man`, a manual for each of the 35 builtins of vfs and for `help`, `type` and `command`, and the readers that change so each manual is true. Manuals for the builtins of bash itself are cut to [a spec of their own](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md), and what `sed --version` prints to [another](../2026-12-06-what-a-builtin-prints-for-version/spec.md).

## The outcome wanted

`grep --help`, `sort --help`, `cat --help` and `search --help` each print that command's manual and exit 0, and `help sort` and `man sort` print the same manual. A manual is true of what the caller's line serves: on the vfs host `grep --help` lists `--include=GLOB` among the forms served with `-r` and says exactly when. `help` alone lists every builtin of the shell, one a line with the first line of its description, then the builtins of bash that have no manual here, and asks no host for anything. Nothing of this calls a verb, and a line that prints no manual pays nothing for the manuals: not a byte of its start and not an instruction of its fuel. No reader takes an option or its value as a file name.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of the spec for `exec`).
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7, ruling 53 of the write-up). A spelling of a verb and a text utility are builtins of the shell, and the builtin's own `--help`, or `help NAME`, prints its manual. A manual file for every command word in `/.vfs/bin`, and a second served directory of manuals, were offered and not taken.

## Builds on

- **[The naming spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md), specified and not built; this spec lands after it.** It makes a builtin of vfs a name of `sh.programs` (its decision 1), has `type`, `command -v` and `builtin` name and run it as a builtin (its decisions 2 to 5), and has `which` print nothing for it (its decision 6). The manuals of `type`, `command` and `which` below describe that behaviour, and test 4 of this spec reads `type`'s answers from it.
- **The shell machine, built on `dev`.** Its builtins of bash are the table `BUILTINS` (`crates/vfs-shell/src/machine/builtins.rs:21`) and are run by `builtins::run` (`builtins.rs:115`). A word that is no function and no builtin of bash goes to `run_program` (`crates/vfs-shell/src/machine/exec.rs:1076`, `:1094`), which runs a name of the table `sh.programs` (`crates/vfs-shell/src/machine/shell.rs:317`) in the library when its kind is `Library`, and when its kind is `Host` sends the host one `Start` request with the name, its words and the working directory (`exec.rs:1110`). The host answers `Started`, `Library` (hand it back), `Refused` or an error; after `Started`, `programs::run_host` sends a `Feed` for each chunk of standard input and reads each `Output` reply until one carries the status (`crates/vfs-shell/src/programs/mod.rs:73`). This is the request and reply decision 3 uses.
- **The library's programs, built on `dev`.** `programs::NAMES` (`crates/vfs-shell/src/programs/mod.rs:21`) holds 25 names and `programs::run` (`mod.rs:28`) runs them. Their option readers are the ones the option-reader draft lists: `getopt` in `crates/vfs-shell/src/programs/pure.rs:79`, the loops in `text.rs`, `files.rs` and `grep.rs`, and `sed`'s own.
- **The vfs host, built on `dev`.** `run_line` starts the machine with the library's names less the host's (`library_programs`, `src/vfs/shell/host.py:198`) and the host's eleven names (`PROGRAMS`, `src/vfs/shell/programs.py:760`) as `host_programs` (`host.py:252`). `_Host._start` answers a `Start` by running the program whole and keeping its writes (`host.py:561`), and `_Host._feed` hands them out at each `Feed` (`host.py:585`). `grep` and `find` are host names that hand a form they do not serve back to the library (`programs.py:268`, `:483`). The nine verbs with no Unix name print `USAGE[name] + _HELP[name]` for `--help` (`programs.py:55`, `:68`, `:831`).
- **The verb budget, built on `dev`.** `verb_calls` counts every request a line sends but a clock reading and a program's next output (`host.py:83`): a `Start` counts, a `Feed` does not.
- **The option-reader draft, specified and not built** ([its spec](../2026-12-04-the-shell-has-one-option-reader/spec.md)). This spec does not wait for it: it adds `--help` to each reader as that reader reads long options today. Whichever lands second carries the other's change into its readers, and the test of decision 12 fails until it does. That spec's Builds on names this one.
- **The rest of the program table, specified and not built** ([its spec](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md)). Each name it adds to `programs::NAMES` needs a manual under decision 2, and tests 1, 9 and 12 fail until it has one. Whichever lands second writes those manuals. That spec's Builds on names this one.
- **wasiverse, ruled a core dependency on 2026-12-06** (ruling 73). A name that moves out of `programs::NAMES` stops being a builtin and takes its manual with it.

## Terms

- **Builtin.** A command word the shell runs itself, at no path: a builtin of bash (the table `BUILTINS`) or a builtin of vfs (a name of `sh.programs`), as the naming spec defines it.
- **Manual.** A builtin's own text in the layout of decision 1, printed by `NAME --help`, `help NAME` and `man NAME`.
- **Form.** One spelling of an option as a caller types it: `-k`, `--key=KEYDEF`, `-name PATTERN`.
- **Value name.** The upper-case word a manual writes after a form for the value it takes: `KEYDEF`, `FILE`, `GLOB`.

## What the code does today

Run on 2026-12-06 through `fs.cli` as a named caller on an open file system, by [the probe](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/probes/what_the_shell_answers_today.py) (EXECUTED; its full output was read, and the first review reproduced it line for line):

| The line | Its answer |
|---|---|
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

So of the 34 names of `sh.programs` on the vfs host (23 library names and 11 host names, EXECUTED), the nine verbs with no Unix name and `sed` print a manual, and the other 24 refuse `--help` in four different ways, each telling the caller to try the option it just refused.

More facts the decisions rest on:

- **The host and the library do not serve the same forms of `grep`.** On the vfs host `grep -r --include='*.txt' b /w` is served by the host and prints its match. The host serves `--include` and `--exclude` only in this shape (`programs.py:291` to `:293`, `:382` to `:392`, `:422` to `:433`, READ): with `-r` or `-R`; spelled with `=`, never as two words; when every operand is a directory, or none is given; not with `-c`; not an `--include` after an `--exclude`; no operand `-`; and only for a glob that `glob_safe` accepts (`src/vfs/shell/patterns.py:105`), one of literal characters, `*`, `?` and closed brackets such as `[a-z]` or `[!a-z]`, with no `/`, `**`, `{`, `}`, backslash, `[^` or class. Every other form is handed back to the library, whose reader refuses both options (`grep.rs:62` to `:95`): `grep -rc --include='*.txt' b /w`, `grep -r --include='*.txt' b /w/a.txt`, `grep -r --include '*.txt' b /w` and `grep -r --exclude='*.md' --include='*.txt' b /w` each print `unrecognized option` with status 2 (EXECUTED by the second review). Every form the host's `find` serves, the library's `find` serves too (`files.rs:280` to `:305`, READ).
- **Three readers read an option or its value as an operand** (EXECUTED by the second review, READ here). `touch` reads no option but `-c` and `--no-create` and passes over every other option word (`files.rs:966`, `split_args` at `mod.rs:279`): `touch -d x /w/f` creates `x` and `f` with status 0. `mkdir` accepts `-m` and drops it (`files.rs:922`), so `mkdir -m 755 /w/d` creates `755` and `d` with status 0. `tee` takes any word but `-a`, `--append`, `-i` and `-p` as a file name (`text.rs:1696` to `:1703`), so `tee --help` writes a file named `--help` and `tee -- --x` writes both `--` and `--x`. The corpus case `programs/tee/dash-is-a-file-name` records `tee -` writing a file named `-`, as bash's `tee` does.
- **Readers accept forms with no effect.** `ls` accepts `-1`, `-C`, `-x`, `-h`, `-N`, `-U`, `-f` and `--color[=WHEN]` and sets nothing for them (`files.rs:59`, `:71`); `cp` and `mv` accept `-f`, `-i`, `-p`, `-P`, `-L`, `-d` and `-u` and set nothing (`files.rs:523`); `touch` accepts `-a`, `-m`, `-f` and `-h` and sets nothing (READ; EXECUTED by the second review: each not refused). Each runs as the line would without it.
- **The fuel of a line today.** On the vfs host `true` spends 406,221 instructions, the same on a second run; `printf 'b\na\n' | sort` spends 526,135 and `search --help` 545,381 (EXECUTED through `fs.cli`, `LineResult.fuel_used`). The first review measured that carrying the nine manuals in the start document would add about 331,658 to `true`, about 83% (EXECUTED by that review), which decision 3 does not do.
- **The cost of the form-running test on the vfs host.** A fresh world and one line cost 742 ms on average, and one line on a standing world 41 ms (EXECUTED by the second review, twenty of each).

## The problem

An agent asks a shell how to use a command with `--help`, `help` and `man`. Today the shell answers not at all for most names, while telling the agent to try `--help`. Under ruling 2 the builtin's own manual is the answer, and the naming spec's `type grep` answer, "a shell builtin", is useful only if that manual exists. A manual that is wrong is worse than none: one that lists `--include` as not served sends an agent to walk a tree file by file where one call would do, and one that lists it as served where it is refused costs a failed line. A reader that takes an option as a file name makes any manual false. At the reference deployment's 150,000 verb calls a day, a wrong answer here is paid as wasted lines by every agent that learns the shell by asking it, and a manual carried on every line would be paid on all of them.

## Decisions

### The manual

1. **Every manual has one layout, GNU's, and its words are vfs's.**
   - Line 1 is `Usage: NAME ` and the synopsis; a second form follows on a line that begins `  or:  NAME `.
   - Then the description: its first line is one sentence of at most 68 columns, which `help` lists (decision 7); more lines and paragraphs may follow.
   - Then, after one blank line, the options served: each option line is two spaces, the forms, and the text from one column shared by every option of that manual, at least two spaces past the forms; forms too wide for the column put their text on the next line at the column, and a text too long for one line goes on at the same column on the lines after it. The forms of one option line are separated by `, `. A value name follows its form after a space (`-o FILE`), after `=` on a long form (`--key=KEYDEF`), or in `[=...]` when the value may be left out (`--color[=WHEN]`). An option accepted with no effect says `accepted and has no effect`. A form served only with another says so (`with -r`). The last option line is `      --help` and `print this manual and exit`.
   - Then, when a form of GNU's program is not served, one blank line and a paragraph that begins `Not served: ` and lists each such form, short and long, with no value name, separated by `, ` and ended by `.`, wrapped at 80 columns with continuation lines indented two spaces. `--version` is never listed: [its own spec](../2026-12-06-what-a-builtin-prints-for-version/spec.md) decides it. A builtin with no GNU counterpart (the nine verbs, `help`, `type`, `command`) lists what bash or its own design leaves out, or has no such paragraph.
   - Every line is ASCII, at most 80 columns, with no trailing space, and the manual ends in one newline.
   **What is interface and what is prose.** A manual holds two kinds of text. The interface, which a caller types or matches, follows GNU's spelling because a caller's line must work unchanged: the program's name, its operands in GNU's notation (`[OPTION]... [FILE]...`), each option's spelling and the name of its value (`--key=KEYDEF`), and the error messages a program prints. The prose, which is every description sentence and every option's text, is written from what the builtin does here, read from its code and its tests, with no GNU or bash manual open while it is written; a short text that names the same effect as GNU's in other words is not a copy, and no sentence of GNU's or bash's is reproduced. GNU's manuals are read for one thing only: the list of option forms that exist, for the `Not served` paragraph. The reason: AGENTS.md's rule that prior art is read and never copied, and the bash-refusals spec's decision 10, which already gave `help` the shell's own words for that reason. GNU's layout is kept because it is the one agents have read most, and the `Not served` paragraph is choice 1: an agent is told before it tries a form that is refused.
2. **A manual lives beside the code that serves the name, and a host that serves a name prints its own.**
   - For a library program it is a `const` named `MANUAL` (or `<NAME>_MANUAL` where one module holds several programs) in the same module as the program's function, and `programs::manual(name) -> Option<&'static str>` in `crates/vfs-shell/src/programs/mod.rs` maps each name of `NAMES` to it.
   - For a verb with no Unix name it is `MANUALS[name]`, a new public `dict[str, str]` in `src/vfs/shell/programs.py` that replaces `_HELP`; `USAGE` stays, since a misuse prints its line, and `MANUALS[name]` begins with `USAGE[name]`.
   - For `help`, `type` and `command` it is a `const` beside each in `crates/vfs-shell/src/machine/builtins.rs`, exposed as `builtins::manual(name)`; the module, private today (`crates/vfs-shell/src/machine/mod.rs:8`), becomes `pub(crate)`.
   - **The rule for a name both a host and the library know.** The host answers that name's `--help` itself. When the host serves a form the library's reader refuses, it prints a manual of its own, which lists every form the line serves through either and, in `Not served`, only the forms neither serves; when it serves no such form, it hands `--help` back and the library's manual is printed. On the vfs host that makes `grep` print `MANUALS['grep']` and `find` hand back, since the host's `find` serves no form the library's does not (READ, `files.rs:280` to `:305`). The rule holds for any host and any name: a manual is true of what the caller's line serves. The test of decision 12 runs each form a manual lists on the host that prints it, so a host manual that calls a served form not served, or the reverse, fails it.
   - **`MANUALS['grep']`** is the library's manual of `grep` with `--include=GLOB` and `--exclude=GLOB` taken out of `Not served` and added as option lines, and a paragraph of the description that says exactly the shape the host serves them in, from the facts under "What the code does today". Its words are fixed here:

```text
      --include=GLOB     with -r, read only the files whose name matches GLOB
      --exclude=GLOB     with -r, skip the files whose name matches GLOB
```

```text
--include and --exclude are served with -r or -R when every FILE is a
directory, or none is given; spelled with '=' only; not with -c; not an
--include after an --exclude; and only for a GLOB of characters, '*', '?'
and brackets such as [a-z] or [!a-z], with no '/', '**', '{', '}', '\',
'[^' or class such as [[:alpha:]]. Any other form of them is refused.
```

   The column of the two option lines is the column `grep`'s manual uses for every option, 26 in the example. The library's manual of `grep` lists `--include` and `--exclude` in `Not served`, as its reader refuses them.
3. **The machine asks the host for a manual only when a line prints that manual, by the request it already uses.** No manual is carried in `Config`, the start document, the binding or the stub: a line that prints no manual sends and decodes not one more byte, and spends not one more instruction. When `man NAME`, `help NAME` or `NAME --help` needs the manual of a `Host` name, the machine sends the host the `Start` request it sends for any host name, with the words `["--help"]`, and reads the replies as `run_host` reads them, but into a buffer, not onto standard output:
   - `Started`, then `Output` replies read by `Feed` with no input and end of input until one carries a status: a status of 0 makes the standard output read the manual; any other status, or an answer that is no `Output`, is no manual;
   - `Library`: the library's manual, `programs::manual(name)`;
   - `Refused` or an error: no manual.
   The buffer is held to the line's memory budget (`hub.fits`), as `stdin_all` holds its bytes (`mod.rs:205`). One function does this, `programs::host_manual(sh, name)` in `crates/vfs-shell/src/programs/mod.rs`. `NAME --help` itself needs no new code in the machine: it is a `Start` with those words today. The host's side needs nothing new but what decision 5 lists: the nine verbs and `grep` answer `--help` from `MANUALS`, and `find` hands it back. The reason: a manual is asked for on a small share of lines, and every line would otherwise pay to carry nine texts; the first review measured that at about 83% of the fuel of `true`.
   **The contract a host meets.** A host that mounts a name as `Host` answers `Start {name, ["--help"], cwd}` in one of two ways: it starts the name, writes that name's manual on standard output in the layout of decision 1, ends with status 0, and has no other effect (no verb called but what printing the manual needs, nothing written); or it answers `Library` and hands it back. Any other answer is read as no manual. The machine sends that `Start` only for a line that names that NAME in `man NAME`, `help NAME` or `NAME --help`, never for `help` with no NAME (decision 7), so a host that does not meet the contract runs its program with the word `--help` only when a caller asks for that name's manual, as `NAME --help` runs it today. The docstring of `ProgramKind::Host` (`crates/vfs-shell/src/machine/mod.rs:98`) states this contract, and the docstring of `Config::programs` (`mod.rs:115`) points to it. No host but vfs's mounts a `Host` name in production, and host tools run through `exec` at a path, not as `Host` names (rulings 53 and 70); the contract is for a host that embeds the machine.
4. **One function finds a manual.** `programs::manual_of(sh, name)` in `crates/vfs-shell/src/programs/mod.rs` answers, in order: for a `Host` name of `sh.programs`, `host_manual`; for a `Library` name of `sh.programs`, `programs::manual(name)`; for `help`, `type` and `command`, `builtins::manual(name)`; otherwise none. `help NAME` and `man` read it. A library program's `--help` prints `programs::manual(name)`, and a host name's `--help` is answered by the host, so the three ways print one text by construction.
5. **`NAME --help` prints the manual on standard output and exits 0, and is read where each reader reads its options.** A word `--help` that a program's reader reaches as an option prints the manual and ends the program, status 0, with nothing on standard error and no file read. Where the reader resolves a long option by its unique prefix (`pure.rs`'s `getopt`, `sed`), `--he` does the same. A `--help` that a reader takes as an option's value (`grep -e --help`, `head -n --help`, `find . -name --help`) is that value, as with GNU. The readers to change, each by one branch:
   - `pure.rs`: `getopt` (`:79`) for `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which`; the entry `unserved("help")` in each `Forms` (`:252`, `:319`, `:369`, `:495`, `:759`, `:805`) becomes a served long option, and `WHICH` (`:825`) gains it;
   - `text.rs`: `cat` (`:51`), `head` and `tail` (`head_tail_options`, `:211`), `wc` (`:460`), `cut` (`:637`), `sort` (`:1060`), `uniq` (`:1289`), `tr` (`:1545`) and `tee` (`:1696`);
   - `files.rs`: `ls` (`:51`), `cp` and `mv` (`copy_or_move`, `:509`), `rm` (`:681`), `mkdir` (`:913`) and `touch` (`:966`); `find` reads `-help` and `--help` as a primary in its expression parser (`primary`, `:264`), as GNU's `find` does, and prints its manual when the expression holds one, before it reads any file;
   - `grep.rs`: the long-option branch (`:62`);
   - `sed.rs`: the `help` arm (`:326`) prints the manual; the manual replaces `USAGE` (`:50`) and `BUGS` (`:93`), so a misuse that prints the usage after its message (`:268`, `:1880`) prints the manual, as GNU's `sed` prints its whole usage there. No corpus record holds `sed`'s usage text (READ: no record under `tests/shell/cases/` holds `Usage:`). `VERSION` (`:94` to `:107`) stays as it is; its own spec decides it.
   On the vfs host, `_getopt` (`programs.py:831`) prints `MANUALS[name]` for the nine verbs; `_grep_form` (`programs.py:358`) reads `--help` as an option inside its word loop, before `--` and not as the value of `-e` or `--regexp`, and before its check for `-r` (`:422`), and `grep` answers it with `MANUALS['grep']`, status 0; `find` hands `--help` back as today (`_find_expression` answers `None`).
6. **A reader stops misreading an option as an operand, in exactly these readers.** Each change has a test (test 11), and each is listed in choice 5.
   - **`touch`** refuses `-d`, `-r`, `-t`, `--date`, `--reference` and `--time`, with their value attached or as the next word, as `touch: option 'FORM' is not supported`, status 1, and creates nothing; FORM is the form without its value (`-d` for `-d x` and `-dx`, `--date` for `--date=x`). It refuses a word that is no form of GNU's `touch` as GNU does, `touch: invalid option -- 'z'` or `touch: unrecognized option '--nosuch'` and `Try 'touch --help' for more information.`, status 1. `-a`, `-m`, `-f`, `-h` and `--no-dereference` stay accepted, and its manual lists them as `accepted and has no effect`; `-c` and `--no-create` are served as today.
   - **`mkdir`** refuses `-m` and `--mode`, with their value attached or as the next word, as `mkdir: option 'FORM' is not supported`, status 1, and creates nothing. Today `-m` is dropped and its value made a directory, and `--mode=755` is refused as `invalid option -- 'o'`.
   - **`tee`** reads `--` as the end of its options and refuses every other option word but `-a`, `--append`, `-i` and `-p`: GNU's forms (`--ignore-interrupts`, `--output-error` with or without `=MODE`) as `tee: option 'FORM' is not supported`, any other as GNU's `tee: invalid option -- 'X'` or `tee: unrecognized option '--X'` and `Try 'tee --help' for more information.`, status 1, writing no file. An option word is a word before `--` that begins with `-` and is not `-`: `tee -` stays a file name, as the corpus case `programs/tee/dash-is-a-file-name` records, and `tee -- --x` writes one file, `--x`. `tee --help` prints the manual (decision 5).
   **Every other form a reader accepts today stays accepted**, and its manual lists it as served or as `accepted and has no effect`: among them `ls`'s `-1`, `-C`, `-x`, `-h`, `-N`, `-U`, `-f` and `--color[=WHEN]`, `cp`'s and `mv`'s `-f`, `-i`, `-p`, `-P`, `-L`, `-d` and `-u`, and `sort`'s `-S SIZE` and `-T DIR`. A form the build finds that a reader accepts and reads as an operand, beyond the three readers above, is not changed here: its manual lists it as the reader treats it, and it is written as a short spec in a work directory of its own under `agents/`, named in the pull request. The reason: a manual's `Not served` paragraph is only true if the reader refuses what it lists, and a form taken as a file name is the worst answer an agent can get; a form with no effect breaks nothing, and refusing it would break lines agents type today, such as `ls -lh` and `cp -p`.

### `help` and `man`

7. **`help` with no operand lists the builtins and asks no host.** Standard output, status 0, exactly:
   - the line `Builtins of this shell; 'help NAME' or 'NAME --help' prints one's manual.`, then a blank line;
   - one line for each name of `sh.programs` and for `help`, `type` and `command`, in byte order: the name padded with spaces to a column of the longest such name plus 2, at least 10, then, for a `Library` name and for `help`, `type` and `command`, the first line of its manual's description (the first line after line 1 that does not begin `  or:  `), and for a `Host` name the text `(served by the host)`;
   - a blank line, the line `Builtins of bash, run as bash 5.3 runs them, with no manual here:`, and the names of `BUILTINS` less those listed above, in byte order, separated by one space and wrapped before a name that would pass column 80.
   On the reference host the first list has 29 lines, 26 names of `programs::NAMES` with `man` and the three; on the vfs host 38, 24 library names, 11 `Host` names and the three. The second list holds 58 names. The listing sends no request: a `Host` name's description would cost a `Start` that runs the host's program, which a host that does not meet the contract of decision 3 would run with `--help` as an operand, and 11 counted requests a listing on the vfs host (choice 7). `help NAME` prints a `Host` name's manual by decision 3.
8. **`help NAME...` prints each manual, in order, and exits as bash's `help` exits.** For each NAME, matched exactly: a manual from `manual_of` is printed on standard output; a builtin of bash without one prints `bash: line N: help: NAME: a builtin of bash, with no manual here` on standard error, and a keyword of bash prints the same with `a keyword of bash`; any other NAME prints ``bash: line N: help: no help topics match `NAME'.  Try `help' to list the builtins.`` on standard error. The status is 0 when at least one NAME printed a manual and 1 otherwise. A word before `--` that begins with `-` and is not `-` is an option: a first word `--help` prints `help`'s own manual with status 2, as bash's builtins answer `--help` (decision 9); `-d`, `-m`, `-s` and any cluster of only those letters print `bash: line N: help: WORD: not supported in this shell`; any other prints `bash: line N: help: WORD: invalid option`; both then print `help: usage: help [NAME]...` and exit 2. The `help` arm moves out of the refusal list at `builtins.rs:338`. (READ: brush's `help.yaml` case "Help for known and unknown topics returns zero" at `cb5e642`, a case run against bash; EXECUTED on bash 3.2.57 here: `help echo nosuch` exits 0, `help nosuch` exits 1 with ``no help topics match `nosuch'``, `help -x` exits 2 with `-x: invalid option` and a usage line.)
9. **`type --help` and `command --help` print their manuals with status 2.** A first word `--help` prints the manual and returns 2, as bash's builtins do (READ: the reference clone of brush at `cb5e642`, `brush-core/src/builtins.rs:139`, which answers a builtin's `--help` on standard output with the status of a misuse, and `brush-shell/tests/cases/compat/builtins/cd.yaml:183` and `:201`, cases run against bash, which pin `cd --help` on standard output and equal to `help cd`; MIT license. Not run on bash 5.3: bash 3.2.57 here predates a builtin's `--help` and answers `cd --help` as an invalid option, EXECUTED). Every other builtin of bash answers `--help` as today; [the cut spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) gives them manuals.
10. **`man` is a library program in `pure.rs`, added to `programs::NAMES`.**
    - `man NAME...` prints `manual_of` for each NAME on standard output, in order, and exits 0.
    - A NAME with none prints `No manual entry for NAME` on standard error, and the status is 16 when any NAME had none.
    - A first operand of digits only is a section only when a NAME follows it, and is then ignored: `man 1 sort` prints `sort`'s manual. `man 1` alone reads `1` as a NAME, prints `No manual entry for 1` and exits 16.
    - `man` with no operand prints `What manual page do you want?` and `For example, try 'man man'.` on standard error, status 1.
    - `--help` prints `man`'s manual, status 0; `--` ends options; any other word that begins with `-` and is not `-` prints `man: option 'WORD' is not supported`, status 1, since the shell serves none of man-db's options and listing sixty forms tells an agent nothing more than one line.
    The messages and statuses are man-db's (INFERRED from man-db's documented messages and exit statuses; not run). So `man NAME` prints what `help NAME` prints whenever `help NAME` prints a manual (choice 2).

### The manuals of this pull request

11. **The 35 builtins of vfs and `help`, `type` and `command` each have a manual in the layout of decision 1, and five are fixed here word for word.** The five are those this spec adds or rewrites whole, with option text at column 16; `type`'s and `which`'s describe the answers the naming spec gives:

```text
Usage: help [NAME]...
Print the manual of each builtin NAME, or list the builtins.

With no NAME, list each builtin of this shell with the first line of its
description, or '(served by the host)' for one whose manual the host
holds, then the builtins of bash with no manual here. Each NAME is matched
exactly. 'NAME --help' and 'man NAME' print the same manual.

      --help   print this manual and exit

Not served: -d, -m, -s.
```

```text
Usage: type [-afptP] NAME...
Print what each NAME is: a keyword, a function or a builtin.

No command word of this shell is a file, so no NAME is found as one.

  -a           print every reading of NAME, not only the first
  -f           accepted and has no effect: a function is still read
  -p           print nothing, as no NAME is a file; exit 0 when NAME is found
  -P           look for NAME as a file on PATH, which finds none: exit 1
  -t           print one word for NAME: keyword, function or builtin
      --help   print this manual and exit
```

```text
Usage: command [-pVv] NAME [ARG]...
Run NAME with each ARG and pass over a function of that name.

With -v or -V, run nothing and say what each NAME is instead.

  -p           accepted and has no effect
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

The other 33 are the 24 library programs and the nine verbs, with `grep` written twice: once in the library, once in `MANUALS` for the vfs host (decision 2). Each part of each comes from a fixed source:

| Part | Its source |
|---|---|
| The synopsis | Interface: the program's name and its operands in GNU's notation (`[OPTION]... [FILE]...`), the same notation every GNU usage line and `USAGE[name]` already use; for a verb with no Unix name, `USAGE[name]` as it stands |
| The description | Prose: what the program does here, written from its code and its tests in one sentence of at most 68 columns, then any difference the reference page states for it (`documentation/reference/shell.md`, "The Programs", which the naming spec renames "The Builtins"), such as `ls -l`'s columns or `seq`'s 64-bit integers. `find`'s operators are named here, served and not, since they are not options |
| The options | Interface: exactly the forms the reader that prints the manual accepts, read from that reader, each with GNU's spelling and value name. Prose: each option's text, written from what the reader does with it; a form taken with no effect says `accepted and has no effect` |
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
  -S SIZE, -T DIR        accepted and has no effect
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

### Holding a manual to its reader

12. **A test runs every form each manual lists, on the host that prints it, by a stated grammar and a stated count.**
    - **The forms.** A manual's forms are read from two places. An option line's forms are the items before its text column, separated by `, `; an option line whose forms reach the column holds forms only, and its text is on the next line. Each item is a form and an optional value name: `-o FILE` is the form `-o` with the value name `FILE`; `--key=KEYDEF` is `--key` with `KEYDEF`; `--color[=WHEN]` is `--color` with no value given; `-c` is `-c` with none. A short form written on the same line as a long form that names a value takes that value: in `-k, --key=KEYDEF`, `-k` takes `KEYDEF`. A form written `-NUM` is run as `-1`. The `--help` line, and `find`'s `-help`, are not run. A `Not served` paragraph's forms are its items between `Not served: ` and the closing `.`, separated by `, ` across its continuation lines, each run with no value. A `Not served` paragraph whose text names no form, as `man`'s, is held by test 6 instead.
    - **The line.** Each form runs as one line, `NAME FORM VALUE TAIL`, with VALUE attached by `=` where the manual writes `=` and as the next word otherwise, and quoted so the shell expands nothing in it. VALUE comes from a table in the test of one value per value name (`FILE` is `/w/a.txt`, `GLOB` is `*.txt`, `KEYDEF` is `1`, and so on); a value name not in the table fails the test by name. TAIL comes from a table in the test of one operand list per program (`grep`: `-r needle /w`; `sort` and `cat`: `/w/a.txt`; `find`: the form after `/w`; `env`: none; and so on), so that a form served only with another (`--include` with `-r`) is run with it.
    - **The verdict.** A form is refused when its standard error holds `invalid option`, `unrecognized option`, `is not supported`, `unknown predicate` or `ambiguous`, in a message that names the form: its spelling, or for a short form its letter in quotes. The test counts the served forms refused and the `Not served` forms accepted, and both counts must be 0.
    - **The two legs.** On the reference host it runs every library manual, each line in a fresh world, which the memory host builds in the test process. On the vfs host it runs only the manuals of the names the vfs host itself serves, the nine verbs, `grep` and `find`, since every other manual the vfs host prints is printed by the same library reader the reference-host leg runs. It runs one world per manual there, rebuilt after each line of a program the test's TAIL table marks as writing (`grant`, `revoke`, `edit`, `mkedge`, `rmedge`). The vfs-host leg also runs four fixed lines for `MANUALS['grep']`'s paragraph and counts each refused: `grep -rc --include='*.txt' needle /w`, `grep -r --include '*.txt' needle /w`, `grep -r --exclude='*.md' --include='*.txt' needle /w` and `grep -r --include='*.txt' needle /w/a.txt`.
    - **The count.** Each leg counts the lines it runs and asserts the count against a literal in the test, which the build sets to the number of forms its manuals hold (the vfs-host leg's literal includes the four fixed lines). A manual that gains or loses a form changes the literal in the same commit; a grammar that reads fewer forms than the manuals hold fails the test. The vfs-host leg is about 190 lines: 24 forms of the nine verbs today (READ, `_HELP` at `programs.py:68`), about 80 forms each for GNU's `grep` and `find` (INFERRED from knowledge of their option lists, not read), and the four fixed lines; at the second review's measurements, 11 worlds and about 190 lines on standing worlds, with five rebuilds, cost about 15 seconds of one worker (INFERRED), so the vfs-host leg is marked `slow` (choice 8). The reference-host leg runs in `cargo test`, which has no such marker; its cost is not measured here, and the build records its count and its time in the pull request.
    The reason: decision 11 makes each manual's lists exactly what the line serves and refuses, and only running them keeps the text from drifting when a reader changes.
13. **`src/vfs/shell/programs.py` may pass its line ceiling.** It stands at 976 lines of the 1,000 `tests/lint/test_code_shape.py:93` holds; the nine manuals and `grep`'s, with its paragraph on `--include`, add about 80. If it passes, its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30`) is raised to its count in the same commit (ruling 74). The manuals stay beside their code; they are not moved to a module of their own.

## Cost

Nothing here reads or writes storage, takes a lock or adds a statement.

- **Per line that prints no manual (the reference deployment's 150,000 lines a day at most).** Zero: the start document, the configuration and the binding are unchanged, so not one byte more is encoded or decoded and not one instruction more is spent. Today `true` spends 406,221 instructions on the vfs host (EXECUTED); the build measures it again on its branch with the same toolchain and records both counts in the pull request, and test 17 pins that the host's manuals cost such a line nothing. The design the first review measured, the nine manuals carried on every line, would have added about 331,658 instructions and about 2,212 bytes to every line (EXECUTED by that review), about 5×10^10 instructions a day at 150,000 lines; it is not taken.
- **Per line that prints a manual.** A library name's manual: no request, read from the module's data. A host name's manual (`help search`, `man grep` on the vfs host, `search --help`): one `Start`, which counts one against `verb_calls`, and one `Feed`, which does not, as any start of that name costs today; no verb. Today `search --help` spends 545,381 instructions (EXECUTED). `help` with no operand: no request (decision 7), so a caller's low `verb_calls` cannot end it.
- **The module.** The library's manuals are read-only data: about 26 manuals of 1 to 2.5 KB, about 50 KB (INFERRED), against a module memory budget of 256 MiB and a wheel budget of 50 MB (`scripts/ci.sh:25`). Read-only data is laid into memory when the module is instantiated, which executes no counted instruction (INFERRED; the build's measurement above is the check, and test 17 reaches the host's manuals, not the library's).
- **The test suite.** Test 14 is marked `slow` (decision 12). Test 12 runs 36 lines on one world, about 1.5 seconds of one worker (INFERRED from the 41 ms a line above).

## Left as it is

- **The other builtins of bash** answer `--help` as today and are listed by `help` without a manual; [their own spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) writes their manuals.
- **`help -d`, `-m`, `-s`, and a NAME read as a pattern or a prefix,** as bash's `help` reads one, are not served: bash's `help ec` prints `echo`'s help (EXECUTED on bash 3.2.57 here), and here it matches nothing.
- **`--version`** answers as today: `sed` prints its version text (`sed.rs:94` to `:107`), and the others refuse it. What a builtin's `--version` prints is [a spec of its own](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- **Forms accepted with no effect** stay accepted (decision 6); a reader that comes to serve one, or to refuse it, is the option-reader draft's.
- **A form found beyond decision 6's three readers** that a reader reads as an operand is a spec of its own (decision 6).

## Tests

Each is written before the code it pins and seen failing for the reason named. Each counts output bytes, lines, statuses, requests or instructions; none reads a clock.

1. `crates/vfs-shell/tests/manuals.rs::every_builtin_prints_one_manual_three_ways` (new file): for each name of `programs::NAMES` on the reference host, `NAME --help`, `help NAME` and `man NAME` give equal standard output, statuses 0, 0 and 0, and empty standard error, and line 1 begins `Usage: NAME `. 26 names. Fails today: `--help` is refused and `help` and `man` are not served.
2. `manuals.rs::every_manual_keeps_the_layout`: for each name of `programs::NAMES` and for `help`, `type` and `command`, the standard output of `help NAME` on the reference host, 29 manuals, keeps the layout: every line is ASCII, at most 80 columns and has no trailing space; the first description line is at most 68 columns; the options paragraph follows one blank line and ends with the `--help` line; a `Not served: ` paragraph, where present, is last and ends with `.`; the text ends in one newline.
3. `manuals.rs::help_lists_every_builtin_once`: on the reference host, the first list of `help` has one line per name of `programs::NAMES` plus `help`, `type` and `command`, 29 lines, each name once and in byte order; the second list holds each of the other 58 names of `BUILTINS` once; no line passes 80 columns; status 0; no request.
4. `manuals.rs::help_answers_a_builtin_of_bash_a_keyword_and_an_unknown_name`: `help cd`, `help if` and `help nosuch` each print their line of decision 8 on standard error, nothing on standard output, status 1; `help sort cd` prints `sort`'s manual and status 0.
5. `manuals.rs::help_type_and_command_take_help_as_bash_does`: `help --help`, `type --help` and `command --help` each print that manual on standard output with status 2; `help -d sort` and `help -x` print their two lines of decision 8 and status 2.
6. `manuals.rs::man_answers_as_man_db`: `man 1 sort` equals `help sort`; `man cd` and `man 1` print `No manual entry for cd\n` and `No manual entry for 1\n` with status 16; `man` alone prints its two lines with status 1; `man -k sort` prints `man: option '-k' is not supported\n` with status 1.
7. `manuals.rs::a_help_word_is_the_manual_as_an_option_and_the_value_as_a_value`: `grep --help` prints `grep`'s manual with status 0, and in the same test `printf 'a --help b\n' | grep -e --help` prints the line with status 0, `head -n --help` prints `head: invalid number of lines: ‘--help’` with status 1, and `find . -name --help` prints nothing with status 0. Fails today on its first line; the other three are the guards the change must keep.
8. `manuals.rs::a_manual_asks_the_host_once_or_not_at_all`: the lines `help sort`, `sort --help`, `man sort`, `type sort` and `which sort` send zero requests to the reference host (`outcome.requests` empty); with `shout` mounted as a `Host` name whose program prints a manual for `--help`, `help` alone sends zero requests and lists `shout` with `(served by the host)`, and `help shout` sends exactly one `Start` and prints that manual; with `grep` mounted as a `Host` name that is handed back, `help grep` sends exactly one `Start` and prints the library's manual.
9. `crates/vfs-shell/src/programs/mod.rs` unit test `every_name_has_a_manual`: `manual(name)` is some for each of `NAMES` and none for a name outside it.
10. `manuals.rs::every_listed_form_runs_as_its_manual_says` (decision 12, the reference-host leg): for each library manual, zero served forms refused and zero `Not served` forms accepted, and the count of lines run equals the test's literal. A unit of the test's form reader pins its grammar on `-S SIZE, -T DIR`, `-c, -C`, `-k, --key=KEYDEF` (two forms, both with `KEYDEF`), `--color[=WHEN]`, a wrapped option line, and a wrapped `Not served` paragraph.
11. `manuals.rs::readers_stop_reading_an_option_as_an_operand` (decision 6): `touch -d x f` prints `touch: option '-d' is not supported` with status 1 and creates neither `x` nor `f`; `touch -t 202601010000 f`, `touch -r x f` and `touch --date=x f` are refused the same way and create nothing; `touch --nosuch f` prints `touch: unrecognized option '--nosuch'` with status 1 and creates nothing; `touch -a f` creates `f` with status 0; `mkdir -m 755 d` prints `mkdir: option '-m' is not supported` with status 1 and creates no directory, and `mkdir --mode=755 d` prints `mkdir: option '--mode' is not supported`; `tee --nosuch < /dev/null` is refused with status 1 and creates no file; `tee --output-error < /dev/null` prints `tee: option '--output-error' is not supported` with status 1; `tee - < /dev/null` creates a file named `-`; `tee -- --x < /dev/null` creates `--x` and no file named `--`; `ls -lh /` and, in a world holding a file `a`, `cp -p a b` exit 0 as today. Fails today on its first line.
12. `tests/shell/test_programs.py::test_every_host_builtin_prints_one_manual_three_ways` (replaces `test_each_program_prints_its_help_and_exits_zero`, `:494`): on the vfs host through `fs.cli`, on one world, for each name of `PROGRAMS`, 11 names, and for `sort` as a library name of the vfs host, `NAME --help`, `help NAME` and `man NAME` give equal standard output, each with status 0 and empty standard error, and line 1 begins `Usage: NAME `. 36 lines. The other library names print the same Rust constant on every host, which test 1 holds.
13. `test_programs.py::test_the_vfs_hosts_manuals_are_the_ones_it_prints`: for each of the nine and for `grep`, `help NAME` prints `MANUALS[name]` exactly, and `MANUALS[name]` keeps the layout as test 2 checks it; `grep --help` lists `--include=GLOB` and `--exclude=GLOB` among its options and not in `Not served`, and holds the paragraph of decision 2.
14. `test_programs.py::test_every_listed_form_runs_as_its_manual_says_on_the_vfs_host` (decision 12, the vfs-host leg, marked `slow`): for each manual of the nine verbs, `grep` and `find` as the vfs host prints them, zero served forms refused and zero `Not served` forms accepted; each of the four fixed lines of `grep` refused; and the count of lines run equals the test's literal. A `MANUALS['grep']` that listed `--include` as not served, or the library's manual printed for `grep` on the vfs host, fails it.
15. `test_programs.py::test_help_lists_the_builtins_of_the_vfs_host`: the first list of `help` has 38 lines, one per name of `library_programs()` and `PROGRAMS` and for `help`, `type` and `command`, and the 11 lines of `PROGRAMS` read `(served by the host)`.
16. `test_programs.py::test_a_manual_on_the_vfs_host_costs_one_start_and_no_verb`: with every verb of the file system spied and `_Host._start` counted, `help search` prints `MANUALS['search']`, calls no verb and starts once; `help` alone starts nothing and calls no verb; `sort --help`, `man sort` and `type grep` start nothing and call no verb.
17. `tests/shell/test_host.py::test_the_hosts_manuals_cost_a_line_that_prints_none_nothing` (decision 3): the lines `true` and `printf 'b\na\n' | sort` give equal `fuel_used` and an equal count of `_Host._start` calls with `programs.MANUALS` as built and with each of its entries replaced by a text of 65,536 bytes; and `help search` spends more instructions with the long text than with the built one, which shows the test can see a manual's cost. Fails today: `MANUALS` does not exist.

## Scope

One pull request, green at its end, the second of two, built on [the naming spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md)'s. Green means, each in the pull request's CI: `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`; the extension reinstalled with `uv sync --all-extras --group dev --reinstall-package vfs-py` before the Python tests run, since every Python test here runs the rebuilt module; the Python suite, `ruff check`, `ruff format --check` and `ty check`; and `scripts/docs.sh check` for the reference page and the docstrings. Locally the build runs the small gate the pass's rules name: the test files it touches, the lint tests, and `cargo test -p vfs-shell`. No corpus case changes: no record under `tests/shell/cases/` holds a `--help`, `help` or `man` line, and the `tee` case of `-` keeps its answer (READ).

In:
- `crates/vfs-shell/src/machine/builtins.rs` (`help`, the `--help` of `type` and `command`, the three manuals), `crates/vfs-shell/src/machine/mod.rs` (`builtins` made `pub(crate)`; the contract of decision 3 in the docstrings of `ProgramKind::Host` and `Config::programs`).
- `crates/vfs-shell/src/programs/mod.rs` (`NAMES` gains `man`; `manual`, `manual_of`, `host_manual`; the `--help` helper), `pure.rs` (`getopt`, `which`'s `--help`, `man`, their manuals), `text.rs`, `files.rs`, `grep.rs`, `sed.rs` (each reader's `--help`, each manual, the refusals of `touch`, `mkdir` and `tee`).
- `src/vfs/shell/programs.py` (`MANUALS` replaces `_HELP` and holds `grep`'s, `_getopt` prints it, `_grep_form` reads `--help`), `tests/lint/allowlist.py` if decision 13 applies.
- The tests above, `documentation/reference/shell.md`.

Not touched: `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `src/vfs/_native.pyi` and `crates/vfs-shell/src/host/memory.rs`, since no manual is carried at a line's start (decision 3).

Out:
- `type`, `command -v`, `builtin` and `which` naming a builtin: [the naming spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md).
- Manuals for the other 58 builtins of bash, and their `--help`: [their spec](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md).
- What `--version` prints, `sed`'s banner included: [its spec](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- One option reader and the long forms it would serve: the option-reader draft.
- A reader beyond `touch`, `mkdir` and `tee` that reads an option as an operand: a spec of its own (decision 6).

## What the docs must say

`documentation/reference/shell.md`:
- "The Builtins", as the naming spec renames "The Programs", says that `NAME --help`, `help NAME` and `man NAME` print a builtin's manual, which lists the forms the line serves and, last, the forms GNU's program has that the line does not serve, and that `help` alone lists the builtins. `man` joins the list of names: it is the builtin this change adds. No page of release notes exists before the first release, so this list carries it, and the first release's notes list it (ruling 70).
- The same section says that `touch` refuses `-d`, `-r` and `-t`, `mkdir` refuses `-m`, and `tee` refuses an option it does not serve, where each took the option or its value as a file before.
- "`grep -r` and `find`" says that `grep --help` on vfs lists `--include` and `--exclude` with the shape they are served in.
- "The verbs with no Unix name" says that each prints its manual with `--help`.
- "The Language" says that bash's own builtins run as bash runs them and have no manual here yet, so `help cd` says so.

The docstrings of `ProgramKind::Host` and `Config::programs` carry the host's contract (decision 3). The glossary gains no term.

## Earlier decisions this reverses

- **[The program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), its outcome, for the shell's own command words:** `cat /.vfs/bin/grep` reading a shipped manual. A builtin prints its own manual with `--help`, `help` and `man`. The naming spec reverses the same spec's paths.
- **[The bash-refusals spec](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md), decision 10, its refusal of `help`:** `help` now prints manuals. Its line that `help` prints the shell's own text, since bash's would be copied, stands and is carried by decision 1.
- **`sed --help`'s text**, which reproduced GNU sed's own help and bug-report line (`sed.rs:50`, `:93`); `sed`'s manual is written for vfs in the common layout.
- **`touch`, `mkdir` and `tee` taking an option or its value as a file name** (decision 6).

## Answers to the reviews

The first review read the second pass's predecessor at `ceed228a`; the second read the second pass at `a83999ac`. Their numbers are mapped under "Numbers from the earlier passes".

- **First review, H1** (`grep`'s manual on the vfs host). Taken: decision 2's rule for a name both a host and the library know, `MANUALS['grep']`, `_grep_form` reading `--help` (decision 5), and tests 13 and 14.
- **First review, M1** (a manual's cost on every line). Taken: decision 3 asks the host only when a manual is printed; the configuration, the wire, the binding and the stub are not touched. Cost states 406,221 instructions for `true` today and zero added, and test 17 pins it by count.
- **First review, M2** (manuals held to readers). Taken: decision 12 and tests 10 and 14.
- **First review, M3** (copying). Taken: decision 1 draws the line between interface and prose; `sed --version` is a spec of its own.
- **First review, L1 to L9.** Taken: five manuals fixed, 33 others from fixed sources (decision 11); `man 1` alone is a NAME (decision 10, test 6); each claim about bash and man-db carries its label; tests 7 and 16 each pin a new behaviour beside the guard; Scope names the whole gate; the corpus image's releases (decision 11); the option-reader and program-table specs name this one in their Builds on; the reference page carries `man` until release notes exist; `mod.rs:28`.
- **Second review, H1** (which accepted forms are refused). Taken as written: decision 6 changes exactly `touch`'s `-d`, `-r`, `-t` and their long forms with `--time`, a word that is no form of GNU's `touch`, `mkdir`'s `-m` and `--mode`, and `tee`'s option words, with `tee -` a file name and `tee --` the end of options; every form accepted today with no effect stays accepted and is listed `accepted and has no effect`; the open clause is gone, and a form found beyond these is a spec of its own. Each newly refused form is listed in choice 5.
- **Second review, M1** (the form-running test's count and value rule). Taken as written: decision 12 runs the vfs-host leg for the nine verbs, `grep` and `find` only, one world per manual, rebuilt after a line that writes; it states the grammar of forms and value names and the rule that a short form takes its long form's value; each leg asserts its count of lines against a literal; the vfs-host leg is about 190 lines and about 15 seconds, and is marked `slow`. Test 12, which ran 105 lines on the vfs host, runs 36 for the same reason.
- **Second review, L1** (`--include` and `--exclude` served more narrowly than "with -r"). Taken: decision 2 fixes `MANUALS['grep']`'s option lines and a paragraph that says the exact shape served, read from `_grep_form` and `glob_safe`; test 14 runs four fixed lines outside that shape and counts each refused.
- **Second review, L2** (the host's contract). Taken: decision 3 states it, and the docstrings of `ProgramKind::Host` and `Config::programs` carry it. `help` with no NAME runs no host program on any host (decision 7, choice 7), which also removes the review's note that a caller's `verb_calls` below 11 ends `help` with status 137.
- **Second review, L3** ("copied or paraphrased"). Taken: decision 1 says it in the review's words.
- **Second review, L4** (test 13 pinned two readers). Taken: test 11 pins every change of decision 6 and two forms that stay accepted.
- **Second review, its notes.** Test 17 reaches the host's manuals and not the library's, which Cost says. The cut under its question 5 is taken: the naming is [its own spec and pull request](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md), and this one is built on it.

## Numbers from the earlier passes

The reviews cite the second pass's numbers. Those that moved here:

| Second pass | Here |
|---|---|
| Decisions 6, 7, 8, 9, 10 | Decisions 1, 2, 3, 4, 5 |
| Decision 11 | Decision 6, rewritten and bounded |
| Decision 12 | Decision 7, rewritten: no host is asked |
| Decisions 13, 14, 15 | Decisions 8, 9, 10 |
| Decision 17 | Decision 11 |
| Decision 19 | Decision 12, rewritten |
| Decision 20 | Decision 13 |
| Tests 1, 2, 3 | Tests 1, 2, 3 |
| Tests 6 to 13 | Tests 4 to 11 |
| Tests 15 to 19 | Tests 12 to 16 |
| Test 21 | Test 17 |
| Choices 2, 3 | Choices 1, 2 |
| Choices 5, 6, 7, 8 | Choices 3, 4, 5, 6 |

Decisions 1 to 5, 16 and 18, tests 4, 5, 14, 20 and 22, and choices 1 and 4 of the second pass are in the naming spec, whose own table maps every number.

## Not checked

- GNU's option lists were not gathered for the library programs; the `sort` example's list, and the estimate of about 80 forms each for `grep` and `find`, are from knowledge of GNU coreutils, grep and findutils, not read from a source. The build reads each from GNU's documentation for the corpus image's release and sets the test's literals from the manuals it writes.
- bash 5.3's status for a builtin's `--help` was not run here: Docker was not started, and bash 3.2.57 on this machine predates it. It is read from brush's code and its cases, which are run against bash.
- man-db's messages and statuses were not run.
- The fuel of `true` after the change is not measured until the build; zero added rests on no manual reaching the line's start, and on read-only data costing no counted instruction (INFERRED), which the build's measurement checks.
- Whether a reader beyond `touch`, `mkdir` and `tee` reads an option's value as an operand: the second review ran 230 short GNU forms of 21 library programs and found those three and the no-effect forms of `ls`, `cp`, `mv` and `touch` (EXECUTED by that review); long forms were not swept.
- The cost of the reference-host leg of decision 12 in `cargo test`.
- The exact width of the longest synopsis and description of the 33 manuals not written here.
- Whether `man NAME` is typed often enough to warrant serving `man -k`.

## Choices to confirm

1. **Where a manual's text lives.** Options: beside the code that serves the name, printed by `--help` and by `help NAME`, in GNU's layout, with a form GNU has and the line does not serve listed as not served; or one table in one place. Taken: beside the code, the recommended side, carried by decisions 1 to 4; a host's manuals stay in the host and are asked for only when printed (decision 3).
2. **`man`.** Options: `man NAME` prints what `help NAME` prints; or `man` stays unknown. Taken: the first, the recommended side (decision 10).
3. **A name both a host and the library know.** Options: the host answers its `--help`, with a manual of its own when it serves a form the library refuses, else by handing back; or the library's manual always, with the host's extra forms named in it as conditional; or the reference page alone saying what the host adds. Taken: the first (decision 2), as the first review's H1 directs; it is the one where the printed text is true of the line on every host.
4. **How the machine reaches a host's manual.** Options: the `Start` and `Feed` it already sends, only when a manual is printed; the manuals carried in every line's start document; or a new request kind that fetches every manual at once. Taken: the first (decision 3), as the first review's M1 directs: zero cost on a line that prints none, no change to the wire, and one `Start` a host manual.
5. **A reader that reads an option or its value as an operand.** Options: refuse exactly the forms that do so in `touch`, `mkdir` and `tee`, and keep every form accepted with no effect; or refuse every GNU form a reader accepts without serving it. Taken: the first (decision 6), as the second review's H1 directs. The forms newly refused, each with status 1 and nothing created or written:
   - `touch -d`, `-r`, `-t`, `--date`, `--reference`, `--time`, with a value attached or as the next word: `option 'FORM' is not supported`;
   - `touch` with a word that is no form of GNU's `touch`: GNU's `invalid option` or `unrecognized option`;
   - `mkdir -m`, `--mode`, with a value attached or as the next word: `option 'FORM' is not supported`;
   - `tee --ignore-interrupts`, `--output-error`, with or without `=MODE`: `option 'FORM' is not supported`;
   - `tee` with any other option word but `-a`, `--append`, `-i` and `-p`, before `--`: GNU's `invalid option` or `unrecognized option`.
6. **`man 1` with no NAME.** Options: read `1` as a NAME, `No manual entry for 1`, status 16; or as a section with no NAME, the no-operand answer, status 1. Taken: the first (decision 10): a section is a section only before a NAME.
7. **What `help` with no NAME prints for a `Host` name.** Options: `(served by the host)`, with no request; or the first line of the host's manual, fetched by one `Start` for each `Host` name, 11 on the vfs host, which runs a host program that ignores `--help` with `--help` as its operand. Taken: the first (decision 7), as the second review's L2 points to: a listing runs nothing and costs no verb call, and `help NAME` prints the host's manual on request.
8. **The vfs-host leg of the form-running test.** Options: the nine verbs, `grep` and `find` on one world each, marked `slow`; or every manual the vfs host prints, in a fresh world a line. Taken: the first (decision 12), as the second review's M1 directs: the other manuals are printed by the library reader the reference-host leg runs, and the second costs minutes of one worker.

## One line

A builtin of the shell prints its own manual with `--help`, `help` and `man`, true of what the line serves, fetched from a host only when that name's manual is asked for, and held to its reader by a test that runs every form it lists, so a line that asks costs no verb and a line that does not costs nothing.
