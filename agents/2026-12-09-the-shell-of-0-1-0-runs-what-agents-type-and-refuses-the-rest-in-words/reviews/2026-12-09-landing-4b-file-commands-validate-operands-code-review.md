# Code review of file commands validate operands and preserve occupied targets

Reviewed by a fresh reviewer that did not write the change, against the spec [File commands validate operands and preserve occupied targets](../../2026-11-22-shell-file-operations/spec.md) as it stands at `f51630de`. Range `abbdd925..f51630de`, six commits; the tree was clean at `f51630de` apart from two throwaway probe test files, deleted before this file was committed. Re-ran: `cargo test --release -p vfs-shell --test file_operands` (7 passed, exit 0) and `cargo test --release -p vfs-shell --test corpus` (2 passed, exit 0); 77 probe lines through the memory host with `MemoryHost::run`, 13 lines through the machine with injected host errors, and the same 77 lines through the GNU oracle (`debian:pinned`, bash 5.3.15, coreutils 9.12). Not run: the Python suite, `scripts/ci.sh`, `scripts/docs.sh`; the worktree has no `.venv`, so no line ran through `vfs.AsyncVirtualFileSystem().cli`. Method: one reviewer, lenses in order, then the security lens in guidance mode. Time box 35 minutes; the review closed inside it, with the vfs-host runs not reached. EXECUTED means the line was run; READ means the cited file was read; INFERRED means reasoning.

## Scope

`d7ea414a` Record cases for file operands and occupied targets, failing.

`5eae467a` File commands refuse an empty, dot or root operand and keep an occupied target.

`71c7069d` cp -i and mv -i ask before they replace, and keep the target on no answer.

`28744ba9` Reference page: an accepted replacement is still the verb's to refuse.

`71cec618` cp and mv -t need a directory, and the memory host makes no directory beneath a file.

`f51630de` Spec status for file operations, and the target check is a plain function.

The diff touches `crates/vfs-shell/src/programs/files.rs` (+228/-26), `crates/vfs-shell/src/host/memory.rs` (+19), `crates/vfs-shell/tests/file_operands.rs` (new, 198 lines), `documentation/reference/shell.md` (+4), the spec (+10) and twelve recorded cases under `tests/shell/cases/programs/cp-mv-rm-mkdir-touch/`. Drift: other landings merge beside this one; the review judges the change against `abbdd925`.

## Acceptance criteria against evidence

"rm validates an operand before resolving its path": met, EXECUTED. `rm -rf ""`, `"$UNSET/"`, `.`, `./`, `..`, `/`, `//`, `///`, `/.`, `/./`, `d/..`, `/w/..` and `-- ''` match GNU 9.12 in text, status and tree; pinned by the cases `rm-refuses-an-empty-dot-or-dot-dot-operand` and `rm-refuses-the-root`.

"rm honors interactive confirmation": met, EXECUTED. `printf 'y\ny\n' | rm -ri d` asks three questions on standard error, removes `d/f`, keeps `d` on the missing third answer, exits 0; `yes` is not served, so `yes | rm -ri d` declines at the first question. Pinned by earlier cases and `rm_ri_*` in `file_operands.rs`.

"Copy and move honor interactive and update options": met for `-i` and `-n`, EXECUTED, pinned by `cp-mv-i-declines-at-the-end-of-input`; not met for a recursive `cp -i` onto an existing directory (H1). `-u` comparing times is declared left in the spec.

"Copy and move expose the production occupied-target policy ... on MemoryHost, SQLite and PostgreSQL": not met, declared left in the spec's status line. The memory host still replaces an occupied file and wipes an occupied directory on `Move`; the spec's section 3 says the reference host delegates to the same refusal as the vfs host. Program-tier cases are excluded from the vfs-host run (`tests/shell/test_host.py` `_sampled`), so no test runs any of the twelve cases on the vfs host (M3).

"An explicit transfer target directory must be a directory": met for a missing path and a file, EXECUTED (`mv -t a b`, `mv -t nope a`, case `cp-mv-t-needs-a-directory`); an empty `-t ''` is accepted as the working directory and then refused with the wrong words (L2).

"Forced removal distinguishes absence from a failed lookup": met, EXECUTED, `rm_f_reports_a_failed_lookup_and_removes_nothing` and `rm_f_still_passes_over_an_absent_operand_quietly`.

"The reference filesystem rejects descendants of a regular file": met, EXECUTED, `mkdir_p_makes_nothing_beneath_a_file`; the message differs from GNU (L3).

## Findings, most severe first

H1 (contract, major, demonstrated) `cp -ri` and `cp -rfi` onto an existing directory ask about the directory and copy nothing, `crates/vfs-shell/src/programs/files.rs:867`. The new `-i` prompt fires for any occupant, a directory included, so `cp -ri d e` with `e/d` an existing directory prints `cp: overwrite 'e/d'? `, exits 1 at end of input and copies nothing, where GNU 9.12 merges silently, asks only about files that exist, and exits 0 (EXECUTED on both; `cp -rf -i d e` the same). With a `y` answer the whole recursive copy then replaces every file inside without asking about each, where GNU asks per file. A line with no standard input, which is every agent line, turns a working `cp -ri` into a failure. Fix: ask only when the occupant is a file (`occupant == Some(EntryKind::File)` for `cp`; GNU `mv -i` does ask about an existing directory, EXECUTED, so keep `mv` as it is), and add the line to `cp-mv-i-declines-at-the-end-of-input`.

M1 (adversarial, major) `clash` reads a failed listing of the target as an empty directory, `crates/vfs-shell/src/programs/files.rs:963-969`. The arm `_ => None` covers `Err(error)`, so when `list` fails the move goes ahead. EXECUTED with an injected `Io` and `PermissionDenied` on `List /w/e/d`: `mv d e` prints nothing, exits 0, and on the memory host `e/d/g` is gone. On the vfs host the move verb refuses an occupied destination (spec section 3 and line 23, `src/vfs/base.py` `move` docstring, READ), so no data is lost there; the caller still sees GNU-wrong words or a silent success where the shell's own guard should have spoken. It breaks the rule the change states for itself, that a failed lookup is never read as absence. Closes with an `Err(error)` arm returning `cannot overwrite '{target}': {describe(error)}` and a `file_operands` test injecting a failed `List`.

M2 (adversarial, major) `cp` and `mv` read a failed `Stat` of the destination or the occupant as absence, `crates/vfs-shell/src/programs/files.rs:742`, `:782`, `:836` through `Prog::stat` in `crates/vfs-shell/src/programs/mod.rs:158`. EXECUTED with an injected `PermissionDenied` or `Io` on one `Stat`: `cp -n a b` replaces `b` and exits 0; `mv -n a b` and `mv -i a b` replace `b` with no question and exit 0; `mv d e` with `e`'s stat refused sends `Move /w/d -> /w/e` and the memory host removes all of `e`; `mv -t e d` says `No such file or directory` for a refused look. On the vfs host the verb refuses an occupied target (READ), so the damage there is a wrong message and a skipped `-n`/`-i` decision, not loss; on any host whose transfer replaces, it is loss. Closes by routing these four lookups through `lookup` and refusing with `cannot stat '{path}': {reason}` (GNU's words for a failed look) on `Err`, with a test per lookup.

M3 (tests, gap) The vfs host never runs the twelve recorded cases, `tests/shell/test_host.py:121-124`. `_sampled` drops every `# tier: program` case, and no Python test in the range runs `cp` or `mv` onto an occupied target. The recorded `echo y | cp -i fresh.txt empty.txt` expects the target replaced with status 0, which the spec says the production verb refuses; the reference page now says so in words, but nothing executes it, and the memory host's replacing `Copy`/`Move` is the opposite of spec section 3. Not executed: no `.venv`. Closes with a vfs-host test (SQLite at least) of `cp -i`/`mv -i` with `y`, `cp a b`, `mv d e` onto a non-empty `e/d`, asserting status, words and both trees, or a spec line that moves this to a named later landing.

M4 (adversarial, major, predates the range) A trailing slash on a file destination is dropped, `crates/vfs-shell/src/programs/files.rs:779-836`. EXECUTED: `cp a b/` with `b` a file replaces `b` and exits 0, `mv a b/` replaces `b` and removes `a`, exits 0; GNU refuses both with `cannot stat 'b/': Not a directory` and keeps both files. `cp a nope/` and `mv a nope/` create a file `nope` where GNU refuses with `Not a directory`. On the vfs host the verb refuses the occupied `b` (READ), so the loss is on the memory host, but the words are wrong on both. This path is not changed by the diff, yet it is the plainest occupied-target loss left in the commands the change hardens. Closes with a check that a destination or `-t` operand ending in `/` names a directory, else `Not a directory`, before any transfer, and a recorded case; or a spec entry naming it as left.

L1 (scale, minor) `clash` lists the whole occupant directory to learn whether it is empty, `crates/vfs-shell/src/programs/files.rs:963`. `list` is `list_all`, every page, so a `mv d e` onto an `e/d` with thousands of children spends a verb call per page on a fact one page answers. Fix text: call `list_page(prog.sh, &prog.abs(target), None)` once and test the first page for an entry.

L2 (contract, minor) `-t ''` resolves to the working directory, `crates/vfs-shell/src/programs/files.rs:742`. EXECUTED: `mv -t '' a` prints `mv: cannot overwrite directory '' with non-directory 'a'`; GNU prints `mv: target directory '': No such file or directory`. Nothing is moved. Fix text: treat an empty `dir` as `HostError::NotFound` before the `stat`, as the destination path already does.

L3 (contract, minor) `mkdir -p` beneath a file names the whole path in curly quotes, `crates/vfs-shell/src/programs/files.rs:1328` with `crates/vfs-shell/src/host/memory.rs:479`. EXECUTED: `mkdir -p a/x` with `a` a file prints `mkdir: cannot create directory ‘a/x’: Not a directory`; GNU 9.12 prints `mkdir: cannot create directory 'a': Not a directory`. The test asserts only `contains("Not a directory")`. Fix text: name the first ancestor that is a file, in ASCII quotes, and pin the exact line.

L4 (contract, minor) Two `-n` forms refuse where GNU 9.12 skips quietly. EXECUTED: `cp -n a e` with `e/a` a directory and `mv -n a ''` exit 1 with a refusal; GNU exits 0 and prints nothing. The spec's decision "`cp -n` reports a kind clash" holds for a directory onto a file (`cp -rn d a`, GNU reports it) and not for a file onto a directory. No data is touched. Fix text: under `cp -n`, skip a file whose occupant is a directory; under `mv -n`, skip an empty destination; or narrow the decision line to the directory-onto-file case.

L5 (contract, minor) Order of a prompt against a kind clash. EXECUTED: `cp -i a e` with `e/a` a directory prints the clash at once; GNU first asks `cp: overwrite 'e/a'? ` and, declined, exits 1. `mv d .` prints `cannot overwrite './d': Directory not empty`; GNU prints `'d' and './d' are the same file`. Both keep the tree and exit 1. Fix text: none needed beyond a note in the reference page, or move the same-file check before `clash`.

## Lenses

### Contract

Read the spec's status, its four decisions, sections 1 to 5 and the verification table; read the reference page's two new paragraphs. Checked each refusal's text and status against GNU 9.12 for 55 forms named in the brief and 22 more: `rm` root and dot forms, `mv`/`cp` with empty, dot, root, same-file, into-subtree, kind-clash, non-empty-directory, `-t`, `-n`, `-i`, `-f` orders and several sources onto a file. Clean: every `rm` form, `mv a ''`, `mv '' a`, `mv a a`, `mv a ./a`, `mv d d/sub`, `mv a e`, `mv d a`, `mv d e`, `mv d/ e`, `mv . d`, `mv d/. e`, `cp a a`, `cp -r d d`, `cp a e`, `cp -r d a`, `cp a b d`, `cp -r d e/d`, `cp -rn d e`, `mv -n d e`, `mv -n -f`, `mv -f -n`, `mv -f -i`, `mv -i -f`, `cp -f -i`, `cp -i -n`, `cp -n -i`, `cp a ''`, `mv d ''`, `cp -t d ''`, prompt text `cp: overwrite 'b'? ` on standard error with no newline, declined status 1. The two declared divergences (`cp -r d ''`, `cp -r d d/sub`, also `cp -r . d`) copy nothing and exit 1; neither loses data. `rm -rf /*` expands to `/w` and removes it with status 0, as GNU does. Findings H1, M4, L2 to L5 came from here. Not reached: `-u`, `-v` beyond one line, `--target-directory=` long form.

### Scale

The memory host's recursive-copy clash scan walks the source subtree once more before the copy; it is a test host and the cost is in proportion to the copy. `clash` reads every page of an occupant directory (L1). No statement or loop grows with batch size beyond the operands given. Clean otherwise.

### Tests

`file_operands` passed, 7 tests. The twelve recorded cases compare the memory host with GNU recordings, stderr exact, and run only on the memory host (M3). No test injects a failed `List` or `Stat` into `cp` or `mv` (M1, M2), no case runs `cp -ri` onto an existing directory (H1), and `mkdir_p_makes_nothing_beneath_a_file` asserts a substring (L3). No test asserts on elapsed time. Tests-first red: not reproduced. `corpus` passed, 2 tests, exit 0, so the twelve cases match their recordings on the memory host.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; `crates/vfs-shell/src/programs/files.rs` 1,210 to 1,386 and `crates/vfs-shell/src/host/memory.rs` 579 to 598; allowlist unchanged.

`lookup` in `files.rs` duplicates `Prog::stat` in `programs/mod.rs` with a typed error; the spec's section 5 places the typed lookup in `programs/mod.rs`. Two lookups now sit side by side and `cp`/`mv` use the one that hides errors (M2). Moving the typed result into `Prog::stat` and making every caller choose closes M2 and this duplication together.

### Adversarial

Ran 13 lines through the machine with an injected host error (`Io`, `PermissionDenied`) on one `Stat` or `List`, and the 77 oracle lines through the memory host. Findings M1, M2, M4 came from here. Read `src/vfs/shell/host.py` `_mutate`: `copy` and `move` go straight to `fs.copy` and `fs.move`, whose docstrings and the spec say an occupied destination is refused; no run through `vfs.AsyncVirtualFileSystem().cli` was made, since the worktree has no `.venv`. Unreviewed surface: the vfs-host behaviour of every form above.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundary: a caller's shell line (lower trust) supplies operands and options to `rm`, `cp`, `mv`, `mkdir`; the controls are the operand checks in `programs/files.rs` and the transfer verbs' gate; the sink is the store. Blocks read: Resource and file handling, Business logic. Records: `rejected` that a line can reach a path the gate denies through these commands, since every transfer and removal still goes through the public verb under the caller's authority; `rejected` that `rm -r` can reach the root, since `/`, `//`, `///` and `"$UNSET/"` are refused before any request (EXECUTED); `needs_validation` that a refused `Stat` can steer `cp -n`/`mv -i` past the caller's own guard on the vfs host (M2), the missing fact being the vfs host's reply to a `copy` onto an occupied target the caller may not read, to be got by one SQLite-backed `cli` run.

## Standards checks

Tests first: not reproduced.

The constitution: no article of `context/standards/constitution.md` is touched; the diff manipulates no storage primitive.

The production posture: no SQL, no dialect, no numpy, no designed cap; the one per-page listing is L1.

The patterns standard: the change uses a classified error kept apart from absence (`lookup`) for `rm` and not for `cp`/`mv` (M2).

Tooling: comments are at most two lines; no spec or story number in code; no `assert` added in `src/`; imports at the top; `ruff` and `ty` not touched by the diff (no Python changed).

## Disposition

H1: fixed in `5afb4cee`. `cp -i` asks only about a file; onto a directory that exists, `cp -ri` merges entry by entry and asks before each file there, keeping a declined one, with status 1 as GNU 9.12 records. `mv -i` still asks about a directory. Pinned by the extended case `cp-mv-i-declines-at-the-end-of-input`, recorded again, seen failing first.

M1: fixed in `5afb4cee`. `clash` refuses a failed listing of the occupant with `cannot overwrite 'T': <reason>`. Pinned by `mv_refuses_a_directory_occupant_it_could_not_list` in `crates/vfs-shell/tests/file_operands.rs`, with an injected `List` error, seen failing first.

M2: fixed in `5afb4cee`. The destination, the occupant and the `-t` directory go through the typed `lookup`, and a failed look is refused with `cannot stat` (or `target directory` for `-t`) and the reason before any transfer. The typed lookup stays private to `programs/files.rs`: folding it into `Prog::stat` would change what every other program reads from a failed lookup. Pinned by `cp_n_refuses_a_destination_it_could_not_look_at`, `mv_i_refuses_an_occupant_it_could_not_look_at` and `mv_t_refuses_a_target_directory_it_could_not_look_at`, each with an injected `Stat` error, seen failing first.

M3: fixed in `fb21d5d8`. `tests/shell/test_occupied_targets.py` runs `cp` and `mv` onto an occupied file and a non-empty directory, with `-n`, with `-i` answered `y` through `stdin=` and unanswered, and `cp -r` and `cp -ri` onto an existing directory, on the in-memory storage and SQLite, and asserts the words, the status and every file's bytes. No form lost data. Where the vfs host differs from the memory host, the verb refuses the replacement with `File exists`; the spec records it.

M4: fixed in `5afb4cee`. A destination ending in `/` must be a directory: a file there is `cannot stat 'b/': Not a directory`, a missing one `Not a directory` in each command's words, and both files are kept. Pinned by the case `cp-mv-destination-ending-in-a-slash-must-be-a-directory`, seen failing first.

L1: fixed in `5afb4cee`. `clash` reads one `list_page`. Pinned by `mv_learns_an_occupant_is_not_empty_from_one_page`, which counts the `List` requests on a host paging one entry at a time.

L2: fixed in `5afb4cee`. `-t ''` is `target directory '': No such file or directory`. Pinned in the case `cp-mv-destination-ending-in-a-slash-must-be-a-directory`.

L3: fixed in `5afb4cee`. `mkdir -p` beneath a file names the first ancestor that is a file. The recorded GNU line under `LC_ALL=C.UTF-8` uses the curly quotes `mkdir` already prints, not ASCII quotes, so the quotes are kept. Pinned by the case `mkdir-p-beneath-a-file-names-the-file` and the whole line in `mkdir_p_makes_nothing_beneath_a_file`.

L4: fixed in `5afb4cee`. `cp -n` passes quietly over a file onto a directory and `mv -n` over an empty name, status 0; `cp -n` still reports a directory onto a file. The spec's decision is corrected. Pinned by the case `cp-mv-n-skips-quietly`.

L5: recorded in the spec as two kept differences of order; no code.

## Verdict

Does not land yet: H1 (`cp -ri` onto an existing directory fails where GNU merges), and M1 to M4, closed by the evidence each names.
