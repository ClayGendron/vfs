# Storage

A storage backend is what a mount attaches. VFS supports two engines. `SQLiteStorage` keeps its data in SQLite, the engine for a demo or a local application. `PostgresStorage` keeps it in Postgres, the engine for a shared deployment. `InMemoryStorage` is an `SQLiteStorage` over a private in-memory database.

`DatabaseStorage` is the one class all three are built on, and the type a signature names. It serves any SQLAlchemy URL. A dialect other than SQLite and Postgres is served the generic floor, is withheld `search` and `accept_body`, and logs one warning on the `vfs.storage.backends.database.engine` logger. The floor is fit for testing only.

```python
from vfs import SQLiteStorage, PostgresStorage
from vfs import InMemoryStorage, DatabaseStorage
```

::: vfs.SQLiteStorage

::: vfs.PostgresStorage

::: vfs.InMemoryStorage

::: vfs.DatabaseStorage

## Closing a Storage and Starting It Again

A file system closes its root storage when it is closed, and every storage mounted in it that was not added with `owned=False`. You can also close a storage yourself with `await storage.close()`.

**A closed storage stays closed until you start it.** Every call on it is refused with `vfs.unavailable.backend` and opens nothing, so a SQLite database is left as one file, with no `-wal` or `-shm` file beside it. A call that is inside a transaction as the close begins finishes, and the close waits for it. A call that is between two transactions is refused.

To use the same object again, call `await storage.first_touch()`, or make a new storage over the same database. A new `InMemoryStorage` is empty, and so is a closed one that is started again.

A storage object that two file systems hold is closed for both as soon as one of them closes it. Mount it with `owned=False` in the one that must not close it, or give each file system a storage object of its own over the same database.

## Writing a Storage Backend

`StorageBackend` is what every storage backend has. Optional capability protocols in `vfs.storage` (including `SupportsHistory` and `SupportsAcceptBody`) let backends opt into history listing and system-only body acceptance independently of `SupportsMutation`. A file system calls a backend with paths it has already checked, so a backend's methods take a `ResolvedPair` for a move or a copy and a `ScopeChannel` for the scope of a search.

A backend that declares the `vid` trait puts a vid on every row it returns with a version. It promises four things. Every such row carries a vid. Two of its rows carry the same vid when, and only when, they are the same entry at the same version. No vid of another storage equals one of its own. And a change that passes it `if_vids` (or `if_dest_vids` on `move` and `copy`) lands only on rows that still have those vids, or, under `ABSENT`, only where nothing is. A mount whose storage does not declare the trait refuses a change that requires a vid, before the storage is called. `VidMint` makes vids that keep these promises, from an identity that is the backend's own. A backend that does not declare the trait returns a version alone.

A backend that declares the `replay` trait as `keyed` keeps the answers to keyed calls. It takes a keyword-only `request_key` on each of the eleven methods a caller may key: `write`, `edit`, `mkdir`, `delete`, `restore`, `copy`, `move`, `mkedge`, `rmedge`, `grant` and `revoke`. A call that committed, sent again with the same key, by the same caller, with the same arguments, within the time the backend keeps answers, gets its first answer back and changes nothing. A call that was refused keeps no answer, so sent again it runs again and is judged afresh. The backend declares the trait from the moment it is made, because the file system reads it before the backend is first called. A mount whose storage does not declare the trait refuses a keyed call with `unsupported` at the mount's path, before any storage is called. The SQLite, Postgres and in-memory storages declare the trait unless made with `replay_hours=0`, and keep each answer 24 hours by default. A replayed answer carries one `vfs.replayed` record. A second send of a key while the first still runs answers a retryable `conflict` on both engines, after at most one second on Postgres and after up to about twenty seconds on SQLite.

A file system keeps its records, its sessions and jobs among them, in the place its root storage names through `record_place`, a `RecordPlace`. The property is optional and is read once, when the file system is made. A backend that has none, or returns `None`, has its file system keep its records in memory. A backend that returns a place names a SQLite file or a Postgres database, and writes no table and no statement for it: the kernel makes its own tables there, on an engine of its own. A place's `label` names it in a message, and its URL is never printed.

A root storage that has the five members of `SupportsSessionFolders`, in `vfs.storage`, keeps a folder for each session under its `/tmp`. The file system reads the protocol once, when it is made, and from then on makes a session's folder in `fs.session` and ends it with the session. Such a storage seals every caller but the system authority out of `/tmp`, admits a call to the folder its authority carries, and indexes nothing beneath `/tmp`. Its `purge_session_folder` removes one slice of a deleted folder for good and answers what is left as a `FolderLeft`. The SQLite, Postgres and in-memory storages have the protocol; a storage without it gives its file system's sessions no folder, and its own `/tmp` is an ordinary directory.

A root storage that has `keep_homes`, the one member of `SupportsHomes` in `vfs.storage`, keeps a [home](../glossary.md#home) for each caller with exactly one subject under its `/home`. The file system calls it once, when it is made, unless it is made with `homes=False`. Such a storage adds `read_write` at the caller's home to every compile of that caller's rights, makes the home at the caller's first write beneath it, closes `/home` to everyone the first time, and leaves `/home` out of a named caller's retention pass. The SQLite, Postgres and in-memory storages have the protocol; a storage without it gives its file system no homes.

A root storage that has `keep_tools`, `stored_tools` and `write_tools`, the members of `SupportsToolEntries` in `vfs.storage`, keeps the entries of tools beneath the two directories `TOOL_HEADS` names, `/bin` and `/mcp`. Once `keep_tools` is called, no caller but the system holds a level above `read` at or beneath either of them, whatever the posture or a grant there or above gives, so a named caller holding `read_write` at `/` writes nothing there, destroys nothing there and sets no access there; a posture or a grant there below `read` still decides as it does everywhere, and one above `read` is kept as written and gives `read`. This does not reach a connected server's tools, whose rights the file system keeps at `/.vfs/mcp`. The call makes no I/O and drops every compile of rights made before it. A storage mounted anywhere but `/` is never told, and a `bin` directory in it is an ordinary one. `write_tools` takes a `ToolText`, a path and a manual's text, for each tool and writes them as the system, executable, with their parents, and marks each row a tool's; the mark is kept on the row, shown in no answer, cleared by a move or by a restore from the trash to another path, and never set by any other verb. It writes only strictly beneath the two heads and only after `keep_tools`, and refuses the whole batch `vfs.invalid` otherwise. A text equal to the stored one writes no version, and many processes writing the same tools at once leave one row at each path. `stored_tools` answers a `StoredTool` for each path asked that holds a live row, its kind, the sha256 `content_hash` of its text, its executable bit and its mark, read as the system in one statement for each slice of the paths, so a process compares the hash of its own manual and reads no manual. The SQLite, Postgres and in-memory storages have the protocol.

A root storage that is no `SupportsToolEntries` has no `/bin`: nothing is listed or found there, a write beneath `/bin` is refused with `vfs.invalid`, `exec` beneath it answers status 126, and `add_tool` raises `ValueError` naming the storage's class. Such a file system takes no host's tool; its lines still run the shell's words and bash's builtins.

The seal is told to the storage object that is a file system's root, and is not stored. A second file system that mounts the same database through another storage object is not sealed out of its `/tmp`: there a grant at or above `/tmp` reaches every session's folder. Do not mount a database that is a root anywhere else.

A backend that declares the `session_changes` trait as `recorded` keeps a record of what each session changed on it. It takes a keyword-only `filing`, a `Filing`, on each of the twelve methods that change an entry or an edge: `write`, `chmod`, `edit`, `delete`, `restore`, `destroy`, `accept_body`, `mkdir`, `move`, `copy`, `mkedge` and `rmedge`. A caller never passes it. The file system passes it for a call made through a session, and passes none for any other call. A call a policy makes for itself while it is being asked is not the session's, and carries none: the session's rewind does not name it and does not undo it. A change that carries a filing writes one row for each entry or edge it touched, in the change's own transaction, so the row and the change land together or not at all. Each row says what was done and what the entry was before: its path, its version, its mode, and for an edge its measures. Before its first statement the change asks the filing whether the session still stands, and a session that was removed is refused with `not_found` and changes nothing. The record has two more members, in `SupportsSessionChanges` in `vfs.storage`, which the file system alone calls: `session_changes` reads one page of a session's rows as a `ChangePage` of `SessionChange`, newest first, and `end_session_changes` removes a session's rows when the session ends. A mount whose storage does not declare the trait refuses a change made through a session with `unsupported`, before the storage is called, and still serves a read. The SQLite, Postgres and in-memory storages declare the trait.

```python
from vfs import ResolvedPair, ScopeChannel, StorageBackend
from vfs import FolderLeft, RecordPlace, VidMint
from vfs import ChangeCursor, ChangePage, Filing
from vfs import ChangeWhat, SessionChange
from vfs import Beneath, EntryNow, PathNow
from vfs import Rungs, VersionReadTarget
from vfs import StoredTool, ToolText
```

::: vfs.StorageBackend

::: vfs.ResolvedPair

::: vfs.ScopeChannel

::: vfs.VidMint

::: vfs.RecordPlace

::: vfs.FolderLeft

::: vfs.ToolText

::: vfs.StoredTool

::: vfs.Filing

::: vfs.SessionChange

::: vfs.ChangeWhat

::: vfs.ChangePage

::: vfs.ChangeCursor

A rewind that puts files back plans from that record, and reads the mount through three more members of `SupportsSessionChanges`. `find_entries` answers where each entry of the record stands now, live or deleted, as an `EntryNow`, and the live entry at each path the plan needs free, as a `PathNow`. An `EntryNow` of a deleted entry names in `buried_by` the deleted row next in front of it at its path, since a restore brings back only the newest. `find_entries` also answers, for a deleted directory and a path, the entry that directory's restore would bring back at that path. `entries_beneath` answers, a page at a time, every entry that goes with a directory when it is deleted, each as a `Beneath` with its vid. `read_versions` answers the body an entry held at an earlier version, named by a `VersionReadTarget`, which names a deleted file by its entry id. All three judge the caller's right to list or read, send no lock and change nothing. A row a rewind's own step writes carries `undoes`, the id of the oldest row of the entry that the step undid, so a later rewind passes over what is already undone.

::: vfs.EntryNow

::: vfs.PathNow

::: vfs.Beneath

::: vfs.VersionReadTarget

A backend that keeps grants can also implement `SupportsRungsAt`, in `vfs.storage`, whose `rungs_at` method answers the highest rung a caller holds at each of many paths in one read, as a `Rungs`. It is asked in process by the kernel and is not a routed verb.

::: vfs.Rungs

## Typed Storage Calls

A backend that implements pre-mutation rights checks (`admits`) or keyed replay lookups (`lookup_replay`) receives one typed call record rather than untyped keyword arguments. `KeyedStorageCall` is the union of the eleven keyed verbs; `ChangingCall` adds the six unkeyed changing verbs.

```python
from vfs import ChangingCall, KeyedStorageCall, WriteCall
```

::: vfs.ChangingCall

::: vfs.KeyedStorageCall

::: vfs.WriteCall

::: vfs.EditCall

::: vfs.ChmodCall

::: vfs.MkdirCall

::: vfs.DeleteCall

::: vfs.RestoreCall

::: vfs.DestroyCall

::: vfs.AcceptBodyCall

::: vfs.MoveCall

::: vfs.CopyCall

::: vfs.MkedgeCall

::: vfs.RmedgeCall

::: vfs.GrantCall

::: vfs.RevokeCall

::: vfs.SetPostureCall

::: vfs.AddMemberCall

::: vfs.RemoveMemberCall
