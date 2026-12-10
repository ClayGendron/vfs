# The defects a structural reading confirmed in the shell are fixed before the pull request is ready

Built on the work branch through `6e1061fa` (checked originally at `012583df`), awaiting a fresh review and CI on pull request 127. [The second structural reading](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md) of the shell of 0.1.0 claimed twelve defects by reading; each was run or read, and all nine confirmed defects below are fixed test-first on the branch.

## The outcome wanted

Each confirmed defect has a test that failed before its fix and passes after, the fix has been read by a fresh review, CI is green on the head, and the pull request is marked ready.

## Builds on

- [The scope spec of the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) and its reviews.
- [A bash builtin refuses an option it does not know and reads its flags as bash does](../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md), built: its shared `options()` reader is where item 1 lived.
- [A failure's hint and its place are true for the line that failed](../2026-12-09-a-failures-hint-and-its-place-are-true-for-the-line-that-failed/spec.md), a draft: item 5 is beside it.

## What the code does today

| # | Fact | How it is known | State |
|---|---|---|---|
| 1 | `--` did not end the options of `mapfile`, `unset`, `shopt`, `command` and `wait`: the shared reader stripped `--`, and each of the five joined the operands back onto the flags and read option words again. `x=1; f(){ :; }; unset -- -f x; echo ${x-unset}` printed `1`; `command -- -v ls` printed `ls`; `shopt -- -s extglob` exited 0. | EXECUTED on the vfs host at `39bc44e7`; bash 5.2 gives `unset`, `-v: command not found` and 127, and `invalid shell option name` and 1 | Fixed on the branch: each of the five reads its flags and its operands apart, and `wait` refuses a word that is no pid or job. `crates/vfs-shell/tests/double_dash.rs` holds five tests. Built test-first; awaiting review. |
| 2 | `grep -r -m` or `-A` with a count of 5,000 digits raised `ValueError` out of `run_line`: `_count` in `src/vfs/shell/served.py` converted a digit string of any length. | EXECUTED | Fixed at `39bc44e7`; `test_a_count_of_more_digits_than_an_integer_converts_is_read_without_an_error` in `tests/shell/test_search_bounds.py`, seen failing first. Awaiting review. |
| 3 | `FileReader::refill` in `crates/vfs-shell/src/machine/files.rs` read any reply but `Reply::Data` as an end of file (`_ => (Vec::new(), true)`), so a mid-read error or conflict exited 0 with truncated output. | EXECUTED on both hosts | Fixed at `086df0f9`: `FileReader::refill` returns `Err(error)` on `Reply::Error` and propagates mid-read errors to every reader. Tests added in `crates/vfs-shell/src/machine/files.rs` and `tests/shell/test_host.py`, seen failing first. |
| 4 | In `FileReader::refill`, `hub.release(this.chunk.len())` ran before `hub.charge(bytes.len())?`, so a failed charge double-released the old chunk on drop. | EXECUTED in Rust unit test | Fixed at `086df0f9`: `refill` charges the incoming chunk before releasing the previous chunk, leaving `hub.memory` exact on OOM. Unit test in `crates/vfs-shell/src/machine/files.rs`, seen failing first. |
| 5 | `MemoryHost.read_chunk` (`crates/vfs-shell/src/host/memory.rs`) was set by `crates/vfs-shell/tests/laws.rs` and read by nothing, leaving the chunk-boundary law untested. | EXECUTED in `laws.rs` | Fixed at `086df0f9`: `MemoryHost` caps each `Reply::Data` at `read_chunk`, and `laws.rs` exercises multi-chunk reads for real. |
| 6 | The manuals of `cp` and `mv` said `-f, --force, -i, --interactive` had no effect, `find` omitted `-iwholename`, and `date` omitted `%P` and `%r`. | EXECUTED | Fixed at `b1525734` (and option lists unified under Layer-0 `CommandSpec` in `64e30c5a`): `cp`/`mv` document `-i` prompting and `-f`, `find` documents `-iwholename`, `date` documents `%P`, `%q`, `%r`, and `crates/vfs-shell/tests/manuals.rs` checks every predicate and conversion. |
| 7 | A refused or unknown program named as the child of `timeout`, `env` or `xargs` never reached the host because `crates/vfs-shell/src/machine/children.rs` checked `sh.programs.contains_key(&name)` first. | EXECUTED | Fixed at `a11cf3fe`: `Child::Refused` propagates host refusal/hint messages and exit status (`126`/`127`) through `timeout`, `env`, and `xargs`, while unknown names keep GNU wording and `127`. Tests in `crates/vfs-shell/tests/standing_programs.rs`. |
| 8 | `PROTOCOL_VERSION` stayed at 19 after adding new extension entry points, allowing a stale native wheel to import without failing. | READ and EXECUTED | Fixed across `12210acb` (20), `26c46590` (21), and `1663bcaf` (22): `PROTOCOL_VERSION` in `crates/vfs-core/src/python.rs` and `EXPECTED_PROTOCOL` in `src/vfs/native.py` advance with every boundary change, pinned in `tests/test_native.py`. |
| 9 | `chmod` computed under hardcoded `const UMASK: u32 = 0o022` instead of `Shell.umask`. | EXECUTED on both hosts | Fixed at `f8e9f929`: `effect_with_umask` reads `Shell.umask`, tested for `umask 0111; chmod +x f` and `umask 000; chmod +w f` in `crates/vfs-shell/tests/chmod.rs`. |

## The problem

Items 1, 2, 6 and 7 were new on the branch and are what a caller types. Items 3, 4, 5 and 9 were older and worse in kind: a truncated read that exited 0, a double-release on OOM, a law that passed without testing, and `chmod` ignoring `umask`. A pull request marked ready with these known would not be ready.

## Decisions

1. **A word after `--` is an operand of every builtin, and a builtin's reader hands back flags and operands apart.** Built for the five. Reason: bash's answer; a caller that cannot join the two cannot read an operand as a flag.
2. **A count typed to the served `grep` is read by its digits before it is converted.** Built.
3. **A host error on a later read is reported as an error on the first read is: the program prints it in its own name and exits non-zero. Memory is charged for the incoming chunk before the previous chunk is released.** Reason: a truncated answer that looks whole is the worst answer a read can give, and releasing before charging causes a double-release on OOM.
4. **The memory host serves at most `read_chunk` bytes a read, and the law runs for real.** If the law then fails, the failure is fixed where small and written as a spec where not.
5. **Each manual says what its program does**: `cp -i` and `mv -i` prompt, `-f` is said as it acts, `find -iwholename` and `date %P` and `%r` are listed. Where a small honest check exists (every predicate `find` serves is in its manual, every conversion `date` serves is in its manual) it is added to `crates/vfs-shell/tests/manuals.rs`; no checker of prose is built.
6. **A child name goes to the host as a name typed alone does.** A name the host refuses with a reason prints that reason and exits with the host's status (`126` for refused programs such as `curl`, `127` for known-absent tools such as `git` and `rg`); a name nobody knows keeps GNU's words and `127`.
7. **The protocol number advances on both sides with each boundary change, with the test that pins it.**
8. **`chmod` reads `Shell.umask` instead of a hardcoded `0o022`.** Reason: `umask` is a working builtin that mutates `Shell.umask`, and POSIX symbolic `chmod` without a `who` prefix masks by the active process umask.

## How the work was left

All nine confirmed defects are built test-first on the branch (`086df0f9` through `6e1061fa`), alongside the five structural refactors (`12210acb`, `8347a742`, `26c46590`, `1663bcaf`, `1bc9ebd0`, `64e30c5a`, `2973c53b`, `6e1061fa`). Remaining work before marking pull request 127 ready is a fresh review of the branch and green CI on the pushed head.

## Tests

- Item 3 and 4: Rust tests in `crates/vfs-shell/src/machine/files.rs` (mid-read error propagation and OOM charge-before-release) and Python conflict tests in `tests/shell/test_host.py`.
- Item 5: `crates/vfs-shell/tests/laws.rs` runs multi-chunk reads against `MemoryHost.read_chunk`.
- Item 6: `crates/vfs-shell/tests/manuals.rs` verifies `cp`/`mv` wording, `find` predicates, `date` conversions, and generated `CommandSpec` options.
- Item 7: `crates/vfs-shell/tests/standing_programs.rs` verifies `timeout`, `env`, and `xargs` refusal/hint propagation (`126`/`127`) and unknown-name fallback (`127`).
- Item 8: `tests/test_native.py` pins `PROTOCOL_VERSION == EXPECTED_PROTOCOL == 22` and the shell native binding surface.
- Item 9: `crates/vfs-shell/tests/chmod.rs` verifies `umask 0111; chmod +x f` and `umask 000; chmod +w f`.

## Scope

In: `crates/vfs-shell/src/machine/{files,children,builtins}.rs`, `crates/vfs-shell/src/host/memory.rs`, `crates/vfs-shell/src/manuals/{files,search,system}.rs`, `crates/vfs-shell/src/programs/modes.rs`, `crates/vfs-core/src/python.rs`, `src/vfs/native.py`, their tests. The structural moves and unverified claims are specified in their own specs and land on this same branch before pull request 127 is ready.

## One line

All nine confirmed defects are fixed test-first on pull request 127 alongside the structural specs, awaiting review and CI.
