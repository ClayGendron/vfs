# A failure's hint and its place are true for the line that failed

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) and its reviews) and is not needed for 0.1.0.

## The outcome wanted

A line that fails tells its caller the truth about that line. The hint printed beside a fact fits the budget or program that the line met. A syntax error points at the token that opened the construct. A path a caller types is the path that is written. A refused word reached through a child carries the same classified fact as one typed at the top. The terminal reason of a line crosses the boundary as fields, not as text parsed back.

## Builds on

- The failure words of landing 6, built: [the budget sentence](../2026-12-04-a-line-ended-by-its-verb-budget-says-so-on-stderr-in-words/spec.md), [the structured syntax error](../2026-11-25-the-shell-parses-the-whole-bash-grammar-before-anything-runs/spec.md), [the unavailable programs](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md).
- [Listings page](../2026-11-25-a-pipeline-runs-gated-verbs-through-cli-with-the-minimal-programs/spec.md), built but for its decision 5, the charge of a held page.

## What the code does today

| Fact | How it is known |
|---|---|
| A fact of kind `budget_exhausted` renders the contract hint "Raise the hop budget or shorten the mount chain; a retry will exhaust it again." The hint is the kind's, so a line ended by `verb_calls`, `output_bytes` or `fuel` reads it too. | READ, `src/vfs/result_errors.py:302-306`; the hint is appended by `_error_line`, `src/vfs/results/render.py:455-458`; the line's fact is made by `_ended`, `src/vfs/shell/host.py:494-498`. |
| The hint for `git` reads "vfs keeps versions itself: stat shows a version". `stat` in a line is the library program, which prints a name, a size and a kind and no version. | READ, `src/vfs/shell/host.py:179`; `crates/vfs-shell/src/programs/inspect.rs:99-101`; `stat` is not a host program, `src/vfs/shell/programs.py:299-311`. |
| Every path segment is stripped of surrounding whitespace, by design: `/a/ b ` and `/a/b` are one path. A line's `touch ' a'` writes `/a`. | READ, `src/vfs/paths.py:530-553` (the docstring states it at `:533-536`). |
| An unclosed quote's error is placed at the cursor, which is the end of the text. Bash 5.3.15 names the line of the quote: a script whose line 2 opens `'` and whose text ends at line 4 prints `line 2: unexpected EOF while looking for matching` ``` `'' ```. | READ, `crates/vfs-shell/src/syntax/parser.rs:334-347` (`eof_looking_for` calls `self.error`, which uses the current position); EXECUTED for bash in `debian:pinned` on 2026-12-09. |
| A listing page the machine holds is charged to no budget. `list_all` gathers every page of a directory into one vector, for `*`, `find`, `grep -r`, `cp -r`, `rm -r` and `ls -r`. | READ, `crates/vfs-shell/src/machine/files.rs:339-381`; the pipeline spec's status line names its decision 5 as not built. |
| The reason a line ended is one string on four layers: the module encodes `Fatal` as its `Debug` text, the binding builds the same spelling at five sites, the Python host builds it for `verb_calls`, and the host reads it back with a regular expression. | READ, `crates/vfs-shell-wasm/src/wire.rs:279-283`, `:591`; `crates/vfs-core/src/shell_binding.rs:557`, `:593`, `:635`, `:641`, `:643`; `src/vfs/shell/host.py:488`, `:410`, `:437`. |
| A refused word run by `xargs`, `env` or `timeout` reaches the builtin dispatcher, which prints `NAME: refused: REASON` and exits 2 with no classified fact. Typed at the top, the same word is refused before the line runs as `vfs.unsupported`. Through `xargs` the 2 becomes 123. | READ, `crates/vfs-shell/src/machine/builtins.rs:352-358`; `crates/vfs-shell/src/machine/exec.rs:1037-1046`; the review of landing 5, L6. |

## The problem

A caller reads the hint to choose its next call. A hint that names a hop budget after a line spent its output budget sends the caller to a setting that does not exist for it. A hint that promises a version from `stat` sends it to a program that prints none. A caret at the end of a long text leaves the caller to search for the quote. A space stripped from a name writes a different path from the one typed, and nothing says so. A held listing of a large directory is the one structure a line holds that no budget counts; at the reference deployment's tail of directories with thousands of children, it is bounded only by module memory.

## Decisions

1. **A `budget_exhausted` fact from a line carries a hint of its own.** The hint names the budget and the `limits` key that raises it, from `_Spent.data`. Reason: the contract hint is written for mounts; the line already knows the key.
2. **The `git` hint names what shows a version in a line.** Reason: `stat` shows none. The words are a choice to confirm.
3. **An unclosed quote, bracket or brace is placed at its opening character.** Reason: bash names the line of the opening quote (EXECUTED). The parser keeps the offset of each open construct.
4. **A held listing page is charged as the pipeline spec's decision 5 states, and released when dropped.** Reason: that decision is already ruled; it is unbuilt, not open.
5. **The terminal reason crosses as fields: a kind, a budget name and a limit.** `WireStatus::Ended`, the binding's `Ended` and the tuple Python reads carry them, and `_BUDGET_REASON` is removed. Reason: the review of landing 6 (L3) left it deferred at more than forty lines; the regular expression is the only reader.
6. **A word refused at run time through a child leaves the same `vfs.unsupported` fact as at parse time.** Reason: the line's result is how a caller learns why, and the review of landing 5 (L6) found the two paths differ.

## Tests

- `tests/shell/test_refusal_words.py`: a line ended by `output_bytes` renders a hint naming `output_bytes`, never "hop budget".
- `crates/vfs-shell/tests/syntax_errors.rs`: `echo x` / `echo 'a` / `b` / `c` places the error on line 2 at the quote's column.
- `crates/vfs-shell/tests/listing_pages.rs`: `echo /d/*` over a directory whose names exceed `memory_bytes` ends 137 with the memory budget.
- `tests/shell/test_host.py`: `env eval echo hi` keeps one `vfs.unsupported` fact.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: every terminal reason reads back as its fields.

## Scope

In: `src/vfs/shell/host.py`, `src/vfs/results/render.py`, `crates/vfs-shell/src/syntax/parser.rs`, `crates/vfs-shell/src/machine/{files,builtins}.rs`, the wire in `crates/vfs-shell-wasm/src/wire.rs` and `crates/vfs-core/src/shell_binding.rs`. Out: GNU option differences of single programs, which a later pass writes.

## Not checked

- The note that `rm -rf /` at the root mount reads "Invalid argument" is no longer true in a line: `rm -r` refuses the root in GNU's preserve-root words before any request (`crates/vfs-shell/src/programs/files.rs:1078-1093`). The router's own answer to a delete of `/` from a verb call was not read.
- `find` is not a program that runs another at this commit (no `-exec` in `crates/vfs-shell/src/programs/files.rs`), so only `xargs`, `env` and `timeout` reach a refused word.
- No line was run through the shell in writing this spec.

## Choices to confirm

1. **Whitespace around a segment.** Side taken: none here; `normalize_path` is the namespace's rule, stated in its docstring, and a change reaches every verb. The options are to refuse such a path in a line as `invalid`, or to keep the rule and say it in the shell reference. Keeping it is the cheaper to reverse.
2. **The `git` hint's words.** Side taken: "vfs keeps versions itself: /.vfs/trash holds deleted files", dropping the `stat` clause, until a program prints a version.

## One line

Each failure a line meets says what is true of that line: the right hint, the right place, the written path, and one classified fact however the word was reached.
