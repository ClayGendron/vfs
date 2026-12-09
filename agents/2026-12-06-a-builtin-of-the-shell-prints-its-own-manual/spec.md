# A builtin of the shell prints its own manual

Amended on 2026-12-09 to [its third review](reviews/2026-12-06-spec-review-3.md) and to decision 4 of [the scope spec of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), and no longer held. It awaits a fourth review, and nothing is built. Every open choice is decided below. It now holds the whole of the manuals: [the manuals of bash's builtins](../2026-12-06-the-builtins-of-bash-print-their-manuals-through-help/spec.md) and [what `--version` prints](../2026-12-06-what-a-builtin-prints-for-version/spec.md) are folded in as decisions 13 to 15 and 9, and those two directories are kept for their history only; one spec leaves nothing to reconcile between three. It is built in three parts on three branches (section "The build in three parts"): A, the machinery with a stub manual for every name, mergeable first; B, the texts of the library programs; C, the texts of bash's builtins, its keywords and the refused words. It is built after [the one option reader](../2026-12-04-the-shell-has-one-option-reader/spec.md), which is being built now, and checked against the tree at `0f5a92e2`; every `path:line` below is at that tree.

The text of the second pass, which the three reviews read, is in git history at `fa7874e1`. The table under "Answers to the third review" maps each finding to the decision that answers it.

## The outcome wanted

`sort --help`, `help sort` and `man sort` print one text, `sort`'s manual, and exit 0. `cd --help` prints `cd`'s manual and exits 2, as bash's builtins do; `help eval` says that this shell refuses `eval` and why. `help` alone lists every name that has a manual. `sed --version` prints one line naming the vfs shell and its version, and a second saying it serves a subset of GNU sed's options; no GNU banner, copyright or version number is printed anywhere. Every manual is the project's own text and is short: an agent pays for each token it reads. A test holds each manual's option list to what the one option reader declares for that program, so a manual cannot list a form the line refuses, or call refused a form the line serves. A line that prints no manual sends nothing more and pays nothing more.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md)).
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7, ruling 53 of [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md)). A builtin's own `--help`, or `help NAME`, prints its manual. No manual file is served at a path.
3. **Ruled on 2026-12-09: every builtin prints its own manual** (decision 4 of the scope spec). `--help`, `help` and `man` answer for every library program and every bash builtin the shell has, and `--version` answers the same way everywhere.
4. **Ruled on 2026-12-09: `eval`, `source`, `trap`, `exec` with redirections and the job-control words stay refused; `awk` and fifteen other programs answer 127** (decisions 2 and 3 of the scope spec).

## Builds on

- **The naming, built.** [The naming spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md) landed: `type grep` prints `grep is a shell builtin`, `which grep` prints nothing and exits 1 (`crates/vfs-shell/src/programs/mod.rs:6` to `:9`, `src/vfs/shell/programs.py:3` to `:4`, `documentation/reference/shell.md:78` to `:86`, READ). [The rename of the code's identifiers](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md) is not built; nothing here waits on it.
- **The one option reader, being built.** Its spec moves `pure.rs`'s `getopt` (`crates/vfs-shell/src/programs/pure.rs:80`) to `programs/mod.rs` and ports every library program to it. Its tables are what this spec needs: `pure.rs` declares, per program, a `Forms` of served short flags, short options with a value, long forms with their letter and whether they take a value, and unserved short and long forms (`pure.rs:36` to `:69`, READ). This spec requires one thing of the landed reader: each program's `Forms` is a `static` reachable by name. If the reader lands without such a lookup, part A adds `programs::declared(name) -> Option<&'static Forms>`, one arm a program.
- **The rest of the program table, being built.** [Its spec](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) adds `date`, `whoami`, `hostname`, `uname`, `sleep`, `timeout`, `stat`, `file`, `tree`, `rg` and `xargs` to `programs::NAMES`, and `env` running a command. Each needs a manual. Whichever of that build and part A lands second adds a stub entry for each such name (decision 5); part B writes the text of every name in `NAMES` at its base.
- **The shell machine.** `BUILTINS` holds 61 names and `KEYWORDS` 22 (`crates/vfs-shell/src/machine/builtins.rs:21`, `:89`, READ). `help` and nine others answer `not supported in this shell` with status 1 (`builtins.rs:347` to `:351`); a word of `syntax::REFUSED` that reaches `run` answers `refused: REASON` (`:352` to `:358`). Twelve words are refused when the line is parsed, each with its reason (`crates/vfs-shell/src/syntax/parser.rs:19` to `:47`), and `coproc` is refused by the parser too (`parser.rs:644` to `:648`). The module `builtins` is private (`crates/vfs-shell/src/machine/mod.rs:8`).
- **The library.** `programs::NAMES` holds 26 names (`mod.rs:27` to `:31`). `sed` prints GNU sed's own help, bug-report line and fourteen-line version banner (`sed.rs:50`, `:93` to `:107`).
- **The vfs host.** `PROGRAMS` holds `grep`, `find` and the nine verbs with no Unix name (`src/vfs/shell/programs.py:295`). `grep` and `find` are served from the indexed verbs in `src/vfs/shell/served.py` and hand back to the library any form they do not serve: `_grep_form` answers `None` for a long option it does not know (`served.py:305`), `--help` among them, and `_find_expression` likewise. The nine verbs read their options through `_getopt` and print `USAGE[name] + _HELP[name]` for `--help` (`programs.py:44`, `:58`, `:341` to `:342`). The extension already exports the library's names as `SHELL_PROGRAMS` (`crates/vfs-core/src/python.rs:709`), which links `vfs-shell` natively (`crates/vfs-core/Cargo.toml:21`).

## Terms

- **Builtin.** A command word the shell runs itself, at no path: a builtin of bash (`BUILTINS`) or a name of the line's program table (`sh.programs`).
- **Manual.** A name's own text in the layout of decision 2, printed by `NAME --help`, `help NAME` and `man NAME`.
- **Form.** One spelling of an option as a caller types it: `-k`, `--key`, `-name`.
- **Value name.** The upper-case word a manual writes after a form for the value it takes: `KEYDEF`, `FILE`.
- **Stub.** The placeholder entry part A writes for a name whose text part B or C writes (decision 5).

## What the code does today

Run on 2026-12-06 through `fs.cli` by [the probe](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/probes/what_the_shell_answers_today.py) (EXECUTED then; the code paths cited are unchanged at `0f5a92e2`, READ): `help` and `help cd` answer `help: not supported in this shell` with status 1; `man grep` answers 127; `grep --help`, `cat --help`, `sort --help`, `seq --help`, `which --help` and `find --help` each refuse `--help` in their reader's own words, four ways in all, each telling the caller to try `--help`; `sed --help` prints GNU sed's own text; the nine verbs print their usage and help; `cd --help` answers `cd: --help: No such file or directory`.

Asked of bash 5.3 in the corpus image on 2026-12-09 (EXECUTED, `debian:pinned`): `cd --help`, `export --help`, `eval --help`, `exit --help`, `return --help`, `break --help`, `kill --help`, `local --help`, `command --help`, `type --help` and `help --help` print the builtin's help on standard output and exit 2; `cd --he` is `--: invalid option`, so a builtin of bash reads `--help` only whole; `:`, `true`, `test` and `echo` exit 0 and `false` 1, since they read no options (`echo --help` prints `--help`); `help` alone exits 0; `help nosuch` exits 1; `help cd nosuch` exits 0; `help -x` exits 2 with `-x: invalid option` and a usage line; `sort --version`'s first line is `sort (GNU coreutils) 9.12`; `compgen -b` lists 61 builtins.

## The problem

An agent learns a command by asking it, with `--help`, `help` or `man`. Today most names refuse the question while telling the agent to ask it. A manual that is wrong is worse than none: one that lists a form as served when the line refuses it costs a failed line, and one that omits a served form sends the agent the long way round. The third review found that the second pass could not hold its manuals true, since twelve readers refused a long form with a message naming another letter; that is the one option reader's to fix, and with it the manual can be held to the reader's own table rather than to its messages. And `sed --version` prints another project's copyright and authors as if they were this program's.

## Decisions

### Where a manual lives

1. **Decided 2026-12-09: every manual is one entry of one table in the Rust crate, compiled into the module.** The table is the module `crates/vfs-shell/src/manuals/`, one entry per name, split into one file per group of names (section "The build in three parts"). `help`, `man` and every `--help` read it; the vfs host reads it through the extension (decision 17). So the three ways print one text by construction, and a test can hold each entry against the reader's declaration. The second pass's design, manuals beside each program and a host's manuals fetched by a `Start` request when printed, is not taken: it needed a host contract, a second table in Python and a request a manual; the table needs none of them. Its cost is read-only data in the module (Cost).
   - An entry is `Manual { name: &'static str, follows: &'static str, text: &'static str }`. `follows` names the program whose options the builtin serves a subset of (`GNU sed`, `GNU coreutils sort`, `ripgrep`), or is empty; decision 9 reads it.
   - `manuals::entry(name) -> Option<&'static Manual>` finds an entry by exact name. `manuals::manual_of(sh, name) -> Option<&'static str>` answers only for a name the line has: a name of `sh.programs`, a name of `BUILTINS`, a keyword or a refused word with an entry. On a host that does not mount `search`, `help search` finds no manual.
   - A manual describes the shell as the vfs host serves it. The vfs host is the one host that mounts names in production; the reference host is a test host. Where the two differ, the manual says which forms only the vfs host serves (decision 4).
2. **Decided 2026-12-09: one layout for every manual, short.** In order, each part separated by one blank line:
   - **Synopsis.** Line 1 is `Usage: NAME ` and the operands; each further form is a line beginning `  or:  NAME `. Operands are in GNU's notation (`[OPTION]... [FILE]...`). A synopsis shows a cluster such as `[-afptP]` only where the reader reads clusters; otherwise each option is its own bracket, `type [-a] [-f] [-p] [-P] [-t] NAME...`.
   - **Purpose.** One sentence of at most 68 columns ending in `.`, on the line after the synopsis, with no blank line between. `help -d` and the listing read it.
   - **Description.** Optional; at most six lines; a difference from bash or GNU the caller must know, such as `seq`'s 64-bit integers.
   - **Options.** The line `Options:`, then one line an option: two spaces, the forms, and the text from one column shared by the whole block, at least two spaces past the forms. Forms of one option are separated by `, `; a value name follows a short form after a space (`-o FILE`), a long form after `=` (`--key=KEYDEF`), or in `[=...]` when optional (`--color[=WHEN]`). A short form written beside a long form that names a value takes that value. Forms too wide for the column put their text on the next line at the column. A form accepted with no effect says `accepted and has no effect`. A form served only beside another says so (`with -r`). For a library program, a host verb and `man`, the last two lines are `      --help` with `print this manual and exit` and `      --version` with `print the shell's version and exit`. For a builtin of bash that reads `--help`, the last line is `      --help` with `print this manual and exit 2`. A name with no option has no block.
   - **Not served.** For a name with a GNU or bash counterpart that has forms this shell refuses: one paragraph `Not served: ` and each refused form, short and long, with no value name, separated by `, `, ended by `.`, continuation lines indented two spaces. `--version` is never listed. No such paragraph for the nine verbs, `man`, `help`, or a name that refuses nothing.
   - **Exit status.** One paragraph beginning `Exit status: `, at most three lines: each status the name returns and what it means.
   - **Example.** The line `Example:` or `Examples:`, then one or two lines of two spaces and a line an agent would type, with an optional `  # ` note.
   - Every line is ASCII, at most 80 columns, with no trailing space; the text ends in one newline; the whole manual is at most 2,048 bytes and 32 lines (decision 16).

   An example of the layout, `sort`'s as its reader stood at `0f5a92e2` (`text.rs:1060` to `:1140`, READ); its option texts are written from the reader, its `Not served` list is INFERRED and part B reads it in the corpus image, and its option lines change with what the one option reader serves:

```text
Usage: sort [OPTION]... [FILE]...
Write the lines of each FILE, or of standard input, in sorted order.

Options:
  -b                     skip the blanks at the start of each key
  -d                     compare only blanks, letters and digits
  -f, --ignore-case      compare letters without regard to case
  -g                     compare as general numbers
  -h                     compare human numbers, such as 2K and 1G
  -M                     compare month names
  -n, --numeric-sort     compare as numbers
  -r, --reverse          reverse the order
  -V                     compare as version numbers
  -c, -C                 check that the input is sorted
  -k, --key=KEYDEF       sort by a key: F[.C][OPTS][,F[.C][OPTS]]
  -o FILE                write to FILE, not to standard output
  -s                     keep lines with equal keys in their input order
  -S SIZE, -T DIR        accepted and has no effect
  -t, --field-separator=SEP
                         separate fields by SEP, not by blanks
  -u, --unique           print one line of each run of equal lines
  -z                     end each line with a NUL byte, not a newline
      --help             print this manual and exit
      --version          print the shell's version and exit

Not served: -i, -m, -R, --random-sort, --random-source, --merge, --batch-size,
  --compress-program, --debug, --files0-from, --parallel, --sort.

Exit status: 0 sorted, or in order with -c; 1 out of order with -c; 2 trouble.

Example:
  sort -t, -k2,2n data.csv   # by the second field, as numbers
```
3. **Decided 2026-12-09: every manual is the project's own text.** No sentence is copied from GNU's `--help` output, a man page, bash's `help`, or any other project's documentation; the prose of each manual is written from what this shell's code does, read from the code and its tests, with no other manual open while it is written. The interface a caller types or matches keeps its spelling, since a line must work unchanged: the name, the operand notation, each option's spelling and value name, and an error message. GNU's and bash's documentation are read for one thing only, the list of forms that exist, for the `Not served` paragraph; it is read in the corpus image (`NAME --help` for a GNU program, `help NAME` for a bash builtin, `debian:pinned`), and only the forms are taken. The reasons: licence, since GNU's and bash's texts are GPL and this project does not copy prior art (AGENTS.md, "Reference repos for research"); and truth, since this shell serves a subset, and a text written for GNU's program would describe forms the line refuses. The second pass's decision 1 and the bash-refusals spec's decision 10 already drew this line.

### The library programs and the host verbs

4. **Decided 2026-12-09: one manual for `grep`, and the forms only the vfs host serves are marked in it.** The library refuses `--include`, `--exclude` and `--files-from`; the vfs host serves them in one shape and hands every other form back to the library (`served.py:259` to `:353`, READ). `grep`'s manual lists the three as option lines whose text begins `on vfs, ` and holds this paragraph as its description, whose words are fixed here and checked against `_grep_form`, `_grep_pattern`, `glob_safe` and `case_folds_alike` at `0f5a92e2` (READ):

```text
On vfs, --include, --exclude and --files-from are served with -r or -R
(--files-from implies -r), spelled with '=', when every FILE is a
directory, with no --include after an --exclude, with no -c beside
--include or --exclude, with every other option one of -EFGeiynlLcrRhHsq,
their long forms, --color and --line-buffered, and for a GLOB of
characters, '*', '?' and brackets with no '/', '**', '{' or '}'. Any
other form of them is refused as an unrecognized option.
```

   The paragraph is seven lines, one more than decision 2's six; `grep` alone may hold seven, and test 6 names it. A `PATTERN` that the vfs host hands back (a back-reference, or under `-i` one holding `i`, `k`, a bracket or a non-ASCII letter) is not named in the paragraph: for such a PATTERN the line is refused, and the paragraph's last sentence covers it, since the refusal is the library's `unrecognized option`. The second pass's two manuals of `grep` and its rule for a name both a host and the library know are not taken (decision 1).
5. **Decided 2026-12-09: part A writes a stub for every name whose text B or C writes, and the tree stays green.** A stub is the entry `Manual { name, follows: "", text: manuals::STUB }`. `manual_of` prints a stub as `NAME: the manual of NAME is not written yet.` and the `--help` and `--version` lines of decision 2, so `--help` on a stub still exits as decision 6 says. Each group file declares `pub(super) const STUBS: usize`, the count of its stubs; test 3 asserts that each group holds exactly that many, and test 4 skips a stub's option check. B and C each set their groups' `STUBS` to 0. 0.1.0 ships with every `STUBS` at 0; the reference page names no stub.
6. **Decided 2026-12-09: a library program answers `--help` and `--version` in the one option reader.** The reader adds `help` and `version` to every program's long forms, as served forms that take no value, so a unique prefix resolves to them as with any long form, as GNU's `getopt_long` does (`--he` is `--help` when no other long form begins `he`; `sort --h` stays ambiguous, as GNU's). On meeting either as an option, before any operand is read and whatever followed, the program writes `manuals::manual_of` or `manuals::version` (decision 9) on standard output, nothing on standard error, and exits 0; no file is read or written. A `--help` read as an option's value (`grep -e --help`, `head -n --help`) is that value. The entries `unserved("help")` and `unserved("version")` of `pure.rs`'s tables go. The names not read by the one reader answer the same way in their own parser:
   - `find` reads `-help`, `--help`, `-version` and `--version` as primaries anywhere in its expression, as GNU's `find` does, and answers before it reads a file. Its manual's last option lines read `      --help` with `print this manual and exit; -help does the same` and `      --version` likewise.
   - `sed`'s `help` and `version` arms (`sed.rs:326`) print the manual and the version line; `USAGE`, `BUGS` and `VERSION` (`sed.rs:50`, `:93`, `:94` to `:107`) go. A misuse that printed `USAGE` after its message (`sed.rs:268`, `:1880`) prints the first line of `sed`'s manual and `Try 'sed --help' for more information.` instead. No corpus record holds `sed`'s usage text (READ: the records that hold `Usage:` are of `basename`, `cut`, `nl`, `printenv`, `seq` and `tr`).
   - `env`, `timeout` and `xargs` read options only before their command; `env --help` prints `env`'s manual, and `env sort --help` runs `sort --help`.
7. **Decided 2026-12-09: the readers stop misreading an option as an operand, by the one reader.** The third review's L1 and L2 and the second pass's decision 6 are the one reader's by construction: a cluster is read letter by letter, a long form's value is taken from the next word when it has no `=`, and an unknown long form is refused as `NAME: unrecognized option 'WORD'` with the `Try` line, never read as short letters. The forms `touch` and `mkdir` take with a value and do not serve are declared unserved in their tables: `touch`'s `-d`, `-r`, `-t`, `--date`, `--reference`, `--time`, `mkdir`'s `-m` and `--mode`, and `tee`'s `--output-error`; each is refused as `option 'FORM' is not supported` with status 1, nothing created or written. `tee -` stays a file name, as the corpus case `programs/tee/dash-is-a-file-name` records. Test 9 holds each line the second and third reviews executed. If the landed reader leaves any of them as it was, part A changes that program's table, one line a form; no other reader code changes here.
8. **Decided 2026-12-09: the nine verbs keep their words, in the layout.** Part A moves `USAGE[name] + _HELP[name]` (`programs.py:44` to `:86`) into `manuals/verbs.rs`, with the blank lines, the `Options:` line, the `--help` and `--version` lines, an `Exit status:` paragraph from the module docstring's statuses (0 found, 1 found nothing, 2 trouble for the finding verbs; 0 done, 1 refused, 2 misuse for the others), and one example each; a purpose line longer than 68 columns is shortened. `USAGE` stays in `programs.py`, since a misuse prints it; test 11 holds each manual's line 1 equal to `USAGE[name]`. `_HELP` goes.

### `--version`

9. **Decided 2026-12-09: `--version` prints the shell's own words, the same way for every name that reads it.** `manuals::version(name)` is line 1, `NAME (vfs shell) VERSION`, with VERSION the crate's `CARGO_PKG_VERSION` (`0.1.0` at `crates/vfs-shell/Cargo.toml:3`); and, when the entry's `follows` is not empty, line 2, `Serves a subset of the options of FOLLOWS; 'NAME --help' lists them.` Status 0, standard output. So `sed --version` prints `sed (vfs shell) 0.1.0` and `Serves a subset of the options of GNU sed; 'sed --help' lists them.` No GNU banner, copyright, licence, author list or GNU version number is printed by any name. The second line keeps the word `GNU`, so the common probe `sed --version | grep -q GNU`, which picks GNU's forms over BSD's, still picks the forms this `sed` serves; it states a fact and claims no identity. The nine verbs, `man` and any name with no counterpart print line 1 only. A builtin of bash answers `--version` as bash does, as an invalid option with status 2 where it reads options; this shell's builtins of bash keep whatever they answer today, and no manual lists `--version` for them. The draft's choices 1 to 4 are taken as recommended: two lines; `GNU` kept in a sentence that says "subset"; one function; the nine verbs one line.

### `help` and `man`

10. **Decided 2026-12-09: `help` with no NAME lists names in four groups, with no descriptions, and asks no host.** Standard output, status 0, exactly: the line `'help NAME', 'NAME --help' or 'man NAME' prints the manual of NAME.`; a blank line; then four groups, each a heading line and the group's names in byte order, separated by one space, each line indented two spaces and wrapped before a name that would pass column 80, with a blank line between groups:
    - `Commands:` every name of `sh.programs`, `man` among them;
    - `Builtins of bash:` `help` and every name of `BUILTINS` with an entry in `manuals/bash.rs`;
    - `Keywords:` every name with an entry in `manuals/keywords.rs`;
    - `Refused by this shell:` every name with an entry in `manuals/refused.rs`.
    A name of `sh.programs` with no entry is listed (the host runs it). The listing is names only, about 1 KB on the vfs host, since an agent pays for each token: `help -d` with no NAME prints the long form, one line a name, `NAME - PURPOSE`. The programs that answer 127 (`awk` and the fifteen of the scope spec's decision 3, but `man`) are not listed and have no manual: they are not builtins, and the hint they answer with is the host's.
11. **Decided 2026-12-09: `help NAME...` prints each manual, in order, and exits as bash's `help` exits.** For each NAME, matched exactly (bash matches a pattern; a NAME read as a pattern is not served):
    - a manual from `manual_of` is printed on standard output;
    - a name of `sh.programs` with no entry prints `bash: line N: help: NAME: run by the host, with no manual here` on standard error;
    - any other NAME prints ``bash: line N: help: no help topics match `NAME'.  Try `help' to list the builtins.`` on standard error.
    The status is 0 when at least one NAME printed a manual and 1 otherwise; `help` alone is 0. Options, read before `--`, each its own word or a cluster of `d`, `m` and `s`: `-d` prints `NAME - PURPOSE` for each NAME; `-s` prints `NAME: SYNOPSIS`, each synopsis line with `Usage: ` or `  or:  ` taken off; `-m` prints the manual, as with no option; `--help`, as a first word, prints `help`'s manual with status 2; any other option prints `bash: line N: help: WORD: invalid option` and `help: usage: help [-dms] [NAME]...` on standard error, status 2. The `help` arm leaves the refusal list at `builtins.rs:347`. The bash draft's choice 3 (serve `-d` and `-s`) is taken, and `-m` with them: each is one line read from the manual, additive. The vfs host learns `help`'s answers from nothing new: `help` is a builtin of bash, run by the machine.
12. **Decided 2026-12-09: `man` is a library program in a new file `crates/vfs-shell/src/programs/man.rs`, added to `programs::NAMES`.** `man NAME...` prints `manual_of` for each NAME on standard output, in order, exit 0. A NAME with none prints `No manual entry for NAME` on standard error, and the status is 16 when any NAME had none. A first operand of digits only is a section when a NAME follows it, and is ignored: `man 1 sort` prints `sort`'s manual; `man 1` alone reads `1` as a NAME. With no operand: `What manual page do you want?` and `For example, try 'man man'.` on standard error, status 1. `--help` and `--version` as decision 6; `--` ends options; any other word that begins with `-` and is not `-` prints `man: option 'WORD' is not supported`, status 1. The messages and statuses are man-db's (INFERRED from man-db's documented exit statuses, 16 for no page; not run, since the corpus image holds no `man`). The scope spec's decision 3 names `man` as the one of its sixteen that is served.

### Bash's builtins, its keywords and the refused words

13. **Decided 2026-12-09: every builtin of bash the shell runs has a manual, and answers `--help` as bash 5.3 does.** In `builtins::run`, before the builtin runs: when the first word after the name is exactly `--help`, the builtin prints its manual on standard output and returns 2, as bash 5.3 answers (EXECUTED above). A prefix such as `--he` is not read, as bash does not. `:`, `true`, `false`, `echo`, `test` and `[` read no options and run as today, as bash's do; their manuals have no `--help` line. `help`, `type` and `command` are among these builtins, so `type --help` and `command --help` exit 2 (the second pass's decision 9, now on bash 5.3's own answer). A builtin of bash with no entry (a stub) prints the stub with status 2. The manuals of `cd`, `type`, `command`, `read` and the rest are in `manuals/bash.rs`; a manual's `Not served` lists bash 5.3's forms of that builtin which this shell refuses, read from `help NAME` in the corpus image for forms only (decision 3). Only seven places in `builtins.rs` print `invalid option` today (READ: `:452`, `:769`, `:1211`, `:1806`, and `set` and `shopt` for an option name), and `type` reads an unknown word as a NAME (`builtins.rs:1949` to `:1961`), so some builtins take a bash form they do not serve as an operand. Part C lists in `Not served` only a form the builtin refuses by name, as test 5 checks; a bash form a builtin reads as an operand or ignores is left out of the manual and written as a short spec of its own under `agents/`, named in C's pull request, since changing a builtin's reader is code and C writes text only.
14. **Decided 2026-12-09: the keywords that open a construct have manuals.** `if`, `case`, `for`, `select`, `while`, `until`, `function`, `time`, `{`, `!`, `[[` and `((` each have an entry in `manuals/keywords.rs`, printed by `help NAME` and `man NAME` (a keyword reads no `--help`). The bash draft's choice 2 is taken: an agent asks `help [[` as often as `help test`. A word that only continues a construct (`then`, `fi`, `do`, `done`, `esac`, `in`, `}`, `]]`, `else`, `elif`) has no manual: `help then` answers `no help topics match`, as bash 5.3 does for a word with no topic.
15. **Decided 2026-12-09: a refused word has a manual that says it is refused and why, and `help` lists it.** Each word the parser refuses (`eval`, `source`, `.`, `exec`, `trap`, `jobs`, `fg`, `bg`, `disown`, `suspend`, `alias`, `unalias`, `coproc`) and each builtin that answers `not supported in this shell` (`enable`, `bind`, `complete`, `compgen`, `compopt`, `history`, `fc`, `ulimit`, `logout`) has an entry in `manuals/refused.rs`: the synopsis bash gives it (interface), the purpose line `Refused by this shell: REASON.` with REASON the reason the shell prints for it (`syntax::REFUSED` for a parsed word, `not supported in this shell` otherwise), at most three lines saying what to do instead (for `eval`, build the line whole or use a function or `case`; for `source`, run the lines in the line itself), and `Exit status: ` with the status the refusal gives (2 for a word refused at parse; 1 for the others). `help eval` prints it with status 0. `eval --help` stays refused when the line is parsed: the scope spec rules the word refused, and the refusal's reason already points the caller to `help`. `enable --help` and the other run-time refusals print their manual with status 2 (decision 13). A word the shell comes to serve (`exec` without redirections, if a build serves it) moves from `refused.rs` to `bash.rs`; test 12 finds a refused manual for a word that runs. The bash draft's choice 1 (a one-line manual) is widened to this short manual, since the reason alone does not say what to type instead.

### The budget

16. **Decided 2026-12-09: a manual is at most 2,048 bytes and 32 lines, and `help` alone at most 2,048 bytes.** At about four bytes a token, a manual costs an agent at most about 500 tokens, and `sort`'s, the example under decision 2, is about 1,600 bytes and 32 lines. `grep`, whose `Not served` list holds about forty forms and whose paragraph is decision 4's, is the one entry allowed 3,072 bytes and 40 lines; test 6 names it. A `Not served` list that would pass the budget keeps its long forms and drops nothing: the budget is met by shortening prose.

## The build in three parts

Three branches, built at the same time. A is merged first. A's first commit, the skeleton, creates every file B and C own, with stubs, and builds and tests green; B and C branch from that commit. After the skeleton A never edits a file B or C owns, and B and C edit nothing but their own files, so the three merge without a conflict.

| Part | Owns | Writes |
|---|---|---|
| A, the machinery | `crates/vfs-shell/src/manuals/mod.rs` (new: `Manual`, `STUB`, `entry`, `manual_of`, `version`, the listing, the group list), `manuals/shell.rs` (new: `help` and `man`, written), `manuals/verbs.rs` (new: the nine verbs, written from `_HELP`), the skeleton of every file B and C own; `crates/vfs-shell/src/lib.rs` (the module); `crates/vfs-shell/src/programs/mod.rs` (`NAMES` gains `man`; the reader's `--help` and `--version`; `declared` if missing); `crates/vfs-shell/src/programs/man.rs` (new); `pure.rs`, `files.rs`, `text.rs`, `grep.rs` (only the unserved entries of decisions 6 and 7, and `find`'s primaries); `sed.rs` (decision 6); `crates/vfs-shell/src/machine/builtins.rs` (`help`, the `--help` of decision 13, `BUILTINS` and `KEYWORDS` made `pub(crate)`); `crates/vfs-shell/src/machine/mod.rs` (`builtins` made `pub(crate)`); `crates/vfs-core/src/python.rs` and `src/vfs/_native.pyi` (decision 17); `src/vfs/shell/programs.py` (`_HELP` goes, `_getopt` prints the manual and the version); `crates/vfs-shell/tests/manuals.rs` (new); `tests/shell/test_programs.py`; `documentation/reference/shell.md` | decisions 1, 2, 5 to 12, 16, 17; tests 1 to 17 |
| B, the library programs | `crates/vfs-shell/src/manuals/text.rs`: `basename`, `cat`, `cut`, `dirname`, `head`, `nl`, `printenv`, `seq`, `sort`, `tail`, `tee`, `tr`, `uniq`, `wc`. `manuals/files.rs`: `chmod`, `cp`, `file`, `ls`, `mkdir`, `mv`, `rm`, `stat`, `touch`, `tree`. `manuals/search.rs`: `find`, `grep`, `rg`, `sed`, `xargs`. `manuals/system.rs`: `date`, `env`, `hostname`, `sleep`, `timeout`, `uname`, `which`, `whoami` | decisions 3 and 4 for each, `STUBS` to 0 in each file; the names of the program table it finds in `NAMES` at its base |
| C, bash | `crates/vfs-shell/src/manuals/bash.rs`: every name of `BUILTINS` the shell runs, `help` excepted (in `shell.rs`). `manuals/keywords.rs`: decision 14's twelve. `manuals/refused.rs`: decision 15's twenty-two | decisions 3, 13 to 15 for each, `STUBS` to 0 in each file |

Each group file holds `pub(super) const STUBS: usize` and `pub(super) const MANUALS: &[Manual]`, one entry a name, in byte order of name, each `text` a raw string literal (`r"..."` or `r#"..."#`). `manuals/mod.rs` reads the groups through one list, `GROUPS`, written in the skeleton. A name of the program table that lands after A's skeleton gets its stub in the group file above, added by whichever of that build and part A lands second, as one entry and `STUBS` raised by one; B writes its text if it is in `NAMES` at B's base, else a follow-up does.

17. **Decided 2026-12-09: the vfs host reads the same table through the extension.** `crates/vfs-core/src/python.rs` exports two functions, `shell_manual(name: str) -> str | None` (the entry's printed text, stub rendering included) and `shell_version(name: str) -> str`, typed in `src/vfs/_native.pyi`. `_getopt` answers `--help` with `shell_manual(name)` and `--version` with `shell_version(name)`, standard output, status 0. `grep` and `find` on the vfs host hand `--help` and `--version` back to the library, as `_grep_form` and `_find_expression` already do for a word they do not know; the library prints the one manual. The third review's L3 (`grep -x --help` printing another manual) is gone, since there is one.

## Cost

Nothing here reads or writes storage, takes a lock or adds a statement, and no manual is ever asked of a host.

- **A line that prints no manual (the reference deployment's 150,000 verb calls a day).** No request and no byte more in the start document, the configuration or the binding. The table is read-only data of the WebAssembly module, about 130 entries of at most 2 KB, about 150 KB at most (INFERRED), laid into memory when the module is instantiated, which runs no counted instruction (INFERRED). The build records `true`'s `fuel_used` on the vfs host before and after its branch in the pull request; 406,221 on 2026-12-06 (EXECUTED then). A rise is a finding to report, not a number to raise.
- **A line that prints a manual.** No request, no verb: `help search` on the vfs host is answered by the machine, and `search --help` by `_getopt` from the extension, after the one `Start` any `search` line sends.
- **The module and the wheel.** About 150 KB more in the module, against the wheel budget of 50 MB (`scripts/ci.sh:25`).
- **The tests.** No test runs a line on the vfs host per form (the second pass's 190-line leg is gone); the Python tests run about 40 lines on one world.

## Left as it is

- `help` reading a NAME as a pattern or prefix, as bash's does: not served; exact names only.
- A builtin of bash answers `--version` as it does today (decision 9).
- `eval --help` and every word refused at parse stays refused at parse (decision 15).
- The 127 programs of the scope spec's decision 3 have no manual (decision 10).
- The identifiers that still say "program": [their own spec](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md).

## Tests

Each is written before the code it pins and seen failing for the reason named. Each counts bytes, lines, statuses or requests; none reads a clock. The parser of a manual's forms, used by tests 4 and 5, is in `crates/vfs-shell/tests/manuals.rs` and pins its grammar in a unit of its own on `-S SIZE, -T DIR`, `-c, -C`, `-k, --key=KEYDEF` (two forms, both taking `KEYDEF`), `--color[=WHEN]`, an option line whose forms reach the column, and a `Not served` paragraph across lines.

Part A writes every test; B and C change none, and each runs them on its branch.

1. `crates/vfs-shell/tests/manuals.rs::every_command_prints_one_manual_three_ways`: for each name of `programs::NAMES` on the reference host, `NAME --help`, `help NAME` and `man NAME` give equal standard output, statuses 0, 0 and 0, and empty standard error. Fails today: `--help` is refused, `help` is not supported, `man` is unknown.
2. `manuals.rs::every_name_has_one_entry`: each name of `programs::NAMES`, each name of `BUILTINS` that the shell runs, and each of decision 14's and 15's names has exactly one entry across `GROUPS`, in the group that the section "The build in three parts" names; no entry names anything else but the nine verbs; each group is in byte order. Fails today: no table.
3. `manuals.rs::each_group_declares_its_stubs`: each group holds exactly `STUBS` stubs.
4. `manuals.rs::every_manual_lists_what_its_reader_declares` (decisions 6, 7; the third review's H1): for each library entry that is not a stub, the set of option forms parsed from the manual equals the reader's declared served forms with `--help` and `--version`, each form's taking a value agrees, and the `Not served` set equals the declared unserved forms; for `grep`, the three forms whose text begins `on vfs, ` are counted as unserved in the library. `find` and `man`, which the one reader does not read, are checked by test 5, and so is `sed` if the landed reader leaves it its own parser. Fails today: no table.
5. `manuals.rs::every_listed_form_of_a_builtin_runs_as_its_manual_says`: for each non-stub entry of `bash.rs`, and for `find`, each form is run once on the reference host, `( NAME FORM VALUE ) </dev/null` for a builtin, `find /w FORM VALUE` for `find` and `sed FORM VALUE p /w/a.txt` for `sed` where test 4 does not hold it, with VALUE from a table in the test by value name (`NAME` `sort`, `FILE` `/w/a.txt`, `DIR` `/w`, `N` `1`, `STRING` `x`, `WORD` `x`, `VAR` `v`, `ARRAY` `a`, `FORMAT` `%s`, `PATTERN` `*.txt`, `GLOB` `*.txt`, `MODE` `644`, `OPTNAME` `nullglob`, `SIGNAL` `TERM`, `TYPE` `f`, `DEPTH` `1`, `SIZE` `1k`, `TIME` `1`, `PROMPT` `p`, `DELIM` `,`); a value name outside the table fails by name. A served form is wrong when standard error holds `FORM: invalid option`, `not supported` naming FORM, or ``unknown predicate `FORM'``; a `Not served` form is wrong when it holds none. Both counts are 0, and the count of lines run equals a literal the build sets. These messages each name their form (READ: `builtins.rs` `err`, and `find`'s predicate message), so the third review's H1 does not apply to them.
6. `manuals.rs::every_manual_keeps_the_layout_and_the_budget` (decisions 2, 16): for each entry, as `help NAME` prints it: ASCII, at most 80 columns, no trailing space, one final newline; line 1 begins `Usage: NAME `; the purpose line is at most 68 columns and ends in `.`; the parts in decision 2's order, with the `--help` and `--version` lines where decision 2 puts them; at most 2,048 bytes and 32 lines, `grep` alone at most 3,072 and 40; a description at most six lines, `grep`'s seven. Also `help` alone at most 2,048 bytes on the reference host and on a host mounting the nine verbs.
7. `manuals.rs::help_lists_the_four_groups`: the output of `help` alone is decision 10's, each name once, groups in byte order, `awk` absent; status 0; `outcome.requests` empty.
8. `manuals.rs::help_and_man_answer_as_bash_and_man_db`: `help cd nosuch` prints `cd`'s manual and the no-topics line, status 0; `help nosuch` status 1; `help then` the no-topics line; `help -d sort` prints `sort - ` and its purpose; `help -s cd` prints `cd: ` and its synopsis; `help -x` the two lines of decision 11, status 2; `help --help`, `type --help` and `command --help` print the manual on standard output, status 2; `cd --help` status 2; `echo --help` prints `--help`, status 0; `man 1 sort` equals `help sort`; `man cd` prints `cd`'s manual; `man awk` and `man 1` print `No manual entry for awk` and `No manual entry for 1`, status 16; `man` alone its two lines, status 1; `man -k sort` prints `man: option '-k' is not supported`, status 1.
9. `manuals.rs::no_reader_takes_an_option_as_an_operand` (decision 7; the second review's H1, the third's M2, L1 and L2): in a world holding `/w/a.txt`, cwd `/w`: `touch -d x f`, `touch -dx f`, `touch --date x f`, `touch -t 202601010000 f`, `touch -r a.txt f`, `touch --time atime f` and `touch -cd x f` are each refused with status 1 and create nothing; `touch --nosuch f` prints `touch: unrecognized option '--nosuch'` and the `Try` line, status 1; `touch -am f` creates `f`, status 0; `mkdir -m 755 d`, `mkdir -m755 d`, `mkdir --mode=755 d` and `mkdir -pm 755 d` are refused as `-m` or `--mode`, status 1, and create nothing; `tee -ai t < /dev/null` writes `t` and no `-ai`; `tee -- --x < /dev/null` writes `--x` and no `--`; `tee - < /dev/null` writes `-`; `tee --output-error warn < /dev/null` is refused, status 1, writing nothing; `sort --stable a.txt`, `cat --number a.txt` and `ls --size` each print `NAME: unrecognized option '--FORM'` and the `Try` line; `grep --max-count 1 needle a.txt` and `grep --regexp needle a.txt` each print the matching line, status 0; `touch --version` and `tee --version < /dev/null` print the version and create nothing; `ls -lh /` and `cp -p a.txt b` exit 0. Each line the reader already answers rightly when A starts is a guard; each other fails first.
10. `manuals.rs::a_help_word_is_the_manual_as_an_option_and_the_value_as_a_value`: `grep --help` and `grep -x --help` print `grep`'s manual, status 0; `printf 'a --help b\n' | grep -e --help` prints the line; `head -n --help` prints `head: invalid number of lines: ‘--help’`, status 1; `find . -name --help` prints nothing, status 0; `find . -help` prints `find`'s manual; `env sort --help` prints `sort`'s manual; `sed --he` prints `sed`'s manual.
11. `manuals.rs::version_is_the_shells_own`: for each name of `programs::NAMES`, `NAME --version` prints `NAME (vfs shell) ` and the crate's version, then the `Serves a subset` line exactly when `follows` is not empty, status 0; no output of any name holds `Free Software Foundation`, `GPL` or `GNU sed) 4`.
12. `manuals.rs::a_refused_manual_names_the_reason_the_shell_prints`: for each entry of `refused.rs`, its purpose line holds the reason the line prints when the word is run (`syntax::REFUSED`'s, or `not supported in this shell`), and running the word is refused; `help eval` status 0.
13. `crates/vfs-shell/tests/manuals.rs::a_manual_sends_no_request`: `help sort`, `sort --help`, `man sort`, `help`, `help -d` and `sort --version` send no request to the reference host.
14. `tests/shell/test_programs.py::test_every_host_builtin_prints_one_manual_three_ways` (replaces `test_each_program_prints_its_help_and_exits_zero`, `:502`): on the vfs host through `fs.cli`, one world, for each name of `PROGRAMS` and for `sort`: `NAME --help`, `help NAME` and `man NAME` give equal standard output, status 0, empty standard error; each equals `shell_manual(NAME)`; for the nine verbs line 1 equals `USAGE[NAME]`.
15. `test_programs.py::test_grep_on_vfs_serves_the_forms_its_manual_marks`: `grep -r --include='*.txt' needle /w` and `--exclude='*.md'` are served; `grep -rc --include='*.txt' needle /w`, `grep -r --include '*.txt' needle /w`, `grep -r --exclude='*.md' --include='*.txt' needle /w`, `grep -r --include='*.txt' needle /w/a.txt`, `grep -rv --include='*.txt' zzz /w`, `grep -rw --include='*.txt' needle /w` and `grep -r --include='a{b,c}' needle /w` each print `unrecognized option` with status 2 (the third review's M1).
16. `test_programs.py::test_a_manual_on_the_vfs_host_calls_no_verb`: with every verb spied, `help search`, `man grep`, `help` and `sort --version` call no verb and start nothing; `search --help` starts once and calls no verb.
17. `test_programs.py::test_version_on_the_vfs_host`: `search --version` prints `search (vfs shell) ` and the version, one line, status 0; `sed --version` equals `shell_version('sed')`.

The `slow` marker is not needed: the Rust tests run each form once on a memory world, about 600 lines in all (INFERRED: about 450 bash forms and 150 `find` primaries), and the Python tests about 40 lines.

## Scope

Three pull requests, A, then B and C in either order, each green at its end. Green: `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`; the extension reinstalled before the Python tests; `ruff check`, `ruff format --check`, `ty check`; `scripts/docs.sh check` for A, which touches the reference page and a docstring. No corpus case changes: no record runs `--help`, `--version`, `help` or `man` as a line (READ: the records that mention `--help` hold only the `Try` line), and the `tee` case of `-` keeps its answer.

Out: what the one option reader serves beyond what decisions 6 and 7 name; the program table's programs; the 127 programs; the rename of identifiers.

## What the docs must say

`documentation/reference/shell.md`, by part A:
- "The Builtins" says that `NAME --help`, `help NAME` and `man NAME` print a builtin's manual, that the manual lists the forms the line serves and, last, the forms GNU's or bash's counterpart has that it does not, that `help` alone lists every name with a manual, and that `NAME --version` prints the shell's own version; `man` joins its list of names.
- The same section says that `touch` refuses `-d`, `-r` and `-t`, and `mkdir` refuses `-m`, where each took the option or its value as a file before, if the one option reader's landing has not already said so.
- "`grep -r` and `find`" says that `grep --help` marks the forms only vfs serves.
- "The Language" says that a builtin of bash prints its manual with `help NAME` and `NAME --help`, with status 2 as bash, and that a refused word's manual says why it is refused.

The glossary gains no term.

## Earlier decisions this reverses

- [The program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), its outcome for the shell's own command words: a manual is printed by the builtin, not read at `/.vfs/bin`.
- [The bash-refusals spec](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md), decision 10, its refusal of `help`: `help` prints manuals; its line that `help` prints the shell's own text stands (decision 3).
- `sed`'s `--help` and `--version` texts, which were GNU sed's own (decision 6, 9).
- The second pass's decisions 2 to 4 (manuals beside each program, a host's manuals fetched by `Start`, the host contract), its decision 12 (the form-running verdict) and its decision 13 (the line ceiling of `programs.py`, which now stands at 488 lines and shrinks).

## Answers to the third review

| Finding | Answer |
|---|---|
| H1: the verdict read 81 long-form refusals as acceptances | Gone. The one option reader refuses an unknown long form as `unrecognized option 'WORD'` (decision 7), and a library manual is held to the reader's declared table, not to its messages (test 4). Test 9 pins `sort --stable`, `cat --number`, `ls --size`. Test 5 runs forms only where the message names the form: bash's builtins and `find`. |
| M1: `grep`'s paragraph named a wider shape than the host serves | Decision 4's paragraph, rewritten from `served.py` at `0f5a92e2`: the other options listed, `-L` among them; `-c` excluded beside `--include` or `--exclude`; `--files-from` named; a PATTERN the host hands back is refused by the last sentence. Test 15 runs the review's three lines and four more. |
| M2: `--regexp` and `--max-count` took a two-word value as an operand | The one reader takes a long form's value from the next word (decision 7); test 9 pins both lines. |
| L1: clusters in `touch`, `mkdir`, `tee` | The one reader reads clusters (decision 7); test 9 pins `touch -cd`, `touch -am`, `mkdir -pm`, `tee -ai`. |
| L2: `touch --version`, `tee --version` | Every library program answers `--version` (decisions 6, 9); test 9 pins both. |
| L3: `grep -x --help` on the vfs host | Gone: one manual for `grep` (decisions 1, 4, 17); test 10 pins it. |
| L4: two facts | `sed`'s usage claim corrected (decision 6); the line ceiling is no longer reached (`programs.py` at 488 lines), so no entry is added. |
| L5: `find`'s `-help` line; `type` and `command` synopses | `find`'s lines fixed in decision 6; the cluster rule for a synopsis in decision 2. |
| Notes | No host is asked for a manual, so a host's standard error during one does not arise; the vfs-host form-running leg and its rebuild count are gone; a value the table gets wrong is still unseen for a served form in test 5, a limit kept. |

## Not checked

- The landed shape of the one option reader: decision 6 and test 4 assume its per-program `Forms`, with unserved short and long forms, as `pure.rs` declares them today. If it lands with another shape, part A reads that shape; the decisions do not change.
- That instantiating a module with about 150 KB more read-only data adds no counted instruction (INFERRED); the build measures `true`'s fuel.
- man-db's messages, not run: the corpus image holds no `man`.
- Which of bash 5.3's forms each builtin of this shell refuses, and how many it reads as an operand instead: part C reads them per builtin, test 5 holds what it writes, and decision 13 sends the rest to a spec of their own.
- The exact size of the largest manuals; decision 16's budget is set from `sort`'s estimate and `grep`'s exception.

## One line

Every name the shell runs has one manual, in one table compiled into the module, in the project's own words and short, printed alike by `--help`, `help` and `man` and held to the one option reader's table by a test; `--version` names the vfs shell and no GNU banner; and the work is cut into the machinery and two sets of texts that three branches build at once.
