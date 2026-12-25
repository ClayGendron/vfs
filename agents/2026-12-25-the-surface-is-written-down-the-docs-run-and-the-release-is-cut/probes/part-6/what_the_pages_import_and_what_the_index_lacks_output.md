# What the pages import, and what the index lacks

Run on 2026-12-25 against `0b0dbfda`, Python 3.13.

```text
vfs: 40 pages
vfs.mcp: 2 pages documentation/how-to/expose-over-mcp.md, documentation/reference/python-api/authority.md
vfs.skills: 1 pages documentation/how-to/give-an-agent-skills.md

the index links 142 of 179 exported names and lacks 37:
AcceptBodyCall, AcceptBodyStep, AddMemberCall, AsyncSessionAudience, AudienceChange, ChangingCall, ChmodCall, CopyCall, DeleteCall, DestroyCall, EditCall, GrantCall, KeyedStorageCall, MkdirCall, MkedgeCall, MoveCall, OpenMount, RemoveMemberCall, RestoreCall, RevokeCall, Rewind, RmedgeCall, SavedBlock, SavedStream, SessionAudience, SessionInfo, SessionPage, SessionParent, SessionRef, SetPostureCall, Turn, TurnPage, VersionRow, Versions, VersionsStep, WriteCall, authority_from_attestation
```
