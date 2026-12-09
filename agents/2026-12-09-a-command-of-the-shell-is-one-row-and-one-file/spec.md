# A command of the shell is one row and one file

A draft, written on 2026-12-09 and aligned with the design decisions for pull request 127. It was checked against the work branch at `e8942dfc`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and lands on pull request 127 before merge.

## The outcome wanted

Everything the shell knows about one name (that it is a program or a builtin, its options, its function, its manual, whether it is refused and in what words) is one row of one table, and a program is one file of the source. Adding a program is adding a file and a row. `crates/vfs-shell` holds no host-specific manuals, spellings or brand strings.

## Builds on

- [The shell's code calls a builtin a builtin](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md), a draft: the rename lands with this.
- [A builtin of the shell prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), built.

## What the code does today

| Fact | How it is known |
|---|---|
| A name's facts are in about fifteen Rust tables and six Python ones: `NAMES`, `run`, `declared` and `READS_OWN` in `crates/vfs-shell/src/programs/mod.rs`; `GROUPS` in `manuals/mod.rs`; `BUILTINS`, `SPECIAL`, `KEYWORDS` and `run` in `machine/builtins.rs`; `USAGE` and `PROGRAMS` in `src/vfs/shell/programs.py`; `REFUSED_PROGRAMS`, `UNKNOWN_PROGRAMS` and `SPELLINGS` in `host.py`; `UNAVAILABLE_PROGRAMS` and `DEVELOPER_VERBS` in `unavailable.py`. `SPELLINGS` is in both languages. | READ, both readings |
| A program's `Forms`, its function and its manual are in three places, grouped two ways. `programs/text.rs` holds nine programs in 1,963 lines and `programs/files.rs` eight in 1,946; `machine/builtins.rs` is 3,044 lines. | READ |
| An option's identity is a `char`. A long-only option takes an unused capital, a control character or a private-use code point, and `--help` is found by pointer equality with a table entry. Programs consume options in a `match` with a wildcard arm. | READ |
| Most library programs parse options twice (once in `answered()` and once inside the program); `sed` parses up to four times and compiles its script twice. | READ, the second reading |
| The law tests in `crates/vfs-shell/tests/manuals.rs` hold a manual's option names equal to the reader's. They did not catch a manual that said an option has no effect when it has one (`cp -i`, `mv -i`), or an omitted predicate (`find -iwholename`) or conversion (`date %P`, `%r`). | EXECUTED on the vfs host at `39bc44e7` |
| `manuals/mod.rs` retains dead build scaffolding (`STUB`, `PENDING`, `Group.stubs`, `Group.forms_run`) and embeds vfs verb manuals, `trav` and `"(vfs shell)"`, requiring a carve-out in `crates/vfs-shell/tests/source_rules.rs:36-48`. | READ, both readings |
| The refused programs are split between `host.py` (`curl`, `git`, `sudo`, `python`) and `unavailable.py` (`ssh`, `awk`, `rg`). `invocation.py:_UNIX_ERRORS` duplicates `host.py:_host_error`'s dotted error-kind mapping. | READ, the second reading |
| busybox keeps one applet row a name and one file a command; uutils one crate a program; brush one module a builtin. | READ, the first reading's sources |

## The problem

A change to one command is an edit in up to four files in two languages, and a missed one is found by a test of text or not at all.

## Decisions

1. **One `CommandSpec` / `ProgramDef` row a name: its kind, its options (with per-option descriptions), its function, its manual metadata.** `NAMES`, `declared`, dispatch and manuals read that one table.
2. **One file a program**, and `machine/builtins.rs` splits by family. The shared reader and helpers stay in `programs/mod.rs`.
3. **An option's identity is typed (`FlagKey` / per-command enum), with no sentinel `char` or pointer-equality checks.**
4. **Options are parsed once in the dispatcher and handed to the program**, eliminating double `getopt` and `sed`'s repeated parsing and compilation. `xargs`, `timeout` and `man` declare their `CommandSpec` and use the shared reader.
5. **The `Options:` and `Not served:` sections of every manual are generated directly from `CommandSpec` (with descriptions on each `OptSpec` row)**, making option-manual drift impossible by construction and deleting the manual text-scraper test.
6. **Host-specific manuals (vfs verbs), brand (`"vfs shell"`) and host-specific spellings (`trav`) move into `Config` passed by the host**, leaving `crates/vfs-shell` 100% host-agnostic; the `src/manuals` carve-out in `crates/vfs-shell/tests/source_rules.rs` is deleted.
7. **Dead build scaffolding in `manuals/mod.rs` (`STUB`, `PENDING`, `Group.stubs`, `Group.forms_run`) is removed.**
8. **The programs the host refuses or does not know live in one table in `unavailable.py`, and `invocation.py:_UNIX_ERRORS` is unified with `host.py`'s dotted error-kind walk.**

## Cost

Mechanical and large: every program file moves. It changes no behaviour, so the corpus is its test.

## Tests

- The corpus and every Rust test file pass unchanged.
- A test that every name the shell answers has exactly one row, and every row generates a complete manual.
- `crates/vfs-shell/tests/source_rules.rs` enforces host-agnosticism across all of `crates/vfs-shell/src/` with no `src/manuals` carve-out.

## Scope

In: `crates/vfs-shell/src/programs/`, `crates/vfs-shell/src/manuals/`, `crates/vfs-shell/src/machine/builtins.rs`, `crates/vfs-shell/tests/source_rules.rs`, `src/vfs/shell/{unavailable,host,invocation,programs}.py`. Out: the option grammar's export to Python, which is [its own spec](../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md) and lands on this same branch.

## Not checked

- The count of tables was taken from the two readings and not recounted.

## One line

One row a name, one file a program.
