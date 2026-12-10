# A program reads the options GNU's reads, and prints what GNU's prints, in the forms still left

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `1f18577f`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), its landings 2, 4, 5 and 7 and their reviews) and is not needed for 0.1.0. Every difference below was run on 2026-12-09: the script through a release build of the shell at `1f18577f` on the memory host, and through bash 5.3.15 and GNU coreutils 9.12 in the pinned image of `scripts/shell_record.py`.

## The outcome wanted

The programs of `crates/vfs-shell/src/programs/` answer the option forms below as GNU's do, or refuse them in words that say what to type. `mkdir -pv a/b/c` names each directory it made, `ls -t` sorts by time, `ls -l` prints a `total` line, `timeout -k bad` is refused, and a short option the table refuses by its long name is refused in the same words.

## Builds on

- The one option reader, `getopt` and `Forms` in `crates/vfs-shell/src/programs/mod.rs:380-466`: built.
- The shell shows read and write ([landing 4c review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-4c-the-shell-shows-read-and-write-code-review.md)): built; `stat %a` and `ls -l` print the caller's rights.
- [A program that takes a long input reads it as it goes, and a file's time is shown](../2026-12-09-a-program-that-takes-a-long-input-reads-it-as-it-goes-and-a-files-time-is-shown/spec.md): specified, part built. `date -r` and `stat -c %y`/`%Y` are served at `1f18577f`; this spec takes the rest of a file's time (decisions 9 and 10).
- [xargs and find -exec dispatch through the runner](../2026-11-25-xargs-and-find-exec-dispatch-through-the-runner-so-no-program-runs-another/spec.md): specified, not built. Decision 11 rests on it.

## What the code does today

| Script | bash 5.3.15 | The shell | Code |
|---|---|---|---|
| `mkdir -pv a/b/c` | three lines, `created directory 'a'`, `'a/b'`, `'a/b/c'` | one line, `'a/b/c'` | `programs/files.rs:1742`: one line per operand after one `Mkdir` request |
| `cp -rv d d2` (d holds `e/g` and `f`) | four lines, one per entry copied | `'d' -> 'd2'` | `programs/files.rs:1239-1247`: one line per host `Copy` |
| `rm --interactive=bad f` | the error, then `Valid arguments are:` and three lines of words, then `Try` | the error, then `Try` | `programs/files.rs:1429-1446` |
| `rm -d de` (`de` not empty) | `cannot remove 'de': Directory not empty` | `cannot remove 'de': Is a directory` | `programs/files.rs:1557-1562` |
| `cut -d ab -z9 -f1 f` | `the delimiter must be a single character` and `Try` | `option '-z' is not supported` | `programs/mod.rs:466` reads every option before `programs/text.rs:773` checks the delimiter |
| `env -i B=2 env`; `env -u X sh -c ...` | `B=2`; the command runs without `X` | `option '-i' is not supported`, 125; the same for `-u` | `programs/pure.rs:634-660`: `env` with any operand is refused |
| `uniq -1 f`; `uniq +1 f`; `sort +1 f` | each skips the first field | `invalid option -- '1'`; `+1: No such file or directory` twice | `programs/text.rs:1437`, `:1195` |
| `ls -l d` | `total 8`, then mode, links, owner, group, size, time, name | `-rw-rw-rw- file      big`, no `total` | `programs/files.rs:345-353` |
| `ls -t d`; `ls -S d` | sorted by time; by size | `option '-t' is not supported`, status 2 | `programs/files.rs:121` (`unserved: "St"`) |
| `ls -f d` | `.`, `..` and the entries in directory order | the entries in byte order, no `.` or `..` | `programs/files.rs:72-73`: `-f` is taken and changes nothing |
| `echo abcd \| tr -t abcd 'x[y*]'` | `xyyy` | `xxxx` | `programs/text.rs:1808-1809`: a `[c*]` in SET2 skips the truncation |
| `ls -i f`; `ls --inode f` | the inode and the name, both | `invalid option -- 'i'` with `Try`; `option '--inode' is not supported` | `programs/files.rs:85`, `:121`: the long name is declared unserved, its letter is not |
| `echo a \| grep -T a`; `grep --initial-tab` | `a` both | `invalid option -- 'T'`; `option '--initial-tab' is not supported` | the same shape in `programs/grep.rs` |
| `mkdir "it's"; touch "it's/f"; rmdir "it's"` | the name printed as `"it's"` | the name printed as `'it's'` | every program's message quotes a name in one fixed form |
| `grep -1 -2 m f`; `grep -A1 -C3 m f`; `grep -A0 m f` over groups that do not touch | context 2; after 1 and before 3; a `--` between the groups | context 12; 3 on both sides; no `--` | `programs/grep.rs`: digits typed in separate words are joined, a later `-C` overrides an earlier `-A`, and no separator prints at context 0; the served `grep` of `src/vfs/shell/served.py` copies each so that it prints what the library prints |
| `timeout -k bad 1 true` | `invalid time interval ‘bad’`, 125 | runs, 0 | `programs/run.rs:398-405`: the value of `-k` is skipped unread |
| `stat -c '%x\|%X'`, `%z`, `%w`, `%U %G` | a time, a time, a time or `-`, `UNKNOWN UNKNOWN` | `the format sequence %x is not supported: the host's stat carries no times or owners` | `programs/inspect.rs:82`, `:124-133` |
| `grep --color=bogus a f`; `grep --colour= a f` | GNU's help text, 2 | the value is taken as valid and the line runs | `programs/grep.rs`: `--color` and `--colour` take any value; the served `grep` of `src/vfs/shell/served.py` answers the same way and changes with it |
| `grep -i '[A-C]lpha' f` over `alpha`; `grep -i stop f` over `ſtop` | the line, both | nothing, both | `programs/grep.rs`: `-i` folds no bracket range and not the long `ſ` (U+017F); the served `grep` of `src/vfs/shell/served.py` answers as GNU does, so `grep -i` over one file and `grep -ri` differ here |
| `grep -r --include=*.py a d` | `d/x.py:a` | `option '--include=*.py' is not supported`, 2 | `programs/grep.rs:84`; listed in `tests/shell/known_failures.txt:27` |
| `printf '%a\n' 1` | `0x8p-3` | `` `a': invalid format character ``, 1 | `machine/printf.rs:250`; a recorded delta, `tests/shell/deltas.txt:5` |
| `find . -name f -exec echo {} \;`; `-delete` | runs; deletes | refused with what to type instead, 1 | `programs/files.rs:568-578`, a decision of 0.1.0 |
| `touch -d DATE f`; `-t`; `-r` | sets the time | `option '-d' is not supported`, 1 | `programs/files.rs:1889-1899` |
| `find . -mtime +10`; `-mmin -5` | selects by time | `predicate '-mtime' is not supported`, 1 | `programs/files.rs:382` and the list around it |

Answered as bash does at `1f18577f`, and so not in this spec: `uniq -f abc`, `wc -` and its padding, `sort -C` and `--check=quiet`, `sort -M` and its case, `tr -t abc xy`, `tr a`, `grep -f nofile` before a later bad option, `env` ending its options at the first operand, the quotes of `find` and `xargs` messages, `[ f -nt missing ]` and `[ missing -ot f ]`.

## The problem

Each form above is typed from habit. A difference costs a turn: the caller reads a message bash would not print, or output bash would not give, and types again. `ls -t` and `ls -lt | head` are the commonest of these, the way to find what changed last.

## Decisions

1. **`mkdir -pv` prints one line for each directory it made, parents first.** Reason: GNU's answer. The host's `Mkdir` with `parents` does not say which it made, so the program looks at each ancestor first, one `stat` each, at most the depth of the path.
2. **`cp -rv` prints one line per entry copied, in the order GNU walks.** Reason: GNU's answer. The program lists the source tree it already checks for clashes; the lines are printed after the host's one `Copy` succeeds.
3. **`rm --interactive=WORD` with a bad word prints GNU's `Valid arguments are:` block; `rm -d` on a directory that is not empty says `Directory not empty`.** Reason: GNU's words. The `Valid arguments` block is a shape `getopt` can print for every enumerated long value (`--color`, `--classify`), so it is built there, once.
4. **A value is checked when its option is read, in the order given.** `getopt` takes an optional check per valued option. Reason: GNU's programs fail at the first bad option in order; the shell fails at the first unserved one wherever it is.
5. **A short letter whose long name is declared unserved is refused as unserved.** `Forms::unserved` is derived from the long table where a long entry names its letter. Reason: one option has one answer whichever spelling is typed.
6. **`uniq -N`, `uniq +N` and `sort +POS1 [-POS2]` are read as GNU's legacy forms.** Reason: GNU 9.12 still serves them when POSIXLY_CORRECT is unset, as the image shows.
7. **`ls -t` and `ls -S` sort by the modified time and the size the host sends; `ls -f` lists `.`, `..` and every entry unsorted, as `-aU`; `ls -l` prints `total N`.** `N` is the sum of the entries' sizes in 1 KiB blocks rounded up, as GNU computes it from sizes. Reason: the time and size are on every `stat` and every `ls` row; GNU's order for `-f` is the directory's, and the host's order is the one the shell has.
8. **`tr -t` truncates SET1 to SET2's length after SET2's `[c*]` is expanded to fill.** Reason: GNU's answer, `xyyy` above.
9. **`timeout -k` reads and checks its interval, in GNU's words, status 125.** `-k` still sends no second signal: a line's children end at once on the first. Reason: GNU's words; an interval nobody checks hides a typo. `timeout -s` with a signal it does not know is refused since the program fix pass's review.
10. **`stat -c %x` and `%z` print the modified time, `%X` and `%Z` its seconds, as `%y` and `%Y` do; `%w` prints `-` and `%W` `0`; `%U` and `%G` print `UNKNOWN`.** Reason: vfs keeps one time per file, the one a write sets, so it stands for the access and change times as a file system mounted `noatime` shows; `-` and `0` are GNU's answer where no birth time is kept, and `UNKNOWN` is GNU's answer for an owner with no name, the answer in the image.
11. **`find -exec`, `-execdir`, `-ok` and `-delete` stay refused in words.** Serving `-exec` runs a program per file. It needs: each child drawn on the line's `verb_calls` and time budgets, as `xargs` children are; a child whose command the shell refuses to report that refusal in words and end `find` with 1; `{} +` batching to the same `ARGV_BYTE_BUDGET` of 128 KiB as `xargs`; and the runner of the spec under Builds on, so that no program runs another. `-delete` is one `delete` per name, bounded the same way.
12. **`touch -d`, `-t` and `-r` set the modified time where the host can; `find -mtime`, `-mmin` and `-newer` read it.** A host with no time to set refuses in words, as today. Reason: the time is sent on every `stat`; setting it needs a host request the shell does not have.
13. **`grep --include` and `--exclude` filter the names a recursive walk visits, by GNU's glob on the base name.** Reason: GNU's answer; the known failure `programs/grep/include-glob-with-recursive` passes.
14. **A name in a message is quoted as GNU quotes it: a name holding a single quote is printed between double quotes.** One helper owns it for every program. Reason: GNU's answer; found on `rmdir` and true of each program that names a file in a message.
15. **`grep` reads `-NUM` afresh at each word, keeps `-A` and `-B` against a later `-C` as GNU does, and prints `--` between groups that do not touch at context 0; the served `grep` changes with it in the same commit.** Reason: GNU's answers, found by the code review of the served `grep`; the two readers must stay equal. The library also reads a context count as a 32-bit number and takes a larger one as no context, where GNU grep 3.11 reads any count: `grep -C 99999999999 m f` and `grep -C 99999999999999999999 m f` in the pinned image print every line of `f` around the match and exit 0; the library reads the count as GNU does in the same commit, and the served `grep` then holds it at the verb's ceiling instead of walking.
16. **`grep -i` folds a bracket range, and `s` with the long `ſ`, as GNU does.** Reason: GNU's answers, found by the code review of the served `grep`, which already answers so; until then the two `grep`s differ on any bracket under `-i`.

## Cost

Decision 1 adds one `stat` per ancestor of a `mkdir -p` operand: per verb call, bounded by the depth, a mean of 6 and a tail of 15 at the reference deployment. Decision 2 adds no request: the walk it prints is the one already made. Decision 7 holds a directory's rows to sort them, which `ls` already holds; a directory's tail into thousands of children is the bound. Decision 11 when served is per file visited: a `find` over 10,000,000 names that runs `-exec` per name is 10,000,000 children, which the line's budgets end long before; `{} +` cuts it to one child per 128 KiB of names.

## Tests

One recorded case per decision under `tests/shell/cases/programs/<program>/`, recorded by `scripts/shell_record.py` and seen failing first: `mkdir-pv-names-each-directory`, `cp-rv-names-each-entry`, `rm-interactive-lists-the-valid-words`, `rm-d-on-a-full-directory`, `cut-reports-the-first-bad-option`, `uniq-and-sort-legacy-positions`, `ls-t-S-f-and-the-total-line`, `tr-t-with-a-repeat-in-set2`, `a-short-letter-of-an-unserved-option`, `timeout-checks-its-signal-and-interval`, `stat-times-and-owners`, `touch-and-find-by-time`. `programs/grep/include-glob-with-recursive` leaves `tests/shell/known_failures.txt`. A law in `crates/vfs-shell/tests/laws.rs` counts the `stat` requests of `mkdir -pv` against the depth.

## Scope

In: `crates/vfs-shell/src/programs/{mod,files,text,run,inspect,grep}.rs`, the manuals of each changed program in `crates/vfs-shell/src/manuals/`, `documentation/reference/shell.md`. Out: `find -exec` itself (decision 11, the runner spec); `printf %a` and `%A`, which stay a recorded delta (choice 3); `env -i` and `-u` with a command (choice 2).

## Not checked

- `tree FILE`: the pinned image has no `tree`, so bash answers 127; the shell prints `f  [error opening dir]` and `0 directories, 1 file` (`programs/inspect.rs:27`, `:374`). tree 2.x's own answer was not run.
- `[ a -nt b ]` between two files with different times: no served form sets a time, so it could not be run (`machine/test.rs:85`, `:242`).
- The memory host's order of a recursive `Copy` against GNU's walk order for decision 2.
- The vfs host for any of these forms; every run used the memory host.

## Choices to confirm

1. **`stat %x` and `%z` print the modified time (decision 10).** Side taken: print it, as a `noatime` mount does. The other side keeps them refused, since vfs keeps no access or change time; reversing is one arm.
2. **`env -i` and `env -u` with a command.** `env` with any operand is refused today, so serving `-i` and `-u` alone is cheap (print the exported variables, none or less one), and serving them with a command is the whole of `env COMMAND`: a child run with an altered environment, as `timeout` runs one. Side taken: serve both alone, keep a command refused.
3. **`printf %a` and `%A`.** Side taken: keep the recorded delta; a hex float is rarely typed and its shortest form is GNU's own choice of digits.
4. **`find -exec` (decision 11).** Side taken: stays refused until the runner is built. The build waits for that ruling.

## One line

The option forms GNU's programs serve and the shell's still read or print differently are read and printed as GNU's, each checked against bash at `1f18577f`.
