# A session's row is kept under an id unique across the file system, and is tied to the authority it was made for

A short spec, written on 2026-12-06 as the second cut of [the session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md), whose first cut is the handle. It is not prepared for build and not reviewed, and nothing is built: it owes its own author pass, which writes its tests, cost and docs out in full to `agents/templates/spec.md`, before a review. It was checked against the worktree at `a8861e6e`, whose `src/` and `tests/` equal `dev` at `57c61c88`. It carries the first draft's decisions 13 to 22, 27 and 28, read at `git show a8861e6e:agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` and cited below as "draft decision N", and rewrites them to rulings 11, 40, 41 and the ruling of 2026-11-23 on `session_lifetime`, and to the kernel store as built.

## The outcome wanted

A session asked for with `fs.session(authority, id)` is stored the first time it has something to remember, in a row of the kernel store, and any process that asks for the same id with the same authority reaches the same row. An id names at most one session in the file system. Another authority that uses a taken id is refused with `vfs.exists` at the first record it would store, and reaches nothing of the session. A session can be listed by its owner, asked whether it exists, and removed by its owner. It never expires unless the host sets `session_lifetime`. Specs 3, 4, 5 and 7 hang their records on its row, and spec 4's fork makes a row for a new owner that shares a subject with the old.

## Builds on

- **The first cut: specified, not built.** `fs.session`, the handle with `authority` and `id`, `check_session_id`, `new_session_id` and `owner_key` (its decisions 2, 3, 7, 8 and 9).
- **The kernel store: built.** `query` and `commit` (`src/vfs/kernel_store/store.py:222-242`), `upsert_rows` (`:289-325`), `key_chunks` (`:327-329`), `delete_where` (`:344-366`), `register_behind`, `put_behind`, `discard_behind` and `drain` (`:387-445`), `register_destroyer` and `destroy_expired` (`:451-475`), `now()` and `clock` (`:214-216`, `:166`), and `engine` for a test's listener (`:194-197`). A transaction is SQLAlchemy's `AsyncSession` (`:109`), whose `info` dict lasts the transaction. `build_kernel_tables` and `KERNEL_FORMAT_VERSION = 1` are in `src/vfs/models/kernel_rows.py:27`, `:53-70`.
- **The destroy pass: built.** Expired records leave only when `fs.destroy` of the root's trash runs `destroy_expired` (`src/vfs/base.py:1215-1256`), a `commit` of `DESTROY_CHUNK = 5_000` at a time (`src/vfs/kernel_store/destroy.py:41`). There is no sweeper and no timer: the first draft's `register_sweeper`, `sweep` and `SESSION_RECLAIM_CHUNK` become a destroyer and `DESTROY_CHUNK`.
- **[The spec for clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md): drafted.** Its decision 7 ends a session's folder for good before its id is free. Decision 8 here keeps every freeing of an id for another owner outside a record's transaction, where that spec can end the folder first.
- **Specs 3, 4, 5 and 7: drafted.** Each calls `resolve` or `find` and adds a member to `SESSION_CHILDREN` (draft decisions 14 and 22). What they must change for this spec is under "Needs other specs meet".

## Decisions

### 1. `vfs_sessions` holds one row per session, unique by its id

Draft decision 13, with these changes. `id` is `BytewiseString(255)`, null once the session is removed, under the unique constraint `uq_vfs_sessions_id` on `id` alone; both engines treat nulls as distinct, so markers do not meet. `owner_key` is `BytewiseString(64)`, not null, recorded with the session and compared on every use, and no longer half of its name. A plain index `ix_vfs_sessions_owner_id` on `(owner_key, id)` serves a named owner's listing. The column `expires_at` is dropped, by decision 6, and an index `ix_vfs_sessions_last_used_at` on `last_used_at` takes the place of `ix_vfs_sessions_expires_at`. `ix_vfs_sessions_removed_at` stays, partial where it is not null. The other columns stand: `session_key`, `actor`, `subjects`, `parent_id`, `fork_before`, `fork_number`, `turn_counter`, `created_at`, `last_used_at`, `removed_at`. `KERNEL_FORMAT_VERSION` becomes 2.

Reason: ruling 40, and an id that is one segment of 255 UTF-8 bytes at most (the first cut, decision 8), which the column's byte budget holds.

### 2. A session is named by a `SessionRef`, and its scope is still the owner key and the id

```python
class SessionRef(NamedTuple):
    owner_key: str
    id: str
    actor: str
    subjects: tuple[str, ...]

    @property
    def scope(self) -> tuple[str, str]: ...   # (owner_key, id)
```

It is built by `session_ref(authority, id)` in `src/vfs/session_ids.py`, which the handle calls once and keeps in a fourth slot, `_ref`. The scope keeps the owner key so that a removal withdraws and waits for this owner's waiting rows alone, and never another authority's under the same id.

### 3. `find` and `resolve` say when an id is taken by another authority

```python
class Found(NamedTuple):
    key: int | None       # the session's key, when the caller's authority owns a live row under the id
    taken: bool           # True when a row under the id, live or expired, belongs to another owner key

class Resolved(NamedTuple):
    keys: dict[str, int]  # by id, for the refs whose rows the caller's authority owns
    taken: frozenset[str] # the ids held by another owner key

async def find(store: KernelStore, transaction: Transaction, ref: SessionRef, *, lifetime: timedelta | None) -> Found: ...
async def resolve(
    store: KernelStore, transaction: Transaction, refs: Sequence[SessionRef], *,
    create: bool, lifetime: timedelta | None, touch: bool = False,
) -> Resolved: ...
```

Draft decision 14's steps stand, read by `id` alone: step 1 reads `session_key, owner_key, last_used_at` for the refs' ids, cut by `store.key_chunks(ids)`; step 3 inserts with `upsert_rows(..., key=("id",), update=())`, `ON CONFLICT (id) DO NOTHING`; step 4 reads again. A row whose `owner_key` differs from the ref's is never touched, never changed, and never returned: its id is in `taken`. `transaction.info` keeps what was found for the transaction, as the draft says.

- **A synchronous caller that would create** (spec 4's `start_turn`, spec 5's change rows, spec 7's job) refuses a taken id with `vfs.exists`, raised as `WriteConflictError`, through one function here, `taken_refusal(id) -> ResultError`, whose detail is "the session id <repr> is in use; a session id is unique across the file system, so choose another, or fork the session to a new id when the people it acts for change". It carries no data and names nothing of the other session.
- **A flush** drops the rows of a taken ref, and logs one `WARNING` on `vfs.kernel_store` a flush with the count of refs dropped and no id.
- **A read** (`exists`, `turns`, `jobs` on a handle) answers a taken id as a session that does not exist, as the overview's ownership rule says.

Reason: ruling 40, with the refusal at first use that the first cut's decision 10 promises. Spec 3's guard reads `find` before a change and refuses a taken id by `taken_refusal`, not as unread, so the host sees the real cause.

### 4. Every freeing of an id for another owner happens outside a record's transaction

An id is freed when its row's `id` is set to null (draft decision 22, step 1). Three paths do it.

- `fs.remove_session(authority, id)`, by the owner alone. Another owner's id answers `False` and changes nothing.
- The destroy pass, for a session past its lifetime: the destroyer `sessions_expired` marks, and `sessions_removed` reclaims (draft decision 22, with `DESTROY_CHUNK` for `SESSION_RECLAIM_CHUNK`), registered with `register_destroyer` in that order.
- `resolve` with `create=True`, and `make_fork`, for an expired row **of the same owner key** only, inside the caller's commit. The id passes from one session to the next of the same owner and is never free to anyone else. An expired row of another owner holds its id, as taken, until one of the first two paths frees it.

The first two run in calls of their own and never inside another record's transaction, so the clipped-output spec can end a session's folder before the id is freed. The third keeps the folder with the same people; whether that spec empties it for the new session is its own to decide.

Reason: the clipped-output spec's decision 7, which a freeing inside a record's commit could not meet, since ending a folder is work on a mount.

### 5. A fork to another owner makes its row through `make_fork`

Draft decision 27 stands, with the new session's `SessionRef` naming the new owner when spec 4's `fork` is given `authority=` (ruling 11, the first cut's decision 11). The insert is `ON CONFLICT (id) DO NOTHING RETURNING session_key`; it returns `None` when the id is in use by anyone, the source's owner included. Spec 4 checks that the two authorities share a subject before it calls `make_fork`, and turns `None` into `vfs.exists`.

### 6. A session never expires unless the host sets `session_lifetime`, and the expiry is worked out from the last use

Ruled on 2026-11-23: `AsyncVirtualFileSystem(session_lifetime=None)` and the same on `VirtualFileSystem`. `None` means a session never expires for its age. A `timedelta` greater than zero sets one; anything else raises `ValueError`, "session_lifetime must be None or a timedelta greater than zero". The expiry is not stored: a session has expired when `last_used_at <= now - session_lifetime`, by the lifetime of the process that asks. So a lifetime set for the first time reaches every session at once, including the idle ones a host most wants removed, which a stored expiry set at each touch would not. Every read through `vfs_sessions` filters on it when a lifetime is set, and the destroyer reads by `ix_vfs_sessions_last_used_at`. The touch of draft decision 17 sets `last_used_at` alone, still at most once in `SESSION_TOUCH_SLACK = timedelta(minutes=5)`. `SessionInfo.expires_at` is `last_used_at + session_lifetime`, or `None`.

Reason: the ruling, and the choice it opened (the first draft's decision 18), taken on the side that makes a lifetime take effect when it is set.

### 7. The listing, `exists` and the removal stand as drafted, keyed for an id unique across the file system

Draft decisions 19, 20, 21, 22 and 28 stand, with these changes: a named owner's page is `WHERE owner_key = :k AND id > :after ORDER BY id`, a range of `ix_vfs_sessions_owner_id`; the system authority's page is by `session_key`; `exists()` is `find(...).key is not None`; `fs.remove_session` returns `False` for an id another owner holds; `SESSION_CHILDREN` is empty at the landing and spec 7's `cancel_session_jobs` joins step 1 in its own landing. `sessions` and `remove_session` join `MANAGEMENT_METHODS` (`src/vfs/ops.py:121-124`). `remove_session()` joins the row for `add` and `remove` on the naming page.

### 8. Never a session over MCP

Rulings 44 and 45: nothing here reads a session id from a request, a header or a token, and `serve` names none.

## Needs other specs meet

- **Spec 3:** `find` and `resolve` return `Found` and `Resolved`; a flush drops a taken ref; the guard refuses a taken id with `taken_refusal` before it judges a stamp.
- **Spec 4:** `start_turn` refuses a taken id with `taken_refusal`; `fork(id, authority=new)` checks the shared subject (the first cut's decision 11) and calls `make_fork` with the new owner's ref; an expired session is read by the computed expiry of decision 6, and its S1 statement's `s.expires_at > :now` becomes `s.last_used_at > :now - :lifetime` when a lifetime is set.
- **Spec 5:** its change rows are refused for a taken id by `taken_refusal`, inside `record_after`, which turns it into the change's warning.
- **Spec 7:** a job stored through a handle refuses a taken id; `cancel_session_jobs` joins step 1 of the removal.

## Not checked

- Nothing here was run. The first draft's probes of 2026-11-22 ran a stand-in table keyed by owner and id, and their counts are to be run again for a table keyed by id.
- The Postgres leg, as the first draft lists under its "Not checked".
- Whether an index on `last_used_at` that a touch rewrites at most twelve times an hour a session costs more than the stored expiry it replaces, at the reference deployment's 105,000 to 150,000 rows.

## Choices to confirm

1. **Where a taken id is refused.** Taken: at the first record that would store something, with `vfs.exists`. The other side is a read at every call through a handle, which adds a statement to every read and breaks the bar that a read adds none.
2. **The expiry is worked out, not stored.** Taken, by decision 6. The other side is the stored `expires_at` of the first draft.
3. **An expired row of the same owner is replaced inside the caller's commit.** Taken, by decision 4. The other side refuses until a removal or a destroy pass, which would refuse a returning conversation.

## One line

A session's row is stored at its first record, unique by its id across the file system and tied by its owner key to the authority it was made for, and another authority that uses its id is refused at the first record it would store.
