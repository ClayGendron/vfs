# A session's row is kept under an id unique across the file system, and is tied to the authority it was made for

A draft, written on 2026-12-06 as the second cut of [the session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md), whose first cut, the handle, is built and reviewed on the branch `a-session-is-stored-named-and-forked`. It is not reviewed, and nothing of it is built. It was checked against that branch at `b53dbe7f`, which holds `dev` merged in, and every `path:line` below is at that commit. It serves roadmap story K10 at gate b, as rank 52 of [the ranked backlog](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md), and is spec 2 of the nine [the overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) maps. It carries the first draft's decisions 13 to 22, 27 and 28, read at `git show a8861e6e:agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` and cited as "draft decision N", rewritten to rulings 11, 40, 41, 44, 45 and 74 of [the write-up of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), to the ruling of 2026-11-23 on `session_lifetime`, and to the kernel store as built. One probe of 2026-12-06, `probes/probe_session_rows.py`, ran the row's statements on a real `KernelStore` over a SQLite file, with this worktree's `src` first on `PYTHONPATH` and the main checkout's native extension linked into it (no Rust differs); its output is quoted beside each claim it supports.

## The outcome wanted

A host asks for `s = fs.session(authority, "conv_7")` at the top of a request, which still does no I/O. The first call made through any handle for that id is what stores the session: its row is written behind, in the kernel's store, and from then on the id belongs to that authority in the whole file system, in every process that shares the root's database. Any process that asks for the same id with the same authority reaches the same row. Another authority that makes a call through a handle for that id is answered `vfs.exists`, "the session id 'conv_7' is in use", and nothing is dispatched; it reaches nothing of the session. A host lists its sessions with `fs.sessions(authority)`, asks `await s.exists()`, and removes one with `fs.remove_session(authority, id)`. A session never expires unless the host sets `session_lifetime`, and with one set it is gone that long after its last use. In steady state a call through a handle adds no statement and no wait to the call.

## Builds on

- **The first cut: built and reviewed, on `a-session-is-stored-named-and-forked`.** `fs.session(authority=None, id=None)` (`src/vfs/base.py:677-695`, `src/vfs/sync.py:265-272`); the handle `AsyncSession(fs, authority, id)` with slots `_authority`, `_fs`, `_id` (`src/vfs/session.py:66`) and 26 public coroutines, `cli` (`:375`) and `run` (`:380`) among them; the synchronous `Session`, which wraps an `AsyncSession` and sends every verb through it (`src/vfs/sync_session.py:43-47`, `:380-382`); `check_session_id`, `new_session_id` and `session_refusal` in `src/vfs/session_ids.py:41-88`; `owner_key` and `OWNER_KEY_DOMAIN` in `src/vfs/authority.py:87`, `:412-432`. Its decisions 5 (an anonymous authority owns no session), 6 (the system authority is one owner), 10 (a taken id is refused at use, with `vfs.exists`) and 11 (a changed set of people is carried by a fork to a new id) are the shape this cut relies on.
- **The kernel store: built on `dev`.** `KernelStore` (`src/vfs/kernel_store/store.py:141`), built by the kernel with no I/O from the root's place (`:823-834`, `src/vfs/base.py:320`); `query` and `commit` (`store.py:222-242`); `upsert_rows` (`:289-325`); `key_chunks` (`:327-329`); `delete_where` (`:344-366`); `register_behind`, `put_behind`, `waiting_behind`, `discard_behind` and `drain` (`:387-445`); `register_destroyer` and `destroy_expired` (`:451-475`); `now()` and `clock` (`:214-216`, `:166`); `engine` for a test's listener (`:194-197`). A `Transaction` is SQLAlchemy's `AsyncSession` (`:109`), whose `info` dict lasts one try. `KERNEL_FORMAT_VERSION = 1` and `build_kernel_tables` are in `src/vfs/models/kernel_rows.py:27`, `:53-70`. The rules for code that keeps a record are in `documentation/maintainers/kernel-store.md:158-167`.
- **The destroy pass: built on `dev`.** Expired records leave only when `fs.destroy` of the root's trash runs `destroy_expired` (`src/vfs/base.py:1257-1265`), a `commit` of `DESTROY_CHUNK = 5_000` rows at a time (`src/vfs/kernel_store/destroy.py:41`). There is no sweeper and no timer.
- **[The spec for clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md): drafted, not built.** Its decision 4 makes a session's folder `/tmp/<id>` and its grant before the session's first shell line, and its decision 7 ends that folder for good before the id is free. Decision 13 here keeps every freeing of an id out of a record's transaction, where that spec can end the folder first, and decision 7 gives it the synchronous claim it needs before it grants a folder.
- **Specs 3, 4, 5, 7 and 8: drafted, not built.** They store their records under a session's row through `resolve` and `find` (decision 7), and add their rows' removal to `SESSION_CHILDREN` (decision 12). What each must change for this cut is under "Needs other specs meet". Spec 4 builds `fork`; decision 15 fixes the rule and the row it makes.

Build order: the first cut, then this cut, then specs 3, 4, 5 and 7 in their own order.

## Terms

- **Row.** The one row of `vfs_sessions` that stores a session.
- **Holder.** The owner key on the row under an id, live or expired: the owner the id belongs to.
- **Proof.** What one process knows about an id without a statement: the holder it last read or wrote, and when, by the store's clock (decision 5).
- **Window.** How long a proof is trusted and how often a row's `last_used_at` is moved: five minutes, or half the lifetime when that is less (decision 6).
- **Use.** A row of the kind `SESSION_USE`, put behind by a call through a handle, which claims the id or moves its `last_used_at` when the flush writes it (decision 6).
- **Marker.** A row whose `id` is null: a session that was removed or expired, kept until its dependent rows are reclaimed (decision 12).

## What the code does today

Read at `b53dbe7f`; "run" is the probe of 2026-12-06.

| Fact | How it is known |
|---|---|
| A handle holds the file system, the authority and the id, and every verb is the kernel's call with `authority=` filled in. Nothing is stored. | Read, `src/vfs/session.py:66-90`, `:95-403` |
| The kernel store makes one table, `vfs_kernel_meta`, at first touch, and refuses a store of another format with `vfs.unavailable.schema`, naming the tables to drop in drop order. | Read, `kernel_rows.py:53-70`, `store.py:720-787` |
| A root storage with no `record_place` gets a store in a second SQLite database in memory, and a store in memory beside a mount on a durable database logs one `WARNING` at its first write. | Read, `store.py:121-125`, `:814-834`, `:855-858` |
| On SQLite a `query` begins with a plain `BEGIN`, and a `commit` with `BEGIN IMMEDIATE`, which waits behind the file's writer. On Postgres every store transaction runs at READ COMMITTED. | Read, `store.py:222-242`, `:632-640` |
| `put_behind` sends nothing and awaits nothing, and a keyed kind's row replaces the waiting row of its key. `waiting_behind` by key is a dictionary lookup. | Read, `store.py:395-422`, `behind.py:145`, `:293-302`, `:344` |
| A flush holds at most `FLUSH_ROWS = 1_024` rows, the buffer at most `BEHIND_CAPACITY = 16_384`. | Read, `behind.py:44`, `:47` |
| `INSERT ... ON CONFLICT (id) DO NOTHING` through `upsert_rows(key=("id",), update=())` is the arbiter: eight concurrent claims of one id by eight owner keys, each a read, an insert where absent and a read, left 1 row and 1 owner, with 1 `INSERT` in all. | Run, three times |
| A first claim is three statements: `SELECT`, `INSERT`, `SELECT`. | Run |
| Two rows with a null `id` stand under the unique constraint on `id`. | Run, SQLite; on Postgres it is the documented default of `NULLS DISTINCT` and is run by the Postgres leg |
| `UPDATE ... RETURNING session_key, last_used_at` marks a row in one statement on SQLite, and the freed id is then taken by another owner key in 3 statements. | Run |
| With `vfs_sessions` added, the family's drop order is `('vfs_sessions', 'vfs_kernel_meta')`. | Run |
| The mount's schema format is `SCHEMA_FORMAT_VERSION = 29`, in `src/vfs/models/rows.py:138`; the kernel's is `KERNEL_FORMAT_VERSION = 1`, in another constant and another meta table. | Read |
| `owner_key` is a SHA-256 over JSON of the actor and the sorted subjects; a `Principal`'s `sub` may hold a NUL or a lone surrogate, which Postgres cannot store in a text column. | Read, `authority.py:91-92`, `:412-432` |
| `src/vfs/base.py` is 3,232 lines and held at that count. | Read, `tests/lint/allowlist.py:31` |

## The problem

A unique id is a name another caller can take, and a session that is never stored cannot hold its name. Until a row exists, two authorities can each use one id, and the first cut can only promise the refusal. The row must be made early enough that the id is held from its first use, and the check that refuses another owner must cost the 150,000 verb calls a day of the reference deployment nothing in the steady state, since about three calls in four are reads and a read never waits on a writer. A store the root names may be a file, a Postgres schema or memory, so the design must hold on each.

## Decisions

### 1. The rows live in the kernel's store, in the place the root storage names, and every file system has one

Ruling 40 makes an id unique across the whole file system. A file system has one kernel store, built in its constructor from its root storage's `record_place` (`src/vfs/base.py:320`), whatever is mounted beneath the root. So the session table lives there and nowhere else:

| The root storage | Where `vfs_sessions` is | Who shares one id space |
|---|---|---|
| a SQLite file | that file, in a table of its own | every process that opens the file as its root |
| Postgres | the root's database and schema | every process on that schema |
| in memory, or a storage that names no place (an object store, a storage of a host's own) | a second SQLite database in memory | this process alone |

The kernel finds it as it finds every record: `self._kernel_store`, private, never returned by a public method. A mount beneath the root is never asked, so a file system of many mounts has one table and one id space. A file system whose records are in memory still gives a handle, still stores, refuses and lists its sessions with the same statements, and loses them with the process; the store's existing `WARNING` (`store.py:121-125`) already names the case where a mount outlives them. A storage that wraps another kernel is a mount like any other, and the far kernel's sessions are its own.

Reason: the kernel store spec's ruling of 2026-11-23 put every record in the root's place, and the id space must be one space for ruling 40 to hold.

### 2. `vfs_sessions` holds one row per session, unique by its id, on both engines

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, `Identity()`, primary key, `sqlite_autoincrement=True` | handed out by the engine and never reused, as `vfs_entries`' key is (`src/vfs/models/rows.py:410`, `:510`) |
| `id` | `BytewiseString(255)`, null | the id, decision 8 of the first cut; null once the row is a marker |
| `owner_key` | `BytewiseString(64)`, not null | `owner_key(authority)`, the holder |
| `actor` | `Text`, not null | the actor's `sub`, for the system authority's listing |
| `subjects` | `Text`, not null | the subjects' distinct `sub` values, sorted, as `json.dumps(names, ensure_ascii=False, separators=(",", ":"))` |
| `created_at` | `DateTime(timezone=True)`, not null | when the row was made |
| `last_used_at` | `DateTime(timezone=True)`, not null | moved at most once a window, decision 6 |
| `removed_at` | `DateTime(timezone=True)`, null | set when the row becomes a marker |

- **Constraints and indexes.** `uq_vfs_sessions_id`, a unique constraint on `id` alone; nulls are distinct on both engines (run on SQLite), so markers never meet. `ix_vfs_sessions_owner_id` on `(owner_key, id)`, for a named owner's listing. `ix_vfs_sessions_last_used_at` on `last_used_at`, for the destroyer of decision 12. `ix_vfs_sessions_removed_at` on `removed_at`, partial where it is not null on both engines, as `rows.py:217-224` writes a partial index. No foreign key, as no table in the tree has one.
- **`BytewiseString`** (`rows.py:170`) pins `COLLATE "C"` on Postgres, so a listing ordered by `id` is byte order on both engines. 255 is the id's limit in UTF-8 bytes, which on Postgres is at most 255 characters and fits `varchar(255)`.
- **Names are stored as they can be.** Before a row is put, `actor` and `subjects` have each NUL and each lone surrogate replaced by U+FFFD, as the action log does with its text (its spec, `agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md:231`). They are for display; the identity is `owner_key`, which is computed from the names as they are. Reason: one value Postgres refuses would fail the whole flush it rides in.
- **The lineage columns are not here.** `parent_id`, `fork_before`, `fork_number` and `turn_counter` are spec 4's, added by its landing with its own format bump (decision 15). Nothing in this cut writes or reads them.
- **The table joins `build_kernel_tables`,** and `KernelTables` gains the field `sessions`. Its name begins `vfs_session`, one of `KERNEL_TABLE_PREFIXES` (`kernel_rows.py:30`).
- **`KERNEL_FORMAT_VERSION` becomes 2.** A store of format 1 is refused at first touch with `vfs.unavailable.schema`, and the refusal names `vfs_sessions, vfs_kernel_meta` in that order (run). No migration is written: the design is not released, and the kernel store's rule is that nothing migrates a kernel table (`documentation/maintainers/kernel-store.md:42`). A store of format 1 holds only its meta row, so dropping it loses nothing.

Reason: draft decision 13, cut to the columns this cut writes, keyed by `id` alone by ruling 40.

#### The format numbers this collides with, and how the later one renumbers

The branch `a-file-carries-its-executable-bit` (its spec's decision 3) and the spec for a keyed call's stored answer (`agents/2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md`, decision 5, on the branch `request-key-is-an-argument-of-every-keyed-verb-at-the-router`) each move the **mount's** `SCHEMA_FORMAT_VERSION` from 29 to 30 (`src/vfs/models/rows.py:138`). This cut moves the **kernel's** `KERNEL_FORMAT_VERSION` from 1 to 2 (`kernel_rows.py:27`). They are two constants, two meta tables and two refusals, so this cut does not collide with either of those two. Those two collide with each other: whichever merges second into `dev` sets `SCHEMA_FORMAT_VERSION` to the value on `dev` plus one, 31, and changes nothing else. This cut collides with every change that adds or changes a kernel table: the action log's `vfs_calls` and specs 3, 4, 5, 7 and 8. The rule is the same: the constant is one line, so the two meet as a merge conflict there; the change that merges second takes the value on `dev` plus one, and updates `tests/models/test_kernel_rows.py`'s pinned value and the tests that list the tables to drop. The pull request of this cut says which number it took.

### 3. A handle names its session by a `SessionRef`, worked out once with no I/O

```python
class SessionRef(NamedTuple):
    owner_key: str
    id: str
    actor: str
    subjects: tuple[str, ...]

    @property
    def scope(self) -> tuple[str, str]: ...   # (owner_key, id)

def session_ref(authority: Authority, id: str) -> SessionRef: ...
```

`session_ref` computes `owner_key(authority)`, takes `authority.actor.sub` and `authority.subject_names`, and does no I/O; the handle's constructor calls it once, after its checks, into a fourth slot, `_ref`. The scope keeps the owner key, so a removal withdraws and waits for this owner's waiting rows alone, never another owner's under the same id.

`SessionRef`, `session_ref`, `SessionInfo`, `SessionPage` (decision 10) and `taken_refusal` (decision 4) live in a new module, `src/vfs/session_records.py`. It imports `vfs.authority` and `vfs.results` alone, and sits on the rung of `vfs.session_ids` (`tests/lint/test_code_shape.py:78`), which it does not import, so `vfs.kernel_store` above may import it. `SessionInfo` and `SessionPage` join `vfs.__all__`.

Reason: draft decision 14's ref, which every later spec already names.

### 4. Every call through a handle whose id another owner holds is refused with `vfs.exists`, and the refusal is not hidden

Every one of the 26 public coroutines of `AsyncSession` begins with the owner check of decision 5 before it calls the kernel. On the synchronous face every verb goes through those coroutines (`sync_session.py:380-382`), so the check is the same on both faces.

- **The answer.** A verb returns `Result(ops=(op,), errors=[taken_refusal(id)])`, and `cli` returns `refused_line(taken_refusal(id))` (`src/vfs/shell/host.py:203`). Nothing is dispatched, no mount is called, and nothing is put behind.
- **The error.** `taken_refusal(id) -> ResultError` is `classified(ErrorKind.exists, detail=...)` with the detail "the session id <repr of id> is in use; a session id is unique across the file system, so choose another, or fork the session to a new id when the people it acts for change". It carries no `path` and no data: it names no owner, no time and nothing stored. The id's repr is bounded by its 255 bytes. Its retry class is `never` (`src/vfs/result_errors.py:200-205`). A caller that must raise it, as spec 4's `start_turn` does, raises `WriteConflictError`, the class `exception_for_kind` maps `vfs.exists` to (`src/vfs/exceptions.py:53`, `:75`).
- **Not hidden.** The rule of hidden rows is that a path the caller may not see answers `not_found` exactly as an absent one (`src/vfs/storage/backends/database/rights.py:697-699`). It is a rule about entries on paths, and a verb through a handle refused as `not_found` would name a file that may well exist. An id unique across the file system cannot be both held and answered as free: the caller's only remedy is another id, so it must be told the id is taken, as a name taken at sign-up is. What it learns is that the id is in use, which ruling 40 already makes knowable; it learns nothing of the session. The first cut's docs already say an id is not a secret (its "What the docs must say").
- **`exists()` answers for the caller's own session** (decision 9): it is `False` for an id another owner holds, and the next call through the handle is refused.

Reason: the first cut's decision 10, which promised the refusal and the kind, and ruling 40.

### 5. The check costs no statement once this process holds a proof, and one plain read when it holds none

A proof is a process's memory of who holds an id. The kernel holds one `OwnerProofs`, built in its constructor beside its store, and the check reads it first.

```python
SESSION_PROOFS: Final = 4_096   # proofs one kernel keeps, least recently used out first

class OwnerProofs:
    def holder(self, id: str, *, now: datetime, window: timedelta) -> str | None: ...   # a fresh proof's holder
    def prove(self, id: str, holder: str, *, at: datetime) -> None: ...
    def forget(self, id: str) -> None: ...
    def clear(self) -> None: ...
```

The check, `owner_check(store, proofs, ref, *, lifetime) -> ResultError | None`, for one call, with `now = store.now()` read once and the window of decision 6:

| What the process knows | Statements | Put behind | Answer |
|---|---|---|---|
| a fresh proof that this owner holds the id | 0 | nothing | go on |
| a proof that this owner holds the id, older than the window | 0 | one use | go on |
| no fresh proof, and a use of this owner for the id waits behind (`waiting_behind(SESSION_USE, keys=[(id,)])`) | 0 | nothing | go on |
| a fresh proof that another owner holds the id | 0 | nothing | refused |
| none of these | 1 `SELECT owner_key, last_used_at FROM vfs_sessions WHERE id = :id` in a `query`; the answer is proved | see below | see below |

What the read finds:

- **This owner's row, live.** Proved at `now`. One use is put when `last_used_at` is older than the window. Go on.
- **This owner's row, expired** (decision 11). Proved as absent: one use is put, whose flush ends the old session and makes a new one. Go on.
- **Another owner's row, live or expired.** Proved as that owner's at `now`. Refused.
- **No row.** One use is put, which claims the id when its flush lands (decision 6). Go on.

- **A read never waits on a writer.** The one statement is a `query`: a plain `BEGIN` on SQLite, which runs beside the file's writer in WAL, and READ COMMITTED on Postgres, which takes no lock. The single exception is the store's first touch, once for each store in a process, which on SQLite opens a `BEGIN IMMEDIATE` to make the tables (`store.py:720-742`); that is the store's existing cost, paid by whatever first touches it.
- **A store that cannot answer refuses the call.** A `KernelStoreUnavailable` from the read is answered with its own error, kind and words (on a closed file system, `vfs.unavailable.backend`, "the filesystem is closed", which is what the first cut's decision 13 gives), and nothing is dispatched. A check that cannot prove the holder does not let the call through (choice 4).
- **A proof goes stale only across processes, and only for a window.** In the process that frees an id, `remove_session` forgets it and a destroy pass clears every proof (decisions 12 and 13). Another process trusts what it proved for at most one window. Through that window a proof that is out of date can let one owner's plain verb calls go on under an id another owner has since taken, or refuse an id that has since been freed. Neither reaches a session: a verb call carries only its own authority's rights, which a session never widens (first cut, decision 4), and every record a later spec stores is written through `resolve`, which reads the holder in the record's own transaction (decision 7).
- **The bound is memory, not sessions.** 4,096 proofs is a day's sessions of the reference deployment in one process; a proof pushed out costs one read when its id is used again. It caps nothing a host can do.

Reason: the owner's bar that every call through a taken id is refused, met with no statement in the steady state. One read for each verb call was the alternative, at 150,000 reads a day, and the proof makes it one read for each session a process meets.

### 6. A session's row is first written by the first call through a handle, written behind, and the unique index decides between two owners

`fs.session` does no I/O and stays so. The first call through a handle that finds no row puts one use behind; that is the first call that writes the row. No verb writes anything synchronously for a session.

```python
SESSION_TOUCH_SLACK: Final = timedelta(minutes=5)

def touch_window(lifetime: timedelta | None) -> timedelta:   # SESSION_TOUCH_SLACK, or lifetime / 2 when less

def session_use_kind(proofs: OwnerProofs, *, lifetime: timedelta | None) -> BehindKind:
    # BehindKind(name="session_use", write=<resolve with create=True, touch=True>, key=("id",))

store.put_behind(use_kind, [{"owner_key": ..., "id": ..., "actor": ..., "subjects": ...}], scope=ref.scope)
```

- **The kind** is keyed by `id`, so many calls through one session wait as one row, and two owners in one process who name one id at once leave one waiting row, the later. The kernel registers it once, in its constructor, after every kind that makes rows (none at this landing; spec 3's `STAMPS` and `STAMP_TRIMS` are registered before it).
- **Its `write`** is `resolve(store, transaction, refs, create=True, touch=True, lifetime=lifetime)` over the flush's rows (decision 7). Its result is written into the proofs: for each id, its holder at the flush's `now`.
- **The arbiter** is one statement: `INSERT INTO vfs_sessions (...) VALUES (...) ON CONFLICT (id) DO NOTHING`, through `upsert_rows(key=("id",), update=())`, followed by a read of the ids it was given. No table lock is taken and no read waits. On Postgres at READ COMMITTED, a second insert of one id waits for the first transaction's commit, inserts nothing, and its read, a new statement, sees the committed row; when the first rolls back, the second inserts. On SQLite the store has one writer, so the second flush begins after the first commits. Either way exactly one owner holds the row. Run on SQLite: eight concurrent claims by eight owner keys left 1 row and 1 owner. The Postgres leg runs the same test.
- **The loser.** Its rows are dropped from the flush, and the flush logs one `WARNING` on `vfs.kernel_store` with the count of ids lost and no id. Its process now holds a fresh proof that another owner holds the id, so its next call through that id is refused with `vfs.exists` (decision 4) with no statement; a loser in another process is refused at its next call by the read of decision 5. The calls it made before the flush landed were made while no row held the id, so nobody held it then: they were answered as they would be with no session, and they stored nothing of a session.
- **A use that is dropped** (by the buffer's bound, a crash, or a flush that can never land) leaves the id unclaimed, and the next call through the handle reads and claims again. That is the kernel store's test for a record that may be dropped (`documentation/maintainers/kernel-store.md:118`).
- **The touch** moves `last_used_at` to `now` when it is older than the window, at most once a window for each process that puts uses, and a use is put at most once a window for each session and process (decision 5). With a lifetime set, the window is at most half of it, so a session in use never expires between two touches.

Reason: draft decision 17, which wrote a use behind and refused to let it make a row, is reversed: under ruling 40 an id must be held from its first use, or two owners use one id until one of them stores a record. Writing it behind keeps the verb's own path free of any write.

### 7. `resolve` and `find` read and write the row for every record, and see when an id is held by another owner

```python
class Resolved(NamedTuple):
    keys: dict[str, int]    # by id, for each ref whose live row this ref's owner holds
    taken: frozenset[str]   # the ids another owner key holds, live or expired

async def resolve(
    store: KernelStore, transaction: Transaction, refs: Sequence[SessionRef], *,
    create: bool, lifetime: timedelta | None, touch: bool = False,
) -> Resolved: ...

async def find(store: KernelStore, transaction: Transaction, ref: SessionRef, *, lifetime: timedelta | None) -> int | None: ...
```

They live in `src/vfs/kernel_store/sessions.py`, with every other statement of this spec, by the kernel store's rule 2. `refs` are made distinct by id first; two refs of one id with two owner keys keep the first. `now` is read once from `store.now()`. What was found is kept in `transaction.info` under the key `"vfs.sessions"` for the rest of the try, so two records of one session in one `commit`, or two kinds of one flush, read the row once; a retry starts with an empty `info`.

1. **Read.** One `SELECT session_key, id, owner_key, last_used_at FROM vfs_sessions WHERE id IN (...)`, cut by `store.key_chunks(ids)`.
2. **End what expired, of the same owner.** With `create`, a row of the ref's owner key past its lifetime is made a marker by decision 12's step 1, in this transaction, and is then absent. Without `create` it is absent and left for the destroy pass. A row of another owner key is never touched, never changed and never returned: its id is in `taken`, live or expired.
3. **Create.** With `create`, `upsert_rows(transaction, sessions, rows, key=("id",), update=())` for the absent ids.
4. **Read again** the ids step 3 was given, by the same statement as step 1, which returns the rows it made and the rows a rival made first; a rival's is `taken`.
5. **Touch.** With `touch`, one `UPDATE vfs_sessions SET last_used_at = :now WHERE session_key IN (...)` for this owner's live rows whose `last_used_at` is older than the window, cut by `store.key_chunks`.

| Case | Statements |
|---|---|
| resolved earlier in this try | 0 |
| the row is there and no touch is due | 1 |
| the row is there and a touch is due | 2 |
| the row is absent, or another owner's, and `create` is false | 1 |
| the first write, won or lost | 3 |
| this owner's row expired, and `create` is true | 4: the read, the mark, the insert, the read |

`find` is one `SELECT` that writes nothing, for one ref: the key of this owner's live row, or `None`; safe inside a `query`. Without `create` and `touch`, `resolve` is the same read for many refs.

- **Who calls them in this cut:** the use kind's `write` (decision 6) and `exists` (decision 9).
- **Who calls them later**, each in its own landing: spec 3's stamps and spec 5's change rows (`resolve(create=True)`, and a ref in `taken` is dropped as the use's is), spec 4's `start_turn` and spec 7's stored job (`resolve(create=True)` in their own `commit`; a ref in `taken` raises `WriteConflictError` carrying `taken_refusal`), and the clipped-output spec's first folder, which must hold the id before it grants a folder, by the same synchronous `resolve(create=True)`.

Reason: draft decision 14, read by `id` alone, with the refusal of ruling 40.

### 8. A handle keeps no copy of the row's key

A handle holds its `SessionRef` and never its `session_key`; each record finds the key again, by `resolve` or `find`. The proofs of decision 5 are the kernel's, hold a holder and a time and never a key, and decide only whether a verb call may go on.

Reason: draft decision 16. A session removed in another process must not leave a handle writing under a dead key.

### 9. `session.exists()` reads one row and is not a use

```python
async def exists(self) -> bool: ...   # AsyncSession; Session.exists is its twin, through the facade's _await hop
```

It awaits `store.drain(ref.scope)`, so what this process put behind for the session is written, then runs `find` in one `query`. It returns `True` when this authority's live row is stored under the id, and `False` when there is none, when it expired, or when another owner holds the id. It puts nothing behind, touches nothing, and claims nothing, and it is not gated: asking is not a call through the session. Within one process the answer is exact, because of the drain; a call in another process a moment ago may not be stored yet. A store failure raises as decision 16 says.

Reason: draft decision 19, with the answer for another owner's id fixed by decision 4.

### 10. `fs.sessions(authority=None, *, after=None, limit=None)` returns one bounded page

```python
async def sessions(self, authority: Authority | None = None, *, after: str | None = None, limit: int | None = None) -> SessionPage: ...

@dataclass(frozen=True, slots=True)
class SessionInfo:
    id: str
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime | None   # last_used_at + session_lifetime, or None
    actor: str
    subjects: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class SessionPage:
    rows: tuple[SessionInfo, ...]
    next_after: str | None
```

`SessionPage` has `len`, iteration and indexing over `rows`, as spec 7's `JobPage` will.

| Caller | Sees | Statement | `next_after` |
|---|---|---|---|
| a named authority | its own sessions | `WHERE owner_key = :k AND id > :after ORDER BY id LIMIT :limit + 1`, a range of `ix_vfs_sessions_owner_id`; with no `after`, `id IS NOT NULL` | the last id of the page |
| the system authority | every owner's sessions | `WHERE id IS NOT NULL AND session_key > :after ORDER BY session_key LIMIT :limit + 1`, a range of the primary key | the last key, in decimal |
| the anonymous authority | nothing, with no statement | | `None` |

- `authority=None` is the `default_authority`, or else anonymous.
- It first awaits `store.drain()`, so this process's uses are written; then one statement in one `query`. With a lifetime set, each statement also carries `last_used_at > :cutoff`, `cutoff = now - lifetime`, so an expired row is never listed.
- `limit=None` is `SESSIONS_PAGE_DEFAULT: Final = 100`; a `limit` is an `int` from 1 to `INT_CEILING` (`src/vfs/params.py:71`). The extra row says whether there is more and is not returned.
- `after` is a value a page returned. For a named authority it must pass `check_session_id`; for the system authority it must be a decimal `int` of at least 0. Anything else raises `ValidationError` with one `vfs.invalid` error, built by `session_refusal`.
- Another owner's sessions are never in a named caller's page, by any `after`.
- It joins `MANAGEMENT_METHODS` (`src/vfs/ops.py:121-124`), whose docstring gains "or the kernel's own records", and the synchronous facade's twin goes through `_await` (`src/vfs/sync.py:770`).

Reason: draft decision 20, less the columns spec 4 adds (`parent`, `fork_before`, `turns`), which its landing adds to `SessionInfo` and to these statements. Article 2 of the constitution bounds every listing with a cursor.

### 11. A session never expires unless the host sets `session_lifetime`, and its expiry is worked out from its last use

**Ruled on 2026-11-23:** `AsyncVirtualFileSystem(session_lifetime=None)`, and the same keyword on `VirtualFileSystem`, which passes it to the kernel it builds. `None` means a session never expires for its age. A `timedelta` greater than zero sets one; anything else, `timedelta(0)`, a negative one, an `int` or a `float`, raises `ValueError`, "session_lifetime must be None or a timedelta greater than zero".

- **Not stored.** A session has expired when `last_used_at <= now - session_lifetime`, by the lifetime of the process that asks. A lifetime set for the first time reaches every session at once, the idle ones a host most wants removed included.
- **Gone at once.** An expired row reads as absent to its owner: `exists()` is `False`, no listing shows it, `find` returns `None`, and the next call through a handle makes a new session under the same id (decisions 5 and 7).
- **Its id stays held.** An expired row of another owner holds its id, as taken, until the owner removes it or a destroy pass frees it (decision 13). Only its own owner's next use ends it early, and then the id passes from one session of an owner to the next of the same owner, never to anyone else.
- `SessionInfo.expires_at` is `last_used_at + session_lifetime`, or `None`.

Reason: the ruling, and the first draft's open choice taken on the side that makes a lifetime take effect when it is set.

### 12. `fs.remove_session(authority, id)` removes the caller's own session, in two steps

```python
async def remove_session(self, authority: Authority | None, id: str) -> bool: ...
```

- `authority=None` is the default, else anonymous; the anonymous authority answers `False` with no statement. `id` is checked by `check_session_id` and raises as it does. The system authority removes its own sessions, as any owner does.
- **Withdraw.** `store.discard_behind(use_kind, scope=ref.scope)`, then `await store.drain(ref.scope)` for a row of a flush in flight, then `proofs.forget(id)`.
- **Step 1, one `commit`.** `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE id = :id AND owner_key = :k RETURNING session_key, last_used_at`. From that commit the id is free. A row of another owner is never matched.
- **Step 2.** For the marker's key, each function in `SESSION_CHILDREN` deletes its rows, at most `DESTROY_CHUNK` to a `commit`, until it returns fewer than it was asked for; then one `commit` deletes the marker. `SESSION_CHILDREN: tuple[Callable[[Transaction, int, int], Awaitable[int]], ...]`, `(transaction, session_key, limit) -> rows deleted`, is empty at this landing; specs 3, 5 and 4 add `remove_stamps`, `remove_changes` and `remove_turns` in that order, each in its own landing.
- **The answer** is `True` when step 1 marked a row that had not expired, and `False` when it marked an expired one or none. If step 2 fails or the call is cancelled after step 1, the removal stands, the answer is still `True`, one `WARNING` is logged on `vfs.kernel_store`, and the destroy pass reclaims the marker.
- It joins `MANAGEMENT_METHODS`, with a synchronous twin through `_await`. A handle has no way to remove its session, and `delete` on a handle stays the file verb (first cut, decision 3).

| Statements | Case |
|---|---|
| 0 | the anonymous authority |
| 1 | no row of this owner under the id |
| 2 | a row, and no child rows: the mark, then the marker's delete |

Reason: draft decisions 21 and 22, by the owner alone. A late use from another process after a removal makes a new session under the same owner and id, which is draft decision 22's "late record", and it holds nothing.

### 13. Every freeing of an id happens in a call of its own, never inside a record's transaction

An id is freed when its row's `id` is set to null. Three paths do it:

- `fs.remove_session`, by the owner alone (decision 12).
- **The destroy pass**, for a row past its lifetime, by two destroyers the kernel registers in its constructor with `register_destroyer`, in this order:
  - `"sessions_expired"`: with no lifetime it returns 0 and sends nothing. Otherwise one `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE removed_at IS NULL AND session_key IN (SELECT session_key FROM vfs_sessions WHERE removed_at IS NULL AND last_used_at <= :cutoff ORDER BY last_used_at LIMIT :limit)`, by `ix_vfs_sessions_last_used_at`; it returns the rows marked. The outer `removed_at IS NULL` makes a second pass at once on Postgres mark each row once.
  - `"sessions_removed"`: each `SESSION_CHILDREN` function for the oldest markers' keys, then `delete_where(sessions, key=session_key, where=<a marker with no child row left>, limit=..., order_by=removed_at)`, by `ix_vfs_sessions_removed_at`; it returns child rows and markers removed together, never more than its limit.
  - A destroy pass that removed or marked anything clears this process's proofs.
- **An expired row of the same owner,** inside the flush or the `commit` that resolves with `create` (decision 7, step 2). The id passes to the next session of the same owner and is never free to anyone else.

The first two run in calls of their own, so the clipped-output spec can end a session's folder before its id is freed (its decision 7), by adding that work before step 1 in its own landing. The third keeps the id, and the folder, with the same people.

Reason: the clipped-output spec's decision 7, which a freeing inside a record's commit could not meet, since ending a folder is work on a mount.

### 14. How long a row is kept

| Row | Kept until | Removed by |
|---|---|---|
| a session, no lifetime set | the owner removes it | `fs.remove_session` |
| a session, lifetime set | it expires, then the next destroy pass | `sessions_expired` |
| a marker | its children are reclaimed | `remove_session`'s step 2, or `sessions_removed` |

Nothing scans the table: every removal reads by an index, a chunk of at most `DESTROY_CHUNK` rows to a `commit`, and only when the host calls `fs.destroy()` or `fs.remove_session()`. No count of sessions is capped. With no lifetime, the table grows with the sessions a host makes, and the docs say so and name the two remedies.

Reason: the ruling of 2026-11-23, and the kernel store's rule that a table that expires has a destroyer.

### 15. A fork to another owner makes a new row under a new id, and spec 4 builds it

Ruling 11, with the first cut's decision 11. Spec 4 builds `session.fork(id, *, before=None, authority=None)`; this decision fixes what it must do with the row this spec owns.

- **Who may fork to whom.** The caller is a handle whose owner holds the source's live row (`find`), or it is refused as decision 4 says. With no `authority`, the new session's owner is the handle's. With `authority=new`, the two authorities must share a subject by `sub` (`set(old.subject_names) & set(new.subject_names)`), so the system authority, which has none, never forks to or from another owner, and the anonymous authority is never a target. A refusal is `ValidationError` with `vfs.invalid`, "a session is carried only to people who were in it: the two authorities share no subject".
- **The row.** Spec 4's `make_fork(store, transaction, new_ref, *, parent_id, fork_before, fork_number, turn_counter, lifetime) -> int | None` in `kernel_store/sessions.py`: one `INSERT ... ON CONFLICT (id) DO NOTHING RETURNING session_key` of one row, with the new owner's key, actor and subjects. It returns `None` when the id is held by anyone, the source's owner included, and spec 4 raises `WriteConflictError` with `taken_refusal`. It never adopts a row that is there. Spec 4's landing adds the four lineage columns of draft decision 13 and moves `KERNEL_FORMAT_VERSION` by one.
- **What is copied.** The row is new: a new key, the new owner, `created_at` and `last_used_at` at `now`. Spec 4 copies, in the same `commit`, the turns below the fork point, their stamps and the shell state (its decision 17), and spec 7 copies no waiting job. The source's folder under `/tmp` is not copied (the clipped-output spec's "Not checked"); the fork's folder is its own.
- **The bound.** The row is one read and one insert of fixed binds. What spec 4 copies is bounded by its decision 17, statements of fixed binds over one session's rows.

Reason: ruling 11. Building the row's statement with its one caller keeps no code here that nothing calls.

### 16. The management calls return plain values and raise a classified error

| Call | Returns | Raises |
|---|---|---|
| `session.exists()` | `bool` | `VFSError` with the store's fact |
| `fs.sessions(...)` | `SessionPage` | `ValidationError`, `vfs.invalid`, for a bad `after` or `limit`; `VFSError` with the store's fact |
| `fs.remove_session(...)` | `bool` | `TypeError` or `ValidationError` for an unlawful id; `VFSError` with the store's fact |

The store's fact is `KernelStoreUnavailable.error`, raised as `exception_for_kind` maps its kind (`src/vfs/exceptions.py:88`), with a `Result` that carries it. On the synchronous face each goes through `_await`, which raises `RuntimeError` on a closed facade. No error kind is added.

Reason: draft decision 28.

### 17. Never a session over MCP

Rulings 44 and 45: nothing here reads a session id from a request, a header or a token, and `serve` names none.

## Cost

Costed against the reference deployment in `AGENTS.md`. Sessions are 2 to 5 a person a day for 1,000 people, about 3,500 a day; how many processes one session meets is not measured, and the arithmetic below takes every process it might.

**Per verb call, about 150,000 a day, about 20 a second at peak.** The check reads the store's clock once and looks up one proof: no statement. A call puts at most one use behind, and only when the session's proof is older than the window, so at most once in five minutes for each session and process. One plain `SELECT` by the unique index is added to the call when its process holds no proof for the id: the first call of a session in a process, the first after a proof is pushed out, and a refused id once a window. Its bound is one per call, 150,000 a day, about 20 a second at peak, if every call met a process that had never seen its session; at one process for each session it is about 3,500 a day. The statement never waits on a writer, on either engine.

**Behind the call, per flush.** A flush carries at most 1,024 uses. For the sessions it names: 1 read and, where a touch is due, 1 update, each cut under the membership budget (32,668 keys on both engines); a first claim adds 1 insert and 1 read. The rows a day are at most one use a session a window a process: a session used for an hour in one process puts 12. At 3,500 sessions a day used for an hour each that is about 42,000 rows a day, about 2 a second over the working day, which ride the flushes that already carry them.

**Per file write, about 1,050,000 a day.** Nothing: a session is checked per call, not per file. The nightly batch is 100 calls, and adds at most 100 reads.

**Per index visit.** Nothing.

**Per batch.** A 10,000-file write through a session is one call: 0 or 1 statement. A 10,000-row `resolve` (a later spec's stamps) is 1 read in one chunk of the 32,668-key membership budget, 2 inserts cut by SQLAlchemy's 32,700-parameter budget at 6 values a row, and 1 read: 4 statements, none of which grows past its budget.

**Per corpus.** Only the destroy pass, by its two indexes, a chunk of at most 5,000 rows to a `commit`. At about 3,500 expiries a day with a lifetime set, one chunk a day. No path reads the whole table.

**Per lock.**

| What is locked | For how long | Who waits |
|---|---|---|
| nothing, by the check, `exists`, `find` and a listing, each a `query` | | no one |
| the unique index entry of one new id | one commit of a flush | a rival claim of the same id, in its flush |
| one session row, by a touch, a mark or a removal | one commit | another touch, mark or removal of that row |
| at most 5,000 expired rows or markers, by a destroy chunk | one commit | a late use of one of them, in its flush |
| on SQLite, the store's one writer, shared with the root mount's file | one commit of a flush | a write on the root mount, for that commit's length, as every store write already makes it |

No table lock is taken. No read verb waits on any of this, and no lock is held across a batch's body or a person's pause.

**Size.** A row is 8 columns and 4 indexes and holds the 64-character key twice; at a 30-character id and one subject, about 350 bytes with its index entries (an estimate by comparison with the action log's measured 572 to 620 bytes for 15 columns and 2 indexes). With no lifetime, about 3,500 rows a day, 1.3 million a year, about 450 MB a year; a host that sets a 90-day lifetime holds about 315,000 rows, about 110 MB.

**Memory.** At most 4,096 proofs a kernel, each an id of at most 255 bytes, a 64-character key and a time: under 2 MB. A handle holds four references.

## Left as it is

- **The fork's row and lineage columns.** Spec 4, under decision 15.
- **The session's folder `/tmp/<id>`, `temp_path`, `TMPDIR` and the end of a folder before its id is freed.** The clipped-output spec.
- **Stamps, turns, change rows and jobs, and their members of `SESSION_CHILDREN`.** Specs 3, 4, 5 and 7.
- **A system authority that removes another owner's session.** Choice 3.
- **An absolute lifetime.** A session lives as long as it is used.
- **A session over MCP, and a view of sessions in the namespace.**
- **The scripts under `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/`.**

## Tests

Each is written and seen failing before the code. None reads a clock: times come from the stepped clock of `tests/support/kernel_store.py`. A count of statements is of `statements_of(store)` from that module, a `before_cursor_execute` listener on `store.engine` that leaves out `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE` and `ROLLBACK`. "Both engines" is that module's `BOTH_ENGINES`: a SQLite file, and the Postgres leg on asyncpg and on psycopg 3, which CI runs; every test that sends a statement of this spec runs there.

The row and its statements, in `tests/kernel_store/test_sessions.py`, on both engines:

- `test_the_table_is_built_with_the_kernels`: `build_kernel_tables().names_to_drop()` is `("vfs_sessions", "vfs_kernel_meta")`; the table has the 8 columns of decision 2, the unique constraint `uq_vfs_sessions_id` on `id` alone, and the three named indexes, the last partial.
- `test_a_store_of_format_1_is_refused`: a store whose meta row says 1 raises `KernelStoreUnavailable` of kind `vfs.unavailable.schema`, whose message names `vfs_sessions, vfs_kernel_meta`.
- `test_markers_do_not_meet`: two rows with a null `id` and one owner key are inserted; 2 rows.
- `test_a_first_claim_is_three_statements_and_the_next_is_one`: `resolve(create=True)` of a new ref issues 3 and leaves 1 row; again in a new `commit`, 1.
- `test_a_session_is_read_once_in_a_try`: two `resolve` calls for one ref in one `commit` issue 1 statement; in two commits, 2.
- `test_eight_owners_claiming_one_id_leave_one_holder`: 8 concurrent `commit`s of `resolve(create=True)`, one owner key each, leave 1 row; 7 of the 8 results hold the id in `taken` and 1 in `keys`.
- `test_two_stores_on_one_place_share_one_id_space`: two `KernelStore`s on one place, standing for two processes, each flush a use of one id for two owner keys; 1 row, and each store's proofs name the same holder.
- `test_another_owners_row_is_never_touched`: `resolve(create=True, touch=True)` of a ref whose id another owner holds, live and then expired, changes 0 rows and returns the id in `taken`.
- `test_an_expired_row_of_the_same_owner_is_replaced`: with a lifetime of 1 hour and the clock stepped 2 hours, `resolve(create=True)` issues 4 statements, leaves 1 marker and 1 live row, and returns a key greater than the old one.
- `test_a_touch_waits_for_its_window`: stepped 4 minutes past `last_used_at`, `resolve(touch=True)` sends 0 `UPDATE`; stepped 6, 1. With a lifetime of 4 minutes the window is 2: stepped 3, 1.
- `test_find_writes_nothing`: `find` in a `query` issues 1 `SELECT`, and `last_used_at` is unchanged with the clock an hour on.
- `test_resolve_of_10_000_refs_stays_inside_the_budget`, marked `slow`: with the membership budget narrowed to 1,000 and the parameter budget to 3,600, 10,000 new refs issue 10 reads, 17 inserts of at most 600 rows of 6 values and 10 reads, 37 statements; leave 10,000 rows; and no statement carries more than 3,600 binds.
- `test_names_postgres_cannot_store_are_stored_as_replacement_characters`: an actor `"a\x00b"` and a subject with a lone surrogate are stored with U+FFFD in their place, and the row's `owner_key` is `owner_key` of the authority as given.
- `test_the_proofs_keep_the_most_recent`: an `OwnerProofs` given 4,097 ids holds 4,096, without the first proved; `holder` is `None` for a proof older than the window.

The use and the check, in `tests/base/test_sessions.py`, on a kernel over a SQLite file and on the Postgres leg:

- `test_asking_for_a_handle_still_sends_nothing`: `fs.session(ALICE, "c")` issues 0 statements on the store and the root's engine.
- `test_the_first_call_stores_the_session`: a `read` through a fresh handle issues 1 store statement before it returns (the check's read, no row); after `store.drain()`, 1 row held by `owner_key(ALICE)`, and `exists()` is `True`.
- `test_a_call_with_a_fresh_proof_sends_nothing`: after the first call and the drain, 100 calls of `read`, `ls` and `write` through two handles of the session issue 0 store statements and put 0 rows behind.
- `test_a_stale_proof_puts_one_use`: the clock stepped 6 minutes, 10 calls put 1 use and issue 0 statements before they return; its flush issues 2.
- `test_another_owner_is_refused_on_every_call`, per op of `ALL_OPS` and `cli`: with `ALICE`'s session stored under `c`, a call through `fs.session(BOB, "c")` returns 1 error of kind `vfs.exists` whose message holds `'c'` and neither name, and the root storage records 0 calls; the first refusal issues 1 store statement and the next 0.
- `test_the_loser_of_a_race_is_refused_at_its_next_call`: two kernels on one file; with each kernel's store task held, `ALICE` on one and `BOB` on the other each make a call through `c`, and both succeed; the tasks run; 1 row; on the kernel whose owner lost, the next call returns `vfs.exists`, and one `WARNING` names a count of 1 and no id.
- `test_a_store_that_cannot_answer_refuses_the_call`: with the store's place made unreadable, a call through a fresh handle returns the store's error, of kind `vfs.unavailable`, and the root storage records 0 calls.
- `test_a_handle_on_a_closed_file_system_answers_as_the_file_system` (the first cut's test, kept): per op, `vfs.unavailable.backend` and 0 calls recorded.
- `test_a_dropped_use_is_put_again`: with the buffer's capacity 1 and a second session's use pushing the first out, the first session's next call reads again (1 statement) and puts a use.
- `test_exists_is_false_then_true_then_false`: `False` on a fresh handle, with 1 statement; `True` after one call; `False` after `fs.remove_session`; `False` through a handle of another owner for the same id; no call of `exists` moves `last_used_at` or puts a row behind.
- `test_a_listing_is_a_page`: 250 sessions of one owner; `fs.sessions(a)` returns 100 rows in byte order of id with `next_after` set, three calls return 250 distinct ids and end with `None`, each call 1 statement.
- `test_the_system_authority_lists_every_owner`: 3 owners with 2 sessions each give 6 rows in key order with their actors and subjects; a named owner's page holds 2; the anonymous authority's holds 0 with 0 statements.
- `test_a_bad_cursor_or_limit_is_refused`: `after="a/b"`, `after="x"` for the system authority, `limit=0` and `limit=2**31` each raise `ValidationError` with 1 `vfs.invalid` error. 4 raises.
- `test_remove_session_says_whether_one_was_there`: `True` with 2 statements, and the row is gone; `False` with 1 the second time; `False` with 0 for the anonymous authority; `False` and the row unchanged for another owner's id.
- `test_a_removal_withdraws_what_waits`: with the task held, 3 calls through a handle, then `fs.remove_session`: 0 rows of the use kind wait, and once the task runs the table holds 0 rows.
- `test_a_removed_id_is_free_to_another_owner`: after `ALICE` removes `c`, a call through `fs.session(BOB, "c")` goes on, and after the drain the row is `BOB`'s with a greater key.
- `test_removal_reclaims_children_in_chunks`: with one child function over a probe table of 12,000 rows for the session in `SESSION_CHILDREN` (patched for the test), step 2 calls it 3 times, none deletes more than 5,000 rows, then 1 statement deletes the marker.
- `test_an_expired_session_is_gone_at_once`: lifetime 1 hour, clock stepped 2: `exists()` is `False`, the listing holds 0 rows, and the next call makes a new row under the same id with a greater key.
- `test_an_expired_session_of_another_owner_still_holds_its_id`: the same, through `BOB`'s handle: refused `vfs.exists` until a destroy pass, then it goes on.
- `test_the_destroy_pass_marks_and_reclaims`: 250 expired rows; one `fs.destroy()` leaves 0 rows of `vfs_sessions`, and with no lifetime set it marks 0 and sends no `UPDATE`.
- `test_the_two_destroyers_are_registered_in_order`: the store's destroyers are `sessions_expired`, `sessions_removed`, in that order.
- `test_session_lifetime_is_none_or_a_positive_timedelta`: `timedelta(0)`, `timedelta(seconds=-1)`, `30` and `30.0` each raise `ValueError` on both constructors; `None` and `timedelta(days=90)` are taken. 8 raises.
- `test_a_store_failure_raises_from_the_management_calls`: with the store closed, `exists()`, `fs.sessions(ALICE)` and `fs.remove_session(ALICE, "c")` each raise `VFSError` with 1 error of kind `vfs.unavailable.backend`.

Changed tests:

- `tests/models/test_kernel_rows.py:25`, `:27`: the drop order holds `vfs_sessions` first, and `KERNEL_FORMAT_VERSION == 2`.
- `tests/kernel_store/test_store.py`, the rows near `:436-437` that quote the tables to drop: `vfs_sessions, vfs_kernel_meta`.
- `tests/base/test_authority.py::test_a_session_cannot_reach_a_mount`: the public names of both faces are `ALL_OPS | {"authority", "cli", "exists", "id"}`, and `bool` joins the return annotations allowed.
- `tests/test_sync.py`: `sessions` and `remove_session` are in `MANAGEMENT_METHODS` with twins; `Session.exists` is the twin of `AsyncSession.exists`; each raises `RuntimeError` on a closed facade; the count of a session's coroutines is `len(ALL_OPS) + 2`, for `cli` and `exists`.
- `tests/lint/test_code_shape.py:78`: the rung holds `vfs.session_ids` and `vfs.session_records`.
- `tests/test_session_records.py`, new: `session_ref` of one authority built twice gives equal refs with `scope == (owner_key(a), id)`, and with a lone surrogate in a subject still gives a 64-character key; `taken_refusal("c")` is of kind `vfs.exists` with no path and no data.

## Scope

One pull request, green at its end, whose gate is CI with the Postgres legs.

In, the code:

- `src/vfs/models/kernel_rows.py`: `vfs_sessions` in `build_kernel_tables`, `KernelTables.sessions`, `KERNEL_FORMAT_VERSION = 2`.
- `src/vfs/kernel_store/sessions.py`, new: `OwnerProofs`, `SESSION_PROOFS`, `SESSION_TOUCH_SLACK`, `touch_window`, `owner_check`, `session_use_kind`, `Resolved`, `resolve`, `find`, the listing, `remove`, `SESSION_CHILDREN`, the two destroyers, `register_sessions(store, proofs, *, lifetime)`, and `SESSIONS_PAGE_DEFAULT`.
- `src/vfs/session_records.py`, new: decision 3's names and `taken_refusal`.
- `src/vfs/session.py`: the slot `_ref`, the check at the head of each of the 26 coroutines, and `exists`.
- `src/vfs/sync_session.py`: `exists`.
- `src/vfs/base.py`: `session_lifetime`, the kernel's `OwnerProofs`, `register_sessions` in the constructor, `sessions`, `remove_session`, and the private `_owner_check(ref)` the handle calls; its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:31`) is set to the new count in the same commit, by ruling 74.
- `src/vfs/sync.py`: `session_lifetime`, `sessions`, `remove_session`.
- `src/vfs/ops.py:121-124`: two names in `MANAGEMENT_METHODS`, and its docstring.
- `src/vfs/__init__.py`: `SessionInfo`, `SessionPage`.
- `tests/lint/test_code_shape.py:78`.

In, the tests under "Tests", and the docs under "What the docs must say".

Out: everything under "Left as it is", and every table but `vfs_sessions`.

## What the docs must say

- **A session is stored by its first call.** Asking for a handle stores nothing; the first call through it stores the session, and from then on its id belongs to that authority in the whole file system.
- **Another authority that uses the id is refused with `vfs.exists`,** at every call, and reaches nothing of the session. The refusal says the id is in use and nothing else. Two callers who use a new id at the same moment: one holds it, and the other is refused from its next call.
- **`exists()`** answers for the caller's own session, and is `False` for an id another caller holds.
- **`fs.sessions(authority)`** lists one's own sessions a page of 100 at a time; the system authority sees every owner's. **`fs.remove_session(authority, id)`** removes one's own session at once and frees its id.
- **A session never expires unless `session_lifetime` is set,** and then it is gone that long after its last use, whose time may be up to five minutes behind. With no lifetime the sessions are kept until removed, so a host that makes a session for every conversation sets a lifetime or removes them; `fs.destroy()` is what reclaims expired ones.
- **Where sessions live:** in the root storage's database; a file system whose root is in memory keeps them in memory, for one process.

Pages, each changed:

| Page | Change |
|---|---|
| docstrings of `AsyncVirtualFileSystem` (`session_lifetime`), `.sessions`, `.remove_session`, `.session`, `AsyncSession`, `AsyncSession.exists`, `Session.exists`, `SessionInfo`, `SessionPage`, and the same on `VirtualFileSystem` | the content above, each in the words of the call |
| `documentation/reference/python-api/sessions.md` | adds `::: vfs.SessionInfo` and `::: vfs.SessionPage`, and one paragraph: the first call stores the session, another caller is refused `vfs.exists` |
| `documentation/reference/glossary.md`, the term Session | "A session is stored by its first call, and its id is then held by the caller it was made for." |
| `documentation/how-to/keep-a-session-for-each-conversation.md` | the section on finding, expiring and deleting sessions: `fs.remove_session(scout_is, "conv_123")` removes at once; a lifetime, and `fs.destroy()`, for the rest |
| `documentation/how-to/take-vfs-to-production.md:74` | unchanged words; it already names sessions past `session_lifetime` |
| `documentation/reference/planned-api/sessions-and-turns.md:170-181` | the row of `SessionInfo` names the columns that arrive with spec 4 (`parent`, `fork_before`, `turns`) as later |
| `documentation/maintainers/kernel-store.md:169-171` | "Not built yet" no longer lists sessions; the store registers `session_use` and the two session destroyers |
| `documentation/maintainers/how-we-name.md` | the row for `add` and `remove` gains `remove_session()` |

## Earlier decisions this reverses

- **Draft decision 17's "a use alone never makes a row"**, and this spec's own earlier text, "stored the first time it has something to remember" and its choice 1, "refused at the first record that would store something". Under ruling 40 the id is held from its first call, and every call through a taken id is refused (decisions 4 to 6).
- **Draft decision 18's stored `expires_at`.** Worked out from `last_used_at`, by the ruling of 2026-11-23 (decision 11).
- **Draft decision 22's step 1 inside `resolve` for any expired row.** Only a row of the same owner is ended there; another owner's waits for a call of its own (decision 13).
- **Draft decision 13's lineage columns and draft decision 27's `make_fork`,** moved to spec 4's landing (decision 15).

## Needs other specs meet

- **Spec 3:** `resolve` returns `Resolved`; a stamp of a ref in `taken` is dropped as a use is; its guard reads `find` and refuses a taken id with `taken_refusal` before it judges a stamp; `STAMPS` and `STAMP_TRIMS` are registered before `session_use`; `remove_stamps` joins `SESSION_CHILDREN` first.
- **Spec 4:** `start_turn` raises `WriteConflictError` with `taken_refusal` for a taken id; `fork` follows decision 15 and adds `make_fork` and the four lineage columns, with its own move of `KERNEL_FORMAT_VERSION`; its S1 statement's `s.expires_at > :now` becomes `s.last_used_at > :cutoff` when a lifetime is set; `parent`, `fork_before` and `turns` join `SessionInfo` and the listing; `remove_turns` joins `SESSION_CHILDREN` last.
- **Spec 5:** its change rows drop a ref in `taken`, inside `record_after`; `remove_changes` joins `SESSION_CHILDREN` second.
- **Spec 7:** a job stored through a handle raises for a taken id; `cancel_session_jobs` runs in step 1 of decision 12 and in decision 7's step 2.
- **The clipped-output spec:** the first folder of a session is made after a synchronous `resolve(create=True)` holds its id, and the end of a folder runs before decision 12's step 1 and before `sessions_expired` marks a row.

## Not checked

- **Postgres.** No statement here was run on it. The Postgres leg in CI runs every test above that names both engines, among them the eight-owner claim and the two stores on one place, which check decision 6's account of the arbiter at READ COMMITTED and the default that null ids are distinct.
- **How many processes one session meets** in a real deployment; the cost takes the bound.
- **The size of a row.** It is an estimate by comparison.
- **The statement count of the eight-claim probe.** It recorded 11 statements, one more than 3 for the winner and 1 for each of seven others; the extra one was not traced, and is taken to be the opening of a pooled connection.
- **The docs site.** `scripts/docs.sh check` was not run.

## Choices to confirm

1. **When the row is first written.** Taken: by the first call through a handle, written behind (decision 6). The other sides: at the first record a later spec stores, which leaves the id unheld until then and the refusal empty in this cut; or a synchronous claim on the first call, which puts a write in a read's path.
2. **What a proof is trusted for.** Taken: a holder proved within the window, in one process, forgotten there on removal and destroy (decision 5). The other side is one read on every call, about 150,000 a day; a shorter window can be set later.
3. **Who removes a session.** Taken: its owner alone, the system authority included for its own. The system authority's listing shows every owner's, as the planned API says. A removal of another owner's session by the system authority can be added later.
4. **A check the store cannot answer.** Taken: the call is refused with the store's error, so no call goes on unchecked. The other side lets it go on with a warning, and can be added later.
5. **The loser of a race.** Taken: its calls before the flush landed stand, and it is refused from its next call (decision 6). Refusing those calls would need a synchronous claim, choice 1's other side.
6. **The fork's row and columns.** Taken: specified here and built by spec 4 with its one caller. The other side builds `make_fork` now with no caller.
7. **The names on the row.** Taken: `actor` and `subjects` stored for the system authority's listing, with a NUL or a lone surrogate replaced by U+FFFD as the action log does. The other side stores the owner key alone and lists every owner's sessions without names.

## One line

A session's row is written behind by the first call through its handle, in the root's kernel store, unique by its id across the file system and held by the owner key of the authority it was made for; every call through a handle of another owner is refused with `vfs.exists`, at no statement once its process holds a proof, and a row is removed by its owner, or past a lifetime the host sets, in bounded chunks.
