# The shell closes its known failures and counts depth by construct

A draft, written on 2026-11-21 from the shell's `progress.md` and its structural review. It is not reviewed. Built on 2026-12-09, within the bound the scope spec's decision 5 sets: the failures that share a cause are closed, 77 of the 120 listed that day, and the 43 left stay listed by name, each with its cause in the table below. The parse depth, spans on compound commands, the Oils rate, the 80-bit `printf` floats and `break 0` are not built.

Ruled on 2026-11-22: this lands before `0.1.0b1`, when the public surface is frozen, not in the `0.1.0` gate after it.

## The outcome wanted

`tests/shell/known_failures.txt` is empty, 40 nested `$( )` parse as bash parses them, every node of the tree carries its span, and the Oils spec-suite rate is measured and published with its commit.

## Builds on

`agents/2026-11-21-the-shell-speaks-bash/spec.md`, whose steps 6 and 7 are done when no case is left in the known-failures list, and the differential fuzzer `scripts/shell_fuzz.py`.

## The problem

- 145 cases fail: most in `printf` (bash formats floats as `long double`), the parameter operators, `declare`, `mapfile` and redirections; four are finds under `tests/shell/cases/found/` (a backslash before a letter in a quoted default word, a variable inside an extglob group, a here-document ended by the end of input, a delimiter spelled as an expansion).
- The parse depth of 200 counts each grammar rule a construct passes through, about six for one `$( )`, so 33 nested substitutions parse and 35 do not; bash runs 40.
- Compound commands carry no span.
- `break 0` and `continue 0` differ from bash in four forms: `select` neither counts as a loop for them nor takes their status; a count of 0 leaves every enclosing loop in bash and one here; `until true; break 0; do :; done` exits 1 in bash and 0 here; and outside a loop bash prints "only meaningful in a `for', `while', or `until' loop" and returns 0, where the shell prints "loop count out of range" and returns 1. The review of the shell, finding L15, holds the lines and the fix.
- A here-document inside a command substitution inside a here-document is refused and listed in `tests/shell/deltas.txt` as deliberate, but it is a gap of the parser, and bash runs it.
- The prior-art memo ran 468 Oils cases (363 agree, 39 differ, 66 skipped); the rate over the whole suite is not measured.

## Decisions

1. The parse depth counts one level for each construct a line nests (a compound command, a substitution, a subshell, a group, a function body, a `[[ ]]` or arithmetic nesting), and the stacks are sized again by measurement so the declared budgets still fire before the runtime's.
2. `printf`'s floats use an 80-bit extended format of the crate's own, so `%.20f` and `1e309` print as bash prints them.
3. Every node of the tree carries its span.
4. The Oils suite is run from a pinned commit of the sibling clone when the score is measured, outside the gate.

## Tests

The corpus ratchet itself; a law that 200 nested substitutions parse and 201 spend the depth.

## Scope

The crate.

## The failures by cause, 2026-12-09

On 2026-12-09 the tree held 3,381 cases, 3,261 passing and 120 listed. Each listed case was run and grouped by the change that closes it. The cost is S for under half an hour, M for under two hours, L for more.

| Cause | Cases | Cost | State |
|---|---|---|---|
| `FUNCNAME` and `BASH_LINENO` were not the call stack as arrays | 7: `functions/funcname-*` (4), `parameters/funcname-*` (2), `parameters/bash-lineno-gives-the-call-line` | S | closed |
| Quoting back followed bash 5.2: `declare -p` kept a newline or tab inside double quotes, `printf %q` left a comma bare | 4: `builtin-declare/declare-p-quotes-newline`, `quoting/declare-p-quotes-the-value`, `arrays/declare-p-of-special-characters`, `builtin-mapfile/d-without-t-keeps-delimiter` | S | closed |
| `mapfile` accepted a bad count, a bad name, a readonly or associative target, and called its callback one line late | 6: `builtin-mapfile/*` (5), `arrays/mapfile-with-a-callback` | S | closed |
| `getopts` named its diagnostics by line, not by `$0`, and ignored `OPTERR=0` | 3: `builtin-getopts/*` | S | closed |
| `read`: the last name's rest, the prompt off a terminal, `-n` counting bytes and escapes | 5: `builtin-read/*` | S | closed |
| `declare`'s function and print forms: `-F` with names, `readonly -f`, `export -n`, `-p` with names, the bad-identifier message | 7: `builtin-declare/declare-F-names-only`, `functions/declare-capital-f-prints-only-the-name`, `builtin-declare/readonly-function-*` (2), `builtin-declare/readonly-p-of-one-name`, `builtin-declare/export-n-removes-export-flag`, `builtin-declare/declare-invalid-identifier` | S | closed |
| A tilde prefix ran past a quoted part, and an assignment's value expanded a tilde after a second `=` | 3: `quoting/tilde-is-not-expanded-in-quotes`, `tilde-expansion/tilde-after-second-equals-in-assignment`, `tilde-expansion/tilde-with-backslash-escaped-slash` | S | closed |
| `$(<file)` set no status | 2: `command-substitution/dollar-less-than-on-missing-file`, `redirections/dollar-paren-less-on-a-missing-file` | S | closed |
| A negative subscript past an array's start said nothing | 3: `arithmetic/out-of-range-negative-subscript`, `arrays/negative-index-out-of-range-read`, `parameter-expansion/negative-array-index-out-of-range` | S | closed |
| Brace expansion: a one-item sequence was left as written, and a bare `{` nested inside `${...}` | 3: `brace-expansion/single-element-sequence`, `brace-expansion/step-larger-than-range`, `brace-expansion/parameter-expansion-braces-are-not-brace-expansion` | S | closed |
| A here-document ended by the input gave no warning | 3: `here-documents/heredoc-missing-its-delimiter-*` (2), `found/here-document-delimited-by-end-of-input` | M | closed |
| An array's attributes did not reach its elements, and `declare -l` changed a value at once | 4: `builtin-declare/integer-attribute-on-array-elements`, `builtin-declare/uppercase-on-array-elements`, `builtin-declare/lowercase-on-existing-value-applies-on-next-assignment`, `arrays/associative-integer-attribute` | M | closed |
| A nameref could not name an element, drive a `for` loop, or be refused for naming itself | 4: `builtin-declare/nameref-*` (3), `arrays/nameref-to-an-element` | M | closed |
| `declare -g` bound a local of the same name | 1: `builtin-declare/declare-g-skips-a-local-shadow` | M | closed |
| `${ list; }` and `${| list; }` were not parsed | 6: `command-substitution/funsub-*` (4), `command-substitution/valsub-*` (2) | M | closed |
| `cd`, `command -v` and `type -f` options and statuses | 4: `builtin-cd/*` (2), `builtin-type/*` (2) | S | closed |
| An empty `case` arm kept the previous status | 1: `case/empty-body-is-status-zero` | S | closed |
| `$'...'` kept the text after a NUL | 1: `quoting/ansi-c-nul-truncates-the-string` | S | closed |
| An empty associative key was accepted | 1: `arrays/associative-empty-key` | S | closed |
| globstar listed `/` for `**/` and left `dir/` out of `dir/**` | 2: `filename-expansion/globstar-*` | S | closed |
| A glob through `.` or `..` asked the host for a path it does not name | 1: `filename-expansion/glob-after-a-dot-slash-prefix` | S | closed |
| IFS whitespace left out vertical tab, and an empty IFS kept an empty unquoted field | 2: `word-splitting/*` | S | closed |
| A simple command applied its temporary assignments before its redirections, set no `$_`, and in posix mode dropped a special builtin's assignments | 3: `here-documents/here-string-of-an-array-joins-with-spaces`, `parameters/underscore-is-the-last-argument`, `parameters/temporary-assignment-persists-in-posix-mode` | M | closed |
| `local -` did not restore the set options when the function returned | 1: `functions/local-dash-restores-shell-options` | S | closed |
| Program option readers and missing program forms | 7: `programs/*` | M | left: the programs are ported by other work |
| An output process substitution `>(...)` and `$(< <(...))` | 4: `process-substitution/*` | L | left: the writer side of a process substitution and its `wait` are descriptor work |
| Descriptor forms: `<>` without truncation, the order two redirections to one file clobber in, `{fd}` closing and `varredir_close`, a brace word that is not a name, the ambiguous-redirect message naming the word | 7: `redirections/*` but the posix-mode one | M to L | left: descriptor work beyond a local fix |
| A fatal error in a subshell or a posix-mode special builtin: a readonly assignment, `${r:=x}` on a readonly, `${a[@]:=x}`, an arithmetic error in a subscript, a failed redirection on `:` | 5: `parameters/readonly-assignment-in-subshell-status`, `parameter-expansion/assign-default-to-*` (2), `arrays/octal-looking-subscripts`, `redirections/failed-redirect-on-a-special-builtin-in-posix-mode-exits` | M | left: the fatal-state paths are other work's |
| `printf` floats as bash's `long double` | 2: `builtin-printf/float-*` | L | left: needs an 80-bit extended format of the crate's own, decision 2 |
| `printf %(...)T` under a POSIX `TZ` string | 1: `builtin-printf/time-format-posix-tz-offset` | M | left |
| `~+`, `~-` and `~N`: the cases `cd` into `/usr`, which the reference host's world does not hold; `~N` is not built | 3: `tilde-expansion/tilde-*` | M | left: the cases need a world with `/usr`, or cases written on `/tmp` |
| `extglob` read at parse time: a pattern is a syntax error when it is off, `[[ ]]` always takes one, an arm expands a variable | 4: `case/extglob-pattern-is-an-error-when-off`, `filename-expansion/extglob-not-enabled-is-a-syntax-error`, `conditionals/extended-patterns-work-inside-double-brackets`, `found/extglob-arm-expands-a-variable` | M to L | left: the parser parses the whole line before `shopt -s extglob` runs |
| Brace expansion before parameters are parsed: `$x{1,2}`, a `declare` argument, the backslash in `{X..b}` | 3: `brace-expansion/*` | M | left: brace expansion runs on parsed parts, not on text |
| `set -x` traces of `for`, `[[ ]]`, `(( ))` and a quoted `=` | 2: `options/xtrace-*` | M | left |
| Single forms: `$[ ]`, `compgen -G`, a backslash in an unquoted variable pattern, a backslash in a quoted default word, a here-document delimiter spelled as an expansion | 5 | S to M each | left: one cause each |
| An indexed assignment whose negative subscript counts past the start reports the error and runs the rest of the line: `a=(1 2 3); a[-5]=1; echo next` prints `next`, where bash says `a[-5]: bad array subscript` and skips the rest of the line, as the empty associative key now does | 0, no case; found by the code review, present before this work | S | left |
| A temporary assignment to a readonly name before a regular builtin skips the command: `readonly R=1; R=2 echo hi` prints nothing, where bash says `R: readonly variable` and prints `hi` | 0, no case; found by the code review, present before this work | S | left |
| A tilde after `=` is expanded inside a compound array element and in an argument under `set -o posix`: `a=(x=~/p); echo "${a[0]}"` prints the home path, where bash prints `x=~/p`, and `set -o posix; echo x=~/p` likewise, where bash prints `x=~/p` | 0, no case; found by the code review, present before this work | S | left |
| `mapfile -C` with a callback that is not a function name runs nothing and says nothing: `printf 'a\nb\n' \| mapfile -t -C 'echo cb' -c 1 arr` prints nothing, where bash runs the callback as a command, `cb 0 a` and `cb 1 b` | 0, no case; found by the code review, present before this work | S | left |

Each closed cause added a recorded case for a neighbouring form no case held, so the forms the fix reaches are pinned too.

## Decisions taken while building

1. Decided 2026-12-09: the parse depth keeps its count and its default of 200, as the scope spec's decision 5 rules; decision 1 is not built.
2. Decided 2026-12-09: the `printf` floats of decision 2 are left; one agent-week does not cover an 80-bit format, and the two cases stay listed.
3. Decided 2026-12-09: a here-document the input ends warns when its redirection is first applied, once a line. Bash warns while it parses the command; the shell parses the whole line first, and a body that runs to the end of the input belongs to the last command, so the two orders agree in every recorded form. Amended 2026-12-09 after the code review: they differ in three forms, kept as known differences because moving the warning to parse time changes what the parser returns to the line driver, including on a syntax error, which is more than a local fix. First, `false && cat <<E` with no delimiter: bash writes `bash: line 2: warning: here-document at line 1 delimited by end-of-file (wanted `E')` and the shell writes nothing, since the redirection is never applied. Second, `f(){ cat <<E` / `x` / `}` at the end of the input: bash writes `bash: line 3: warning: here-document at line 1 delimited by end-of-file (wanted `E')` and then `bash: line 4: syntax error: unexpected end of file from `{' command on line 1`, and the shell writes only the syntax error. Third, `cat <<A <<B` with only `A` delimited: bash names `here-document at line 3`, the line where the body of `B` starts, and the shell names line 1.
4. Decided 2026-12-09: `declare -g` hides every local scope while it binds, after its value is expanded. A compound value's elements are expanded while the locals are hidden, a difference from bash no case records.
5. Decided 2026-12-09: `read -p` prints no prompt. Bash prints it only when the input is a terminal, and no input of the shell is one.
6. Decided 2026-12-09: the rows of the builtins-and-variables spec that are known failures, the readonly `mapfile` and the negative subscripts, are closed here; its `select` row is not a listed failure and stays there.

## One line

Every recorded case passes, and the depth budget counts what a line nests.
