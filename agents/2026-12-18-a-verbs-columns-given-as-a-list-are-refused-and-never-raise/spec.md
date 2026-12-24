# A verb's columns given as a list are refused, and never raise

A draft, written on 2026-12-18 against the lane `build/R4` at `9fb20b04`. It is not reviewed, and nothing is built. It records what the restatement of `tests/base/test_tools.py` to the stored entries of `/bin` found.

## The outcome wanted

A read verb given `columns` in a shape outside its type answers a classified refusal, `vfs.invalid`, or takes the shape, and never lets an exception reach the caller.

## What was found

- `stat("/d/a", columns=["can_read"])`, `stat("/d/a", columns=("can_read",))` and `grep("needle", paths=["/d"], columns=["content"])` raise `TypeError: unsupported operand type(s) for &: 'list' and 'frozenset'` out of `src/vfs/storage/backends/database/reads.py` on the lane and on the main checkout at `7e937301`, at any stored path. A `set` or a `frozenset` is taken. The probe is the lane's `reports/R4/fx2/p4.py`.
- Before `/bin` was a directory of the root storage, `test_wire_ceilings_glob_point_roots_locate_posture_and_columns` held that `grep` and `stat` at `/bin` took a list and a tuple, since the router answered them. It now passes a `set` and a `frozenset` alone.

## The problem

The verbs' annotation names `frozenset[str] | None`, but the gate of parameters lets a list through to the storage, where it raises. A refusal is a classified result, never a bare exception to the caller.

## Decisions

None is taken.

## Scope

In: the gate of every verb that takes `columns`. Out: the storage's own handling of a set.

## Not checked

- Which other verbs and parameters let a sequence through where the type names a set.

## Choices to confirm

1. **Refuse or take.** One side: the gate refuses a `columns` that is not a set with `vfs.invalid`. The other side: the gate converts any iterable of strings to a `frozenset` before the call is routed, as the router did at `/bin`.
