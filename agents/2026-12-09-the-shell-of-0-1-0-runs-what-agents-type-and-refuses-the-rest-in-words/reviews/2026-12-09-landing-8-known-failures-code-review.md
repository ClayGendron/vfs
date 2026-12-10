# Code review of landing 8: the shell closes its known failures

A code review by a fresh sub-agent of the lead's session, not the author, of [the known-failures spec](../../2026-11-21-the-shell-closes-its-known-failures/spec.md) and [the page-counts spec](../../2026-12-06-the-shell-pages-corpus-counts-match-the-corpus/spec.md), over `0f5a92e2..01a552be` on `wt/known-failures`, 30 commits, the tree clean at the tip apart from a throwaway probe file that was deleted before this file was committed. Re-run: `cargo test --release -p vfs-shell --test corpus` (2 passed, exit 0, 11.9 s), `python3 -m pytest tests/shell/test_page_counts.py --noconftest` (3 passed), `ruff check` and `ruff format --check` on the two Python files (clean), `cargo fmt -p vfs-shell --check` (clean), and about 170 probe lines written for this review, each run through the crate's `MemoryHost` (the corpus runner's host, environment and cwd) and through bash 5.3.15 in `debian:pinned` with `bash -c`, compared on stdout and status; every divergence was then run on a build of the base `0f5a92e2` to tell a regression from a gap the change found. Not run, as the brief rules: `scripts/ci.sh`, `scripts/docs.sh check`, the Python suite. Method: one reviewer, lenses in order, each finding put through refutation. Box: 45 minutes, set by the lead; the review finished inside it. EXECUTED means run during this review; READ means the cited file was read; INFERRED means reasoning only.

## Scope

- `11a4a37f` FUNCNAME and BASH_LINENO are the call stack as arrays, innermost first
- `6058c00d` Values are quoted back as bash 5.3 quotes them: declare -p uses $'...' for any control character, printf %q escapes a comma
- `bb10a4b8` mapfile refuses a bad count, a bad name, a readonly or associative array, and calls its callback before the quantum's last line
- `ee6b1553` getopts names its diagnostics by $0, as bash does, and OPTERR=0 silences them
- `b8346228` read keeps a trailing delimiter in the last name's rest unless it ends the only field left
- `d72ffbbc` read -p shows no prompt, since its input is never a terminal
- `7862541c` read -n counts whole characters, after backslash escapes, from a buffer or a pipe
- `58d648c3` declare's function and print forms follow bash
- `2e539a08` A tilde prefix ends only at an unquoted slash, and an assignment's tildes are found at its start and after each colon
- `e2762ab0` $(<file) sets the status: 0 when the file is read, 1 when it cannot be
- `c2e86c83` A negative subscript that counts back past an array's start says "bad array subscript" and expands to nothing
- `27822398` A brace sequence of one item expands to it
- `ef01ac1b` ${...} closes at its first unquoted }, since a bare { does not nest in it
- `92e6a003` A here-document the input ends before its delimiter warns once, naming both lines
- `3a323a22` An array's attributes apply to each element
- `2ec99257` A nameref may name one array element, a nameref for-loop variable is pointed at each word, and a nameref to itself is refused
- `24b3f1ad` declare -g binds the global variable even under a local of the same name
- `d043d040` The shell page's corpus counts are read from the corpus and held by a test
- `c9b85b36` ${ list; } and ${| list; } run their list in this shell
- `dcf0a403` cd refuses an unknown option and honours cdable_vars; command -v; type -f skips functions
- `4035d725` A case arm with an empty body has status 0
- `97858026` $'...' ends at a NUL
- `e8a1c3b6` An assignment to an empty associative key says "bad array subscript" and skips the rest of its line
- `0e3de334` globstar: a last ** under a directory names it as dir/, and **/ leaves out the directory it starts in
- `22fe468b` A glob through . or .. reads the directory those name
- `c6045b4b` Word splitting: vertical tab, form feed and carriage return are IFS whitespace; an empty unquoted expansion makes no field when IFS is empty
- `8ea619ee` Format the shell crate's changes with rustfmt
- `bdd1d1bf` The known-failures spec groups the 120 failures by cause
- `1d21218e` A simple command expands its redirections before its temporary assignments, sets $_, and in posix mode a special builtin keeps its assignments
- `01a552be` local - saves the set options, and the function's return restores them
- The diff: 51 files, 1,380 insertions, 350 deletions; `crates/vfs-shell/src/machine/{builtins,exec,expand,quote,shell}.rs`, `crates/vfs-shell/src/syntax/{ast,parser}.rs`, 19 new recorded cases (38 files, additions only), `tests/shell/known_failures.txt` (77 names removed), `scripts/shell_page_counts.py`, `tests/shell/test_page_counts.py`, `documentation/reference/shell.md`, the two specs.

## Acceptance criteria against evidence

- "77 of the 120 listed that day" closed, "the 43 left stay listed by name": met, EXECUTED. `git diff 0f5a92e2..HEAD -- tests/shell/known_failures.txt` removes 77 names and adds none; 43 names remain; `corpus::the_corpus_matches_the_known_failures_list` passes, so the list is exact.
- No recorded case edited: met, EXECUTED. `git diff --diff-filter=MDR --name-only 0f5a92e2..HEAD -- tests/shell/cases` is empty; the 19 `.json` records are additions (133 lines, all `+`).
- Each closed cause follows bash 5.3: met for the recorded forms, EXECUTED by the corpus; not met for one form outside the corpus, H1.
- "The corpus ratchet itself" (the spec's Tests section): met, EXECUTED, `crates/vfs-shell/tests/corpus.rs`.
- "a law that 200 nested substitutions parse and 201 spend the depth": not built, by the spec's own decision 1 taken while building; recorded, not a finding.
- The page-counts spec, decision 1, "the page's two counts are read from the corpus, by a test that fails when they drift": met, EXECUTED, `tests/shell/test_page_counts.py::test_the_page_states_the_corpus_counts`; the page now says 3,400 scripts, 3,357 passing, 43 listed, which the script recomputes from the tree.
- The page-counts spec, decision 2 (program tier stays as it is): no code; nothing to check.

## Findings, most severe first

H1 (adversarial, critical; test_review, survived gap). A last `**` after a missing name or a file names it as a directory. `crates/vfs-shell/src/machine/expand.rs:1943-1946`, added in `0e3de334`: the new branch pushes `{shown}/` for every candidate before the directory is listed, and a literal component that is not last is pushed without an existence check, so the candidate need not exist or be a directory. EXECUTED: `shopt -s globstar; touch file; echo nomatch/** file/**` prints `nomatch/ file/` where bash 5.3 prints `nomatch/** file/**`; with `shopt -s nullglob` the shell prints `nomatch/` where bash prints an empty line, so a word that should vanish becomes a path; `echo e/**` on an empty directory `e` still prints `e/` as bash does. The base `0f5a92e2` printed `nomatch/**` and `file/**`, so this is a regression a caller meets on everyday lines such as `ls build/**` or `rm -rf dist/**` before the directory exists. The recorded case `filename-expansion/globstar-directory-forms` holds only existing directories, so nothing in the corpus goes red. Closed by guarding the push with `is_dir(sh, &abs).await?` and recording a case with `nomatch/**`, `file/**` and the `nullglob` form.

L1 (contract, minor). `$_` is not cleared by an assignment-only command. `crates/vfs-shell/src/machine/exec.rs:1078` and `:1093` set `$_` only on the path that dispatches a command. EXECUTED: `echo a b; x=5; echo "[$_]"` prints `[b]`; bash prints `[]`. The startup value differs too (bash `bash`, the shell empty), which the base shared. Fix text: in the assignment-only path of the simple command, set `_` to the empty string, as bash does.

L2 (contract, minor). `cd` through `cdable_vars` prints the absolute path where bash prints the variable's value. `crates/vfs-shell/src/machine/builtins.rs:1191`. EXECUTED: `mkdir sub; shopt -s cdable_vars; d=sub; cd d` prints `/work/sub`; bash prints `sub`. The base printed nothing (it did not honour the option). Fix text: print the value the variable held, not the resolved path, or record the form and list it.

L3 (contract, minor). The here-document warning is not bash's in three forms, and decision 3 of the known-failures spec says the two orders agree. `crates/vfs-shell/src/machine/exec.rs:2494` warns when the redirection is applied; bash warns at parse. EXECUTED: `false && cat <<E` with no delimiter warns in bash and is silent here (stderr empty against non-empty, which the corpus's loose stderr judge would catch); a line ending in a syntax error after the unclosed body (`f(){ cat <<E` / `x` / `}`) warns in bash before its syntax error and not here; `cat <<A <<B` with only `A` delimited names "here-document at line 1" where bash names line 3. Fix text: either emit the parser's recorded warnings once at parse, in order, or amend decision 3 to name these three forms as differences.

Not findings, recorded because a probe met them and the base build shows the same answer (pre-existing, outside this change): an assignment to an indexed array with a negative subscript past its start (`a=(1 2 3); a[-5]=1; echo next`) reports the error but runs the rest of the line, where bash skips it as the associative empty-key rule closed in `e8a1c3b6` now does; a temporary assignment to a readonly name before a regular builtin (`readonly R=1; R=2 echo hi`) skips the command, where bash runs it; tildes after `=` are expanded in a compound array element (`a=(x=~/p)`) and in an argument under `set -o posix`, where bash leaves them; `mapfile -C 'echo cb'` with a callback that is not a function name runs nothing and says nothing.

### Contract

Checked against bash 5.3 and found to agree, EXECUTED, beyond the recorded cases: the simple command's order with a redirection that names a temporary assignment (`x=out1; x=out2 echo hi > "$x"` writes to `out1`, as bash does), `FOO=b echo $FOO`, `v=1 v=2 env`, `a=$(false); echo $?`, `IFS=, read a b <<< "1,2"` leaving `IFS` unchanged, a failing redirection with an assignment, a readonly temporary assignment inside a function with a local and the function's scope after it, posix special builtins keeping assignments and regular ones not; `${x:-{a,b}}`, `${x:-"}"}`, `${x:-\}}`, `${x/\}/y}`, `${#x}`, `${a:-${b:-}}`, `$( )` and backquotes holding `}` inside `${ }`, `${x:-a{b}c}`, `${x:={1..2}}`; empty `IFS` with `for w in $x`, `"$*"`, `$@`, `${arr[@]}`, `$(true)`, `~`, and vertical tab, form feed and carriage return as IFS whitespace; `read -r` with fewer and more fields, trailing delimiters with one and several names, `IFS= read -r`, `read -n0/-n2/-N3`, multibyte `-n`, `read -d ''`, `read -a`, `while IFS= read -r l`, backslash continuation; tilde in `~/x`, `a=~/x`, `PATH=~/a:~/b`, `export`, `local`, `readonly`, `declare`, `~"/a"`, `~$x`, `~nouser`, `~+`; globs through `.` and `..`, dotglob, globstar on existing trees; `declare -p` and `printf %q` of spaces, quotes, newlines, tabs, control bytes, empty values, arrays and associative arrays; `local -` with `set -e/-u/-f` and `shopt`; `FUNCNAME` and `BASH_LINENO` one and two calls deep and at top level; `${ list; }` and `${| list; }` with `exit`, `return`, `break`, `cd`, `set --`, `shift`, `local REPLY`, nested funsubs, `case` and `if` inside, a newline before `}`, and `${ var }`; brace sequences of one item; namerefs to elements, nameref loop variables, self-reference, `local -n` in functions; `declare -g` under a local with scalars, arrays and `-A`; `-l/-u/-c/-i` on arrays and `+=`; `mapfile` counts and function callbacks; `getopts` with `OPTERR=0`; `cd -z`; `command -v`; `type -f`; `$(<file)`; empty `case` arms; `$'a\0b'`; negative subscripts in expansion. Divergences found: H1, L1, L2, L3.

### Scale

The parser's new `${ list; }` passes the parse depth budget: 3,000 nested `${ echo ` refuse with "depth budget of 200 exceeded" and status 2 (bash segfaults, status 139), EXECUTED; 100,000 bare `{` inside `${x:-...}` parse and run, EXECUTED. The `function_subs` counter is incremented and decremented around one list and saturates, READ. Funsub output is read through the hub's byte charge as command substitution is, READ (`exec.rs:1978-2010`). The globstar walk keeps its `GLOB_VISITS` budget, READ. `$_` adds one clone and one binding per simple command, bounded. Nothing in the diff grows with a batch. Clean.

### Tests

The corpus holds each closed cause by a recorded bash run, and the ratchet goes red if a listed case starts passing or an unlisted one fails, EXECUTED. The gap is H1: the globstar case records only directories that exist, so the regression a missing prefix shows passes the corpus. `tests/shell/test_page_counts.py` would go red on a drifted page (its first test compares the page with the recomputed counts) and on a page that drops the sentence (its third), READ and EXECUTED. Nothing else found.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

`scripts/shell_page_counts.py` owns the counting and the test borrows it, so the count is written once, READ. The here-document warning is built by the parser and emitted by the executor, which is where L3's difference in timing comes from; the ownership is defensible under decision 3, and the cost is L3. No duplication found in the Rust diff worth a move.

### Adversarial

About 170 probe lines across the commits' rules, each compared with bash and, on divergence, with the base build, EXECUTED; findings H1, L1, L2, L3, and the four pre-existing notes above. Unreached: `printf %q` of invalid UTF-8, `read -u` from other descriptors, `local -` under `set -o posix`, `declare -g` with a compound value whose elements read a local (decision 4 names that difference).

## Security

Trust boundary touched: the line an agent types, parsed and run by the shell against the mounted namespace; the controls are the parse depth budget, the glob visit budget and the output byte charge. `${ list; }` enters the depth budget and is refused at depth 200, EXECUTED; its captured output is charged, READ; the globstar change does not bypass the visit budget, READ; H1 makes a glob produce a path that does not exist, which is a wrong answer, not a crossing of a boundary, since every path is still resolved by the host. `scripts/shell_page_counts.py` reads three repository files and writes one only with `--fix`; no network, no subprocess, READ. Nothing confirmed.

## Standards checks

- `AGENTS.md` imports: `scripts/shell_page_counts.py` and `tests/shell/test_page_counts.py` import at the top only, READ; `ruff check` and `ruff format --check` clean, EXECUTED.
- Comments: no added comment block over two lines and no spec or story number in the Rust or Python diff, READ.
- No pure-Python runtime fallback and no numpy; the page-count script is a pure function over the tree with no timeout need and no network, READ.
- Tests first: each closed cause comes with its recorded bash case; the corpus cases were recorded by bash, not written to the code, READ.
- Gates not run here by the brief's ruling: `scripts/ci.sh`, `scripts/docs.sh check` (the change touches `documentation/reference/shell.md`, so the docs gate falls to the pull request's CI).

## Disposition

H1: fixed. A last `**` names its prefix as `dir/` only when the prefix is a directory. The recorded case `filename-expansion/globstar-under-a-missing-or-file-prefix` holds `nomatch/**` and `file/**`, the same under `nullglob` and `failglob`, `**/` and `**/x` under a missing prefix and a file, `**` and `**/` alone in an empty directory, and a deep tree under `dotglob`. It was seen failing before the fix: `[nomatch/]` and `[file/]` against bash's words unchanged, the `nullglob` words kept as paths, and `failglob` printing `nomatch/` with status 0 against bash's `no match` and status 1. The other forms already agreed.
L1: fixed. A command of assignments alone sets `$_` empty. The recorded case `parameters/underscore-after-an-assignment-only-command` holds a plain assignment, two assignments and a command substitution's value; it was seen failing with `[b]` against bash's `[]`. The startup value of `$_` is not changed.
L2: fixed. `cd` through `cdable_vars` prints the value the variable held. The recorded case `builtin-cd/cdable-vars-prints-the-value` holds a relative and an absolute value; it was seen failing with `/tmp/cv/sub` against bash's `sub`.
L3: not changed in code. Moving the warning to parse time changes what the parser hands the line driver, including on a syntax error, which is more than a local fix. Decision 3 of the known-failures spec is amended to name the three forms as known differences, with bash's output for each.
The four pre-existing differences: no code. Each is a row of the known-failures spec's table of what is left, with its line and bash's answer, checked against bash 5.3.15 in `debian:pinned`.

## Verdict

Does not land yet: H1, a regression in globstar that names a missing or non-directory prefix as `dir/` (and leaves a word under `nullglob`), is closed by a one-line existence guard and a recorded case; L1 to L3 are write-ins.
