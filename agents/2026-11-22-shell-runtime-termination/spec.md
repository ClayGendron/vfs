# A shell line has one admission budget and one terminal outcome

Draft implementation contract from the November 22, 2026 review of `cbda2721`, cut on 2026-12-09 to what landing 3 of the 0.1.0 shell builds.

Status on 2026-12-09: built on the branch `wt/termination` from `0f5a92e2`. Built: the deadline bounds the queue, each slice, each verb and each request of a batch (decision 1); a fatal stop in a background job ends the whole line (decision 2); `fuel` and the count options are validated (decision 4); a deadline at startup is `timeout` 124 (part of decision 5); the `slice` limit takes effect beside the fuel probe (part of decision 5); a child forked while the runtime starts makes its own, and a child never steps its parent's machine (most of decision 6). Not built: the native control token for a cancel during construction, the drain for an uncooperative router, native buffer accounting (decision 3), PID-gated disposal of inherited machines (the rest of decision 6), and the wire decoder's exactness in the [wire spec](../2026-11-22-shell-wire-and-instance-lifecycle/spec.md). The section "Left for a later landing" lists each with what it needs.

Verified against `dev` at `5a823ea` and amended on 2026-11-22 (`agents/2026-11-22-shell-review/reviews/verification.md`). Every problem reproduced. The design stands, with two notes. The `search -n` limit moved to `src/vfs/shell/programs.py` with the served verbs: 0, a word, -1 and a non-ASCII digit are already usage errors, and the open cases are a value past the verb's maximum, which is dispatched, and a 5000-digit value, which raises `ValueError` out of `run_line`. The drain for an uncooperative router serves a custom Python `Router` handed to the public `run_line`, not a third-party Wasm host, so it stays. Two findings beyond the draft: the `slice` limit has no effect in the product, because the wasm build replaces the operation counter with its probe, and a fork during cold initialization hangs the child on the `RUNTIME` cell, which the ticker's PID check does not cover.

Re-probed on 2026-12-09 against `0f5a92e2`, each as a failing test before its fix: a verb that never returns held the line past a 50 ms deadline until the test run was killed at 600 seconds; a deadline already past still constructed the machine and ran the line; the first request of a batch that passed the deadline was followed by the rest; `run_line(fuel=-1)`, `fuel=2**64`, `fuel=10**30` raised `OverflowError`, `fuel=1.5` and `fuel="10"` raised `TypeError`, and `fuel=True` ran as 1; a start past its deadline raised `ValueError("internal", ...)`, exit 2; a background `while :; do :; done &` that spent `loop_iterations` let `wait; echo after > f` write `f` and the line end 0; and a slice of 1 never yielded under the probe.

## The outcome wanted

A line can be refused before guest construction, expire while queued or waiting for storage, or finish normally. Every caller sees the stop that actually occurred.

## Builds on

Own the Python driver and native construction/step boundary, the Wasmtime epoch callback, worker lifecycle, and shared fatal state in machine/exec.rs and machine/io.rs. Preserve AsyncVirtualFileSystem, session and sync facade result semantics. Build atop current Deadline and offload APIs. The proposed verb-count budget and pool isolation in the existing November 21 budget spec are independent future work. This spec applies to the currently shared pool.

Decided 2026-12-09: the wire spec is not a prerequisite of the deadline work. The deadline needs no change to the wire, and the wire's integer exactness concerns `limits` values a caller already validates in Python. The wire spec stays on its own and is not built in this landing.

## Design

```mermaid
flowchart TD
    A["Admission"]
    B["Queued"]
    C["Guest step"]
    D["VFS verb"]
    E["Terminal state"]
    A --> B
    B --> C
    B -->|deadline| E
    C --> D
    D -->|reply| C
    D -->|cancel or timeout| E
    C --> E
```

## The problem

- Python snapshots the remaining duration before queueing construction. Rust adds it to a later clock reading after input conversion. During execution, a VFS verb can remain suspended beyond the deadline because Python awaits the verb without a timeout. Pending requests from a batch can also begin after expiry. A Wasm epoch check only runs when the guest is executing.
- The Python binding copies stdin and formats a complete wire document before entering the Wasm guest. Serialization and conversion can hold the GIL while unrelated callers wait.
- The background scheduler converts a fatal interpreter condition into an ordinary job status and drops the flush result. The foreground can continue and the enclosing call can report success after an interpreter-level limit is spent. The separate Wasm fuel and memory limits still apply.

## The cut, in priority order

1. The deadline bounds awaited verbs and queued work. Built.
2. A fatal stop ends every job. Built.
3. Argument validation: `fuel`, and the count options of `search`, `glob` and `traverse`. Built.
4. Fork safety. Built, but for PID-gated disposal.
5. The rest: startup stop reasons (the deadline built, a cancel at startup not), the effective `slice` (built), native buffer accounting (not built).

## Decisions

### 1. The deadline bounds the whole call. Built.

As built on 2026-12-09, in `src/vfs/shell/host.py`. The deadline stays one absolute `Deadline` from `run_line`'s entry. A deadline already past refuses the line before any hop: `timeout`, status 124, nothing constructed, empty statuses. The machine is made on a worker that cuts `deadline.remaining()` as it starts, so a queue wait shortens the budget and never extends it, and Rust converts that once to an `Instant`. A start that finds the instant already past raises `ValueError("timeout", "Deadline", 0, 0)` before any instance is made, and the driver answers it as the same 124. Each hop and each verb is awaited through one helper, `_within`: it checks the deadline before it begins, and awaits under `asyncio.timeout` with the time left. When the time runs out, the timeout cancels the line's task, the verb settles under the storage cancellation protocol, and the line ends `timeout` 124 with the output, statuses and evidence gathered so far. `_Host.draw`, which every counted request and every verb a program of the host calls passes through, checks the deadline too, so a request of a batch or a program's second verb is never begun after expiry. A `TimeoutError` a verb raises itself passes through unchanged. An external cancel of the call still cancels the machine and re-raises the caller's `CancelledError`, which takes precedence over the deadline because it reaches the task first.

Decided 2026-12-09: a verb that returns after the deadline is not checked again on return. The next thing the line does is a slice or a request, and each is checked before it begins, so the line still ends 124 and its reply is never given to the machine. A final slice that ends the line inside the deadline ends it with its own status.

Decided 2026-12-09: a cancel during construction is not carried by a native control token. A constructor still in the queue is never run, since cancelling the asyncio wrapper cancels the pool future. One already running parses its source and makes its instance, which is bounded by the `source_bytes` and parse budgets and by the deadline's own epoch check, and the machine is then dropped. The token is left for a later landing.

Not built: the drain for an uncooperative custom `Router` whose verb ignores cancellation. `asyncio.timeout` cannot end such an await; it ends when the verb returns, and the line then reports 124.

### 2. A published VM/host fatal stop is line-wide, first observed wins. Built.

As built on 2026-12-09, in `crates/vfs-shell/src/machine/exec.rs` and `mod.rs`. A background job that ends on a fatal stop (a budget, a cancel, a fault) latches it in the hub's shared `fatal`, first seen kept, and releases its descriptors without the final flush. Every host call and checkpoint already refuses once `fatal` is set, and the machine's run loop now checks it after each poll of the root, so a foreground that never asks the host again still ends with the job's stop and its status. Output and pipeline statuses gathered before the stop are kept. A write a job made before the stop stays made. A job that ends on its own status leaves the line running, as before.

Not built: settlement of an in-flight mutation through the storage cancellation protocol beyond what decision 1 gives; the machine sends no request after the stop, so nothing more is dispatched.

### 3. Bound shell-owned native buffers separately from the guest's hard memory ceiling. Not built.

Use the configured memory_bytes value for the per-line total of live copied host payloads and wire workspaces, excluding caller-owned source objects, process-wide compiled code and allocator overhead. Charge actual requested capacity before allocation, release at ownership transfer/drop, and account for overlapping payload and serialization buffers. Retain the distinct source_bytes limit on raw UTF-8 source. Preflight length/overflow on borrowed Python data before extracting Vec or formatting JSON/base64; cap an encoded document by the remaining host budget. Scan Unicode without constructing an unbounded temporary UTF-8 copy. Move encoding, decoding and Wasmtime calls outside the GIL; acquire it only for bounded Python extraction and result construction. Count duplicate buffers while both exist. Reject parse source-length exhaustion at status 2; failure of the independent host or module memory budget is budget_exhausted/137. A trusted explicit larger limit changes the per-line allowance. Bound page sizes and replies before materializing them under the file-read spec.

### 4. Validate fuel and count options. Built.

As built on 2026-12-09. `run_line` refuses a `fuel` that is not `None` and not a plain integer from 0 to 2^64−1, a bool included, as `invalid` with status 2 before any hop. The count options of `search -n`, `glob -n`, `traverse -n` and `traverse -d` are read by `_count` in `src/vfs/shell/programs.py`: an ASCII decimal word, its leading zeros stripped, is a count when it has at most ten significant digits and is at most `INT_CEILING` (2^31−1, the verbs' maximum in `src/vfs/params.py`); any other word is a usage error, status 2, and the verb is not called. No large integer is built from a long word.

Decided 2026-12-09: the same ceiling applies to `glob -n`, `traverse -n` and `traverse -d`, since each verb's parameter has the same maximum.

### 5. Typed startup causes and an effective slice. Partly built.

Built 2026-12-09: a deadline at startup is `timeout` 124, as during a step. The `slice` limit takes effect in the product: a checkpoint yields when the machine's own operation count or the host's fuel probe says the slice is spent, whichever is first (`crates/vfs-shell/src/machine/io.rs`). A slice of 0 still makes one unit of progress before it yields.

Decided 2026-12-09: fuel spent at startup keeps status 2 with `budget_exhausted`, as `documentation/reference/shell.md` documents for every budget spent before a line starts, and as `tests/shell/test_budgets.py` pins. A line that never started changed nothing, and status 2 says so. This overrides the draft's 137 for that one case.

Not built: an external machine cancel at startup (no cancel handle exists before the machine does), and carrying runtime stops across a distinct internal exception with measured fuel.

### 6. A supported Unix child must start a fresh pool, engine singleton, epoch record, ticker and process-local synchronization. Built, but for PID-gated disposal.

As built on 2026-12-09, in `crates/vfs-core/src/shell_binding.rs`. The runtime lives in a per-process cell, leaked and published by compare and exchange on one atomic pointer, tagged with its process id. A process that finds another process's cell makes and publishes its own without entering the other's `OnceLock` or any lock. If the parent's runtime was whole at the fork, the child's cell reuses its engine and module, which are reference-counted handles; if it was still being made, the child compiles its own on one thread, since the parallel pool the parent started has no threads in the child. Each cell starts its own epoch ticker as it is made, so the ticker's process record and its mutex are gone. A machine records the process that made it, and a step in another process ends `internal` before its mutex is touched; a cancel there only sets a flag no thread of that process reads.

Not built: abandoning inherited machines without running their destructors. Dropping a parent's machine in the child runs wasmtime's store destructor; whether that destructor can wait on a lock a thread of the parent held at the fork is not checked.

Use a PID-tagged native runtime holder with a newly allocated per-process initialization cell published by atomic compare/exchange before any inherited lock can be entered. Initializers that lose the race use the published cell. In the forked child abandon inherited cells without locking, destroying or joining inherited Wasmtime state. The parent retains its own cells and ticker. Inherited machine objects reject step/cancel under a different creator PID before touching their mutex; return the existing internal failure for a stale step and make stale cancel a no-op. Public fs.cli in a child creates a new instance; warm and concurrent parent initialization must not change that contract.

## Cost

Each wait added rides on a multiplier the reference deployment names. The deadline check is one clock read before each slice hop and each request: per verb call, about one read per request, which is a rounding error beside the verb. `asyncio.timeout` arms one loop timer per await and holds no lock and no thread. A forked child pays one module compile on one thread when its parent's runtime was not yet whole at the fork, and none otherwise. A step hop the deadline abandons keeps its pool thread only until the runtime's epoch callback sees the same deadline, within one 10 ms tick; a construction hop the deadline abandons keeps its thread for at most one parse and one instantiation, bounded by the parse budgets, and a queued one is never run. A verb the deadline cancels holds its connection until its storage settles the cancel, as every cancelled verb does; that is the one wait that can run past the deadline, and it is the storage's own. The fatal latch is one field read per poll of the root, inside the guest.

## Interfaces and edge cases

### Queueing, transactions and validation

Expose a private construct/step path that takes the pre-created control token. A queued work item checks it immediately before doing any conversion or starting the engine. If an externally cancelled await abandons a queued constructor, the worker observes the cancelled token when dequeued and releases the slot without constructing an instance. A running constructor can observe the token before encoding, between bounded encoding chunks, before guest start and from the epoch callback. Code compilation that Wasmtime cannot interrupt is shared process setup; it owns no caller data or authority and cannot issue VFS effects.

Follow the [storage cancellation contract](../../documentation/maintainers/cancellation.md) on **external cancellation**. Signal the verb task and await settlement through the existing database cancellation path. A SQLite statement ends and its transaction has rolled back (or a commit already started has completed) before re-raising the identical external exception. Preserve additional external cancellation requests; cleanup must not replace or suppress the caller's exception. Test in-memory SQLite, file SQLite and PostgreSQL with the existing storage cancellation barriers. A shell **deadline** stops dispatch at expiry. Where no storage attempt is in flight, return timeout/124 immediately. Where an attempt is in flight, cancel it and await its storage settlement before exposing the timeout; a database cleanup tail can therefore extend elapsed time beyond the deadline. Distinguish the deadline for starting work from database cleanup completion explicitly in the public reference. On an uncooperative third-party router await that cannot confirm settlement, abandon its return value, register it with the router’s close-time drain, forbid new dispatch by the line, and document the possible committed outcome. A later external cancellation during settlement takes precedence for the Python await. Never run a detached retry.

Use checked envelope sizing before constructing PyO3-owned copies. Validate source_bytes independently, then size quoted UTF-8 source and strings, base64 payload, fixed syntax, collection entries and live return buffers. Count retained capacities including key and metadata slots at the point of allocation; release promptly. A host that receives a custom Router’s already-built oversized object can refuse to copy it, but cannot bound that external router’s private allocation. Document that distinction. With both native and interpreter live budgets set from memory_bytes, each applies separately; the process total can exceed one such allowance. Long-lived allocator/runtime and process-wide concurrency need separate accounting.

For search use the actual search limit from src/vfs/params.py, including its minimum and maximum. The first decimal outside this range is usage 2, with no underlying search call. On CLI budget failures preserve successful preceding pipeline history, never invent an entry for a command that was not started, and retain a precise stop tag (parse budget vs execution budget vs host memory). The Python ShellMachine constructor’s existing four-element ValueError for parse failures stays accepted; carry runtime stops across a distinct internal exception with reason, status and measured fuel, and translate it only at the public run_line boundary.

On a closed/rejected executor, obtain a fresh live pool and submit once under the same deadline. If still rejected return internal/1 without guest work. The shell never uses the generic executor’s inline fallback for native construction or stepping on an event-loop thread. The adapter owning the router keeps a set of unsettled third-party verb tasks. Router close first stops admission, requests cancellation and drains this set before storage shutdown; direct run_line against a third-party Router uses an equivalent externally owned driver or awaits settlement in the call itself if the router supplies no drain owner. For PostgreSQL a transaction that had entered commit can have landed; wait for the database attempt’s own terminal result before reuse of a connection. On SQLite protect cleanup from repeat cancellation as the existing storage helper does. Verify immediate subsequent use of the same storage after external cancel.

Post-fork disposal is PID-gated, including Python deallocation, Rust Drop and interpreter/process teardown. In the child deliberately abandon inherited native objects without running destructors for parent-owned stores, mutexes, threads or engines. Store them behind a process-tagged owner supporting this behavior; a mere PID test inside step is insufficient. The OS reclaims inherited allocations at child exit. Native objects newly created in the child take normal destruction paths. Test child collection of the last inherited wrapper, cold and warm parent initialization, parent reuse, and a new line in the child. Applies to Unix fork on supported CPython hosts; spawn/exec creates ordinary fresh state. This does not add fork support to unrelated rayon operations.

## Left for a later landing

- The native control token (decision 1, "Queueing"): a cancel that reaches a running constructor before guest start.
- The close-time drain for an uncooperative custom `Router`.
- The executor rule: the shell still takes `call_offloaded`'s inline fallback on a shut executor.
- Decision 3, native buffer accounting and encoding outside the GIL.
- The rest of decision 6: inherited machines abandoned without their destructors.
- Startup cancel 130 and the distinct internal exception with measured fuel.
- The engine-specific settlement tests on file SQLite and Postgres with the storage cancellation barriers; the built tests use the in-memory host and counted fakes.

## Acceptance criteria

1. Use deterministic queue, before-dispatch and in-verb barriers, a controllable deadline, and a commit/return seam. Test expiry at each and queued cancellation before machine construction. Assert terminal kind, exit status, completed history and number of later dispatched requests. Release barriers, join workers and check active resource counts. Verify both committed and uncommitted outcomes of a single interrupted write without retries.
2. On tiny configured limits measure bytes reserved before conversion and the number of encoders entered. Use test doubles to verify a queue delay cannot reset the deadline. Compare startup and step classification for equivalent stops. Run zero and ordinary operation/fuel slices and count progress and yields. On Unix use bounded subprocess tests for cold/warm fork, fork alongside initialization and inherited-object rejection. Recheck parent and child independently.

## Regression cases

| Behavior | Check through the normal entry point | Reviewed source |
|---|---|---|
| A shell deadline covers queued work and VFS verbs | Built: `tests/shell/test_host.py`, the tests under "The deadline bounds the whole call". | [src/vfs/shell/host.py L244](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/src/vfs/shell/host.py#L244) |
| The shell checks native request sizes before encoding | Not built. | [crates/vfs-core/src/shell_binding.rs L79](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-core/src/shell_binding.rs#L79) |
| A fatal budget ends every job in a shell line | Built: `crates/vfs-shell/tests/line_wide_stops.rs`. | [machine/exec.rs L219](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/machine/exec.rs#L219) |
| Shell search limits return classified usage errors | Built: rows of `test_a_program_misused_says_why_as_gnu_tools_do` and `test_a_verb_with_no_unix_name_is_one_call_of_its_verb_as_the_caller` in `tests/shell/test_programs.py`. | [src/vfs/shell/host.py L449](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/src/vfs/shell/host.py#L449) |
| Invalid shell fuel returns a classified result | Built: `test_a_fuel_that_is_no_count_is_refused_before_anything_starts` and `test_the_largest_fuel_is_a_count`. | [src/vfs/shell/host.py L237](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/src/vfs/shell/host.py#L237) |
| The shell preserves startup stop reasons | Built for the deadline: `test_a_start_past_its_deadline_is_a_timeout_not_a_fault`. | [crates/vfs-core/src/shell_binding.rs L128](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-core/src/shell_binding.rs#L128) |
| Shell runtime initialization is safe across a supported fork | Built: `test_a_child_forked_while_the_runtime_starts_makes_its_own` (a fresh interpreter that forks while a thread makes the first machine; it hung the child until its alarm before the fix), `test_a_forked_child_never_steps_its_parents_line`, and the existing `test_a_forked_child_ends_a_line_at_its_deadline`. No initialization barrier exists, so the cold case relies on the compile taking far longer than the fork. | [crates/vfs-core/src/shell_binding.rs L280](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-core/src/shell_binding.rs#L280) |
| The Python shell exposes an effective slice setting | Built at the machine: `the_slice_is_kept_beside_a_host_probe_that_never_says_spent` and `a_slice_of_zero_still_makes_progress` in `crates/vfs-shell/tests/line_wide_stops.rs`. Through the host: `test_the_slice_limit_sets_how_often_a_line_hands_back` in `tests/shell/test_host.py`, written after the machine's fix and not seen failing at the host layer. | [src/vfs/shell/host.py L57](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/src/vfs/shell/host.py#L57) |

## Verification

Use the pinned recorder and its environment in [the shell corpus](../../tests/shell/README.md) for observable Bash/GNU behavior. Run the affected crate laws and the release corpus with `cargo test --release -p vfs-shell -p vfs-shell-wasm`. Exercise public-host behavior with `uv run pytest tests/shell` and the PostgreSQL-marked engine cases when a storage contract changes. Record intentional VFS deviations alongside the corpus fixtures. A case moves out of the known-failure list only when its recorded assertions pass.

Decided 2026-12-09: the regression named `deadline_and_external_cancel_settle_at_commit` is built as the tests under "The deadline bounds the whole call" in [tests/shell/test_host.py](../../tests/shell/test_host.py), with the existing `test_a_cancelled_call_cancels_its_line` for the external cancel. [documentation/maintainers/cancellation.md](../../documentation/maintainers/cancellation.md) has a section "A shell line's deadline".
