# A command of the shell is one row and one file

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `39bc44e7`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and is not needed for 0.1.0. The two readings agree on the move and differ on its rank and on one choice, recorded below.

## The outcome wanted

Everything the shell knows about one name (that it is a program or a builtin, its options, its function, its manual, whether it is refused and in what words) is one row of one table, and a program is one file of the source. Adding a program is adding a file and a row.

## Builds on

- [The shell's code calls a builtin a builtin](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md), a draft: the rename lands with this.
- [A builtin of the shell prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), built.

## What the code does today

| Fact | How it is known |
|---|---|
| A name's facts are in about fifteen Rust tables and six Python ones: `NAMES`, `run`, `declared` and `READS_OWN` in `crates/vfs-shell/src/programs/mod.rs`; `GROUPS` in `manuals/mod.rs`; `BUILTINS`, `SPECIAL`, `KEYWORDS` and `run` in `machine/builtins.rs`; `USAGE` and `PROGRAMS` in `src/vfs/shell/programs.py`; `REFUSED_PROGRAMS`, `UNKNOWN_PROGRAMS` and `SPELLINGS` in `host.py`; `UNAVAILABLE_PROGRAMS` and `DEVELOPER_VERBS` in `unavailable.py`. `SPELLINGS` is in both languages. | READ, both readings |
| A program's `Forms`, its function and its manual are in three places, grouped two ways. `programs/text.rs` holds nine programs in 1,963 lines and `programs/files.rs` eight in 1,946; `machine/builtins.rs` is 3,044 lines. | READ |
| An option's identity is a `char`. A long-only option takes an unused capital, a control character or a private-use code point, and `--help` is found by pointer equality with a table entry. Programs consume options in a `match` with a wildcard arm. | READ |
| The law tests in `crates/vfs-shell/tests/manuals.rs` hold a manual's option names equal to the reader's. They did not catch a manual that said an option has no effect when it has one (`cp -i`, `mv -i`), or an omitted predicate (`find -iwholename`) or conversion (`date %P`, `%r`). | EXECUTED on the vfs host at `39bc44e7` |
| The refused programs are split between `host.py` (`curl`, `git`, `sudo`, `python`) and `unavailable.py` (`ssh`, `awk`, `rg`). | READ, the second reading |
| busybox keeps one applet row a name and one file a command; uutils one crate a program; brush one module a builtin. | READ, the first reading's sources |

## The problem

A change to one command is an edit in up to four files in two languages, and a missed one is found by a test of text or not at all.

## Decisions

1. **One row a name: its kind, its options, its function, its manual.** `NAMES`, `declared`, the dispatch and the manuals' groups read that one table.
2. **One file a program**, and `machine/builtins.rs` splits by family. The shared reader and helpers stay in `programs/mod.rs`.
3. **An option's identity is an enum per program, or a key that is a short letter or a long name.** No sentinel character stands for an option.
4. **The programs the host refuses or does not know are one table in `unavailable.py`.**
5. **`xargs`, `timeout` and `man` declare `Forms` and are read by the shared reader.**

## Choices to confirm

- **The manual's option lines: generated from the row, or written by hand and held by a law test.** The first reading keeps the hand text and the test, as busybox keeps its usage text central. The second generates the `Options:` and `Not served:` lines and deletes the test. The drift found above was in the description of an option, which generation would have caught only if the description sat on the row. This spec takes generation of the lines whose content is on the row (the name, its argument, served or not) and keeps prose by hand.
- **Whether the vfs verbs' manuals and the name `vfs shell` leave the shell crate for the host's configuration.** The second reading asks for it, to hold the crate free of its first host. A ruling of 2026-11-22 says the shell is no platform for other hosts, and `crates/vfs-shell/tests/source_rules.rs` carves the manuals out by name. This spec leaves them where they are.

## Cost

Mechanical and large: every program file moves. It changes no behaviour, so the corpus is its test.

## Tests

- The corpus and every Rust test file pass unchanged.
- A test that every name the shell answers has exactly one row, and every row a manual.

## Scope

In: `crates/vfs-shell/src/programs/`, `crates/vfs-shell/src/manuals/`, `crates/vfs-shell/src/machine/builtins.rs`, `src/vfs/shell/unavailable.py`, `src/vfs/shell/host.py`. Out: the option grammar's export to Python, which is [its own spec](../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md) and lands first.

## Not checked

- The count of tables was taken from the two readings and not recounted.

## One line

One row a name, one file a program.
