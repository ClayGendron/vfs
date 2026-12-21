# The versions of a deleted file are listed at its trash path

A draft, written on 2026-12-21. It is not reviewed, and nothing is built. Its facts were read and run on `dev` at `29591618`. It is part 5 of [the plan](plan.md) for the work that remains under spec 7 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), and whether it is in 0.1.0 is not ruled. It was found in writing [every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), whose decision 16 leaves this out. It is a statement of the work and its open choices, not yet a spec fit to review.

## The outcome wanted

A caller that is choosing which deletion of a path to restore can see what each one was: `versions` at a trash path, plain or dated, lists the versions the deleted file had, and `read` with `version=N` at that path returns one of them.

## Builds on

- [Every deletion of a path is listed and restorable](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md), specified on `dev` and not built. Relied on: its decision 4 (the row a dated path names) and decision 8 (a point verb at a dated path acts on that row). This work is built after it.
- [A deleted file keeps only what a restore needs](../2026-11-24-a-deleted-file-keeps-only-what-a-restore-needs/spec.md), built on `dev`. What it keeps of a deleted file's history bounds what this work can list.

## What the code does today

- Run ([`p01.py`](probes/part-2/output.txt)): `versions("/.vfs/trash/a.md")` answers `vfs.not_found` for a file that is in the trash and that `stat` and `read` find at that path.
- Run (the same probe): after the file is restored, `versions("/a.md")` lists one version, so a restore brings back one version row and not the file's history before the delete.

## The problem

A deleted file can be read at its trash path and its history cannot. With every deletion of a path listed, a caller comparing two of them sees two bodies and no record of how each came to be.

## Decisions

None is made. The questions the spec must settle:

1. What version rows a deleted row still has, given what a deleted file keeps, and so whether there is more to list than the one body a restore brings back.
2. Whether `versions` at a trash path is the list of that row's versions only, or also names the other deletions of the path.
3. Whether `read(version=N)` at a trash path is served, and its rights.

## Tests

Not written. The first is the conformance test that `versions` at the trash path of a file written three times and deleted lists what the answer to question 1 says it holds.

## Scope

In: `versions` and `read(version=)` at a trash path. Out: everything the work this builds on owns.

## Not checked

The version reads (`src/vfs/storage/backends/database/versions.py` and its callers) were not read.

## One line

`versions` and `read(version=)` answer at a trash path for the deleted row that path names, once it is settled what history a deleted file still holds.
