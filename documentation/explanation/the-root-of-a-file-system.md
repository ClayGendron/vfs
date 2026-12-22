# The Root of a File System

When an agent runs `ls /` on a VFS file system, it sees a layout it already knows: a Unix root. VFS reserves seven names at the root of the file tree and leaves every other name at the root, and every name inside a [mount](../reference/glossary.md#mount), to the host.

## The Seven Reserved Names

Each [reserved name](../reference/glossary.md#reserved-name) is kept as the first segment of a path from `/`:

| Name | What it holds | Who answers it |
|---|---|---|
| `/bin` | A manual for each word of the shell, each builtin of bash and each host's tool, one file a tool | The root [storage](../reference/glossary.md#storage), written by the system alone |
| `/dev` | The four streams of a shell line (`null`, `stderr`, `stdin`, `stdout`) | The router, as a [view](../reference/glossary.md#view) |
| `/home` | Each caller's own files and what others shared with them | The root [storage](../reference/glossary.md#storage) |
| `/mcp` | One directory for each connected server | The router, as a [view](../reference/glossary.md#view) |
| `/proc` | Held for the mount table and running work (currently absent) | The router, as a [view](../reference/glossary.md#view) |
| `/tmp` | Each [session's folder](../reference/glossary.md#session-folder) | The root [storage](../reference/glossary.md#storage) |
| `/trash` | Deleted files from every mount, each at its old path | The router, as a [view](../reference/glossary.md#view) |

Four of the seven (`dev`, `mcp`, `proc`, and `trash`) are **views**: the router answers reads there directly and no storage stores rows at those paths. `ls /` lists the three served views (`dev`, `mcp`, `trash`) as bare directories at zero storage statement cost, alongside the root storage's entries and submounts. `/proc` is reserved now so a future release can serve it without colliding with host directories, and answers `not_found` until then.

The remaining three (`bin`, `home` and `tmp`) are directories held in the root storage under their own access rules. `/bin` is no view: each process writes, as the system, the manuals of its tools that differ from what is stored before the first call that can see `/bin`, and a tool's entry is then a file like any other, listed, read, searched and linked by the root storage, with its rights stored at its own path. A caller holds at most `read` there, so only the system writes beneath `/bin`. A root storage that keeps no tool entries has no `/bin`, and a write there is refused with `vfs.invalid`. `/tmp` is created on the first session folder and is listed only to the system authority and to calls made through a session as the road to that session's folder. `/home` holds each caller's [home](../reference/glossary.md#home): it is listed to the system and to every caller that has a home, bare where nothing is stored, with that caller's own home beneath it, and it is closed to everyone the first time a home is made, so each caller sees its own home and only what others shared with it. [Give Each Caller a Home](../how-to/give-each-caller-a-home.md) shows it.

## Reserved at the Root Alone

**A name is reserved only as the first segment at `/` and nowhere else.** Inside a mount, the same names are ordinary: `/data/bin`, `/data/trash`, `/data/tmp`, and `/docs/dev` hold ordinary files and directories, and a host can mount a storage at `/data/bin` without restriction. A storage populated with a code repository that already has a `bin` or `tmp` directory works unchanged as soon as it is mounted beneath `/`.

## What a Host May Not Do at a Reserved Name

Three rules keep the root unambiguous:

- **No storage may be mounted at or beneath a reserved name.** `add_mount` refuses `/bin`, `/bin/x`, `/dev`, `/home`, `/mcp`, `/proc`, `/tmp`, `/trash`, and any path beneath them with `MountError` carrying `vfs.invalid` before issuing any storage statement.
- **No file mutation may target a view.** `write`, `mkdir`, `delete`, `move`, `copy`, `edit`, `chmod`, and `accept_body` at or beneath `/dev`, `/mcp`, `/proc`, or `/trash` are refused by the path grammar with `vfs.invalid` before touching storage. Only `restore` and `destroy` beneath `/trash` pass, since they act on deleted entries.
- **No right is stored where none would be asked.** `grant`, `revoke`, `set_posture`, and `grants` at or beneath `/dev`, `/proc`, `/tmp`, or `/trash` are refused with `vfs.invalid` before touching storage. The streams of `/dev` are the same for every named caller, and the posture at `/` decides for a caller with no name; a deleted file keeps the rights of its live path; a session's folder is reached through its session. A right at `/mcp`, `/bin`, or `/home` is stored and decides what is shown there.

If an existing storage that already contains live rows at a view's name (for example, written while it was mounted at `/data`) is opened as the root storage, the router checks once on first use, logs one `WARNING` naming each shadowed directory and advising that the storage be mounted beneath the root to read it, and hides those shadowed rows from every listing, read, glob, grep, search, and traversal.

## `/.vfs` Is the Storage Seam

Each storage keeps `/.vfs` as its own internal tree at the storage seam — for its per-mount trash view (`/.vfs/trash/...`), for view grant prefixes (`/.vfs/mcp/...`), and for derived internal rows that live scans hide. That tree is plumbing between the router and its storages, not an address an agent needs to learn. Callers work with the Unix root addresses (`/dev`, `/mcp`, `/trash`), and the router translates between a view's face address and its seam address underneath; `/bin` is a directory of the root storage and has no seam address.
