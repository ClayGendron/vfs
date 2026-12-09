# Structural review: a second reading of the structure of the shell

A second structural reading of the shell on branch `claude/amazing-ramanujan-op9z63` at `94eef8da`, made apart from [the first](2026-12-09-the-structure-of-the-shell-structural-review.md) and without sight of it. It was received as a finished report; this file records its verdict, its findings and its claimed defects in its own order, shortened, and then what was done with each. It was a reading: it ran nothing, and it traced defects from the seams it read.

## Disposition

The two readings agree on what is sound (the step machine that does no IO, the fuel and epoch sandbox, paged listings, the pool of lines) and on four moves: one reader for a line's options, a typed boundary, one descriptor a command, one file a program. They differ on rank (this reading ranks nearly every finding High, the first ranks one), on whether `Shell` and `Hub` are split (the first makes no move), on whether the large interpreter files are split (the first keeps `exec.rs`, `expand.rs`, `parser.rs` and `sed.rs` whole), on whether manuals are generated or held by a law test, and on whether the vfs verbs' manuals leave the crate. Each difference is written as a choice in the spec that owns it.

The structural findings are not built on this branch. Each is a draft spec: [a line of options is read once](../../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md) (finding 1 in part, and the first reading's H1), [what crosses the boundary is typed](../../2026-12-09-what-crosses-the-shells-boundary-is-typed-and-declared-once/spec.md) (finding 3, and M1 and M2), [a command is one row and one file](../../2026-12-09-a-command-of-the-shell-is-one-row-and-one-file/spec.md) (findings 1 and 5 in part, and M4, L3 and L4), [the way a search runs is one value](../../2026-12-09-the-way-a-search-runs-is-one-value-built-by-one-function/spec.md) (finding 5 in part, and M3), and [the shell's state and its modules](../../2026-12-09-the-shells-state-is-split-by-how-long-it-lives-and-its-modules-point-one-way/spec.md) (findings 2 and 4, and L1, L2 and L5).

The claimed defects were each run or read before any was believed. The table under "Claimed defects" carries the result beside each. The rows not run are [a spec of their own](../../2026-12-09-each-defect-the-second-structural-reading-claimed-and-nobody-ran-is-run-and-fixed-or-struck/spec.md).

## Verdict

The execution model is strong: a machine with no dependency and no unsafe code, stepped by its host, inside a sandbox bounded by fuel and epochs. What is weak is the middle: the nouns and boundaries between the machine, the builtins, the programs, the manuals, the wire and the Python host. Features were stacked on existing structures, tables keyed by strings and readers written per case, where a few shared nouns were wanted: a command and its specification, typed identities for an option, a budget and a wire message, and a shell's state apart from an execution's context and the line's runtime. That debt is said to have produced at least eleven defects in the pull request.

## Findings

Finding 1, High: no noun for a command or a program. Five to eight registries hold a name's facts in Rust and Python, and seven readers read options: `getopt` with `Forms` for 34 of 38 library programs, read twice a call and up to four times by `sed`; `xargs`, `timeout` and `man` by hand; the builtins' `OptionTable` and `options()` with eight loops by hand; Python's `_getopt`; and `_grep_form` and `_find_expression` in `served.py`. An option's identity is a `char`, with control and private-use characters for long-only options. The builtins' reader turns flags back into words that five builtins read again. Proposed: a command specification with typed option identities, one table of program definitions, options parsed once in the dispatcher, manuals generated from the specification, and the Rust parser exposed to Python for `grep` and `find`.

Finding 2, High: a cycle among `machine`, `programs` and `manuals`, and the first host's knowledge inside the crate. The manuals hold the vfs verbs, `trav` and the name `vfs shell`, and `tests/source_rules.rs` carves them out of its own rule. `REFUSED`, a runtime policy, is in the parser. The stub bookkeeping of the manuals' build remains. Proposed: `syntax`, `protocol`, `runtime`, `cli`, `machine`, `programs` in one direction, programs handed to the machine as a table, and the host's manuals and name passed in by configuration.

Finding 3, High: a boundary of strings. `Fatal` crosses as its `Debug` text and is parsed in Python by a regular expression; the binding and the host each build such text by hand. The budget keys are listed five times. The wire holds every number as `f64`. Requests and replies cross the binding as strings, tuples of several arities and dictionaries whose keys are renamed on the way. `error_of` and `kind_of` are written twice. The extension's protocol number did not move though its surface did. Proposed: a structured ending, a budget enum, integer numbers on the wire, a typed limits value in Python, and the number moved to 20.

Finding 4, High: structures that mix lifetimes. `Shell` has 44 public fields (persistent state, call-stack bookkeeping, per-statement flags, the private state of `getopts`, three dead fields) and `fork` clones all and clears some. `Hub` has 27, among them `last_sub_status` and `sub_depth`, which belong to one shell and are shared by every fork of a line. `_Host` in Python holds six concerns in a file of 973 lines. `MemoryHost` has 17 fields and differs from the vfs host in what it answers. Proposed: a persistent state, an execution frame passed down, and the hub split into private parts.

Finding 5, Medium: leaks on the Python side. `caller_rights.py` mirrors a write gate of `base.py` and differs on directories; `Stamping` records through an overridden read; the refused programs are split between two modules; the caret of a syntax error is drawn in two layers; `served.py` imports the scan bound from a storage package; the shell's pool has no shutdown; an error's Unix words are mapped in three places; and several helpers return a `bool` or a finished line, or an `int`, `None` or `bool`.

The reading also notes that nothing holds a size ceiling or a layer order on the Rust crates, where `tests/lint/test_code_shape.py` holds both for Python, and that seven Rust files are between 1,946 and 3,044 lines.

## Claimed defects

| # | Claim | Result |
|---|---|---|
| 1 | `FileReader::refill` in `machine/files.rs` turns a host error in the middle of a read into a clean end of file. | READ, true; on `dev` before this branch. Given to the fix pass. |
| 2 | `MemoryHost.read_chunk` is set by `tests/laws.rs` and read by nothing, so the chunk-boundary law tests nothing. | READ, true; on `dev` before this branch. Given to the fix pass. |
| 3 | `--` does not end the options of `mapfile`, `unset`, `shopt`, `command` and `wait`. | EXECUTED, true: `x=1; f(){ :; }; unset -- -f x; echo ${x-unset}` prints `1`; `command -- -v ls` prints `ls`. New on this branch. Given to the fix pass. |
| 4 | The protocol number is 19 though the extension gained `shell_manual` and `shell_version`. | READ, true. Given to the fix pass. |
| 5 | A refused or unknown program under `timeout`, `env` or `xargs` loses the host's hint. | EXECUTED, true: `curl x` prints the hint and exits 126; `timeout 5 curl x` prints `No such file or directory` and exits 127. New on this branch. Given to the fix pass. |
| 6 | `last_sub_status` and `sub_depth` on `Hub` race between forks. | READ, the fields are as described and predate this branch; one script run showed no wrong answer. In the state spec. |
| 7 | The manuals of `cp` and `mv` say `-i` and `-f` have no effect; `find`'s omits `-iwholename`; `date`'s omits `%P` and `%r`. | EXECUTED, true: `cp -i` prompts. New on this branch. Given to the fix pass. |
| 8 | The wire's `f64` loses a `u64` above 2^53 and turns a negative number to 0. | READ, the code is as described and predates this branch; no such value was traced. In the boundary spec. |
| 9 | `served.py` converts a count of any length. | EXECUTED, true: `grep -r -m` with 5,000 digits raised `ValueError` out of the line. New on this branch. Fixed at `39bc44e7`, with `test_a_count_of_more_digits_than_an_integer_converts_is_read_without_an_error` seen failing first. |
| 10 | `chmod` computes under a constant umask. | READ, the constant is there; EXECUTED on the vfs host, `umask 000; chmod +w f` shows 666, so no effect was seen. Given to the fix pass to check on the memory host. |
| 11 | Hazards in the lifecycle of readers, writers and host calls. | Not run. In the spec of claims not run. |
| 12 | `Options::get_set_option` clones on every read. | Not read; a cost. In the spec of claims not run. |

## Its suggested order

Before the merge, the defects: 1, 2, 3, 5, 7, 8, 9, 10, 12, the protocol number, a shutdown for the shell's pool, and the directory gate of `caller_rights.py`. After it, three refactors that change no behaviour: one truth for a command and its options; a typed wire and budgets; the split of state from context and the decomposition of the large modules, with a layer test for the crate.
