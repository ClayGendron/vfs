# Code review: landing 8, grep stops reading at its answer, the text fixes, and the known-failure fixes

Reviewed on 2026-12-09, three changes on three branches: `wt/grep-stop` (`git diff abbdd925..614fc8ab`, against `agents/2026-12-09-grep-stops-reading-at-its-answer/spec.md`), `wt/text-fixes` (`git diff d5f35dbd..5686c954`, against GNU coreutils 9.12), and `wt/kf-fix` (the commits `47d65def`, `b9383c09` and `aeeb6370` only, against `agents/2026-11-21-the-shell-closes-its-known-failures/spec.md`). Oracle: `debian:pinned` (bash 5.3.15, GNU grep, coreutils 9.12). The shell under review was driven by a throwaway test beside `crates/vfs-shell/tests/support` in each worktree, which ran each script on a fresh `MemoryHost` with the corpus environment and printed stdout, stderr, status and the `ended` reason; the same scripts ran in the oracle and the outputs were diffed. EXECUTED means the probe was run; READ means the file cited was read; INFERRED means reasoning from the code.

## Verdicts

grep-stop: Does not land yet: `grep -l -m N` and `grep -L -m N` on a pipe now end their writer with 141 where GNU reads to the end and the base matched it (G1); the fix is one condition.

text-fixes: Does not land yet: `uniq -f 99999999999999999999` now runs without end, with no budget stopping it (T1), and `uniq -f +1` and `uniq -s ' 1'` are now refused where GNU and the base take them (T2).

kf-fix: Lands, with K1 and K2 written in: every globstar neighbour probed matches bash, and the `$_` and `cdable_vars` fixes hold for the forms they name.

## Time box

40 minutes for the three, from 09:43 to 10:23 America/New_York. Reached: the three diffs read in full; about 120 probe lines against the oracle (grep 55, tr/sort/uniq 55, globstar/`$_`/`cd` 35); the endless-line memory bound of `read_to_answer`. Not reached: a rerun of the changes' own laws and corpus cases (the shared machine's builds took most of the box), a mutation of the recorded cases, the ownership lens beyond placement, symlink forms (`ln` is not served by the shell's world), and the security lens beyond the note below.

## grep-stop

### G1 (High). `grep -l -m N` and `grep -L -m N` on a pipe end the writer with 141; GNU reads to the end. EXECUTED.

What a caller sees: `seq 1 200000 | grep -l -m1 5; echo ${PIPESTATUS[@]}` prints `(standard input)` and `141 0` here and `(standard input)` and `0 0` under GNU; the same for `-l -m5`, `-L -m1` and `-m1 -l -c`. At the base `grep` read standard input whole for every form, so the writer ended 0 as GNU's does: this is a regression of the status the spec sets out to make right, against its Decision 4 ("output and statuses are otherwise unchanged").

Where: `crates/vfs-shell/src/programs/grep.rs:273` takes `read_to_answer` whenever `options.max.is_some()`, and `read_to_answer` stops at the Nth selected line whatever `-l` or `-L` asks.

Smallest fix: take the early path for `-m` only when neither `-l` nor `-L` is given: `path == "-" && (options.quiet || (options.max.is_some() && !options.files_with && !options.files_without))`, and add `seq 1 200000 | grep -l -m1 5; echo ${PIPESTATUS[@]}` with `(standard input)` and `0 0` to `grep_q_and_m_stop_reading_a_pipe_at_their_answer` or a recorded case. GNU's `grep -l` without `-m` ends its writer with 141 (EXECUTED); the shell reads to the end there, as the spec leaves it, and that is a separate difference.

### Checked and found as GNU

EXECUTED, the shell's output equal to the oracle's: `-m1 -c`, `-q -e 7 -e 5`, `-m1` on a file operand beside a pipe, `-m1 5 f - f`, `-m1 -H -`, `-qv`, `-m1 -v`, `-m1 -o`, `-q -m1 -c`, `-m1 -n -A1 -B1`, `-m1 -C2`, `-m1 -x`, `-m1 -w`, `-m1 -i` with no match, `-m1 -A1 -v`, `-m1 -A5` past the end, `-m1 -A3 -c`, `-q 5 - nofile`, `-sq 5 nofile -`, `-m1 ''`, `--max-count=1`, `--quiet`, `set -o pipefail` with `-q` (141), a 100,000-byte first line before the match, and `-m1 -E '(5'`. A line with no newline that never ends (`while :; do printf %s "$s"; done | grep -q 5`) ends with status 137 and `ended` `Budget("memory", 67108864)`, as the whole read does (`grep -c` on the same writer): `read_to_answer` checks `fits` on every chunk, so its buffer is bounded by the memory budget.

### Differences found at the base too, not this change's

EXECUTED with file operands, which take the unchanged whole-read path, so they are not caused by `read_to_answer`: `printf '5\n15\n25\n35\n' > f; grep -m 2 -A 3 5 f` prints a `--` between the adjacent lines `5` and `15` (GNU prints none); `grep -m2 -A2 -o 5` prints the context lines `6` and `7` (GNU prints only `--` between matches under `-o`); `echo 5 > f; grep -q 5 f nofile` reports `nofile` (GNU stops at the first match); `grep -m1 -f /dev/null` selects every line (GNU selects none); `-b` is ignored; a binary input answers `Binary file (standard input) matches` on stdout (GNU 3.x writes `grep: (standard input): binary file matches` to stderr); `{ grep -m1 5; cat; } < f` leaves nothing for `cat` (GNU positions a regular-file standard input after the matching line). `-z` is refused as not served.

### Lenses

Contract: G1 breaks Decision 4; Decisions 1, 2, 5 to 9 hold on every probe above. Scale: the per-chunk `fits` check and the single forward scan (`from` advances past every judged line) keep the read linear and bounded. Tests: the three laws and the three cases pin `-q`, `-m`, `-m0`, `-m -A`, `-m -B`, `-c -m` and a line spanning two chunks; none covers `-l -m` or `-L -m`, which is how G1 went unseen. Ownership: the early read lives in `grep.rs` beside `search`, its one user; the twice-judged lines are the spec's Decision 5. Adversarial: the probes above. Security: no trust boundary crossed; the only resource is memory, bounded by the budget (EXECUTED above).

### Disposition

G1: fixed on `wt/grep-stop`. The early read is taken for `-q`, or for `-m` given without `-l` and without `-L` (`crates/vfs-shell/src/programs/grep.rs`). The neighbours were checked in the pinned image first and the condition matches them: `-q -l`, `-q -L`, `-q -c`, `-m1 -c`, `-m1 -o` and `-m1 -v` end the writer 141; `-l -m1`, `-l -m5`, `-L -m1`, `-m1 -l -c` and `-m1 -L -c` end it 0; `-c` alone ends it 0; `-l` and `-L` alone end it 141, which the shell still does not, recorded under the spec's "Not built". Pinned by the law lines `grep -l -m1` and `grep -L -m1` in `grep_q_and_m_stop_reading_a_pipe_at_their_answer`, and by the recorded case `programs/grep/list-with-max-count-reads-a-pipe-to-the-end`, which failed before the fix (EXECUTED).

Older differences: two fixed, each one condition in `search`, each with a recorded case that failed before the fix (EXECUTED). `grep -m 2 -A 3` no longer prints `--` between adjacent lines (`programs/grep/after-context-of-adjacent-matches-has-no-separator`); `-o` with context passes the context lines over and keeps the `--` between groups (`programs/grep/only-matching-with-context-prints-separators-only`). The rest (`-q` with a missing later file, `-f /dev/null`, `-b`, the binary-file message's stream, `{ grep -m1 5; cat; } < f`) are recorded under the spec's "Not built".

## text-fixes

### T1 (High). `uniq -f` with a count past `usize` runs without end. EXECUTED.

What a caller sees: `printf 'a\na\n' | uniq -f 99999999999999999999; echo $?` prints `a` and `0` under GNU at once; here the line did not end in 20 seconds, nor in 300 in a second run, and no budget ended it. `uniq_count` (`crates/vfs-shell/src/programs/text.rs:1430`) reads a count too large for a `usize` as `usize::MAX`, and the field skip (`text.rs:1496`, `for _ in 0..skip_fields`) loops that many times for every line, charging no step. At the base the same count parsed to 0, so the hang is new for this form; a count such as `-f 4000000000` already looped four billion times a line at the base.

Smallest fix: end the skip once the line is used up: `for _ in 0..skip_fields { if rest.is_empty() { break; } ... }`, and add `uniq -f 99999999999999999999 f` to `skip-and-check-counts-must-be-numbers.sh` (the case holds `-w 99999999999999999999` but not `-f` or `-s`).

### T2 (Medium). `uniq -f +1` and `uniq -s ' 1'` are refused; GNU and the base take them. EXECUTED.

What a caller sees: `printf 'a\nb\n' | uniq -f +1; echo $?` prints `uniq: +1: invalid number of fields to skip` and `1` here, and `a` and `0` under GNU; `uniq -s ' 1'` likewise. GNU reads the count with `xstrtoumax`, which takes leading blanks and a `+`; the base's `str::parse::<usize>` took `+1`. `uniq_count` accepts ASCII digits only.

Smallest fix: in `uniq_count`, strip leading blanks and one `+` before the digit check. `-f -1`, `-w x`, `-s 1k` and `-w ''` already answer as GNU (EXECUTED).

### T3 (Medium, at the base too). `tr -c -t` maps every byte outside SET1. EXECUTED.

What a caller sees: `echo abcdef | tr -ct a x` prints `axxxxxx` with no newline here, and `abcdef` under GNU, which truncates the complemented SET1 to SET2's length before translating. The new truncation (`text.rs:1775`) is skipped when `complement` is set, so `-t` is still wrong beside the form this change fixes. INFERRED to be the base's output too, since the base truncated SET2 only. Also `tr -t ab ''` prints `abcdef` as GNU does.

Smallest fix: truncate the complemented SET1 the same way, or record the form in `known_failures.txt` with a case.

### T4 (Low). `-t` with a `[c*]` repeat in SET2 still differs from GNU. EXECUTED.

`echo abcdef | tr -t abc 'x[y*]'` prints `xxxdef` (GNU `xyydef`); `tr -t abc '[y*]'` prints `   def` (GNU `yyydef`). The change skips truncation when SET2 holds a repeat, and the repeat itself is the listed known failure `programs/tr/repeat-construct-in-set2`; `tr -t abcd 'x[y*2]'` already matches (`xyydef`). Fix text: none here; the known failure's fix should cover `-t`.

### T5 (Low). `sort` takes option pairs GNU refuses. EXECUTED.

`sort -cC`, `sort -C --check` and `sort --check=diagnose-first -C` answer status 1 here; GNU answers `sort: options '-cC' are incompatible` and 2. `sort -C - -` answers 1; GNU `sort: extra operand '-' not allowed with -C` and 2. `sort -Mn` sorts; GNU `sort: options '-Mn' are incompatible` and 2. Fix text: refuse `-c` with `-C` (or a `--check` word that disagrees) and `-M` beside `-n`, `-g`, `-h`, `-V` in `sort`'s option loop, with GNU's lines.

### Checked and found as GNU

EXECUTED: `tr -t` with `[:lower:]` and `a-z` in SET1, `[:upper:]`/`[:lower:]` both ways, `-dt a`, `-st ab x`, `-st abc xy`, `-t abcdef 'x\n'`, `[x*2]` and `[x*0]` in SET2 under `-t`; every operand error: `tr abc`, `tr -ds abc`, `tr -d a b`, `tr -dt a b`, `tr -ds a b c`, `tr a b c`, `tr -s a b c`, `tr`, `tr -d`; `sort -M` with mixed case, leading blanks, unknown names first, `-r`, `-k2M`, `-k2,2M -r`, `-u` (`jan`, `JAN`, `january` one line), `sort -c -M` in order and out of order with GNU's `disorder` line; `sort -C -u` on equal and on distinct lines; `--check=silent`; `uniq -w0`, `-f -1`, `-w x`, `-s 1k`, `-w ''`, `-s 99999999999999999999999`. `tr -t a-f '[:upper:]'` prints `ABCDEF` where GNU refuses a misaligned class: at the base too (INFERRED; the class alignment check is absent, not changed). `sort -t'\t'` and the `open failed` wording differ at the base too.

### Lenses

Contract: T1 and T2 are regressions against GNU on forms the change touched; T3 to T5 are neighbours. Scale: T1 is an unbounded loop per line with no step charge. Tests: `skip-and-check-counts-must-be-numbers.sh` holds `-w` with a huge count but not `-f` or `-s`, which would have shown T1; no case holds `-f +1`. Ownership: `uniq_count` and `month_of` sit beside their one user. Adversarial: the probes above. Security: T1 is a resource-exhaustion form a caller can type; the fix in T1 closes it.

## kf-fix

### K1 (Low). A command of redirections alone leaves `$_` as it was; bash empties it. EXECUTED.

`echo x; >/dev/null; echo "[$_]"` prints `[x]` here and `[]` under bash. `exec.rs:1321` empties `$_` only when the command has assignments. Fix text: empty `$_` in `assignment_only` whatever the command holds, and add the line to `underscore-after-an-assignment-only-command.sh`. `a=1 b=2`, `a=1 >/dev/null`, `_=foo`, `a=$_` (`[x][]`), `a=(1 2)`, `a+=1`, `if a=1`, inside a function, and `export a=1` (`[a=1]`) all match bash (EXECUTED).

### K2 (Low, at the base too). `cdable_vars` goes through `CDPATH` and takes `-` where bash does neither. EXECUTED.

With `CDPATH=/tmp/cp`, `/tmp/cp/d` present and `v=d`, `cd v` prints `/tmp/cp/d` and `d` and enters `/tmp/cp/d` here; bash answers `cd: v: No such file or directory` and 1, since its `cdable_vars` fallback changes directory relative to the working directory only. With `v=-`, `cd v` goes to `OLDPWD` and prints it and `-`; bash refuses. A missing value is reported as `cd: nope:` here and `cd: v:` under bash. All three come from the recursive `cd(sh, [value])` at `builtins.rs:1196`, which predates this commit; the commit's own print is right. Fix text: change directory to the value without `CDPATH`, operands or `-` (keeping `-L`/`-P`), and report the name on failure.

### Checked and found as bash

EXECUTED: `a/**`, `a/**/` and `a/**/x` with `a` a file; `m/**` and `m/**/` with `m` missing; `d/**` and `d/**/` with only a dot name in `d`, with and without `dotglob`; `GLOBIGNORE='d/'`; `a/**/**` and `*/**`; `nullglob` and `failglob` on a file prefix; an empty directory; `cdable_vars` with a value relative to the working directory, with `..` in it, absolute, with `cd -P` and `cd -L`, and when the name is also a directory. Under `nullglob`, `echo` whose every word was removed prints nothing here, where bash prints an empty line (`shopt -s nullglob; echo [zz]` too): not this change's, and not tied to globstar.

### Lenses

Contract: the three commits do what their subjects say. Scale: `is_dir` is one more lookup per last `**`. Tests: each commit adds a recorded case that held the failing form; K1's form is not among them. Ownership and Security: nothing crossed.

## What ran

Probes, each script in a fresh world, against `debian:pinned`: grep 55 lines in four batches on `wt/grep-stop`; tr, sort and uniq 55 lines on `wt/text-fixes`; globstar, `$_` and `cd` 35 lines on `wt/kf-fix` (debug build). The probe file was deleted from each worktree after use. Not run: the changes' own laws and corpus cases, `ruff`, `ty`, the Python suite.

## Disposition

The grep-stop findings are answered in that section's own Disposition.

kf-fix, K1: fixed. A command with no name, of redirections, assignments or an empty expansion, sets `$_` empty; bash 5.3.15 prints `[]` for `>/dev/null`, `y=1 >/dev/null`, `$empty` and `$empty >/dev/null`, and the recorded case `parameters/underscore-after-an-assignment-only-command` holds the four forms and was seen failing first.

kf-fix, K2: fixed. The value a `cdable_vars` name holds is taken as a directory name only: it is resolved against the working directory, no `CDPATH` and no `-` apply to it, and a failure names the operand as typed. The recorded case `builtin-cd/cdable-vars-value-is-a-directory-name-only` holds the three forms and was seen failing first.

kf-fix, the `echo` under `nullglob`: not reproduced. `shopt -s nullglob; echo [zz]` prints the empty line bash prints; the recorded case `filename-expansion/nullglob-removes-every-argument-of-echo` passed on its first run and stays as a pin.

text-fixes, T1: fixed. The field-skip loop of `uniq -f` stops once the rest of the line is empty, so its work is bounded by the line's length; `-s` and `-w` already stopped at the end of the line. The recorded case `uniq/skip-and-check-counts-must-be-numbers` now holds `-f` and `-s` with a count past 64 bits. The counted fuel test was not added: on the reference host a loop inside a library program draws on no budget, so a law could not end such a line; on the vfs host the module's fuel and the line's deadline end it. A step budget for library programs on the reference host is left as work of its own.

text-fixes, T2: fixed. A count takes leading blanks and one `+`, as `xstrtoumax` reads it; anything after the digits is still refused. Recorded case `uniq/counts-take-a-plus-and-leading-blanks`, seen failing first.

text-fixes, T3: fixed. Under `-c -t`, SET1 is complemented in byte order and then cut to the length of SET2. Recorded case `tr/complement-truncate-keeps-set1`, seen failing first.

text-fixes, T4: not built. `tr -t` with a `[c*]` repeat in SET2 stays under the listed failure `programs/tr/repeat-construct-in-set2`.

text-fixes, T5: fixed. `sort` refuses `-c` beside `-C` in any spelling, a second operand with a check, and two key kinds at once among `-g`, `-h`, `-M`, `-n` and `-d` or `-V`, each in GNU's words with status 2, on the global options and on each key's own. Recorded case `sort/incompatible-options-are-refused`; it was not run between its recording and the fix, so its red is the review's own run of the unfixed program.
