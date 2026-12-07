# A session's row is kept under an id unique across the file system, and is tied to the authority it was made for

Held on 2026-12-06 after a third review, "Not yet" ([the review](reviews/2026-12-06-spec-review-3.md): one High and one Medium, each with fix text), and not built. The three reviews found, in turn, a read that waited on the kernel store's writer, a claim that could not guard a save made in another transaction, and a claim behind a SQLite writer that could hold the root file's write lock or queue each changing call for about twenty seconds. Each was in the owner check, and in this cut the owner check protects nothing: a session id scopes no data until a later spec stores something under it, and the check costs about 86,000 statements a day at the reference deployment for that. The order recommended is that the row, the claim and the check land with the first spec that stores state under an id, [the clipped output's folder](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), where the claim is made at the save and decision 7's requirement is met by the save's own rows, so the check is built against the thing it guards. What stands from this text and need not be decided again: the table and its key, the kernel format number, the arbitration statement on both engines, the listing, the removal, the expiry and the destroyers, and decision 7's requirement. The text below is not amended to the third review.

A draft, written on 2026-12-06 as the second cut of [the session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md), whose first cut, the handle, is built and reviewed on the branch `a-session-is-stored-named-and-forked`. It was reviewed the same day ([the review](reviews/2026-12-06-spec-review.md), "Not yet" on H1, M1, M2 and M3) and rewritten to answer it: H1 and M1 as decided on 2026-12-06 and written into decisions 4, 5 and 7, M2 and M3 and the eight Lows as the review's fix texts say, except where a fix answered machinery this rewrite removes (each is said where it falls). Nothing of it is built. It was checked against that branch at `b53dbe7f`, which holds `dev` merged in, and every `path:line` below is at that commit. It serves roadmap story K10 at gate b, as rank 52 of [the ranked backlog](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md), and is spec 2 of the nine [the overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) maps. It carries the first draft's decisions 13 to 22, 27 and 28, read at `git show a8861e6e:agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` and cited as "draft decision N", rewritten to rulings 11, 40, 41, 44, 45 and 74 of [the write-up of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), to the ruling of 2026-11-23 on `session_lifetime`, and to the kernel store as built. One probe of 2026-12-06, `probes/probe_session_rows.py`, ran the row's statements on a real `KernelStore` over a SQLite file, with this worktree's `src` first on `PYTHONPATH` and the main checkout's native extension linked into it (no Rust differs); its output is quoted beside each claim it supports.

## The outcome wanted

A host asks for `s = fs.session(authority, "conv_7")` at the top of a request, which still does no I/O. The first call through a handle that changes something (a write, an edit, a grant, a `run`) stores the session: before the call is dispatched, the kernel holds the id for that authority in its store, and from then on the id belongs to that authority in the whole file system, in every process that shares the root's database. Another authority whose changing call names that id is answered `vfs.exists`, "the session id 'conv_7' is in use", and nothing is dispatched. A shell line through a handle is never checked: it stores nothing and is refused nothing, whatever it changes, and it is judged by the caller's rights alone. A session used only for reads and shell lines is not stored, is not listed and does not hold its id; with a lifetime set, a stored session expires that long after its last changing call, however often it is read. A read, a listing, a glob, a grep or a search through a handle touches the kernel's store not at all, so it never waits on a writer and costs nothing more than the direct call. A host lists its sessions with `fs.sessions(authority)`, asks `await s.exists()`, and removes one with `fs.remove_session(authority, id)`. A session never expires unless the host sets `session_lifetime`.

## Builds on

- **The first cut: built and reviewed, on `a-session-is-stored-named-and-forked`.** `fs.session(authority=None, id=None)` (`src/vfs/base.py:677-695`, `src/vfs/sync.py:265-272`); the handle `AsyncSession(fs, authority, id)` with slots `_authority`, `_fs`, `_id` (`src/vfs/session.py:66`) and 26 public coroutines, `cli` (`:375`) and `run` (`:380`) among them; the synchronous `Session`, which wraps an `AsyncSession` and sends every verb through it (`src/vfs/sync_session.py:43-47`, `:380-382`); `check_session_id`, `new_session_id` and `session_refusal` in `src/vfs/session_ids.py:41-88`; `owner_key` and `OWNER_KEY_DOMAIN` in `src/vfs/authority.py:87`, `:412-432`. Its decisions 4 (a session stores no right), 5 (an anonymous authority owns no session), 6 (the system authority is one owner), 10 (a taken id is refused with `vfs.exists`) and 11 (a changed set of people is carried by a fork to a new id) are the shape this cut relies on.
- **The kernel store: built on `dev`.** `KernelStore` (`src/vfs/kernel_store/store.py:141`), built by the kernel with no I/O from the root's place (`:823-834`, `src/vfs/base.py:320`); `query` and `commit` (`store.py:222-242`); `upsert_rows` (`:289-325`); `key_chunks` (`:327-329`); `delete_where` (`:344-366`); `ensure_ready` (`:481-500`); `drain` (`:437-445`); `register_destroyer` and `destroy_expired` (`:451-475`); `now()` and `clock` (`:214-216`, `:166`); `engine` for a test's listener (`:194-197`). A `Transaction` is SQLAlchemy's `AsyncSession` (`:109`), whose `info` dict lasts one try. `KERNEL_FORMAT_VERSION = 1` and `build_kernel_tables` are in `src/vfs/models/kernel_rows.py:27`, `:53-70`. The rules for code that keeps a record are in `documentation/maintainers/kernel-store.md:158-167`; rule 3 is that a read verb calls `put_behind` and nothing else of the store, and this cut keeps it to the letter.
- **The destroy pass: built on `dev`.** Expired records leave only when `fs.destroy` of the root's trash runs `destroy_expired` (`src/vfs/base.py:1257-1265`), a `commit` of `DESTROY_CHUNK = 5_000` rows at a time (`src/vfs/kernel_store/destroy.py:41`). There is no sweeper and no timer.
- **[The spec for clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md): drafted, not built.** Its decision 4 makes a session's folder `/tmp/<id>` and its grant before the session's first shell line, its decision 5 saves each cut stream there as the system, and its decision 7 ends that folder for good before the id is free. Decision 7 here states the requirement every one of those saves must meet, that the folder is the saving owner's at the moment of the save, and decision 15 keeps every freeing of an id out of a record's transaction.
- **[The exec spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md): drafted, not built.** Rulings 47 to 60 rename `run` to `exec`; `CHECKED_OPS` is built from `EXEC_OPS` and follows the rename with no edit. Item 14 of its rulings saves the blocks a tool call returns as files in `/tmp/<session id>/output/`, a save under decision 7.
- **Specs 3, 4, 5, 7 and 8: drafted, not built.** They store their records under a session's row through `resolve` and `find` (decision 9), and add their rows' removal to `SESSION_CHILDREN` (decision 14). What each must change for this cut is under "Needs other specs meet". Spec 4 builds `fork`; decision 17 fixes the rule and the row it makes.

Build order: the first cut, then this cut, then specs 3, 4, 5 and 7 in their own order.

## Terms

- **Row.** The one row of `vfs_sessions` that stores a session.
- **Holder.** The owner key on the row under an id, live or expired: the owner the id belongs to.
- **Changing call.** A call through a handle of one of the 16 ops of `WRITE_GATED_OPS | EXEC_OPS` (`src/vfs/ops.py:109`, `:100`): the ten mutations, the five grant writes and `run`. Every other call through a handle, the eight reads of `READ_OPS`, `grants` and `cli`, is not one (decision 4).
- **Claim.** A `commit` that holds an id for an owner: `resolve(create=True, touch=True)` for one ref, whose result says whether the id is now this owner's. It says who holds the id; it is never the proof for a save on a mount (decision 7).
- **Window.** How often a row's `last_used_at` is moved: five minutes, or half the lifetime when that is less (decision 8).
- **Marker.** A row whose `id` is null: a session that was removed or expired, kept until its dependent rows are reclaimed (decision 14).

## What the code does today

Read at `b53dbe7f`; "run" is the probe of 2026-12-06.

| Fact | How it is known |
|---|---|
| A handle holds the file system, the authority and the id, and every verb is the kernel's call with `authority=` filled in. Nothing is stored. | Read, `src/vfs/session.py:66-90`, `:95-403` |
| No read verb calls the kernel store; the only caller on a verb's path is `fs.destroy`. | Read, and the review's probe 3, `src/vfs/base.py:1260` |
| The kernel store makes one table, `vfs_kernel_meta`, at first touch, and refuses a store of another format with `vfs.unavailable.schema`, naming the tables to drop in drop order; the file verbs go on. | Read, `kernel_rows.py:53-70`, `store.py:720-787`, `kernel-store.md:42` |
| First touch on SQLite opens a `BEGIN IMMEDIATE`, which waits behind the file's writer; any `query` or `commit` runs it when the store is not ready. | Read, `store.py:481-500`, `:720-742` |
| A root storage with no `record_place` gets a store in a second SQLite database in memory, and a store in memory beside a mount on a durable database logs one `WARNING` at its first write. | Read, `store.py:121-125`, `:814-834`, `:855-858` |
| On SQLite a `query` begins with a plain `BEGIN`, and a `commit` with `BEGIN IMMEDIATE`. On Postgres every store transaction runs at READ COMMITTED. | Read, `store.py:222-242`, `:632-640` |
| `INSERT ... ON CONFLICT (id) DO NOTHING` through `upsert_rows(key=("id",), update=())`: eight concurrent claims of one id by eight owner keys, each a read, an insert where absent and a read, left 1 row and 1 owner, with 1 `INSERT` in all. On SQLite that is the one writer serializing them; the arbiter itself is exercised on Postgres. | Run, three times |
| A first claim is three statements: `SELECT`, `INSERT`, `SELECT`. | Run |
| Two rows with a null `id` stand under the unique constraint on `id`. | Run, SQLite; on Postgres it is the documented default of `NULLS DISTINCT` and is run by the Postgres leg |
| `UPDATE ... RETURNING session_key, last_used_at` marks a row in one statement, and the freed id is then taken by another owner key in 3 statements. | Run |
| With `vfs_sessions` added, the family's drop order is `('vfs_sessions', 'vfs_kernel_meta')`. | Run |
| The mount's schema format is `SCHEMA_FORMAT_VERSION = 29`, in `src/vfs/models/rows.py:138`; the kernel's is `KERNEL_FORMAT_VERSION = 1`, in another constant and another meta table. | Read |
| A `Principal`'s `sub` may hold a NUL or a lone surrogate, which Postgres cannot store in a text column. | Read, `authority.py:91-92` |
| `src/vfs/base.py` is 3,232 lines and held at that count. | Read, `tests/lint/allowlist.py:31` |

## The problem

A unique id is a name another caller can take, and a session that is never stored cannot hold its name. The row must be made early enough that two owners never both write session state under one id. The check that refuses another owner must not reach a read: about three calls in four are reads, `AGENTS.md` rejects any design that makes a read wait on a writer however rare the write, and the kernel store's rule 3 keeps a read to `put_behind`. A store the root names may be a file, a Postgres schema or memory, so the design must hold on each.

## Decisions

### 1. The rows live in the kernel's store, in the place the root storage names, and every file system has one

Ruling 40 makes an id unique across the whole file system. A file system has one kernel store, built in its constructor from its root storage's `record_place` (`src/vfs/base.py:320`), whatever is mounted beneath the root. So the session table lives there and nowhere else:

| The root storage | Where `vfs_sessions` is | Who shares one id space |
|---|---|---|
| a SQLite file | that file, in a table of its own | every process that opens the file as its root |
| Postgres | the root's database and schema | every process on that schema |
| in memory, or a storage that names no place (an object store, a storage of a host's own) | a second SQLite database in memory | this process alone |

The kernel finds it as it finds every record: `self._kernel_store`, private, never returned by a public method. A mount beneath the root is never asked, so a file system of many mounts has one table and one id space. A file system whose records are in memory still gives a handle, stores, refuses and lists its sessions with the same statements, and loses them with the process; the store's existing `WARNING` (`store.py:121-125`) already names the case where a mount outlives them. A storage that wraps another kernel is a mount like any other, and the far kernel's sessions are its own.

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
| `last_used_at` | `DateTime(timezone=True)`, not null | moved at most once a window, decision 8 |
| `removed_at` | `DateTime(timezone=True)`, null | set when the row becomes a marker |

- **Constraints and indexes.** `uq_vfs_sessions_id`, a unique constraint on `id` alone; nulls are distinct on both engines (run on SQLite), so markers never meet. `ix_vfs_sessions_owner_id` on `(owner_key, id)`, for a named owner's listing. `ix_vfs_sessions_last_used_at` on `last_used_at`, for the destroyer of decision 15. `ix_vfs_sessions_removed_at` on `removed_at`, partial where it is not null on both engines, as `rows.py:217-224` writes a partial index. No foreign key, as no table in the tree has one.
- **`BytewiseString`** (`rows.py:170`) pins `COLLATE "C"` on Postgres, so a listing ordered by `id` is byte order on both engines. 255 is the id's limit in UTF-8 bytes, which on Postgres is at most 255 characters and fits `varchar(255)`.
- **Names are stored as they can be.** Before a row is written, `actor` and `subjects` have each NUL and each lone surrogate replaced by U+FFFD, as the action log does with its text (`agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md:231`). They are for display; the identity is `owner_key`, which is computed from the names as they are. Reason: one value Postgres refuses would fail the claim, and with it the call it serves.
- **The lineage columns are not here.** `parent_id`, `fork_before`, `fork_number` and `turn_counter` are spec 4's, added by its landing with its own format bump (decision 17).
- **The table joins `build_kernel_tables`,** and `KernelTables` gains the field `sessions`. Its name begins `vfs_session`, one of `KERNEL_TABLE_PREFIXES` (`kernel_rows.py:30`).
- **`KERNEL_FORMAT_VERSION` becomes 2.** A store of format 1 is refused at first touch with `vfs.unavailable.schema`, and the refusal names `vfs_sessions, vfs_kernel_meta` in that order (run). No migration is written: the design is not released, and the kernel store's rule is that nothing migrates a kernel table (`documentation/maintainers/kernel-store.md:42`). A store of format 1 holds only its meta row, so dropping it loses nothing. The file verbs go on, through a handle as directly (decision 5).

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

CHECKED_OPS: Final[frozenset[Op]] = WRITE_GATED_OPS | EXEC_OPS   # the 16 ops of a changing call
```

`session_ref` computes `owner_key(authority)`, takes `authority.actor.sub` and `authority.subject_names`, and does no I/O; the handle's constructor calls it once, after its checks, into a fourth slot, `_ref`. The scope is what a later spec that writes rows behind puts them under, so a removal waits for this owner's rows alone.

`SessionRef`, `session_ref`, `CHECKED_OPS`, `SessionInfo`, `SessionPage` (decision 12) and `taken_refusal` (decision 6) live in a new module, `src/vfs/session_records.py`. It imports `vfs.ops`, `vfs.authority` and `vfs.results` alone, and sits on the rung of `vfs.session_ids` (`tests/lint/test_code_shape.py:78`), which it does not import, so `vfs.kernel_store` above may import it. `SessionInfo` and `SessionPage` join `vfs.__all__`.

Reason: draft decision 14's ref, which every later spec already names.

### 4. Only a changing call through a handle is checked; a read through a handle touches the store not at all

**Decided on 2026-12-06, in answer to the review's H1:** a read verb through a session issues no statement on the kernel store, cold or warm, and never waits on a writer.

- **Checked:** the 16 ops of `CHECKED_OPS`, the calls that change something and so may one day store session state: `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`, `run`. Each of their coroutines on `AsyncSession` begins with the check of decision 5, and the synchronous face reaches them through `_result` (`sync_session.py:380-382`).
- **Not checked:** `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `grants`, and `cli`. Their coroutines are as the first cut built them: the kernel's call with `authority=` filled in, nothing more. A `cli` line is not checked because a line may only read, and a read-only line must not wait on the store's writer; the verbs a line runs go through the router with the line's authority, not through the handle. The first session state a line can store is its folder and its saved output, which the clipped-output spec adds under decision 7's requirement.
- **What this gives up, in this cut: nothing.** A session id scopes no data. Every verb, through a handle or not, is judged by the caller's own rights at the time of the call (the first cut's decision 4), so a read under an id another owner holds reads exactly what the caller may read with no session at all. The check exists so that two owners never both write session state under one id; a read writes none.
- **The rule this sets for every later spec:** what is kept under a session id, the folder `/tmp/<id>`, its files and every record, is protected by the rows of the save itself, its folder's owner and the rights on it judged in the save's own transaction, and by the order of freeing (decision 7), never by the handle's check and never by a claim alone. A later spec that adds a read through a handle that returns session state (spec 4's `turns`, spec 7's `jobs`) reads it by `find`, which answers only the holder's own rows.
- **The kernel store's rule 3 stands as written** (`documentation/maintainers/kernel-store.md:162`): no read verb calls the store, so no read pays first touch and no read is refused by the store's format.

Reason: `AGENTS.md`, "a read never waits on a writer ... however rare the write is", and the kernel store's rule 3. The review's probe showed a read check would put first touch, a `BEGIN IMMEDIATE` behind SQLite's writer, on a read for the first time.

### 5. The check of a changing call reads the row, claims it when it is free, and refuses it when another owner holds it

`owner_check(store, ref, *, lifetime) -> ResultError | None`, in `src/vfs/kernel_store/sessions.py`, runs before the changing call is dispatched, with `now = store.now()` read once:

1. **Read.** One `SELECT session_key, owner_key, last_used_at FROM vfs_sessions WHERE id = :id` in a `query`.
2. **This owner's row, live.** When `last_used_at` is older than the window (decision 8), one `commit`, made with `once=True`, of `UPDATE vfs_sessions SET last_used_at = :now WHERE session_key = :k AND removed_at IS NULL`. Go on.
3. **Another owner's row, live or expired.** Answer `taken_refusal(id)` (decision 6). Nothing is dispatched.
4. **No row, or this owner's row expired** (decision 13). One `commit` of `resolve(store, transaction, [ref], create=True, touch=True, lifetime=lifetime)` (decision 9), made with `once=True` (below). When the result holds the id in `keys`, go on; when it holds it in `taken`, a rival committed first: answer `taken_refusal(id)`.

| Case | Statements on the call | A writer transaction |
|---|---|---|
| this owner's live row, no touch due | 1 | no |
| this owner's live row, touch due | 2 | yes, one `UPDATE` |
| another owner's row | 1 | no |
| no row: the first changing call of a session | 4: the read, then the claim's read, insert and read | yes, one claim |
| this owner's expired row | 5: the read, then the claim's read, mark, insert and read | yes, one claim |

- **The arbiter** is the claim's one statement `INSERT INTO vfs_sessions (...) VALUES (...) ON CONFLICT (id) DO NOTHING`, through `upsert_rows(key=("id",), update=())`, then a read of the id. No table lock is taken. On Postgres at READ COMMITTED, a second insert of one id waits for the first transaction's commit, inserts nothing, and its read, a new statement, sees the committed row; when the first rolls back, the second inserts. On SQLite the store has one writer, so the second claim begins after the first commits and its first read sees the row. Either way exactly one owner holds the row, and the first claim to commit wins, in one process as across processes. Run on SQLite: eight concurrent claims by eight owner keys left 1 row and 1 owner; the Postgres leg runs the same test.
- **The loser is answered `vfs.exists` on the call that lost,** before it is dispatched. No call by an owner that does not hold the id is ever dispatched as a changing call through a handle.
- **Who waits, and for how long.** The read is a plain `query`, which never waits on a writer. The touch and the claim are writers, each made with one try: `KernelStore.commit` gains the keyword `once: bool = False`, and with `once=True` it runs its function on one try with no retry, as the store's flush at close already does (`store.py:604-606`). On SQLite one try waits for the root file's writer at most the connection's `busy_timeout`, 5 seconds by the profile (`src/vfs/storage/backends/database/dialects.py:466`); behind a batch on the root mount the claim then fails open with the warning below, where the store's four tries would have held the call about 20 seconds before its own write began its own wait. So the most a changing call waits for its session is one `busy_timeout`, and only while its session is not yet stored or its touch is due; each such call tries again. On Postgres the claim waits only on a rival's uncommitted insert of the same id, and the touch only on another touch or mark of the same row, each for one commit. When the store is not ready, the read runs first touch, once for each store in a process, on a changing call, never on a read.
- **The claim's form.** Under rule 6 of the kernel store page (`kernel-store.md:165`), the claim is a claim before with no completion, and it departs from that form in two ways the page is changed to say: a claim that cannot be written does not stop the change (the store's failure is a warning), and a claim that landed holds the id whether or not the change follows. When the verb is then refused or fails, or the process dies before it is dispatched, the row stays, the id is the claimer's with nothing done under it, its next changing call reads its own row and goes on, and another owner is refused.
- **A store that cannot answer does not stop the call.** The kernel's private `_owner_check(ref, op)` sends nothing and returns `None` when the kernel is closed (`not self._mounts`, which `close` empties at `src/vfs/base.py:576`), so the kernel's own refusal answers the call (the first cut's decision 13). Otherwise every `KernelStoreUnavailable` the check raises (a store of another format, a privilege the role lacks, a store that cannot be reached, a one-try claim behind SQLite's writer, a `vfs.unavailable.backend` of a lost connection) lets the call be dispatched, and its result gains one error of severity `warning`, kind of the store's fact, with the detail "the call ran, and its session could not be checked or stored: <the store's message>", appended as `fs.destroy` appends its warning (`src/vfs/base.py:1264`). Reason: the kernel store page's promise that the file verbs go on (`kernel-store.md:42`), and safety: a call carries only its caller's rights, and what a later spec saves under an id is held by the rows of the save itself (decision 7), so an unchecked call reaches nothing of another owner's.
- **No in-process memory.** The kernel keeps no record of who holds an id between calls. Every changing call reads the row, so nothing is stale, and a removal or an expiry in another process is seen by the next changing call.

Reason: ruling 40 and the first cut's decision 10, which promised the refusal at use. The read costs one statement on a call that is already a writer's; at the reference deployment that is about 37,500 statements a day (under "Cost"), which a cache would save at the price of staleness across processes. The first version of this spec held such a cache for the read path, which decision 4 removes, and it is not kept for the changing calls.

### 6. The refusal is `vfs.exists`, and it is not hidden

- **The answer.** A checked verb returns `refused(op, taken_refusal(id))`, its own answer type with that one error. Nothing is dispatched and no mount is called.
- **The error.** `taken_refusal(id) -> ResultError` is `classified(ErrorKind.exists, detail=...)` with the detail "the session id <repr of id> is in use; a session id is unique across the file system, so choose another, or fork the session to a new id when the people it acts for change". It carries no `path` and no data: it names no owner, no time and nothing stored. The id's repr is bounded by its 255 bytes. Its retry class is `never` (`src/vfs/result_errors.py:200-205`). A caller that must raise it, as spec 4's `start_turn` does, raises `WriteConflictError`, the class `exception_for_kind` maps `vfs.exists` to (`src/vfs/exceptions.py:53`, `:75`).
- **Not hidden.** The rule of hidden rows is that a path the caller may not see answers `not_found` exactly as an absent one (`src/vfs/storage/backends/database/rights.py:695-701`). It is a rule about entries on paths, and a changing call refused as `not_found` would name a file that may well exist. An id unique across the file system cannot be both held and answered as free: the caller's only remedy is another id, so it must be told the id is taken, as a name taken at sign-up is. What it learns is that the id is in use, which ruling 40 already makes knowable; it learns nothing of the session. Once a session has a folder under `/tmp`, the refusal also tells a caller that the folder of that id exists: the same fact as the id being in use, and the one place this departs from hidden-as-absent.
- **`exists()` answers for the caller's own session** (decision 11): it is `False` for an id another owner holds, and the next changing call through the handle is refused.

Reason: the first cut's decision 10, which named the kind, and ruling 40.

### 7. Nothing lands under `/tmp/<id>` unless the folder is the saving owner's at the moment of the save, and a claim is never the proof

**Decided on 2026-12-06, in answer to the second review's M1.** A claim commits in a transaction of the kernel's store; a save under `/tmp/<id>` commits on a mount, in another. However the two are timed, the id can change hands between them: the owner's own `fs.remove_session` from another request, or an expiry, a destroy pass and another owner's claim. So no claim, however close to the save, guards the save. This cut builds no save; it states what every save must meet.

- **The requirement**, which every later spec that saves under a session's id meets and cites by this decision's number: no save lands under `/tmp/<id>` unless the folder is the saving owner's at the moment of the save, including when the id changed hands between the claim and the save; and a session's folder never outlives its row into another owner's hands. Each such spec's landing carries a test that frees the id and gives it to another owner between the claim and the save, and counts 0 files of the first owner in the new owner's folder.
- **The rule that follows from decision 4.** The requirement is held on the mount, in the save's own transaction, by the rows themselves: the folder's owner and the rights on it, judged as every write is judged. On the kernel's side it is held by order: a row's folder is ended before the row's id is freed (decision 15), and a row and its folder are destroyed in that order. The claim says who holds the id; it is never the proof for a save.
- **The candidates, for the later spec to choose among:** the folder made with the saving owner as its owner, and each save judged against that owner on the mount; the freeing paths of decision 15 ending the folder before the id is freed, at the hook points that decision leaves; a new holder's claim refusing an id whose folder stands with another owner. This cut chooses none of them.
- **What this cut provides for them.** The claim of decision 5 is `resolve(create=True, touch=True)`, so a row just claimed, or an existing row its owner claims again, is not expired under its user before half the lifetime has passed. `find` returns the session's key, so a saving spec can tell one session under an id from the next. Every freeing of an id for another owner runs in a call of its own, with a place before its mark where a folder can be ended (decision 15). Nothing else is needed now.
- **A record in a kernel table** is the one case where the claim and the write share a transaction: it is written in a transaction that resolves the session's key first, by `resolve` in that same transaction, so a ref in `taken` stores nothing. There the resolve is the proof, because nothing can change hands between it and the write.

The clipped-output spec cites this requirement for its decisions 4 and 5, by one sentence this landing writes into it (see "Scope").

Reason: a claim and a save in two transactions leave a window no timing closes, and a save made as the system is not bounded by the caller's rights; only rows judged in the save's own transaction, and the order of freeing, hold across that window. Without this, one owner's clipped output could be saved into a folder another owner holds `read_write` on (the first review's M1, and the second's).

### 8. `last_used_at` is moved at most once a window

```python
SESSION_TOUCH_SLACK: Final = timedelta(minutes=5)

def touch_window(lifetime: timedelta | None) -> timedelta: ...   # SESSION_TOUCH_SLACK, or lifetime / 2 when less
```

A changing call moves the row's `last_used_at` to `now` when it is older than the window (decision 5, step 2), and a claim writes `now` into a new row. A read through a handle does not move it. So in this cut a session's last use is its last changing call; spec 3, whose stamps a read writes behind, moves it from its flush through `resolve(touch=True)`. With a lifetime set the window is at most half of it, so a session changed at least once a window never expires between two touches. `last_used_at` may be up to one window behind the true last use.

Reason: draft decision 17's slack, which bounds the updates of one row to twelve an hour; the use written behind for every call is not kept, since a read touches no store.

### 9. `resolve` and `find` read and write the row for every record, and see when an id is held by another owner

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

They live in `src/vfs/kernel_store/sessions.py`, with every other statement of this spec, by the kernel store's rule 2. `refs` are made distinct by id first; two refs of one id with two owner keys keep the first. `now` is read once from `store.now()`. What was found is kept in `transaction.info` under the key `"vfs.sessions"` for the rest of the try, so two records of one session in one `commit` read the row once; a retry starts with an empty `info`.

1. **Read.** One `SELECT session_key, id, owner_key, last_used_at FROM vfs_sessions WHERE id IN (...)`, cut by `store.key_chunks(ids)`.
2. **End what expired, of the same owner.** With `create`, the rows of the refs' owner keys that step 1 read as past their lifetime are marked by one `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE session_key IN (...) AND removed_at IS NULL AND last_used_at <= :cutoff`, cut by `store.key_chunks`; they are then absent. It names the rows by `session_key`, never by id, so on Postgres a second process that read the same expired row cannot end the live row the first process has just made under the same id (the review's M3). Without `create` an expired row is absent and left for the destroy pass. A row of another owner key is never touched, never changed and never returned: its id is in `taken`, live or expired.
3. **Create.** With `create`, `upsert_rows(transaction, sessions, rows, key=("id",), update=())` for the absent ids.
4. **Read again** the ids step 3 was given, by the same statement as step 1, which returns the rows it made and the rows a rival made first; a rival's is `taken`.
5. **Touch.** With `touch`, one `UPDATE vfs_sessions SET last_used_at = :now WHERE session_key IN (...) AND removed_at IS NULL` for this owner's live rows older than the window, cut by `store.key_chunks`.

| Case | Statements |
|---|---|
| resolved earlier in this try | 0 |
| the row is there and no touch is due | 1 |
| the row is there and a touch is due | 2 |
| the row is absent, or another owner's, and `create` is false | 1 |
| the first write, won or lost | 3 |
| this owner's row expired, and `create` is true | 4: the read, the mark, the insert, the read |

`find` is one `SELECT` that writes nothing, for one ref: the key of this owner's live row, or `None`; safe inside a `query`. Without `create` and `touch`, `resolve` is the same read for many refs.

- **Who calls them in this cut:** the claim of decision 5 (`resolve(create=True)` for one ref) and `exists` (`find`).
- **Who calls them later,** each in its own landing: spec 3's stamps and spec 5's change rows (`resolve(create=True)`; a ref in `taken` stores nothing), spec 4's `start_turn` and spec 7's stored job (`resolve(create=True)` in their own `commit`; a ref in `taken` raises `WriteConflictError` carrying `taken_refusal`), spec 4's `turns` and spec 7's `jobs` (`find`), and every save of decision 7.

Reason: draft decision 14, read by `id` alone, with the refusal of ruling 40.

### 10. Nothing keeps a copy of the row's key

A handle holds its `SessionRef` and never its `session_key`, and the kernel keeps no record of holders between calls; each claim and each record finds the key again, by `resolve` or `find`.

Reason: draft decision 16. A session removed in another process must not leave a handle, or a process, writing under a dead key or trusting a dead holder.

### 11. `session.exists()` reads one row and is not a use

```python
async def exists(self) -> bool: ...   # AsyncSession; Session.exists is its twin, through the facade's _await hop
```

It runs `find` in one `query`. It returns `True` when this authority's live row is stored under the id, and `False` when there is none, when it expired, or when another owner holds the id. It claims nothing, touches nothing and is not checked: asking is not a changing call. A store failure raises as decision 18 says. Spec 3, the first spec to write a session's rows behind, makes it await `store.drain(ref.scope)` first, in its own landing.

Reason: draft decision 19, with the answer for another owner's id fixed by decision 6.

### 12. `fs.sessions(authority=None, *, after=None, limit=None)` returns one bounded page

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
- One statement in one `query`, built by `sessions_page(store, transaction, *, owner_key: str | None, after: str | None, limit: int, lifetime: timedelta | None) -> SessionPage` in `kernel_store/sessions.py`, with `owner_key=None` for the system authority. With a lifetime set, each statement also carries `last_used_at > :cutoff`, `cutoff = now - lifetime`, so an expired row is never listed. With a lifetime set, a page visits the expired rows of its range that no destroy pass has marked yet, as well as the rows it returns; the system authority's page visits every owner's. A host that sets a lifetime runs `fs.destroy()` to keep that walk short.
- `limit=None` is `SESSIONS_PAGE_DEFAULT: Final = 100`; a `limit` is an `int` from 1 to `INT_CEILING` (`src/vfs/params.py:71`). The extra row says whether there is more and is not returned.
- `after` is a value a page returned. For a named authority it must pass `check_session_id`; for the system authority it must be a decimal `int` of at least 0. Anything else raises `ValidationError` with one `vfs.invalid` error, built by `session_refusal`.
- Another owner's sessions are never in a named caller's page, by any `after`.
- It joins `MANAGEMENT_METHODS` (`src/vfs/ops.py:121-124`), whose docstring gains "or the kernel's own records", and the synchronous facade's twin goes through `_await` (`src/vfs/sync.py:770`).

Reason: draft decision 20, less the columns spec 4 adds (`parent`, `fork_before`, `turns`), which its landing adds to `SessionInfo` and to these statements. Article 2 of the constitution bounds every listing with a cursor.

### 13. A session never expires unless the host sets `session_lifetime`, and its expiry is worked out from its last use

**Ruled on 2026-11-23:** `AsyncVirtualFileSystem(session_lifetime=None)`, and the same keyword on `VirtualFileSystem`, which passes it to the kernel it builds. `None` means a session never expires for its age. A `timedelta` greater than zero sets one; anything else, `timedelta(0)`, a negative one, an `int` or a `float`, raises `ValueError`, "session_lifetime must be None or a timedelta greater than zero".

- **Not stored.** A session has expired when `last_used_at <= now - session_lifetime`, by the lifetime of the process that asks. A lifetime set for the first time reaches every session at once, the idle ones a host most wants removed included.
- **Gone at once to its owner.** An expired row reads as absent to its owner: `exists()` is `False`, no listing shows it, `find` returns `None`, and the owner's next changing call through a handle makes a new session under the same id (decision 5, step 4).
- **Its id stays held.** An expired row of another owner holds its id, as taken, until the owner removes it or a destroy pass frees it (decision 15). Only its own owner's next claim ends it early, and then the id passes from one session of an owner to the next of the same owner, never to anyone else.
- `SessionInfo.expires_at` is `last_used_at + session_lifetime`, or `None`.

Reason: the ruling, and the first draft's open choice taken on the side that makes a lifetime take effect when it is set.

### 14. `fs.remove_session(authority, id)` removes the caller's own session, in two steps

```python
async def remove_session(self, authority: Authority | None, id: str) -> bool: ...
```

- `authority=None` is the default, else anonymous; the anonymous authority answers `False` with no statement. `id` is checked by `check_session_id` and raises as it does. The system authority removes its own sessions, as any owner does.
- **Step 1, one `commit`.** `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE id = :id AND owner_key = :k RETURNING session_key, last_used_at`. From that commit the id is free. A row of another owner is never matched. (Here the id is the right name: the caller asks to end whatever session of its own the id names now.)
- **Step 2.** For the marker's key, each function in `SESSION_CHILDREN` deletes its rows, at most `DESTROY_CHUNK` to a `commit`, until it returns fewer than it was asked for; then one `commit` deletes the marker. `SESSION_CHILDREN: tuple[Callable[[Transaction, int, int], Awaitable[int]], ...]`, `(transaction, session_key, limit) -> rows deleted`, is empty at this landing; specs 3, 5 and 4 add `remove_stamps`, `remove_changes` and `remove_turns` in that order, each in its own landing, and spec 3 adds the withdrawal of its rows waiting behind before step 1.
- **The answer** is `True` when step 1 marked a row that had not expired, and `False` when it marked an expired one or none. If step 2 fails or the call is cancelled after step 1, the removal stands, the answer is still `True`, one `WARNING` is logged on `vfs.kernel_store`, and the destroy pass reclaims the marker.
- It joins `MANAGEMENT_METHODS`, with a synchronous twin through `_await`. A handle has no way to remove its session, and `delete` on a handle stays the file verb (first cut, decision 3).

| Statements | Case |
|---|---|
| 0 | the anonymous authority |
| 1 | no row of this owner under the id |
| 2 | a row, and no child rows: the mark, then the marker's delete |

Reason: draft decisions 21 and 22, by the owner alone. The review's L1 asked that a proof be forgotten after step 1; no proof is kept (decision 10), so there is nothing to forget.

### 15. Every freeing of an id for another owner happens in a call of its own

An id is freed when its row's `id` is set to null. Three paths do it:

- `fs.remove_session`, by the owner alone (decision 14).
- **The destroy pass**, for a row past its lifetime, by two destroyers of `kernel_store/sessions.py` the kernel registers in its constructor with `register_destroyer`, in this order:
  - `destroy_expired_sessions`, registered as `"sessions_expired"`: with no lifetime it returns 0 and sends nothing. Otherwise one `UPDATE vfs_sessions SET id = NULL, removed_at = :now WHERE removed_at IS NULL AND last_used_at <= :cutoff AND session_key IN (SELECT session_key FROM vfs_sessions WHERE removed_at IS NULL AND last_used_at <= :cutoff ORDER BY last_used_at LIMIT :limit)`, by `ix_vfs_sessions_last_used_at`; it returns the rows marked. The outer statement re-checks both, so a row a claim touched since the inner read is not marked, and a second pass at once on Postgres marks each row once.
  - `destroy_removed_sessions`, registered as `"sessions_removed"`: it reads at most `limit` of the oldest markers' keys by `ix_vfs_sessions_removed_at`; for each, in that order, it calls each function of `SESSION_CHILDREN` with the limit left; a marker whose every function returned fewer rows than it was asked for is deleted, all such markers in one `DELETE ... WHERE session_key IN (...)` at the end; it stops when the limit is spent, and returns child rows and markers removed together. With `SESSION_CHILDREN` empty, as at this landing, that is one `delete_where(sessions, key=session_key, where=removed_at IS NOT NULL, limit=limit, order_by=removed_at)`.
- **An expired row of the same owner,** inside the claim that ends it (decision 9, step 2). That is inside a record's transaction, and it frees the id for no one else: the same owner's new row takes it in the same commit, so the id, and the folder, stay with the same people.

The first two run in calls of their own and never inside a record's transaction, so the clipped-output spec can end a session's folder before its id is freed for another owner (its decision 7, and the order decision 7 here requires), by adding that work before step 1 and before `sessions_expired` marks a row, in its own landing.

Reason: the clipped-output spec's decision 7, which a freeing inside a record's commit could not meet, since ending a folder is work on a mount.

### 16. How long a row is kept

| Row | Kept until | Removed by |
|---|---|---|
| a session, no lifetime set | the owner removes it | `fs.remove_session` |
| a session, lifetime set | it expires, then the next destroy pass | `sessions_expired` |
| a marker | its children are reclaimed | `remove_session`'s step 2, or `sessions_removed` |

Nothing scans the table: every removal reads by an index, a chunk of at most `DESTROY_CHUNK` rows to a `commit`, and only when the host calls `fs.destroy()` or `fs.remove_session()`. No count of sessions is capped. With no lifetime, the table grows with the sessions a host makes, and the docs say so and name the two remedies.

Reason: the ruling of 2026-11-23, and the kernel store's rule that a table that expires has a destroyer.

### 17. A fork to another owner makes a new row under a new id, and spec 4 builds it

Ruling 11, with the first cut's decision 11. Spec 4 builds `session.fork(id, *, before=None, authority=None)`; this decision fixes what it must do with the row this spec owns. A fork is a changing call and writes session state, so decision 7 binds it.

- **Who may fork to whom.** The source must be the handle's owner's live row (`find`), or the fork is refused with `taken_refusal`. With no `authority`, the new session's owner is the handle's. With `authority=new`, the two authorities must share a subject by `sub` (`set(old.subject_names) & set(new.subject_names)`), so the system authority, which has none, never forks to or from another owner, and the anonymous authority is never a target. A refusal is `ValidationError` with `vfs.invalid`, "a session is carried only to people who were in it: the two authorities share no subject".
- **The row.** Spec 4's `make_fork(store, transaction, new_ref, *, parent_id, fork_before, fork_number, turn_counter, lifetime) -> int | None` in `kernel_store/sessions.py`: one `INSERT ... ON CONFLICT (id) DO NOTHING RETURNING session_key` of one row, with the new owner's key, actor and subjects. It returns `None` when the id is held by anyone, the source's owner included, and spec 4 raises `WriteConflictError` with `taken_refusal`. It never adopts a row that is there. Spec 4's landing adds the four lineage columns of draft decision 13 and moves `KERNEL_FORMAT_VERSION` by one.
- **What is copied.** The row is new: a new key, the new owner, `created_at` and `last_used_at` at `now`. Spec 4 copies, in the same `commit`, the turns below the fork point, their stamps and the shell state (its decision 17), and spec 7 copies no waiting job. The source's folder under `/tmp` is not copied; the fork's folder is its own.
- **The bound.** The row is one read and one insert of fixed binds. What spec 4 copies is bounded by its decision 17, statements of fixed binds over one session's rows.

Reason: ruling 11. Building the row's statement with its one caller keeps no code here that nothing calls.

### 18. The management calls return plain values and raise a classified error

| Call | Returns | Raises |
|---|---|---|
| `session.exists()` | `bool` | `VFSError` with the store's fact |
| `fs.sessions(...)` | `SessionPage` | `ValidationError`, `vfs.invalid`, for a bad `after` or `limit`; `VFSError` with the store's fact |
| `fs.remove_session(...)` | `bool` | `TypeError` or `ValidationError` for an unlawful id; `VFSError` with the store's fact |

The store's fact is `KernelStoreUnavailable.error`, raised as `exception_for_kind` maps its kind (`src/vfs/exceptions.py:88`), with an `Outcome` that carries it. On the synchronous face each goes through `_await`, which raises `RuntimeError` on a closed facade. No error kind is added. These three ask the store for what they were asked about, so unlike a changing call (decision 5) they raise when it cannot answer.

Reason: draft decision 28.

### 19. Never a session over MCP

Rulings 44 and 45: nothing here reads a session id from a request, a header or a token, and `serve` names none.

## Cost

Costed against the reference deployment in `AGENTS.md`. Sessions are 2 to 5 a person a day for 1,000 people, about 3,500 a day. Agent verb calls are about 150,000 a day, with about three reads, lists, globs and greps for each write or edit, so about 37,500 changing calls a day, about 0.5 a second over the day and about 5 a second at peak; the arithmetic takes every one of them as made through a session.

**Per verb call that reads, about 112,500 a day.** Nothing: no statement, no put, no clock read, no wait. A read through a handle is the direct call.

**Per changing call, about 37,500 a day.** One `SELECT` by the unique index in a plain `query`: about 37,500 a day, 5 a second at peak. Never a wait on a writer for the read itself.

- A first claim adds 3 statements in one writer `commit`, once for each new session: about 3,500 claims and 10,500 statements a day.
- A touch adds 1 `UPDATE` in one writer `commit`, at most once a window for each session, and only on a changing call: at most 12 an hour a session, and never more than the changing calls, so at most 37,500 a day; a session changed through one working hour adds 12.
- In all, at most about 37,500 reads and about 48,000 writes a day, under 1 a second averaged over the day.

**Per file write, about 1,050,000 a day.** Nothing beyond the call that carries it: a session is checked per call, not per file. The nightly batch is 100 calls, which add 100 reads.

**Per index visit.** Nothing.

**Per batch.** A 10,000-file write through a session is one call: 1 to 5 statements. A 10,000-row `resolve` (a later spec's stamps) is 1 read in one chunk of the 32,668-key membership budget, 2 inserts cut by SQLAlchemy's 32,700-parameter budget at 6 values a row, and 1 read: 4 statements, none of which grows past its budget.

**Per corpus.** Only the destroy pass, by its two indexes, a chunk of at most 5,000 rows to a `commit`. At about 3,500 expiries a day with a lifetime set, one chunk a day. No path reads the whole table.

**Per lock.**

| What is locked | For how long | Who waits |
|---|---|---|
| nothing, by the check's read, `exists`, `find` and a listing, each a `query` | | no one |
| the unique index entry of one new id, by a claim | one commit | a rival claim of the same id |
| one session row, by a touch, a mark or a removal | one commit | another touch, mark or removal of that row |
| at most 5,000 expired rows or markers, by a destroy chunk | one commit | a claim of one of them by its owner |
| on SQLite, the store's one writer, shared with the root mount's file | one commit of a claim or a touch | a write on the root mount, for that commit's length, as every store write already makes it |

The other way round: on SQLite a claim or a touch behind a batch on the root mount waits one try, at most the 5-second `busy_timeout`, and then fails open with decision 5's warning; with the store's four tries it would wait about 20 seconds before the changing call's own write began its own wait, so decision 5 makes both with one try. A changing call through a session not yet stored, or one whose touch is due, pays that wait once before its own write waits, and each such call tries the claim again, so through a nightly batch of six hours an agent's changing calls each pay at most 5 seconds more and go on. On Postgres a claim waits only on a rival's claim of the same id.

No table lock is taken. No read verb takes or waits on any of this, and no lock is held across a batch's body or a person's pause.

**Size.** A row is 8 columns and 4 indexes and holds the 64-character key twice; at a 30-character id and one subject, about 350 bytes with its index entries (an estimate by comparison with the action log's measured 572 to 620 bytes for 15 columns and 2 indexes). With no lifetime, about 3,500 rows a day, 1.3 million a year, about 450 MB a year; a host that sets a 90-day lifetime holds about 315,000 rows, about 110 MB.

**Memory.** A handle holds four references. The kernel holds nothing for sessions between calls.

## Left as it is

- **The fork's row and lineage columns.** Spec 4, under decision 17.
- **The session's folder `/tmp/<id>`, `temp_path`, `TMPDIR` and the end of a folder before its id is freed.** The clipped-output spec, under decisions 7 and 15.
- **Stamps, turns, change rows and jobs, their members of `SESSION_CHILDREN`, and anything written behind for a session.** Specs 3, 4, 5 and 7.
- **A system authority that removes another owner's session.** Choice 3.
- **An absolute lifetime.** A session lives as long as it is used.
- **A session over MCP, and a view of sessions in the namespace.**
- **The scripts under `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/`.**

## Tests

Each is written and seen failing before the code. None reads a clock: times come from the stepped clock of `tests/support/kernel_store.py`. A count of statements is of `statements_of(store)` from that module, a `before_cursor_execute` listener on `store.engine` that leaves out `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE` and `ROLLBACK`. "Both engines" is that module's `BOTH_ENGINES`: a SQLite file, and the Postgres leg on asyncpg and on psycopg 3, which CI runs; every test that sends a statement of this spec runs there. A count taken on a kernel's store first awaits `store.ensure_ready()`, so first touch is not in it.

The row and its statements, in `tests/kernel_store/test_sessions.py`, on both engines:

- `test_the_table_is_built_with_the_kernels`: `build_kernel_tables().names_to_drop()` is `("vfs_sessions", "vfs_kernel_meta")`; the table has the 8 columns of decision 2, the unique constraint `uq_vfs_sessions_id` on `id` alone, and the three named indexes, the last partial.
- `test_a_store_of_format_1_is_refused`: a store whose meta row says 1 raises `KernelStoreUnavailable` of kind `vfs.unavailable.schema`, whose message names `vfs_sessions, vfs_kernel_meta`.
- `test_markers_do_not_meet`: two rows with a null `id` and one owner key are inserted; 2 rows.
- `test_a_first_claim_is_three_statements_and_the_next_is_one`: `resolve(create=True)` of a new ref issues 3 and leaves 1 row; again in a new `commit`, 1.
- `test_a_session_is_read_once_in_a_try`: two `resolve` calls for one ref in one `commit` issue 1 statement; in two commits, 2.
- `test_eight_owners_claiming_one_id_leave_one_holder`: 8 concurrent `commit`s of `resolve(create=True)`, one owner key each, leave 1 row; 7 of the 8 results hold the id in `taken` and 1 in `keys`.
- `test_two_stores_on_one_place_share_one_id_space`: two `KernelStore`s on one place, standing for two processes, each claim one id for two owner keys at once; 1 row, and the two results name the same holder.
- `test_another_owners_row_is_never_touched`: `resolve(create=True, touch=True)` of a ref whose id another owner holds, live and then expired, changes 0 rows and returns the id in `taken`.
- `test_an_expired_row_of_the_same_owner_is_replaced`: with a lifetime of 1 hour and the clock stepped 2 hours, `resolve(create=True)` issues 4 statements, leaves 1 marker and 1 live row, and returns a key greater than the old one.
- `test_two_claims_of_one_expired_row_leave_one_live_row`: with the row of decision 9's step 2 expired, two concurrent `resolve(create=True)` of the same ref on two stores leave 1 live row and 1 marker, and both results hold the live row's key.
- `test_a_touch_waits_for_its_window`: stepped 4 minutes past `last_used_at`, `resolve(touch=True)` sends 0 `UPDATE`; stepped 6, 1. With a lifetime of 4 minutes the window is 2: stepped 3, 1.
- `test_find_writes_nothing`: `find` in a `query` issues 1 `SELECT`, and `last_used_at` is unchanged with the clock an hour on.
- `test_resolve_of_10_000_refs_stays_inside_the_budget`, marked `slow`: with the membership budget narrowed to 1,000 and the parameter budget to 3,600, 10,000 new refs issue 10 reads, 17 inserts of at most 600 rows of 6 values and 10 reads, 37 statements; leave 10,000 rows; and no statement carries more than 3,600 binds.
- `test_names_postgres_cannot_store_are_stored_as_replacement_characters`: an actor `"a\x00b"` and a subject with a lone surrogate are stored with U+FFFD in their place, and the row's `owner_key` is `owner_key` of the authority as given.

The check and the management calls, in `tests/base/test_sessions.py`, on a kernel over a SQLite file and on the Postgres leg:

- `test_asking_for_a_handle_still_sends_nothing`: `fs.session(ALICE, "c")` issues 0 statements on the store and the root's engine.
- `test_a_read_through_a_handle_sends_nothing_to_the_store`, per op of `READ_OPS`, `grants` and `cli` (10 cases), on a store never touched: 0 store statements, no `BEGIN IMMEDIATE` on the store's engine, 0 rows in the store afterwards, and the result equals the direct call's.
- `test_a_read_goes_on_under_an_id_another_owner_holds`, per op of `READ_OPS`: with `ALICE`'s session stored under `c`, a call through `fs.session(BOB, "c")` returns what `BOB`'s direct call returns, with 0 store statements.
- `test_the_first_changing_call_stores_the_session`: a `write` through a fresh handle issues 4 store statements before it is dispatched; then 1 row held by `owner_key(ALICE)`, and `exists()` is `True`.
- `test_a_later_changing_call_reads_once`: 10 `write` calls through two handles of the stored session, the clock within the window, issue 10 store statements, all `SELECT`.
- `test_a_changing_call_past_the_window_touches_once`: the clock stepped 6 minutes, the next `write` issues 2 store statements and moves `last_used_at`; the one after, 1.
- `test_another_owner_is_refused_on_every_changing_call`, per op of `CHECKED_OPS` (16 cases): with `ALICE`'s session stored under `c`, a call through `fs.session(BOB, "c")` returns 1 error of kind `vfs.exists` whose message holds `'c'` and neither name, the root storage records 0 calls, and the check issued 1 store statement.
- `test_two_owners_in_one_process_leave_the_first_holder`: `write` through `fs.session(ALICE, "c")` and then through `fs.session(BOB, "c")` on one kernel: the first succeeds and the second returns `vfs.exists` with 0 calls recorded; 1 row, `ALICE`'s.
- `test_the_loser_of_a_race_is_refused_before_dispatch`: two kernels on one file, each a `write` through `c` for a different owner, started at once: 1 row; one result succeeds, the other is `vfs.exists`, and that kernel's root storage records 0 calls.
- `test_a_store_that_cannot_answer_lets_the_call_go_on_with_a_warning`: the store's `query` patched to raise `KernelStoreUnavailable` of kind `vfs.unavailable.schema` (a patched transaction, not file permissions, which a runner as root ignores): a `write` through a handle is dispatched (1 call recorded), succeeds, and its result holds 1 error of severity `warning` and kind `vfs.unavailable.schema`.
- `test_a_claim_behind_the_writer_is_tried_once_and_fails_open`: on a SQLite file, with the store's writer transaction patched to raise SQLite's `database is locked` and its tries counted: a `write` through a fresh handle makes 1 try of the claim, is dispatched (1 call recorded), and its result holds 1 error of severity `warning`; the next `write` through it tries the claim again, 1 more try.
- `test_a_landed_claim_stays_when_the_verb_fails`: a `write` through a fresh handle of `ALICE` to a path she may not write returns its own refusal; 1 row, held by `owner_key(ALICE)`; a `write` through `fs.session(BOB, "c")` is refused `vfs.exists`; `ALICE`'s next `write` issues 1 store statement and succeeds.
- `test_exists_is_false_then_true_then_false`: `False` on a fresh handle, with 1 statement; `True` after one `write`; `False` after `fs.remove_session`; `False` through a handle of another owner for the same id; no call of `exists` moves `last_used_at`.
- `test_a_listing_is_a_page`: 250 sessions of one owner; `fs.sessions(a)` returns 100 rows in byte order of id with `next_after` set, three calls return 250 distinct ids and end with `None`, each call 1 statement.
- `test_the_system_authority_lists_every_owner`: 3 owners with 2 sessions each give 6 rows in key order with their actors and subjects; a named owner's page holds 2; the anonymous authority's holds 0 with 0 statements.
- `test_a_bad_cursor_or_limit_is_refused`: `after="a/b"`, `after="x"` for the system authority, `limit=0` and `limit=2**31` each raise `ValidationError` with 1 `vfs.invalid` error. 4 raises.
- `test_remove_session_says_whether_one_was_there`: `True` with 2 statements, and the row is gone; `False` with 1 the second time; `False` with 0 for the anonymous authority; `False` and the row unchanged for another owner's id.
- `test_a_removed_id_is_free_to_another_owner`: after `ALICE` removes `c`, a `write` through `fs.session(BOB, "c")` succeeds, and the row is `BOB`'s with a greater key.
- `test_removal_reclaims_children_in_chunks`: with one child function over a probe table of 12,000 rows for the session in `SESSION_CHILDREN` (patched for the test), step 2 calls it 3 times, none deletes more than 5,000 rows, then 1 statement deletes the marker.
- `test_an_expired_session_is_gone_at_once`: lifetime 1 hour, clock stepped 2: `exists()` is `False`, the listing holds 0 rows, and the next `write` makes a new row under the same id with a greater key.
- `test_an_expired_session_of_another_owner_still_holds_its_id`: the same, through `BOB`'s handle: `write` refused `vfs.exists` until `fs.destroy()`, then it succeeds.
- `test_the_destroy_pass_marks_and_reclaims`: 250 expired rows; one `fs.destroy()` leaves 0 rows of `vfs_sessions`; with no lifetime set it marks 0 and sends no `UPDATE`.
- `test_a_row_touched_since_the_inner_read_is_not_marked`: `sessions_expired` run with its inner read patched to return a key whose row was touched after it was read: 0 rows marked.
- `test_the_two_destroyers_are_registered_in_order`: the store's destroyers are `sessions_expired`, `sessions_removed`, in that order.
- `test_a_commit_made_once_is_tried_once`, in `tests/kernel_store/test_store.py`: `commit(fn, once=True)` with *fn* raising a retryable failure enters *fn* 1 time and raises `KernelStoreUnavailable`; with `once=False`, 4 times.
- `test_session_lifetime_is_none_or_a_positive_timedelta`: `timedelta(0)`, `timedelta(seconds=-1)`, `30` and `30.0` each raise `ValueError` on both constructors; `None` and `timedelta(days=90)` are taken. 8 raises.
- `test_a_store_failure_raises_from_the_management_calls`: with the store closed, `exists()`, `fs.sessions(ALICE)` and `fs.remove_session(ALICE, "c")` each raise `VFSError` with 1 error of kind `vfs.unavailable.backend`.

Kept, in `tests/base/test_session_handle.py:154`, where the first cut put it:

- `test_a_handle_on_a_closed_file_system_answers_as_the_file_system`: per op, `errors[0]` is `vfs.unavailable.backend`, no warning is appended, and 0 calls are recorded; it gains that 0 statements reach the store.

Changed tests:

- `tests/models/test_kernel_rows.py:25`, `:27`: the drop order holds `vfs_sessions` first, and `KERNEL_FORMAT_VERSION == 2`.
- `tests/kernel_store/test_store.py`, the rows near `:436-437` that quote the tables to drop: `vfs_sessions, vfs_kernel_meta`.
- `tests/base/test_authority.py::test_a_session_cannot_reach_a_mount`: the public names of both faces are `ALL_OPS | {"authority", "cli", "exists", "id"}`, and `bool` joins the return annotations allowed.
- `tests/test_sync.py`: `sessions` and `remove_session` are in `MANAGEMENT_METHODS` with twins; `Session.exists` is the twin of `AsyncSession.exists`; each raises `RuntimeError` on a closed facade; the count of a session's coroutines is `len(ALL_OPS) + 2`, for `cli` and `exists`.
- `tests/lint/test_code_shape.py:78`: the rung holds `vfs.session_ids` and `vfs.session_records`.
- `tests/test_session_records.py`, new: `session_ref` of one authority built twice gives equal refs with `scope == (owner_key(a), id)`, and with a lone surrogate in a subject still gives a 64-character key; `taken_refusal("c")` is of kind `vfs.exists` with no path and no data; `CHECKED_OPS` holds 16 ops and none of `READ_OPS` or `grants`.

## Scope

One pull request, green at its end, whose gate is CI with the Postgres legs.

In, the code:

- `src/vfs/models/kernel_rows.py`: `vfs_sessions` in `build_kernel_tables`, `KernelTables.sessions`, `KERNEL_FORMAT_VERSION = 2`.
- `src/vfs/kernel_store/sessions.py`, new: `SESSION_TOUCH_SLACK`, `touch_window`, `owner_check`, `Resolved`, `resolve`, `find`, `sessions_page`, `remove`, `SESSION_CHILDREN`, `destroy_expired_sessions` and `destroy_removed_sessions`, `register_sessions(store, *, lifetime)`, and `SESSIONS_PAGE_DEFAULT`.
- `src/vfs/kernel_store/store.py`: the keyword `once: bool = False` of `commit`, which runs its function on one try, as the flush at close does.
- `src/vfs/session_records.py`, new: decision 3's names and `taken_refusal`.
- `src/vfs/session.py`: the slot `_ref`, the check at the head of the 16 coroutines of `CHECKED_OPS`, and `exists`.
- `src/vfs/sync_session.py`: `exists`.
- `src/vfs/base.py`: `session_lifetime`, `register_sessions` in the constructor, `sessions`, `remove_session`, and the private `_owner_check(ref, op)` the handle calls, which turns a store failure into decision 5's warning; its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:31`) is set to the new count in the same commit, by ruling 74.
- `src/vfs/sync.py`: `session_lifetime`, `sessions`, `remove_session`.
- `src/vfs/ops.py:121-124`: two names in `MANAGEMENT_METHODS`, and its docstring.
- `src/vfs/__init__.py`: `SessionInfo`, `SessionPage`.
- `tests/lint/test_code_shape.py:78`.
- `agents/2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md`: one sentence after its decision 5, which cites decision 7's requirement and names the test its landing carries. It is written by the commits that answer the reviews of this spec, beside this text.

In, the tests under "Tests", and the docs under "What the docs must say".

Out: everything under "Left as it is", and every table but `vfs_sessions`.

## What the docs must say

- **A session is stored by its first changing call.** Asking for a handle stores nothing; the first write, edit, grant or `run` through it stores the session, and from then on its id belongs to that authority in the whole file system.
- **Reads through a handle never touch the session store.** They cost what the direct call costs and are judged by the caller's rights alone. A shell line through a handle is not checked either: it stores nothing and is refused nothing, whatever it changes.
- **A session used only for reads and shell lines is not stored, is not listed and does not hold its id.** With a lifetime set, a stored session expires that long after its last changing call however often it is read, and once `fs.destroy()` has run, another caller may take its id; keep a session alive by a changing call, or set no lifetime.
- **Another authority's changing call through the id is refused with `vfs.exists`,** and reaches nothing of the session. The refusal says the id is in use and nothing else. Two callers who change something through a new id at the same moment: the first to commit holds it, and the other's call is refused before it runs. Once a session has a folder under `/tmp`, the refusal tells a caller that the folder of that id exists, the same fact as the id being in use.
- **`fs.session(authority)` with no id makes a new session at its first changing call,** kept until removed when no lifetime is set.
- **`exists()`** answers for the caller's own session, and is `False` for an id another caller holds.
- **`fs.sessions(authority)`** lists one's own sessions a page of 100 at a time; the system authority sees every owner's. **`fs.remove_session(authority, id)`** removes one's own session at once and frees its id.
- **A session never expires unless `session_lifetime` is set,** and then it is gone that long after its last changing call, whose time may be up to five minutes behind. With no lifetime the sessions are kept until removed, so a host that makes a session for every conversation sets a lifetime or removes them; `fs.destroy()` is what reclaims expired ones and keeps a listing's walk short.
- **When the session store cannot answer,** a changing call still runs, with a warning that its session was not stored.
- **Where sessions live:** in the root storage's database; a file system whose root is in memory keeps them in memory, for one process.

Pages, each changed:

| Page | Change |
|---|---|
| docstrings of `AsyncVirtualFileSystem` (`session_lifetime`), `.sessions`, `.remove_session`, `.session`, `AsyncSession`, `AsyncSession.exists`, `Session.exists`, `SessionInfo`, `SessionPage`, and the same on `VirtualFileSystem` | the content above, each in the words of the call |
| `documentation/reference/python-api/sessions.md` | adds `::: vfs.SessionInfo` and `::: vfs.SessionPage`, and one paragraph: the first changing call stores the session, reads never touch the store, and another caller's changing call is refused `vfs.exists` |
| `documentation/reference/glossary.md`, the term Session | "A session is stored by its first changing call, and its id is then held by the caller it was made for." |
| `documentation/how-to/keep-a-session-for-each-conversation.md` | the section on finding, expiring and deleting sessions: `fs.remove_session(scout_is, "conv_123")` removes at once; a lifetime, and `fs.destroy()`, for the rest; and both sentences of the second item above: a session used only for reads and shell lines is not stored, listed or held, and a stored one with a lifetime expires after its last changing call however often it is read |
| `documentation/how-to/take-vfs-to-production.md:74` | unchanged words; it already names sessions past `session_lifetime` |
| `documentation/reference/planned-api/sessions-and-turns.md:170-181` | the row of `SessionInfo` names the columns that arrive with spec 4 (`parent`, `fork_before`, `turns`) as later |
| `documentation/maintainers/kernel-store.md:169-171` | "Not built yet" no longer lists sessions; the store registers the two session destroyers; one sentence under rule 3: "A session's owner check runs only on a changing call, so rule 3 holds for a read through a handle."; and rule 6 gains: "A session's claim is a claim before with no completion; a change goes on when the claim cannot be written, and a claim that landed holds the id whether or not the change follows." |
| `documentation/maintainers/how-we-name.md` | the row for `add` and `remove` gains `remove_session()` |

## Earlier decisions this reverses

- **Draft decision 17's use written behind for every call.** A read touches no store (decision 4); a changing call touches the row itself (decision 8).
- **This spec's own earlier text,** "stored the first time it has something to remember" and its choice 1, "refused at the first record that would store something", and its first version under review, which checked every call and kept a proof of holders in each process. Decided on 2026-12-06: only a changing call is checked, and nothing is kept between calls (decisions 4, 5 and 10).
- **The first cut's decisions 10 and 11,** "refused ... at the first record that would store something" and "at the first stored record": under ruling 40 every changing call through a held id is refused (decisions 5 and 6).
- **Draft decision 18's stored `expires_at`.** Worked out from `last_used_at`, by the ruling of 2026-11-23 (decision 13).
- **Draft decision 22's step 1 inside `resolve` for any expired row.** Only a row of the same owner is ended there, by its key; another owner's waits for a call of its own (decisions 9 and 15).
- **Draft decision 13's lineage columns and draft decision 27's `make_fork`,** moved to spec 4's landing (decision 17).

## Needs other specs meet

- **Spec 3:** `resolve` returns `Resolved`; a stamp of a ref in `taken` is stored nowhere; its guard reads `find` and refuses a taken id with `taken_refusal` before it judges a stamp; its flush moves `last_used_at` through `resolve(touch=True)`; it adds `store.drain(ref.scope)` to `exists` and the withdrawal of its waiting rows to `remove_session`'s step 1; `remove_stamps` joins `SESSION_CHILDREN` first.
- **Spec 4:** `start_turn` and `fork` are changing calls under decision 4, and their records are kernel-table records under decision 7, each resolving the session's key in its own transaction; `start_turn` raises `WriteConflictError` with `taken_refusal` for a taken id; `fork` follows decision 17 and adds `make_fork` and the four lineage columns, with its own move of `KERNEL_FORMAT_VERSION`; its S1 statement's `s.expires_at > :now` becomes `s.last_used_at > :cutoff` when a lifetime is set; `turns` reads by `find`; `parent`, `fork_before` and `turns` join `SessionInfo` and the listing; `remove_turns` joins `SESSION_CHILDREN` last.
- **Spec 5:** its change rows store nothing for a ref in `taken`, inside `record_after`; `remove_changes` joins `SESSION_CHILDREN` second.
- **Spec 7:** a job stored through a handle raises for a taken id; `jobs` reads by `find`; `cancel_session_jobs` runs in decision 14's step 1 and in decision 9's step 2.
- **The clipped-output spec:** its decisions 4 and 5 meet decision 7's requirement and cite it, by the sentence this landing adds to it; it chooses among decision 7's candidates; the end of a folder runs before decision 14's step 1 and before `sessions_expired` marks a row; and its landing carries a test that frees the id and gives it to another owner between the claim and the save, and counts 0 files of the first owner in the new owner's folder.
- **The exec spec:** the blocks a tool call returns, saved in `/tmp/<session id>/output/` by item 14 of its rulings, are a save under decision 7 and meet its requirement, with the same test.

## Not checked

- **Postgres.** No statement here was run on it. The Postgres leg in CI runs every test above that names both engines, among them the eight-owner claim, the two stores on one place and the two claims of one expired row, which check decision 5's account of the arbiter and decision 9's mark at READ COMMITTED, and the default that null ids are distinct.
- **The share of changing calls made through a session** in a real deployment; the cost takes all of them.
- **The size of a row.** It is an estimate by comparison.
- **The statement count of the eight-claim probe.** It recorded 11 statements, one more than 3 for the winner and 1 for each of seven others; the extra one was not traced, and is taken to be the opening of a pooled connection.
- **The docs site.** `scripts/docs.sh check` was not run.

## Choices to confirm

1. **Which calls are checked. Decided on 2026-12-06:** the 16 changing ops; never a read. Taken within that: `cli` is not checked, since a line may only read; its first session state arrives with the clipped-output spec under decision 7. That reason holds in this cut only: under the clipped-output spec's decision 4 a session's folder is made before its first line, so from that landing every session's first line, read-only or not, waits for one claim and one folder write, and a later line claims again only when it saves. The other side checks every line now, which puts a writer on a read-only line's path.
2. **No memory of holders between calls.** Taken: every changing call reads the row, about 37,500 reads a day, and nothing is stale. A cache of holders in each process can be added later for changing calls, at the price of staleness across processes.
3. **Who removes a session.** Taken: its owner alone, the system authority included for its own. The system authority's listing shows every owner's, as the planned API says. A removal of another owner's session by the system authority can be added later.
4. **A check the store cannot answer.** Taken: the changing call goes on with a warning, as the kernel store page promises the file verbs do (decision 5). Refusing it is the other side.
5. **The fork's row and columns.** Taken: specified here and built by spec 4 with its one caller. The other side builds `make_fork` now with no caller.
6. **The names on the row.** Taken: `actor` and `subjects` stored for the system authority's listing, with a NUL or a lone surrogate replaced by U+FFFD as the action log does. The other side stores the owner key alone and lists every owner's sessions without names.

## Answers to the review of 2026-12-06

- **H1.** Decided on 2026-12-06 and written as decision 4: a read through a handle sends nothing to the store, the check runs only on the 16 changing ops (decision 5), the file verbs go on when the store's format is refused, and rule 3 of the kernel store page stands. The proof of holders, whose only reason was to spare the read path, is removed (decision 10).
- **M1.** Decided on 2026-12-06 and written as decision 7, which the clipped-output spec cites by one added sentence.
- **M2.** Answered by removal: the use written behind and its keyed kind are gone, so no pending row of one owner can replace another's; the claim is a synchronous `commit`, and the first to commit holds the id in one process as across processes. The review's fourth row is not needed; its test is kept as `test_two_owners_in_one_process_leave_the_first_holder`.
- **M3.** Taken: decision 9's step 2 marks by `session_key` with `removed_at IS NULL AND last_used_at <= :cutoff`, with `test_two_claims_of_one_expired_row_leave_one_live_row`.
- **Lows.** L2, L3, L4, L5 and L7 are taken as written (decisions 15, 12, "Earlier decisions this reverses", "Tests"). L6 is taken for its second and third facts; its first, a five-minute stale refusal, no longer happens. L1 and L8 answered machinery that is removed, the proof and the written-behind kind, and need nothing.

## Answers to the second review of 2026-12-06

- **M1.** Decided on 2026-12-06 and written as decision 7: a claim in the store's transaction can never guard a save in a mount's, so decision 7 states the requirement (nothing lands under `/tmp/<id>` unless the folder is the saving owner's at the moment of the save, and a folder never outlives its row into another owner's hands), the rule (held by the save's own rows and rights, and by the order of freeing), the candidates, unchosen, and what this cut provides (the claim with `touch=True`, `find`'s key, and freeing in calls of its own); its two paragraphs now agree that a kernel-table record resolves in its own transaction. The clipped-output spec's sentence cites the requirement, and the review's test of a retaken id is required of the saving specs.
- **Lows.** All six taken: L1 in decision 5 and the kernel store page's row; L2 in the outcome, the docs list and the how-to's row; L3 in decision 5 (`not self._mounts`); L4 in choice 1 and "Needs other specs meet", with the exec spec in "Builds on"; L5 under "Per lock", with the claim and the touch bounded to one try by `commit(once=True)`; L6 in decisions 12 and 15, "Scope" and "Tests", and the probe's docstring renumbered.

## One line

A session's row is claimed by the first changing call through its handle, in the root's kernel store, unique by its id across the file system and held by the owner key of the authority it was made for; every later changing call by another owner is refused with `vfs.exists` before it runs, a read or a shell line through a handle never touches the store, nothing is saved under the id unless its folder is the saving owner's at the moment of the save, and a row is removed by its owner, or past a lifetime the host sets, in bounded chunks.
