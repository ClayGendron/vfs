# A server too old to serve is not told to retry shortly

A draft, written on 2026-12-04 from the landing of [Postgres reads a subtree by its range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md). The facts were read and run on `dev` at `cfd698dc` with that change applied. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A caller whose mount is refused for a reason no retry can change is told so. The refusal's hint and its retry directive say what to change, never "retry shortly".

## Builds on

- [Postgres reads a subtree by its range](../2026-11-21-postgres-reads-a-subtree-by-its-range/spec.md), which adds the profile fact `oldest_server` and refuses first touch on a Postgres older than 15.

## What the code does today

- `EngineHost._refuse_old_server` answers `classified(ErrorKind.unavailable, detail=...)`, the detail naming the running version and the oldest supported one (`src/vfs/storage/backends/database/engine.py:498-507`).
- A missing cosine distance function is refused the same way, `classified(ErrorKind.unavailable, detail=function.missing)` (`engine.py:546`).
- The contract of `vfs.unavailable` is retry class `transient` with the hint "Retry shortly; the resource is temporarily unavailable." (`src/vfs/result_errors.py`, `KIND_CONTRACTS`).
- The error's own `retryable` field is `False`. The renderer does not read it: it prints the kind's retry class.
- A database that does not store text as UTF-8 is refused as `vfs.unavailable.schema`, whose retry class is `never` (`engine.py:568`).

## The problem

Run on 2026-12-04: the old-server refusal renders as

```
ERROR: Unavailable: this postgresql server is version 14.0, older than 15, the oldest vfs supports — Retry shortly; the resource is temporarily unavailable. (retry: transient)
```

The detail is right and the directive is wrong. An agent that follows the directive retries, and each retry is refused again at first touch. The server's version changes only when an operator upgrades it.

## Decisions to make

1. **The kind.** Reuse `vfs.unavailable.schema` (retry `never`, hint "upgrade or re-provision"), whose hint speaks of a schema and not of a server; or mint a child kind of `vfs.unavailable` for a precondition of the deployment that the mount does not meet, with retry `never` and a hint that names an operator's act.
2. **Whether the missing vector function moves with it.** Installing the extension is also an operator's act, and it is refused today with the same transient directive.
3. **Whether the renderer should read `retryable`.** The field says `False` and the rendered line says `transient`. One of the two is the contract.

## Tests

Not decided. The existing pin of the refusal's detail is in `tests/storage/database/test_engine.py`; a test of the kind's contract belongs beside it, and a rendered-line test in the renderer's own tests.

## Scope

In: the kind of the old-server refusal, and of the vector-function refusal if decision 2 says so. Out: the version floor itself and the plan-shape work of the spec this builds on.

## Not checked

- Whether any caller dispatches on `vfs.unavailable` for first-touch refusals today.
- Whether the retired-kind alias table needs an entry: both refusals are unreleased.

## One line

A mount refused for its server's version says "upgrade the server" and "retry: never", not "retry shortly".
