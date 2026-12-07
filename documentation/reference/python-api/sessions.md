# Sessions

A session is vfs's side of one conversation. `fs.session(authority, id)` returns a handle to it, and the handle has every call the file system has, made as that authority. `AsyncSession` has calls you `await`, and `Session` has the same calls as plain ones. There is nothing to open and nothing to close.

```python
from vfs import AsyncSession, Session
```

::: vfs.AsyncSession

::: vfs.Session
