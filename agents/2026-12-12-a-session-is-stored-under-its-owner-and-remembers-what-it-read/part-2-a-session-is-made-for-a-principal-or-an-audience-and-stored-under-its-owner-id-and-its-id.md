# A session is made for a principal or an audience by one awaited call, is stored under its owner id and its id, and only the system authority lists or removes one

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It was reviewed in three rounds and amended, and [the review](reviews/2026-12-13-part-2-spec-review.md) holds each finding, its answer and the verdict of its third round, "Fit to build". It was amended once more that day, after parts 3 and 9 were drafted and each found that a session that expires had no step that ended what it keeps outside the kernel store: decisions 4, 8 and 12 to 14 now give a session's row a `life`, mark a removal by the key it read, and make the expiry and the reclaim a routine of the kernel that runs two lists of endings. The review's fourth round found that an ending by name could still end the folder of a session made again under the name, and ran it on Postgres; decisions 4, 5, 8 and 12 to 16 now close a row before its name is freed, so the name is held while what it finds is ended. A fifth round confirmed that and found that a long pass shortened the grace; decisions 5, 7, 8 and 12 to 14 answer it, and a sixth round found the part fit to build with three write-ins, which are made, beside three that the draft of part 9 asked for. A seventh amendment, on 2026-12-13, answers H1 of [the review of part 8](reviews/2026-12-13-part-8-spec-review.md), which ran on both engines a pass and a removal that took on a fork's forming row before the fork opened and then freed and reclaimed the opened fork by its key: the terms and decisions 5, 12, 13, 16 and 17 now test the row again in every free, in `reclaim_markers` and in every delete of a marker, a free names the close it follows, a removal whose free finds the row live or closed again is told to call again, and the words of a closing row speak of a making; the same amendment takes four points that the amendments of parts 5 and 9 raised, in decisions 8, 13, 14 and 17: a row written behind in another process that lands under a name made again, the module that holds the functions of `SESSION_CHILDREN`, a count of markers kept in the pass's warning, and a database that was not mounted when a life was ended. Its statements were run on both engines in every order the review ran, and in three more, by [this probe](probes/part_2_what_a_free_does_to_a_row_that_opened.py) ([its output](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md)). Nothing is built. It is part 2 of [the plan for spec 4](plan.md), "A session is stored and remembers", of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is converted from [the session's row](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md), decisions 1 to 3, 8 to 14, 16 and 18, under the plan's rulings 2, 5, 6, 11, 12, 14, 17 to 20, 22, 26 and 30 to 32. It replaces the draft of 2026-12-12, which stored a session under an owner key and wrote its row behind a call. Its statements were run on SQLite and on Postgres 16: [the audience's and the session's](probes/part_2_audience_output.md) by [this probe](probes/part_2_what_the_audience_and_session_statements_do_on_each_engine.py), and the mark, the markers and the locking read [earlier](probes/part_2_output.md). It rests on the session's handle and the kernel store, both built, and on spec 2's rule for a principal's name, which is not on `dev`. Round 7's review (findings 33 to 35) said "Fit to build" at `1dbc4714`, and its three Lows were written in after it: the unlocked read that sorts `reclaim_markers`' answer is named, the late-stamp departure covers a flush of this process in flight at the discard, and the new term is "Formed" rather than "Opened", with `OpenedSession` kept, since four parts cite that name and the term was used once.

## The outcome wanted

- An application makes a session with one awaited call, for one principal or for an audience of several: `await fs.session("thread-7", principal="ann", actor="assistant")` or `await fs.session("thread-42", audience=["ann", "bob"], actor="assistant")`. The same call serves the first message and every later one: it finds the session or makes it.
- The application passes people. It never makes, names or passes an audience. vfs finds the audience of exactly those people or makes it, and vfs makes its id.
- A session is stored under its owner id and its id. The owner id is the one principal's id, or `audience:` and a number for several. Two owners that say one id have two sessions.
- A handle shows who it is for: `session.audience.id` and `session.audience.members`. A member is added or removed through it, and a member added can read what every session of that audience holds.
- The system authority, and no other caller, lists sessions and removes one: `fs.sessions(...)` and `fs.remove_session(owner, id)`. A removal is complete when the call returns.
- A session unused for a year is removed by `fs.destroy()`. A host sets `session_lifetime` for less, for more or for none.

How it is seen: after `await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")`, the system's listing shows one row with the owner id `audience:1`, the id, the actor and the two members; the same call again returns a handle of the same owner id and writes nothing; and after `remove_session`, no table holds a row of it.

## Builds on

- **The handle, built.** `fs.session(authority=None, id=None)` (`src/vfs/base.py:774`), `AsyncSession` with its three slots (`src/vfs/session.py:66`) and its synchronous twin (`src/vfs/sync_session.py:45`, `src/vfs/sync.py:279`). An anonymous authority is refused a handle, and the system authority is one owner.
- **The kernel store, built.** `query`, `commit`, `insert_rows`, `upsert_rows`, `key_chunks`, `row_chunks`, `delete_where`, `register_destroyer`, `destroy_expired` and `now` (`src/vfs/kernel_store/store.py:231`, `:243`, `:291`, `:298`, `:336`, `:340`, `:353`, `:460`, `:466`, `:223`), and a destroyer (`src/vfs/kernel_store/destroy.py:34`, `:41`). The eight rules for code that keeps a record are at `documentation/maintainers/kernel-store.md:158-167`.
- **A writer's serialization point, built for the storage and not yet offered by the store.** `EngineCore.serialization_point(connection, key)` takes an advisory lock on Postgres that is held until the transaction ends, and does nothing on SQLite, whose writer began with `BEGIN IMMEDIATE` (`src/vfs/storage/backends/database/core.py:266-275`). `advisory_key(text)` makes the key (`src/vfs/storage/backends/database/engine.py:146`). The store's core is an `EngineCore` (`store.py:890`).
- **An authority and a principal's name, built.** `Authority.of`, `Authority.on_behalf_of` and `Authority.system` (`src/vfs/authority.py:225`, `:236`, `:253`); a subject set holds at most `MAX_SUBJECTS`, 64 (`authority.py:82`); the name `system` is reserved "so the name can never collide in an `owner_id` column" (`authority.py:66-68`); a name that begins `group:` is refused as a principal (`authority.py:135`, `:538`).
- **The id rule and the made id, built** (`src/vfs/session_ids.py:41-80`).
- **Spec 2's part 2, on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` at `1b4c1a87` and not on `dev`.** Relied on: its decision 1, a name is a `str` of 1 to 255 characters with no refused character; its decision 6, a name is stored exactly as given. This part is built after it lands on `dev`. Reason: a name Postgres cannot store fails the insert of a member's row.

## Terms

- **Audience.** The principals a session acts for. One principal is an audience of one and has no record: its id is the principal's id. Several principals are a record vfs stores, with an id vfs makes.
- **Owner id.** What a session is stored under: a principal's id, `audience:` and a number, or `system`. The actor is no part of it.
- **Name.** A session's owner id and its id together. A name has at most one session at a time.
- **Set.** The distinct ids of an audience's members. Two audiences may be of one set.
- **Set digest.** 64 hexadecimal characters worked out from a set, by which the audiences of a set are found in one indexed read.
- **Point.** The serialization point of a set: a lock, named by the set digest, that a writer holds until its transaction ends.
- **Live.** A session's row whose `removed_at` is null. Only a live row is a session: it is found, listed, resolved and used.
- **Close.** The one `UPDATE` that sets `removed_at` on a live row. From its commit the session does not exist, and its name is still held.
- **Closing.** A row that was closed and whose `id` is kept. Its name is held by the unique constraint while what the name finds is ended.
- **Free.** The one `UPDATE` that sets `id` to null on a closing row. From its commit the name is free and the row is a marker.
- **Marker.** A session's row after its name was freed: its `id` is null, its `removed_at` is set, and its key and its `life` are all that is left to reclaim what it kept.
- **Formed.** A row inserted closing and later made live by an `UPDATE` that sets its `removed_at` to null. Part 8 makes a fork so: its row is forming, closing to every reader of this part, until its copy is whole, and its opening tests that `removed_at` is set and `id` is kept. Nothing else sets `removed_at` to null, and a marker is never made live. The term is not "opened", so that it is not read as `OpenedSession`, which names every session found or made.

## What the code does today

Read at `63e83d8d`.

- `fs.session` is a plain function that does no I/O and returns a handle of three slots (`src/vfs/base.py:774-791`, `src/vfs/session.py:66`). A handle stores nothing.
- The kernel store holds one table, `vfs_kernel_meta`, and `KERNEL_FORMAT_VERSION` is 1 (`src/vfs/models/kernel_rows.py:27`, `:54`). The prefixes a kernel table may begin with are `vfs_kernel_`, `vfs_session` and `vfs_job` (`kernel_rows.py:30`).
- A set of several subjects has no name of its own: `owner_subject` is `None` for it (`authority.py:277-290`), and `owner_key` is a hash that includes the actor (`authority.py:504-529`).
- A principal named `audience:1` is lawful today. `principal_id` and `Principal` refuse the reserved names, `*` and the prefix `group:` and nothing else (`authority.py:131-142`, `:532-540`), and a grant to a name of any prefix but a reserved name is stored (`src/vfs/storage/backends/database/rights.py:1525-1529`). Run on `dev` at `9c41cb12`: a grant to `party:ann+bob` succeeded.
- `fs.destroy` of the root's trash already runs the store's destroy pass, and its docstring already names "sessions past `session_lifetime` where one is set" (`src/vfs/base.py:1639`). No constructor takes `session_lifetime`.
- The management methods are eight, none of a session (`src/vfs/ops.py:300-311`).

## The problem

A session has no record. Nothing can list the sessions a deployment holds, nothing ends one, and every later part of spec 4 needs one row to store its turns, its stamps and its folder under.

A session also has no owner that can be written as one readable name. The folder of part 3 is `/tmp/<owner id>/<id>`, and a call for several people has no id today. The plan's rulings 17 to 22 and 30 give it one: the audience.

What is left to decide is how one call finds or makes an audience and a session when two first messages arrive at once, how a member is added and removed, what a listing and a removal are when only the system authority may make them, and what a year's lifetime does to a row.

## Decisions

### 1. The rows live in the kernel's store, in the place the root storage names

A file system has one kernel store, and the three tables of this part live there and nowhere else: in the root's SQLite file, in the root's Postgres schema, or in the store's second SQLite database in memory when the root names no place. A mount beneath the root is never asked. A file system whose records are in memory makes, lists and removes its sessions with the same statements and loses them with the process.

Reason: the source's decision 1, unchanged. Every record of the kernel is in the root's place.

### 2. `fs.session` is awaited and takes the conversation's id, then a principal, an audience or an authority

**Decided 2026-12-13** (the plan's rulings 26, 31 and 32).

```python
async def session(
    self, id: str | None = None, *,
    authority: Authority | None = None,
    principal: str | None = None, audience: Sequence[str] | None = None,
    actor: str | None = None,
) -> AsyncSession: ...
```

- **At most one of `principal`, `audience` and `authority` is given.** Two together raise `ValidationError` with one `vfs.invalid` error, "give principal, audience or authority, and only one". With none, the caller is `caller_for(None, default_authority, op="session")` (`authority.py:422`), as today, and the anonymous caller is refused as today.
- **`principal`** is one principal's id as a `str`. The session's authority is `Authority.of(Principal(principal))`, or with an `actor`, `Authority.on_behalf_of({Principal(principal)}, actor=Principal(actor, kind="service"))`.
- **`audience`** is a `list` or a `tuple` of ids and nothing else. A `str` is refused with `vfs.invalid`, "audience is a list of principal ids", so that a name is never read letter by letter. It holds 1 to `MAX_SUBJECTS` distinct ids; a repeated id is one member, and none or more raises `vfs.invalid`, "an audience holds 1 to 64 principals". The authority is `Authority.on_behalf_of({Principal(m) for m in audience}, actor=Principal(actor, kind="service"))`. `audience=["ann"]` and `principal="ann"` name the same session.
- **`actor`** is the id of the program making the calls. With one principal it may be left out, and the principal is then its own actor. With several it must be given, or the call raises `vfs.invalid`, "a session for several principals names its actor". It is given on every call that makes or finds the session; the file system object holds no default actor. Ruling 31 is read as: no default actor is held, and a call for one principal that names no actor is that principal acting for itself, as `Authority.of` builds it. `actor` with none of `principal`, `audience` and `authority` raises `vfs.invalid`, "actor is given with principal or audience".
- **`authority`** is an `Authority` built elsewhere: from a verified token, from an attested room, or `Authority.system()`. It is given in place of the other three, and `actor` beside it raises `vfs.invalid`, "an authority names its own actor". Its subjects are the session's people.
- **Each id is lawful.** `principal`, each member and `actor` pass `principal_id` (`authority.py:532`) and the rule of spec 2's part 2, or the call raises `vfs.invalid`, "<argument> is not a lawful principal id", with the argument's name and never its value.
- **A plain id is a `user`, and a plain actor is a `service`.** A caller that needs another kind or a scope passes `authority`. Reason: a kind and a scope change no right and no owner id; they are read by the call log alone.
- **`id`** is as today: `None` makes one with `new_session_id()`, and a given id passes `check_session_id`.
- **The call does I/O.** It runs decision 5 and returns the handle. The synchronous face's `session` takes the same arguments and goes through `_await` (`src/vfs/sync.py:972`).
- **The earlier signature is removed.** `fs.session(authority, id)` with the authority first is not kept: the design is not released, and every call site, test and page moves to the id first.

Reason: the rulings. A principal or an audience reads as what a session is for; an audience that is always a list cannot be confused with a name; and an audience's id is only known after a read, so the call is awaited.

### 3. The owner id is the principal's id, `audience:` and a number, or `system`; `audience:` becomes a reserved prefix

**Decided 2026-12-12** (the plan's rulings 14 and 17, as renamed by ruling 30).

| The session's subjects | Owner id | Record of an audience |
|---|---|---|
| one principal `p` | `p`, exactly as given | none |
| several principals | `audience:<n>`, where `n` is the audience's key in decimal | one row, and one row for each member |
| none: the system authority | `system` | none |

- **The actor is no part of it.** `ann` through `assistant` and `ann` through `helper-bot` with one id are one session.
- **`AUDIENCE_NAME_PREFIX: Final = "audience:"`** joins `src/vfs/authority.py` beside `GROUP_NAME_PREFIX`. `Principal.__post_init__` and `principal_id` refuse a name that begins with it, as they refuse `group:`, and `_lawful_principal` in `rights.py` refuses it, so no principal, no grant and no member of a group carries it. `membership_refusal` already calls `_lawful_principal` for a member (`rights.py:1519`).
- **So an owner id names one thing.** No principal is named `system` or begins `audience:`, so the three forms never meet in the column.
- **`owner_key` is left as it is** and is not used by a session. It is still what a job and a call's row may name a caller by.

Reason: the rulings: a path an agent reads and an operator types, an id that does not change when an agent is renamed, and one name for several people. The reserved prefix is what makes "a grant never names an audience" (ruling 17) a refusal and not a convention.

### 4. Three tables: `vfs_audiences`, `vfs_audience_members` and `vfs_sessions`

`vfs_audiences`:

| Column | Type | Holds |
|---|---|---|
| `audience_key` | `BigInteger().with_variant(Integer, "sqlite")`, `Identity()`, primary key, `sqlite_autoincrement=True` | Handed out by the engine and never reused. The audience's id is `audience:` and this number. |
| `member_digest` | `BytewiseString(64)`, not null | The set digest of its members now (decision 6). |
| `created_at` | `DateTime(timezone=True)`, not null | When the row was written. |
| `check_at` | `DateTime(timezone=True)`, null | Set when a marker of one of its sessions is deleted: the audience may have no session left (decision 13). |

`vfs_audience_members`:

| Column | Type | Holds |
|---|---|---|
| `audience_key` | `BigInteger().with_variant(Integer, "sqlite")`, not null | The audience. |
| `principal_id` | `BytewiseString(255)`, not null | One member's id, as given. |

`vfs_sessions`:

| Column | Type | Holds |
|---|---|---|
| `session_key` | `BigInteger().with_variant(Integer, "sqlite")`, `Identity()`, primary key, `sqlite_autoincrement=True` | Handed out by the engine and never reused, as an entry's key is. |
| `owner_id` | `BytewiseString(255)`, not null | The owner id of decision 3. |
| `audience_key` | `BigInteger().with_variant(Integer, "sqlite")`, null | The audience's key when the owner is a recorded audience, else null. |
| `id` | `BytewiseString(255)`, null | The id as given or made. Null once the row is a marker. |
| `actor` | `BytewiseString(255)`, not null | The actor of the call that made the row, as given. |
| `created_at` | `DateTime(timezone=True)`, not null | When the row was written. |
| `last_used_at` | `DateTime(timezone=True)`, not null | Moved at most once a window (decision 9). |
| `removed_at` | `DateTime(timezone=True)`, null | Set by the close. |
| `life` | `String(26)`, not null | 26 lower-case characters from 128 random bits, made with the row and kept on the marker. It names this one life of the name in the rows a session keeps on a mount (decision 14). |

- **Constraints and indexes.** `uq_vfs_sessions_owner_id`, unique on `(owner_id, id)`. `ix_vfs_sessions_owner` on `(owner_id, session_key)`, for a page of one owner. `ix_vfs_sessions_audience` on `(audience_key, id)`, partial where `audience_key` is not null on both engines, as `src/vfs/models/rows.py:229` writes a partial index. `ix_vfs_sessions_last_used_at` on `(last_used_at, session_key)`, partial where `removed_at` is null on both engines, so a closed row leaves the index the expiry reads. `ix_vfs_sessions_removed_at` on `(removed_at, session_key)`, partial where it is not null. The second column of each is the key a round of decision 13 reads past. `ix_vfs_audiences_digest` on `(member_digest, audience_key)`. `ix_vfs_audiences_check_at` on `check_at`, partial where it is not null. The primary key of `vfs_audience_members` is `(audience_key, principal_id)`, and `ix_vfs_audience_members_principal` is on `(principal_id, audience_key)`. No foreign key, as no table in the tree has one.
- **The people of a session are its audience's member rows, one row each.** The plan's ruling 6 asked for a table of a session's people so that "the sessions of this person" is an indexed read. A session of one principal names its one person in `owner_id`; a session of several names them through `vfs_audience_members`. Members belong to the audience and not to one session, because ruling 20 makes a member added to an audience a member of every session it holds. The source's `vfs_session_subjects` is therefore not made.
- **A row's `life` is made by `new_session_life()`,** a new function of `src/vfs/session_ids.py` beside `new_session_id` (`:74`): the same 128 bits from the operating system's generator, written as 26 lower-case characters with no prefix. No constraint and no index holds it. It is read from the row and never searched for in the store.
- **Markers never meet.** A null `id` is distinct from every other on both engines, so one owner holds any number of markers beside its live and its closing rows (run on both engines, in the earlier probe).
- **The name is freed by a null `id`, not by a partial unique index.** `upsert_rows` names its conflict target by columns and carries no predicate (`store.py:328-330`).
- **Only names are stored.** A principal's kind, its scopes, the provenance and the source identity are not columns. The call log keeps all four for each call.
- **`BytewiseString`** (`rows.py:175`) pins `COLLATE "C"` on Postgres, so two ids are compared by bytes on both engines.
- **The tables join `build_kernel_tables`,** and `KernelTables` gains the fields `audiences`, `audience_members` and `sessions`. `KERNEL_TABLE_PREFIXES` gains `"vfs_audience"`.
- **`KERNEL_FORMAT_VERSION` becomes the value on `dev` plus one,** 2 at `63e83d8d`. A store of an earlier format is refused at first touch with `vfs.unavailable.schema`, and the file verbs go on. No migration is written: the design is not released. Spec 2 adds kernel tables too, so the two meet as a conflict on that one line; whichever merges second takes the value on `dev` plus one and updates the value `tests/models/test_kernel_rows.py` pins.

Reason: rulings 2, 6, 14 and 17. Every statement of decisions 5, 7, 11 and 13 was read on both engines and used the index named ([the output](probes/part_2_audience_output.md)).

### 5. One call finds or makes: a read when the session is there, and one transaction under the set's point when it is not

`open_session(store, authority, id, *, window) -> OpenedSession` in `src/vfs/kernel_store/sessions.py` is the whole of it. `OpenedSession` is a `NamedTuple` of `ref: SessionRef` and `life: str`, the life of the row found or made. The kernel's `session` builds the authority (decision 2), calls it, hands the life to what part 3 checks when the session is made, and builds the handle from the `SessionRef` alone (decision 8); the handle holds no life. Reason: every request then learns its session's life from the read it already sends, and `life_of` is left to a call that holds no fresh read.

**Step A, one `query`, no lock.**

1. For one subject `p`: `SELECT session_key, owner_id, audience_key, last_used_at, removed_at, life FROM vfs_sessions WHERE owner_id = :p AND id = :id`.
2. When step 1 found nothing, or for several subjects: `SELECT s.session_key, s.owner_id, s.audience_key, s.last_used_at, s.removed_at, s.life FROM vfs_audiences a JOIN vfs_sessions s ON s.audience_key = a.audience_key AND s.id = :id WHERE a.member_digest = :d ORDER BY a.audience_key LIMIT 1`, with `d` the set digest of the subjects.
3. The system authority reads step 1 with `owner_id = 'system'` and never step 2.

A session found whose `last_used_at` is inside the window ends the call: one or two statements, and nothing written. A session found outside the window is returned after step C. Nothing found goes to step B.

A row found whose `removed_at` is set is closing (decision 12), or forming (part 8): the call is refused with one `vfs.unavailable` error, retryable, "the session is being made or removed; call fs.session again", nothing is made under its name, and no touch is put behind. A row closing for more than `SESSION_CLOSE_GRACE` is refused with one `vfs.unavailable` error that is not retryable, "the session's making or removal could not finish; the system's fs.remove_session(owner, id) ends it or raises why". Reason for the words: a fork's forming row is read here as a closing row, and a row past the grace may be a fork whose process stopped, which a removal ends, or a name whose ending fails, whose failure a removal raises. A row read at step B.2 or B.5 whose `removed_at` is set is answered as step A answers it. Reason: while a row is closing, what its name finds is being ended, and a session made or used under the name then would lose it.

**Step B, one `commit`, when no session was found.**

1. `await store.serialize_on(transaction, AUDIENCE_POINT + d)`: the set's point (decision 7). The system authority, which has no set, takes no point.
2. Step A again, inside the transaction. A rival that held the point has committed, and its session or its audience is now read.
3. A session found is returned, with step C when due.
4. For one subject: the owner id is `p`. For several: `SELECT audience_key FROM vfs_audiences WHERE member_digest = :d ORDER BY audience_key LIMIT 1` reads the oldest audience of the set. When there is none, one `INSERT INTO vfs_audiences (member_digest, created_at) VALUES (:d, :now) RETURNING audience_key`, a statement of the module's own with fixed binds by rule 5 of the kernel store's rules, writes the audience and returns its key (run on both engines), and one `insert_rows` writes a row for each member. `insert_rows` itself returns nothing (`store.py:291-296`).
5. `upsert_rows(transaction, sessions, [row], key=("owner_id", "id"), update=())` writes the session, with `created_at` and `last_used_at` at `store.now()`, then the row is read by its name.

**Step C, written behind, when a session was found outside the window.** `store.put_behind(SESSION_TOUCH, [{"session_key": k}], scope=ref.scope)`, and the handle is returned; `fs.session` awaits nothing for it. `SESSION_TOUCH = BehindKind(name="session_touch", write=write_touches, key=("session_key",))` is registered by the kernel's constructor, and its flush sends `UPDATE vfs_sessions SET last_used_at = :now WHERE session_key IN (...) AND removed_at IS NULL AND last_used_at <= :now - :window`, the keys cut by `store.key_chunks`. It takes no point. A touch that is lost, because the buffer was full or the process died, leaves `last_used_at` one request older; the next call sends it again. Reason: a touch as a writer on the caller's path would queue on SQLite behind the file's one writer, about 21 seconds through four tries (`documentation/maintainers/kernel-store.md:154`), and then refuse a handle to a session that was already read.

| Case | Statements, Postgres | Statements, SQLite |
|---|---|---|
| one principal, the session is there and fresh | 1 | 1 |
| several people, the session is there and fresh | 1 | 1 |
| the session is there and a touch is due | 1 on the call, and 1 behind it | 1 on the call, and 1 behind it |
| one principal, the first call of a session | 2 read, then 1 point, 2 read, 1 written, 1 read | 2 read, then 2 read, 1 written, 1 read |
| several people, the first call of a session in an audience that is there | 1 read, then 1 point, 2 read, 1 written, 1 read | 1 read, then 2 read, 1 written, 1 read |
| several people, the first call of their first session | 1 read, then 1 point, 2 read, 3 written, 1 read | 1 read, then 2 read, 3 written, 1 read |

- **A new session of a set goes to its oldest audience,** and an audience is made when the set has none (ruling 22).
- **The people must match exactly.** A call for `ann` and `bob` reaches only an audience whose set is exactly those two. A call whose list is out of date reaches another audience or makes one, and starts an empty session; it is never refused and never opens a session of other people (ruling 19).
- **The digest is the test of a set.** Two sets with one SHA-256 digest are treated as one set, as `owner_key` treats two owners (`authority.py:504-529`). The member rows are not read to find a session.
- **Without the point, two first calls make two audiences.** Run on Postgres: two transactions that each read no audience of a set each inserted one, and the set was left with two. With the point, the second waited for the first and then read its audience. On SQLite a `commit` is the file's one writer. An engine on the generic floor has no point: there two first calls of one set at one moment may leave two audiences, and every later call reaches the older.
- **The point is taken first in its transaction and held for at most six statements.** Who waits behind it: another first call of a session of the same set, and a change of members to or from that set. No verb call takes it, no call of a session that is already stored takes it, and a plain read does not wait for it (run).

Reason: ruling 26 makes the session with one call, and rulings 19 and 22 say how its audience is found. The read comes first because a session is made once and found on every later request, about 14,000 requests a day for 3,500 sessions made.

### 6. The set digest is a SHA-256 over the sorted distinct ids

```python
AUDIENCE_DIGEST_DOMAIN: Final = "vfs.audience.v1"

def audience_digest(members: Iterable[str]) -> str: ...   # 64 lower-case hexadecimal characters
```

It is the SHA-256 of a JSON array of two items, the domain and the sorted distinct ids, written and encoded exactly as `owner_key` writes its own (`authority.py:527-529`): each character kept as itself, no space, UTF-8 with a lone surrogate encoded as its own bytes. It is worked out for one subject as for several, because an audience that shrank to one member is found by it (decision 7).

Reason: one indexed column finds the audiences of a set whatever the number of members, and the encoding is the one the tree already trusts for an owner.

### 7. A member is added or removed through `session.audience`, in one transaction under the points of both sets

**Decided 2026-12-12** (the plan's rulings 18, 20 and 22) **and 2026-12-13** (ruling 32, the three verbs).

```python
class SessionAudience:
    id: str                      # the owner id
    members: tuple[str, ...]     # sorted; empty for the system authority
    async def add_member(self, principal: str) -> AudienceChange: ...
    async def remove_member(self, principal: str) -> AudienceChange: ...
    async def set_members(self, principals: Sequence[str]) -> AudienceChange: ...

@dataclass(frozen=True, slots=True)
class AudienceChange:
    id: str
    members: tuple[str, ...]     # after the change, sorted
    added: tuple[str, ...]
    removed: tuple[str, ...]
```

`session.audience` is a `SessionAudience` built with the handle. `id` and `members` are what the handle was made with and do not change. The synchronous handle's `audience` returns a `SyncSessionAudience` from `src/vfs/sync_session.py`, with `id`, `members` and the three verbs as plain methods that go through the facade's `_await`.

- **Who may call.** Whoever holds the handle. Reason: the code that names a session's people is already trusted to say who they are, and the three are methods of a Python object: no shell command, no MCP tool and no policy reaches them.
- **Only a recorded audience changes.** On a session whose owner is one principal or the system authority, each of the three raises `vfs.invalid`: "a session of one principal is that principal's own and takes no member; to share it, fork it to an audience (part 8)". Reason: a principal's own sessions are not one conversation, and adding a member to "the audience of ann" would open every session `ann` has ever had.
- **What a member may be.** A lawful principal id by decision 2. A group, an audience and a reserved name are refused by that rule. The result holds 1 to `MAX_SUBJECTS` members: an audience is never left empty, and a larger one is refused with `vfs.invalid`, "an audience holds 1 to 64 members".
- **`set_members`** takes the whole list, works out the difference from the stored members, and writes only the adds and removes that differ. `add_member` of a member and `remove_member` of a principal that is no member change nothing and answer with empty `added` and `removed`.
- **The transaction, one `commit`.** (1) The audience's `member_digest` and its members are read with no lock, and the new set is worked out from the stored members, never from the handle's. A change that differs in nothing stops here and writes nothing. (2) `serialize_on` takes the point of that digest and the point of the new set, in the order of their names, before any write. (3) The audience's row and its members are read again. When the row is gone the call raises `vfs.not_found`, "the audience is not stored: its last session was removed". When its digest is not the one of step 1, the try raises `StaleSnapshot` (`src/vfs/storage/backends/database/dialects.py:53`), and the store's retry runs it again from step 1 (`store.py:615`, `core.py:184-210`). (4) The check below. (5) `delete_where` and `insert_rows` on `vfs_audience_members` for the difference. (6) `UPDATE vfs_audiences SET member_digest = :new WHERE audience_key = :k`.
- **Why the set is read twice.** A handle may be older than another change. Run on Postgres by the review: two changes through two handles made for `ann` and `bob`, each taking the points of the handle's set, left two audiences of one set each holding one id. With the digest read, the points taken and the digest read again, the points held are those of the set as stored.
- **The one refusal of ruling 22.** The change is refused when it would leave two audiences of the same set each holding a session of the same id. The check is `SELECT mine.id, other.owner_id FROM vfs_sessions mine JOIN vfs_sessions other ON other.id = mine.id AND other.audience_key IN (SELECT audience_key FROM vfs_audiences WHERE member_digest = :new AND audience_key <> :k) WHERE mine.audience_key = :k LIMIT 1`; and, when the new set is one principal `p`, also `SELECT mine.id FROM vfs_sessions mine JOIN vfs_sessions other ON other.owner_id = :p AND other.id = mine.id WHERE mine.audience_key = :k LIMIT 1`, since a principal is the oldest audience of its own set. A row found raises the class of `vfs.exists`, with the detail "audience:3 has the same members and also holds thread-42", naming the other owner and one id. A closing row keeps its `id` and matches, as it keeps its name; a marker has a null `id` and matches nothing.
- **An audience that shrinks to one member keeps its id and its sessions.** It is the one audience of one that has a record: ruling 17 gives an audience of one none, and ruling 22, which forbids refusing the remove, is followed. It is found by the digest of its one member in step A.2 of decision 5. A new session of that one principal still goes to the principal itself, the oldest of its set.
- **The handle does not change.** A handle is its people as of the call that made it. After a change, the application names the new people in its next `fs.session` call, which finds the same sessions. A call that goes on through the old handle is judged for the people it was made for.
- **What a member added can read.** Every session of that audience: its folder (part 3), what it was shown (part 5) and its turns (part 6). A member removed reaches nothing of it through a handle made after the removal. A handle made before it goes on as the people it was made for until it is dropped, so a host that removes a member drops its handles of that audience. To share nothing, the application names the new people without adding anyone, and decision 5 gives them an audience of their own (ruling 20).

Reason: the rulings. Both points are taken because the change leaves one set and enters another, and a first call of either set at the same moment must read the audience before or after the change and never between.

### 8. A handle holds a `SessionRef`, and a later part reads the session's key with `resolve`

```python
SessionScope: TypeAlias = tuple[str, str]   # (owner_id, id)

class SessionRef(NamedTuple):
    owner_id: str
    id: str
    audience_key: int | None
    members: tuple[str, ...]   # sorted; empty for the system authority
    actor: str

    @property
    def scope(self) -> SessionScope: ...

async def resolve(store: KernelStore, transaction: Transaction, refs: Sequence[SessionRef]) -> dict[SessionScope, int]: ...
async def find(store: KernelStore, transaction: Transaction, ref: SessionRef) -> int | None: ...
async def life_of(store: KernelStore, transaction: Transaction, scope: SessionScope) -> str | None: ...
```

- **The handle gains a fourth slot, `_ref`,** and the properties `audience` and `owner_id`. It still stores no right, and nothing on it changes after it is made.
- **A handle never holds a session's key.** `resolve` reads `SELECT session_key, owner_id, id FROM vfs_sessions WHERE (owner_id, id) IN (...) AND removed_at IS NULL`, the pairs cut by `store.key_chunks(scopes, width=2)`, in a writer transaction; on Postgres the read ends `FOR KEY SHARE`. It returns the key of each live row and leaves out a ref that has none. `find` is the same read for one ref with no lock, safe inside a `query`. What was found is kept in `transaction.info` under `"vfs.sessions"` for the rest of the try.
- **No row is ever written under a dead key.** A later part writes a row under a session's key only in a transaction that took the key from `resolve` in that same transaction. On Postgres the free of decision 12 sets `id`, a column of a unique index, so it waits for every transaction that holds the row `FOR KEY SHARE`; the close sets `removed_at` alone and does not wait. A transaction that resolved a key before the close therefore commits its rows before the free, and the reclaim, which runs after the free, removes them. Run in the earlier probe: while a transaction held a row `FOR KEY SHARE`, the update that set `id` to null waited and a touch did not, and a `FOR KEY SHARE` read of a row whose update was not committed waited, then returned no row. On SQLite the close, the free and the record are all writers and never overlap. A `resolve` sent while a close is not committed is given the key with no wait, and the free waits for it (run by the review).
- **A session that is not stored is never made by a record.** Only `fs.session` makes a row. A later part whose ref has no key drops a record that was written behind, and refuses a call that must store something with `vfs.not_found`, "the session is not stored: it was removed or it expired; make it again with fs.session". Each part says which of its calls is which.
- **`life_of` is `find` for a row's `life`.** It is the same read with no lock, `SELECT life FROM vfs_sessions WHERE owner_id = :o AND id = :id AND removed_at IS NULL`, safe inside a `query`, and returns `None` for a session that is not stored. It takes a `SessionScope` and not a `SessionRef`, because where it is called the kernel holds a call's label and not a handle. A handle holds no life: part 9 files a change under what this read returns, so a handle made before its name was removed and made again files under the session that stands.
- **A name removed and made again is a new session** with a higher key and another life, and holds nothing of the old, with one departure, named here and in [part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md)'s decision 16. A row a later part writes behind is put under the handle's `SessionRef`, and its flush takes the key from `resolve` by the name; a row put behind in another process, and flushed there after the name was freed and made again, is resolved to the new session's key and stored under it, and so is a row of this process in a flush already in flight at the discard. The discard of decision 12's step 2 reaches this process's buffer alone and withdraws no flush already sent, and no statement of one process reaches another's buffer. It holds for every other record: a row written in a `commit` or a `record_after` resolves its key in its own transaction, and a row on a mount is filed under a life, which is never given twice. What the departure costs is the later part's to say; for a stamp it is at most one refusal that a read clears, or the guard on one path.

`SessionRef`, `SessionScope`, `SessionAudience`, `AudienceChange`, `audience_digest`, `SessionInfo`, `SessionPage` (decision 11), `SESSION_LIFETIME` (decision 10), `SESSION_USE_WINDOW` and `use_window` (decision 9) live in a new module, `src/vfs/session_records.py`. It imports `vfs.authority`, `vfs.session_ids` and `vfs.results` alone and sits on a rung of its own between `vfs.session_ids` and `vfs.kernel_store` (`tests/lint/test_code_shape.py:86-87`): two units of one rung may not import each other (`:239-240`). `SessionAudience` names the kernel by a `Protocol` declared in the same module, `AudienceChanger`, of the one coroutine `_change_audience(ref, add, remove, whole) -> AudienceChange`, so the module imports nothing above it; the kernel is the one implementation.

Reason: the source's decisions 3 and 9. The dead-key rule is what lets a reclaim delete by key and leave nothing behind.

### 9. `last_used_at` is moved by `fs.session`, at most once a window of one hour

```python
SESSION_USE_WINDOW: Final = timedelta(hours=1)

def use_window(lifetime: timedelta | None) -> timedelta: ...   # SESSION_USE_WINDOW, or lifetime / 2 when that is less
```

- **The use of a session is the call that makes its handle.** A verb through a handle marks nothing and sends no statement for this part. A host makes a handle for each request, so a session in use is read once a request and written at most once an hour.
- **A handle kept for longer than the lifetime** does not keep its session from expiring. A process that holds one handle for months calls `fs.session` again at least once a lifetime; the docstring says so.

Reason: the time serves two readers, the expiry, which counts in days, and an operator's listing. The draft of 2026-12-12 marked on every verb call through a buffer; with the row made by an awaited call, the same call is the mark and no verb pays for it.

### 10. A session lives one year after its last use, the lifetime is a floor, and `session_lifetime` sets another period or none

**Decided 2026-12-12** (the plan's ruling 5). Both constructors gain `session_lifetime: timedelta | None = SESSION_LIFETIME`, with `SESSION_LIFETIME: Final = timedelta(days=365)`.

- `None` means a session never expires for its age, and the pass of decision 13 closes nothing for age. A `timedelta` greater than zero sets the period. Anything else raises `ValueError`, "session_lifetime must be None or a timedelta greater than zero", when the file system is made.
- It is the process's value and is stored nowhere. Two processes on one database with different lifetimes each expire by their own, so the shorter wins. This is the rule spec 2's part 8 gives `log_lifetime`.
- **The lifetime is a floor.** A session is ended for its age by the destroy pass and by nothing else. Until a pass ends it, a session past its lifetime is found, listed and used as any other, and a use renews it when its touch is stored. `fs.destroy` awaits `store.drain()` before the pass, so a use made in the same process before the pass is stored first; a use in another process inside the flush's delay may be lost to the pass, and the next `fs.session` call then makes a new session. The close of an expired row checks `last_used_at` again in its own statement.
- This departs from rule 4 of the kernel store's rules, "every read of a table that expires filters on the expiry" (`kernel-store.md:163`), and the landing adds the exception to that page.

Reason: the ruling, and a session that is whole or gone. A session filtered on its age would be absent to its owner while its turns, its stamps and its folder stood, and the next call would make a new session beside them.

### 11. Only the system authority lists sessions: `fs.sessions(...)` returns one bounded page

**Decided 2026-12-12** (the plan's ruling 11).

```python
async def sessions(
    self, *, owner: str | None = None, subject: str | None = None,
    after: str | None = None, limit: int | None = None, authority: Authority | None = None,
) -> SessionPage: ...

@dataclass(frozen=True, slots=True)
class SessionInfo:
    owner_id: str
    id: str
    actor: str
    members: tuple[str, ...]       # sorted; the one principal, the audience's members now, or empty for system
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime | None    # last_used_at + session_lifetime, or None

@dataclass(frozen=True, slots=True)
class SessionPage:
    rows: tuple[SessionInfo, ...]
    next_after: str | None
```

| Asked | Statements | Index |
|---|---|---|
| every session | `WHERE removed_at IS NULL AND session_key > :after ORDER BY session_key LIMIT :limit + 1` | the primary key |
| `owner=o` | the same, with `owner_id = :o` | `ix_vfs_sessions_owner` |
| `subject=p` | two reads merged by key: the principal's own, `owner_id = :p`; and its audiences', `FROM vfs_audience_members m JOIN vfs_sessions s ON s.audience_key = m.audience_key WHERE m.principal_id = :p AND s.session_key > :after AND s.removed_at IS NULL ORDER BY s.session_key LIMIT :limit + 1` | `ix_vfs_sessions_owner`; `ix_vfs_audience_members_principal`, then `ix_vfs_sessions_audience` |

- **The caller.** `authority=None` is the `default_authority`, or else anonymous. A caller that is not the system authority is refused before any statement: the call raises the class `exception_for_kind` maps `vfs.permission_denied` to (`src/vfs/exceptions.py:90`), with the detail "only the system authority lists sessions".
- **A page is the rows and one statement more:** `SELECT audience_key, principal_id FROM vfs_audience_members WHERE audience_key IN (...)` for the page's audiences, cut by `store.key_chunks`. The extra row says whether there is more and is not returned.
- **The order is the key's.** `next_after` is the last key of the page in decimal, or `None` on the last page. `after` is a value a page returned, or the call raises `vfs.invalid`, "after is a value a page returned". `limit=None` is `SESSIONS_PAGE_DEFAULT: Final = 100`; a `limit` is an `int` from 1 to `INT_CEILING` (`src/vfs/steps.py:83`), or the call raises `vfs.invalid`, "limit is an int from 1 to 2147483647".
- **The filters.** A lawful `owner` is `system`, a lawful principal id, or `audience:` and a decimal number of 1 to 19 digits with no sign and no leading zero; anything else raises `vfs.invalid`, "owner is an owner id as a listing shows it". `subject` is a principal's id, lawful by the rule of decision 2; it finds the sessions of that person alone and the sessions of the audiences the person is a member of now. A person removed from an audience is no longer listed for its sessions, and the call log names the calls made for them. The two are not given together, or the call raises `vfs.invalid`, "give owner or subject, not both".
- **What the second read of `subject` costs.** It reads the sessions of every audience the person is in that are past `after`, and sorts them, before it keeps a page. Read on Postgres: 200 sessions for a person in 200 audiences. Its cost is the person's own sessions, never the table's. An operator makes this call; no verb does.
- It joins `MANAGEMENT_METHODS` (`src/vfs/ops.py:300`), and the synchronous facade's twin goes through `_await`. It is not an op: no shell command, no MCP tool and no policy sees it.

Reason: the ruling. A listing is an operator's view of a deployment, and a host that shows a person their conversations already runs code as the system.

### 12. Only the system authority removes a session, and `fs.remove_session` leaves nothing of it when it returns

**Decided 2026-12-12** (the plan's ruling 12).

```python
async def remove_session(self, owner: str, id: str, *, authority: Authority | None = None) -> bool: ...
```

- **The caller** is judged as in decision 11, with the detail "only the system authority removes a session". `owner` is an owner id as a listing shows it, and `id` passes `check_session_id`.
- **Step 0, one `query`: the read.** `SELECT session_key, life, audience_key, removed_at FROM vfs_sessions WHERE owner_id = :o AND id = :id`. No row answers `False`, and nothing else is sent.
- **Step 1, one `commit`: the close, by the key read.** `UPDATE vfs_sessions SET removed_at = :now WHERE session_key = :k AND removed_at IS NULL`. From its commit the session does not exist: `fs.session` refuses its name as decision 5 says, and `resolve`, `find`, `life_of` and a listing pass it by. Its name is still held by `uq_vfs_sessions_owner_id`, so no session can be made under it.
- **When the close changes no row,** the call reads the row once more by its key. No row answers `False`. A row closing since more than `SESSION_CLOSE_GRACE` before `store.now()` was left by a call that stopped, or is a fork's forming row whose call stopped (part 8), and this call takes it on from step 2. Any other row, closing for less than the grace or a marker, is another call's or the pass's: the call raises `VFSError` with one `vfs.unavailable` error, retryable, "the session is being made or removed by another call or by fs.destroy(); call again". A call made again reads the name afresh: it answers `False` when no session holds the name, and removes the session that holds it now, which may be one made again after the first removal.
- **Step 2, the endings by name.** `store.discard_behind(SESSION_TOUCH, scope=(owner, id))`, then each function of the kernel's `_endings_by_name` (decision 14) with the one name. The list is empty in this part. When an ending answers the name as not ended, or raises `VFSError`, the row stays closing and the call raises `VFSError` with the ending's fact and the detail "the session is removed and what its name holds is not yet ended; fs.destroy() ends it". The pass takes the row on once the grace has passed.
- **Step 3, one `commit`: the free.** `UPDATE vfs_sessions SET id = NULL WHERE session_key = :k AND id IS NOT NULL AND removed_at <= :closed_by`, where `closed_by` is the `:now` of this call's own close at step 1, or, when the call took the row on, the bound `store.now() - SESSION_CLOSE_GRACE` it took the row on under. From its commit the name is free and the row is a marker. A free that changes no row reads the row by its key once more. No row, or a marker, was freed by the pass or a later removal that took the row on: the call goes on to step 4, and its answer is still `True`. A row whose `id` is kept is live or closed again since: a fork's forming row that this call took on and that opened before the free, or that row opened and then closed by a later removal. The call raises `VFSError` with one `vfs.unavailable` error, retryable, "the session is being made or removed by another call or by fs.destroy(); call again", and runs no step 4. A call made again reads the name afresh and removes the session that holds it.
- **Why the free names the close it follows.** The row this call took on may be a forming row, which a fork opens by setting `removed_at` to null (part 8). Run on both engines ([the probe](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md), line 4): a removal that took a forming row on, with the fork opened before its free, freed nothing, read the row live, was told to call again, and the fork stood with its 4 turns; called again, it closed the fork, freed it and reclaimed it. The bound and not `removed_at IS NOT NULL` alone, because a row opened may be closed again by another removal before this free: run on both engines (line 5), with `removed_at IS NOT NULL` alone the first removal freed the row the second was closing, while the second's endings by name could still be running, and reclaimed it; with the bound it freed nothing and was told to call again. A later close is stamped after the bound, since it reads `store.now()` after the take-on read it.
- **Step 4, the reclaim.** `reclaim_markers` (decision 13) is called with the marker's one key, a `commit` at a time, until it answers the key; so it takes the marker `FOR UPDATE` on Postgres as the pass does, and a removal and a pass that reclaim one marker take turns. Each call locks only the markers it has not yet answered. When it answers the key as not a marker, the call raises the retryable `vfs.unavailable` of step 3 and runs nothing more; no order of this part reaches that answer, since a marker is never opened. Then each function of the kernel's `_endings_by_life` with the marker's life, outside any transaction of the store; the list is empty in this part. When an ending answers the life as not ended, the marker is kept for the pass, and the call raises `VFSError` with the ending's fact and the detail "the session is removed and its rows are not yet reclaimed; fs.destroy() reclaims them". Then one `commit` deletes the marker, `DELETE FROM vfs_sessions WHERE session_key = :k AND id IS NULL AND removed_at IS NOT NULL`, and sets `check_at` on its audience, and one more ends that audience when it has no session left (decision 13).
- **The answer** is `True` when step 0 read a row and step 4 ended, and `False` when there was no row.
- **Why a row is closed before anything is ended.** Run by the review on Postgres 16: with a mark that freed the name in one step, a second removal that had read the name before the first marked it ended the folder of a session made again under the name in between, and answered `False`. A closed row holds its name, so nothing can be made under it while its endings run, and the free comes only after them. The close and the free each name the key read and never the name.
- **`SESSION_CLOSE_GRACE: Final = timedelta(hours=1)`,** in `src/vfs/session_records.py`, is how long a closing row is left to the call that closed it. Reason: a removal is one call that ends one folder; a row closing for an hour belongs to a call that stopped, and the pass and a later removal finish it. A call still running its endings an hour after its close is raced by whichever takes the row on; decision 14 names that case.
- **One departure from ruling 12, named in the plan.** When step 2 or step 4 fails after the close, the session is gone and can be neither found nor made, what it kept stands until the next destroy pass, and the call raises `VFSError` with the store's fact or the ending's, and with the detail of step 2 or "the session is removed and its rows are not yet reclaimed; fs.destroy() reclaims them". A call cancelled after step 1 is raised its cancellation at once, and what an ending had done stands; a call cancelled inside a chunk of step 4 waits for that chunk, starts no other, and is raised its cancellation, as `record_after` does (`store.py:253-268`). The pass finishes either. Reason: a removal cannot be undone once the session is closed, and an operator must be told when anything still stands.
- **What a session keeps outside the store is ended by steps 2 and 4,** in the order decision 14 gives, and each later part adds the discard of the rows it writes behind beside the discard of step 2.
- A handle has no way to remove its session. It joins `MANAGEMENT_METHODS`, with a synchronous twin through `_await`.

Reason: the two rulings. The marker is kept because a session's dependent rows are reclaimed in chunks, and the close is the one instant at which the session is gone.

### 13. A pass of the kernel ends what expired and reclaims every marker, and one destroyer ends an audience with its last session

`fs.destroy` awaits `store.drain()`, then the kernel's `_end_sessions()`, then `store.destroy_expired()` (`src/vfs/base.py:1652`). The expiry and the reclaim are a routine of the kernel and not destroyers of the store, because each runs endings that reach a mount, and a `Destroyer` is handed one transaction of the store (`src/vfs/kernel_store/destroy.py:34`). `_end_sessions` reads `store.now()` once for the expiry's cutoff, once for each round's close, and once when the reclaim begins. An ending that raises `VFSError` is counted as answering every name or life it was handed, and the routine goes on past them. `KernelStoreUnavailable` stops the routine. Any other exception is a defect and is raised from `destroy`, and a cancellation passes through. When anything was left, the destroy's result gains one warning as the store's pass adds one today (`base.py:1653-1657`), with the detail "the retention pass ran, and <n> sessions past their lifetime or removed are not yet ended: " and the first failure's words; it names no session. When `store.drain()` raises, the expiry is not run, because a use may be waiting unstored; the reclaim and the store's pass run, and the warning carries the drain's failure. The store's pass runs after `_end_sessions` in every case but a defect.

- **The expiry,** only when `session_lifetime` is not `None`, with `cutoff = now - lifetime`. (1) A `query`: `SELECT session_key, last_used_at FROM vfs_sessions WHERE removed_at IS NULL AND last_used_at <= :cutoff AND (last_used_at, session_key) > (:t, :k) ORDER BY last_used_at, session_key LIMIT :SESSION_EXPIRY_CHUNK`, through `ix_vfs_sessions_last_used_at`, with `SESSION_EXPIRY_CHUNK: Final = 256` in `src/vfs/session_records.py`; the first round leaves out the keyset term. (2) One `commit`, the close, with `:now` from `store.now()` read for this round while the cutoff stays the pass's: `UPDATE vfs_sessions SET removed_at = :now WHERE removed_at IS NULL AND last_used_at <= :cutoff AND session_key IN (...) RETURNING session_key, owner_id, id`, the keys cut by `store.key_chunks`. The statement checks both conditions again, so a row a use touched since the read is not closed and nothing of it is ended. (3) Each function of `_endings_by_name` with the names closed. A name any ending answers as not ended stays closing, and the reclaim of a later pass takes it on. (4) One `commit`, the free, for the rest: `UPDATE vfs_sessions SET id = NULL WHERE session_key IN (...) AND id IS NOT NULL AND removed_at <= :now`, with the round's `:now` of its close. The rows it frees are live rows its own close closed, which are never forming, so the bound changes no row; it is there so that every free of this part has one shape. (5) The next round reads past the last row this round read, until a read returns fewer than `SESSION_EXPIRY_CHUNK` rows. The keyset moves forward each round and the cutoff is read once, so the routine ends, and a name whose ending always fails holds no later session back. The round is 256 sessions and not `DESTROY_CHUNK`, because an ending by name does work on a mount for each session and the round is the longest a closed session waits for its free; about 3,500 sessions a day pass their lifetime, which is 14 rounds.
- **The reclaim,** always. It reads `store.now()` when it begins, and its bound `:now` and its `grace = now - SESSION_CLOSE_GRACE` are of that reading, so a row closed by this pass's expiry is reclaimed in the same pass. (1) A `query`: `SELECT session_key, owner_id, id, life FROM vfs_sessions WHERE removed_at IS NOT NULL AND removed_at <= :now AND (id IS NULL OR removed_at <= :grace) AND (removed_at, session_key) > (:r, :k) ORDER BY removed_at, session_key LIMIT :DESTROY_CHUNK`, through `ix_vfs_sessions_removed_at`; the first round leaves out the keyset term. It reads markers, and closing rows left past the grace. (2) For the closing rows read: each function of `_endings_by_name` with their names, then one `commit` frees the names no ending answered as not ended: `UPDATE vfs_sessions SET id = NULL WHERE session_key IN (...) AND id IS NOT NULL AND removed_at <= :grace RETURNING session_key`, the keys cut by `store.key_chunks`, with the `grace` step (1) read by. Only the keys it returns are markers of the round from step (3) on, with the markers step (1) read, and are reclaimed in the same round; a key it does not return is left as it stands, and its life is handed to no ending by life. Reason: a closing row read here may be a fork's forming row, which its fork opens between this read and this free, and may be closed again since by a removal; neither is this round's. Run on both engines ([the probe](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md), lines 1 to 3): a round that read a forming row and a closing row, with the fork opened after the read, freed the closing row alone and reclaimed it with the round's marker, and the fork stood with its id and its 4 turns; on Postgres the free sent while the opening was open waited for it and then freed nothing, and the opening sent while the free was open waited for it and then opened nothing, so its fork is told it was ended before it was made and the round reclaims the marker. (3) One `commit` calls `reclaim_markers(store, transaction, keys, DESTROY_CHUNK) -> MarkersAnswered` for the markers of the round. Each call first reads `SELECT session_key FROM vfs_sessions WHERE session_key IN (...) AND id IS NULL AND removed_at IS NOT NULL ORDER BY session_key`, ending `FOR UPDATE` on Postgres, for the keys of the round it has not yet answered, cut by `store.key_chunks`, so two reclaimers of one marker take turns and the second's deletes see what the first left. Keys the read does not return are read again, with no lock, by `SELECT session_key FROM vfs_sessions WHERE session_key IN (...)`, cut the same way: a key with no row is a marker that is gone, and goes in `reclaimed`; a key whose row stands and is not a marker goes in `not_markers`: no child of it is deleted, no ending by life is run with its life, and the delete of step (5) leaves it. `MarkersAnswered` is a `NamedTuple` of `reclaimed: frozenset[int]` and `not_markers: frozenset[int]`. Reason: a delete by key must delete only a marker's rows whatever the caller was handed; no order of this part hands it another row, since a marker is never opened, and the probe's line 6 shows a live row's key answered so with nothing deleted. No reader waits for that lock: `resolve` never matches a marker. Then for each key, in order, it calls each function of `SESSION_CHILDREN` with the limit left, and answers the keys whose every function returned fewer rows than it was asked for. It is called again, a `commit` at a time, until every marker of the round is answered; each call deletes at least one row or answers one key, so it ends. (4) Each function of `_endings_by_life` with the lives of those markers. A life any ending answers as not ended keeps its marker for a later pass. (5) One `commit` deletes the other markers by key, `DELETE FROM vfs_sessions WHERE session_key IN (...) AND id IS NULL AND removed_at IS NOT NULL`, the keys cut by `store.key_chunks`, and in the same transaction `UPDATE vfs_audiences SET check_at = :now WHERE audience_key IN (...)`, cut the same way, marks the audiences those markers named. It takes no point. (6) The next round reads past the last row this round read, until a read returns fewer than `DESTROY_CHUNK` rows. Each life is ended once a pass, and always before its marker is deleted. The read stops at the reclaim's own `now`, so the routine ends however many rows are closed meanwhile.
- **This departs from rule 8 of the kernel store's rules in its letter,** "a table that expires has a destroyer" (`documentation/maintainers/kernel-store.md:167`). `vfs_sessions` is ended by a routine that the same `fs.destroy` runs before the store's pass, in the same chunks, and the landing adds the exception to that page, as "What the docs must say" lists.
- **`"audiences_ended"`,** the one destroyer this part registers, in the kernel's constructor with `register_destroyer`. A pass calls it in a `commit` of its own until a call settles nothing (`destroy.py:7-11`). A call ends at most `AUDIENCE_END_CHUNK: Final = 64` audiences. (1) It reads at most 64 audiences whose `check_at` is not null, oldest first, with their digests, through `ix_vfs_audiences_check_at`. (2) `serialize_on` takes the points of those digests, in the order of their names, before any write. (3) It reads the digests again in the order of the audiences' keys, `FOR UPDATE` on Postgres, so a `check_at` set meanwhile waits for this commit and is kept. An audience whose row is gone is left out, and is no reason to run the chunk again; when a digest differs the try raises `StaleSnapshot` and the chunk is run again. (4) For each audience, `SELECT 1 FROM vfs_sessions WHERE audience_key = :k LIMIT 1`. An audience with no row, live or marker, loses its member rows and its row; an audience with one has its `check_at` set to null. It answers the audiences it settled, ended or kept, so a pass calls it until none is flagged; the count a pass returns therefore includes the audiences it kept. `remove_session` runs the same steps for the one audience of its marker.
- **An audience ends with its last session.** Reason: an audience with no session holds nothing a member could read, the next call of its people makes another, and a table of audiences that only grows is rows nothing removes. The point keeps a first call of that set from being given the key of an audience that is being deleted. The ending is a transaction of its own because a point is held to the commit: run by the review, a chunk that took a point for each of its markers' audiences, in the markers' order and after its deletes, met a change of members in a ring that Postgres ended with `40P01`, and 20,000 points in one transaction ran the server out of shared memory.

| Row | Kept until | Removed by |
|---|---|---|
| a session, lifetime set | a destroy pass after `last_used_at + session_lifetime`, or its removal | the expiry of `_end_sessions`, or `fs.remove_session`, which close it |
| a session, no lifetime | its removal | `fs.remove_session` |
| a closing row | what its name finds is ended | the free of `fs.remove_session` or of the expiry, or the reclaim of a later pass once the grace has passed |
| a marker | its dependent rows are reclaimed | `remove_session`'s step 3, or the reclaim of `_end_sessions` |
| an audience and its members | its last session's marker is deleted | `audiences_ended`, or `remove_session`'s last step |

Nothing scans a table: every removal reads by an index, a chunk to a `commit`. No count of sessions or of audiences is capped.

Reason: a session's expiry must reach a mount, which a destroyer cannot, and the source's decisions 15 and 16.

### 14. `SESSION_CHILDREN` orders the reclaim, and each later part adds to it

```python
SessionChild: TypeAlias = Callable[[KernelStore, Transaction, int, int], Awaitable[int]]   # (store, transaction, session_key, limit) -> rows deleted
SESSION_CHILDREN: tuple[SessionChild, ...] = ()
```

It is empty in this part. Parts 5 and 6 add `remove_stamps` and `remove_turns`, each in its own landing, so the order is always: the rows that name other rows of the session, then the marker. The two functions are defined in `src/vfs/kernel_store/session_children.py`, which part 5's landing makes (part 5, decision 16; part 6), and which imports the store and the kernel's tables and nothing of `vfs.kernel_store.sessions`; `sessions.py` imports it to build the tuple. Reason: `stamps.py` and `turns.py` import `sessions.py` for `resolve`, so a function of `SESSION_CHILDREN` defined in either would make the two modules import each other.

Two lists of the kernel order the ending of what a session keeps outside the kernel store, which is its folder in part 3 and its record of changes in part 9.

```python
EndingByName: TypeAlias = Callable[[Sequence[SessionScope]], Awaitable[frozenset[SessionScope]]]   # run while the row is closing; answers the names not ended
EndingByLife: TypeAlias = Callable[[Sequence[str]], Awaitable[frozenset[str]]]                     # run after the free, from the marker; answers the lives not ended
```

The two aliases live in `src/vfs/session_records.py`. The kernel holds `_endings_by_name: list[EndingByName]` and `_endings_by_life: list[EndingByLife]`, both empty in this part, and a later part appends a method of the kernel in its own landing.

- **What is found by a name is ended while the row is closing,** and the name is freed after. A folder is found by its name and carries the session's life only to tell two lives of one name apart (part 3's decision 12). A folder is a path made of the name; the closed row holds the name, so nothing is made under it while the folder is ended, and a session made after the free finds nothing of the old. Part 3 appends the ending of folders.
- **What is a row on a mount is written under the session's life, and is ended after the free, from the marker.** It is never written under the session's name or its key. Reason: a key is unique in one kernel store, and one database may be mounted by two file systems; a name passes to the next session made under it; a life does neither. A row that outlives its session is therefore read by nothing and passes to no later session, and the marker, which keeps `life`, is what finds it. Part 9 appends the ending of its rows.
- **An ending answers what it could not end.** It raises `VFSError` only when it could end none of what it was handed, and that counts as answering all of it. It raises nothing else, and a cancellation passes through it.
- **Each ending may be run again.** An ending that failed in part is run again by the next call or the next pass and ends what is left.
- **A row left closing is named to an operator, and a marker kept is counted.** `_end_sessions` logs one `WARNING` a pass on the logger of `vfs.kernel_store.sessions`, with the owner id and the id of each row it leaves closing, up to `SESSION_EXPIRY_CHUNK` of them, and the count of the rest. Its words are "sessions left closing because an ending could not finish: ", the names, each written as `repr((owner_id, id))` and joined by ", ", then "; and <n> more" when there are more. A name is written by `repr` because a principal's id may hold a line break (`src/vfs/authority.py:103`), and a name written as it is could forge a line of the log. The destroy's result names none, because `fs.destroy` may be called by a caller that is not the system authority (`src/vfs/base.py:1633-1640`). The system's `fs.remove_session(owner, id)` of such a name raises the ending's failure. When a pass keeps markers because an ending by life answered their lives as not ended, the line gains, after the names, "; <m> markers kept because an ending by life could not finish", a count and nothing else, and a pass that left no row closing logs that count alone, "<m> markers kept because an ending by life could not finish". It names no life: a life names a session's record on a mount, the log is read by more people than the store, and an ending by life names its own failure where it can be acted on, as part 9's ending names the mount that refused it. It names no name either, since a marker has none. The line is logged when either count is above zero.
- **Two cases are left, and each is named.** A change that read its life before the close and commits on a mount after the endings by life ran leaves its rows under a life no marker keeps, unless the mount closes that case; part 9's decision 8 closes it on SQLite and on Postgres, and states what is left on the generic floor. A database that is not mounted when a life is ended keeps that life's rows on every engine, since an ending reaches only the mounts of the file system's table when it runs; they are read by nothing and pass to no session, and part 9's decision 8 names them. A removal, or a round of the expiry, still running its endings by name more than `SESSION_CLOSE_GRACE` after its close is raced by the pass or a later removal, which may free the name while that ending is in flight; a session made again under the name in that moment can lose its folder to it, unless the ending deletes by a life it reads and spares a life that stands, as part 3's decision 15 does for a folder: it is handed no life, deletes by the life written on the folder, and spares a folder whose life `live_lives` reads in the store.
- **Decided 2026-12-12** (the plan's ruling 11, second half): a call through a session may delete the files and the directories inside its folder. It never removes the folder itself, its owner's directory or `/tmp`. Part 3 owns the rule and its test.

Reason: the plan's ruling 12, the review's run of a removal that ended the folder of a session made again, and one order, written once, for a removal and for the destroy pass.

### 15. `KernelStore.serialize_on` offers the store's writers a point named by a text

```python
async def serialize_on(self, transaction: Transaction, name: str) -> None: ...
AUDIENCE_POINT: Final = "vfs.audience:"
```

It calls the core's `serialization_point(connection, advisory_key(name))` on the transaction's connection. On Postgres that is `pg_advisory_xact_lock`, released when the transaction ends; on SQLite it sends nothing; on the generic floor it sends nothing and decision 5 says what follows. Outside a `commit` it raises `RuntimeError`, "a point is taken in a commit". A transaction that takes more than one point takes them all before its first write, in the order of their names; the change of decision 7 and the ending of decision 13 both do, so two holders of points never wait on each other in a ring.

Reason: the storage backend already takes its serialization points this way, and a lock named by a digest is held only against writers of the same set.

### 16. What each call returns and raises

| Call | Returns | Raises |
|---|---|---|
| `fs.session(...)` | `AsyncSession` | `TypeError` for an argument of the wrong type; `ValidationError`, `vfs.invalid`, for two of the three, a `str` audience, an unlawful id, several people with no actor, or the anonymous caller; `vfs.unavailable`, retryable, for a name whose row is closing, and the same kind not retryable for one closing longer than `SESSION_CLOSE_GRACE`; `VFSError` with the store's fact |
| `session.audience.add_member(...)` and its two siblings | `AudienceChange` | `vfs.invalid` for a session of one principal, an unlawful member, an empty or an oversize result; `vfs.exists` for ruling 22's refusal; `vfs.not_found` for an audience that is gone; `VFSError` with the store's fact |
| `fs.sessions(...)` | `SessionPage` | the class of `vfs.permission_denied` for a caller that is not the system authority; `vfs.invalid` for a bad `owner`, `after` or `limit`, or both filters; `VFSError` with the store's fact |
| `fs.remove_session(...)` | `bool` | the class of `vfs.permission_denied`, as above; `vfs.invalid` for an unlawful owner or id; `vfs.unavailable`, retryable, when another call or the pass is removing the session, or when a row it took on was opened or closed again by another call; `VFSError` with the store's fact or an ending's, and with a detail of decision 12 when a step fails after the close |

Each kind is raised as the class `exception_for_kind` maps it to. The store's fact is `KernelStoreUnavailable.error`. The refusal of a caller is checked first, so a named caller learns nothing of the store. No error kind is added.

- **A store that cannot be reached refuses `fs.session`.** A session is not made in memory and stored later. Reason: the folder of part 3 is named by the audience's id, which is known only after the read.

### 17. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/models/kernel_rows.py` | the three tables with `check_at`, the three fields of `KernelTables`, the prefix, the format number |
| `src/vfs/authority.py` | `AUDIENCE_NAME_PREFIX` and its two refusals |
| `src/vfs/storage/backends/database/rights.py` | the prefix refused by `_lawful_principal` |
| `src/vfs/session_ids.py` | `new_session_life` |
| `src/vfs/session_records.py`, new | the names of decision 8, the two aliases of decision 14, `SESSION_EXPIRY_CHUNK` and `SESSION_CLOSE_GRACE` |
| `src/vfs/kernel_store/store.py` | `serialize_on` |
| `src/vfs/kernel_store/sessions.py`, new | `open_session`, `SESSION_TOUCH`, `write_touches`, `resolve`, `find`, `life_of`, `change_audience`, `sessions_page`, the read, the close and the free of a removal and of the expiry, the reclaim's read, `SESSION_CHILDREN`, `reclaim_markers` and `MarkersAnswered`, the destroyer `audiences_ended` |
| `src/vfs/kernel_store/session_children.py` | nothing in this part: part 5's landing makes it for `remove_stamps`, and part 6 adds `remove_turns` (decision 14) |
| `src/vfs/base.py` | the awaited `session`, `session_lifetime`, the registration of the kind and the destroyer, `_end_sessions` and its call in `destroy`, the two lists of endings, `_change_audience`, `sessions`, `remove_session` |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | the slot `_ref`, `audience`, `owner_id`; `SyncSessionAudience` |
| `src/vfs/sync.py` | `session`, `session_lifetime`, `sessions`, `remove_session` |
| `src/vfs/ops.py`, `src/vfs/__init__.py` | the two management methods; `SessionInfo`, `SessionPage`, `SessionAudience` and `AudienceChange` exported |

No statement of this part is in `vfs.base` or `vfs.session`, by rule 2 of the kernel store's rules.

## Cost

Sessions are about 3,500 a day, requests about 14,000 a day at 4 prompts a session, and agent verb calls about 150,000 a day (the plan, "Cost").

- **Per verb call: nothing.** A call through a handle sends no statement of this part and reads nothing of the store.
- **Per request, about 14,000 a day:** one or two indexed reads in a `query`, on the caller's path, before the request's first verb. A plain read never waits on a writer on either engine.
- **Per session made, about 3,500 a day:** one transaction of at most seven statements, held under its set's point for the length of that commit.
- **Per touch:** one row put behind, and one `UPDATE` on the store's own task, at most once an hour for each session in use. No caller waits for it.
- **Rows standing at a year:** about 1,280,000 session rows under a primary key, a unique constraint and four indexes. Audiences are at most one for each distinct set of several people that holds a session, with one member row for each person.
- **Per corpus, the destroy pass:** at a steady state about 3,500 sessions pass their lifetime a day, about 14 rounds of the expiry, one of the reclaim and one chunk of `audiences_ended`.
- **Per lock.** The set's point is held for one commit of at most seven statements, against writers of that one set: a second first call of a conversation, a change of members, and the ending of an audience. A call of `audiences_ended` holds at most 64 points for one commit of at most 64 audiences' statements. At 3,500 sessions made a day spread over every set, two writers of one set are a person's two clicks. The read of `resolve` holds its rows `FOR KEY SHARE` until its transaction commits; only the free of one of those sessions waits for it; the close does not. The expiry's close locks the rows of one round, at most 256, in the order the statement finds them. The free of a round locks its rows, at most 256, and waits for every transaction that resolved one of them; a `resolve` of two of those rows in the other order can meet it in a ring that Postgres ends with `40P01`, and the store's retry runs the loser again. On SQLite a session made, a flush of touches, a close and a free are writers of the root's file and take their turn with the mount's own writes, each for one commit. No table lock is taken, and no read verb issues a statement.
- **What the tests of a row's state cost.** Each free binds one value more and each delete of a marker tests two columns of the row it already reaches by its key; the reclaim's free returns its keys in the statement it already sends; `reclaim_markers`' read is the read it already sends, with two more terms. A removal whose free changes no row sends one read more, which a removal raced by the pass or by a fork's opening alone reaches. On Postgres a free sent while a fork's opening is open waits for that one commit of at most four statements, and an opening sent while a free is open waits for the free's commit (run, the probe's lines 2 and 3); both are writers of one session, and no read waits for either.
- **A change of members** reads the sessions of the one audience it changes, to check ruling 22's refusal: one index probe for each session of that audience. It is a person's act, a few times a day.

## Left as it is

- **The handle's verbs.** Their arguments and answers do not change. A handle still stores no right.
- **`owner_key`.** It is not exported, not used by a session, and not removed.
- **`upsert_rows`.** It gains no predicate.
- **One constant for the year.** `SESSION_LIFETIME`, spec 2's `LOG_LIFETIME` and the trash's days are three constants in three layers.
- **A count of sessions for each owner.** None is kept, and none is capped.
- **The list of principals.** A member's row is its id as given. A display name is [a spec of its own](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md), and the list of the plan's rulings 23 to 25 and 28 is not written.

## Tests

Each is written before the code and seen failing. `tests/kernel_store/` runs on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; the nodes named "Postgres leg" run there alone.

- `tests/models/test_kernel_rows.py::test_the_family_holds_the_audience_and_session_tables_and_their_indexes`: the columns, the three primary keys, the unique constraint and the seven indexes, by name. `life` is among them, not null and in no index. The pinned format number moves by one. `tests/test_session_ids.py::test_a_life_is_twenty_six_lower_case_characters_and_a_thousand_made_are_a_thousand_different`.
- `tests/test_authority.py::test_a_name_that_begins_audience_is_no_principal`, and `tests/storage/test_rights.py::test_no_grant_and_no_group_names_an_audience`: `fs.grant` and `fs.add_member`, as group and as member, each answer `vfs.invalid` for `audience:1`, with no row written.
- `tests/test_session_records.py::test_a_digest_is_the_same_for_one_set_in_any_order_and_differs_for_another`, `::test_the_window_is_an_hour_or_half_a_shorter_lifetime`.
- `tests/base/test_session_make.py::test_a_principal_and_an_audience_of_that_one_principal_are_one_session`, `::test_an_audience_given_as_a_string_is_refused`, `::test_two_of_principal_audience_and_authority_are_refused`, `::test_several_people_with_no_actor_are_refused`, `::test_the_anonymous_caller_is_refused_a_session`, `::test_the_actor_is_no_part_of_the_owner`, `::test_an_actor_beside_an_authority_or_beside_none_of_the_three_is_refused`, `::test_an_unlawful_id_is_refused_by_its_arguments_name_and_never_its_value`, `::test_the_system_authoritys_first_call_takes_no_point_and_writes_no_audience`.
- `tests/kernel_store/test_sessions.py::test_a_session_that_is_there_and_fresh_is_one_read_and_no_write`, `::test_the_first_call_of_several_people_writes_one_audience_its_members_and_one_session`, `::test_a_second_session_of_the_same_people_joins_their_audience`, `::test_a_touch_is_put_behind_once_a_window_and_the_call_sends_one_read`, `::test_a_handle_is_returned_while_the_store_refuses_the_touch`: statements and rows counted.
- `::test_two_owners_that_say_one_id_have_two_rows`, `::test_a_call_for_other_people_reaches_no_session_of_the_first` (the leak test: after `ann` and `bob` write, a call for `ann`, `bob` and `cy` with the same id holds another owner id and an empty session).
- `::test_eight_first_calls_of_one_set_at_once_leave_one_audience_and_one_session`, on both engines.
- `::test_a_member_added_is_found_by_the_new_people_and_not_by_the_old`, `::test_a_member_removed_leaves_two_audiences_of_one_set_and_each_session_is_found_by_its_id`, `::test_a_new_session_goes_to_the_oldest_audience_of_its_set`.
- `::test_a_change_that_would_leave_one_id_in_two_audiences_of_one_set_is_refused_and_writes_nothing`, `::test_a_shrink_to_one_member_is_refused_when_that_principal_holds_the_id`, `::test_an_audience_shrunk_to_one_is_found_by_that_principal`.
- `::test_set_members_writes_only_the_difference`, statements counted; `::test_a_handles_audience_members_do_not_change_after_a_change_through_it`; `::test_a_change_through_a_handle_whose_audience_is_gone_is_not_found`; `::test_a_session_of_one_principal_takes_no_member`; `::test_an_audience_is_never_left_empty_or_past_the_bound`.
- `::test_resolve_find_and_life_of_return_nothing_for_a_closing_row_or_a_marker`, `::test_a_name_removed_and_made_again_is_a_new_key_and_another_life`, `::test_life_of_reads_the_row_that_stands_and_none_for_a_marker`, and `::test_ten_thousand_refs_resolve_in_the_statements_the_budget_cuts`, marked `slow`: statements counted against `key_chunks`.
- `::test_the_expiry_closes_only_rows_past_the_lifetime_oldest_first_a_round_at_a_time`, `::test_a_row_touched_before_the_expiry_closes_it_is_not_closed_and_nothing_of_it_is_ended`, `::test_no_lifetime_closes_nothing_for_age`, `::test_the_expiry_hands_each_ending_by_name_the_names_it_closed_and_frees_them_after`, `::test_a_pass_goes_on_past_a_name_whose_ending_always_raises`, which leaves that row closing and ends every other, `::test_a_row_closed_late_in_a_long_pass_is_not_taken_on_by_another_pass_inside_the_grace`, the store's clock set and moved between rounds, `::test_a_name_whose_ending_always_fails_is_refused_not_retryable_past_the_grace_and_logged_by_name`, `::test_a_drain_that_raises_skips_the_expiry_and_runs_the_reclaim_and_the_stores_pass`, `::test_an_exception_that_is_not_a_vfs_error_is_raised_from_destroy`: two endings registered by the test, calls counted in order.
- `::test_the_reclaim_deletes_a_markers_children_before_the_marker`, `::test_each_life_is_ended_once_a_pass_and_before_its_marker_is_deleted`, `::test_the_reclaim_takes_on_a_closing_row_only_after_the_grace`, `::test_an_audience_ends_with_its_last_session_and_not_before`, `::test_a_call_of_audiences_ended_ends_at_most_sixty_four`, `::test_a_pass_goes_on_past_a_call_of_audiences_ended_that_only_keeps`: 200 audiences flagged, each with a session, and one pass leaves none flagged, calls counted.
- `::test_a_reclaim_that_read_a_forming_row_before_its_opening_frees_and_deletes_nothing_of_it`, `::test_a_removal_that_took_on_a_forming_row_before_its_opening_is_busy_and_deletes_nothing`, `::test_a_removal_that_took_on_a_row_opened_and_closed_again_since_frees_nothing_and_is_busy`, `::test_reclaim_markers_answers_a_key_whose_row_is_not_a_marker_and_deletes_nothing_of_it`, `::test_a_round_reclaims_only_the_keys_its_free_returned_and_the_markers_it_read`: the test writes the forming row and its opening itself, as part 8's step 2 and step 4.3 give them, since part 8 is built after this part; the opening is committed between the read and the free, through the store's seams, on both engines; rows and statements counted. `::test_the_pass_warning_counts_markers_kept_by_an_ending_by_life_and_writes_no_life`: an ending by life registered by the test answers one life as not ended, and the line read from the log holds the count and not the life.
- Postgres leg: `::test_a_free_sent_while_an_opening_is_open_waits_and_then_frees_nothing`, seen in `pg_locks`; `::test_an_opening_sent_while_a_free_is_open_waits_and_then_opens_nothing`.
- `::test_a_page_walks_every_session_in_key_order_and_shows_no_marker`, `::test_a_page_of_one_subject_holds_that_persons_own_sessions_and_its_audiences`, `::test_a_page_of_one_owner_holds_only_that_owners`, `::test_both_filters_a_bad_after_and_a_bad_limit_are_each_refused`.
- Postgres leg: `::test_a_second_first_call_of_one_set_waits_for_the_first_and_joins_its_audience`, seen as a waiting advisory lock in `pg_locks`; `::test_a_first_call_of_another_set_and_a_plain_read_do_not_wait`; `::test_a_change_through_a_handle_made_before_another_change_holds_the_points_of_the_stored_set`, seen as a first call of the new set waiting in `pg_locks`; `::test_a_first_call_reads_an_audience_before_or_after_a_change_of_its_members_and_never_between`; `::test_an_audience_whose_members_changed_before_its_point_was_taken_is_not_ended_under_the_old_point`; `::test_a_first_call_is_never_given_the_key_of_an_audience_that_is_being_ended`; `::test_a_flag_set_while_an_ending_runs_is_kept`; `::test_the_free_waits_for_a_transaction_that_resolved_the_session_and_the_close_does_not`; `::test_a_resolve_after_a_close_is_given_no_key`; `::test_a_removal_and_a_pass_reclaiming_one_marker_leave_no_child_row`.
- `tests/base/test_session_management.py::test_no_caller_but_the_system_lists_or_removes_and_none_sends_a_statement`: the leak test. A named caller asking for its own sessions, a named caller asking for another's, an anonymous caller and a named `default_authority` are each refused `vfs.permission_denied` with zero statements counted, on `sessions` and on `remove_session`.
- `::test_a_removed_session_leaves_no_row_in_any_table_when_the_call_returns`, `::test_a_removal_of_no_session_answers_false_in_one_statement`, `::test_a_removal_runs_each_ending_by_name_while_the_row_is_closing_and_each_ending_by_life_after_the_free`, `::test_a_removal_whose_ending_by_name_raises_leaves_the_row_closing_and_frees_nothing`, `::test_a_second_removal_that_read_before_the_first_freed_the_name_ends_nothing_of_a_session_made_again`, `::test_no_session_is_made_under_a_name_that_is_closing`, `::test_a_removal_beside_another_removal_of_the_same_session_is_told_to_call_again`, `::test_a_removal_takes_on_a_row_left_closing_only_after_the_grace`, `::test_a_removal_that_fails_after_the_close_raises_and_destroy_finishes_it`, `::test_a_removal_cancelled_after_the_close_is_raised_its_cancellation`.
- `::test_a_session_past_its_lifetime_is_found_until_destroy_ends_it`, `::test_a_use_renews_a_session_past_its_lifetime`, which drains the store before its pass, `::test_session_lifetime_is_none_or_a_timedelta_above_zero`.
- `tests/base/test_session_handle.py::test_a_verb_through_a_handle_sends_no_statement_to_the_store`: a walk over the public coroutines of `AsyncSession`, statements counted.
- `tests/test_sync.py`: the twins of `session`, `sessions` and `remove_session`. `tests/test_ops.py`: the two names in `MANAGEMENT_METHODS`. `tests/test_package.py`: the four exported names. `tests/lint/test_code_shape.py`: the rung of `vfs.session_records`.

No test reads a clock: the store's clock is set, and statements and rows are counted.

## Scope

In: the files of decision 17; the test files named above; every call site of `fs.session` in `src/`, `tests/` and `documentation/`, which moves to the id first; the pages under "What the docs must say".

Out:

- A session's folder, its right, and the ending of a folder while its session's row is closing: part 3.
- Saved output: part 4. Stamps: part 5. Turns: part 6. A fork, and a fork of one principal's session to an audience: part 8.
- A session made by a server from a request over MCP. The plan's ruling 26 says the server makes it; until [its own spec](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md) is built, a call over MCP uses no session, as the clipped output spec ruled.
- The list of principals, a display name, a group's batch calls and a group's service principal: the plan's rulings 23 to 25 and 28, in a spec that is not written.
- A shell command or an MCP tool that lists or removes sessions, or changes an audience: none is made.

## What the docs must say

- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md).** The call of decision 2 and its five arguments. "The Owner": a session is its owner id and its id; one principal, an audience, or the system; the actor is no part. A new section, "The Audience": the application passes people and vfs keeps the audience; a call for other people is another session; the three verbs and the one refusal. "List and Remove Sessions": the two signatures, that only the system authority calls them, the fields of `SessionInfo`. "Limits": `session_lifetime` is one year, the lifetime is a floor, and a host that never calls `fs.destroy()` keeps every session.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md).** Every example makes its session with the awaited call. A section shows a person joining a shared conversation both ways: added, and not added.
- **`documentation/maintainers/kernel-store.md`.** Rule 4 gains the exception of decision 10, and rule 8 the exception of decision 13. The section "The destroy pass" says that `destroy` runs the kernel's routine for sessions before the store's pass. "Not built yet" loses the session. A paragraph states the dead-key rule of decision 8 and `serialize_on`.
- **The glossary** gains "audience" and "owner id". A token's audience is written "the token's audience" wherever it appears (the plan's ruling 30).
- **Docstrings.** `fs.session` on both faces; both constructors, for `session_lifetime`; `fs.destroy`; `AsyncSession`, that it is made by an awaited call, holds its people as of that call, and is not renewed by its verbs.

## Earlier decisions this reverses

- **The first cut of the session spec:** `fs.session(authority, id)` does no I/O. Decision 2, by the plan's ruling 26.
- **The session's row spec, decisions 12 and 14 and its choice 3:** a named caller lists and removes its own sessions. Ruling 11.
- **The same spec, decisions 4 and 5:** a session is first stored by a claim on a changing call. Decision 5.
- **The same spec, decision 13, and the kernel store's rule 4 for a session:** an expired row reads as absent. Decision 10.
- **The kernel store's rule 8 for a session:** a table that expires has a destroyer. Decision 13.
- **The draft of this part of 2026-12-12:** the owner key as the session's owner; a use written behind on every forwarded call; `vfs_session_subjects`; `session.exists()`; `owner_key` exported. Decisions 3, 5, 9 and 4. `exists` is not made: a handle is only had from a call that made or found its session.

## Not checked

- Nothing of `src/` was changed or run. The probes ran the statements as text, through `sqlite3` and `psycopg`, and not through the kernel store's members.
- The probes ran on Postgres 16 alone. `pg_advisory_xact_lock` and `FOR KEY SHARE` are in every version vfs serves.
- `open_session` was not run as one function. Its statements and the wait at the point were run one by one.
- The set's point on an engine of the generic floor was reasoned and not run.
- That the kernel store's core can take a serialization point inside a `commit` was read from `core.py:266-275` and `store.py:890` and not run.
- The plan of the check of decision 7 was read for an audience of one session. An audience of many thousands of sessions was not timed.
- The fixes the review asked for were written and not run again: the statement that returns an audience's key was run on both engines, the review ran its two races again against the amended order of steps and both held; the row lock of decision 13's step 3 was reasoned by the review and not run.
- The closing state of decision 12 and the rounds of decision 13 were written after the fourth round and not run when written. The fourth round ran the removal's read and its mark by key, and the expiry's rounds, on Postgres 16; the reclaim's round was read and not run.
- The seventh amendment's statements were run on SQLite 3.53.1 and Postgres 16.16 by [the probe](probes/part_2_what_a_free_does_to_a_row_that_opened_output.md), with a child table of turns in place of `SESSION_CHILDREN`, the endings left empty, and the clock bound as a value. Not run: the expiry's free with its bound, which changes no row it changed before; the `WARNING`'s count of markers kept; a removal's step 4 answered as not a marker, which no order reaches; and the reclaim with its endings by name running while the fork opens and makes its folder, which part 8's decision 12 names.

## One line

One awaited call makes or finds a session for a principal or for an audience of exactly the people named; the session is stored under its owner id and its id; a member is added or removed through the session; and only the system authority lists sessions or removes one, at once.
