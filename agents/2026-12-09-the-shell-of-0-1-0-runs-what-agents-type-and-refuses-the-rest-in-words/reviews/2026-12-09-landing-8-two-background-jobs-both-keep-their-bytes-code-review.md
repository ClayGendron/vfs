# Code review: landing 8, two background jobs that each write a file both keep their bytes

Reviewed on 2026-12-09: `git diff d5f35dbd..83b58f9c` on `wt/bg-write`, three commits (`88836071` tests and corpus cases, `3f035de9` the fix, `83b58f9c` the spec), against `agents/2026-12-09-two-background-jobs-that-each-write-a-file-both-keep-their-bytes/spec.md`, the scope spec of this directory and `AGENTS.md`. Time box 35 minutes, 10:02 to 10:37 New York time; the review was written at 10:15 with every lens run, both mutants executed and every finding put through a refutation attempt. EXECUTED means run here; READ means read in the file cited; INFERRED means reasoning only.

## Verdict

Does not land yet: the code is correct on every probe run, but the half of the fix that stops the loss reachable through a read of the file (the `Landed` wait) is pinned by no test; removing it keeps all seven counted tests and the corpus green while a line loses its bytes. One counted test closes it.

## Findings

### High: the in-flight wait survives its mutant, and its absence loses bytes (EXECUTED)

Replacing `Landed(Rc::clone(writer)).await;` at `crates/vfs-shell/src/machine/files.rs:223` with `let _ = Landed(Rc::clone(writer));` leaves `cargo test --release -p vfs-shell --test background_writes` at 7 passed. Under that mutant, `echo x > f & test -e g; cat f; wait; cat f` on the memory host prints nothing and leaves `f` empty with two `Write` requests (the job's truncating write of `x`, then the reader's `sync_path` sending the still-pending truncation again with no bytes); `echo x > f & echo y > g & test -e h; cat f g; wait; cat f g` prints `y`, `y` with `f` empty. With the code as committed both lines keep their bytes: `x`, `x` with one write, and `x`, `y`, `x`, `y` with one write per file. bash 5.3.15 prints `cat: f: No such file or directory` then `x` for the first line, so the committed answer is one bash can give and the mutant's is not. The seven tests do not reach this path because in each of them every flush of a first-open writer comes from the shell that opened it, and decision 2 alone stops the other shells flushing it; only a reader of the same path (decision 3) reaches a writer whose first flush is in flight. Smallest fix: add to `crates/vfs-shell/tests/background_writes.rs` a test running `echo x > f & test -e g; cat f; wait; cat f` that asserts `/w/f` holds `x\n`, one `Write` request for `/w/f` with no `data: []`, and the second `cat` printing `x`; seen failing under the mutant above.

### Medium: decision 2 survives its mutant (EXECUTED)

Reverting `crates/vfs-shell/src/machine/exec.rs:2216` to `files::dirty_writers(&sh.hub, None)` (every shell flushes every dirty writer again) while keeping the `Landed` wait leaves all seven counted tests and the corpus test green: the wait alone makes the second flush of a writer a no-op, so no test can tell the two halves apart, and none pins "never touches a file another job opened". Whether decision 2 changes anything a caller sees was not established inside the box; INFERRED, its effect is on when and in how many requests a job's buffered bytes are sent (another job's end would send them early, as an extra `Write`), not on what the file holds. Closed by a counted test whose `Write` count differs under the revert (for example a job holding unflushed bytes in a group redirection while a sibling job ends), or by a Disposition line stating that decision 2 is hygiene with no caller-visible effect and the spec's "each failed before the fix" claim is about the pair together.

### Low: `dirty_writers`'s `None` arm is dead (READ)

`crates/vfs-shell/src/machine/files.rs:317`: after this change the only caller is `sync_path` (`crates/vfs-shell/src/machine/exec.rs`), always with `Some(path)`; the `None` arm, "for any path when `path` is `None`", has no caller, which `AGENTS.md` lists as dead code and speculative generality. Fix text: take `path: &str`, drop `is_none_or`, and pass `path` from `sync_path`; the doc line becomes "The writers holding bytes for `path`, or for a path under it."

### Note: the refusal names the absolute path (EXECUTED, not this change)

With the host refusing the first write of `/w/f`, `echo x > f & wait $!; echo s=$?` says `bash: line 1: /w/f: Permission denied` where bash says `f`; the foreground `echo x > f` says the same at this base, so it predates this landing.

### Note: `cat` of its own output file (EXECUTED, not this change)

`{ echo a; cat f; echo b; } > f` (foreground or as a job) leaves `a`, `a`, `b` where GNU cat says `cat: f: input file is output file` and the file holds `a`, `b`; the foreground line does the same at this base.

## Contract checks that held

Every probe below ran on the memory host, with replies in order and reversed, at `83b58f9c` (EXECUTED).

- Eight background writers to eight files: each holds its digit. Eight background appenders (`>>`) to one file: all eight lines kept, eight writes.
- Two background writers of 200,000 bytes each (above the write chunk), to two files and appending to one file: 200,000 bytes per file, and 400,000 in the shared file.
- `{ echo a; echo b; } > f & { echo c; echo d; } >> f & wait`: all four lines kept. `{ echo 1 & echo 2 & wait; } > f`: both lines kept, the writer inherited through the jobs' descriptors and flushed by each in turn, matching bash.
- A writer opened by a function called in a background job (`fn 1 & fn 2 & wait`) is owned and flushed by that job: both files whole.
- `( echo a > f & ); wait; cat f` and `x=$(echo a > f & echo b > g &)`: bytes written when the subshell and the substitution end.
- A pipeline of three stages each redirecting to a file: all three whole.
- A reader racing an in-flight first flush (`test -e g; cat f`): the reader waits for the reply and reads `x`; with a refused first write, the reader waits, sees the file absent, and the refusal is said once.
- `Landed` (READ, `crates/vfs-shell/src/machine/files.rs`): `in_flight` is set and the buffer taken in the same synchronous borrow after the wait, so two waiters cannot both send; it is cleared before the `?` on the host call, so a `Fatal` reply clears it, and a `Reply::Error` path clears it before marking the writer failed. The wait sends no request and spends no verb call. A flush abandoned mid-call is possible only when its future is dropped, which happens only on a latched fatal stop or a cancel; the machine's run loop ends the line on either before polling again (READ, `crates/vfs-shell/src/machine/mod.rs`), so no line waits forever. Budgets of 1 to 5 verb calls on a two-job line end it with 137 and no hang (EXECUTED).
- Ownership by prefix (READ): `owner.starts_with(task)` compares `u32` elements, so task `[0, 10]` is not under `[0, 1]`; every job, stage and substitution is a `fork` with a fresh child index, and the line's shell `[0]` owns every writer, so the line's end still flushes all. A shell ends only after its jobs are drained (`drain_jobs` in `run_top` and `exec_list`), so a job's bytes are in the file when `wait` returns.
- The four corpus cases match bash 5.3.15 in `debian:pinned` (EXECUTED), and `cargo test --release -p vfs-shell --test corpus` passes.
- `AGENTS.md`: new comments are at most two lines, no spec numbers in code or docstrings, imports at the top, no elapsed-time assertion; the tests count `Write` requests.

## Security lens (guidance mode)

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundary touched: a line's text (lower trust) choosing when and how often `Write` requests reach the host (sink), guarded by the verb budget. Blocks read: Resource and file handling, Business logic. Records: `rejected`, unbounded requests or waits, because the wait spends no verb call and each flush sends at most the bytes held, once; `rejected`, a job writing a file another job opened outside its permission, because every write still goes through the host, which judges each `Write` itself.

## What ran and what was not reached

Ran: `background_writes` (7 passed) and `corpus` (2 passed) in release; a throwaway probe test (deleted) over about thirty lines; the two mutants above, each restored from a backup and the tree confirmed clean; the four corpus scripts and three probe lines in `debian:pinned`. Not reached: the Python host (`vfs.AsyncVirtualFileSystem().cli`), a host that answers replies across several steps out of order beyond `reverse_replies`, and a caller-visible effect of decision 2.

## Disposition

- High, the in-flight wait unpinned: fixed in `51ceae8b`. `crates/vfs-shell/tests/background_writes.rs` gains `a_reader_of_a_file_whose_first_write_is_in_flight_waits_and_sends_no_second_write` (`echo x > f & test -e g; cat f; wait; cat f`) and `a_reader_of_two_files_whose_writes_are_in_flight_reads_each_once_written` (the two-file form). Each asserts the file's bytes, one `Write` per path with bytes, and the second `cat`'s output. Under the mutant `let _ = Landed(Rc::clone(writer));` both fail with `f` empty and the other eight pass; the file was restored from a backup copy and checked clean against git (EXECUTED).
- Medium, decision 2 unpinned: fixed in `a698923e`. `a_job_that_ends_sends_no_bytes_another_job_holds` runs `{ echo a; test -e z; echo b; } > f & test -e y & wait` and asserts `f` holds `a` and `b` in two `Write` requests, the opening's and the group's end. Under the revert of `flush_all` to every dirty writer it fails with three requests, the sibling's end sending the group's held line early, and the other nine pass; restored from a backup copy (EXECUTED). Decision 2's effect is on when and in how many requests a job's bytes are sent, not on what a file holds; the spec now says so, and its claim that each test failed before the fix is restated as holding for the two halves together.
- Low, the dead `None` arm: fixed in `55452e30`. `files::dirty_writers` takes `path: &str`, its doc line reads "The writers holding bytes for `path`, or for a path under it.", and `sync_path` passes the path.
- The two notes predate this landing and are listed in the spec's "Left as it is"; no code changes for them.
- After the fixes: `cargo test --release -p vfs-shell --test background_writes --test corpus --test laws` passes (10, 2 and 31 tests), with clippy and `cargo fmt --check` clean on the shell crates.
