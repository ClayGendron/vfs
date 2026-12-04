# A wire mutation whose transport fails is not retried blindly

A draft, written on 2026-12-03 from the review of [the in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), whose Out names a wire backend whose transport fails in the middle of a mutation as a spec of its own. The facts were read on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story, and no unit of [the unit map](../2026-11-25-the-backlog-converted/units.md) carries it. No wire backend exists in the tree, so it waits on the first one: until then the router's answer is reached only by test doubles.

## The outcome wanted

A mutation sent to a storage across a process or network boundary, whose transport fails after the request may have reached the peer, is answered as a doubt: the caller is told to read the affected entries before it sends the call again. A transport that failed before the request left, and a read whose transport failed, keep an answer that says "retry".

## Builds on

- [The in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), amended after its review and not built. It adds the kind `vfs.unavailable.in_doubt`, class `refresh`, `retryable=False` for a keyless call (its decisions 6 to 8), and gives "in doubt" one meaning (its decision 20). It answers the doubt of a database storage at its own commit, inside the storage, and leaves the router's answer to a `TransportError` as it is.
- [177-3](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md) and [177-4](../2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md), written and not built: a keyed call on a mount with the `replay` trait can be sent again and gets its stored answer back. A wire backend that declares the trait could settle its doubt the same way.

## The problem

- **The protocol has one exception for a dead peer.** `TransportError` is raised, or subclassed, only by backends whose storage lives across a process or network boundary; the router normalizes it into `backend_unavailable`, and an in-process backend never raises it (`src/vfs/storage/protocol.py:109-116`). It carries no fact about whether the request was sent. Read.
- **The router answers it the same for every op.** `_call_storage` dispatches each op and catches `TransportError` around all of them (`src/vfs/base.py:3110-3111`). The answer is one `vfs.unavailable.backend` at the mount's root, detail "the transport failed: {exc}", built by `_error` with no `retryable` argument, so `retryable` is `False` (`base.py:3168-3189`; the default at `src/vfs/results/envelope.py:248`). `holds` answers the same in `src/vfs/mounts.py:368-370`. Read.
- **The answer's class says retry.** The kind's contract is class `transient` with the hint "Check the mount's backend connection, then retry." (`src/vfs/results/kinds.py:278-283`). For a `write`, an `edit`, an append or a `move` whose request reached the peer, that hint invites a second application, the case the in-doubt spec's study ran: an `edit` sent twice applied twice. Read.
- **The router knows which ops change state.** `MUTATING_OPS` (`src/vfs/ops.py:68`), `GRANT_WRITE_OPS` (`:95`) and `WRITE_GATED_OPS` (`:98`) name them, so a funnel can answer a mutation differently from a read without asking the backend. Read.
- **Nothing in the tree raises it but doubles.** No module under `src/vfs` raises `TransportError` (EXECUTED, grep). Test doubles do, for listing, authority and protocol tests (`tests/support/base_doubles.py:343`, `tests/base/test_mount_authority.py:223`, `tests/base/test_listing_cursor.py:68`, `tests/storage/test_protocol.py:327`).

## Decisions to make

1. **Whether a mutating op's `TransportError` answers `vfs.unavailable.in_doubt`.** The router's funnel can choose by `WRITE_GATED_OPS`, so every wire backend is served by one place; or each wire backend can raise a narrower error of its own.
2. **Whether the transport says which side of the send it failed on.** A failure before the request left, a refused connection, is definite and can keep `backend_unavailable`. One after it may have been applied. A subclass of `TransportError` or an attribute on it could carry that fact; with neither, every mutating failure is in doubt.
3. **The `retryable` flag of the doubt.** `False` for a keyless call, as the in-doubt spec decides; for a keyed call on a mount that declares `replay`, what 177-3 decides for a database mount.
4. **The read's answer.** A read or a listing whose transport failed answers `backend_unavailable` with `retryable=False` and class `transient`, a flag and a class that disagree. Whether the flag becomes `True` for a read is open.
5. **The locus.** The answer names the mount's root today. A doubt about a mutation could name the paths of the call instead, or keep the root, as the in-doubt spec keeps `path` empty and names the mount on `source`.

## Tests

Not decided. Each would count answers and calls through a double storage that raises `TransportError`, never time: for each op of `WRITE_GATED_OPS`, one error of the chosen kind with the chosen `retryable`; for each read op, one `backend_unavailable`; where decision 2 adds the fact, a mutation that failed before the send answers `backend_unavailable`; the double was called once per call, so the router redrove nothing.

## Scope

In: the `TransportError` arm of `_call_storage` in `src/vfs/base.py`, the `holds` arm in `src/vfs/mounts.py`, `TransportError`'s docstring and any subclass in `src/vfs/storage/protocol.py`, and the doubles under `tests/support/`. Out: a wire backend itself, and its protocol on the wire.

## Not checked

- No wire backend exists in the tree, so no real transport was failed. Every fact above is read.
- The MCP adapter and the guest, specs 171 and 172, were not read for what they raise when their own transport fails.
- Prior art for an RPC whose reply is lost after a mutation (an idempotency key on an HTTP API, a two-phase commit coordinator) was not read.

## One line

A mutation whose wire transport fails is answered `vfs.unavailable.backend` with a hint to retry, whether or not the peer applied it, and whether the router answers it in doubt is not yet decided.
