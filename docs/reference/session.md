<!--
DIÁTAXIS TYPE: Reference (information-oriented)
THE RULE: Austere, neutral, complete. Describe the machinery; do not instruct
or explain. Structure MIRRORS the code. Accuracy is the whole job.
-->

# `AsyncSession`

Module `vfs.session`, re-exported from `vfs`. Instances come from `await AsyncVirtualFileSystem.session(id, ...)`. `Session` is its synchronous twin, from `VirtualFileSystem.session(id, ...)`; see [the synchronous face](sync.md#session).

```python
from vfs import AsyncSession
```

## Construction

`await AsyncVirtualFileSystem.session(id: str | None = None, *, authority: Authority | None = None, principal: str | None = None, audience: Sequence[str] | None = None, actor: str | None = None) -> AsyncSession`. The call finds the session stored under its owner id and `id`, or makes it: one read of the kernel's records when the session is there, and one transaction when it is not. `principal` is one principal's id, `audience` a list of 1 to 64 ids, and `authority` an `Authority` built elsewhere; at most one of the three is given, and `actor` names the program acting for a `principal` or an `audience`. With none of the three the caller is the filesystem's `default_authority`, else the anonymous caller. A missing `id` is one vfs makes: `ses_` and 26 characters from 128 random bits. The filesystem needs no `default_authority` for a session to work.

A handle is made by that call alone: the constructor takes the `SessionRef` the call read.

| Input | Raised |
|---|---|
| `authority` not an `Authority` | `TypeError` |
| `id` not a `str` | `TypeError` |
| the anonymous authority | `ValidationError`, one error of kind `vfs.invalid`: an anonymous caller owns no session |
| two of `principal`, `audience` and `authority`; an `audience` given as a `str`; several people with no `actor`; an `actor` beside an `authority`; an unlawful principal id | `ValidationError`, one error of kind `vfs.invalid` |
| a session that is being removed, or records that cannot be reached | `VFSError`, one error of kind `vfs.unavailable` |
| an `id` that is not one lawful path segment, that normalisation would change, over 255 UTF-8 bytes, `.vfs` or `.agents` | `ValidationError`, one error of kind `vfs.invalid` |

## Attributes

| Name | Type | Meaning |
|---|---|---|
| `authority` | `Authority` | the authority every call is made as |
| `id` | `str` | the id, as given or as made |
| `owner_id` | `str` | what the session is stored under: its one principal's id, `audience:` and a number for several principals, or `system` |
| `audience` | `AsyncSessionAudience` | the people the handle was made for, and `add_member`, `remove_member` and `set_members` for a session of several |

No attribute can be assigned. A handle compares by identity, and pickling or copying one raises `TypeError`.

## Verbs

The session defines every verb the filesystem defines: `read`, `stat`, `ls`, `tree`, `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `glob`, `grep`, `search`, `traverse`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`, and `cli`.

Each session verb has the filesystem verb's signature with the `authority` parameter removed: the same parameter names, kinds, defaults, and order. Each delegates to the filesystem verb with `authority=self.authority`. A session call and the direct call with the same authority return equal results and reach storage with the same authority. On a closed filesystem a session verb answers as the filesystem's own verb does.
