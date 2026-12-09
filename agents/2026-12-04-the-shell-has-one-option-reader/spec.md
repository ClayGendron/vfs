# The shell has one option reader

Written on 2026-12-04 from the code review of the standing program table (`context/reviews/2026-12-04-the-shell-runs-the-standing-program-table-code-review.md`, L6), and built on 2026-12-09. Every program of the library reads its options through `getopt` in `crates/vfs-shell/src/programs/mod.rs`: `basename`, `dirname`, `seq`, `nl`, `printenv`, `env`, `which`, `ls`, `cp`, `mv`, `rm`, `mkdir`, `touch`, `cat`, `head`, `tail`, `wc`, `cut`, `sort`, `uniq`, `tr`, `tee`, `grep`, `sed` and `chmod`. `split_args`, the hand loops and `sed`'s own reader are gone. `find` reads an expression, not options, and keeps its own reader. bash's `type` reads a cluster flag by flag. Not built: `uniq`'s legacy `-N` and `+N`, `sort`'s legacy `+POS`, applying `mkdir -m`'s mode, a check of `sort -S`'s size (`sort -S abc` sorts where GNU answers `invalid -S argument`), `sort -C` and `sort --check=quiet` keeping the `disorder:` line off standard error (listed as `programs/sort/quiet-check-with-capital-c`), and the prompt of `cp -i` and `mv -i`, which overwrite without asking because a line has no terminal to prompt on.

## The outcome wanted

Every program of the shell's library reads its options through one getopt, so each takes clustered flags, attached and separate values, `--`, and a long option by any unique prefix, and answers a misuse with GNU's words and its own status.

## Builds on

The five readers in `crates/vfs-shell/src/programs/`, at the branch `the-shell-runs-the-standing-program-table`:

- `pure.rs`, `getopt` and `resolve` (line 79 and line 147): served and unserved short and long forms, unique long prefixes and GNU's ambiguous message, `doesn't allow an argument`, a misuse status per program; used by `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which`.
- `mod.rs`, `split_args` (line 279): options and operands split GNU style, no values, no long options; each caller then reads letters by hand.
- `files.rs`, the letter loops after `split_args` at lines 61 (`ls`), 518, 702 and 918; `text.rs`, the loops in `cat` (line 52) and `wc` (line 468), with `head`, `tail`, `cut`, `sort`, `uniq`, `tr` and `tee` reading theirs in the same file.
- `grep.rs`, its own index loop in `grep` (line 52).
- `sed.rs`, `scripts` (line 146) and `Options::long` (line 285), which resolves a unique long prefix and answers `option '--X' is ambiguous` without GNU's list of possibilities.
- [The spec for a builtin's own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), amended to its fourth review on 2026-12-09 and not built, which governs where the two meet. It relies on one shape from this reader: for each program, a table of served and declared-unserved short and long forms, reachable by the program's name (its "Builds on"). A manual's options equal the served forms, and its `Not served` paragraph equals the declared-unserved forms (its decision 2, held by its test 4). A declared-unserved form is refused as `option 'FORM' is not supported` and takes part in prefix resolution; an undeclared form is `unrecognized option` (its decision 7). That spec's part A adds `--help` and `--version` to this reader and declares unserved the forms of `touch`, `mkdir` and `tee` its decision 7 names, where this build has not.

One difference from GNU stands in `seq` and belongs to this port: `seq` keeps reading options after its first operand, where GNU's `seq` stops at it. `seq 1 -s, 3` prints `1,2,3` where GNU answers `invalid floating point argument: ‘-s,’`, and `seq 1 -nan` and `seq 1 -inf` print `invalid option -- 'n'` and `invalid option -- 'i'` where GNU answers `invalid ‘not-a-number’ argument: ‘-nan’` and counts down without end. The one reader takes a per-program flag for programs whose options end at the first operand, and `seq` sets it.

A builtin of bash reads its options by hand too: `type` (`crates/vfs-shell/src/machine/builtins.rs`, `type_builtin`) reads one flag to a word, so a cluster such as `type -ap cd` is read as a name and answers `type: -ap: not found` with status 1, where bash reads it flag by flag (EXECUTED, 2026-12-06, in the code review of the builtin naming).

## Decisions

### 1. `pure.rs`'s `getopt` moves to `programs/mod.rs` and every program is ported to it.

It is the one reader that already holds every behaviour the others hold in part.

### 2. A merge keeps what each reader answers today where the corpus records it.

Each program's statuses (2 for `ls`, `grep`, `printenv` and `which`, 1 for the coreutils text programs, 4 for some `sed` failures), `sed`'s script-first order (a refused script reads no operand), `head -5` and `tail -n +N` read as GNU's legacy forms, `seq`'s negative numbers read as operands, and cosmetic flags (`--color`) accepted and ignored.

### 3. Decided 2026-12-09: the reader's names and signatures stay, and it grows by fields.

`Forms`, `Long`, `Misuse`, `Parsed`, `getopt`, `resolve`, `misuse`, `usage`, `long` and `unserved` keep their names and shapes, now public in `programs/mod.rs`. `Forms` gains `stops`, for options that end at the first operand (`seq`, `tr`), and `attached`, for a short option whose optional value is only ever attached (`sed -i[SUFFIX]`). `Long` gains `optional`, for a long option whose value is given only after `=`, made by `optional(name, letter)`. `Misuse::text` gives a misuse's line, for `sed` and `grep`, which print their own synopsis after it. A program written against the reader in `pure.rs` changes its import path and adds the two fields to each `Forms`.

### 4. Decided 2026-12-09: ambiguity follows glibc's rule.

A prefix of several long names is no ambiguity when every name stands for the same served letter with the same value rule (`grep --colo`, `sed --qu`). The list of possibilities is the first name and every name that differs from it, in GNU's table order, as glibc prints it (`grep --f` lists `--fixed-regexp` and not `--fixed-strings`). Each program's table holds every long name GNU's program has, in GNU's order, read from GNU's own ambiguity messages in the pinned image.

### 5. Decided 2026-12-09: a short letter GNU knows and the program does not serve keeps today's answer.

In the programs that `split_args`, the hand loops and `grep.rs` served, such a letter prints GNU's `invalid option`, as `ls_still_refuses_an_option_it_does_not_know` pins for `ls -t`. In `pure.rs`'s programs and `chmod` it prints `option '-X' is not supported`, as before. A long name GNU knows and the program does not serve prints `option '--X' is not supported` in every program, since the table names it.

### 6. Decided 2026-12-09: a long option with no short letter reads as a letter the program does not take short.

`cut --complement` reads as `C`, `cut --output-delimiter` as `O`, `rm --interactive` as `W`, `grep --color` as `K`, `grep --line-buffered` as `J`, `grep --files-from` as `P`, and `sed`'s `--debug`, `--posix`, `--sandbox`, `--follow-symlinks`, `--help` and `--version` as `D`, `P`, `X`, `S`, `H` and `V`. The short form of each such letter is not in the program's `flags`, so `-C` to `cut` is still an invalid option.

### 7. Decided 2026-12-09: GNU's answer wins for every form the corpus did not record.

`head` reads `-N[bkm][cl][qv]` only as its first argument and `tail` reads `-N` and `+N` only as its first argument with at most one file after it; a digit option elsewhere prints `invalid trailing option -- N` (`head`) or `option used in invalid context -- N` (`tail`), status 1. `grep -NUM` is a context of NUM lines. `seq` ends its options at its first operand. `mv` no longer takes `cp`'s `-r`, `-R`, `-a`, `-p`, `-P`, `-L` and `-d`. `touch` refuses an option it does not know, where it ignored every option but `-c`. `tee` and `uniq` read `--` and long options. `mkdir -m MODE` checks MODE with `chmod`'s mode parser and refuses an invalid one with GNU's `invalid mode`, creating nothing; a valid mode is not applied, since a directory here keeps none. `cp -t DIR` is served. `type` reads options only before its first name, so `type cd -a` looks up a name `-a`.

### 9. Decided 2026-12-09: an option's value is read and acted on, or refused in words.

No value is taken and dropped unless every value GNU accepts gives the same output here. `argument` in `programs/mod.rs` reads a value from a fixed set of words as GNU's argmatch does, exactly or by an unambiguous prefix, and answers any other value with GNU's `invalid argument` (or `ambiguous argument`) line, its list of valid arguments and the `Try` line, status 1. `cp` and `mv --update`: `all` and `older` copy as a plain `cp`, `none` keeps an existing destination, `none-fail` keeps it with GNU's `not replacing` line and status 1. `ls --classify` and `--color`: `always`, `yes`, `force` turn indicators on for `--classify`, the rest leave them off, since a captured listing is no terminal. `uniq --all-repeated`: `none`, `prepend` and `separate` are served. `tail --follow`, `sort --check` and `tee --output-error` check their value against GNU's words. `grep --color=WORD` is not checked: GNU's `grep` prints its help on standard output and exits 0 for a word it does not know, and here the output of the search goes where that help would, with the same status.

### 8. Decided 2026-12-09: `--help` and `--version` are answered in one place later.

`getopt` refuses an unserved long name at one line, marked by a comment, which is where a later change answers `--help` and `--version` for every program. Every table lists both, as GNU's do. `sed` keeps its own `--help` and `--version` output.

## Tests

The existing corpus and `known_failures.txt` unchanged but for `programs/head/long-option-lines` and `programs/tail/long-option-lines`, which the port makes pass. Recorded cases, each seen failing before the port: `options-through-one-reader` under `ls`, `cat`, `head`, `tail`, `wc`, `cut`, `sort`, `uniq`, `tr`, `tee`, `grep` and `sed`, and `cp-`, `mv-`, `rm-`, `mkdir-` and `touch-options-through-one-reader` under `cp-mv-rm-mkdir-touch`: a clustered flag, an abbreviated, an ambiguous and an unknown long option, an unknown short one, `--` before an operand that starts with `-`, and a missing value where the program takes one. `head/legacy-count-forms`, `tail/legacy-count-forms`, `grep/a-number-option-is-a-context-count` and `seq/options-end-at-the-first-operand`, each seen failing under a mutant of its rule. `chmod/options-through-one-reader` and `builtin-type/type-reads-a-cluster-flag-by-flag`, recorded after their change and seen failing against the earlier `modes.rs` and `builtins.rs`.

## Scope

`crates/vfs-shell/src/programs/`, and `type_builtin` in `crates/vfs-shell/src/machine/builtins.rs`.

## Legacy forms

Decided 2026-12-09, from the pinned image. Before this port the corpus recorded `head -N` and `tail -N` as the first argument (`obsolete-dash-number-form`) and `tail -n +N`. It recorded no suffixed count (`head -2c`, `head -1q`, `tail -1c`), no digit option past the first argument, no `tail +N`, no `tail -N` before two files, no `grep -NUM`, no `uniq -N` or `uniq +N`, and no `sort +POS`. The cases under Tests record all but the last three. `uniq -N` (skip N fields), `uniq +N` (skip N characters) and `sort +POS` are not built: each still reads as an invalid option or a file.

## One line

One getopt reads every library program's options, as GNU's getopt_long does.
