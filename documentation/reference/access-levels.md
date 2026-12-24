# Access Levels

An access level says what a caller may do at a path and everything below it. There are six levels. They are ordered, and **each level includes everything the levels before it allow**.

## The Levels

| Level | What it adds |
|---|---|
| `none` | Nothing. The path does not exist for the caller. |
| `list` | See that files and folders exist: their names, kinds, and sizes. |
| `read` | Read file contents, search them, and see who has access. |
| `add` | Create new files and folders, and add to the end of a file. |
| `contribute` | Change files that other people created. |
| `read_write` | Delete, move, and restore files, and change who has access. |

A new file system gives everyone `read_write`.

## What Each Level Allows

The table shows each call on a file that someone else created. "Yes" means the call succeeds. "Hidden" means the call succeeds and leaves the file out of its result. Any other cell is the error the caller receives.

| Call | `none` | `list` | `read` | `add` | `contribute` | `read_write` |
|---|---|---|---|---|---|---|
| `ls`, `tree`, `glob` | Hidden | Yes | Yes | Yes | Yes | Yes |
| `stat` | Not found | Yes | Yes | Yes | Yes | Yes |
| `read` | Not found | Permission denied | Yes | Yes | Yes | Yes |
| `grep`, `search` | Hidden | Hidden | Yes | Yes | Yes | Yes |
| `grants` | Not found | Not found | Yes | Yes | Yes | Yes |
| `write` to a new path, `mkdir` | Permission denied | Permission denied | Permission denied | Yes | Yes | Yes |
| `copy` to a new path | Not found | Permission denied | Permission denied | Yes | Yes | Yes |
| `copy` with `replace=True` over the file | Not found | Permission denied | Permission denied | Permission denied | Yes | Yes |
| `write` over the file | Permission denied | Permission denied | Permission denied | Permission denied | Yes | Yes |
| `write` with `append=True` | Permission denied | Permission denied | Permission denied | Yes | Yes | Yes |
| `write` with `if_absent=True` | Permission denied | Permission denied | Permission denied | Already exists | Already exists | Already exists |
| `edit` | Not found | Permission denied | Permission denied | Permission denied | Yes | Yes |
| `chmod` | Not found | Permission denied | Permission denied | Permission denied | Yes | Yes |
| `exec` of a tool (`/bin/<name>` or `/mcp/<server>/tools/<name>`) | Not found | Permission denied | Yes | Yes | Yes | Yes |
| `exec` with `--help` on a tool | Not found | Permission denied | Yes | Yes | Yes | Yes |
| `delete`, `move`, `restore` | Not found | Permission denied | Permission denied | Permission denied | Permission denied | Yes |
| `grant`, `revoke`, `set_posture` | Not found | Permission denied | Permission denied | Permission denied | Permission denied | Yes |
| `destroy` of a deleted file | Not found | Permission denied | Permission denied | Permission denied | Permission denied | Yes, where everyone holds `read_write` |

`destroy` removes a deleted file for good, and `delete` moves a file to the trash. **Only the system actor destroys a file that everyone does not hold `read_write` on.** Any other caller is refused there with "Permission denied", whatever level it holds and even when it owns the file. The retention pass, `destroy` of `/trash` (or `/trash/<mount>` for another mount), is refused to any other caller wherever a posture of the mount is below `read_write`. A mount's permission map governs writes and retention at the mount's paths, so setting a mount read-only refuses retention there as well.

A registered [tool](glossary.md#tool) at `/bin/<name>` follows the same levels: `read` lets a caller read its [manual](glossary.md#manual), rank it with `search`, and run it with `exec`. `exec` asks `read` of everything it runs: a host's tool, a word vfs ships, a connected server's tool and a stored script alike. A tool a caller may only list is found by `ls` and `glob` and never by `search`.

A tree published at `read` lets every caller who can read a tool run it. Because a level covers a path and everything below it, a caller who holds `read` at `/` may run every tool. **A posture closes a tool to the callers whose level comes from a posture, and never to a caller who was granted `read` above it**: a grant only adds access. A host that keeps a tool from some callers closes it with a posture at the tool's path, and grants the others `read` at the paths they need and not at `/`. An edge may name a tool as either end, a connected server's tool at `/mcp/<server>/tools/<name>` as well, and a tool end needs what a file end needs in its place: `contribute` at the tool's path lets a caller link from the tool (beneath `/bin`, only the system holds above `read`), and `list` lets it link to the tool. A walk shows a tool by the caller's level there, and a tool the caller may not list is in no walk.

A [connected server](glossary.md#connected-server) under `/mcp/<server>` follows the same tree of levels. Because each resource is named from the SHA-256 of its URI, a grant at a resource's path (`/mcp/<server>/resources/<id>`) is a grant on its URI. A grant at a tool's path (`/mcp/<server>/tools/<name>`) is a grant on its name, whatever the server later lists under that name.

An append at `add` keeps every byte the file held, and the file keeps its old body as a version. An append that would turn a text file into a bytes file needs `contribute`, as a write does. Bytes that are not text turn a text file into a bytes file, and a read of it then returns no text.

The shell shows these levels as the `r` and `w` of a mode: `r` on a file where `read` passes, `w` on a file where an overwrite passes, and `w` on a directory where a fresh name beneath it may be created. The shell reference's *Modes* section has the whole rule.

`chmod` sets or clears a file's executable bit, and needs what `edit` needs. The bit marks a file as meant to be run; it is not a right. Running a file needs `read` and the bit. A script acts as whoever runs it. Running a file another caller wrote gives that file the runner's rights for the run, and nothing of the rights of the caller who wrote it. A file on `PATH` is found only by a caller who may list it and read it; a hidden file answers as an absent one. A directory on `PATH` is trusted by everyone who searches it: whoever may write there chooses what a typed name runs, with the rights of the caller who typed it. An append keeps the bit and may not state one, so a caller at `add` never changes another's bit. A caller at `add` may state the bit on a file it creates, since that file is its own.

## Files the Caller Created

A named caller owns each file it creates. **An owner may always read, overwrite, edit, and delete their own file, and change its executable bit**, whatever level they hold at its path, including `none`.

Moving a file creates it at a new path, so an owner needs `add` at the destination to move their own file.

A file written by the system, or by a caller with no name, has no owner.

## A Caller's Home

A caller with exactly one subject also holds `read_write` at and beneath its [home](glossary.md#home), `/home` and then a name made from that subject, such as `/home/ann`. No grant row is stored for it: VFS adds the rule each time it compiles the caller's rights. With the owner rule above, it is one of the two rights no stored row gives. A caller holds nothing at another's home but what was granted to it there, and a posture at or beneath `/home` is set by the system alone, so a caller shares from its home by a grant. A set of subjects, the system and a caller with no name have no home. [Give Each Caller a Home](../how-to/give-each-caller-a-home.md) shows it in use.

## Where Tools Stand

A root storage that keeps tools holds every caller but the system at `read` or below at and beneath `/bin`, whatever the posture or any grant there or above gives. There, a named caller holding `read_write` at `/` writes, moves, deletes and destroys nothing and sets no access; only the system does. A posture beneath `/bin` below `read` closes a tool to every caller whose level there comes from a posture, and a posture or a grant above `read` is kept as written and gives `read`. `/mcp` is not held at `read`. It stays a router view whose rights are stored at its seam address (`/.vfs/mcp`), so a caller who holds `read_write` there may grant and set a posture beneath `/mcp`, as at any other path; on a root left open, that is every caller. Mutations to files beneath `/mcp` are refused as a view.

A tool's entry at `/bin/<name>` is a file of the root storage, and only the system writes beneath `/bin`: each process writes the manuals of its tools there as the system, and `remove_tool` moves an entry to the trash. `read` at a tool's path runs the tool, so a caller who holds `read` at `/` by the posture there runs every tool unless a posture at `/bin` or the tool's path closes it, and a caller granted `read` at `/` runs every tool. A grant or a posture at `/bin/<name>` is stored at that path.

## Who Holds a Level

A level is given to a person, to a group, or to everyone.

| Given to | Call | Example |
|---|---|---|
| A person | `grant` | `fs.grant("/eng", "ada", "read")` |
| A group | `grant` | `fs.grant("/eng", "group:eng", "read")` |
| Everyone | `set_posture` | `fs.set_posture("/eng", "read")` |
| Everyone, at a new mount | `add_mount` | `fs.add_mount(storage, "/eng", posture="read")` |

Each of these calls also takes `authority=`, which names the caller making the change. [Who May Change Access](#who-may-change-access) says which callers are allowed.

- **A group's name starts with `group:`.** `fs.add_member("group:eng", "ada", authority=Authority.system())` puts a person in a group, and `fs.remove_member` takes them out. A group may hold other groups, up to eight deep.
- **`grant` accepts every level except `none`.** `set_posture` accepts all six.
- **`fs.grants(path)` lists the grants that decide access at a path.** Its answer holds them in `grants`, one [`Grant`](python-api/results.md#vfs.Grant) each. Everyone appears among them as `*`.

## How a Caller's Level Is Decided

- **A level covers a path and everything below it.** A grant on `/eng` reaches `/eng/specs/api.md`.
- **A caller holds the highest level given to them at a path**, counting their own grants, their groups' grants, and what everyone holds.
- **Grants only add access.** No grant takes a level away from a person.
- **The deepest posture decides what everyone holds.** With `/` set to `read_write` and `/hr` set to `none`, everyone holds `none` at `/hr/case.md`.

## Who May Change Access

| Call | Who may call it |
|---|---|
| `grant`, `revoke`, `set_posture` | A caller who holds `read_write` at the path and everything below it |
| `add_member`, `remove_member` | The system only |
| `add_mount`, `remove_mount`, `update_mount` | A caller who holds `read_write` at the path of the mount. A `posture` given to `add_mount` is set under the mounted storage's own rule for `set_posture` |

A caller with `Authority.system()` passes every check on this page. It stands for your own application code.

The right to change a mount is kept by the storage above the mount, on the directory the mount is attached at. Three things follow.

- **To add a mount, a caller must also be able to make its directory.** `add_mount` makes the directory with the caller's own `mkdir`. If the directory is already there, `read_write` at it is enough for a named caller. A caller with no name is still refused when a directory above the mount point gives everyone `none`, because its `mkdir` must first find the directories above.
- **Give the right before you add the mount, or on a directory above it.** Once a mount is at `/data`, `grant("/data", ...)` reaches the mounted storage. It no longer changes who may change the mount.
- **Whoever may change a mount may remove it, and may change its policy in place.** `remove_mount` asks the gate for a `delete` at the mount point. `update_mount` asks for a `delete` and a `mkdir` there, and for nothing more.

## Mounts

A mount is a storage attached at a path, and **each storage keeps its own access**. Five things follow.

- **A mount's path is not a secret.** `ls`, `tree` and `glob` show a mount to every caller who can list the directory it is in, and they show the directories that lead to it. A caller who holds nothing in the mount sees only its path and its kind.
- **The mounted storage decides what a caller sees inside the mount.** That covers the rest of the mount's own row and everything below it.
- **A grant at a mount's path is a grant in the mounted storage.** With a mount at `/data`, one call to `fs.grant("/data", "ada", "read")` shares the whole mount with ada.
- **A level does not cross a mount.** Setting `/` to `none` does not close a mount at `/data`. A new storage gives everyone `read_write`, so a mount added with no posture is open to everyone, even under a closed root. To add it closed, name its posture: `fs.add_mount(storage, "/data", posture="none")`. The posture is in force before the mount can be reached.
- **A mount whose storage cannot answer still shows.** Its row has only a path and a kind. When the storage fails, the result carries a warning that names the mount. A storage that does not answer `stat` at all is not asked, and its mount shows bare with no warning.

## Callers with No Name

A call made with no authority holds only what everyone holds. When that level does not allow the call, the error is "Unauthenticated".

The `default_authority` argument of `VirtualFileSystem` names the caller for every call that passes no authority.

When that caller is the system actor, every call that passes no authority passes every check. So VFS logs one warning, on the `vfs.authority` logger, when such a file system is made. To silence it where you mean it, such as a bulk load, raise that logger's level with Python's `logging` module.

## Errors

| Error | Meaning |
|---|---|
| Not found | The path does not exist, or a named caller cannot see it. A caller with no name gets Unauthenticated at a path everyone holds `none` at. |
| Permission denied | The caller's level at the path does not allow the call. |
| Unauthenticated | The caller has no name, and what everyone holds does not allow the call. |

Beneath a directory where a caller holds `none`, a path the caller cannot see and a path that does not exist give the same answer: the same result, error, exit status and output. A posture set on one path inside a directory the caller can use is different: the caller's level at that path is not its level at the names beside it, so a call such as `write` or `grants`, or `stat` by a caller with no name, can show that the path is set apart. To hide that something is there, close the directory that holds it. The number of statements a call sends to the database is not promised to be the same, so neither is the time the call takes. Today `search`, `edit`, `delete` and other verbs send a different number for a named caller.
