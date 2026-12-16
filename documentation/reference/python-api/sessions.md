# Sessions

A session is vfs's side of one conversation. `fs.session(id, principal=...)` finds it or makes it, and returns a handle. The handle has every call the file system has, made as the people the session is for. `AsyncSession` has calls you `await`, and `Session` has the same calls as plain ones. There is nothing to open and nothing to close.

```python
from vfs import AsyncSession, Session
```

::: vfs.AsyncSession

::: vfs.Session

## The Audience

A session is for one principal, for several, or for the system. `session.audience` holds the people a handle was made for, and the three calls that add or remove a member of a session of several people.

```python
from vfs import (
    AsyncSessionAudience,
    AudienceChange,
    SessionAudience,
)
```

::: vfs.AsyncSessionAudience

::: vfs.SessionAudience

::: vfs.AudienceChange

## The Folder of a Session

Where the root storage keeps session folders, each session has a folder of its own under `/tmp`, reached only through that session. `session.temp_path` is its path. `session_temp_path` gives the same path from a row of a listing, for a host that lists sessions as the system authority.

```python
from vfs import session_temp_path
```

::: vfs.session_temp_path

## A Listing

Only the system authority lists sessions. `fs.sessions()` returns one page, and each row of it is a `SessionInfo`.

```python
from vfs import SessionInfo, SessionPage
```

::: vfs.SessionPage

::: vfs.SessionInfo

## A Turn

A turn is one message of the conversation and the work done in answer to it, over one request or several: the application gives its id, and vfs gives its number. `session.start_turn(id)` returns a `Turn`, and `session.turns()` returns one page of them, oldest first.

```python
from vfs import Turn, TurnPage
```

::: vfs.Turn

::: vfs.TurnPage

## What a Rewind Removed

`session.rewind(before_turn=id)` removes the turn of that id and every later one, with what the session was shown in them, and changes no file. With `files=True` it first puts back every file the session changed in those turns, all or nothing: one file another caller changed since stops it, and it then changes nothing and raises an error whose result names each such file. With `preview=True` as well it reports what it would put back and changes nothing. It returns a `Rewind`: the id it cut at, the counts of what it removed, and with files a `Rows[Change]` of what was put back. [Rewind a Conversation and Put Its Files Back](../../how-to/rewind-a-conversation-and-put-its-files-back.md) shows it in use.

```python
from vfs import Rewind
```

::: vfs.Rewind

## Where a Fork Came From

`session.fork(id)` makes a new session that holds the turns of this one, and `session.fork(id, before_turn=turn_id)` holds only the turns before that one. `session.parent` on every handle of the fork, and `parent` on its row of `fs.sessions()`, is a `SessionParent`: the session it was forked from and the cut. It is `None` for a session that is no fork.

```python
from vfs import SessionParent
```

::: vfs.SessionParent

## What a Handle Holds

A handle holds a `SessionRef`: the session's owner id and id, and the people and the actor of the `fs.session` call that made it. `fs.session` builds it. A host reads it and never makes one.

```python
from vfs import SessionRef
```

::: vfs.SessionRef

## What a Tool Context Sees

When a tool is called through a session, `ctx.session` carries a `SessionLabel`: the session's `owner_id`, its `id`, and the `turn_id` and `turn_number` active when the call began (`None` and `0` outside a turn). Outside a session, `ctx.session` is `None`.

```python
from vfs import SessionLabel
```

::: vfs.SessionLabel
