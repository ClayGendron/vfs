# A session is stored under its owner and its id, with one row for each of its people, and only the system authority lists or removes one

A draft, written on 2026-12-12 against `dev` at `e1a5c77f`. It is not reviewed, and nothing is built. It is part 2 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the session's row](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md), decisions 1 to 3, 8 to 14, 16 and 18, under the plan's rulings 2, 5, 6, 11 and 12. Its statements were run on SQLite and on Postgres 16; [the output](probes/part_2_output.md) is beside [the probe](probes/part_2_what_the_rows_statements_do_on_each_engine.py). It rests on the session's handle and the kernel store, both built, and on spec 2's rule for a principal's name, which is not on `dev`.

## The outcome wanted

- A call through a session's handle leaves the session stored, in the database the host already runs, with no statement on the call. `fs.session(authority, id)` stays the same call with no I/O.
- Two owners that say one id have two sessions. Nothing is claimed, checked or refused.
- A session stores who it was made for: its actor on its row, and one row for each of its people, so "the sessions of this person" is one indexed read.
- A handle asks whether its own session is stored: `await session.exists()`.
- The system authority, and no other caller, lists sessions and removes one: `fs.sessions(...)` and `fs.remove_session(owner_key, id)`. A removal is complete when the call returns.
- A session unused for a year is removed by `fs.destroy()`. A host sets `session_lifetime` for less, for more or for none.

How it is seen: after one call through a handle, `exists()` is true and the system's listing shows one row with the owner key, the id, the actor and the subjects; after `remove_session`, both tables hold no row of it.

## Builds on

- **The handle, built.** `fs.session(authority=None, id=None)` (`src/vfs/base.py:774-791`), `AsyncSession` with its three slots (`src/vfs/session.py:66`) and its synchronous twin (`src/vfs/sync_session.py:34`). An anonymous authority is refused a handle (`session.py:72-73`), and the system authority is one owner.
- **The kernel store, built.** `query`, `commit`, `upsert_rows`, `key_chunks`, `row_chunks`, `delete_where`, `put_behind`, `discard_behind`, `drain`, `register_destroyer`, `destroy_expired` and `now` (`src/vfs/kernel_store/store.py:231`, `:243`, `:298`, `:336`, `:340`, `:353`, `:404`, `:433`, `:446`, `:460`, `:466`, `:223`), a kind written behind (`src/vfs/kernel_store/behind.py:64-77`), and a destroyer (`src/vfs/kernel_store/destroy.py:34`). The eight rules for code that keeps a record are at `documentation/maintainers/kernel-store.md:158-167`.
- **`owner_key(authority)`, built** (`src/vfs/authority.py:496-517`): 64 lower-case hexadecimal characters over the actor's name and the subjects' names. A principal's kind and scopes change nothing.
- **The id rule and the made id, built** (`src/vfs/session_ids.py:41-80`).
- **Spec 2's part 2, specified on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` at `2ab0bf04` and not built.** Relied on: its decision 1, `lawful_name`, a name is a `str` of 1 to 255 characters with no refused character; its decision 6, a name is stored exactly as given; its decision 7, a record stores an authority's values with no check or substitution of its own. This part is built after it lands on `dev`. Reason: a name Postgres cannot store fails a flush, and a flush that can never land drops every session use it carried (`behind.py:13-16`).
- **Spec 2's part 5, specified on the same branch and not built.** A call's row there carries `owner_key` and `session_id` (its decision 3). Nothing here waits for it; it is why this part makes no index on `id` alone (decision 2).

## Terms

- **Owner.** The whole authority a session was made for: the actor and the people it acts for. Its owner key is `owner_key(authority)`.
- **Name.** A session's owner key and its id together. A session has one name, and a name has at most one session at a time.
- **Use.** One call through a handle. A use is what first stores a session and what keeps it from expiring.
- **Marker.** A session's row after it was removed or expired: its `id` is null, its `removed_at` is set, and its key is all that is left to reclaim its dependent rows by.
- **Mark.** The one `UPDATE` that turns a row into a marker. From its commit the session does not exist and its name is free.

## What the code does today

Read at `e1a5c77f`.

- A handle stores nothing. Each of its coroutines is the kernel's call with `authority=` filled in (`src/vfs/session.py:95-108`).
- The kernel store holds one table, `vfs_kernel_meta`, and `KERNEL_FORMAT_VERSION` is 1 (`src/vfs/models/kernel_rows.py:27`, `:54`). The prefix `vfs_session` is already reserved (`kernel_rows.py:30`).
- The store registers no kind and no destroyer of its own (`documentation/maintainers/kernel-store.md:171`).
- `fs.destroy` of the root's trash already runs the store's destroy pass, and its docstring already names "sessions past `session_lifetime` where one is set" (`src/vfs/base.py:1636-1650`). No constructor takes `session_lifetime`.
- `upsert_rows` names its conflict target by columns and carries no predicate (`store.py:328-330`), so it cannot arbitrate on a partial unique index.
- `owner_key` is not in `vfs.__all__`, and its docstring says it is "never accepted from a caller" (`authority.py:511-512`).
- The management methods are eight, none of a session (`src/vfs/ops.py:300-311`).

## The problem

A session has no record. Nothing can list the sessions a deployment holds, nothing ends one, and every later part of spec 4 needs one row to store its turns, its stamps and its folder under.

The source spec gave the row an id unique across the whole file system. That cost one read on every changing call through a handle, about 37,500 a day at the reference deployment, a claim that three reviews each found unsafe, and a refusal, `vfs.exists`, for an id another owner held. Ruling 2 of the plan removes the cause: a session is its owner and its id, so two owners never meet at one name, and there is nothing to check.

What is left to decide is when the row is written now that no call claims it, what a listing and a removal are when only the system authority may make them, and what a year's lifetime does to a row.

## Decisions

### 1. The rows live in the kernel's store, in the place the root storage names

A file system has one kernel store, and the two tables of this part live there and nowhere else: in the root's SQLite file, in the root's Postgres schema, or in the store's second SQLite database in memory when the root names no place. A mount beneath the root is never asked. A file system whose records are in memory stores, lists and removes its sessions with the same statements and loses them with the process.

Reason: the source's decision 1, unchanged. Every record of the kernel is in the root's place.

### 2. Two tables: `vfs_sessions`, unique by owner key and id, and `vfs_session_subjects`, one row for each person

`vfs_sessions`:

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, `Identity()`, primary key, `sqlite_autoincrement=True` | Handed out by the engine and never reused, as an entry's key is (`src/vfs/models/rows.py:417`, `:522`). |
| `owner_key` | `BytewiseString(64)`, not null | `owner_key(authority)`. |
| `id` | `BytewiseString(255)`, null | The id as given or made. Null once the row is a marker. |
| `actor` | `BytewiseString(255)`, not null | The actor's name, as given. |
| `created_at` | `DateTime(timezone=True)`, not null | When the row was written. |
| `last_used_at` | `DateTime(timezone=True)`, not null | Moved at most once a window (decision 7). |
| `removed_at` | `DateTime(timezone=True)`, null | Set by the mark. |

`vfs_session_subjects`:

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, not null | The session. |
| `principal_id` | `BytewiseString(255)`, not null | One subject's name, as given. |

- **Constraints and indexes.** `uq_vfs_sessions_owner_id`, unique on `(owner_key, id)`. `ix_vfs_sessions_owner` on `(owner_key, session_key)`, for a page of one owner. `ix_vfs_sessions_last_used_at` on `last_used_at`, for the expiry. `ix_vfs_sessions_removed_at` on `removed_at`, partial where it is not null on both engines, as `rows.py:229` writes a partial index. The primary key of `vfs_session_subjects` is `(session_key, principal_id)`, and `ix_vfs_session_subjects_principal` is on `(principal_id, session_key)`, for a page of one person. No foreign key, as no table in the tree has one.
- **Markers never meet.** A null `id` is distinct from every other on both engines, so one owner holds any number of markers beside its live rows. Run: two markers of one owner stood together on each engine.
- **The name is freed by a null `id`, not by a partial unique index.** A unique index over live rows alone would let a marker keep its `id`, and `upsert_rows` cannot name such an index as its conflict target. Nothing reads a marker's id: a marker is found by `removed_at` and reclaimed by its key.
- **No index on `id` alone.** A reader that holds a call's row holds its `owner_key` and its `session_id`, and finds the session through `uq_vfs_sessions_owner_id`. An index nothing reads is one more write on each of 3,500 inserts a day.
- **Only names are stored.** A principal's kind, its scopes, the provenance and the source identity are not columns. Reason: the owner key counts names alone, so a token renewed with other scopes is the same owner, and a row that kept the first token's kind would state something the session does not hold. The call log keeps all four for each call.
- **Names are stored as given.** No value is replaced or escaped; spec 2's part 2 refuses at the door what no column can hold.
- **`BytewiseString`** (`rows.py:175`) pins `COLLATE "C"` on Postgres, so a comparison of two keys or two ids is by bytes on both engines.
- **The tables join `build_kernel_tables`,** and `KernelTables` gains the fields `sessions` and `session_subjects`.
- **`KERNEL_FORMAT_VERSION` becomes the value on `dev` plus one,** 2 at `e1a5c77f`. A store of an earlier format is refused at first touch with `vfs.unavailable.schema`, and the file verbs go on. No migration is written: the design is not released. Spec 2 adds kernel tables too, so the two meet as a conflict on that one line; whichever merges second takes the value on `dev` plus one and updates the value `tests/models/test_kernel_rows.py` pins. The pull request says which number it took.

Reason: ruling 2 for the key, and ruling 6 for the second table, which is the shape spec 2 ruled for a call's subjects (its part 5, decision 3: key `(call_id, principal_id)`, index by principal).

### 3. A handle names its session by a `SessionRef`, worked out once with no I/O

```python
SessionScope: TypeAlias = tuple[str, str]   # (owner_key, id)

class SessionRef(NamedTuple):
    owner_key: str
    id: str
    actor: str
    subjects: tuple[str, ...]   # distinct, sorted

    @property
    def scope(self) -> SessionScope: ...

def session_ref(authority: Authority, id: str) -> SessionRef: ...
def check_owner_key(value: object) -> str: ...   # 64 characters of 0-9 and a-f, or ValidationError, vfs.invalid
```

`session_ref` computes `owner_key(authority)`, takes `authority.actor.sub` and the sorted distinct `authority.subject_names`, and does no I/O. The handle's constructor calls it once, after its checks, into a fourth slot, `_ref`. The scope is what every row written behind for a session is put under, so a removal withdraws and waits for that session's rows alone.

`SessionRef`, `session_ref`, `check_owner_key`, `SessionInfo`, `SessionPage` (decision 11), `SESSION_LIFETIME` (decision 8), `SESSION_USE_WINDOW` and `use_window` (decision 7) live in a new module, `src/vfs/session_records.py`. It imports `vfs.authority`, `vfs.session_ids` and `vfs.results` alone and sits on the rung of `vfs.session_ids` (`tests/lint/test_code_shape.py:86`), so `vfs.kernel_store` above may import it.

Reason: the source's decision 3, less its `CHECKED_OPS` and its refusal, which ruling 2 removes.

### 4. A call through a handle is a use, and a use is written behind

- **Every forwarded call marks.** Each public coroutine of `AsyncSession` that forwards to the kernel, every verb, `cli` and `exec`, first calls the kernel's private `_session_used(ref, since)`. `exists` does not: asking is not a use. A call that is then refused has still marked: a refused call shows the session in use as well as an answered one.
- **The mark sends nothing.** `_session_used(ref: SessionRef, since: datetime | None) -> datetime` reads `store.now()`. When `since` is `None`, or is at least `use_window(lifetime)` before that reading, it calls `store.put_behind(SESSION_USE, [row], scope=ref.scope)` and returns the reading; otherwise it returns `since`. It awaits nothing and issues no statement, so a read through a handle stays a call that never waits on the store, by rule 3 of the kernel store's rules (`kernel-store.md:162`).
- **A handle marks once a window.** The handle keeps what `_session_used` returned in a fifth slot, `_used_at`. A host makes a handle for each request, so in practice a session is marked once a request: about 14,000 marks a day for 3,500 sessions of 4 prompts each, against 150,000 calls.
- **The kind.** `SESSION_USE = BehindKind(name="session_use", write=write_uses, key=("owner_key", "id"))`, built in `src/vfs/kernel_store/sessions.py` and registered by the kernel's constructor before every other kind of a session, since kinds flush in the order registered (`store.py:397-399`) and a later part's rows need the session's row. A row is `{"owner_key", "id", "actor", "subjects"}`. It carries no time: the flush stamps the store's clock, so two waiting rows of one session are equal and one replaces the other.
- **The flush.** `write_uses(store, transaction, rows)` builds one `SessionRef` from each row and calls `resolve(store, transaction, refs, create=True, touch=True, window=window)` (decision 5). Nothing else.
- **What a lost use costs.** A row written behind may be dropped: the buffer is bounded and a process that dies loses it (`behind.py:5-9`). A session whose mark was lost is unstored until its next mark, which is the first call of its next handle or, on one handle, the first call an hour later. Nothing a caller is answered depends on the row in this part. A later part whose record must be certain, a turn, calls `resolve(create=True)` in its own `commit` and does not rely on the mark.
- **A closed kernel** drops the row, as `put_behind` does after `close` (`store.py:411-412`).

Reason: with no claim, something must first store a session, and the plan's outcome is that the host passes ids and nothing else, so it cannot be a call the host makes. The source wrote the row on the first changing call, synchronously, which put a writer of the kernel store on the caller's path and left a session that only read unstored and never touched. A use written behind costs the caller one dictionary write, stores every session that did anything, and makes `last_used_at` the last use and not the last change. It is record-after in form (rule 6): the call does not wait for it and does not fail with it.

### 5. `resolve` and `find` read and write the row for every record

```python
async def resolve(
    store: KernelStore, transaction: Transaction, refs: Sequence[SessionRef], *,
    create: bool, touch: bool = False, window: timedelta = SESSION_USE_WINDOW,
) -> dict[SessionScope, int]: ...   # the key of each ref's live row; a ref with none is absent

async def find(store: KernelStore, transaction: Transaction, ref: SessionRef) -> int | None: ...
```

They live in `src/vfs/kernel_store/sessions.py` with every other statement of this part, by rule 2. `refs` are made distinct by scope first. `now` is read once from `store.now()`. What was found is kept in `transaction.info` under the key `"vfs.sessions"` for the rest of the try, so two kinds of one flush read a session once; a retry starts with an empty `info`.

`resolve` runs in a writer transaction, in this order:

1. **Read.** `SELECT session_key, owner_key, id, last_used_at FROM vfs_sessions WHERE (owner_key, id) IN (...)`, the pairs cut by `store.key_chunks(scopes, width=2)`. On Postgres the read ends `FOR KEY SHARE`; SQLAlchemy's `with_for_update(read=True, key_share=True)` renders it there and renders nothing on SQLite (run). A marker's `id` is null, so no pair matches one.
2. **Create.** With `create`, `upsert_rows(transaction, sessions, rows, key=("owner_key", "id"), update=())` for the refs step 1 did not find, each with `created_at` and `last_used_at` at `now`.
3. **Read again** the refs step 2 was given, by the statement of step 1. It returns the rows this call made and the rows a rival made first.
4. **Subjects.** `upsert_rows(transaction, session_subjects, rows, key=("session_key", "principal_id"), update=())`, one row for each subject of each ref step 1 did not find. A rival that made the row writes the same names, so a conflict does nothing. The system authority has no subject and sends no statement here.
5. **Touch.** With `touch`, one `UPDATE vfs_sessions SET last_used_at = :now WHERE session_key IN (...) AND removed_at IS NULL AND last_used_at <= :now - :window`, for the rows step 1 read as older than the window, cut by `store.key_chunks`.

| Case | Statements |
|---|---|
| resolved earlier in this try | 0 |
| every row is there and no touch is due | 1 |
| every row is there and a touch is due | 2 |
| a row is absent and `create` is false | 1 |
| the first write of a session with subjects | 4 |
| the first write of the system authority's session | 3 |

Each count is for any number of refs up to one chunk; 10,000 refs are the same statements, each cut under the engine's budgets.

`find` is step 1 for one ref with no lock, and writes nothing; it is safe inside a `query`.

- **The arbiter of two first writes** is step 2's `INSERT ... ON CONFLICT (owner_key, id) DO NOTHING`. Run on Postgres: a second insert of a name whose first insert was not committed waited, and once the first committed it wrote 0 rows. On SQLite the store has one writer. Either way one row holds a name.
- **No row is ever written under a dead key.** A later part writes a row under a session's key only in a transaction that took the key from `resolve` in that same transaction. Run on Postgres: while a transaction held a row `FOR KEY SHARE`, the mark of that row waited, a touch of it did not wait, and a second `FOR KEY SHARE` did not wait; and a `FOR KEY SHARE` read of a row whose mark was not committed waited, then returned no row. So the mark commits only after every transaction that holds the key, and no transaction is given the key after it. On SQLite the mark and the record are both writers and never overlap. The marker's dependent rows are therefore complete when the reclaim reads them, and nothing is left behind a deleted marker.
- **Nothing keeps a copy of a key.** A handle holds its `SessionRef` and never its `session_key`, and the kernel keeps no record of sessions between calls. Reason: a session removed in another process must not leave a handle writing under a dead key.

Who calls them in this part: the flush of a use (`resolve`), `exists` (`find`). Who calls them later, each in its own landing: part 5's stamps and part 6's turns (`resolve(create=True)`), and part 6's `turns` (`find`).

Reason: the source's decision 9, read by the pair, with no `taken` set since no name is ever another owner's.

### 6. A session's first row is its only identity, and a new session of the same name is a new key

A name whose session was removed or expired is free. The next use of it writes a new row with a higher key, and the new session holds nothing of the old: no subject row, and in later parts no turn and no stamp. Run on both engines: after the mark, an insert of the same name wrote one row, and after the highest row was deleted the next key was still higher.

Reason: `fs.session(authority, id)` names the same session whether or not it existed (the overview's ruling 11), so a name can never be refused; and a key that is never reused is what lets a reclaim delete by key without reaching a later session.

### 7. `last_used_at` is moved at most once a window, one hour

```python
SESSION_USE_WINDOW: Final = timedelta(hours=1)

def use_window(lifetime: timedelta | None) -> timedelta: ...   # SESSION_USE_WINDOW, or lifetime / 2 when that is less
```

A handle marks at most once a window (decision 4), and the flush moves the row only when it is older than the window (decision 5, step 5). So one session's row is updated at most 24 times a day whatever the calls, and `last_used_at` is at most one window behind the true last use. With a lifetime set the window is at most half of it, so a session used at least once a window is never expired.

Reason: the source's decision 8 held the window at five minutes because a claim was synchronous and the row was the proof of a holder. Here the time serves two readers: the expiry, which counts in days, and an operator's listing. An hour tells an operator whether a session is in use today, and a session of a few prompts costs one insert and no update.

### 8. A session lives one year after its last use, and `session_lifetime` sets another period or none

**Decided 2026-12-12** (the plan's ruling 5). Both constructors gain `session_lifetime: timedelta | None = SESSION_LIFETIME`, with `SESSION_LIFETIME: Final = timedelta(days=365)`; `VirtualFileSystem` passes it to the kernel it builds.

- `None` means a session never expires for its age, and no expiry destroyer is registered.
- A `timedelta` greater than zero sets the period. Anything else, `timedelta(0)`, a negative one, an `int` or a `float`, raises `ValueError`, "session_lifetime must be None or a timedelta greater than zero", when the file system is made.
- It is the process's value and is stored nowhere. Two processes on one database with different lifetimes each expire by their own, so the shorter wins. The reference page says to give every process the same. This is the rule spec 2's part 8 gives `log_lifetime` (its decision 4).

Reason: the ruling. One year is the period before vfs destroys anything for good by default, and a session with no lifetime leaves rows that nothing ever removes.

### 9. The lifetime is a floor: a session past it is whole until a destroy pass ends it, and a use renews it

- A session is ended for its age by the destroy pass and by nothing else (decision 13). The pass runs only when a host calls `fs.destroy()` on the root's trash.
- Until a pass ends it, a session past its lifetime is stored, listed and found as any other, and `SessionInfo.expires_at` shows a time that has passed.
- A use of it moves `last_used_at` at the next flush, and the session is no longer past its lifetime. The mark of an expired row checks `last_used_at` again in its own statement, so a row a use reached first is not marked.
- A session is therefore kept at least `session_lifetime` less one window after its last use, and then until the next pass.

This departs from rule 4 of the kernel store's rules, "every read of a table that expires filters on the expiry" (`kernel-store.md:163`), and the landing adds the exception to that page: a session's rows are not filtered on its age.

Reason: three, in order of weight. A session filtered on its age would be absent to its owner while its turns, its stamps and its folder stood, and the owner's next use would make a new session beside them that inherited the folder and none of the rest; a session that is whole or gone is never in that state. Spec 2's part 8 ruled the same for the call log: "the lifetime is a floor", and no row of any table is removed for good except by `destroy` (its decision 5). And a year is a period for giving space back, not a deadline a caller reads.

### 10. `session.exists()` reads one row and is not a use

```python
async def exists(self) -> bool: ...   # AsyncSession; Session.exists is its twin, through the facade's _await hop
```

It awaits `store.drain(ref.scope)`, then runs `find` in one `query`. It returns `True` when a live row is stored under the handle's name and `False` otherwise. It marks nothing and writes nothing. The drain is what makes it true straight after the handle's first call in the same process; with nothing waiting it sends nothing. Any holder of a handle may ask: the answer is about the handle's own name and shows nothing of another session.

Reason: the source's decision 11. It is kept under ruling 11 below because it lists nothing.

### 11. Only the system authority lists sessions: `fs.sessions(...)` returns one bounded page

**Decided 2026-12-12** (the plan's ruling 11): only the system authority lists sessions and removes one. A named caller is refused both, its own sessions included, and a caller with no authority is refused as a named one.

```python
async def sessions(
    self, *, owner_key: str | None = None, subject: str | None = None,
    after: str | None = None, limit: int | None = None, authority: Authority | None = None,
) -> SessionPage: ...

@dataclass(frozen=True, slots=True)
class SessionInfo:
    owner_key: str
    id: str
    actor: str
    subjects: tuple[str, ...]      # sorted
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime | None    # last_used_at + session_lifetime, or None

@dataclass(frozen=True, slots=True)
class SessionPage:
    rows: tuple[SessionInfo, ...]
    next_after: str | None
```

`SessionPage` has `len`, iteration and indexing over `rows`.

| Asked | Statement | Index |
|---|---|---|
| every session | `WHERE removed_at IS NULL AND session_key > :after ORDER BY session_key LIMIT :limit + 1` | the primary key |
| `owner_key=k` | the same, with `owner_key = :k` | `ix_vfs_sessions_owner` |
| `subject=p` | `FROM vfs_session_subjects j JOIN vfs_sessions s ON s.session_key = j.session_key WHERE j.principal_id = :p AND j.session_key > :after AND s.removed_at IS NULL ORDER BY j.session_key LIMIT :limit + 1` | `ix_vfs_session_subjects_principal`, then the primary key |

Each plan was read on both engines and used the index named (run).

- **The caller.** `authority=None` is the `default_authority`, or else anonymous. A caller that is not the system authority is refused before any statement: the call raises the class `exception_for_kind` maps `vfs.permission_denied` to, `WriteConflictError` (`src/vfs/exceptions.py:80`), with the detail "only the system authority lists sessions".
- **A page is two statements in one `query`:** the rows, then `SELECT session_key, principal_id FROM vfs_session_subjects WHERE session_key IN (...)` for the page's keys, cut by `store.key_chunks`. The extra row says whether there is more and is not returned. Built by `sessions_page(store, transaction, *, owner_key, subject, after, limit, lifetime) -> SessionPage` in `kernel_store/sessions.py`.
- **The order is the key's,** which is the order sessions were first stored. `next_after` is the last key of the page in decimal, or `None` on the last page. `after` is a value a page returned: a decimal `int` of at least 0, or the call raises `ValidationError` with one `vfs.invalid` error.
- **`limit=None` is `SESSIONS_PAGE_DEFAULT: Final = 100`;** a `limit` is an `int` from 1 to `INT_CEILING` (`src/vfs/steps.py:83`).
- **The filters.** `owner_key` is checked by `check_owner_key`. `subject` is a principal's name, compared by bytes; it finds the sessions made for that person, alone or with others. The two are not given together: an owner key already fixes its subjects, and the call raises `ValidationError`, `vfs.invalid`, "give owner_key or subject, not both". A session of an actor with no subject is found by its owner key.
- **`owner_key` joins `vfs.__all__`,** so host code that holds an authority names its sessions with `owner_key(authority)`. The last sentence of its docstring becomes: the key is computed from an `Authority`, and is accepted only by `fs.sessions` and `fs.remove_session`, which the system authority alone may call.
- It joins `MANAGEMENT_METHODS` (`src/vfs/ops.py:300`), and the synchronous facade's twin goes through `_await` (`src/vfs/sync.py:972`). It is not an op: no shell command, no MCP tool and no policy sees it.

Reason: the ruling. A listing is an operator's view of a deployment, and a host that shows a person their conversations already runs code as the system and already holds its own table of conversations. The subject filter is what ruling 6's table is for. The source listed a named caller its own sessions by id (its decision 12 and its choice 3); that is reversed.

### 12. Only the system authority removes a session, and `fs.remove_session` leaves nothing of it when it returns

**Decided 2026-12-12** (the plan's ruling 12): a removal is complete at once. No trash and no period in which it can be undone.

```python
async def remove_session(self, owner_key: str, id: str, *, authority: Authority | None = None) -> bool: ...
```

- **The caller** is judged as in decision 11, with the detail "only the system authority removes a session". `owner_key` is checked by `check_owner_key` and `id` by `check_session_id`; each raises as it does.
- **Step 1, nothing sent.** `store.discard_behind(SESSION_USE, scope=(owner_key, id))`, then `await store.drain(scope)`, so a use of this process that was waiting or in flight is not stored after the removal. Each later part adds the discard of its own kinds here.
- **Step 2, one `commit`: the mark.** `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE owner_key = :k AND id = :id RETURNING session_key`. From that commit the session does not exist: `exists()` is `False`, no page shows it, and its name is free. Run on both engines: the mark returned the key, and a second mark of the same name returned none.
- **Step 3, the reclaim.** For the marker's key, each function of `SESSION_CHILDREN` deletes its rows, at most `DESTROY_CHUNK` to a `commit`, until it returns fewer than it was asked for. Then one `commit` deletes the marker.
- **The answer** is `True` when step 2 marked a row and `False` when there was none. When step 3 fails or the call is cancelled after step 2, the removal stands, the answer is still `True`, one `WARNING` is logged on `vfs.kernel_store`, and the next destroy pass reclaims the marker (decision 13).
- **A name removed and used again** is a new session (decision 6). A call through a handle in another process, a moment after the removal, stores one. A removal ends what was stored; it does not bar the name.
- A handle has no way to remove its session, and `delete` on a handle stays the file verb. It joins `MANAGEMENT_METHODS`, with a synchronous twin through `_await`.

| Statements | Case |
|---|---|
| 0 | a caller that is not the system authority, or an unlawful owner key or id |
| 1 | no session of that name |
| 3, in three commits | a session with subjects: the mark, its subjects, the marker |

Reason: the two rulings. The source removed in the same two steps by the owner alone (its decision 14); the caller changes and the steps stand. The marker is kept because a session's dependent rows are reclaimed in chunks, and the mark is the one instant at which the session is gone.

### 13. Two destroyers end what expired and reclaim every marker

The kernel registers both in its constructor with `register_destroyer`, in this order, and a pass calls each in a `commit` of its own with `DESTROY_CHUNK` until a call removes nothing (`destroy.py:8-11`):

- **`"sessions_expired"`,** registered only when `session_lifetime` is not `None`. One statement, with `cutoff = now - lifetime`: `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE removed_at IS NULL AND last_used_at <= :cutoff AND session_key IN (SELECT session_key FROM vfs_sessions WHERE removed_at IS NULL AND last_used_at <= :cutoff ORDER BY last_used_at LIMIT :limit)`. It returns the rows marked. The outer statement checks both conditions again, so a row a use touched since the inner read is not marked, and two passes at once mark each row once. Run: both engines read it through `ix_vfs_sessions_last_used_at`.
- **`"sessions_removed"`,** always registered. It reads at most `limit` of the oldest markers' keys through `ix_vfs_sessions_removed_at`. For each, in that order, it calls each function of `SESSION_CHILDREN` with the limit left. The markers whose every function returned fewer rows than it was asked for are deleted in one `DELETE ... WHERE session_key IN (...)` at the end. It stops when the limit is spent, and returns child rows and markers removed together.

Nothing scans either table: every removal reads by an index, a chunk to a `commit`, and only when a host calls `fs.destroy()` or `fs.remove_session()`. No count of sessions is capped.

| Row | Kept until | Removed by |
|---|---|---|
| a session, lifetime set | a destroy pass after `last_used_at + session_lifetime`, or its removal | `sessions_expired`, or `fs.remove_session` |
| a session, no lifetime | its removal | `fs.remove_session` |
| a marker | its dependent rows are reclaimed | `remove_session`'s step 3, or `sessions_removed` |

Reason: rule 8, a table that expires has a destroyer, and the source's decisions 15 and 16 less the freeing of an id for another owner, which ruling 2 leaves with no meaning.

### 14. `SESSION_CHILDREN` orders the reclaim, and each later part adds to it

```python
SessionChild: TypeAlias = Callable[[KernelStore, Transaction, int, int], Awaitable[int]]   # (store, transaction, session_key, limit) -> rows deleted
SESSION_CHILDREN: tuple[SessionChild, ...] = (remove_subjects,)
```

`remove_subjects` is `delete_where(session_subjects, key=(session_key, principal_id), where=session_key == :k, limit=limit)`. Parts 5 and 6 add `remove_stamps` and `remove_turns` before it, each in its own landing, so the order is always: the rows that name other rows of the session, then the subjects, then the marker.

Two rules bind what a session keeps outside the kernel store, which is its folder in part 3:

- **It is ended before the mark, and never by a marker.** A marker has no name, and its name may already be another session's, so nothing outside the store is found from a marker. Part 3 adds the ending of a folder before step 2 of a removal and before `sessions_expired` marks a row, in its own landing. Both marks are in calls of their own and never inside another record's transaction, so there is a place for it.
- **Decided 2026-12-12** (the plan's ruling 11, second half): a call through a session may delete the files and the directories inside its folder. It never removes the folder itself, its owner's directory or `/tmp`. Only the kernel makes and removes those, in a removal or an expiry. Part 3 owns the rule and its test; it is stated here because the same answer made it.

Reason: one order, written once, for a removal and for the destroy pass; and the dead-key rule of decision 5 is what makes a reclaim by key complete.

### 15. What each management call returns and raises

| Call | Returns | Raises |
|---|---|---|
| `session.exists()` | `bool` | `VFSError` with the store's fact |
| `fs.sessions(...)` | `SessionPage` | the class of `vfs.permission_denied` for a caller that is not the system authority; `ValidationError`, `vfs.invalid`, for a bad `owner_key`, `after` or `limit`, or both filters; `VFSError` with the store's fact |
| `fs.remove_session(...)` | `bool` | the class of `vfs.permission_denied`, as above; `TypeError` or `ValidationError` for an unlawful owner key or id; `VFSError` with the store's fact |

The store's fact is `KernelStoreUnavailable.error`, raised as `exception_for_kind` maps its kind, with an `Outcome` that carries it. The refusal of a caller is checked first, so a named caller learns nothing of the store. On the synchronous face each goes through `_await`, which raises `RuntimeError` on a closed facade. No error kind is added. A use, unlike these three, never raises: it is written behind.

Reason: the source's decision 18, with the refusal ruling 11 adds.

### 16. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/models/kernel_rows.py` | the two tables, the two fields of `KernelTables`, the format number |
| `src/vfs/session_records.py`, new | `SessionRef`, `session_ref`, `check_owner_key`, `SessionInfo`, `SessionPage`, the three constants, `use_window` |
| `src/vfs/kernel_store/sessions.py`, new | `SESSION_USE`, `write_uses`, `resolve`, `find`, `sessions_page`, the mark, `SESSION_CHILDREN`, `remove_subjects`, the two destroyers |
| `src/vfs/base.py` | `session_lifetime`, the registration of the kind and the destroyers, `_session_used`, `sessions`, `remove_session` |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | the slots `_ref` and `_used_at`, the mark before each forwarded call, `exists` |
| `src/vfs/sync.py` | `session_lifetime`, `sessions`, `remove_session` |
| `src/vfs/ops.py`, `src/vfs/__init__.py`, `src/vfs/authority.py` | the two management methods; `SessionInfo`, `SessionPage` and `owner_key` exported; the docstring of `owner_key` |

No statement of this part is in `vfs.base` or `vfs.session`, by rule 2.

## Cost

Sessions are about 3,500 a day and agent verb calls about 150,000 a day (the plan, "Cost").

- **Per verb call, through a handle: no statement.** One reading of the store's clock and a comparison, and about once a request one row put in the buffer. A read never waits on the store.
- **Per mark, about 14,000 a day, on the store's own task:** one read by the unique index. The first write of a session adds three statements, about 10,500 a day. A touch is one `UPDATE` at most once an hour for each session in use. In all about 28,000 statements a day off every caller's path, where the source put 37,500 reads and up to 48,000 writes on it.
- **Per batch:** a flush of any number of sessions is the same statements, cut by `key_chunks` at two binds a pair and by `row_chunks`. A flush takes at most `FLUSH_ROWS`, 1,024, rows (`behind.py:44`).
- **Rows standing at a year:** about 1,280,000 session rows and about as many subject rows, with four indexes on the first table and two on the second. By the columns' widths that is about half a gigabyte; it was not measured.
- **Per corpus, the destroy pass:** at a steady state about 3,500 sessions pass their lifetime a day, one chunk of each destroyer.
- **Per lock.** On Postgres a first write waits only for a rival's uncommitted insert of the same name. The read of `resolve` holds its rows `FOR KEY SHARE` until the flush commits; only the mark of one of those sessions waits for it, and a touch, a plain read and another flush do not (run). On SQLite a flush and a mark are writers of the root's file and take their turn with the mount's own writes, each for the length of one commit; the flush is on the store's task and no caller waits for it. A removal is a writer on its caller's path, a call only the system authority makes. No table lock is taken, and no read verb issues a statement.

## Left as it is

- **`fs.session(...)` and the handle's verbs.** Their arguments and answers do not change. A handle still stores no right.
- **The buffer and its bounds.** `FLUSH_ROWS`, the capacity and the task are the store's.
- **`upsert_rows`.** It gains no predicate; decision 2 frees a name by a null `id`.
- **One constant for the year.** `SESSION_LIFETIME`, spec 2's `LOG_LIFETIME` and the trash's days are three constants in three layers, two of them not on `dev`. They are left apart; the reference page states the one period.
- **A count of sessions for each owner.** None is kept, and none is capped.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; the nodes named "Postgres leg" run there alone.

- `tests/models/test_kernel_rows.py::test_the_family_holds_the_two_session_tables_and_their_indexes`: the columns, the unique constraint, the four indexes of the first and the two of the second, by name. The pinned format number moves by one.
- `tests/test_session_records.py::test_a_ref_holds_the_owner_key_the_id_the_actor_and_the_sorted_distinct_subjects`, `::test_the_window_is_an_hour_or_half_a_shorter_lifetime`, `::test_an_owner_key_is_sixty_four_lower_case_hexadecimal_characters`.
- `tests/kernel_store/test_sessions.py::test_two_owners_that_say_one_id_have_two_rows`.
- `::test_the_first_resolve_of_a_session_sends_four_statements_and_writes_one_row_for_each_subject`, `::test_the_system_authoritys_first_resolve_sends_three`, `::test_a_resolve_inside_the_window_sends_one_statement_and_writes_nothing`, `::test_a_resolve_past_the_window_moves_last_used_at_in_two_statements`: statements counted.
- `::test_ten_thousand_refs_resolve_in_the_statements_of_one_cut_by_the_budget`, marked `slow`: the count of statements against the budget's chunks, no row missing.
- `::test_eight_first_writes_of_one_name_at_once_leave_one_row_and_one_set_of_subjects`.
- `::test_find_writes_nothing_and_finds_no_marker`.
- `::test_a_name_removed_and_used_again_is_a_new_key_with_none_of_the_old_rows`.
- `::test_the_expiry_marks_only_rows_past_the_lifetime_oldest_first_a_chunk_at_a_time`, `::test_a_row_touched_before_the_expiry_runs_is_not_marked`, `::test_no_lifetime_registers_no_expiry`.
- `::test_the_reclaim_deletes_a_markers_children_before_the_marker_and_leaves_a_marker_whose_children_remain`.
- `::test_a_page_walks_every_session_in_key_order_and_shows_no_marker`, `::test_a_page_of_one_subject_holds_only_sessions_made_for_that_person`, `::test_a_page_of_one_owner_holds_only_that_owners`, `::test_a_page_is_two_statements_whatever_its_filter`.
- Postgres leg: `::test_the_mark_waits_for_a_transaction_that_resolved_the_session`, seen as a waiting lock in `pg_stat_activity` and then as a mark that returns once the transaction commits; `::test_a_touch_and_a_plain_read_do_not_wait_for_it`; `::test_a_resolve_that_waited_for_a_mark_is_given_no_key`.
- `tests/base/test_session_handle.py::test_every_forwarded_call_of_a_handle_marks_its_session`: a walk over the public coroutines of `AsyncSession` less `exists`, so a method added later cannot forget the mark.
- `::test_a_call_through_a_handle_puts_one_row_behind_and_sends_no_statement`, `::test_a_second_call_inside_the_window_puts_nothing`, `::test_a_read_through_a_handle_calls_put_behind_and_nothing_else_of_the_store`, `::test_a_refused_call_still_marks`.
- `::test_exists_is_false_before_a_use_true_after_one_and_false_after_a_removal`, `::test_exists_is_not_a_use`.
- `tests/base/test_session_management.py::test_no_caller_but_the_system_lists_or_removes_and_none_sends_a_statement`: the leak test. A named caller asking for its own sessions, a named caller asking for another's, an anonymous caller and a named `default_authority` are each refused `vfs.permission_denied` with zero statements counted, on `sessions` and on `remove_session`.
- `::test_the_system_lists_every_owners_sessions_with_their_actor_and_subjects`.
- `::test_a_removed_session_leaves_no_row_in_either_table_when_the_call_returns`, `::test_a_removal_of_no_session_answers_false_in_one_statement`, `::test_a_removal_that_fails_after_the_mark_stands_and_destroy_reclaims_it`.
- `::test_a_session_past_its_lifetime_is_listed_and_found_until_destroy_ends_it`, `::test_a_use_renews_a_session_past_its_lifetime`, `::test_destroy_ends_the_sessions_past_the_lifetime_and_no_younger`.
- `::test_session_lifetime_is_none_or_a_timedelta_above_zero`.
- `tests/test_sync.py`: the twins of `exists`, `sessions` and `remove_session`. `tests/test_ops.py`: the two names in `MANAGEMENT_METHODS`. `tests/test_package.py`: the three exported names. `tests/lint/test_code_shape.py`: the rung of `vfs.session_records`.

No test reads a clock: the store's clock is set, and statements and rows are counted.

## Scope

In: the files of decision 16; `tests/models/test_kernel_rows.py`, `tests/test_session_records.py`, `tests/kernel_store/test_sessions.py`, `tests/base/test_session_handle.py`, `tests/base/test_session_management.py`, `tests/test_sync.py`, `tests/test_ops.py`, `tests/test_package.py`, `tests/lint/test_code_shape.py`; the pages under "What the docs must say".

Out:

- A session's folder, its right, and the ending of a folder before a mark: part 3.
- Saved output: part 4. Stamps: part 5. Turns, and a session row's turn counter: part 6. A fork and the lineage columns: part 8.
- A session's waiting jobs: the spec that builds the job.
- A principal's display name on a listing: [its own spec](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md).
- A shell command or an MCP tool that lists or removes sessions: none is made.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md).** "The Owner": a session is its owner and its id; two owners that say one id have two sessions; the refusal for a taken id is removed. "List and Remove Sessions": the two signatures of decisions 11 and 12, that only the system authority calls them, the fields of `SessionInfo`, and that a removal leaves nothing. "Limits": `session_lifetime` is one year. The lifetime is a floor, and a host that never calls `fs.destroy()` keeps every session.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md).** Its listing example runs as the system authority with `owner_key=` or `subject=`; "a session does not expire" becomes one year after its last use; the same id for two owners is two sessions.
- **`documentation/maintainers/kernel-store.md`.** Rule 4 gains the exception of decision 9. "Not built yet" loses the session and names the kind `session_use` and the two destroyers. A paragraph states the dead-key rule of decision 5 for every later table of a session.
- **Docstrings.** Both constructors, for `session_lifetime`. `fs.destroy`, which already names sessions. `owner_key`, its last sentence. `AsyncSession`, that a call marks its session used and that `exists` does not.
- **The reference pages** that list exported names gain `owner_key`, `SessionInfo` and `SessionPage`.

## Earlier decisions this reverses

- **The session's row spec, decisions 12 and 14 and its choice 3:** a named caller lists its own sessions and removes its own. Ruling 11.
- **The same spec, decisions 4 and 5:** a session is first stored by a claim on a changing call, and a read through a handle marks nothing. Decision 4 here.
- **The same spec, decision 8:** a window of five minutes. Decision 7.
- **The same spec, decision 13, "gone at once to its owner", and the kernel store's rule 4 for a session:** an expired row reads as absent. Decision 9.
- **`owner_key`'s docstring,** "never accepted from a caller". Decision 11.

## Not checked

- Nothing of `src/` was changed or run. The probe ran the statements as text, through `sqlite3` and `psycopg`, and not through the kernel store's members.
- The probe ran on Postgres 16 alone. Postgres 15, 17, 18 and 19 were not run; `FOR KEY SHARE` has been in every version since 9.3.
- The Postgres plans were read on 200,000 rows whose owner keys were all distinct. The plan of a read by pairs for one owner of very many sessions was not read.
- That a flush which carries one name Postgres cannot store drops every use in it was read from the store's docstring (`behind.py:13-16`) and not run.
- Whether an authority's count of subjects is bounded was not read. A page returns every subject of each session it lists.
- The half gigabyte at a year is arithmetic over column widths.
- How a use written by another process between a removal's steps reads to an operator was reasoned and not run.
- This part has not been reviewed.

## One line

A call through a handle stores its session behind it under the owner key and the id, with a row for each person; a session lasts a year after its last use; and only the system authority lists sessions or removes one, at once.
