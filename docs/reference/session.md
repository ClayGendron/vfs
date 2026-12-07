<!--
DIÁTAXIS TYPE: Reference (information-oriented)
THE RULE: Austere, neutral, complete. Describe the machinery; do not instruct
or explain. Structure MIRRORS the code. Accuracy is the whole job.
-->

# `AsyncSession`

Module `vfs.session`, re-exported from `vfs`. Instances come from `AsyncVirtualFileSystem.session(authority, id)`. `Session` is its synchronous twin, from `VirtualFileSystem.session(authority, id)`; see [the synchronous face](sync.md#session).

```python
from vfs import AsyncSession
```

## Construction

`AsyncVirtualFileSystem.session(authority: Authority | None = None, id: str | None = None) -> AsyncSession`. The call issues no statement and stores nothing. A missing `authority` is the filesystem's `default_authority`, else the anonymous caller. A missing `id` is one vfs makes: `ses_` and 26 characters from 128 random bits. The filesystem needs no `default_authority` for a session to work.

`AsyncSession(fs, authority, id)` builds the same handle directly; all three arguments are required.

| Input | Raised |
|---|---|
| `authority` not an `Authority` | `TypeError` |
| `id` not a `str` | `TypeError` |
| the anonymous authority | `ValidationError`, one error of kind `vfs.invalid`: an anonymous caller owns no session |
| an `id` that is not one lawful path segment, that normalisation would change, over 255 UTF-8 bytes, `.vfs` or `.agents` | `ValidationError`, one error of kind `vfs.invalid` |

## Attributes

| Name | Type | Meaning |
|---|---|---|
| `authority` | `Authority` | the authority every call is made as |
| `id` | `str` | the id, as given or as made |

Neither attribute can be assigned. A handle compares by identity, and pickling or copying one raises `TypeError`.

## Verbs

The session defines every verb the filesystem defines: `read`, `stat`, `ls`, `tree`, `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `glob`, `grep`, `search`, `traverse`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`, and `cli`.

Each session verb has the filesystem verb's signature with the `authority` parameter removed: the same parameter names, kinds, defaults, and order. Each delegates to the filesystem verb with `authority=self.authority`. A session call and the direct call with the same authority return equal results and reach storage with the same authority. On a closed filesystem a session verb answers as the filesystem's own verb does.
