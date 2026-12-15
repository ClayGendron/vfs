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
from vfs import AsyncSessionAudience, AudienceChange, SessionAudience
```

::: vfs.AsyncSessionAudience

::: vfs.SessionAudience

::: vfs.AudienceChange

## A Listing

Only the system authority lists sessions. `fs.sessions()` returns one page, and each row of it is a `SessionInfo`.

```python
from vfs import SessionInfo, SessionPage
```

::: vfs.SessionPage

::: vfs.SessionInfo

## What a Handle Holds

A handle holds a `SessionRef`: the session's owner id and id, and the people and the actor of the `fs.session` call that made it. `fs.session` builds it. A host reads it and never makes one.

```python
from vfs import SessionRef
```

::: vfs.SessionRef
