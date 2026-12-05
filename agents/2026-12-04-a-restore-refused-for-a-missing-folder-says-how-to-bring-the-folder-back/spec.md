# A restore refused for a missing folder says how to bring the folder back

A draft, written on 2026-12-04 from the landing of [a deleted row gives up its path](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md). The facts were run on `dev` at `cfd698dc` with that change applied, on memory storage and on SQLite. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

A caller whose restore is refused because the file's old folder is gone reads, in the refusal itself, the one call that makes the restore work.

## Builds on

- [A deleted row gives up its path](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), under which a deleted file is reached at `/.vfs/trash/<path>` and a restore puts it back at the path it was deleted from.

## What the code does today

Run on 2026-12-04, the same on both storages. `/d/a.txt` is written, `/d/a.txt` is deleted, then `/d` is deleted.

- `restore(path="/.vfs/trash/d/a.txt")` answers `vfs.not_found` with `path=/d` and data `{"vfs.target": "/d/a.txt", "vfs.trashed": True, "vfs.deleted_at": ...}`.
- It renders as `ERROR /d: Not found (target /d/a.txt) — Check the path with ls or glob, or create the entry first. (retry: never)`.
- After `destroy(path="/.vfs/trash/d")` the same restore answers `vfs.not_found` with `path=/d` and data `{"vfs.target": "/d/a.txt"}`, and renders the same line.

## The problem

In the first case the folder is in the trash and `restore /.vfs/trash/d` is the fix. The data says so, in `vfs.trashed`, and the rendered line does not: it sends the caller to `ls` and `glob`, which show nothing at `/d`. In the second case the folder is gone for good and the fix is to create `/d`; the hint's last clause covers it, in words that do not name the folder.

An agent reads the rendered line. It is given a hint that does not lead to the restore.

## Decisions to make

1. **Where the words come from.** A refusal that carries `vfs.trashed` for a path other than its target could render "restore `<trash path of the folder>` first"; the renderer already holds the data. Or the restore composes a detail of its own.
2. **Whether the folder's trash path rides in the data**, so a caller that reads data and not prose can act without composing the path.
3. **Whether a restore should offer to bring its ancestors back itself**, as `write` takes `parents=True`. A restored folder would come back without its other deleted children.
4. **The destroyed case.** Whether the hint names `mkdir` of the folder, or the generic clause is enough.

## Tests

Not decided. The refusal's kind, path and data are pinned by the deletes spec's tests; a rendered-line test for each of the two cases belongs with the renderer's.

## Scope

In: the words and the data of a restore's refusal when an ancestor of its target is missing. Out: what a restore restores, and the trash's layout.

## Not checked

- Postgres; the refusal is composed above the engine and is expected to be the same.
- A restore whose missing ancestor is two or more levels up.
- Whether `write(parents=True)` then restore is refused or served when the folder was destroyed.

## One line

When a restore fails because the folder is in the trash, the error should say "restore the folder first" and name it.
