# Sessions and Turns

A [session](../glossary.md#session) is VFS's side of one conversation, stored under its [owner id](../glossary.md#owner-id) and its id. A [turn](../glossary.md#turn) divides a session's work into parts, one for each message from the user. This page lists every name, argument, value and refusal of sessions and turns. [Keep a Session for Each Conversation](../../how-to/keep-a-session-for-each-conversation.md) shows them in use.

> **Everything on this page is built,** except where a line says it is planned. What is planned is a session's jobs, which [Jobs and Interrupts](jobs-and-interrupts.md) describes. [Sessions](../python-api/sessions.md) in the Python API lists the same calls from their docstrings.

Every call is on both the asynchronous and the synchronous file system, with the same arguments. The examples are written for the asynchronous one.

## Ask for a Session

```python
await fs.session(
    id=None,
    *,
    authority=None,
    principal=None,
    audience=None,
    actor=None,
    write_guard=True,
)
```

| Argument | Default | Meaning |
|---|---|---|
| `id` | VFS makes one | The session's name. Two owners that use one id have two sessions. |
| `principal` | None | The id of the one person the session is for |
| `audience` | None | A list of 1 to 64 principal ids, for a session several people share |
| `actor` | The principal itself | The id of the program making the calls. Required for several people. |
| `authority` | The file system's default authority | An `Authority` built elsewhere, given in place of the three above |
| `write_guard` | `True` | `True` refuses a change to a file that changed since the session was shown it. `False` does not. |

It returns a handle, an `AsyncSession` or a `Session`. It is the same call on a conversation's first message and on every later one: it finds the session or makes it. The call reads VFS's records once and writes only when it makes the session. There is nothing to close.

| On the handle | Meaning |
|---|---|
| `session.id` | The id, as given or as made |
| `session.owner_id` | The owner id the session is stored under |
| `session.authority` | The authority every call is made as |
| `session.audience` | The people the session is for, and the calls that change them |
| `session.write_guard` | As given. It is stored nowhere, so pass it each time. |
| `session.turn` | The `Turn` the handle is in, or `None` before one is started |
| `session.parent` | A `SessionParent` on every handle of a fork, and `None` otherwise |
| `session.temp_path` | The [session folder](../glossary.md#session-folder), `/tmp/<owner>/<id>` |
| Every verb, `cli` and `exec` | The file system's call, with the authority filled in |

`delete` on a handle is the file verb. It removes a path, never the session.

A handle is one request's. A verb through a handle is not a use of the session, so a process that keeps one handle for longer than `session_lifetime` calls `fs.session` again.

### The Id

An id is anything one segment of a VFS path may hold, written as a path keeps it: not empty, no `/`, no control character, none of the format characters a path refuses, nothing that normalisation would change, and at most 255 bytes in UTF-8. It may not be `.`, `..`, `.vfs` or `.agents`. It is kept exactly as given and compared byte for byte, so `Conv_1` and `conv_1` are two sessions. It must be a `str`, so an integer or a `UUID` is refused. An id VFS makes is one no caller can guess. A turn id is held to the same rule.

### The Owner

**A session is its owner id and its id.** The owner is one principal, an [audience](../glossary.md#audience), or the system authority. The actor is no part of the owner, so two programs acting for Ann reach the same session of hers.

- A session for Ada and a session for Grace have two owners, and each may use the id `thread-7`.
- A caller reaches no session of another owner. It is not refused the id: it gets a session of its own.
- **An anonymous caller owns no session.** Asking for one raises an error. Give each caller a principal of its own.
- A session stores no right. Every call is checked against the handle's authority at the time of the call.

### The Audience

The application passes the people of a request, and VFS keeps the audience: the set of exactly those people. `audience=["ann", "bob"]` finds the audience of Ann and Bob or makes it. `audience=["ann"]` and `principal="ann"` name the same session. **A call that names other people reaches another session,** and is never refused.

When someone joins or leaves a shared conversation, change the audience and then name the new people in the next `fs.session` call:

```python
await session.audience.add_member("cy")
await session.audience.remove_member("bob")
await session.audience.set_members(["ann", "cy"])
```

| On `session.audience` | Meaning |
|---|---|
| `id` | The audience's id, which is the session's owner id |
| `members` | The people the handle was made for, sorted |
| `add_member`, `remove_member`, `set_members` | Change the members. Each returns an `AudienceChange`. |

A member added can read what every session of the audience holds. An audience keeps 1 to 64 members. The three calls are refused, as `vfs.invalid`, on a session of one principal or of the system authority, which has no audience to change. To give new people a session without what the old ones were shown, use [`fork`](#fork).

### The Session Folder

Where the root storage keeps them, a session has a folder of its own at `session.temp_path`, which stands when `fs.session` returns. A call through the handle reads and writes there with no grant, and a shell line run through it finds the path in `TMPDIR`. No other session, no call made through no session and no grant reaches it; only the system authority does. Nothing in it is returned by a search. It is removed for good with the session.

## What a Session Remembers

A session keeps a [stamp](../glossary.md#stamp) for each file it has been shown. A stamp records which file it was and at which version.

| Call through a session | What it stamps |
|---|---|
| `read` | Every file it returns |
| `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse` | Nothing |
| A change the session makes | The file as the change left it |

When the caller states no precondition of its own, the session fills one in.

| Call | The session holds a stamp of the file | It holds none, or `write_guard=False` |
|---|---|---|
| `write` of one path, `edit`, `delete`, `chmod` | Sent with the vid it was shown | Sent as written |
| `move`, and `move` or `copy` with `replace=True` onto a file | Held to the stamp of each file it moves or replaces | Sent as written |
| `write(append=True)`, `copy`, `mkdir`, `restore` | No precondition | No precondition |

**Only a read of the file gives a session its version.** Listing a directory is not enough. A file the session was never shown is changed as written.

Every stamp is written a moment after its call returns, so a call costs the same with a session as without one. `fs.close()` writes whatever is waiting. A stamp lost before it was written never causes a refusal: the file is then changed as written, as one the session never read. **A program that ends after each request should close the file system before it ends.**

### The Refusal

| Kind | When | What an agent reads |
|---|---|---|
| `vfs.conflict.changed` | The file is no longer the one the session was shown | `Changed since it was read: This file changed after it was last read in this conversation, so nothing was changed. Read it again, then make the change.` |

Nothing was changed. One read of the path clears the refusal. It does not carry the file's current version, because an agent handed one would send it straight back and write over a file it has not read. A program that does not know the kind reads it as `vfs.conflict`.

## Turns

```python
await session.start_turn(id) -> Turn
await session.turns(*, after=None, limit=None) -> TurnPage
```

`start_turn` puts the handle in the turn `id`, and stores the turn first when the session has none of that id. Everything done through that handle afterwards is recorded under the turn.

- **The id is required, and VFS makes none.** It is the id of the user's message being answered.
- **Starting a turn the session already has carries it on.** A turn often spans several requests, and each of them starts the same id as the first thing done with its handle.
- The turn is on the handle. Two handles of one session may be in two turns, and the store holds no "current turn".
- A call made through a handle that started no turn is filed under number 0, outside every turn.

A `Turn` has an `id`, a `number` and a `started_at`. `turns` returns one page of a session's turns, oldest first, 100 to a page. A `TurnPage` has `rows` and `next_after`, which is the `after` of the next page.

## Rewind

```python
await session.rewind(
    *, before_turn, files=False, preview=False
) -> Rewind
```

| Argument | Meaning |
|---|---|
| `before_turn` | A turn id. That turn and every later one are removed. |
| `files` | Also put back the files the session changed in those turns |
| `preview` | With `files=True`, return the report and change nothing |

A rewind makes the session remember what it remembered before that turn.

- A file read in a kept turn and again in a removed one is still read.
- A file read in a kept turn and changed in a removed one is remembered as it was read, so the session's next change to it is refused until it is read again.
- The shell is where it was when the last kept turn ended.
- What was filed outside every turn is kept.
- A handle left in a removed turn still reads. Its changes are refused, as `vfs.not_found`, until it starts a turn.
- **Without `files=True` it changes no file.**
- **It cannot be undone.** Fork first to keep the old line of the conversation.

A `Rewind` has `before_turn`, `turns` (how many were removed), `stamps` (how many stamps went with them), `files` and `edges`. Cancelling the waiting jobs of the removed turns is planned, with jobs.

### The Record a Rewind Reads

Every change made through a session is recorded on the mount it was made on, in the change's own transaction, so a change and its record cannot part. The record says what was done and what the entry was before. A change through a session is refused, as `vfs.not_found`, once the session is no longer stored, including when it was removed while the change ran. A mount whose storage keeps no such record refuses a session's changes as `vfs.unsupported`.

A change made without a session is not recorded, so a rewind cannot put it back.

### Putting Files Back

With `files=True`, the files the session changed in the removed turns are put back first, and then the session's memory is rewound. [Rewind a Conversation and Put Its Files Back](../../how-to/rewind-a-conversation-and-put-its-files-back.md) shows it in use.

| In the removed turns the session | The rewind |
|---|---|
| Wrote, edited, appended to or changed the mode of a file | Writes its earlier content, type and mode, once, as a new version |
| Made a file or a directory | Deletes it, to the trash |
| Deleted a file or a directory | Restores it |
| Moved a file or a directory | Moves it back |
| Restored a file or a directory | Deletes it again, a directory with everything it brought back |
| Restored one entry out of a directory it had deleted in these turns | Puts it back with that directory, live |

- **A file is put back only if nobody else has changed it since** the session's last change to it.
- **It is all or nothing.** One entry that cannot be put back is a block. A block on any mount stops every entry and leaves the session's memory as it was. The rewind raises with a report of every block, and has changed nothing.
- **A race is undone.** If another caller changes an entry after the plan was made, the step on it is refused. The rewind then undoes every step it had sent, newest first, and raises. The files stand as the session left them, each at a later version. One case is not undone: when a second rewind of the same session removed the turn meanwhile, that rewind finished the work, and the first raises `vfs.not_found` and undoes nothing.
- **An entry the undo could not return is named `left`.** That needs another caller to change an entry twice inside one rewind. The entry stands as the rewind put it, and the report says so.
- **An entry an earlier try put back is named `left` when the next try is blocked.** A rewind stopped by a crash or a cancel has put some entries back already. When the same call is made again and meets a block, it changes nothing more, and its report names each of those entries beside the blocks.
- Nothing is destroyed. Replaced content is kept as a version, and a removed file goes to the trash.
- The policies are asked before anything changes. Each batch the rewind will send is shown to them as the [step](../glossary.md#step) of its own verb: a `WriteStep`, a `DeleteStep`, a `RestoreStep` or a `MoveStep`. One denial changes nothing. The steps are not shown again as they are sent. A write is shown with the content it puts back, and content that cannot be read stops the rewind before any policy is asked.
- A rewind stopped by a crash or a cancel is finished by the same call made again. No job holds a rewind.
- A put-back file's stamp of a kept turn is moved to its new version, so the session's next change to it goes through.

`Rewind.files` is a `Rows[Change]`, as a batch write returns, with `ops` of `("rewind",)`. It has one row for each entry, in the order the rewind works, with a `status`:

| The entry ends | `status` |
|---|---|
| In the trash | `deleted` |
| Live at a path it was not live at before: brought back, or moved back | `created` |
| Live where it was, with its earlier content | `updated` |
| As it already was | `unchanged` |

Its `errors` hold one entry for each block, and `data["vfs.rewind"]["reason"]` says why:

| `reason` | Kind | Meaning |
|---|---|---|
| `changed` | `vfs.conflict` | Another caller changed it after the session's last change, or an earlier rewind did not finish |
| `not_there` | `vfs.not_found` | Nothing is where the session left it |
| `gone` | `vfs.not_found` | It was destroyed for good, or the caller may no longer list it |
| `path_taken` | `vfs.exists` | Its earlier path holds something the session did not put there |
| `no_parent` | `vfs.not_found` | The directory it goes back into is gone |
| `name_too_long` | `vfs.invalid` | The name it would be set aside under is too long |
| `not_empty` | `vfs.not_empty` | A directory the session made or brought back holds entries of others |
| `left` | `vfs.conflict` | The rewind, or an earlier try of it, stopped part way and this entry stands as it put it |
| A missing right | As the verb gives it | The caller may not make the change the rewind needs |

With `preview=True` the same report is returned and nothing is changed: its rows say what would be put back, its errors are the blocks, and `turns` and `stamps` are 0. A preview with blocks has no rows, and does not raise.

`Rewind.edges` counts the edge changes of the removed turns. **Edges are not put back.** Neither are rights, anything outside VFS, or a file that has been destroyed for good.

## Fork

```python
await session.fork(
    id=None,
    *,
    before_turn=None,
    authority=None,
    principal=None,
    audience=None,
    actor=None,
)
```

It makes a new session and returns a handle to it. `before_turn` names a turn, as for a rewind, and the fork gets the turns before it. With no `before_turn`, it gets every turn. A copied turn keeps its id and its number.

`principal`, `audience`, `actor` and `authority` name the fork's people, as `fs.session` takes them. With none of them the fork is for the handle's own people. The new people must share at least one person with the session's, and a session of the system authority is forked only to the system authority.

| The new people | The fork is given |
|---|---|
| Were all in the session | The turns, what those turns were shown, and where their shell stood |
| Include anyone who was not | The turns alone. It remembers nothing it was not shown itself, and its shell starts as a new session's does. |

| A fork shares | A fork leaves behind |
|---|---|
| Every file | The session folder: the fork gets an empty one of its own |
| | The record of what the session changed |
| | Jobs waiting for an answer, when jobs are built |

**A fork shares the files.** A change through either session is seen by the other, whose next change to that file is refused until its agent reads it again. A fork may keep the session's id when its people differ, and is refused the same id for the same people. Removing the parent changes nothing in the fork. A rewind of a fork puts back only what the fork changed, and a rewind of the parent to before a copied turn leaves the fork's copy as it is.

Every handle of a fork has `session.parent`, a `SessionParent` with the parent's `owner_id` and `id`, and the `before_turn` and its number when the fork was cut.

## The Shell

A session keeps two things of its shell from one line to the next: the working directory and the exported variables. Each line is a new bash process started where the last line ended. A variable that was not exported, a function, an option, an alias and the history are gone when the line ends.

`session.cli(line, *, cwd=None, stdin=b"", limits=None)` starts in the session's own directory when `cwd` is `None`. A `cwd` starts that one line elsewhere, and moves the session only when the line leaves it by a `cd`.

| A line | What the session keeps of it |
|---|---|
| Ran to its end | Its directory and its exported variables |
| Did not parse, or was ended by a budget, the deadline or a cancel | Nothing: the next line starts where the one before did |
| Exported more than 32,768 bytes of variables | Its directory alone, with one warning of kind `vfs.budget_exhausted.truncated` |
| Ran in a turn | Its state, kept for that turn, so a rewind puts the shell where the last kept turn left it |

A line run through a session returns at most 32,768 characters of what it printed. A stream past its share keeps its first whole lines and one marker line, and the whole stream is saved in the session folder, under `output/`, as `<name>.stdout.txt` or `<name>.stderr.txt`. The marker names the whole path. The file lives as long as the session, and only the session reaches it. [The Shell](../shell.md) has the result in full.

A line run with `fs.cli(...)` and no session is not held to any stamp, keeps no state, and saves nothing. Through a session, a `cat` leaves the version it showed, and a redirect, an `mv` or an `rm` is held to it. A `>>` is an append and is never held.

## List and Remove Sessions

```python
await fs.sessions(
    *, owner=None, subject=None, after=None, limit=None,
    authority=None,
) -> SessionPage
await fs.remove_session(owner, id, *, authority=None) -> bool
```

**Only the system authority calls these two.** Any other caller is refused before anything is read.

`fs.sessions` lists the stored sessions, 100 to a page, in the order they were made. `owner` keeps one owner's sessions. `subject` keeps one person's: the sessions the person owns alone, and those of every audience the person is in now. Each row is a `SessionInfo` with `owner_id`, `id`, `actor`, `members`, `created_at`, `last_used_at`, `expires_at` and `parent`.

`fs.remove_session` removes a session for good and returns whether one was there. Its turns, its stamps, its record of changes on every mount and its folder are removed, with no trash. Its forks and the files it changed outside its folder are untouched. An audience ends with its last session.

A session expires `session_lifetime` after its last use, which is its last `fs.session` call. The default is one year, and `VirtualFileSystem(session_lifetime=...)` sets another. The lifetime is a floor: an expired session is removed by the next `fs.destroy()`, so a host that never calls `fs.destroy()` keeps every session.

## Refusals

`fs.session`, `start_turn`, `turns`, `rewind`, `fork`, the audience's calls, `fs.sessions` and `fs.remove_session` manage VFS's own records. They return plain values, and raise an error that carries a result.

| When | Kind |
|---|---|
| A session id or a turn id that breaks the rule for ids | `vfs.invalid` |
| An anonymous caller asks for a session | `vfs.invalid` |
| Two of `principal`, `audience` and `authority` together, or several people with no `actor` | `vfs.invalid` |
| `preview=True` without `files=True` | `vfs.invalid` |
| A fork to people who share nobody with the session, or onto its own name | `vfs.invalid` |
| `rewind` or `fork` names a turn the session does not have | `vfs.not_found` |
| `start_turn`, `rewind` or `fork` on a session that is no longer stored | `vfs.not_found` |
| A change through a handle whose turn a rewind removed, or whose session was removed | `vfs.not_found` |
| A fork to an id its new owner already uses | `vfs.exists` |
| A fork of a session whose people changed after the handle was made, or that was rewound while it was forked | `vfs.conflict` |
| A rewind with files that meets a block | The kind of its first block |
| A session being made or removed by another call, or a store that cannot be reached | `vfs.unavailable`, which may be sent again |
| `fs.sessions` or `fs.remove_session` by any caller but the system authority | `vfs.permission_denied` |

## Limits

| What | Value |
|---|---|
| A session id, and a turn id | One segment of a path, at most 255 bytes, not `.`, `..`, `.vfs` or `.agents` |
| An audience | 1 to 64 people |
| `session_lifetime` | One year after the last `fs.session` call. A floor, applied by `fs.destroy()`. |
| What one session remembers | 16 MiB of stamps, about 53,000 files at paths of 57 bytes. The earliest turns are forgotten first. |
| The exported variables a session keeps | 32,768 bytes |
| What one line through a session returns | 32,768 characters. The rest is saved in the session folder. |
| A page of `fs.sessions`, and of `turns` | 100 |

Forgetting a stamp never causes a refusal. A forgotten file is changed as written, as one the session never read.

A file system whose root storage is in memory keeps its sessions in memory, even when a database is mounted beneath the root. To keep sessions across processes and restarts, give the root a database when you create the file system. On SQLite the sessions are kept in that same file.

## Mapping a Chat Stack

| Stack | Session id | Turn id |
|---|---|---|
| Vercel AI SDK | The chat `id` | The id of the last user message in `messages` |
| AG-UI | `threadId` | The id of the last user message in `messages`, and never `runId` |
| LangGraph | `thread_id` | An id your application gives the run and keeps with its checkpoint |
| Your own loop | The conversation's id | The user message's id |

**Every request starts its message's turn,** as the first thing done with its handle. Any number of starts make one turn. An edit or a regenerate is one `rewind`, to before the first message the client threw away, and then one `start_turn`. A branch into a new conversation is one `fork`. VFS never infers either from the messages.

## Choices Made

| Choice | Decided |
|---|---|
| An anonymous caller | Owns no session |
| A changed set of people | Is another audience, and so another session. A fork carries a session over to it. |
| The characters of an id | Anything one segment of a path may hold |
| A bare shell line | Is not held to any stamp, so `fs.cli("rm /f")` lands. Only a session is guarded. |
| A file the session never read | Is changed as written |
| An append to a file the session has read | Is never held to a stamp |
| A public call that writes waiting stamps | None. Closing the file system does it. |
| Shell history between lines | Not kept |
| Undo of a rewind | None. Fork first. |
| A rewind and the policies | Each batch is shown as its own verb's step, all before the first change |
| A session's own policies | Planned, and not built |

The full designs are in `agents/`, in the work directory for a stored session.
