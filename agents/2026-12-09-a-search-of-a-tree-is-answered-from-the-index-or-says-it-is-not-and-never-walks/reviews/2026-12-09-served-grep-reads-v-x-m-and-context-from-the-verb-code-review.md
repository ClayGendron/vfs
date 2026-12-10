# Code review of served grep -r reading -v, -x, -m and context from the grep verb

A fresh review by one reviewer that did not write the change, of `730c805b..e78a4bf5` (three commits), with the tree clean at `e78a4bf5` apart from the untracked built extension. Method: one reviewer, the five lenses in order, each finding put through a refutation attempt, then the security lens in guidance mode. The oracle for parity is the shell's own library `grep` on the same tree (the module's rule: a served form prints what the library prints and only the cost differs), checked against GNU grep 3.x in `debian:pinned` where the library's own answer was in doubt. Time box 30 minutes, 13:19 to 13:49 EST; the review finished inside it. EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning.

Re-run: `tests/shell/test_programs.py` in full with coverage of `vfs.shell.served`, 457 passed, `src/vfs/shell/served.py` 361 statements at 100%; `tests/lint` 58 passed; `ruff check`, `ruff format --check` and `ty check` clean on the touched Python files. Not run: `scripts/ci.sh`, `scripts/docs.sh check`, the Postgres leg, `cargo test`.

## Scope

`29328af3` Served grep -r reads -v, -x, -m and context from the grep verb, tests first.

`e38cd2d3` The served grep's docs name -v, -x, -m and context as served and -w, -o and -m 0 as handed back.

`e78a4bf5` The host's router type names the grep verb's invert, context and count arguments.

Touched: `src/vfs/shell/served.py` (+106), `src/vfs/shell/invocation.py` (+4, the `Router` protocol), `tests/shell/test_programs.py` (+164), `documentation/reference/shell.md`, `crates/vfs-shell/src/manuals/search.rs` (manual text) and `crates/vfs-shell/src/programs/grep.rs` (one message constant, `FILES_FROM_UNSERVED`, naming the newly served forms; no behaviour of the library `grep` changed).

## Acceptance criteria against evidence

Serve `-v`, `-m N`, `-A`, `-B`, `-C`, `-NUM` and `-x` from the verb at one `grep` call: met, EXECUTED; `test_a_served_grep_with_context_count_invert_or_line_prints_what_the_library_prints` (53 lines), and about 120 further probe lines each at one `stat` and one `grep`, no `read` or `ls`.

Each served form prints byte for byte what the library prints: met, EXECUTED; every probe line printed the same stdout, stderr and status served and handed back (list under Adversarial).

Serve `-w` only if safe: not served, handed back with its reason in the module docstring and `shell.md`; `test_a_context_count_or_word_form_the_verb_cannot_serve_is_the_librarys` pins `-w`, `-xw`, `-m0`, malformed and oversized counts and `-o` at zero verb calls, EXECUTED.

Every combination that cannot match is handed back: met for every combination probed, EXECUTED.

Tests first, by counting verb calls, never a clock: met; with `served.py` set back to `730c805b` the new parametrized test goes red 53 of 53, EXECUTED; the tests count calls through `_spy` and assert no time.

`src/vfs` coverage 100%: met for `served.py`, EXECUTED; the whole-package figure was not run (the gate is CI's).

The `grep` verb, the library `grep` and `find` unchanged: met, READ; the only Rust edits are the manual text and one message string.

## Findings, most severe first

No High. No Medium.

L1 (contract, minor) A count above 2147483647 is not served although the manual says any count in digits is, `src/vfs/shell/served.py` `_count`. `_count` answers -1 for a count above `INT_CEILING`, so the form is handed back; beside `--include` that ends in a refusal where GNU answers: `grep -r --include='*.txt' -C 99999999999999999999 m t; echo $?` prints `grep: option '--include=*.txt' is not supported` and `2`, while GNU prints `t/a.txt:m` and `0` (EXECUTED). Not a regression: every context option beside `--include` was refused before this change. Fix text: clamp a count in digits to `INT_CEILING` in `_count` (a context or `-m` of 2147483647 prints the same as any larger one for every file the verb can hold), or say "a count in digits up to 2147483647" in the manual paragraph of `search.rs` and in `shell.md`.

L2 (test, minor) One rule survives mutation with no behaviour change: passing `form.after` to the verb in count and files modes (dropping `if lines else 0`) leaves all 107 targeted tests green, EXECUTED. The verb ignores context outside `lines` mode, so the guard is defensive and the mutant is equivalent; no fix needed beyond, optionally, dropping the guard or pinning it with a spy on the verb's arguments.

Note, outside this change: the library reads `-NUM` digits across separate words as one count, so `grep -1 -2 m f` is a context of 12 on the library and 2 on GNU (on a file with matches 21 lines apart, 22 lines against GNU's 7; the bare library line without `-r` prints 22 at the base commit, EXECUTED). The served layer copies the library's reading on purpose, as the parity rule requires, and `grep -r -1 -2 m ctx` in `SERVED_LINES` pins served against library on a tree where 2 and 12 print the same. A fix belongs to the library (`crates/vfs-shell/src/programs/grep.rs`, the `-NUM` reader) and to `_grep_form` together, resetting the digits at each new word; it is not a defect of this diff.

## Lenses

### Contract

Read the module docstring, `shell.md`, the manual paragraph and the `FILES_FROM_UNSERVED` message against the code. Each names `-v`, `-x`, `-m`, `-A`, `-B`, `-C` and `-NUM` as served and `-w`, `-o`, `-m 0` as handed back, which is what `_grep_form` and `_grep_pattern` do. `_grep_counts` reads counts in typed order, `-C` and `-NUM` setting both sides and a later count overriding, as the library does (`-A1 -C2`, `-C2 -A1`, `-5 -A1`, `-C1 -5`, `-r5A1` all matched, EXECUTED). `-x` wraps each pattern in `^(?:…)$` before the alternation join and sends a fixed pattern as a regex; the dropped `literal` is read nowhere in the shell (READ). Close-out: clean apart from L1; the encoded-index tier was not reached (below).

### Scale

The served call is still one `stat` and one `grep` (plus one `glob` for `-c` and `-L`), whatever the options. Context lines are merged by the verb into groups, so a huge `-C` returns each line of a file once (`-C2147483647` matched the library, EXECUTED) and the answer held is bounded by the bodies that matched, as `grep -r ''` already was. `-v` is a scan inside the verb by construction (`storage/backends/database/grep.py` docstring, READ); its cut-short answer is handed back to the walk as every cut answer was before, which the second pass already ruled will change. Nothing in this diff makes that pass's file-count gate or no-walk rule wrong: the hand-back test is the same `not result.success or result.errors` line. Close-out: no statement grows with input; the Postgres leg was not run.

### Tests

The 53 parametrized lines go red at the base, EXECUTED. Mutants killed: the separator rule (`> last + 1` to `> last + 2`, 3 red), the side of `-A` and `-B` in `_grep_counts` (18 red), removing `-x` from the fixed-string shortcut (1 red), allowing `-m 0` (2 red). One equivalent mutant survives (L2). The tree `_lines_world` covers matches on the first and last line, touching and separate groups, an empty file and a body with no final newline. Close-out: the tests compare against the library, not GNU, which is the declared contract.

### Ownership

Layer map: `vfs.shell.served` on its existing rung, adds `vfs.params` (for `INT_CEILING`), which `tests/lint` accepts (58 passed); `vfs.shell.invocation` unchanged in imports; ladder unchanged.

Size: `src/vfs/shell/served.py` 524 to 614, `src/vfs/shell/invocation.py` 443 to 447; allowlist unchanged.

Option reading lives with the other served option tables; the GNU grammar of context output (`-`, `:`, `--`) lives in `_grep_print`, beside the plain line printer it extends. `_grep_counts` sits beside `_grep_form` with the other grep-private functions, as the file already places `_grep_pattern`; `_count` sits under Internal helpers. The `-1` sentinel of `_count` is a small primitive; acceptable for a private helper whose only reader tests `< 0`. Close-out: clean.

### Adversarial

Probes ran each line served and handed back on fresh in-memory worlds (scripts under the session scratchpad, outside the worktree), all EXECUTED and all identical: context at file starts and ends, overlapping and touching groups, CRLF bodies, a lone `\r`, ` `, `\x0b`, `\x0c`, `\x85` inside lines, a body with no final newline, empty files, a file of one empty line, 20,000-character lines, two roots where one is a file, a root given twice, a directory root and a file beneath it, `-h` and `-H` with one file, `-n` with context, `-c` with `-v` and `-m`, `-l` and `-L` with `-v` and `-x`, `-q` with context and with `-v`, `-i` with `-x`, several `-e` with `-x` and `-xF` including an empty pattern, `-x ''`, `-xv ''`, `-v ''`, a pattern holding a newline with `-x` and with context, `-m` larger than the matches, `-m` with trailing context holding later matches (also matched GNU), `-m1 -m2`, huge context, `-NUM` spellings (`-5`, `-05`, `-1v2`, `-1 -n2`, `-rn3`), options after operands, `--`, `-e -m`, `--color=always`, a missing root with and without `-s`, `--files-from` with `-v` and context, and a backreference with `-x` (handed back). Not reached: a tree whose bodies the index tier has encoded, where `^(?:…)$` reaches the gram planner instead of the overlay scan; the probes and tests run on fresh writes. User-typed `^…$` patterns were served through the same planner before this change, so the risk is not new.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries: the caller's words to the verb's pattern compiler (Injection), the caller's rights over context lines (Access control), the size of the held answer (Resource and file handling). Blocks read: Injection, Access control, Resource and file handling. Records: rejected, injection: the `-x` wrapper adds only a non-capturing group and anchors around an already translated regex, and the verb compiles it as a pattern with no other channel. Rejected, access control: the verb is called with `authority=caller.authority` (pinned by `_spy`'s assertion), and the verifier draws context from the same matched text (`storage/backends/database/grep.py`, READ), so a context line cannot come from another file. Rejected, resource: context and `-v` add no line beyond the matched bodies; the held answer is bounded as before.

## Standards checks

Tests first: reproduced; `served.py` at `730c805b` makes the new parametrized test red 53 of 53, then restored, `git status` clean.

The constitution: the diff composes no new primitive; it passes more arguments to the existing `grep` verb as the caller; holds.

The production posture: no engine assumption, no statement added, no scale cap (L1 is a hand-back above an external integer cap the verb itself declares, not a designed one), no numpy.

The patterns standard: one verb call as the caller, the hand-back rule kept; holds.

Tooling: `ruff check`, `ruff format --check`, `ty` clean on the touched files; imports at the top; no `assert` added in `src/`; no spec number in comments or docstrings; the one new comment is one line.

## Disposition

L1, a count above 2147483647: fixed in part. `-m` and `-NUM` hold at the verb's ceiling and are served. A context count is not clamped: the library reads `-A`, `-B` and `-C` as a 32-bit count and takes a larger one as no context, so a clamp would print context where the library prints none. A context count past the library's range goes to the walk, under the walk's bound. The library's reading is written up in [the program options spec](../../2026-12-09-a-program-reads-the-options-gnus-reads-and-prints-what-gnus-prints-in-the-forms-still-left/spec.md).

L2, the surviving mutant: left. It is equivalent: the verb ignores context outside the lines mode.

The note on `-NUM` digits joined across words: left in the library and in the served reader, which must print alike. It is a row and a decision of the program options spec.

Not reached, a tree the index has encoded: closed. `INDEXED_LINES` in `tests/shell/test_programs.py` runs fourteen served lines over a tree after a rebuild and compares each with the library; all print alike, and each is one call of the `grep` verb.

## Verdict

Lands: nothing High or Medium stands; every served form probed printed what the library prints at one `grep` call, the new tests go red at the base and kill the mutants tried, and the two Lows are a manual wording or clamp and an equivalent mutant.
