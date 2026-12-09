# A line of options is read once, and the host reads what the library read

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `39bc44e7`. It was found by two structural readings of the shell of 0.1.0 ([the first](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-the-structure-of-the-shell-structural-review.md), [the second](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md)) and is not needed for 0.1.0. Both readings rank it first among the structural moves.

## The outcome wanted

The grammar of a program's options has one home, the Rust reader. The Python host asks that reader what a line's words mean and decides only what is its own to decide: whether the index serves the form, whether the library walks, whether the line is refused. No option table is copied by hand into Python.

## Builds on

- [The shell has one option reader](../2026-12-04-the-shell-has-one-option-reader/spec.md), built. Its scope was the Rust library programs; this spec is the part it left.
- [A search of a tree is answered from the index or says it is not, and never walks](../2026-12-09-a-search-of-a-tree-is-answered-from-the-index-or-says-it-is-not-and-never-walks/spec.md), built. Its last two review rounds are the evidence below.

## What the code does today

| Fact | How it is known |
|---|---|
| The library declares `grep`'s options once, `GREP: Forms` in `crates/vfs-shell/src/programs/grep.rs`, and reads them with `getopt` and `resolve` in `crates/vfs-shell/src/programs/mod.rs`. | READ |
| `src/vfs/shell/served.py` reads the same grammar again in `_grep_form`: clusters, attached values, `-NUM`, `--`, long names by prefix. It carries `_GREP_LIBRARY_LONG`, a hand copy of the Rust long names, and `_GREP_LONG_SAME`. `_find_expression` reads `find`'s expression a second time. | READ |
| `src/vfs/shell/programs.py` `_getopt` is a third reader, for the nine verb programs. It does not resolve a long name by prefix, where the Rust reader does. `USAGE` copies the first line of each Rust manual and a test holds the two equal. | READ |
| Two fixes on the branch taught the Python copy a rule the Rust reader already had: a long option's value as the next word and a unique prefix, then a prefix of names that stand for one option. Before the second, `grep -r --fixed token /t` walked a tree with no count. | EXECUTED, the third review of the search bounds |
| The Python reader converted a count of 5,000 digits and raised out of the line; the verb programs' reader had the guard and the copy did not. Fixed at `39bc44e7`. | EXECUTED |
| `xargs`, `timeout` and `man` read their own words by hand in `crates/vfs-shell/src/programs/run.rs` and `man.rs`, without prefix resolution or clustering. | READ, the second reading; not run |
| The extension already exports `shell_manual`, `shell_version` and `SHELL_PROGRAMS` from `crates/vfs-core/src/python.rs`; `getopt` and `declared` are public and pure. | READ |

## The problem

Two readers of one grammar are held equal by parity tests and by review. Each difference is found after it ships to a branch, and one of them let a line walk a tree uncounted, which is the failure the search work exists to prevent.

## Decisions

1. **The extension exports the reader: given a program's name and its words, it returns the option pairs and the operands, or the misuse.** Given a table of flags, valued flags and long names it does the same for a host program. Reason: one grammar, read by the code that already owns it.
2. **`_grep_form` starts from the parsed pairs.** `_GREP_LIBRARY_LONG`, `_GREP_LONG_SAME`, `_grep_long_name` and the cluster loop go. What stays is the host's choice per option: served, walked or ignored.
3. **`programs._getopt` becomes a call of the same reader, and the verb programs resolve a long name by prefix.** This is the one change a caller sees, and it is GNU's behaviour.
4. **`USAGE` is derived from `shell_manual(name)`, and its parity test goes.**
5. **`find`'s expression is read by the library's parser through the same export.** The host receives the tests as data and decides which the index serves.

## Choices to confirm

- Whether `xargs`, `timeout` and `man` move onto `Forms` in this spec or with [a command of the shell is one row and one file](../2026-12-09-a-command-of-the-shell-is-one-row-and-one-file/spec.md). This spec takes the second: it changes no library program.
- Whether the library reads a line's options once in the dispatcher and hands the parsed value to the program. The second reading counts two reads for most programs and up to four for `sed`. This spec leaves it to the row-and-file spec, since it changes every program's signature.

## Cost

About 40 lines of Rust added and about 200 lines of Python removed, by the first reading's count. One export on the extension, so the protocol number moves.

## Tests

- Every line of `SERVED_LINES`, `LIBRARY_LINES` and `INDEXED_LINES` in `tests/shell/test_programs.py` and every test of `tests/shell/test_search_bounds.py` passes unchanged.
- A new test: for each long name of `GREP`, every prefix of it is read by the host as the library reads it, generated from the exported table and not from a list in Python.
- A verb program takes a unique prefix of a long option.

## Scope

In: `crates/vfs-core/src/python.rs`, `crates/vfs-core/src/shell_binding.rs`, `src/vfs/shell/served.py`, `src/vfs/shell/programs.py`, `src/vfs/native.py`. Out: the printer of `grep` and `find` output, which also has two homes; it moves when the host answers a search with matches as data, with [a served grep hands its matches to the line a page at a time](../2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time/spec.md).

## Not checked

- Whether the export costs a measurable amount per line; it is one native call where there is a Python loop today.

## One line

The Rust reader is the only reader; Python asks it.
