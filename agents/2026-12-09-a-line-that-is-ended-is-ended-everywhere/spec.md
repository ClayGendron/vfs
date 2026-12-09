# A line that is ended is ended everywhere

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 (landing 3 of [the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) and [its code review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-3-a-line-ends-by-its-deadline-code-review.md)) and is not needed for 0.1.0.

## The outcome wanted

Whatever ends a line (its deadline, a cancel, a budget, a fault), every part of it stops, the line answers one classified status, and nothing it started is left running, on both hosts and on both engines.

## Builds on

- [Shell runtime termination](../2026-11-22-shell-runtime-termination/spec.md), built in part on 2026-12-09; its section "Left for a later landing" lists seven items, each carried here.
- [Shell wire messages decode exactly or not at all](../2026-11-22-shell-wire-and-instance-lifecycle/spec.md), not built; its status line says every decision is still open.

## What the code does today

| Fact | How it is known |
|---|---|
| A cancel that reaches the machine's constructor is not seen by it: the await is cancelled, the constructor runs on, and the caller gets `CancelledError`, not status 130. The native binding has a `Cancelled` end at 130 only for a made machine. | READ, `src/vfs/shell/host.py:455-460`; `crates/vfs-core/src/shell_binding.rs:46`, `:303`, `:629`. |
| `call_offloaded` runs the work inline on the event loop when the executor is shut, so a line's slice can run on the loop. | READ, `src/vfs/offload.py:196-207`. |
| A verb that raises while it is cancelled escapes the line: `_driven` catches `CancelledError`, the verb budget and the deadline, and nothing else, so `machine.cancel()` is not called. | READ, `host.py:473-491`; the landing 3 review, Note 3 (EXECUTED there). |
| A child forked while a parent's machine exists inherits it; disposal by pid is not built. A child never steps its parent's machine. | READ, the termination spec's status line; `shell_binding.rs:286-303`. |
| The native host's buffers are not counted against the line's byte budget, and encoding runs under the GIL. | READ, the termination spec, decision 3, listed as not built. |
| No custom `Router` is drained at close for a line it never answers. | READ, the termination spec's list. |
| The settlement of a verb cancelled by the deadline is tested on the in-memory host and counted fakes, not on file SQLite or Postgres. | READ, the termination spec's list; `tests/shell/test_engines.py` holds no deadline test. |
| `timeout`'s interval bounds its command's waits; its verb calls are bounded by the line's deadline. | READ, `crates/vfs-shell/src/programs/run.rs:23-31`. |

## The problem

A served shell is ended by its caller far more often than by itself: a caller's harness cancels a call it no longer wants. Each gap above is a way for an ended line to keep a thread, a connection or a transaction after the call has returned. At the reference deployment's 20 verb calls a second at peak, a held worker or connection per stray cancel adds up within minutes.

## Decisions

1. **A cancel during construction reaches the native constructor through a control token, and the line answers 130 with `cancelled`.** Reason: the termination spec's decision 1, "Queueing".
2. **The shell never takes the inline fallback: a shut shell pool ends the line `unavailable`, status 1.** Reason: a slice on the event loop stalls every caller.
3. **An exception a verb raises while it is cancelled is kept as the line's `internal` fact, and the machine is cancelled.** Reason: one terminal outcome per line; the review left it for "the spec that makes a verb's own exception a classified answer of the line", which is this one.
4. **A router that does not settle a cancel within one grace is drained at close.** Reason: the termination spec's list.
5. **Native buffers are charged to the line's byte budget, and encoded outside the GIL.** Reason: the termination spec's decision 3.
6. **A forked child disposes of inherited machines by pid without running their destructors.** Reason: the termination spec's decision 6.
7. **The settlement tests run on file SQLite and on Postgres, over the storages' cancellation barriers.** Reason: the counted fakes do not hold an engine's lock.
8. **The wire decodes exactly or not at all, as its spec decides.** Reason: its decisions are written and unbuilt.
9. **`timeout`'s interval stays a bound on waits.** Its verb calls stay bounded by the line's deadline. Reason: [the long-input spec](../2026-12-09-a-program-that-takes-a-long-input-reads-it-as-it-goes-and-a-files-time-is-shown/spec.md) holds `timeout`'s program side; a verb call cut short by an interval would leave its storage to settle a cancel the line does not wait for.

## Tests

- `tests/shell/test_host.py`: a cancel while the machine is made answers 130 and leaves no shell worker busy, counted; a verb that raises on cancel leaves one `internal` fact and calls `cancel`; a shut shell pool answers `unavailable`.
- `tests/shell/test_engines.py`: over `ENGINES`, a write whose verb the deadline cancels settles as the storage's barrier says, and the next line on the same router runs.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: the wire spec's exactness cases.

## Scope

In: `src/vfs/shell/host.py`, `src/vfs/offload.py`, `crates/vfs-core/src/shell_binding.rs`, `crates/vfs-shell-wasm/src/wire.rs`, `tests/shell/test_engines.py`. Out: the lines' per-caller bound and the first compile, in [the per-caller spec](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-library-programs-own-loop-draws-on-a-budget/spec.md).

## Not checked

- No storage in the tree was found that raises while it settles a cancel; the escape was reproduced by the landing 3 review with a stand-in verb.
- The native buffer and fork items were read from the termination spec's list, not traced in the binding line by line.

## Choices to confirm

1. **A shut pool's answer.** Side taken: `unavailable`, status 1. The other side is to start a fresh pool, which hides a shutdown.

## One line

A cancel, a raise, a shut pool or a fork ends a line once, with one status, and leaves nothing running.
