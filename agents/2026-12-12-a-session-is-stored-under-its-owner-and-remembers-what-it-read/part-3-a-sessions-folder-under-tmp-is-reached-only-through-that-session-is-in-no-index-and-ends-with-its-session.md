# A session's folder under `/tmp` is reached only through that session, is in no index, and ends with its session

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. Nothing is built. It is part 3 of [the plan for spec 4](plan.md), "A session is stored and remembers". It is converted from [clipped output is saved as a normal file in a temporary directory](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), decisions 1 to 4, 7 and 8, under the plan's rulings 8, 9, 10, 11, 13, 14, 17, 20, 30 and 32. It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), which is fit to build and not built, on the session's handle, the range algebra of rights, the trash and the kernel store, all built, and on [the memo on a right that is never stored](research/2026-12-12-a-right-that-comes-from-the-callers-session-and-is-never-stored.md). Two probes were run for it on 2026-12-13. [The first](probes/part_3_what_closes_tmp_in_the_one_judgement_and_what_every_op_then_answers.py) ran a prototype of the rule against every op, on SQLite and on Postgres 16, and [printed this](probes/part_3_what_closes_tmp_in_the_one_judgement_and_what_every_op_then_answers_output.md). [The second](probes/part_3_an_owner_id_as_one_segment_and_what_an_index_pass_does_beneath_tmp.py) ran the rule for an owner's segment and read what an index pass does today, and [printed this](probes/part_3_an_owner_id_as_one_segment_and_what_an_index_pass_does_beneath_tmp_output.md). It was amended the same day to agree with part 2 as committed at `cfe2baa1`, which closes a removed row before it frees its name and has an ending by name answer the names it could not end: decisions 5, 12, 13, 14 and 15 now end a folder while its session's row is closing, give a folder its session's life, and drop the look after part 2's step. [A third probe](probes/part_3_what_a_folder_made_beside_a_removal_leaves_under_the_name.py) walked every interleaving of the amended order in a model and [printed this](probes/part_3_what_a_folder_made_beside_a_removal_leaves_under_the_name_output.md). It was reviewed once, on `c4764840`, and [the review](reviews/2026-12-13-part-3-spec-review.md) found it not yet fit to build; it was amended on 2026-12-13, at `6962d07c` and against part 2 as committed at `1dbc4714`, to answer each finding, and the review's Disposition says where each answer lands. Decision 12 now reads the store again before it ends a folder of another life, and the third probe was amended to that order and run again. Decision 16 now stamps a row that a move or a restore with `to` carries into or out of `/tmp`, and readers of the index carry the term for `/tmp`; [a fourth probe](probes/part_3_what_a_move_into_or_out_of_tmp_leaves_in_the_index.py) ran it on both engines and [printed this](probes/part_3_what_a_move_into_or_out_of_tmp_leaves_in_the_index_output.md). Decision 6 now keeps a named caller's retention pass running beside the posture row at `/tmp` and a session's expired trash; [a fifth probe](probes/part_3_what_a_named_callers_retention_meets_beneath_tmp.py) ran it on both engines and [printed this](probes/part_3_what_a_named_callers_retention_meets_beneath_tmp_output.md). Decisions 5, 8, 14, 16 and 18, the Tests and Not checked take the review's lower findings, and the filing of part 9 is named as part 9 now names it. Its second round, on `fec01c0b`, found it fit to build with three Lows, written in the same day at `e55bb68f`: a row moved into `/tmp` loses its extracted out-edges with its chunk rows, the lexical document of a moved row is said to stand until the next epoch build, and the partial pass's scans carry the term; the fourth probe was run again for the first. After round 2, decision 18 was written in from part 5's third review: a call through no session leaves `session_folder` out of a replay's owner, so its request id is unchanged.

## The outcome wanted

- **A session has one place where it is certain it may write.** `session.temp_path` is `/tmp/<owner's segment>/<id>`, the folder stands when `await fs.session(...)` returns, and a line run through the session finds the same path in `TMPDIR`. Seen as: `await session.write(path=f"{session.temp_path}/notes.txt", content="x")` succeeds for a caller that holds no grant at all.
- **Nothing in a folder passes to another session.** A call through another session of the same owner, a call through a session of other people, a call through no session and the anonymous caller reach nothing in it, by any verb, listing, glob, grep or search, at its path or at its trash path. A grant at `/` does not open it, and neither does owning the rows. Seen as: one test walks every op the kernel serves and finds no row, no name and no byte of another session's folder in any answer.
- **A refusal beneath `/tmp` says where the caller's own folder is.** Seen as: `await session.read("/tmp/ann/other/out.txt")` answers `vfs.not_found`, and its message ends "the temporary directory of this session is /tmp/ann/s2".
- **A session's own calls change what is inside its folder and nothing else beneath `/tmp`.** They may write, edit, move, delete and restore there. They may not delete, move or change the folder itself, its owner's directory or `/tmp`.
- **Nothing beneath `/tmp` is indexed, and no search returns it.** A session finds text in its own folder with `grep`.
- **A folder ends with its session, for good.** When `fs.remove_session` returns, and when a destroy pass has ended an expired session, no row of the folder stands, live or deleted, so a session later made under the same name starts empty. Nothing written beneath the path before that session was made is read or restored through it.

## Builds on

- **Part 2, a unit of this conversion: specified, reviewed, fit to build at its seventh round (`1dbc4714`), not built.** Relied on, by its decision numbers. Decision 2: `await fs.session(id, principal=..., actor=...)`, `audience=[...]` or `authority=...`. Decision 3: the owner id is the principal's id as given, `audience:` and a number, or `system`. Decision 4: a row's `life`, 128 random bits made with the row. Decision 5: `open_session` returns a `SessionRef`, and a name whose row is closing, or forming for a fork (part 8), is refused with `vfs.unavailable`, retryable, "the session is being made or removed; call fs.session again", and past `SESSION_CLOSE_GRACE` with one that is not retryable, "the session's making or removal could not finish; the system's fs.remove_session(owner, id) ends it or raises why". Decision 8: a handle holds a `SessionRef(owner_id, id, audience_key, members, actor)` and never a key or a life; `life_of` "returns `None` for a session that is not stored"; and "A name removed and made again is a new session with a higher key and another life". Decision 9: a use is the call that makes a handle. Decision 10: only a destroy pass ends a session for its age. Decisions 12 and 13: the removal and the destroy pass, which call the endings by name and say what a name answered as not ended does. Decision 14: `EndingByName: TypeAlias = Callable[[Sequence[SessionScope]], Awaitable[frozenset[SessionScope]]]`, with "What is found by a name is ended while the row is closing, and the name is freed after", "An ending answers what it could not end. It raises `VFSError` only when it could end none of what it was handed", "Each ending may be run again", and "Part 3 appends the ending of folders". This part appends that one ending (decision 15) and adds no step to part 2's routines. Part 3 is built after part 2 and before part 4.
- **[Part 6](part-6-a-turn-is-stored-at-once-a-handle-files-under-its-turn-the-shell-keeps-its-directory-and-exported-variables-and-a-calls-row-names-its-turn.md) and [part 9](part-9-every-entry-a-session-changes-is-recorded-on-the-mount-in-the-changes-own-transaction-with-what-it-was-before.md), units of this conversion: each fit to build, not built.** Nothing of them is relied on, and neither is waited for. Part 6's decision 15 has a handle bind a `SessionLabel` around each call it forwards; part 9's decisions 5 and 6 have the kernel read that label in `_call_storage` and hand a changing storage call a `Filing` of the session's life, the turn's number and a confirm, by the keyword `filing`, and bind no scope of their own. Both name records. Decision 4 here says why the folder does not ride with them.
- **The session's handle, built on `dev`.** `AsyncSession` holds `_authority`, `_fs` and `_id` (`src/vfs/session.py:66`) and forwards each verb with `authority=self._authority` (`session.py:106`). `fs.session` does no I/O today (`src/vfs/base.py:774-791`).
- **The range algebra of rights, built.** A caller's rights at a level are spans of paths, owner arms, roots and holes (`src/vfs/storage/grants.py:403-429`), judged by `admits` (`grants.py:485-498`) and `reaches` (`grants.py:477-479`), compiled and cached by `resolve_authority` (`src/vfs/storage/backends/database/rights.py:335-391`), which has one call site (`src/vfs/storage/backends/database/backend.py:1573`).
- **The trash, built.** `delete` stamps a tombstone on a row and on every live descendant (`src/vfs/storage/backends/database/trash.py:19-29`), `destroy` is the only verb that removes rows for good (`trash.py:45-52`), and `_purge` removes a set of rows from every family table in chunks (`trash.py:1360-1428`).
- **The kernel store and its destroy pass, built.** A pass calls each destroyer in a `commit` of its own with `DESTROY_CHUNK` (`src/vfs/kernel_store/destroy.py:7-11`, `:41`), and `fs.destroy` of the root's trash starts it (`base.py:1650-1652`).
- **The shell host, built.** A line starts with `ENVIRONMENT`, which holds `HOME`, `PATH`, `LC_ALL` and `TZ` (`src/vfs/shell/host.py:151-157`), and `run_line` takes the caller's authority (`host.py:214-221`).
- **Spec 2's rule for a principal's name, on a branch and not on `dev`.** Nothing of it is relied on: the rule of decision 2 here writes any id `principal_id` passes today (`src/vfs/authority.py:532`), which is wider.
- **[A served request is given a session made from its authority](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md), specified and not built.** It decides which served calls run through a session. This part decides only what a call through a session, and a call through none, hold beneath `/tmp`.

## Terms

- **The folder** of a session is the directory `/tmp/<owner's segment>/<id>`. **The owner's directory** is its parent, `/tmp/<owner's segment>`.
- **The owner's segment** is the session's owner id written as one segment of a path, by decision 2.
- **The keeper** is the root storage, once the kernel has told it that it keeps session folders (decision 5).
- **Sealed.** A region of paths is sealed for a caller when no stored right admits there: no grant, no label that everyone holds, and no ownership of a row.
- **The join** is the step that adds the one folder of a call's session to the caller's sealed rights, for that call (decision 7).
- **The system authority** is `Authority.system()`. It is the one caller the rule does not bind.
- **A slice** is one bounded transaction of a removal that is done in several.
- **A folder's life** is the `life` of the session's row the folder was made for (part 2's decision 4), kept on the folder's own row by decision 12.
- **Closing** is part 2's word for a row whose session no longer exists and whose name is still held (its Terms).

## What the code does today

- **Nothing beneath `/tmp` is special.** No constant names it, `fs.session` stores and makes nothing (`base.py:774-791`), and no `TMPDIR` is set (`host.py:151-157`).
- **A grant at `/` reaches every folder beneath `/tmp`.** Run, in the first probe's walk "dev as it is": a caller holding `read_write` at `/` read, listed, searched, wrote, deleted and regranted inside `/tmp/ann/s1`, made `/tmp/zed/z1`, and read a deleted file of that folder at its trash path.
- **A posture of `none` at `/tmp` does not close it either.** Run: with `/tmp` held at `none` for everyone, a caller with no grant read a file it had written beneath `/tmp`, by the floor a row's owner holds. That floor is each owner arm's cover less the spans (`grants.py:431-434`), and one subject's arm covers `/`.
- **A hole stops a label and nothing else.** `admits` lets a row's label pass unless the path lies in a hole, then asks the spans, then the owner floor (`grants.py:485-498`). Run: with a hole over `/tmp`, a caller holding `/` was still admitted at `/tmp/ann/s1/out.txt`, and so was the owner of a row there.
- **A file beneath `/tmp` is indexed and searched.** Run, in the second probe: before any index pass `search` returned `/tmp/ada@example.com/thread-7.2/out.txt` from the rows not yet encoded, which a search scans (`src/vfs/storage/backends/database/search.py:33-38`); after `rebuild()` the row was chunked, indexable and encoded, with one chunk row.
- **A body the index does not take stays on the scan side for good.** The chunk pass stamps such a row `chunked` and `NOT indexable` and makes no chunk row for it (`src/vfs/storage/backends/database/indexing.py:27-29`, `:711-724`), and the epoch build reads only rows that are `chunked` and `indexable` (`indexing.py:434`).
- **A directory may hold a dot in its name.** The name alone reads `/tmp/ada@example.com/thread-7.2` as a file (`src/vfs/paths.py:700`). Run: `mkdir` with `parents` made both as directories, a write beneath them succeeded, `stat` answered `directory`, and a write of content at the folder's own path answered `vfs.wrong_kind`.
- **A principal's id is far wider than a segment.** It is 1 to 255 characters, not blank, with no NUL and no unpaired surrogate (`authority.py:86`, `:532-540`); a slash, a space and a control character all pass. A segment holds at most 255 bytes (`paths.py:42`), no slash, and none of the characters `_forbidden_char_reason` names (`paths.py:955`), and `normalize_path` folds it to NFC (`paths.py:533`). A session id is already one lawful segment (`src/vfs/session_ids.py:41-70`).
- **Only the system authority destroys a row that everyone does not hold `read_write` on** (`trash.py:59-60`), and a line never runs as the system actor (`host.py:259-260`).
- **A replay is owned by the actor, the sorted subjects and the narrowing** (`src/vfs/storage/backends/database/replays.py:194-200`), so today a keyed resend is answered alike through any session of the same people.

## The problem

Ruling 9 says a folder is read and written only by calls made through its session, and that no grant row is stored for it. A grant names people, so it cannot tell two sessions of the same people apart. The right must therefore come from the handle, and every stored right must stop at `/tmp`.

Three stored rights reach beneath `/tmp` today, and each was run. A grant above it reaches it. The owner floor reaches every row a caller wrote. A label that everyone holds reaches whatever its posture says. The one tool the algebra has for a closed region, a hole, stops only the third.

Scale makes each wrong answer costly. At the reference deployment about 3,500 sessions are made a day and about 1,280,000 stand at a year (part 2, "Cost"). A grant row for each folder would be over a million rows, and each would enter the compiled rights of its people. A check of the session on each verb call would be a statement on each of 150,000 calls a day. And cut output, 600 to 1,200 files a day (ruling 10), would enter every index pass and the daily rebuild of 10,000,000 visits.

Six things are also not decided anywhere: how an owner id that a segment cannot hold is written, when the folder is made, what a handle whose session is gone is answered, what the refusal says, how the index passes over `/tmp`, and how a folder is removed for good while its session's row is closing, when the folder is in a storage and the row is in the kernel's store. That last has a race of its own: an `fs.session` call that found a session before a removal closed it may make the folder after the removal ended it, and no transaction spans the store and the storage.

## Decisions

### 1. `/tmp` is one directory of the root storage, a folder is `/tmp/<owner's segment>/<id>`, and no storage is mounted at or beneath `/tmp`

**Decided 2026-12-12** (the plan's rulings 8, 13 and 14).

- `TMP_ROOT: Final = "/tmp"` lives in a new module, `src/vfs/session_folders.py`, with every other name this part gives a path.
- A folder's path is `TMP_ROOT`, the owner's segment and the session's id, joined by `/`. The id is used as given: `check_session_id` already holds it to one segment as a path keeps it (`session_ids.py:41-70`).
- `add_mount` refuses a path that is `/tmp` or beneath it, for every caller and the system authority too. The check reads the path alone and runs before `_require_mount_rights` (`base.py:479`). It raises `MountError` whose result holds one `vfs.invalid` error with the detail "no storage is mounted at or beneath /tmp: every session's folder is kept in the root storage".
- The rules of this part are applied to kernel paths beneath `/tmp`, which are all in the root storage. A storage mounted at `/data` that holds a directory `tmp` of its own is not touched by them.

Reason: the rulings. The rule that closes a folder is applied inside the storage that holds it, so one storage holds every folder and the rule is tested in one place.

### 2. An owner id is written as one segment by one rule: kept characters, `%XX` for the rest, and a digest for what is too long

```python
def owner_segment(owner_id: str) -> str: ...
```

The rule has three steps, and the first that gives a lawful segment is the answer.

1. **The readable form.** Each character is kept when it is an ASCII letter or digit or one of `-`, `.`, `_`, `@`, `:`, `+`, or when it is above ASCII. A `.` in first place is not kept. Every character not kept is written as `%` and two upper-case hex digits for each byte of its UTF-8 form. `%` and `=` are never kept.
2. **The plain form,** when the readable form is not a segment a path keeps byte for byte: the same, with no character above ASCII kept.
3. **The digest,** when the plain form is longer than 255 bytes: `=` and the 64 lower-case hex digits of the SHA-256 of the id's UTF-8 bytes.

"A segment a path keeps byte for byte" means: at most `MAX_SEGMENT_LENGTH` bytes, and `normalize_path("/" + s) == "/" + s` and `validate_path` passes (`paths.py:533`, `:42`).

- **Two different owner ids never give one segment.** A segment of step 1 or 2 read back by percent-decoding is the id it was written from, so two ids with one such segment are one id. A segment of step 3 begins with `=`, which the other two never hold. Two ids with one SHA-256 digest are treated as one owner, as the tree already treats two sets of subjects with one digest (`authority.py:504-529`).
- **The common ids are their own segments.** Run: `ann`, `audience:42`, `system`, `ada@example.com` and `ann+work@example.com` are unchanged; `auth0/ada` is `auth0%2Fada`; `auth0|5f7c8ec7` is `auth0%7C5f7c8ec7`; `.vfs` is `%2Evfs`; a name in NFC is kept and the same name in NFD is escaped, so the two differ.
- **Run over hostile ids:** 69,900 ids built from one to four pieces, among them `/`, `%`, `%2F`, `=`, a space, a soft hyphen, a combining dot and both forms of an accented letter, gave 69,100 segments, which is the number of distinct ids among them. No two ids shared a segment, every segment was lawful, and every one read back to its id.
- **The longest path.** A folder's path is at most 5 bytes of `/tmp/`, 255 of the segment, one separator and 255 of the id: 516 bytes of the 1,024 a path may hold (`paths.py:41`). That leaves 508 bytes beneath the longest folder, and 923 beneath the folder of a digest and an id vfs made (run). A path beneath a folder that passes 1,024 bytes is refused by the path rule as any path is; nothing is shortened.
- **The step-2 form exists for one case that was run:** an escape that ends in a hex letter, followed by a kept combining mark, is changed by NFC (`D` and U+0307 fold to one character). Step 1's test catches it and step 2 writes it.

Reason: ruling 14 wants a path that can be read and typed, made from the ids the application already provides. An id is kept whole wherever a path can hold it, and the rare id that cannot be kept is still told apart from every other. The earlier probe's rule for a joined set of ids is not carried over: by ruling 17 an audience's id is `audience:` and a number.

### 3. `session.temp_path` is the folder's path, reading it does no I/O, and `session_temp_path` gives the same from a listing

```python
def session_temp_path(owner_id: str, id: str) -> str: ...        # vfs.session_folders, exported from vfs

class AsyncSession:
    @property
    def temp_path(self) -> str | None: ...
```

- The handle computes the path once, when `fs.session` builds it, from its `SessionRef`'s `owner_id` and `id`. The synchronous handle has the same property.
- It is `None` only where the root storage keeps no session folders (decision 5).
- `session_temp_path` is for a host that reads `fs.sessions(...)` as the system authority and wants a session's folder from a row's `owner_id` and `id`. It raises `ValidationError` with one `vfs.invalid` error for an id `check_session_id` refuses.

Reason: the source's decision 3, with the path of ruling 14.

### 4. The handle's authority carries the folder, set by one rebuild door that only `fs.session` uses

```python
class Authority:
    session_folder: str | None = None
    def in_session(self, folder: str) -> Authority: ...
```

- `session_folder` is a field of the frozen `Authority`, beside `narrowing`, which is already "what a session has given up" (`authority.py:108-111`, `:190`). It is part of the value: two authorities of the same people through two sessions are not equal.
- `in_session` returns a copy with the field set. It is named in `_REBUILD_DOORS`, which is empty today (`authority.py:167`). It raises `ValueError` for a path that is not `/tmp` and exactly two lawful segments.
- The kernel's `session` calls it once and gives the result to the handle. A lint test holds that no other module of `src/vfs` calls it.
- **The door guards nothing against a host.** Code that can build an authority can already call `fs.session` for the same people and the same id. The right is kept from other callers, who are handed results and never an authority.
- A storage that is not the keeper ignores the field.
- **The field carries a right and names no record.** Part 6's decision 15 has the handle bind a `SessionLabel` of the owner id, the id and the turn around each call it forwards, for the call's row. Part 9's decision 6 has the kernel read that label in `_call_storage` and, for a changing call, hand the storage a `Filing` of the session's life, the turn's number and a confirm (its decision 5), for the record of changes; it binds no context variable of its own. The label is a context variable, the filing is built from it, both name records, and no judgement reads either. This part reads neither and adds nothing to them. The kernel's `session` builds the label's names and the authority's folder from the one `SessionRef`, so the two name one session.

Reason: every verb, every proof, every policy and every line of the shell is already handed the authority, so the folder reaches the one judgement with no second argument and no state beside the call. A context variable set by the handle is how a session is named for records (part 6's decision 15, read by part 9's decision 6). A record that misses its label is a gap in a log. A right that rode on a context variable would be lost wherever a task is started without its context, and gained wherever a task is started inside another call's, and neither could be seen in a signature.

### 5. The root storage is the keeper, by a protocol of five members

```python
class SupportsSessionFolders(Protocol):                       # src/vfs/storage/protocol.py
    def keep_session_folders(self) -> None: ...
    async def session_folder_life(self, folder: str) -> str | None: ...
    async def make_session_folder(self, folder: str, *, life: str) -> str | None: ...
    async def delete_session_folder(self, folder: str, *, life: str) -> Rows[Change]: ...
    async def purge_session_folder(self, path: str, *, limit: int) -> tuple[Rows[Change], FolderLeft]: ...

FolderLeft: TypeAlias = Literal["empty", "deleted_rows", "live_folder"]   # src/vfs/session_folders.py
```

- The kernel's constructor calls `keep_session_folders()` on its root storage when the storage has the protocol. The call does no I/O. From then on that storage applies decisions 6, 7 and 16.
- **`session_folder_life`** is one read of the live row at the folder's path. It answers the life the row carries, or `None` when no live row stands there.
- **`make_session_folder`** is one transaction. When a live row stands at the folder's path, it writes nothing and answers that row's life. When any other row, live or deleted, stands at or beneath the path, it writes nothing and answers `None`. Otherwise it makes `/tmp`, the owner's directory and the folder where each is missing, writes `life` on the folder's row (decision 12) and the posture row of decision 6 when it makes `/tmp`, and answers `life`. Two makes at one path at once meet on `uq_vfs_entries_path_generation` (`src/vfs/models/rows.py:483`), or on the parent key the comment at `rows.py:410` names; the one that loses is run again and answers the life of the folder that won.
- **How the make proves its parents live.** `make_session_folder` is built on the staged write of `mkdir` with `parents=True`, so each row it makes bumps its parent guarded on `deleted_at IS NULL` (`src/vfs/storage/backends/database/writes.py:14-18`). A delete of an owner's directory (decision 14, step 3) that read the directory empty before the make committed is redriven by its version guard (`trash.py:733-737`) and answers `not_empty`; a make whose parent was deleted first misses its guard, is redriven, and makes the parent again. The bump holds the row of the owner's directory, and for an owner's first folder the row of `/tmp`, for the length of one commit. A make of another folder of that owner, or of another owner's first folder, waits behind it; no read does. Reason: a make takes no serialization point, so the parent bump is what orders it against the delete of its parent, as it orders every create today.
- **`delete_session_folder`** and **`purge_session_folder`** are the two steps of decision 14. `purge_session_folder` answers `FolderLeft`: `empty` when no row, live or deleted, stands at or beneath the path; `live_folder` when a live row stands at the path and nothing was removed; `deleted_rows` otherwise. Reason: its callers stop on two of the three outcomes and go on on the third, which one `bool` cannot say.
- The database storage implements it, so the in-memory, the SQLite and the Postgres storages are keepers.
- **A root storage without the protocol keeps no folders.** `session.temp_path` is `None`, no `TMPDIR` is set, and `/tmp` is an ordinary path there. No session data is under `/tmp`, so nothing can pass between sessions.
- The kernel calls the four coroutines through `_call_storage` (`base.py:3762`), as the system authority, so a storage failure is classified as any verb's is.

Reason: the storage judges rights (`backend.py:1573`), so the storage must be told which of its paths the kernel's rule covers. A storage mounted elsewhere is never told.

### 6. In the keeper, every caller but the system authority is sealed out of `/tmp` when its rights are compiled

`Rights` gains one field, `sealed: RangeSet = NO_SPANS`, and two builders.

```python
def sealed_at(self, prefix: str) -> Rights: ...                  # spans less cover(prefix); sealed plus cover(prefix)
def with_folder(self, folder: str, *, itself: bool) -> Rights: ...   # the join of a call's folder
```

- **The spans stop at `/tmp`.** `sealed_at` subtracts `cover("/tmp")` from the spans, so a grant at `/` or at `/tmp` covers nothing at or beneath `/tmp`.
- **The owner floor stops at `/tmp`.** `__post_init__` subtracts `sealed` from each owner arm's set, beside the spans it subtracts today (`grants.py:431-434`).
- **A label does not count at `/tmp`.** `admits` lets the label pass only for a path in no hole and not in `sealed`. `reaches`, which judges a creation, lets the label pass only for a path not in `sealed`. `ranges()` hands the SQL predicate `holes` and `sealed` together as its holes, so the statement text and `ranges.py` do not change (`src/vfs/storage/backends/database/ranges.py:104-105`, `:122-143`).
- `at_level` carries `sealed` (`grants.py:446-458`). `whole` is never true for sealed rights, since their spans are never everything.
- **Where it runs.** `resolve_authority` gains `keeps_folders: bool`. When it is true, the compiled resolution of any authority but the system is sealed at `TMP_ROOT` before it is cached, so the cache holds sealed rights and a hit pays nothing. The system authority still returns `Resolution.everything()` (`rights.py:363-364`).
- **The label is closed twice.** `make_session_folder` also writes one posture row, everyone at `none`, at `/tmp` when it makes `/tmp` (decision 12), so every row beneath it is stored with the label `none`. The rule above holds without that row; the row keeps the stored labels true for the two readers of a label that are not the judgement: the refusal worded for the anonymous caller (`rights.py:394`) and the destroy rule (`trash.py:59-60`).
- **A named caller's retention pass on an open root runs as before the first session.** In the keeper, `posture_below_open` (`trash.py:764-773`) leaves out the posture row at `/tmp`, and the two reads of expired roots a named caller's pass sends, the plan's (`trash.py:622-628`) and the slice's (`trash.py:670-676`), leave out a root beneath `/tmp` by the term `NOT (path > '/tmp/' AND path < '/tmp0')`. So a named caller's `fs.destroy()` of the root's trash, and with it the kernel store's pass and part 2's `_end_sessions` that run only when it succeeds (`base.py:1650`), answers on an open root as it did before any session, and destroys nothing beneath `/tmp`. A file a session deleted stays in the trash until the system authority's retention pass or the end of its folder (decision 14). The system authority's pass is unchanged and still takes it. Reason: the posture row refuses every named caller's pass, which `posture_below_open` reads as "the root is not open", and a session's deleted file, labelled `none`, refuses the slice that reaches it once it passes the retention period; a session lives a year after its last use (part 2's decision 10) and the trash keeps 90 days by default (`src/vfs/models/rows.py:693`), so that slice comes. Run, in the fifth probe, on both engines: on `dev` the posture row turned a named caller's pass from success to `vfs.permission_denied`; with the posture row left out alone, as the review proposed, the pass ran until a file deleted beneath `/tmp` expired and was then refused again; with the expired reads also leaving out `/tmp`, it destroyed what had expired outside `/tmp`, left the file beneath it, and the system authority's pass then destroyed that file.

Run, in the first probe: with the spans cut, the owner sets cut and the label closed, a caller holding `/` and a caller holding only the owner floor were each admitted nowhere at or beneath `/tmp`, and were still admitted at `/tmp-x/f` and at `/tmp0`, so the edges of the region are exact.

Reason: ruling 9, "takes away every stored right beneath `/tmp`". A new field is used and not `holes`, because a hole means a relabel in flight and is empty at rest (`grants.py:417-420`); the sealed region is permanent and also cuts the owner floor, which a hole does not.

### 7. A call through a session holds its folder, joined to the caller's sealed rights for that call alone

**Decided 2026-12-12** (the plan's rulings 9 and 20).

- **What is held.** Everything beneath the folder, the open range from `folder + "/"` to `folder + "0"`, at every rung. The folder itself, one point, at the rungs `list` and `read` only. The folder is added to the roots, so the names of `/tmp` and of the owner's directory are on the caller's road and nothing else of them is (`rights.py:626-654`).
- **How it joins.** `with_folder` inserts those one or two spans at their place in the sorted spans and shares every other compiled piece. Run: the insertion at one bisected place equals the union. `Resolution.through(folder)` applies it to each rung.
- **Where it runs.** In `resolve_authority`, after the sealed resolution is read from the cache or compiled: `resolution.through(authority.session_folder)` when the field is set. Nothing is read from any store for it.
- **A small memo.** A cached resolution keeps the joined rights of the last `JOINED_FOLDERS: Final = 8` folders asked of it, oldest dropped, so the calls of one handle in a row build the join once. The cache's weight counts them (`rights.py:317-333`).
- **Another session of the same owner holds another folder.** Its handle carries another path, and the sealed rights admit nothing of the first.
- **A member added to an audience reaches a folder through a handle of that session.** The audience's id does not change when a member is added, so `await fs.session(id, audience=[the new people], actor=...)` finds the same session and its handle carries the same folder. That is ruling 20. A handle made before the change keeps its folder until it is dropped, as it keeps its people (part 2, decision 8).
- **The system authority's session has a folder, `/tmp/system/<id>`,** and needs no join.

Run, on both engines: through `/tmp/ann/s2`, a caller holding `/` read and wrote its own folder, and was admitted at no path of `/tmp/ann/s1`; at `read_write` the folder itself, a sibling `/tmp/ann/s2-old/x` and `/tmp/ann/s20` were all refused.

Reason: the ruling. The right is worked out from the handle, so no row is stored, no stored right changes, and a caller's compiled rights do not grow with its sessions.

### 8. What every op answers at a path beneath `/tmp` that is not in the call's own folder

The kinds are those the one judgement already gives; none is added. The fourth line was run by the review, on both engines, and answers as for an edge that is not there. Each line but the fourth and the eighth was run on SQLite and on Postgres 16 for four callers: a caller holding `/` through another session of the same owner, the same caller through no session, a caller with no grant through another session of its own, and a session of another owner. No answer held a row, a name or a byte of the folder aimed at.

| Ops | Answer |
|---|---|
| `read`, `stat`, `versions`, `ls`, `tree`, `grep` and `search` scoped there | `vfs.not_found` |
| `glob`, `grep`, `search`, `tree` from above, and `traverse` | success, with no row of any other folder |
| `write` over, `write` of a new file, append, `edit`, `chmod`, `mkdir`, `delete`, `move` in or out, `copy` in or out, `mkedge` either end, `rmedge` | `vfs.not_found` |
| `rmedge` whose source is outside `/tmp` and whose target is in the folder | success, with no row, and the edge stands |
| `write` with `parents=True` of a missing directory, `mkdir` of an owner's directory, and `mkdir` beside the caller's own folder through a session of the same owner | `vfs.permission_denied` |
| `mkdir` beside a folder of another owner, or through no session | `vfs.not_found` |
| `restore`, `read`, `ls` and `destroy` at the folder's trash path | `vfs.not_found`; a `glob` of the trash succeeds with no row |
| `grant`, `revoke`, `set_posture`, `grants` | `vfs.invalid`, by decision 10 |
| `exec` | `vfs.unsupported`, as today; `accept_body` `vfs.permission_denied`, as today |

- **A listing.** Through a session, `ls /tmp` shows the caller's owner's directory alone, and `ls` of that directory shows the caller's folder alone. Through no session, `/tmp` does not exist: `ls /tmp` answers `vfs.not_found` and `tree /` shows nothing at or beneath it.
- **A trash path** is judged at the path it addresses (`paths.py:870`), so the same rule holds there with no second rule.
- **The anonymous caller** is answered as it is today at a path everyone holds `none` on, `vfs.unauthenticated` or `vfs.not_found`.
- **The system authority is the one exception.** It lists `/tmp`, reads any folder and may change one (run). What code running as the system does beneath `/tmp` is the host's own act; ruling 11's "only the kernel makes and removes those" binds a session's calls (decision 9).
- **Every op is walked by one test** (Tests). Its cases are keyed by op, and it fails when `ALL_OPS` (`src/vfs/ops.py:294`) holds an op with no case, so a verb added later cannot be left out.

Reason: ruling 9, "by any verb, listing or search", and the rule is one judgement, so each op answers as it does for any path its caller cannot see.

### 9. A session's calls change what is inside its folder, and never the folder, its owner's directory or `/tmp`

**Decided 2026-12-12** (the plan's ruling 11).

- Inside the folder a call through the session holds `read_write`: it writes, edits, makes and deletes directories, moves and copies in and out where its other rights allow, deletes a file and restores it from the trash. Run.
- The folder itself is held at `read`. `delete`, `move` and `chmod` of the folder answer `vfs.permission_denied`. So do `delete` of its owner's directory and of `/tmp`, which are on the caller's road and held at no rung. Run.
- **A session does not destroy.** `destroy` of what it deleted answers `vfs.permission_denied` (run), by the rule in force: only the system authority destroys a row that everyone does not hold `read_write` on. Its deleted files stand in the trash until the system authority's retention pass or the end of the session; a named caller's retention pass leaves them (decision 6).
- A session cannot make its own folder. Creation at the folder's path needs `add` there, which is not held, so only `make_session_folder` makes it.

Reason: the ruling. The three directories are the kernel's record that a session stands, not the session's data; decision 13 rests on this.

### 10. No right is stored at or beneath `/tmp`, by any caller

- `grant`, `revoke`, `set_posture` and `grants` whose path is `/tmp` or beneath it are refused by the kernel before dispatch, for every caller and the system authority too, with `vfs.invalid` and the detail "no right is stored at or beneath /tmp: a session's folder is reached through its session".
- The check reads the path alone, so the answer is the same whether or not anything stands there.
- The one posture row at `/tmp` is written by `make_session_folder`, inside the keeper, and by nothing else.

Run: through `/tmp/ann/s2` with the join alone, `grant` inside the caller's own folder succeeded, since the caller holds `read_write` there. The join does not give this decision; the refusal does.

Reason: ruling 9, "no grant row is stored for a folder". A grant row beneath `/tmp` would admit nobody, since the spans stop there, and a row that reads as a right and gives none misleads whoever lists it.

### 11. A refusal at a path beneath `/tmp` outside the caller's folder names the caller's folder

**Decided 2026-12-12** (the plan's ruling 9).

- **Which errors.** An error of kind `vfs.not_found` or `vfs.permission_denied` whose path addresses `/tmp` or a path beneath it, and not the caller's folder or a path beneath that, in a result returned to any caller but the system authority.
- **What is added, through a session.** The message gains "; the temporary directory of this session is <temp_path>", and the error's `data` gains `"temp_path": <temp_path>`.
- **What is added, through no session.** The message gains "; this call was made through no session, and a temporary directory is reached only through its session", and `data` gains `"temp_path": None`.
- **Where.** One function, `with_folder_hint(result, authority)` in `vfs.session_folders`, applied by the kernel to each result that returns from the root storage. It reads the errors and the authority and nothing else.
- **In a line of the shell,** a program that fails on such an error prints its usual words for the kind and then the sentence, on standard error.
- **The kind does not change.** A path the caller may not see stays `vfs.not_found`.

Reason: the ruling asks that the refusal name the folder the call's session does have. The sentence is added from the path alone, whether or not anything stands there, so it tells the caller nothing about another folder. It is added after the judgement, as the trashed hint is (`src/vfs/storage/backends/database/descent.py:144-165`). The memo's sixth point, that the refusal answers as for a path that is not there, is kept in the kind and widened in the words.

### 12. The folder is made by `fs.session`, and every `fs.session` call makes sure it stands

A session is made by one awaited call (the plan's ruling 32, and part 2's decision 5). After `open_session` returns its `OpenedSession`, the ref and the row's life (part 2's decision 5), the kernel's `session` runs these steps, at most twice, in this order.

1. `F = session_folder_life(folder)`: one read of the folder's live row on the root storage.
2. `L` is the life `open_session` answered, and no statement is sent for it. A session closed since `open_session` read it is caught by step 4 when a folder of another life stands, and by step 6 when this call makes a folder; when the folder that stands carries `L`, step 3 returns a handle to a folder of that same life, which the removal's ending deletes by that life, so nothing is left under the name.
3. When `F` is `L`, the handle is returned.
4. When `F` is another life, `L1 = life_of(ref)`, one read of the store after step 1. When `L1` is `L`, the folder that stands was made for a life that no longer stands and never will: `delete_session_folder(folder, life=F)`, then `purge_session_folder` until it answers `empty` or `live_folder` (decision 14), then step 5. These are the slices this decision names below. When `L1` is not `L`, the session `open_session` found was closed after that read, and the folder may belong to a session made since under the name: nothing is ended, and `open_session` and the steps run again.
5. When `F` is `None`, or after step 4's slices: `G = make_session_folder(folder, life=L)`.
6. `L2 = life_of(ref)`. When `L2` is `L` and `G` is `L`, the handle is returned. When `L2` is `L` and `G` is another life, another call made a folder at the path since step 1, and the steps run again. When `L2` is `L` and `G` is `None`, rows of an ended folder stand at or beneath the path: the slices run, then the steps run again. When `L2` is not `L`, the session was closed after step 2 and the folder this call made may stand after its ending: `delete_session_folder(folder, life=L)` and the slices, then `open_session` and the steps run again.

A second run that returns no handle raises `VFSError` with one `vfs.unavailable` error, retryable, "the session was removed while its folder was being made; call fs.session again".

| Case | Statements beside part 2's |
|---|---|
| the session is there and its folder carries its life | 1 read on the root storage; the life is part 2's own read |
| the session was just made, or its folder is missing | 1 read, 1 transaction of a read of the path and at most three directory rows, 1 read of the store |
| a folder of another life stands | 1 read, 1 read of the store, 1 delete and at least 1 slice, then the make's transaction and 1 read of the store |

- **A folder carries its session's life.** `make_session_folder` writes the life on the folder's row in `external_id` (`rows.py:420`), the column the entries table keeps for an identifier given by a system outside the storage (`src/vfs/models/entry.py:127`). The kernel is that system here, only the keeper makes a folder's row (decision 9), and the life names one life of the name, as part 2's decision 4 makes it for. Reason: the order below needs to tell a folder made for the session that stands from one made for an ended life of the same name, and a path cannot, since a name made again has the same path. The life grants nothing: `stat` of the folder shows it to the folder's own session and to the system authority, the two callers that may read the folder, and a session's calls hold the folder at `read` and cannot change it (decision 9).
- **Why the order holds with no lock.** Each step is one read or one transaction, and none waits for another call. A folder that step 5 made is followed by step 6's read of the name; when that read finds the session, any later close of it comes after the folder stood, so the ending reads the folder and ends it (decision 15). When that read does not find the session, the folder was made for a life that no longer stands, and its maker ends it by that life. Step 4 ends a folder only by a life read on it before a read of the store found another life standing, and a life is never made twice (part 2's decision 8), so neither step 4 nor step 6 ever ends the folder of a session that stands or one made later. The life `open_session` answered is not enough for step 4: a call that opened a session, stalled while the name was removed and made again, and then read the new life's folder would end it. Run as a model in the third probe, the order as committed at `c4764840`, with no read of the store in step 4, ended the folder of the life that stands in 9,896 states; with the read, in none.
- **No folder of an earlier life reaches a session made later.** A handle is returned only beside a folder that carries its session's life (steps 3 and 6), and `make_session_folder` makes a folder only where no row, live or deleted, stands at or beneath its path. So a file written through an old handle into a folder of an earlier life, and a file such a handle deleted, is neither read nor restored through the new session: the first `fs.session` of the new session ends that folder at step 4, and the purge removes its trash before any folder of the new life is made. Restoring a deleted row makes the parents it lacks (`src/vfs/storage/backends/database/trash.py:1190`), which is why the make waits for an empty path and does not only wait for the folder's own row to go. A file written through an old handle after the new session's folder stands reaches that session by its name, as decision 13 says.
- **The one case left.** A call that stops between step 5 and step 6, after the ending of its session, leaves its folder under the name. Only a handle of the ended life reaches it. The next `fs.session` of the name ends it at step 4 before it returns a handle; a name never made again keeps it until the system authority deletes it. Walked in the third probe: 1,732 and 1,267 final states, from its two starting states, where a call died left such a folder, and in none of them had a call of the new life returned a handle.
- **The folder is made with the row, not at first use.** Reason: the folder's row is how the keeper knows, with no read of the kernel's store, that a session stands. A write beneath a folder that is not there is refused as any write beneath a missing directory is. A folder made by the first write would be made again by a write through the handle of a removed session, and nothing could tell the two apart without a read of the store on every write.
- **Every call checks.** Reason: the row is in the kernel's store and the folder in a storage, and no transaction spans both. A process that dies between the two, and a folder the system authority deleted by hand, are put right by the next `fs.session`, which a host calls on every request.
- **The cost of making it for every session** is one directory row for each session that stands, about 1,280,000 at a year, whether or not the session ever saves a file (Cost).

Reason: the folder is made by the session's call and ended by its removal, in two stores that no transaction spans. Each side reads after the other may have written, so one of the two always sees the other, and the life on the folder lets the side that sees act on its own folder alone. Run as a model in the third probe, amended on 2026-12-13 to this order: with the life, the read of the store before a folder of another life is ended, the empty path and the read after the make, no interleaving of a removal, a call that found the session before its close, a call that makes the name again, a second call that finds it, and an old handle's write and delete let a handle of the new session reach a file of another life or lose its folder; leaving out any one of the four fails one of those or leaves a folder of the ended life at the end.

### 13. A handle whose session was removed finds no folder

- A session's folder is ended while its row is closing (decision 15), and the first step of the ending deletes the folder's row (decision 14). From that commit, a read beneath the folder answers `vfs.not_found`, a write answers `vfs.not_found`, and a write with `parents=True` answers `vfs.permission_denied`, each with the sentence of decision 11 absent, since the path is in the caller's own folder.
- No verb reads the kernel's store for this part. The answer is the storage's ordinary one for a directory that is not there. Part 9's decision 7 later has a changing verb through a handle read whether its session is stored, and refuses it with the same kind, `vfs.not_found`; a read through such a handle is still answered by the storage alone.
- **A name removed and made again is a new session at the same path, and empty.** Its folder carries its own life and is made only where nothing stood (decision 12). A handle kept from before the removal then reaches the new session's folder, as it reaches the new session by name in every other part (part 2, decision 8: a handle holds a name and never a key).

Reason: ruling 2, a session is its owner id and its id. A check of the session's row on each call would be a statement on each of 150,000 calls a day.

### 14. A folder is ended for good by a delete by its life and then a purge in slices, deepest first

`SESSION_FOLDER_SLICE: Final = 1_000`. A folder is ended in three steps, each as the system authority. The ending of decision 15 runs them while the session's row is closing, and `fs.session` runs the first two on a folder of an ended life (decision 12).

1. **`delete_session_folder(folder, life=...)`.** One serialized transaction: it takes the mount's serialization point first, as `destroy` does (`trash.py:713`), and reads the live row at the folder's path. When that row carries the life given, it stamps the row and every live row beneath it, as `delete_rows` does for a directory (`trash.py:177`, the cascade of `trash.py:19-29`), and answers the rows stamped. When no live row stands there, or it carries another life, it changes nothing. From its commit nothing is read or written in the folder, and nothing is made there, since a creation needs a live parent.
2. **`purge_session_folder(folder, limit=SESSION_FOLDER_SLICE)`,** called until it answers `empty` or `live_folder`, and called again on `deleted_rows`. One call is one serialized transaction that takes the same point first. When a live row stands at the path, it removes nothing and answers `live_folder`. Otherwise it reads at most `limit` deleted rows at or beneath the path in descending order of path, and removes them from every family table by the chunk body of `_purge` (`trash.py:1407-1427`), with the proof that each is still deleted. Descending order removes a row before its parent, so a pass that stops between slices leaves no row without its ancestors. It answers the rows it removed, and `empty` when no row, live or deleted, still stands at or beneath the path, or `deleted_rows` when one does.
3. **The owner's directory,** when it is now empty: `delete` with `cascade=False`, which answers `not_empty` while another folder stands (`base.py:1430`) and is then left; when it succeeds, `purge_session_folder(owner_directory, limit=1)`, called until it answers `empty` or `live_folder`. `/tmp` is never removed. A deleted owner's directory that a make has since replaced with a live one is left to the trash's retention, since the slice removes nothing beneath a live row at its path.

- **A purge takes what a session had deleted itself.** The slice reads by path, not by the delete that stamped a row, so the files a session put in the trash go with the folder. Reason: the source's decision 7. A row left in the trash would be restored by a later session of the same name, which holds `read_write` at the path.
- **A slice removes nothing while a live folder stands at its path.** Reason: the deleted rows beneath a live folder are its session's own trash, which it may restore; a slice started for an ended folder must not take them. The check and the read are in one transaction behind the mount's point, and a session's `delete`, the one verb that puts a row in that trash, takes the same point. A folder made while a slice runs is not made at all: `make_session_folder` writes nothing while a deleted row stands at or beneath the path (decision 5).
- **A delete is by the folder's life and never by its path alone.** Reason: decision 12 ends a folder of an ended life while a session of the name may stand, and decision 15 leaves the folder of the life that stands; a delete by path would take whichever folder stood when its transaction ran.
- **It runs outside any transaction of the kernel's store,** as part 2's decisions 12 and 13 run every ending. On SQLite the store's rows are in the root's own file (part 2, decision 1), which has one writer.
- **Each step may be run again,** as part 2's decision 14 asks of an ending. A second delete of a folder that is gone changes nothing, a purge with nothing left removes nothing, and a `delete` of an owner's directory that holds another folder answers `not_empty`.
- **The limit is 1,000 and not `DESTROY_CHUNK`.** Reason: a slice holds the mount's serialization point for its length, and the verbs that take that point, `delete`, `restore`, `move` and `destroy`, wait behind it. A read takes no point and a plain write takes none (`trash.py:735-737`).
- **What is not bounded** is step 1: a cascade stamps a folder of any size in one transaction, as it does for any directory today. A folder holds cut output and a line's own temporary files; the delete of a folder of 100,000 files was not timed.

### 15. The ending of folders is one ending by name, and it answers the names whose folder it could not end

```python
async def _end_session_folders(self, names: Sequence[SessionScope]) -> frozenset[SessionScope]: ...   # an EndingByName
async def live_lives(store: KernelStore, transaction: Transaction, scopes: Sequence[SessionScope]) -> dict[SessionScope, str]: ...
```

- **The ending.** `_end_session_folders` is a method of the kernel. The kernel's constructor appends it to `_endings_by_name` when the root storage is a keeper, and appends nothing when it is not. Part 2's decisions 12 and 13 call it and say what a name it answers does; nothing of their order is this part's.
- **Its steps, for the names it is handed.** (1) For each name, in the order given, `session_folder_life` of `session_temp_path(owner_id, id)`. (2) One `query` that calls `live_lives(names)`, a read with no lock in `src/vfs/kernel_store/sessions.py`: `SELECT owner_id, id, life FROM vfs_sessions WHERE (owner_id, id) IN (...) AND removed_at IS NULL`, the pairs cut by `store.key_chunks(scopes, width=2)`. A closing row, and a forming one that is not yet formed (part 2's term "Formed", part 8), is not answered. (3) For each name, the three steps of decision 14, step 1 with the life step (1) read on its folder. A name with no live folder runs steps 2 and 3 alone. A name whose folder carries the life step (2) answered for it runs none. (4) A name whose last slice answered `live_folder`, a folder made after its step (1), runs steps (1) to (3) once more.
- **When a folder counts as not ended.** A name is ended when its last slice answers `empty`, or when the folder that stands carries the life step (2) answered for the name. It is answered as not ended when a step for it answered an error, or when a live folder of another life still stands after its second run. The owner's directory, step 3 of decision 14, counts for no name: it holds nothing of one session, and one left standing is tried again with the owner's next folder.
- **A storage that cannot be reached.** A step that answers `vfs.unavailable` stops the ending, and that name and every name not yet ended are answered. When it ended no name, it raises `VFSError` with the first error instead, as part 2's decision 14 asks.
- **Why it spares the life that stands.** Each folder's life is read before the store is read, and a life is never made twice (part 2's decision 8), so a folder whose life is not the one step (2) answered is no session's now or later. A folder whose life is the one that stands belongs to a session made after the free. Only the case part 2's decision 14 names, an ending still running past `SESSION_CLOSE_GRACE`, meets one; this ending leaves that folder, and a slice removes nothing beneath a live folder (decision 14), so in that case a session made again keeps its folder.
- **No step is added after the free.** Decided 2026-12-13: the look after part 2's free, `_settle_session_folders` and `live_scopes`, is removed, because no window is left for it: from the close to the free the name is held and `fs.session` refuses it (part 2's decision 5), and a call that found the session before the close and makes its folder after the ending reads the name after its make and ends that folder by its life (decision 12).
- **A process that dies** inside the ending leaves the row closing, and part 2's decisions 12 and 13 run the ending again once the grace has passed. Each step may be run again (decision 14).

Reason: part 2's decision 14, what is found by a name is ended while the row is closing. A folder is found by a name; its life is read only to tell the folder of the session that stands from one of an ended life, and never from the marker part 2's free leaves.

### 16. A file in a folder is an ordinary row, and nothing beneath `/tmp` is indexed or returned by a search

**Decided 2026-12-12** (the plan's ruling 10).

- **Ordinary.** A file there is versioned, is deleted to the trash and restored from it by its session, and is removed for good by the retention pass or with its folder. Reason: one write path. Part 5 records the version a session was shown, and a file without versions would need a second rule there.
- **The chunk pass,** in the keeper, treats a row at a path beneath `/tmp` as a body the index does not take: it stamps the row `chunked` and `NOT indexable`, makes no chunk row and extracts no link (`indexing.py:711-724`, `:355-357`). The epoch build never reads such a row (`indexing.py:434`), so the daily rebuild passes over `/tmp` with no visit.
- **`search`,** in the keeper, never nominates a row beneath `/tmp`, for any caller, the system authority too. The rows not yet encoded, which a search scans (`search.py:690-701`), gain one term on their nomination, `NOT (path > '/tmp/' AND path < '/tmp0')`. A search scoped to a caller's own folder succeeds with no row.
- **A row that moves.** In the keeper, a `move`, and a `restore` with `to`, stamp in their own transaction each row they land on the other side of `/tmp` from where it stood. A row landed beneath `/tmp` from outside is stamped `chunked = false`, `indexable = false`, `encoded` as a delete stamps it (`_encoded_once_deleted`, `trash.py:1120-1126`: false for a content row, true for a directory), and `chunk_source_hash`, `chunk_generation`, `link_source_hash`, `link_generation` and `indexed_epoch` null, as a replacing copy clears them (`topology.py:1104-1111`), and its chunk rows are deleted, and its extracted out-edges, `edge_type = 'links'` with the extracted provenance, are deleted by source as the chunk pass deletes them (`links.py:134-142`), cut by the membership budget. Reason for the edges: the chunk pass rewrites a row's extracted out-edges only for a row it parses, and it parses no row beneath `/tmp`, so an out-edge extracted before the move, with its `context` line taken from the body, would stand for good. Run in the fourth probe on both engines: `/docs/report.md`, holding one markdown link, moved into `/tmp/ann/s1` after a rebuild, kept its one extracted out-edge through a second rebuild on `dev` and with the review's stamp, and had none from the stamp decided on. A row landed outside `/tmp` from beneath it is stamped the same but for `indexable`, which the next pass stamps from the body, and has no chunk row to delete. The move is `_execute_move` with `_apply_rewrites` (`topology.py:734-798`, `:829-848`); the restore is `_restore_moved_entry` (`trash.py:1279-1326`). A move or a restore that stays on one side stamps nothing. A `copy` needs nothing: a copied row is a new row with `chunked` false by the column's default (`rows.py:439`) and no chunk row (`topology.py:908-927`), so the next pass judges it by its path.
- **Why the fingerprint is cleared.** The chunk pass keeps the chunk rows of a row whose `content_hash` equals its `chunk_source_hash` under the current generation and only stamps its flags (`indexing.py:289-291`, `:726-732`). A row stamped while it stood beneath `/tmp` carries that fingerprint with no chunk row. Departing from the review's fix, which cleared only `chunked` and `encoded` on the way out: run in the fourth probe on both engines, a row moved or restored out of `/tmp` with its fingerprint kept was stamped `indexable` and `encoded` by the next rebuild with no chunk row and no lexical document, and no search ever returned it; with the fingerprint cleared it had its chunk row, its vector and its lexical document, and was returned.
- **Every reader of the index carries the term.** The epoch build's read (`indexing.py:434`) and the scope pushdown that `search_rows` hands both ranked legs (`search.py:301-311`), which the lexical leg's join (`search.py:538-547`) and the vector leg's statement (`search.py:617-625`) carry, and the partial pass's two scans, by the predicate they share (`_delta_scans`, `indexing.py:880-892`), gain `NOT (path > '/tmp/' AND path < '/tmp0')`, beside the scan side's. Reason: the stamp keeps a moved row out by its flags, since the lexical leg reads only `encoded` rows, the vector leg only `chunked` rows with a vector, and the build only `chunked` and `indexable` rows; the term holds the rule by the path alone for any row a writer lands beneath `/tmp` without the stamp. It adds a comparison on rows each statement already reads, and no statement. Run in the fourth probe, and by the review without other work pending: the moved row's lexical document stands in the published epoch until an epoch is next built, which a rebuild does only when another row is pending (`indexing.py:821-829`, `:974-983`), and no search returns the row meanwhile, since the lexical leg reads only `encoded` rows and the term leaves it out.
- **The path postings** of `vfs_segments` hold every name beneath `/tmp`, as they hold every row's (`topology.py:1-9`), and are judged by the gates as every row is. No body, chunk or link of a row beneath `/tmp` is in any index.
- **`grep` is unchanged.** It reads the scan side, where these rows stay, under the caller's rights. Run through the prototype: a `grep` for a session's own text found it, and a `grep` under `/` returned nothing of another folder.

Reason: the ruling. Text that is in no index cannot be returned by another session's search, whatever filter a search applies. The search term is needed beside the index rule because a row the index never takes stays among the rows a search scans: run, on `dev` a search returned a file beneath `/tmp` before any pass had run. The stamp on a move is needed because the chunk pass judges a row once, when it is written, and a move rewrites the path and nothing else (`topology.py:761-771`, `:835-846`): run in the fourth probe, on `dev` a file moved or restored with `to` into `/tmp/ann/s1` after a rebuild kept `chunked`, `indexable`, `encoded`, its chunk row, its vector and its lexical document through a second rebuild, and `search` returned it, on both engines; with the stamp and the prototype of this decision, it had none of them after the next pass and no search returned it.

### 17. A line run through a session is told its folder

- `run_line` appends `("TMPDIR", authority.session_folder)` to the environment a line starts with, when the field is set and the environment given holds no `TMPDIR` of its own (`host.py:221`, `:267`).
- A line run with no session has no `TMPDIR`.
- No program of the shell reads the variable today. A line reads it by expansion, `sort big.txt > "$TMPDIR/sorted.txt"`, and part 4 saves cut output beneath it.

Reason: the source's decision 8. The authority already reaches `run_line`, so nothing new is passed.

### 18. A keyed resend is answered only inside its session

- The owner of a replay gains `"session_folder": authority.session_folder` beside the actor, the subjects and the narrowing (`replays.py:194-200`), only when the call carries a session folder. A call that carries none has the key left out of its owner, so its owner is the dict it is today and its request id is the same digest. Reason: the request id is a SHA-256 of the owner's whole form (`replays.py:191-202`), so a key with the value `None` in every owner would change every digest and rename every kept answer of a call outside a session; the digests pinned in `tests/storage/database/test_replays.py::test_a_request_id_is_the_digest_of_its_owner_and_key` (`PINNED_REQUEST_IDS`) stand unchanged as the test of it.
- **The owner is read from the authority and from no label.** A kept answer is a right to bytes, so it follows the field that carries the right (decision 4), and not the `SessionLabel` of part 6's decision 15 or the `Filing` part 9's decisions 5 and 6 build from it, which name records.
- **Part 9's decision 4 stands inside a session:** a keyed call sent again through the same session is answered from the kept answer and files no second record. Sent through another session it is another call where the root keeps session folders: its body runs, and what it changes is filed under that session's life. Where the root keeps none, the request id holds no folder, so the same caller's resend through another session of the same people is answered from the kept answer and files nothing (part 8, decision 7).

Reason: a stored answer may hold the bytes of a file in a folder. With the owner as it is today, the same key sent through another session of the same people would be handed the first session's answer. A call through no session keeps the owner it has today, with no `session_folder` key.

### 19. What each call returns and raises

| Call | Returns | Raises or answers |
|---|---|---|
| `fs.session(...)` | the handle, its folder standing and carrying the session's life | part 2's, and `VFSError` with the storage's error when the folder cannot be read, ended or made; `vfs.unavailable`, retryable, by decision 12 |
| `session.temp_path` | `str`, or `None` with no keeper | nothing |
| `session_temp_path(owner_id, id)` | `str` | `ValidationError`, `vfs.invalid`, for an unlawful id |
| `Authority.in_session(folder)` | `Authority` | `ValueError` for a path that is not a folder's |
| a verb beneath `/tmp` outside the caller's folder | the table of decision 8 | with the sentence of decision 11 |
| `grant`, `revoke`, `set_posture`, `grants` at or beneath `/tmp` | | `vfs.invalid`, decision 10 |
| `add_mount` at or beneath `/tmp` | | `MountError` holding `vfs.invalid`, decision 1 |
| `fs.remove_session(...)` | part 2's `bool` | part 2's (its decision 12), when the ending of decision 15 answers the name as not ended or raises |
| `fs.destroy` of the root's trash | as today | part 2's one warning (its decision 13), when the ending of decision 15 answers a name as not ended or raises |

No error kind is added.

### 20. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/session_folders.py`, new | `TMP_ROOT`, `owner_segment`, `session_temp_path`, `beneath_tmp`, `with_folder_hint`, `SESSION_FOLDER_SLICE`, `FolderLeft` |
| `src/vfs/authority.py` | `session_folder`, `in_session`, its name in `_REBUILD_DOORS` |
| `src/vfs/storage/grants.py` | `Rights.sealed`, `sealed_at`, `with_folder`; `admits`, `reaches`, `ranges`, `at_level` |
| `src/vfs/storage/backends/database/rights.py` | `keeps_folders` on `resolve_authority`, `Resolution.sealed_at` and `through`, `JOINED_FOLDERS`, the weight |
| `src/vfs/storage/protocol.py` | `SupportsSessionFolders` |
| `src/vfs/storage/backends/database/backend.py`, `trash.py` | the five members; the delete by a life, built on `delete_rows`; the slice, built on the chunk body of `_purge`; `posture_below_open` and the two reads of expired roots for a named caller (decision 6); the stamp in `_restore_moved_entry` (decision 16) |
| `src/vfs/storage/backends/database/topology.py` | the stamp of a move across `/tmp` (decision 16) |
| `src/vfs/storage/backends/database/indexing.py`, `search.py` | decision 16: the chunk pass's rule, the term on the epoch build's read, on the scan side and in the pushdown of both ranked legs |
| `src/vfs/storage/backends/database/replays.py` | decision 18 |
| `src/vfs/kernel_store/sessions.py` | `live_lives` |
| `src/vfs/base.py` | the steps of `session` (decision 12), `_end_session_folders` appended to `_endings_by_name`, the two refusals by path, the hint on a result |
| `src/vfs/session.py`, `src/vfs/sync_session.py` | `temp_path` |
| `src/vfs/shell/host.py` | `TMPDIR`, and the hint's sentence on standard error |
| `src/vfs/__init__.py` | `session_temp_path` exported |

`vfs.session_folders` imports `vfs.paths`, `vfs.session_ids` and `vfs.results` alone. No statement of this part is in `vfs.base` or `vfs.session`, by rule 2 of the kernel store's rules (`documentation/maintainers/kernel-store.md:161`).

## Cost

Sessions are about 3,500 a day, requests about 14,000 a day, and verb calls about 150,000 a day (part 2, "Cost").

- **Per verb call, 150,000 a day: no statement.** A call through a handle adds one lookup in a memo of at most 8 entries. A miss inserts two spans into a copy of the caller's spans for the rungs asked, in memory. No verb reads the kernel's store for this part.
- **Per narrowed read, for every named caller:** the predicate's everyone leg carries the hole test for one sealed region, one bound value of two pieces, on the rows that leg returns (`ranges.py:122-143`). The cost is in proportion to the rows returned and never to the corpus. A caller that holds a grant at `/` is no longer whole, so its reads carry the range predicate where today they carry none: five spans, each one seek.
- **Per request, 14,000 a day:** one read of one row on the root storage, by its path, 14,000 point reads a day; the session's life comes from part 2's own read. A session just made, or a folder missing, adds the make and one `life_of`. A folder of another life adds one `life_of` before its delete and its slices; such a folder stands only after a call stopped beside a removal (decision 12). A read never waits on a writer on either engine.
- **Per session made, 3,500 a day:** one transaction of a read of the folder's path, at most one row on each side of the entries table, and one to three directory rows, and one more read of the store. The first ever also writes one posture row at an empty region. A folder of another life adds a read of the store, a delete and a slice, and stands only where a call stopped beside a removal (decision 12).
- **Rows standing:** one directory row for each session, about 1,280,000 at a year, and one for each owner that holds a session. That is about 12% more rows in the entry table than the deployment's 10,000,000 files and 1,000,000 directories. A directory has no body, so none of them is visited by an index pass. An owner's directory holds one child for each of its sessions; a service principal that owns every session of a deployment has one directory of that many children, which only the system authority lists, a page at a time.
- **Per file write beneath `/tmp`:** nothing added to the write. The next chunk pass visits the row once and stamps it; it splits nothing and writes no chunk row.
- **Per move or restore with `to` across `/tmp`:** one update of the rows it landed and, into `/tmp`, one delete of their chunk rows and one delete of their extracted out-edges, each cut by the membership budget as the move's own rewrite is; a move that stays on one side of `/tmp` adds nothing. The next pass visits each such row once.
- **Per index visit, 11,000,000 a day: none.** The epoch build's read leaves these rows out by the flag it already filters on, and by the term for `/tmp` on rows it already reads.
- **Per corpus, the destroy pass:** about 3,500 sessions pass their lifetime a day at a steady state. Beside part 2's own statements (its decision 13), each costs one read of its folder's row, a delete of its folder, at least one slice and a delete tried on its owner's directory, and a share of the one `live_lives` read of its round: about 10 statements on the storage and a share of one on the store, about 35,000 a day in all.
- **Per lock.** A slice holds the mount's serialization point for one transaction of at most 1,000 rows, and so does the delete before it for a folder of any size. The calls that wait behind the point are `delete`, `restore`, `move` and `destroy` on the root mount. A read, a search and a plain write do not take it. That is about 10,500 short holds a day, almost all inside the destroy pass. `make_session_folder` takes no point, and the reads of decisions 12 and 15 take no lock. On SQLite each of these is the file's one writer for one commit. No table lock is taken, and no read verb issues a statement.
- **The scan side grows with `/tmp`.** Files beneath `/tmp` are never encoded, so each stands among the rows a `grep` scans until its session ends. A named caller's `grep` reaches only its own folder's. A `grep` at `/` by the system authority meets all of them, 600 to 1,200 more a day by ruling 10's figure; what that does to the scan tier's count was not measured.

## Left as it is

- **`grep`, the file verbs, versions and the trash** work in a folder as anywhere.
- **The lifetime of a file in a folder** is its session's. No shorter retention is set for temporary files; a session deletes what it no longer wants, and the retention pass removes it.
- **What code running as the system authority does beneath `/tmp`.** It is the host's own act, and decision 12 puts a folder back.
- **A database that is one kernel's root and another kernel's mount.** The storage object each kernel holds is told separately, so the second kernel's callers are not sealed out of that database's `/tmp`. Sharing one database that way is the host's own act and is said in the docs.
- **Which served calls run through a session** is the served-request spec's. A served call given no session reaches nothing beneath `/tmp`, as ruling 9 says of a call over MCP.
- **What a session keeps on a mount under its `life`** is part 9's, and is ended from the marker (part 2's decision 14). A folder is found by its name and is ended by part 2's endings by name; the life it carries only tells the folder of the session that stands from one of an ended life, and no ending by life reads it.
- **`output/` and the saving of cut output** are part 4's. This part reserves no name inside a folder.
- **A kept answer of a removed session** stands until its own expiry. A keyed call through a handle of a session made again under the name, with the same key, within that window, is answered from it, as any call through that handle reaches the new folder (decision 13). The answer holds what the verb answered, paths and versions of the earlier life's folder. Reason: the owner of a kept answer is read from the authority, which carries the folder's path and no life (decision 18, part 2's decision 8), and `fs.remove_session` ends no kept answer.
- **The owner id's display** in a listing is part 2's. The segment is derived from it and stored nowhere.

## Tests

Each is written before the code and seen failing. The storage and kernel tests run on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; a node named "Postgres leg" runs there alone. No test reads a clock: statements, rows and calls are counted.

- `tests/test_session_folders.py::test_a_common_owner_id_is_its_own_segment`, `::test_an_id_a_segment_cannot_hold_is_escaped_and_reads_back`, `::test_an_escape_a_combining_mark_would_fold_takes_the_plain_form`, `::test_an_id_too_long_to_escape_is_a_digest`, `::test_no_two_of_seventy_thousand_hostile_ids_share_a_segment`, `::test_every_segment_passes_the_rule_for_a_session_id`, `::test_the_longest_folder_path_is_516_bytes`, `::test_the_segments_of_the_listed_ids_are_unchanged`, which holds the segment of each id the second probe lists as a literal string, so a change to the path rule that would move a folder fails it, `::test_session_temp_path_refuses_an_unlawful_id`.
- `tests/test_authority.py::test_an_authority_in_a_session_is_equal_only_to_one_in_the_same_folder`, `::test_in_session_refuses_a_path_that_is_not_a_folder`; `tests/lint/test_code_shape.py::test_only_the_kernel_calls_in_session`.
- `tests/storage/test_grants.py::test_a_sealed_region_admits_by_no_label_and_no_owner_floor`, `::test_sealing_cuts_a_grant_at_the_root_and_keeps_the_paths_beside_tmp`, `::test_a_joined_folder_is_held_beneath_at_every_rung_and_itself_at_read`, `::test_a_join_equals_the_union_of_its_spans`.
- `tests/base/test_session_folder_leak.py::test_no_op_reaches_another_sessions_folder`: the leak test. It writes a body with a secret word and a file with a secret name in four folders, then runs one case for every op of `ALL_OPS` at another session's folder, for a caller holding `/` through another session of the same owner, the same caller through no session, a caller with no grant through another session of its own, a session of another owner, and the anonymous caller. It asserts the kind of each answer against the table of decision 8, that no answer's text holds a secret of another folder, and that the folder's rows are unchanged after the walk. Each case is run twice, at a folder that stands and at one that never stood, and the kinds and the words of the two answers, with the path written out, are asserted equal. `locate` and `locate_edge` with `exists=True`, and an `rmedge` and an `mkedge` from `/docs/a.md` into the folder, are walked beside `ALL_OPS`. It fails when an op has no case. Postgres leg: the same node.
- `::test_a_grant_at_the_root_does_not_open_tmp`, `::test_the_owner_of_a_row_does_not_reach_it_through_another_session`, `::test_a_trash_path_of_another_folder_is_not_found`, `::test_a_label_everyone_holds_does_not_open_tmp`, which writes a row beneath `/tmp` with a label of `read` by hand and reads it as a named caller, `::test_the_system_authority_reads_every_folder`.
- `::test_a_member_added_reaches_the_folder_through_a_handle_made_for_the_new_people`, `::test_a_call_for_other_people_with_the_same_id_holds_another_folder`.
- `tests/base/test_session_folder.py::test_a_caller_with_no_grant_writes_and_reads_in_its_folder`, `::test_a_session_deletes_and_restores_inside_its_folder`, `::test_a_session_cannot_delete_move_or_chmod_its_folder_its_owners_directory_or_tmp`, `::test_a_session_cannot_destroy`, `::test_no_right_is_stored_at_or_beneath_tmp_by_any_caller`, `::test_a_refusal_beneath_tmp_names_the_callers_folder`, `::test_a_refusal_through_no_session_says_so`, `::test_the_hint_is_the_same_whether_or_not_the_path_stands`, `::test_a_mounts_own_tmp_is_an_ordinary_directory`, `::test_a_named_callers_retention_on_an_open_root_runs_after_the_first_session`, rows destroyed counted before and after the first session, `::test_a_named_callers_retention_leaves_a_sessions_expired_trash_and_the_systems_takes_it`, with a retention of 0 days, rows destroyed and rows left in the trash counted.
- `tests/base/test_mount_admin.py::test_no_storage_is_mounted_at_or_beneath_tmp`; `tests/storage/test_protocol.py::test_a_root_without_the_protocol_has_no_temp_path`.
- `tests/base/test_session_make.py::test_a_session_that_is_there_costs_one_read_of_its_folder_beside_part_2s_read`, statements counted; `::test_a_first_call_makes_tmp_the_owners_directory_and_the_folder_in_one_transaction_and_the_folder_carries_the_life`; `::test_a_folder_that_is_missing_is_made_again`; `::test_a_session_removed_while_its_folder_is_made_is_made_once_more_and_then_refused`, driven through a seam between the row and the folder.
- The test of the race of decision 12, `tests/base/test_session_make.py::test_a_folder_made_after_its_sessions_ending_is_ended_by_its_maker_and_no_session_made_later_finds_it`: driven through a seam after step 1, a call finds the session, the removal closes the row, ends the folder and frees the name, an old handle's write is refused, the call makes the folder, an old handle writes two files into it and deletes one, and the call's read after the make ends the folder by its life; the name is then made again, and the new session reads, lists and restores nothing of either file. Each step's statements are counted, and the store's rows are read at each step.
- `::test_a_folder_of_another_life_is_ended_before_a_handle_is_returned`, the same seam with the call stopped before its read after the make, then the name made again; `::test_a_folder_is_made_only_where_no_row_stands_at_or_beneath_its_path`; `::test_two_calls_that_find_a_folder_of_another_life_end_it_once_and_make_one`; `::test_a_call_held_after_open_session_never_ends_the_folder_of_the_life_that_stands`: the call is held between `open_session` and step 1 while the name is removed and made again and a file is written through the new handle, and the file is counted standing after the call returns; `::test_eight_first_calls_of_one_session_at_once_make_one_folder_and_tmp_once`, rows and the posture rows counted, Postgres leg the same node.
- `tests/base/test_session_management.py::test_a_removed_session_leaves_no_row_at_or_beneath_its_folder_live_or_deleted`, `::test_a_handle_of_a_removed_session_is_not_found_and_sends_no_statement_to_the_store`, `::test_a_name_made_again_has_an_empty_folder_and_nothing_to_restore`, `::test_a_removal_whose_folder_cannot_be_ended_is_answered_as_not_ended_and_frees_nothing`, `::test_an_ending_leaves_the_folder_of_the_life_that_stands`, the ending held past the grace while the pass frees the name and the name is made again.
- `::test_the_ending_of_folders_is_in_the_kernels_endings_by_name_only_where_the_root_is_a_keeper`; `::test_the_ending_reads_every_folder_before_the_lives_and_sends_one_read_of_the_store_a_round`, the order of the calls recorded and the statements counted; `::test_an_ending_answers_the_names_it_could_not_end_and_raises_only_when_it_ended_none`; `::test_an_ending_runs_a_name_twice_when_a_folder_is_made_after_its_delete`; `::test_a_storage_that_cannot_be_reached_stops_the_ending_and_answers_the_names_left`; `::test_a_session_renewed_before_the_expiry_closes_it_keeps_its_folder`; `::test_an_owners_directory_goes_with_its_last_folder_and_not_before`; `::test_the_ending_of_a_folder_run_twice_ends_once`.
- `tests/base/test_session_folder.py::test_a_verb_run_in_a_task_with_an_empty_context_still_holds_its_folder`, and `::test_a_call_inside_another_sessions_label_holds_no_folder_of_it`: the right rides on the authority and on no context variable.
- `tests/storage/database/test_session_folder_purge.py::test_a_slice_removes_at_most_its_limit_deepest_first`, `::test_a_folder_of_ten_thousand_files_is_purged_in_the_slices_the_limit_cuts`, marked `slow`, statements counted; `::test_a_purge_takes_what_the_session_deleted_itself`; `::test_a_purge_leaves_a_live_row`; `::test_a_slice_removes_nothing_while_a_live_folder_stands_at_its_path`; `::test_a_delete_by_a_life_leaves_a_folder_of_another_life`. Postgres leg: `::test_a_make_while_a_slice_runs_writes_nothing_and_a_delete_in_the_folder_waits_for_the_slice`, seen in `pg_locks`; `::test_a_read_a_search_and_an_edit_return_while_a_slice_is_open`, by the system authority, a named caller and the anonymous caller, seen in `pg_locks`.
- `tests/storage/database/test_session_folder_index.py::test_a_chunk_pass_stamps_a_file_beneath_tmp_and_makes_no_chunk`, `::test_a_rebuild_reads_no_row_beneath_tmp`, rows counted; `::test_no_search_returns_a_file_beneath_tmp_before_or_after_a_pass_to_any_caller`, the second leak test; `::test_a_file_moved_into_a_folder_is_in_no_build_and_returned_by_no_search` and `::test_a_file_moved_out_of_a_folder_is_indexed_by_the_next_pass`, each also by a restore with `to`, flags, chunk rows, vectors, lexical documents and extracted out-edges counted before and after the next pass, Postgres leg the same nodes; `::test_grep_finds_a_sessions_own_text`.
- `tests/storage/test_request_keys.py::test_a_keyed_resend_through_another_session_is_not_given_the_first_sessions_answer`, the third leak test. `tests/storage/database/test_replays.py::test_a_request_id_is_the_digest_of_its_owner_and_key`, unchanged, with its pinned digests, holds that a call through no session keeps its request id; `::test_a_request_id_through_a_session_differs_from_the_same_call_through_none_and_through_another_session` holds that the folder enters the digest.
- `tests/shell/test_host.py::test_a_line_through_a_session_finds_its_folder_in_tmpdir`, `::test_a_line_with_no_session_has_no_tmpdir`; `tests/shell/test_refusal_words.py::test_a_line_that_names_another_folder_is_told_its_own`.
- `tests/storage/database/test_rights.py::test_a_cached_resolution_is_sealed_and_joins_without_a_statement`, statements counted over 100 calls of one handle; `::test_the_memo_holds_eight_folders`.
- `tests/test_sync.py`: the twin of `temp_path`. `tests/test_package.py`: `session_temp_path` exported.

## Scope

In: the files of decision 20, and the tests above.

Out:

- The saving of cut output, the name `output/`, and what a line with no session is told: part 4.
- The version a session was shown for a file in its folder: part 5.
- A session's shell directory and variables from one line to the next: part 6. This part sets `TMPDIR` on each line from the authority.
- What a fork does with a folder: part 8. A fork is a new session with a new folder path; whether it starts with a copy is ruled there.
- A storage mounted at `/tmp`: a later spec may open it (ruling 13).
- A retention for temporary files shorter than their session.

## What the docs must say

- **The docstring of `fs.session`:** the folder stands when the call returns; the call reads one row of the root storage and the session's life; what is raised when the folder cannot be made.
- **The docstring of `AsyncSession.temp_path`:** the path, that reading it does no I/O, that only calls through this handle reach it, that nothing in it is searched, and that it ends with the session.
- **The docstring of `Rights`:** `sealed`, and that `holes` is still empty at rest. **Of `Authority`:** `session_folder` and its door.
- **The shell's page:** `TMPDIR`, and that a line with no session has none.
- **A Maintainers page on sessions,** or a section of the kernel store's page: `/tmp` is the kernel's, the rule of decision 6 and its one exception, why a folder carries its session's life and is ended while the session's row is closing (decisions 12 and 15), the one case decision 12 leaves, and the case under Left as it is of one database under two kernels.
- **The glossary:** "the folder of a session".

## Earlier decisions this reverses

- **The source's decision 1,** `/tmp` held at `none` and a grant for each folder, and **decision 4,** the grant made with the folder: ruling 9. No grant is stored; the posture row stays, as one of two locks on the label.
- **The source's decision 2,** a host may mount a storage at `/tmp`: ruling 13.
- **The source's decision 4,** the folder made at first need: decision 12 makes it with the session.
- **The source's decision 7,** in form: the folder is deleted and purged in slices by a member of the keeper, not by `destroy`, and no grant is removed.
- **The source's decision 9,** a file there is indexed with its storage: ruling 10. Its other half, versioned and trashed as any file, stands.
- **The memo's sixth point,** the refusal answers as for a path that is not there: kept in the kind, and the words now name the caller's folder (decision 11).
- **This part as committed at `c4764840`:** decision 12's step 4 ended a folder of another life by the life `open_session` answered, with no read of the store after the folder; decision 16 judged `/tmp` only when a row was chunked and on the scan side; decision 6's posture row refused a named caller's retention pass; `purge_session_folder` answered one `bool`. By the review of that commit.
- **This part as committed at `80e2a5fc`:** a look after the step of part 2 that freed a name, with `_settle_session_folders` and `live_scopes`; a folder that carries no life; a folder ended by its path from `fs.session`; a folder made over the deleted rows of an ended one; and an ending that raised at its first failure and answered nothing. Decisions 5, 12, 14 and 15, by part 2 as committed at `cfe2baa1`.

## Not checked

- The prototype stood in for the design in two places: the folder rode in a context variable of the probe, not in a field of the authority, and the sealed region was given to the judgement through the existing `holes` field with the owner sets cut by hand. `Rights.sealed`, `sealed_at`, `with_folder` and the memo are not written.
- The engine run was Postgres 16 alone, of the versions 15 to 19 the deployment names. On Postgres a `search` scoped to another session's folder answered `vfs.not_found` with a warning of kind `vfs.unavailable`, "no embedding provider is configured; the lexical leg alone answered", given alike whether the folder stood (run by the review).
- No plan of the narrowed read with a standing hole term was read on a large table, and the time of a join for a caller holding thousands of spans was not measured.
- The stamp of decision 16 was run as one transaction sent after the verb committed, and not inside the verb's; the chunk pass's rule and the scan side's term were patches of the probe's process, and the term on the epoch build and on the pushdown of both ranked legs was run by the review on both engines, and the term on the partial pass's scans was not run. A move of a directory with many rows into `/tmp` was not run; the fourth probe moved and restored one file each way.
- The fix of decision 6 was run as patches of the fifth probe's process, with the system authority's `set_posture` standing in for the row `make_session_folder` writes; the orphan phases of the retention pass (`retention.py:133`) were not run with a session's rows.
- The delete and the purge of a folder were not run. `_purge`'s chunk body was read and not called with a path range, and the interleaving of a purge with a restore by the system authority was not run.
- The order of decision 12 and the ending of decision 15 were walked as a model in the third probe, each step atomic, and were not run against the storage or the store. The model has one name, one folder path, one removal, two lives and one old handle; it does not model the owner's directory, the expiry's rounds, part 2's grace, or a second removal. Its second `open_session` finds the life that stands, or makes the second life when the name is free.
- The statements of `session_folder_life`, `make_session_folder`, `delete_session_folder` and the slice's check were not run on either engine. That the loser of two makes at one path is run again and reads the winner's folder was read from `rows.py:410` and `:483` and not run.
- Whether `stat` shows `external_id` was not run; the column and the field were read at `rows.py:420` and `src/vfs/models/entry.py:127`, and no other reader of the column in `src/` was searched for beyond `topology.py`, which never copies it.
- `make_session_folder` writing a posture row at an empty region, and two first calls making one owner's directory at once, were not run.
- Whether any cache or table in `src/` is keyed by a whole `Authority`, which decision 4 makes differ by session, was not searched beyond the replay's owner.
- How `_call_storage` classifies a failure of a member that is not a verb, and where a shell program takes the words it prints for an error, were not read; decisions 5 and 11 name the behaviour and the tests hold it.
- `documentation/maintainers/kernel-store.md` was read at its rules alone (`:158-167`).
- The served-request spec and spec 2's branch were not read again for this part. Part 6 was read at its decision 15, and part 9, as amended at `6962d07c`, at its decisions 4 to 7; neither was read whole, and nothing here rests on them.

## One line

A session's folder is `/tmp/<owner's segment>/<id>` in the root storage, made by `fs.session`, reached only by calls that carry its path on their authority while every stored right stops at `/tmp`, kept out of every index and search, named in the refusal of any other path beneath `/tmp`, carrying its session's life so that no later session of the name takes it, and deleted and purged in slices while its session's row is closing.
