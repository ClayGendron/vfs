# The shell language matches bash in the forms the known-failures list still holds

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), its decision 5, and its reviews) and is not needed for 0.1.0.

## The outcome wanted

The forms below answer as bash 5.3.15 answers them, and each closed cause leaves `tests/shell/known_failures.txt` with its cases.

## Builds on

- [The shell closes its known failures](../2026-11-21-the-shell-closes-its-known-failures/spec.md), built for its bounded week; its table "The failures by cause, 2026-12-09" is the grouping used here.
- The corpus ratchet, `crates/vfs-shell/tests/corpus.rs`, built.

## What the code does today

| Fact | How it is known |
|---|---|
| `select` does not raise `loop_depth`, so `break` inside it, outside any other loop, prints "only meaningful in a `for', `while', or `until' loop" and returns 0, and the menu goes on. | READ, `crates/vfs-shell/src/machine/exec.rs:775-787`, `crates/vfs-shell/src/machine/builtins.rs:2428-2471`, `:225-233`; `for` raises it at `exec.rs:693`. |
| `run_select` prints the menu before every prompt. Bash prints it once, and again only after an empty reply. | READ, `builtins.rs:2438-2442`; EXECUTED for bash: `printf '1\n2\n' \| bash -c 'select x in a b; do echo got $x; done'` prints the menu once, then `#? ` before each choice. |
| A last reply with no newline runs the body once. Bash discards it: `printf 2 \| bash -c 'select ...'` prints the menu, `#? `, a newline and status 1, and runs nothing. | READ, `builtins.rs:2445-2468`; EXECUTED for bash on 2026-12-09. |
| `time` is parsed into `Pipeline::timed` and read by nothing, so it prints no times. Bash prints `real`, `user` and `sys` to standard error, or `TIMEFORMAT`'s form. | READ, `crates/vfs-shell/src/syntax/parser.rs:611-622`, `crates/vfs-shell/src/syntax/ast.rs:62`; no `.timed` reader under `crates/vfs-shell/src/machine/`; EXECUTED for bash. |
| `BASH_VERSION` and `BASH_VERSINFO` are never set, so `${!BASH_V@}` is empty. Bash prints `BASH_VERSINFO BASH_VERSION`. | READ, the startup variables `crates/vfs-shell/src/machine/exec.rs:176-193`; no other site sets either; the prefix walk `crates/vfs-shell/src/machine/expand.rs:898-911`; EXECUTED for bash. |
| `/dev/null` is served by the machine for redirections, `test` and programs that read a file, and by neither host for a listing or a `stat`. | READ, `crates/vfs-shell/src/machine/exec.rs:2311-2320`, `crates/vfs-shell/src/machine/test.rs:41`, `crates/vfs-shell/src/programs/mod.rs:295-297`; no `/dev` entry in `crates/vfs-shell/src/host/memory.rs` or `src/vfs/shell/host.py`. |
| A here-document the input ends warns when its redirection is applied, not at parse, so three forms differ from bash. | READ, `crates/vfs-shell/src/machine/exec.rs:2494`; decision 3 of the known-failures spec, as amended, records the three forms with bash's output. |
| `$_` starts unset. Bash sets it at startup to the path it was run as: `/usr/bin/bash` when found on `PATH`, `/bin/bash` when run by that path. | READ, `exec.rs:1098` and `:1323` are the only sites that set `_`; EXECUTED for bash on 2026-12-09. |
| `tests/shell/known_failures.txt` lists 39 cases. | READ, the file at `363b6a41`. |

## The 39 cases by cause

The known-failures spec's table of 2026-12-09 held 43. It still holds at `363b6a41` but for one row: "Program option readers and missing program forms" fell from 7 cases to 3.

| Cause | Cases | Cost |
|---|---|---|
| Program forms | 3: `programs/grep/include-glob-with-recursive`, `programs/tr/repeat-construct-in-set2`, `programs/wc/directory-operand-is-an-error` | S each |
| Output process substitution and its `wait` | 4: `process-substitution/*` | L |
| Descriptor forms | 7: `redirections/*` but the posix-mode one | M to L |
| Fatal error in a subshell or a posix-mode special builtin | 5 | M |
| `printf` floats as `long double` | 2: `builtin-printf/float-*` | L |
| `printf %(...)T` under a POSIX `TZ` | 1 | M |
| `~+`, `~-` from the directory stack | 3: `tilde-expansion/*` | M; the cases `cd` into `/usr`, which the reference host's world does not hold |
| `extglob` read at parse time | 4 | M to L |
| Brace expansion before parameters are parsed | 3: `brace-expansion/*` | M |
| `set -x` traces | 2: `options/xtrace-*` | M |
| Single forms | 5: `arithmetic/obsolete-bracket-form`, `filename-expansion/compgen-g-lists-matches`, `filename-expansion/backslash-in-an-unquoted-variable-pattern`, `found/default-word-keeps-a-backslash-before-a-letter`, `found/here-document-delimiter-from-an-expansion-is-literal` | S to M each |

## Decisions

1. **`select` is a loop.** It raises `loop_depth`, takes `break N` and `continue N` as `for` does, prints its menu once and after an empty reply, and ends with status 1 on a last reply with no newline, running nothing. Reason: bash's answers above.
2. **`time` prints bash's three lines to standard error, or `TIMEFORMAT`'s form.** The times come from the host's clock through the `time` value `date` already reads; `user` and `sys` print `0m0.000s`. Reason: the machine has no process times, and bash prints zeros for a builtin pipeline (EXECUTED).
3. **`BASH_VERSION` and `BASH_VERSINFO` are set at startup to the bash release the corpus is recorded against, 5.3.15.** Reason: the corpus is the contract.
4. **The here-document warning moves to parse time.** The parser returns its warnings beside the tree, and the driver prints them before the line runs or before a syntax error. Reason: the review of landing 8 found this needs a change of the parser-driver interface; the three forms are already recorded.
5. **`$_` starts as `/bin/bash`, the value of `BASH`.** Reason: bash sets it to the path it was run as, and the shell's own `BASH` says `/bin/bash` (`exec.rs:183`).
6. **The `~+` and `~-` cases get `/usr` in the reference world.** Reason: the cases are bash's; the world is the harness's.

## Tests

Each decision is a recorded case under `tests/shell/cases/`, recorded by `scripts/shell_record.py`, seen failing first; each closed known failure leaves `tests/shell/known_failures.txt`, held by `corpus::the_corpus_matches_the_known_failures_list`.

## Scope

In: `crates/vfs-shell/src/machine/{builtins,exec}.rs`, `crates/vfs-shell/src/syntax/parser.rs`, the reference world of `crates/vfs-shell/src/host/memory.rs`. Out: the 39 cases' causes beyond the six decisions, each listed above with its cost; GNU option differences of single programs.

## Not checked

- Whether a corpus case depends on `ls /dev/null` or `stat /dev/null`; the memory host's lack of `/dev` was read, not run.
- The `$_` value the corpus recorder sees; the review of landing 8 reported `bash`, and the oracle printed `/usr/bin/bash` and `/bin/bash` by invocation.
- No line was run through the shell in writing this spec.

## Choices to confirm

1. **`$_` at startup.** Side taken: `/bin/bash`, matching `BASH`. The other side is the recorder's value, which depends on how it invokes bash.
2. **`/dev/null` in the hosts.** Side taken: not added; the machine serves every reading and writing form. A host entry would make `ls` and `stat` answer, and is additive.

## One line

`select`, `time`, `${!BASH_V@}`, the here-document warning and `$_` answer as bash does, and the 39 known failures stay grouped by the cause that closes them.
