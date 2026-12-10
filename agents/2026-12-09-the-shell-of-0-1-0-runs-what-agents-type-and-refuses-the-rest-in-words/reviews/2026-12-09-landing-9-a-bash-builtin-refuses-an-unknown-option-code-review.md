# Code review of landing 9 of the 0.1.0 shell: a builtin of bash refuses an option it does not know and reads its flags as bash does

A fresh review, made without the author's account of the build, of the five commits `5453321f`, `95b3d5e8`, `cae6bba4`, `2f22d9ab` and `bb384b0e` on `wt/builtins` (base `fc13a46a`; the merge `91f0a225` and the recount `0946ad7d` that follow are other landings and are not reviewed), the working tree clean at `0946ad7d` apart from scratch build output. The declared contract is [the builtin-options spec](../../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md) with its "Decided 2026-12-09" section, inside [the scope spec](../spec.md); no spec review of it was read. Re-run: `cargo test --release -p vfs-shell --test corpus --test manuals` (corpus 2 passed, manuals 14 passed, exit 0); `cargo clippy -q -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings` (exit 0, no output); five mutations of the code, each run against `--test corpus` and restored from a backup copy. `scripts/ci.sh`, the Python suite and `scripts/docs.sh` were not run, by the brief. Probes: about 120 lines run through the crate's reference host (`support::run_case`, a throwaway test file since deleted) on this branch and on a scratch build of the base `fc13a46a`, each against bash 5.3.15 in `debian:pinned`, standard output and standard error compared separately. Method: one reviewer, lenses in order, each finding put through refutation, then the security lens in guidance mode. Box: 35 minutes, from 11:47 EST; every lens was run inside it. EXECUTED means the probe or test was run; READ means the file cited was read; INFERRED means reasoning only.

## Scope

- `5453321f` Record the cases where a builtin of bash refuses an unknown option or reads a cluster
- `95b3d5e8` A builtin of bash refuses an option it does not know and reads a cluster as bash does
- `cae6bba4` The manuals of bash's builtins say that any other option is refused
- `2f22d9ab` Served options of bash's builtins do what bash's do: umask, caller, wait, unset, read -E, readonly assignment
- `bb384b0e` The directory stack serves dirs -c -l -p -v, pushd -n, popd -n and +N, -N as bash's
- `git diff --stat fc13a46a..bb384b0e`: 43 files, 924 insertions, 175 deletions; `crates/vfs-shell/src/machine/builtins.rs`, `exec.rs` (one hunk), `shell.rs` (the `umask` field), `manuals/bash.rs`, `tests/manuals.rs` (one line), 17 corpus cases under `tests/shell/cases/builtins/`, one line out of `tests/shell/known_failures.txt`, the spec.

## Acceptance criteria against evidence

- Test 1, "one case per row of group A and of group D's `-Z` row ... the `invalid option` (or `invalid number`) line and the usage line, status 2": met, EXECUTED. `builtins/an-unknown-option-is-refused`, `builtins/cd-reads-a-cluster-and-refuses-an-unknown-letter`, `builtins/export-and-readonly-refuse-declare-letters`, `builtins/break-with-a-word-not-a-number`, `builtins/the-directory-stack-refuses-an-unknown-option`; a mutant that drops the unknown-letter refusal in `options()` fails the corpus. Three unlisted letters (`-k`, `-y`, `-1`) for each of the 19 fronted builtins and `caller` answer as bash's, standard error exact, but for the `dirs -1` and `pushd -1` wording of L3.
- Test 2, "one case per row of group B": met, EXECUTED. `cd -LP /` and `shopt -so pipefail` are pinned; a mutant that reads only the first letter of a cluster fails the corpus.
- Test 3, "one case per row of group C": met for the eight rows, EXECUTED; the readonly row's claim was corrected by decision (the line is abandoned, the shell does not end), and the case `builtins/an-assignment-to-a-readonly-variable-abandons-the-line` pins it; a mutant that drops the `Flow::Discard` arm fails the corpus. The same rule under `set -e` is not pinned, and is broken (H1).
- Test 4, "`dirs -c`, `dirs -v`, `pushd -n`, `popd +1` and `read -E`": met, EXECUTED; a mutant that leaves `dirs -c` without clearing fails the corpus.
- Test 5, the manual test runs `NAME -Z` and every listed form: met, EXECUTED (`every_listed_form_of_a_builtin_runs_as_its_manual_says` passes). The added `invalid number` arm of `refused()` (`crates/vfs-shell/tests/manuals.rs:505`) makes a served form stricter and an unserved form looser only by bash's own refusal text of the directory stack; no other builtin or program prints `FORM: invalid number` for an option word (READ), so no false manual line can hide behind it.
- Decision on `--`, "the reader drops `--` and hands the builtin ... the operands": met for the 16 builtins behind `options()`, EXECUTED (`cd -- -dir`, `unset -- -x`, `command -v -- echo`, `builtin -- echo`, `mapfile -t -- G`, `getopts -- ab o -a`, `times --`); not met for `dirs`, `pushd`, `popd`, which refuse `--` (H2).

## Findings, most severe first

1. High (adversarial, critical; a regression): an assignment to a read-only variable no longer ends the shell under `set -e`. `crates/vfs-shell/src/machine/exec.rs:1305` turns the failure into `Flow::Discard(1)`, which the list runner at `exec.rs:216` swallows before the `errexit` test at `exec.rs:365` can see a non-zero status. `set -e; readonly r=1` then `r=2` on the next line, then `echo next $?`: bash prints `r: readonly variable` and ends with status 1; this branch prints `next 1` and ends 0; the base `fc13a46a` ended with 1, as bash (EXECUTED, the three forms: same line, own line, inside a function). A script that relies on `set -e` to stop at a failed assignment runs on. Close: in the readonly arm, return `Err(Flow::Exit(1))` when `sh.options.errexit && !sh.in_condition` (or apply the `errexit` test to `Discard` in the list runner, which would also cover the other `Discard` sources only if bash exits for them, to be checked), and add a corpus case recorded from bash with the three forms and an `r=2 || echo or` form.
2. High (adversarial, major with a demonstrated failure; a regression for two of three): `dirs --`, `popd --` and `pushd -- DIR` are refused with `NAME: --: invalid number`, the usage line and status 2. `refuses_number` at `crates/vfs-shell/src/machine/builtins.rs:1374` counts `--` as a bad word (it starts with `-`, is longer than one byte, and its tail `-` is not a digit). bash 5.3: `pushd -- /tmp` prints `/tmp /work`, 0; `popd --` and `dirs --` print the stack, 0; the base printed the stack for `dirs --` and `popd --` as bash, and sent `pushd -- /tmp` to the home directory (EXECUTED). `pushd -- "$dir"` is the defensive form a script uses for a name that may begin with `-`, and this change makes it fail outright. Close: in `dirs`, `pushd` and `popd`, drop a leading `--` and read every later word as an operand, as `options()` does; pin `pushd -- /tmp; popd --; dirs --` in a recorded case.
3. Medium (contract, divergence from the oracle): `readonly -n` is refused, `readonly: -n: invalid option` and status 2, where bash 5.3 accepts it: `y=1; readonly -n v=y; declare -p v` prints `declare -- v="y"`, status 0 (EXECUTED). The table at `builtins.rs:1742` serves `aAfp`, as the decision says, but the spec's own group A row lists `-i -l -u -c -r -x -t -F -g -I` as bash's refused letters and leaves `-n` out, so the decision and the oracle disagree; the base accepted `-n` and made a read-only reference, also wrong. Close: serve `n` for `readonly` with bash's effect (the value set, no reference made) and pin it, or record it as a deliberate difference in the deltas list with the reason.
4. Low (adversarial, minor): `umask -S MODE` sets the mask and prints nothing; bash prints the new mask, `u=rwx,g=rx,o=` for `umask -S 027` (EXECUTED). Fix text: in `umask` (`builtins.rs:356`), after a MODE is set with `-S`, print the mask in the symbolic form.
5. Low (tests, a survived mutant on a form the spec does not list): `umask -pS` printing `umask -S u=...` is not pinned; a mutant that prints `umask u=...` passes the corpus (EXECUTED). Fix text: add `umask -pS` to `builtins/umask-keeps-the-mask-it-was-given.sh` and re-record.
6. Low (adversarial, minor): the directory stack's out-of-range answers differ from bash's. An index past `usize` (`dirs +99999999999999999999999`) gives `index out of range`, status 1, where bash says `invalid number`, its usage and 2; `dirs -5` keeps the sign in `dirs: -5: directory stack index out of range` where bash prints `5` (`stack_range`, `builtins.rs:1228`, trims only `+`); `dirs -1` with no saved entry says `index out of range` where bash says `directory stack empty` (EXECUTED). Fix text: parse the index with overflow refused as `invalid number`, strip either sign in the message, and answer `directory stack empty` when the stack holds the working directory alone.
7. Low (adversarial, minor): the stack builtins read options anywhere on the line. `pushd /tmp -n` pushes and exits 0 where bash prints `pushd: too many arguments` and exits 1; `dirs +1 -v` prints the bare entry where bash prints ` 1  /work` (EXECUTED). Fix text: read the stack builtins' options only before the first operand, as `options()` does.

## Lenses

### Contract

Method: each decision of "Decided 2026-12-09" and each row of groups A to D run on this branch, on the base and in bash. Groups A, B and D's `-Z` row, the cluster rule, the usage lines (bash's own, byte for byte), `export`'s and `readonly`'s letters but `readonly -n` (finding 3), `unset` of an invalid name with and without `-v`, `caller` from a function and the top level, `wait ID` taking its job off the list, `read -E` and `read -rE`, `umask` octal, symbolic and its three error messages, `type -f`, `command -v` with a missing name, and the readonly assignment inside a function, a subshell, `if`, `for`, `while`, `case`, a brace group, a pipeline stage, a command substitution, `&&` and `||`, with a here-document before it, with a redirection and with several assignments, all answer as bash (EXECUTED). Close-out: clean but findings 1, 2, 3 and 4; the manual lines of the changed builtins were read against these runs and the manual test, and no line was found false (READ, EXECUTED).

### Scale

Method: every loop on caller input in the new code. `options()` walks each word once and each letter once; `refuses_number`, `stack_index` and `has` are single passes; `umask` rejects any octal above 07777 before use and a symbolic MODE is one pass; `pushd +99999999999`, `dirs -99999999999`, `umask 99999999999`, `wait 99999999999999999999` and `break 99999999999999999999` each return at once (EXECUTED); no allocation grows beyond the words given. No storage statement is touched. Close-out: clean.

### Tests

Method: the 17 cases read, five mutations run from a backup copy: the unknown-letter refusal dropped, the `Discard` arm dropped, a cluster read to its first letter only, `dirs -c` not clearing, `umask -pS` printed without `-S`. The first four fail the corpus; the fifth survives (finding 5). `parameters/readonly-assignment-in-subshell-status` left `known_failures.txt` for the right reason: `(r=2; echo "not reached")` is abandoned at the assignment and the subshell's status is 1, as the record holds (READ, EXECUTED). Close-out: the readonly rule under `set -e` and the `--` of the stack builtins are not pinned, which is how findings 1 and 2 reached the branch; otherwise clean.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

Method: the option reading of the changed builtins now lives in three places: `options()` with its `OptionTable` for 16 builtins, `refuses_number` with the `has()` scans for `dirs`, `pushd` and `popd`, and declare's own letter check for `export` and `readonly` (`builtins.rs:1741`). The second reader is where findings 2 and 7 come from: it does not stop at `--` or at the first operand. A `+N`/`-N` hook on `options()` would let the stack builtins share the one reader. Close-out: no other misplacement found.

### Adversarial

Method: about 120 forms from the brief's lists run through the reference host on the branch and the base and in bash: `cd` with `-`, `--`, `-- -dir`, `-P ..`, `''`, CDPATH, `-1`; `pwd -P -L -LP --`; `unset -f -v -n 'a[1]' --`; `command -v -V -p -- -vV`; `builtin echo -n`, `builtin --`; `wait`, `wait -n`, `-f`, `%1`, `-p var -n`, `-n -p var`, two pids, `-1`; `mapfile -t -n -s -O -d '' -C -c --`, `-tn1`, `readarray -t`; `shopt -s -u -q -p -o -po -so -sq` and two names; `getopts` loops with `OPTARG`, silent mode and `--`; `hash -r -t -d -l -p`; `umask` in every served form; `times --`; `break` and `continue` with `-1`, `0`, a huge count, two words and outside a loop; `export` and `readonly` with every served and refused letter; `declare -x -r -xr`, `local -r`, `typeset -x` (unchanged); the stack builtins with `-c -l -p -v -n`, `+N`, `-N`, clusters, huge indexes and `--`; Discard in every compound form named above. Differences from bash that predate this change and are not counted: `break 1 2` runs on (bash: `too many arguments`, the shell ends 1), the message of `wait` with a huge id, `hash -t` and `hash -d` accepted with no effect by decision, `exec 3<` and `trap` refused by ruling, and the mask changing no file mode by decision. Close-out: findings 1, 2, 4, 6 and 7; the rest clean.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries the diff touches: a caller's option words, which now reach a fixed table and bash's fixed messages; the `umask` value, which is shell state only and changes no file's mode; the directory stack, which holds paths the caller already reached through `cd`.

- Rejected: a refusal echoing an attacker's bytes into standard error. The echoed letter or word is the caller's own, printed into the caller's own standard error, as bash does.
- Rejected: `umask` widening a file's permissions. The mask is printed and kept, and no write reads it (READ, `shell.rs` field doc; EXECUTED, `umask 077; touch` leaves the mode as before).
- Rejected: an index into the stack reading past its end. `stack_index` checks the length and an overflowing number does not parse; every out-of-range form returns status 1 with a message (EXECUTED).

## Standards checks

- *Tests first*: the five case commit `5453321f` precedes the code commits; not reproduced red on the base for this review.
- *The constitution* (`context/standards/constitution.md`): not read for this review; the diff composes no storage primitive.
- *The production posture* (`AGENTS.md`): holds; no storage statement, no batch path, no designed cap, no numpy.
- *The patterns standard* (`context/standards/how-we-code.md`): not read in full; one reader for the builtins' options is the pattern the spec names, with the stack builtins outside it (Ownership).
- *Tooling*: `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -D warnings` clean, so `clippy::arithmetic_side_effects` holds (EXECUTED); no comment of the diff exceeds two lines and none cites a spec or decision number (READ, scanned).

## Disposition

- H1, fixed: `readonly_error` and the temporary-assignment arm in `exec.rs` return `Flow::Exit(1)` under `set -e`. The oracle ends the shell in every form, a condition, `!` and `r=2 true` included, so no condition test applies. `$((1/0))` under `set -e` goes on in bash and in the shell, and `((1/0))` ends both; only the read-only arm differed. Pinned by the `builtins/errexit-readonly-*` cases (own line, same line, function, `||`, `if`, `!`, subshell, before a command, `for` and `+=`) and `builtins/errexit-arithmetic-*`; the cases that failed before the fix are own line, function, `||`, `if`, `!` and before a command.
- H2, fixed: `dirs`, `pushd` and `popd` read their words through one reader, `stack_words`, where `--` ends the options; `pushd` hands its directory to `cd` after `--`. Pinned by `builtins/the-directory-stack-reads-double-dash`.
- M3, fixed: `readonly` serves `-n`, which sets the value with no read-only flag and no reference, and on a name already read-only changes nothing, as the oracle shows. Pinned by `builtins/readonly-n-sets-a-plain-variable`; the manual lists `-n`.
- L4, fixed: `umask -S MODE` prints the new mask in the symbolic form. Pinned in `builtins/umask-keeps-the-mask-it-was-given`.
- L5, fixed: `umask -pS` is added to the same case.
- L6, fixed: a number too large is `invalid number` with the usage and status 2; `dirs -5` names `5`; an index past a stack with no saved entry is `directory stack empty`. Pinned by `builtins/the-directory-stack-index-messages`.
- L7, fixed by the reader of H2: `pushd /tmp -n` is `too many arguments`, status 1; `dirs +1 -v` prints ` 1  /work`. Pinned by `builtins/the-directory-stack-reads-options-where-bash-does`.
- Found, not fixed: a `pushd` to a missing directory says `cd:` where bash says `pushd:`; it predates this landing. `a[1/0]=2` under `set -e` was not checked against the shell.

## Verdict

Does not land yet: H1 (an assignment to a read-only variable no longer ends the shell under `set -e`, where the base and bash end it with status 1) and H2 (`pushd -- DIR`, `popd --` and `dirs --` are refused with status 2, where bash serves them and the base served two of them).
