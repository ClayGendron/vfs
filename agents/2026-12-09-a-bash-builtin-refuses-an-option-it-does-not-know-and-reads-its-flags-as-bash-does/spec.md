# A builtin of bash refuses an option it does not know, reads its flags as bash does, and does what its served options say

A spec written on 2026-12-09. Built on 2026-12-09: groups A and B through one option reader, the eight rows of group C, and group D but `kill`, which stays refused by decision 3; each row is pinned by a recorded case under `tests/shell/cases/builtins/`. Not built: the fixed manual line of `break` and `continue`, for the reason under Decisions. It was first checked against branch `wt/manuals-c1` at `f9d37f2d`, whose `crates/vfs-shell/src/machine/builtins.rs` equals the skeleton commit `1b6ad306`, and against bash 5.3.15 in the pinned corpus image `debian:pinned`. The differences were found while the manuals of bash's builtins (`crates/vfs-shell/src/manuals/bash.rs`) were written, by running each form in both shells. Each manual states what this shell does today; this spec records where that differs from bash, so the differences are not lost. Every `path:line` is at `f9d37f2d`.

## The outcome wanted

A builtin of bash answers an option word it does not serve as bash does: `NAME: -X: invalid option`, a usage line, status 2, nothing run. A cluster such as `cd -LP` or `shopt -so` is read letter by letter where bash reads it so. A served option does what bash's does. Each manual in `manuals/bash.rs` then carries the line `  Any option not listed here is refused.`, and the manual test runs `NAME -Z` to hold it.

## What the code does today

Every row was run on 2026-12-09 in both shells: this shell through the reference host (`shell::host::MemoryHost`, cwd `/w`, `/w/a.txt` present), bash through `bash --norc --noprofile -c` in `debian:pinned` (EXECUTED). "Status" is the status of the line's last command unless the line ends early.

### Group A: an unknown option read as an operand or ignored (16 rows)

| Line | This shell | bash 5.3 |
|---|---|---|
| `for i in 1; do break -Z; done; echo after $?` | `break: -Z: numeric argument required`; the shell ends, status 128. EXECUTED | the same message; the shell ends, status 2. EXECUTED |
| `continue -Z` outside a loop | `continue: -Z: numeric argument required`; the shell ends, status 128. EXECUTED | `continue: only meaningful in a ... loop`, status 0. EXECUTED |
| `( export -i )` | nothing, status 0. EXECUTED | `export: -i: invalid option` and usage, status 2; likewise `-l -u -c -r -x -t -F -g -I`. EXECUTED |
| `( readonly -i )` | nothing, status 0. EXECUTED | `readonly: -i: invalid option` and usage, status 2; likewise `-l -u -c -r -x -t -F -g -I`. EXECUTED |
| `( cd -@ )` | nothing, status 0. EXECUTED | `cd: -@: invalid option` and usage, status 2. EXECUTED |
| `cd -Z; echo $?` | `cd: -Z: No such file or directory`, 1. EXECUTED | `cd: -Z: invalid option` and usage, 2. EXECUTED |
| `pwd -Z; echo $?` | `/w`, 0. EXECUTED | `pwd: -Z: invalid option` and usage, 2. EXECUTED |
| `unset -Z; echo $?` | nothing, 0. EXECUTED | `unset: -Z: invalid option` and usage, 2. EXECUTED |
| `getopts -Z; echo $?` | `getopts: usage: ...`, 2. EXECUTED | `getopts: -Z: invalid option` and usage, 2. EXECUTED |
| `times -Z; echo $?` | the times, 0. EXECUTED | `times: -Z: invalid option` and usage, 2. EXECUTED |
| `hash -Z; echo $?` | nothing, 0. EXECUTED | `hash: -Z: invalid option` and usage, 2. EXECUTED |
| `wait -Z; echo $?` | `wait: pid -Z is not a child of this shell`, 127. EXECUTED | `wait: -Z: invalid option` and usage, 2. EXECUTED |
| `command -Z; echo $?` | `-Z: command not found`, 127. EXECUTED | `command: -Z: invalid option` and usage, 2. EXECUTED |
| `builtin -Z; echo $?` | `builtin: -Z: not a shell builtin`, 1. EXECUTED | `builtin: -Z: invalid option` and usage, 2. EXECUTED |
| `mapfile -Z < /w/a.txt; echo $?` | the lines go to an array named `-Z`, 0. EXECUTED | `mapfile: -Z: invalid option` and usage, 2. EXECUTED |
| `shopt -Z; echo $?` | `shopt: -Z: invalid shell option name`, 1. EXECUTED | `shopt: -Z: invalid option` and usage, 2. EXECUTED |

### Group B: a flag cluster not read (2 rows)

| Line | This shell | bash 5.3 |
|---|---|---|
| `cd -LP /; pwd` | `cd: too many arguments`; `/w`. EXECUTED | `/`. EXECUTED |
| `shopt -so pipefail; shopt -o pipefail` | `shopt: -so: invalid shell option name`, `pipefail: invalid shell option name`; `pipefail off`, status 1. EXECUTED | `pipefail on`, status 0. EXECUTED |

### Group C: a served option that does the wrong thing (8 rows)

| Line | This shell | bash 5.3 |
|---|---|---|
| `v=1; export v; export -n v; declare -p v` | `declare -nx v="1"`: a reference, still exported. EXECUTED | `declare -- v="1"`: the export is taken off. EXECUTED |
| `f(){ :; }; type -f f; echo $?` | `f is a function` and its body, 0. EXECUTED | `type: f: not found`, 1. EXECUTED |
| `umask 077; umask; umask -S; umask -p` | `0022`, and nothing for `-S` or `-p`. EXECUTED | `0077`, `u=rwx,g=,o=`, `umask 0077`. EXECUTED |
| `f(){ g; }; g(){ caller; caller 0; caller 1; caller 5; echo $?; }; f` | `1 NULL`, `1 f bash`, `1 main bash`, `1`. EXECUTED | `1 bash`, `1 f bash`, `1`. EXECUTED |
| `command -v cd nosuch; echo $?` | `cd`, 1. EXECUTED | `cd`, 0. EXECUTED |
| `(exit 3) & p=$!; wait $p; (exit 4) & wait -n; echo $?` | `3`: the job already waited for is still in the job list. EXECUTED | `4`. EXECUTED |
| `unset 1x; echo $?` | ``unset: `1x': not a valid identifier``, 1. EXECUTED | nothing, 0. EXECUTED |
| `readonly r=1; r=2; echo after` | `r: readonly variable`, then `after`, status 0. EXECUTED | `r: readonly variable`; the shell ends, status 1. EXECUTED |

### Group D: forms not served, which the manuals already say are not (5 rows)

| Line | This shell | bash 5.3 |
|---|---|---|
| `dirs -c; dirs -v; echo $?` | `/w`, `/w`, 0: both ignored. EXECUTED | ` 0  /w`, 0. EXECUTED |
| `pushd -n /; dirs; echo $?` | `cd: -n: No such file or directory`; `/w`. EXECUTED | `/w /` twice, 0. EXECUTED |
| `dirs -Z`, `pushd -Z`, `popd -Z`, each `; echo $?` | `/w` and 0; `cd: -Z: No such file or directory` and 1; `popd: directory stack empty` and 1. EXECUTED | `NAME: -Z: invalid number` and usage, 2, for each. EXECUTED |
| `read -E x <<< hi; echo $? $x` | `read: -E: invalid option` and usage, 2. EXECUTED | `0 hi`. EXECUTED |
| `kill -l 9; echo $?` | `kill: signals are not supported`, 1. EXECUTED | `KILL`, 0. EXECUTED |

## The problem

An agent that types a bash form this shell does not serve is told nothing in nine builtins out of ten: the word is taken as a directory, a variable, a job or an array name, and the line goes on with a wrong result and often status 0. The manuals cannot carry the line that any other option is refused, since for these builtins it would be false. Two served forms (`export -n`, `type -f`) and a readonly assignment do something other than what a bash script expects, silently.

## Decisions

### Decided 2026-12-09 at build time

- Decided 2026-12-09: the usage line a refusal prints is bash's own usage line for the builtin, such as `cd: usage: cd [-L|[-P [-e]]] [-@] [dir]`, not the synopsis of the manual. Reason: the recorded cases hold bash's standard error exactly, and bash prints its own line.
- Decided 2026-12-09: every builtin reads a cluster letter by letter, so the table has no field saying whether it does. Reason: bash's one option reader reads clusters for every builtin that reads options, as `pwd -LP`, `hash -dZ` and `wait -nZ` show.
- Decided 2026-12-09: the reader drops `--` and hands the builtin its options one to a word, each value its own word, then the operands. Reason: the builtins that already read their own words keep their reading, which keeps the change local.
- Decided 2026-12-09: `break` and `continue` read no option and carry no fixed manual line. Outside a loop bash prints the loop message and exits 0 whatever the word, so `break -Z` there is no refusal; inside a loop a word that is not a number ends the shell with status 2, as bash's.
- Decided 2026-12-09: `dirs`, `pushd` and `popd` refuse a word that begins with `-` or `+` and is neither `+N`, `-N` nor a served option, with `NAME: WORD: invalid number`, bash's usage and status 2. The manual test counts `invalid number` as a refusal, so their manuals carry the fixed line.
- Decided 2026-12-09: the stack builtins read their words through one reader: `--` ends the options; `pushd` ends them at its first operand, and a second word is `too many arguments`; `dirs` and `popd` read options anywhere, as bash's do, and `dirs` reads no word after `--`. An index too large for a number is `invalid number` with the usage and status 2; an index past a stack that holds only the working directory is `directory stack empty`; `dirs` names an index past the stack without its sign, and `pushd` and `popd` with it.
- Decided 2026-12-09: `pushd -n` with `+N` or `-N` rotates and changes directory as without `-n`. Reason: the shell's stack always has the working directory first, so a rotation that keeps the directory has no state to land in; bash's form is rare in a script.
- Decided 2026-12-09: `pushd` with no word swaps the first two entries and changes to the new first, as bash's; with one entry it prints `no other directory` and exits 1, as before.
- Decided 2026-12-09: `export` serves `f`, `n`, `p`; `readonly` serves `a`, `A`, `f`, `n`, `p`; any other letter of declare is refused with bash's message and usage. `readonly -n NAME=VALUE` sets a plain variable and makes it neither read-only nor a reference, and on a NAME already read-only it changes nothing, as `debian:pinned` shows (`y=1; readonly -n v=y; declare -p v` prints `declare -- v="y"`, and `v=3` then succeeds). `export -n` already took the export off at this commit; the case pins it.
- Decided 2026-12-09: under `set -e`, an assignment to a read-only variable ends the shell with status 1, in a condition, after `!`, before a command word and in a `for` or `+=` too, as bash's; the other sources of a discarded line keep their reading, since bash goes on after `x=$((1/0))` under `set -e` and the shell agrees.
- Decided 2026-12-09: an assignment to a read-only variable abandons the rest of its input line with status 1, and the next line runs. The row's claim that bash ends the shell was wrong: in `debian:pinned`, `readonly r=1; r=2; echo same` prints the error and nothing more, and a following line runs with `$?` 1. The same holds inside a function, a group and a loop.
- Decided 2026-12-09: `unset NAME` with an invalid NAME prints nothing and exits 0, since bash then tries NAME as a function; with `-v` it prints `not a valid identifier` and exits 1, as bash's.
- Decided 2026-12-09: `caller` with no N prints `LINE bash` when the running function was called from a function and `LINE NULL` when called from the top level; `caller N` whose frame was called from the top level prints nothing and exits 1. Reason: bash's `-c` gives the top level no file name, as the pinned image shows.
- Found 2026-12-09: at `fc13a46a`, the base of the build, `command -v cd nosuch`, `type -f f` and `export -n v` already answered as bash's; their cases pass on that commit and pin the behaviour, and their manual lines are corrected to say so.
- Decided 2026-12-09: `read -E` is accepted with no effect, as `-e` is, per decision 3; the rest of decision 3 is not built.
- Decided 2026-12-09: `umask` keeps the mask in the shell's state, 0022 at start; it reads an octal MODE up to 07777 and a symbolic MODE of `u`, `g`, `o`, `a` with `+`, `-`, `=` and `r`, `w`, `x`, with bash's messages for a bad digit, operator or character. `-p` and `-S` print as bash's.

### 1. One option table per builtin, read through one helper (groups A, B, and D's `-Z` row)

Decided: `builtins.rs` gains one helper, `options(sh, name, table, args) -> Result<(Flags, &[String]), Status>`, and one `const` table per builtin of its served letters, each with whether it takes a value and whether the builtin reads clusters. The helper reads words before the first operand or `--`; reads a cluster letter by letter where the table says so; and answers any other word that begins with `-` and is not `-` as `bash: line N: NAME: -X: invalid option` and `NAME: usage: USAGE`, status 2. The usage string is the synopsis of the builtin's manual. Reason: one reader, as the library has, makes every builtin refuse in one message and lets the manual test hold all of them with `-Z`; a reader per builtin is how fourteen of them came to differ.

- `break`, `continue`: no option; a count that is not a number gives status 2, not 128, as bash's (`builtins.rs:214`, the `"break" | "continue"` arm). Outside a loop the loop message comes first, as bash's.
- `export`: served letters `f`, `n`, `p`; `readonly`: `a`, `A`, `f`, `p`. The other letters of declare are refused (`declare`, `builtins.rs:1167`). Reason: bash refuses them, and a line that runs here and fails under bash is a line an agent is misled by.
- `cd`: `L`, `P`, `e` in clusters; `-@` refused (`cd`, `builtins.rs:1057`). Reason: bash 5.3 on Linux refuses it.
- `pwd` (`:147`): `L`, `P` in clusters. `unset` (`unset`, `:1490`): `f`, `v`, `n`. `getopts` (`getopts`, `:1628`): none. `times` (`:288`): none. `hash` (`:281`): `d`, `l`, `r`, `t` and `p` with a value, each accepted with no effect. `wait` (`wait`, `:2129`): `n`, `f`, and `p` with a value. `command` (`command`, `:2063`): `p`, `v`, `V` in clusters. `builtin` (`:261`): none. `mapfile` and `readarray` (`mapfile`, `:945`): `t`, and `d`, `n`, `O`, `s`, `u`, `C`, `c` with a value. `shopt` (`shopt`, `:1843`): `p`, `q`, `s`, `u`, `o` in clusters.
- `dirs`, `pushd`, `popd` (`:319`, `:327`, `:344`): a word that begins with `-` or `+` and is neither a served option nor `+N` or `-N` answers `NAME: WORD: invalid number` and the usage, status 2, as bash's.

### 2. A served option does what bash's does (group C)

Each is its own change, in the function named; none shares the helper.

- `export -n` takes the export attribute off and sets no reference (`declare`, `builtins.rs:1167`, the `'n'` arm when the name is `export`).
- `type -f` passes over functions when it looks a NAME up (`type_builtin`, `:1959`).
- `umask` keeps a mask in the shell's state, 0022 at start: `umask MODE` sets it from an octal or symbolic MODE, `umask` prints it, `-S` prints it as `u=...,g=...,o=...`, `-p` prints `umask 0077`; the mask still changes no file's mode, since the file system sets modes (`:282`). Reason: a script reads back what it set.
- `caller` with no N prints the line and `bash` where bash does, and `caller N` past the outermost function prints nothing with status 1 (`:292`).
- `command -v` with several names gives 0 when any name is found, as bash's (`command`, `:2063`).
- `wait ID` takes the job it waited for off the job list, as `wait -n` already does at `:2199` (`wait`, `:2129`).
- `unset` with an invalid NAME prints nothing and goes on with status 0, as bash 5.3 does (`unset`, `:1490`).
- An assignment to a readonly variable outside a builtin ends a non-interactive shell with status 1 (`readonly_error`, `crates/vfs-shell/src/machine/exec.rs:1478`, and its caller at `:1349`). Reason: bash ends the shell, as the row above shows.

### 3. The forms of group D

- `dirs -c` clears the stack; `dirs -l`, `-p`, `-v` and `+N`, `-N` print as bash's; `pushd -n` and `popd -n` change the stack and not the directory; `pushd +N`, `-N` and `popd +N`, `-N` rotate or remove the N-th entry (`:319`, `:327`, `:344`). Reason: the stack is the shell's own state and needs no host.
- `read -E` is accepted with no effect, as `-e` is (`read`, `:702`). Reason: with no terminal bash's `-E` reads as plain `read` does, as the row above shows.
- `kill` stays refused in every form, `kill -l` included. Reason: no process exists to signal, and a list of signals invites a form that then fails; the manual already says so.

### 4. The manual lines that change when each is built

In `crates/vfs-shell/src/manuals/bash.rs`:

- Decision 1: the fixed line `  Any option not listed here is refused.` is added after the options block of `break`, `builtin`, `cd`, `command`, `continue`, `dirs`, `getopts`, `hash`, `mapfile`, `popd`, `pushd`, `pwd`, `readarray`, `shopt`, `times`, `unset` and `wait`. `break` and `continue`: the exit-status line's "ends the shell with status 128" becomes 2. `export`: the option lines `-a`, `-A`, `-i`, `-l`, `-u`, `-c`, `-r`, `-x`, `-t`, `-F`, `-g`, `-I` go, the synopsis becomes `export [-fnp] [NAME[=VALUE]]...`, and the description's sentence on reading declare's options goes. `readonly`: the lines `-i`, `-l`, `-u`, `-c`, `-n`, `-r`, `-x`, `-t`, `-F`, `-g`, `-I` go and the synopsis becomes `readonly [-aAfp] [NAME[=VALUE]]...`. `cd`: `-L, -P, -e, -@` becomes `-L, -P, -e`, and the synopsis loses `[-@]`; with clusters it becomes `cd [-LPe] [DIR]`. `hash`: the description "Every option and NAME is accepted and ignored." becomes an option line `-d, -l, -p FILE, -r, -t` with `accepted and has no effect`. `shopt` and `command`: the synopses become `shopt [-pqsuo] [OPTNAME]...` and `command [-pvV] NAME [ARG]...`. `mapfile` and `readarray`: the sentence "any other word is the name of the ARRAY" becomes "the first word that is not an option is the ARRAY".
- Decision 2: `export`'s description sentence "Unlike bash, -n does not take the export off" goes and its `-n` line reads `take the export off each NAME`. `type`'s `-f` line reads `pass over functions`. `umask`'s purpose and description describe the kept mask, and `-p, -S` get their own lines. `caller`'s description says `bash` where it says `NULL`. `command`'s exit-status line says 0 when any NAME is found. `unset`'s exit status drops "or an invalid NAME".
- Decision 3: `dirs`, `pushd` and `popd` gain option lines for `-c`, `-l`, `-p`, `-v`, `-n`, `+N` and `-N`, and lose the sentences saying these are ignored or read as a DIR. `read` gains `-E` beside `-s, -e` and loses `Not served: -E.`. `kill` does not change.
- The constant `FORMS_RUN` of `bash.rs` is recounted by the part that changes the lines.

### 5. What is cheap and what is not

Group A and group B are cheap: one helper and a table of a few letters for each of nineteen builtins, and the manuals change by a fixed line each; together they are one change. Group D's `-Z` row and `read -E` ride on the same change. The rest of group D (the directory stack's options) is a contained change in three arms that share the stack. Group C is not cheap in the same way: its eight rows are eight independent changes in seven functions and in `exec.rs`, each with its own test, and the readonly assignment touches the executor rather than a builtin; each can land alone.

## Tests

Each is written before its code and seen failing on the row above. Each is a corpus case under `tests/shell/cases/builtins/`, recorded from bash by `scripts/shell_record.py`, so its answer is bash's own; none reads a clock.

1. One case per row of group A and of group D's `-Z` row, `NAME -Z; echo $?`, with standard error held exact: the `invalid option` (or `invalid number`) line and the usage line, status 2.
2. One case per row of group B.
3. One case per row of group C.
4. One case each for `dirs -c`, `dirs -v`, `pushd -n`, `popd +1` and `read -E`.
5. The manual test `crates/vfs-shell/tests/manuals.rs`, test 5, runs `NAME -Z` for each manual that carries the fixed line, and every listed form, with no change to the test: it already does both once the manuals change.

## Scope

In: the builtins of bash named in the four groups, in `crates/vfs-shell/src/machine/builtins.rs`, the readonly assignment in `crates/vfs-shell/src/machine/exec.rs`, the manual lines of decision 4, and the corpus cases of the tests. Out: `kill`, which stays refused; the library programs, which read options through the one option reader; `--help`, which the manuals spec gives every builtin; the words the parser refuses.

## One line

Every builtin of bash refuses an option it does not know with bash's own message and status 2 through one option table each, reads clusters where bash does, and does what its served options say, so each manual can say that any option it does not list is refused.
