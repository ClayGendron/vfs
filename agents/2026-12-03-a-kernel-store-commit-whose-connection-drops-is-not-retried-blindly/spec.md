# A kernel-store commit whose connection drops is not retried blindly

A draft, written on 2026-12-03 from the review of [the in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), whose decision 18 leaves the kernel store's commit unguarded and names its doubt as a spec of its own. The facts were read on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. It serves no roadmap story directly; the sessions and jobs specs that write records through the store depend on what it decides. It waits on the in-doubt commit spec, whose guard and kind it would reuse.

## The outcome wanted

A write to the kernel store whose commit loses its connection is not answered "retry" when the record may have landed. Each way the store writes a record says what a doubt at its commit means for that record: a record is never written twice by a resend that vfs makes itself, and no warning says a record was not written when it may have been.

## Builds on

- [The in-doubt commit spec](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), amended after its review and not built. Its guard (decisions 1 to 5) answers a mount's commit that fails without a transient refusal as `CommitInDoubt`, outside what `with_retry` catches, and its decision 14 makes an invalidated connection `vfs.unavailable.backend` for every caller of the classifier, the store included (its test 30). Its decision 18 names the store's writer commit and does not guard it.
- [The kernel keeps records of its own](../2026-11-22-the-kernel-keeps-records-of-its-own/spec.md), reviewed on 2026-11-23; the store it specifies is on `dev` (`src/vfs/kernel_store/`). It sets the store's forms: `record_after` for a record that exists only if its change landed, `commit` for a claim that must land before its change, and records written behind, which may be dropped. It says a store failure is one exception classified by the core's classifier (its line 280), that a claim with no completion is in doubt and settled by reading the entry (its line 315), and that a flush that fails for a reason a retry can clear puts its rows back (its line 398).
- [The kernel store page](../../documentation/maintainers/kernel-store.md), which states `record_after`'s warning (line 74) and the claim in doubt (line 85).

## The problem

- **The store commits bare, under the core's retry.** A writer transaction runs `fn`, then the seam `kernel-store:before-commit`, then `transaction.commit()` (`src/vfs/kernel_store/store.py:585-593`), inside `core.with_retry` (`:601`), or in one try at close (`:599-600`). A failure that escapes is raised as `KernelStoreUnavailable` (`:602-603`), whose error the core's classifier gives (`:787-803`): `vfs.unavailable` or `vfs.unavailable.backend`, retryable (`src/vfs/storage/backends/database/core.py:210`, `:217`). Nothing tells a lost commit from a lost statement. Read.
- **There is no seam after the commit.** The store's seams are `kernel-store:before-try` (`store.py:586`), `kernel-store:before-commit` (`:591`) and `kernel-store:before-flush`, handed to the behind writer through `functools.partial` (`:183`). "The record landed and the reply was lost" cannot be staged. Read.
- **`record_after` says the record was not written.** On a store failure it returns a warning whose detail is "the change is committed, and the kernel's record of it was not written: {cause}" (`store.py:253-257`). After a commit that landed and lost its reply, those words are false. No caller in `src/vfs` uses it on `dev`; the specs for change stamps and session change rows will (the kernel-records spec, its line 304). Read.
- **A flush held for a retry sends its rows again.** A store failure a retry can clear holds the flush, and the writer puts its rows back at the head of the buffer (`src/vfs/kernel_store/behind.py:483-489`, `:512-518`) and sends them on the next flush. If the commit had landed, the rows are sent twice. A kind with a `key` is written by its conflict key (`behind.py:64-77`), so a second send replaces its own row; a kind with no key would insert its rows again. No kind is registered on `dev` (EXECUTED, grep for `register_behind` finds no caller in `src/vfs`). Read.
- **`commit` raises, and its callers differ.** The sweep's chunks delete expired rows through `commit` (`src/vfs/kernel_store/sweep.py:123`); a chunk that landed and is run again finds nothing to delete. The root's `sweep` turns the raise into a warning (`src/vfs/base.py:1230-1236`). A claim of the jobs spec commits through `commit`, and a claim with no completion is already settled by reading the entry (the kernel-records spec, its line 315). Read.
- **Transient refusals are redriven.** The core's retry redrives `SQLITE_BUSY` and `40001` or `40P01` at the store's commit (`core.py:177-188`), as at a mount's. A redrive after a refusal is safe, since the engine rolled back. Read.

## Decisions to make

1. **Whether the store guards its commit with the mount's guard.** The store's `Transaction` is an `AsyncSession` (`store.py:108`), so the in-doubt spec's `commit(session, profile, dialect)` in `commits.py` could wrap `transaction.commit()`, with a seam on either side of it.
2. **What the store raises for a doubt.** `KernelStoreUnavailable` carrying `vfs.unavailable.in_doubt` with `retryable=False`, or an exception of its own that each form must handle.
3. **What `record_after` says.** A warning in words that say the record may or may not have been written, with the in-doubt kind or with `vfs.unavailable`.
4. **What the behind writer does with a doubt.** Send the rows again, which is safe only for a kind with a key; drop them and count them, as a record written behind may be dropped; or require every kind written behind to declare a key.
5. **What a `commit` caller is told.** The sweep needs nothing: its chunks are idempotent. A claim is settled by reading. Whether a caller of `commit` with no such reading must be named in the store's docstring is open.

## Tests

Not decided. Each would count calls and rows, never time: a handler on a seam after the store's commit raising a lost connection makes `commit` raise the chosen error after one try, with the row present; the same before the commit leaves the row absent; `record_after` returns the chosen warning once; a behind flush in doubt sends a keyed kind's rows once more and leaves one row for each key, and an unkeyed kind's rows as decision 4 rules; a transient refusal at the store's commit is still redriven, counted in tries.

## Scope

In: `_transact` and `record_after` in `src/vfs/kernel_store/store.py`, the held-flush path of `src/vfs/kernel_store/behind.py`, and the store's page, `documentation/maintainers/kernel-store.md`. Out: the mount's guard, the in-doubt spec's; the records themselves, which the sessions and jobs specs write.

## Not checked

- No commit of the store was cut with a real connection loss; every fact above is read.
- The store's in-memory form, a second database in one connection with a turn lock of its own (`store.py:15-18`), was not read for what a lost connection does to it.
- Which of the sessions and jobs specs register a kind written behind, and whether each declares a key, was not read.

## One line

A kernel-store commit that loses its connection is answered retryable, `record_after` says the record was not written, and a held flush sends its rows again, whether or not the commit landed, and what each form does with that doubt is not yet decided.
