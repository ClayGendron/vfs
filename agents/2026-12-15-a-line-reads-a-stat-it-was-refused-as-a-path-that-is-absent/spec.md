# A line says so when a `stat` it asked was refused, and does not read the path as absent

A draft, written on 2026-12-15 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: touches the Rust/WASM shell engine and `documentation/reference/shell.md`, needs `cargo test -p vfs-shell`, `cargo test -p vfs-core`, `uv sync --all-extras --group dev --reinstall-package vfs-py`, and `scripts/docs.sh check`, and needs no database engine legs. It is not built. It serves no story of the roadmap by number: it was found by the review of [part 8 of the tool spec](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), which ran a line with no hop left, and it is work that review found and that part does not do. [A probe](probes/what_a_line_does_with_a_refused_stat.py) was run for the facts below, and [its output](probes/output.md) is beside it.

## The outcome wanted

Inside the shell, Unix conventions hold: commands that inspect a path (`ls`, `cd`, `stat`, `file`, `date -r`, `chmod`, `cp`, `mv`, `touch -c`, `grep`, `find`, and redirects) print the refusal's own `errno` wording instead of `"No such file or directory"` or `"Invalid argument"`, and `[`, `test`, and `[[` keep POSIX/bash silent exit status 1 on every failed `stat`. Outside the shell, VFS's structured `Run.errors` envelope carries every non-miss `stat` refusal (including policy denials and anonymous unauthenticated refusals) as a warning, so an agent reading the answer of `[ -e state ] || first_run` can tell "not there" from "could not be read".

## Builds on

- The shell on `dev` and `a-tool-is-a-file-a-grant-names-and-exec-runs` (all built): the host answers the machine's `stat` request (`src/vfs/shell/host.py:1057-1065`), the host-error table and `host_error_code()`/`reason()` (`src/vfs/shell/invocation.py:57-69`, `:409-430`), `RefusalLog` and `CommandLookup._is_lookup_miss` (`src/vfs/shell/host_components.py:83-134`, `:313-409`, `:629-635`), host-served `grep -r` and `find` (`src/vfs/shell/served.py:368-377`, `:544-548`), `HostError` wire codes (`crates/vfs-shell/src/machine/mod.rs:397-509`, `crates/vfs-shell-wasm/tests/wire_roundtrip.rs:272-314`), `Prog::stat_entry`/`stat_mode`/`stat` (`crates/vfs-shell/src/programs/mod.rs:463-501`), `is_directory` (`crates/vfs-shell/src/machine/builtins/nav.rs:242-248`), and the test builtin (`crates/vfs-shell/src/machine/test.rs:38-80`).
- [Part 8 of the tool spec](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), built on this branch: counts `exec` depth apart from the hop budget so no stored script exhausts hops by nesting. Nothing waits on this work, and it waits on nothing.

## What the code does today

Each fact is cited at `6d7d7138`, or was run on 2026-12-21 by the probe. The file `/work/f.txt` exists in every run.

- **A refused `stat` is not kept.** `_Host._stat` answers the machine's `stat` with `self._refusal(result, keep=False)` (`src/vfs/shell/host.py:1059`), the sole `keep=False` call in `src/vfs/shell/`, so no `stat` refusal becomes a warning on `Run.errors`, whereas every other refused verb is kept (`src/vfs/shell/host_components.py:83-134`). Host-served `grep -r` (`src/vfs/shell/served.py:368-377`) and `find` (`served.py:544-548`) call `caller.fs.stat` directly outside `_Host._stat`, print `"No such file or directory"`, and drop all warnings.
- **A kind the table does not hold becomes `"Invalid argument"`.** `host_error_code()` answers `"invalid"` for a kind with no row (`src/vfs/shell/invocation.py:409-412`), and `_HOST_ERROR_TABLE` (`:57-69`) has no row for `vfs.timeout` or `vfs.budget_exhausted`. `_HOST_ERROR_TABLE` also feeds `reason()` (`:415-430`), where any path-carrying fact matching a table entry has its detail replaced by the short `errno` phrase; `fail_deadline` (`tests/shell/test_lookup.py:692`), `bash /big.sh` (`src/vfs/shell/scripts.py:201-206`), `exec` depth refusals (`src/vfs/shell/host.py:1015`), and path-carrying `vfs.budget_exhausted.truncated` warnings depend on `reason()` keeping the fact's own detail.
- **`Prog::stat_entry` and `is_directory` discard every `Reply::Error` into `None`.** `Prog::stat_entry` (`crates/vfs-shell/src/programs/mod.rs:479-501`) and `is_directory` (`crates/vfs-shell/src/machine/builtins/nav.rs:242-248`) turn every `stat` error into absence, causing `ls`, `cd`, `stat`, `file`, `date -r`, `chmod u+r`, `cp`/`mv` source, library `grep`, and library `find` to print `"No such file or directory"` (and `touch -c` at `files/manage.rs:824` to exit 0 silently) on `vfs.unavailable`, `vfs.timeout`, `vfs.budget_exhausted`, and `vfs.permission_denied`. Redirects (`crates/vfs-shell/src/machine/redirect.rs:208-230`) already print `"Input/output error"` and `"Permission denied"`, and misreport only `vfs.timeout` and `vfs.budget_exhausted` as `"Invalid argument"`.
- **Non-failure `stat` refusals beyond `vfs.not_found`.** `fs.stat("/work/f.txt/child")` returns `vfs.wrong_kind` (`HostError::NotADirectory`), `fs.stat` on `/.vfs/x`, control characters, or overlong paths returns `vfs.invalid` (`HostError::Invalid`), and anonymous `fs.stat` under `posture="none"` returns `vfs.unauthenticated` for both existing and absent paths.
- **A test answers 1 in silence for every failed `stat`.** `crates/vfs-shell/src/machine/test.rs:38-80` treats any non-row reply as false, matching POSIX and bash.
- **No shipped route leaves a line without a hop.** `cli` takes none, and the default hop budget is 16 (`src/vfs/base.py:644`, `:3736-3742`, `:5923-5948`; a hop exhaustion emits `path=None`). A storage outage and a deadline are reached by any line.

## The problem

A shell line like `[ -e state ] || first_run` runs `first_run` when the database drops a statement, exits 0, and leaves `Run.errors` empty, so an agent reading the answer cannot tell absence from a storage or deadline failure. Meanwhile, commands like `ls`, `cd`, `stat`, `cp`, `mv`, `grep -r`, `find`, and `touch -c` lie about the failure by printing `"No such file or directory"` (or exiting 0 silently on `touch -c`) because `Prog::stat_entry`, `is_directory`, and `served.py` discard `HostError`, and redirects print `"Invalid argument"` on timeouts and budgets because the wire table lacks those two errors. Unix fixes the command wording and keeps `test` silent; VFS's `Run.errors` envelope gives the calling agent the structured failure signal without breaking POSIX shell semantics.

## Decisions

Ruled on 2026-12-21.

### 1. Non-miss `stat` refusals are kept as warnings on `Run.errors`, including policy denials and anonymous unauthenticated refusals.

`_Host._stat` (`src/vfs/shell/host.py:1057-1065`) records a `stat` refusal on `RefusalLog` for every kind except lookup misses: `vfs.not_found`, path-scoped `vfs.wrong_kind` (`stat` through a non-directory, `ENOTDIR`), and path-scoped `vfs.invalid` (such as `/.vfs/...`, control characters, or overlong names — matching `CommandLookup._is_lookup_miss` at `src/vfs/shell/host_components.py:629-635`). Policy denials (`vfs.permission_denied.policy`) and anonymous closed-posture refusals (`vfs.unauthenticated`) are kept in `Run.errors`. Host-served `grep -r` (`src/vfs/shell/served.py:368-377`) and `find` (`served.py:544-548`) record the same non-miss `stat` warnings on `Run.errors`. Reason: absence, hiding under a `none` posture for a named caller, `ENOTDIR`, and invalid-path probes are ordinary lookup misses and stay silent, while storage failures, timeouts, budget exhaustions, policy blocks, and unauthenticated refusals surface in `Run.errors` just like every other refused verb (`vfs.unauthenticated` leaks nothing about existence because existing and absent paths return the same refusal).

### 2. Wire codes and `HostError` variants are added for `vfs.timeout` and `vfs.budget_exhausted`, decoupled from `reason()`.

Add `"timed_out"` / `HostError::TimedOut` (`"Connection timed out"`) for `vfs.timeout` and `"temporarily_unavailable"` / `HostError::TemporarilyUnavailable` (`"Resource temporarily unavailable"`) for non-truncated `vfs.budget_exhausted` in `src/vfs/shell/invocation.py`, `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`, and the refused-verb table in `documentation/reference/shell.md`. Keep `vfs.timeout`, `vfs.budget_exhausted`, and `vfs.budget_exhausted.truncated` mapped in `host_error_code()` without adding them to `_HOST_ERROR_TABLE`'s `reason()` override, so `reason()` continues returning each fact's own detail (and `"the answer is incomplete: ..."` for `vfs.budget_exhausted.truncated`). This also updates `strerror` wording for every other shell request (`read`, `write`, `list`, `mkdir`, `remove`, `copy`, `move`, `chmod`) that receives `vfs.timeout` or `vfs.budget_exhausted`, and preserves `tests/shell/test_lookup.py::test_each_refusal_prints_bashs_line` and `exec`/`bash` budget details. Reason: `"Invalid argument"` misleads callers into thinking the command syntax was wrong, while keeping `reason()` decoupled preserves detailed diagnostics for path-carrying deadlines, budgets, and truncation.

### 3. `Prog::stat_entry`, `is_directory`, and host-served `grep -r`/`find` propagate non-absence `HostError` to commands.

Change `Prog::stat_entry`, `Prog::stat_mode`, and `Prog::stat` (`crates/vfs-shell/src/programs/mod.rs:463-501`) and `is_directory` (`crates/vfs-shell/src/machine/builtins/nav.rs:242-248`) to return `Result<Result<Option<...>, HostError>, Flow>`, collapsing only `HostError::NotFound` to `Ok(None)` and returning every other `HostError` to the caller. Update every command caller and `src/vfs/shell/served.py:368-377,544-548`:

- `ls` (`files/mod.rs:101`), `cd` (`nav.rs:320`), `stat` (`inspect.rs:68`), `file` (`inspect.rs:204`), `date -r` (`clock.rs:97`), `chmod` (`modes.rs:180`), `cp`/`mv` source (`files/manage.rs:131`), `touch -c` (`files/manage.rs:824`), library `grep` (`grep.rs:184`), library `find` (`files/find.rs:614,627,648,741`), and host-served `grep -r`/`find` (`served.py:368-377,544-548`) print the real refusal wording (`describe(err)` / `reason(fact)`) and exit non-zero instead of reporting absence or exiting 0.
- `cat` and `sed` directory pre-checks (`programs/mod.rs:272,717`, `text/mod.rs:26`) fall through to `read` on `Err(_)` so `read` emits one error in its own words.
- `ls -la` `parent_mode` (`files/mod.rs:275-278`) falls back to the entry's own metadata when the parent `stat` fails, since the directory listing already succeeded and Decision 1 keeps the warning on `Run.errors`.
- `tree` (`inspect.rs:305`) prints `[error opening dir]` and sets `errors = true` on `Err(_)`, matching real `tree`.
- `cd` `CDPATH` and `cdable_vars` loops (`nav.rs:299,338`) skip `NotFound` and `NotADirectory` and fail immediately with the error wording on any other `HostError`.
- Redirects (`redirect.rs:208-230`) already render `HostError` wording and automatically pick up `"Connection timed out"` and `"Resource temporarily unavailable"` from Decision 2.

Reason: Unix commands always report the kernel's `errno` (`EIO`, `EACCES`, `ETIMEDOUT`, `EAGAIN`) rather than fabricating `ENOENT`, and fixing the shared helpers prevents half the commands from staying broken.

### 4. `[`, `test`, and `[[` keep POSIX/bash silent exit status 1 on every failed `stat`.

`crates/vfs-shell/src/machine/test.rs` stays unchanged: every failed `stat` (absence, `NotADirectory`, `Invalid`, `PermissionDenied`, `Io`, `TimedOut`, `TemporarilyUnavailable`) returns status 1 with nothing written to standard error. Reason: POSIX, bash, dash, zsh, and Plan 9 `test` all return silent 1 on failed `stat` (reserving status 2 for expression syntax errors), following Constitution Article 3 with no deviation; `[ -e file/child ]`, `[[ -e a || -n b ]]`, and existing scripts stay standard, while VFS agents inspect `Run.errors` (Decision 1) to distinguish failure from absence.

### 5. A glob pattern whose `ls` or `stat` is refused stays unexpanded, with its warning kept.

When listing a directory or `stat`-checking a match (`is_dir`/`exists` in `crates/vfs-shell/src/machine/expand/glob.rs:235-249`) is refused for a non-miss kind, the pattern stays literal as in bash and the refusal is kept in `Run.errors`. Reason: matches bash's literal-pattern fallback on unreadable directories while preserving the structured warning for the calling agent.

## Tests

Each is written first and seen failing, then verified with `cargo test -p vfs-shell`, `cargo test -p vfs-core`, `uv sync --all-extras --group dev --reinstall-package vfs-py`, `uv run pytest tests/shell/test_refusal_words.py tests/shell/test_lookup.py`, and `scripts/docs.sh check`.

- `tests/shell/test_refusal_words.py::test_a_refused_stat_is_a_warning_of_the_line`: with a storage double refusing `stat` for `vfs.unavailable`, `vfs.timeout`, and `vfs.budget_exhausted` (plus real zero-hop exhaustion carrying `path=None`), a `@policy` denying `stat` (`vfs.permission_denied.policy`), and an anonymous caller on a `none` posture (`vfs.unauthenticated`), `[ -e /work/f.txt ] || echo first-run` exits 0, prints `first-run\n`, writes nothing to stderr, and carries one warning of that kind in `Run.errors`; for `vfs.not_found`, a named caller beneath a `none` posture, `stat("/work/f.txt/child")` (`vfs.wrong_kind`), and `stat("/.vfs/x")` (`vfs.invalid`), `Run.errors` holds none.
- `tests/shell/test_refusal_words.py::test_test_builtins_stay_silent_status_1_on_refused_stat`: `[`, `test`, and `[[` return exit status 1 and empty stderr for `vfs.unavailable`, `vfs.timeout`, `vfs.budget_exhausted`, `vfs.permission_denied.policy`, `vfs.unauthenticated`, `vfs.wrong_kind`, `vfs.invalid`, and `vfs.not_found`, while keeping warnings in `Run.errors` only for non-miss kinds.
- `tests/shell/test_refusal_words.py::test_commands_print_the_words_of_the_stat_refusal`: `ls`, `cd`, `stat`, `file`, `date -r`, `chmod u+r`, `cp`, `mv`, `touch -c`, library `grep`, library `find`, host-served `grep -r`, host-served `find`, and a redirect each print `"Input/output error"`, `"Permission denied"`, `"Connection timed out"`, or `"Resource temporarily unavailable"` (never `"No such file or directory"` or `"Invalid argument"`), exit non-zero, and keep non-miss warnings on `Run.errors`.
- `tests/shell/test_refusal_words.py::test_reason_keeps_detail_for_timeout_budget_and_truncation`: `tests/shell/test_lookup.py::test_each_refusal_prints_bashs_line` stays green on `fail_deadline`, and path-carrying `vfs.timeout`, `vfs.budget_exhausted`, and `vfs.budget_exhausted.truncated` facts keep their detailed messages in `reason()`.
- `tests/shell/test_refusal_words.py::test_glob_with_refused_stat_stays_unexpanded_with_warning`: a glob encountering a refused `ls` or `stat` leaves the pattern literal and keeps the warning in `Run.errors`.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs::every_host_error_reads_back_as_itself`: covers `HostError::TimedOut` (`"timed_out"`) and `HostError::TemporarilyUnavailable` (`"temporarily_unavailable"`).
- `crates/vfs-shell/tests/file_operands.rs::commands_report_non_absence_stat_errors`: Rust-level pin that `ls`, `cd`, `stat`, `file`, `date -r`, `chmod`, `cp`, `mv`, `touch -c`, `grep`, and `find` report `Io`, `TimedOut`, and `TemporarilyUnavailable` instead of `No such file or directory` while `test`/`[`/`[[` stay silent 1.

## Scope

In: `src/vfs/shell/host.py`, `src/vfs/shell/invocation.py`, `src/vfs/shell/served.py`, `crates/vfs-shell/src/machine/mod.rs`, `crates/vfs-shell/src/machine/builtins/nav.rs`, `crates/vfs-shell/src/programs/mod.rs`, `crates/vfs-shell/src/programs/inspect.rs`, `crates/vfs-shell/src/programs/clock.rs`, `crates/vfs-shell/src/programs/modes.rs`, `crates/vfs-shell/src/programs/grep.rs`, `crates/vfs-shell/src/programs/files/mod.rs`, `crates/vfs-shell/src/programs/files/manage.rs`, `crates/vfs-shell/src/programs/files/find.rs`, `crates/vfs-shell/src/programs/text/mod.rs`, `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`, `crates/vfs-shell/tests/file_operands.rs`, `tests/shell/test_refusal_words.py`, `documentation/reference/shell.md`, and the rebuilt wheel (`uv sync --all-extras --group dev --reinstall-package vfs-py`).

Out: `crates/vfs-shell/src/machine/test.rs` (unchanged; keeps POSIX silent exit 1), `crates/vfs-shell-wasm/src/wire.rs` (delegates to `HostError::from_wire`/`as_wire`), what bounds a script that runs a script (part 8), and whether a line aborts on a refused `stat`.

## Not checked

- No database storage was made to fail directly; the probe substitutes refusals at `fs.stat` and uses zero-hop exhaustion for a real refusal.
- The Postgres leg was not run; the change issues no database statement.

## One line

Shell commands print the real `errno` wording for every refused `stat` while `[`/`test`/`[[` stay POSIX-silent exit 1, and VFS keeps non-miss `stat` refusals (including policy denials and anonymous unauthenticated refusals) as structured warnings in `Run.errors`.
