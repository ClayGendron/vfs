# The defects a structural reading confirmed in the shell are fixed before the pull request is ready

A draft, written on 2026-12-09. It is not reviewed. Two of its nine items are built on the work branch and the rest are not. It was checked against the work branch at `012583df`. [The second structural reading](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md) of the shell of 0.1.0 claimed twelve defects by reading; each was run or read, and the ones below are those confirmed. The pull request of the shell, number 127, is a draft until they land with a review.

## The outcome wanted

Each confirmed defect has a test that failed before its fix and passes after, the fix has been read by a fresh review, CI is green on the head, and the pull request is marked ready.

## Builds on

- [The scope spec of the shell of 0.1.0](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) and its reviews.
- [A bash builtin refuses an option it does not know and reads its flags as bash does](../2026-12-09-a-bash-builtin-refuses-an-option-it-does-not-know-and-reads-its-flags-as-bash-does/spec.md), built: its shared `options()` reader is where item 1 lived.
- [A failure's hint and its place are true for the line that failed](../2026-12-09-a-failures-hint-and-its-place-are-true-for-the-line-that-failed/spec.md), a draft: item 5 is beside it.

## What the code does today

| # | Fact | How it is known | State |
|---|---|---|---|
| 1 | `--` did not end the options of `mapfile`, `unset`, `shopt`, `command` and `wait`: the shared reader stripped `--`, and each of the five joined the operands back onto the flags and read option words again. `x=1; f(){ :; }; unset -- -f x; echo ${x-unset}` printed `1`; `command -- -v ls` printed `ls`; `shopt -- -s extglob` exited 0. | EXECUTED on the vfs host at `39bc44e7`; bash 5.2 gives `unset`, `-v: command not found` and 127, and `invalid shell option name` and 1 | Fixed on the branch: each of the five reads its flags and its operands apart, and `wait` refuses a word that is no pid or job. `crates/vfs-shell/tests/double_dash.rs` holds five tests. The fix was built test-first and has had no review. |
| 2 | `grep -r -m` or `-A` with a count of 5,000 digits raised `ValueError` out of `run_line`: `_count` in `src/vfs/shell/served.py` converted a digit string of any length. | EXECUTED | Fixed at `39bc44e7`; `test_a_count_of_more_digits_than_an_integer_converts_is_read_without_an_error` in `tests/shell/test_search_bounds.py`, seen failing first. No review. |
| 3 | `FileReader::refill` in `crates/vfs-shell/src/machine/files.rs` (about line 129) reads any reply but `Reply::Data` as an end of file: `_ => (Vec::new(), true)`. The vfs host answers a later read of a file that changed while it was open with `error, invalid` and keeps a conflict fact (`src/vfs/shell/host.py`, `_read`). So the program prints what it had and exits 0. On `dev` before this branch. | READ; not run | Open |
| 4 | In the same function `hub.release(this.chunk.len())` runs before `hub.charge(bytes.len())?`. If the charge fails, the old chunk is still held and has been released once, and is released again when the reader drops. | READ by the second reading; not checked | Open, to check |
| 5 | `MemoryHost.read_chunk` (`crates/vfs-shell/src/host/memory.rs:69`) is set by `crates/vfs-shell/tests/laws.rs:84` and read by nothing. The law that a read does not depend on where a chunk ends tests nothing. On `dev` before this branch. | READ: the name occurs three times in the crate | Open |
| 6 | The manuals of `cp` and `mv` (`crates/vfs-shell/src/manuals/files.rs`, about lines 56 and 186) say `-f, --force, -i, --interactive` are "accepted and has no effect". `cp -i` prompts and refuses on no answer. The manual of `find` (`manuals/search.rs`) omits `-iwholename`, which is served. The manual of `date` (`manuals/system.rs`) omits `%P` and `%r`, which are served. | EXECUTED: `echo n \| cp -i a b` prints `cp: overwrite 'b'?` and exits 1; `find --help` has no `iwholename` and `find /t -iwholename '*A.TXT'` finds the file; `date --help` has neither conversion | Open |
| 7 | A refused or unknown program named as the child of `timeout`, `env` or `xargs` never reaches the host: `crates/vfs-shell/src/machine/children.rs` (about line 48) checks `sh.programs.contains_key(&name)` first. `curl x` prints `bash: line 1: curl: network access is not available inside vfs; read a file with cat, or find one with grep or search` and exits 126; `timeout 5 curl x` prints `timeout: failed to run command ‘curl’: No such file or directory` and exits 127; `env git status` and `echo a \| xargs rg` the same. | EXECUTED | Open |
| 8 | `PROTOCOL_VERSION` is 19 in `crates/vfs-core/src/python.rs:35` and `EXPECTED_PROTOCOL` in `src/vfs/native.py`, though this branch added `shell_manual` and `shell_version` to the extension. The number exists so that a stale extension refuses to import; a stale extension was met during this work and ran old Rust under new Python without a word. | READ | Open |
| 9 | `chmod` computes under `const UMASK: u32 = 0o022` (`crates/vfs-shell/src/programs/modes.rs:36`) while the shell has a working `umask` builtin (`Shell.umask`). Testing `umask 000; chmod +w f` on the vfs host showed no effect only because vfs stores the execute bit and not write bits; `umask 0111; chmod +x f` reproduces the bug because `chmod` ignores `Shell.umask` and sets execute anyway. | READ; reproducer derived from `modes.rs:36` and vfs mode semantics | Open |

## The problem

Items 1, 2, 6 and 7 are new on the branch and are what a caller types. Items 3, 4, 5 and 9 are older and worse in kind: a truncated read that exits 0, a double-release on OOM, a law that passes without testing, and `chmod` ignoring `umask`. A pull request marked ready with these known is not ready.

## Decisions

1. **A word after `--` is an operand of every builtin, and a builtin's reader hands back flags and operands apart.** Built for the five. Reason: bash's answer; a caller that cannot join the two cannot read an operand as a flag.
2. **A count typed to the served `grep` is read by its digits before it is converted.** Built.
3. **A host error on a later read is reported as an error on the first read is: the program prints it in its own name and exits non-zero. Memory is charged for the incoming chunk before the previous chunk is released.** Reason: a truncated answer that looks whole is the worst answer a read can give, and releasing before charging causes a double-release on OOM.
4. **The memory host serves at most `read_chunk` bytes a read, and the law runs for real.** If the law then fails, the failure is fixed where small and written as a spec where not.
5. **Each manual says what its program does**: `cp -i` and `mv -i` prompt, `-f` is said as it acts, `find -iwholename` and `date %P` and `%r` are listed. Where a small honest check exists (every predicate `find` serves is in its manual, every conversion `date` serves is in its manual) it is added to `crates/vfs-shell/tests/manuals.rs`; no checker of prose is built.
6. **A child name goes to the host as a name typed alone does.** A name the host refuses with a reason prints that reason and exits with the host's status (`126` for refused programs such as `curl`, `127` for known-absent tools such as `git` and `rg`); a name nobody knows keeps GNU's words and `127`.
7. **The protocol number moves to 20 on both sides, with the test that pins it.**
8. **`chmod` reads `prog.sh.umask` instead of a hardcoded `0o022`.** Reason: `umask` is a working builtin that mutates `Shell.umask`, and POSIX symbolic `chmod` without a `who` prefix masks by the active process umask.

## How the work was left

The work stopped on 2026-12-09 with items 1 and 2 on the branch and items 3 to 9 not started. Item 1 was committed with its five tests passing; the whole Rust suite, clippy and rustfmt with item 1 applied are run by the pull request's CI on the head that carries it, and that result is the one to read. Nothing from items 3 to 9 exists anywhere.

What a build of the rest needs to know:

- The oracle for a builtin's behaviour is bash; the corpus's pinned image is bash 5.3.15 with GNU coreutils 9.12, run through Docker (`tests/shell/README.md`). A new corpus case is recorded by `scripts/shell_record.py` and never written by hand.
- After a Rust edit a Python test sees the change only once the extension is rebuilt: `uv sync --all-extras --group dev --reinstall-package vfs-py`. Item 8 changes both sides and is done last, with the final rebuild.
- `python3 scripts/shell_page_counts.py --fix` keeps the counts on `documentation/reference/shell.md` true, and the corpus test fails when a listed known failure starts to pass or an unlisted case fails.
- The Rust gates: `cargo test --release -p vfs-shell -p vfs-shell-wasm`, `cargo clippy -q -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings`, `cargo fmt -p vfs-shell -p vfs-shell-wasm --check`. The debug build of the corpus test overflows its stack; pass `--release`.
- Items 1 and 2 still need the fresh review every change gets before `dev`.

## Tests

- Item 3 and 4: a Rust test in which the memory host fails a later read of a file (`cat` prints the error and exits non-zero) and a Rust test where `charge` fails on refill (no double-release underflow); a Python test in which a file changes between two reads of one open.
- Item 5: the law in `laws.rs` fails when a program's output is made to depend on the chunk size.
- Item 6: the manual tests, and the two added checks.
- Item 7: `timeout 5 curl x` prints the host's refusal and exits 126; `env git status` and `echo a | xargs rg` print the host's hint and exit 127; `timeout 5 nosuchprog` keeps GNU's words and 127.
- Item 8: the test that pins the number.
- Item 9: `umask 0111; chmod +x f` does not set the execute bit on either host, and `umask 000; chmod +w f` on the memory host matches GNU.

## Scope

In: `crates/vfs-shell/src/machine/{files,children,builtins}.rs`, `crates/vfs-shell/src/host/memory.rs`, `crates/vfs-shell/src/manuals/{files,search,system}.rs`, `crates/vfs-shell/src/programs/modes.rs`, `crates/vfs-core/src/python.rs`, `src/vfs/native.py`, their tests. The structural moves and unverified claims are specified in their own specs and land on this same branch before pull request 127 is ready.

## One line

Nine confirmed defects, two fixed and unreviewed, seven open; all nine land on pull request 127 together with the structural specs.
