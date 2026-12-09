# Code review of the shell runs the rest of the program table

A fresh review, by a sub-agent of the lead's session that did not write the change, of [the spec](../../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) (no spec review exists; the spec says "Not reviewed"), over the range `0f5a92e2..c94ddb09`, six commits, the tree clean at `c94ddb09`. Re-run: `cargo test --release -p vfs-shell --test rest_programs` (24 passed), `pytest tests/shell/test_host_values.py` (5 passed), `pytest tests/shell/test_programs.py -k "xargs or timeout or stat or env"` (6 passed), `ruff check` and `ruff format --check` on the two touched Python files (clean); `scripts/ci.sh`, `scripts/docs.sh` and the whole suite were not run, by the brief. Probes: about ninety lines run through `AsyncVirtualFileSystem().cli` and `run_line` in the worktree's `.venv`, the same lines run under bash 5.3.15 and coreutils 9.12 in `debian:pinned`, and the outputs diffed. Method: one review, lenses in order, each finding put through refutation before it was kept, then the security lens in guidance mode. Box: 35 minutes from 09:43 EST; every lens was run, and the review closed inside the box. EXECUTED means the claim was run; READ means the file cited was read; INFERRED means reasoning.

## Scope

- `9ca0331f` The shell runs rg, date, sleep, timeout, whoami, hostname, uname, xargs, env with a command, stat, file and tree
- `285c731a` Recorded cases for xargs, env with a command, timeout and stat
- `885f630e` The rest of the program table: decisions in the spec, formatting and lint
- `97c83987` An xargs child with its own input is not fed the caller's pipeline
- `7ba85cbe` hostname and uname take their names from the host, so the machine names none
- `c94ddb09` env with an assignment runs its command: the standing test pins it

The diff touches 32 files, 3,267 lines in and 68 out: five new program modules under `crates/vfs-shell/src/programs/`, `crates/vfs-shell/src/machine/children.rs`, the `Wait` request in `machine/mod.rs`, `machine/io.rs`, the WebAssembly wire, the native binding, both hosts (`host/memory.rs`, `src/vfs/shell/host.py`), `crates/vfs-shell/tests/rest_programs.rs`, `tests/shell/test_host_values.py`, six recorded cases and `documentation/reference/shell.md`. Drift caveat: the branch is judged against its own base `0f5a92e2`; the integration branch has since adapted its option tables and listings, which this review does not cover.

## Acceptance criteria against evidence

- "`crates/vfs-shell/tests/rest_programs.rs` over the reference host: rg, date, sleep, timeout, whoami, hostname, uname, and the forms of xargs, env, stat, file and tree the corpus does not reach": met, EXECUTED, 24 tests pass; gaps in what they pin are M3.
- "Recorded cases: programs/xargs/{batches-and-replacement, statuses, runs-programs-over-files}, programs/env/runs-a-command, programs/timeout/runs-a-command, programs/stat/format-name-size-kind": met, EXECUTED, `tests/shell/test_programs.py` selection passes; `env/runs-a-command` already stood at the base.
- "`tests/shell/test_host_values.py`: whoami prints the admitted principal, no value names the server, sleep waits on the host with no verb call, a wait past the deadline ends the line at the deadline with 124, and timeout bounds the wait it asks for": met, EXECUTED, 5 tests pass, the fact on the deadline is `ErrorKind.timeout`.
- "`measured_corpus.rs`: the weighted floor rises from 72 to 75": met, READ, `WEIGHTED_RUN_FLOOR` is 75; not run.
- "`wire_roundtrip.rs`: the Wait request round-trips": met, READ, `Request::Wait { millis: 2_500 }` added to the round-trip list; not run.
- Decision 3, "a wait that reaches the line's deadline stops there and the line ends with status 124 and a timeout fact": met for one wait, EXECUTED; not met in effect for waits in two pipeline stages, which add up instead of overlapping (H2).
- Decision 4, "A sleep inside the command waits at most to the innermost bound": a sleep outside every timeout is also cut to a bound another pipeline stage set (H1).
- Decision 5, "never a function", "127", GNU's texts: met, EXECUTED (`f(){ :; }; echo a | xargs f` gives 127 with `xargs: failed to run command ‘f’`).

## Findings, most severe first

- H1 (adversarial, major with a demonstrated failure) A `timeout` in one pipeline stage cuts a `sleep` in another stage that no timeout bounds, `crates/vfs-shell/src/programs/clock.rs:423-443` with `crates/vfs-shell/src/machine/io.rs:61-65`. The bounds stack and the `waited` count live on the line's `Hub`, shared by every stage, and `wait` takes the minimum of all open bounds, so `timeout 5 sleep 4 | sleep 9` asks the host for waits `[4.0, 5.0]` (EXECUTED, the host's `sleep` recorded): the unbounded `sleep 9` waits 5 seconds; reversed, `sleep 9 | timeout 5 sleep 4` asks `[9.0, 4.0]`, so the answer depends on stage order; bash sleeps 9 in both. The same shared stack is what `xargs` reads at `run.rs:739-748` to stop. What closes it: keep the bounds on the `Shell` (which every stage and child forks) rather than on the `Hub`, so a wait sees only the bounds of the timeouts it runs under, with a test of `timeout 5 sleep 4 | sleep 9` over the reference host asserting the stage's wait of 9.
- H2 (adversarial, major with a demonstrated failure) The vfs host answers the waits of one step one after another, so the stages of a pipeline sleep in series and a line can end at its deadline where bash finishes, `src/vfs/shell/host.py:258`. `replies = [(key, *await host.answer(...)) for ...]` awaits each `Wait` in turn: `sleep 2 | sleep 2` takes 4.01 s (bash 2.00 s), and with `deadline=Deadline.after(3)` the line `sleep 2 | sleep 2; echo piped` ends at 3.0 s with status 124, empty output and a `vfs.timeout` fact, while bash prints `piped` and exits 0 (all EXECUTED). What closes it: answer the requests of one step concurrently (`asyncio.gather` over `host.answer`, or at least over the `wait` requests, keeping replies in request order), with a test that records two waits of one pipeline as concurrent, for instance that `sleep 2 | sleep 2` under a 3-second deadline exits 0.
- M1 (contract, major) `date` prints a GNU format flag literally instead of serving or refusing it, `crates/vfs-shell/src/programs/clock.rs` (strftime). `date -u -d @1700000000 +%-d/%_m/%03d` prints `%-d/%_m/%03d`; GNU prints `14/11/014` (both EXECUTED). `+%-d`, `+%-m` and `+%-H` are common in agent scripts, and a silent literal is a wrong answer where the scope spec's rule is to refuse the rest in words. Ranked Medium, not High, because the spec's served list names letters only and no flag. What closes it: serve the `-`, `_`, `0`, `^` flags and a width, or refuse a `%` followed by a flag or digit with `date: the format flag ... is not supported` and status 1, with a test either way.
- M2 (scale, decay) `xargs -I` builds every command of the whole input before the first runs, so a modest input exhausts the module's memory, `crates/vfs-shell/src/programs/run.rs:673-714`. `seq 100000 | xargs -I{} true {}…{}` with 300 `{}` words (an input of 589 KB, inside the line's input charge) ends with status 137 and `Budget("module_memory", 268435456)` (EXECUTED); GNU runs it. It fails closed and classified, so no corruption, but the materialised `batches` grows with items times command words, not with the input. What closes it: build each batch inside the loop that runs it, so memory is one command at a time beside the input.
- M3 (tests, gap) Three behaviours have no test that would go red: `xargs` exiting 124 when a child exits 255 (`run.rs:732-736`; reachable, `echo 255 | xargs exit` gives 124 and `xargs: exit: exited with status 255; aborting`, EXECUTED, matching GNU); `xargs` starting no further command once a bound is reached (`run.rs:739-748`): the only test, `timeout 3 xargs -n 1 sleep <<< '1 1 1 1'` in `timeout_bounds_what_its_command_waits`, asserts 124 and 3,000 ms, which also hold with the `break` removed, since a fifth item never exists and the fourth asks a wait of 0 (INFERRED from the trace; `timeout 1 xargs -n1 sleep <<< "2 bad"` prints no `invalid time interval`, EXECUTED, which is the form that would pin it); and any pipeline of waits (H1, H2). What closes it: those three assertions in `rest_programs.rs`.
- L1 (adversarial, minor) `stat -c %N` always quotes, `crates/vfs-shell/src/programs/inspect.rs:129`. `stat -c %N c.txt` prints `'c.txt'`; coreutils 9.12 prints `c.txt` and quotes only a name that needs it (`'a b'`), under `C` and `C.UTF-8` alike (EXECUTED); a name holding `'` is quoted wrongly as well. Fix text: quote with the shell-escape rule the library's `ls` uses, only when the name needs it.
- L2 (adversarial, minor) `xargs -I` reads lines without its quote rules, `run.rs:780-786`. `echo "a'b" | xargs -I{} echo {}` prints `a'b` with status 0; GNU prints `xargs: unmatched single quote; …` with status 1 (EXECUTED). Fix text: run the blank-split quote scanner per line in line mode, joining the line's words, and keep the unmatched-quote error.
- L3 (adversarial, minor) Small divergences from GNU texts and forms, all EXECUTED: `xargs -n0` says `invalid number ‘0’ for -n option` where GNU says `value 0 for -n option should be >= 1`; `-d ab` says `invalid input delimiter` where GNU capitalises `Invalid`; `sleep -1` says `invalid time interval ‘-1’` where GNU says `invalid option -- '1'`; `xargs -I{} -n1 echo {}` prints `{} a` where GNU prints `a`; `xargs /etc/passwd` gives 127 where GNU gives 126 `Permission denied`. Fix text: GNU's message in each, and `-n` after `-I` keeping the replacement as GNU does.
- L4 (contract, question) `env -i` and `env -u NAME` answer `option '-i' is not supported` with status 125, `run.rs:923-925`. Declared in the module docstring ("its options are those of the env that prints, which serves none") and refused in words, so not a defect; `env -i` is a form agents type, and serving it in a fork is cheap. Fix text: serve `-i` and `-u` in `run::env`, or say in the spec that they are refused.
- L5 (ownership, divergence) The timeout bookkeeping is split over three programs that each reach into `Hub` fields: `clock::wait` reads and marks `bounds` and writes `waited`, `run::timeout` pushes and pops `bounds`, `run::xargs` scans `bounds` for a reached one. Fix text: own the bounds in one machine type (methods `open_bound`, `close_bound`, `bounded_wait`, `bound_reached`) beside the move H1 needs.
- L6 (contract, note) A refused word named through `xargs`, `env` or `timeout` is refused as it is through `command`: `env eval echo hi` prints `eval: refused: dynamic evaluation: …` with status 2 and no classified error, where `eval echo hi` typed directly prints the text without `refused:` and carries a `vfs.unsupported` error (EXECUTED); `command eval echo hi` already does the same at the base, so the change only reuses it. Through `xargs` the refusal's status 2 becomes 123. Fix text: none needed in this landing; a later change that classifies run-time refusals covers all three.

## Lenses

### Contract

Method: the spec's decisions 1 to 6 and the module docstrings of `run.rs`, `clock.rs`, `children.rs` and `host.py` read against probes diffed with the oracle. Checked and clean: `xargs` default `echo`, empty input with and without `-r` and `-0 -r`, `-n1`, `-I{}`, `-0`, `-t` on standard error, status 123 for a failed child, 124 for 255, 127 not found, the command name never replaced; `timeout` 124, 143 with `--preserve-status`, 125 on misuse and a missing operand, 127 not found, `-s`, `-k`, `inf`, nesting through `env`; `date -u +%s`, `-d @N`, `-d 'YYYY-MM-DD HH:MM:SS'`, `-I`, `-Iseconds`, `-R`, every served letter of the spec's list against GNU; `sleep` sums and units; `env A=1 printenv A`, `env` listing with assignments; `stat -c '%n %s %F'`; `whoami`, `hostname`, `uname` from host values, `uname -a` in GNU's order. Not reached: `rg` context and type flags against ripgrep beyond the forms in the brief, `tree -I -P`, `file` on UTF-8 text.

### Scale

Method: each loop over input or a tree read for what bounds it. Checked and clean: `xargs` input through `stdin_all`, charged to the line's memory by `Hub::fits`; a batch held to 128 KiB of arguments; `rg` and `tree` walk with one `List` per directory and one read per file, each a counted verb call, so a walk spends the line's verb budget; `children::run` calls `nest`, so `xargs xargs xargs …`, `env env …` and `timeout 1 timeout 1 …` stop at the nesting budget; `sleep inf` is `u64::MAX` and saturates on both hosts; `Wait` is uncounted in both the machine and `_UNCOUNTED`. Found: M2. Not reached: a tree of thousands of directories under `rg` on a real engine.

### Tests

Method: each new test read for whether it would go red with its behaviour broken, by tracing the code with the assertion. Checked and clean: the Python tests replace the host's `sleep` and assert asked seconds, never elapsed time; `0 < waits[0] <= 5` bounds a requested wait, not a clock reading; the reference host advances its clock by `Wait`, so no Rust test waits. Found: M3. No mutation was run on the tree.

### Ownership

Layer map: `vfs.shell.host` (unit `vfs.shell`) on rung 14; adds no import of a `vfs` module (`from asyncio import sleep` is stdlib); ladder unchanged.

Size: `src/vfs/shell/host.py` 660 to 697; allowlist unchanged.

Method: the duplication and reach of each new block. Found: L5. Noted and kept: `host.py` imports both `asyncio` and `from asyncio import sleep`, the second so a test can replace the wait; `_Host`'s `deadline` default `_NO_DEADLINE` has no caller in `src/` that omits it, a small speculative default. The two "Try '… --help'" hints in `run::timeout` repeat `pure::usage`'s tail. Clean: `children.rs` is the one path a program runs another, as decision 5 says.

### Adversarial

Method: executed attacks on the rights boundary of children, recursion, the wait and the deadline. Checked and clean: `eval`, `source`, `exec`, `trap` and a function named through `xargs`, `env`, `timeout` all refuse (L6 records the wording); a child's `exit` and `cd` stay in the fork (`echo a b | xargs -n1 cd; pwd` prints `/w`); an `xargs` child reads empty input. Found: H1, H2, L1, L2, L3. Not reached: cancelling a line mid-`Wait` from outside (the `CancelledError` path calls `machine.cancel()` and `asyncio.sleep` is cancellable, READ only); one cold first call under `Deadline.after(3)` took 6.15 s before the module was warm, which was not investigated and may predate the change.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries: the agent's line to the host's values (leak of the server's identity), the agent's line to the child runner (a refused construct reached through a program), and the line to the event loop (a wait as a resource). Blocks read: Access control, Resource and file handling, Feature abuse and data leakage. Records: `rejected` server-identity leak, the host answers `actor.sub` and the constant `vfs`, and `test_no_value_names_the_server` checks the node name, system, release and user; `rejected` refused construct through a child, every refused word stays refused (EXECUTED); `rejected` resource exhaustion through waits, a wait holds a coroutine and no worker, and ends at the line's deadline; `confirmed` informational, `xargs -I` memory (M2) fails closed at the module budget.

## Standards checks

- Tests first: no red run was reproduced; the gaps are M3.
- Imports at top: clean, READ (`host.py`, the test file and the Rust modules).
- Comments at most two lines and no spec numbers in code: clean, EXECUTED by a scan of the new modules (the only three-line runs are section banners).
- No assertion on elapsed time: clean, READ.
- `ruff check` and `ruff format --check` on the touched Python: clean, EXECUTED; `ty` not run.

## Disposition

Awaits the author.

## Verdict

Does not land yet: H1 and H2 give a wrong answer for a pipeline of waits (a sleep cut short by a sibling stage's timeout, and stages that sleep in series until the deadline ends the line), and M1 to M3 need an answer; the rest of the table matches the oracle on every form probed.
