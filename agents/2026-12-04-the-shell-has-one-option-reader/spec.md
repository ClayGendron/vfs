# The shell has one option reader

A draft, written on 2026-12-04 from the code review of the standing program table (`context/reviews/2026-12-04-the-shell-runs-the-standing-program-table-code-review.md`, L6). It is not reviewed, and nothing is built.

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

## Tests

The existing corpus and `known_failures.txt` unchanged; a recorded case per program for an abbreviated long option and for `--`.

## Scope

`crates/vfs-shell/src/programs/`.

## Not checked

Which programs' legacy forms the corpus does not yet record.

## One line

One getopt reads every library program's options, as GNU's getopt_long does.
