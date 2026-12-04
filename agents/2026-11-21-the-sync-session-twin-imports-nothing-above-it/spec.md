# The sync session twin imports nothing above it

Written on 2026-11-21 from finding M3 of `context/reviews/2026-11-21-a-listing-comes-back-a-page-at-a-time-code-review.md`. Two reviews read the draft on 2026-12-04. [The first](reviews/2026-12-04-spec-review.md) found that the change reaches the public API reference and left three choices open. [The second](reviews/2026-12-04-spec-review-with-the-build.md) amended the spec, and the branch `the-sync-session-twin-imports-nothing-above-it` builds the first of those choices. The branch stays a draft until that choice is accepted.

## The outcome wanted

`UPWARD_IMPORT_ALLOWANCE` in `tests/lint/allowlist.py` holds no entry for `("vfs.sync_session", "vfs.sync")`.

## The problem

The listing cursor moved the synchronous `Session` twin out of `src/vfs/sync.py` into `src/vfs/sync_session.py`, to keep `sync.py` under the module size ceiling. The twin's constructor takes the facade it forwards through, typed `VirtualFileSystem`, so `sync_session.py` imports `vfs.sync` under `TYPE_CHECKING`. That edge points up the layer ladder, from `vfs.sync_session` to `vfs.sync`, and the allowlist admits it. The reference is mutual by nature: `VirtualFileSystem.open_session` returns a `Session`, and the `Session` holds its facade, so one side must name the other by a shape rather than a class. `test_the_constructors_and_the_context_managers_are_twins` in `tests/test_sync.py` pins the twin's constructor annotation as the sync family's name of `AsyncSession`'s, `VirtualFileSystem`, so a protocol typed under another name fails that test.

## What the first review found

- **The twin reads three members of the facade, not two.** `_fs`, the kernel, in the constructor; `_result`, the verb hop, for every verb; and `_line`, the shell's hop, for `cli`. Read at `src/vfs/sync_session.py:48-49`, `:363` and `:391-395`.
- **The docs export refuses a protocol that `vfs` does not export.** `Session` is exported and drawn on `documentation/reference/python-api/sessions.md`, and `_check_signatures` in `scripts/docs_export.py` refuses a public signature, a constructor's included, that names a type of the package no exported name reaches. With `Session.__init__` typed by a private `_Facade(Protocol)` in `sync_session.py`, the export answered "public signatures name types that vfs.__all__ does not export: vfs.sync_session._Facade, named by vfs.Session.__init__". The export over the unchanged tree passed. `tests/scripts/test_docs_export.py` runs the same export over the live tree, so the Python suite would go red as well as the `Docs site` workflow.
- **So decision 1 as drafted changes the public surface.** A protocol that passes the export is a new name in `vfs.__all__`, on an API page, and the reference then shows `Session(fs: <protocol>, authority)` where it showed `Session(fs: VirtualFileSystem, authority)`.

## Decisions

1. **The twin's back-reference is typed by a protocol, `SessionFacade`, defined in `src/vfs/sync_session.py` beside its one reader,** holding the three members the twin reads: the kernel `_fs`, the verb hop `_result` and the shell's hop `_line`. The module already sits below `vfs.sync`, so the protocol needs no new module, and `sync.py` changes not at all, because `VirtualFileSystem` meets the protocol by shape and `ty` judges the call in `open_session` against it. `vfs.shell.programs.Router` is the same pattern beneath the router.
2. **`SessionFacade` is exported from `vfs` and drawn on `documentation/reference/python-api/sessions.md`,** because it is named in `Session.__init__`, a public signature, and the docs export refuses a public signature that names a type `vfs.__all__` does not export.
3. **The twin test reads the protocol as the facade by `STANDS_FOR = {"SessionFacade": "VirtualFileSystem"}`, beside `FAMILY`, applied to parameter annotations,** so the twins stay pinned and the edge goes.

## The choice the build took

The first review left three choices. The build on this branch takes the first, and either of the other two replaces the build if it is chosen instead.

- **Export the protocol.** A public protocol in `sync_session.py`, in `vfs.__all__` and on `documentation/reference/python-api/sessions.md`, with its three members spelled publicly or documented as private; the allowlist entry goes. Cost: a new public name and a changed constructor annotation in the reference, for a lint exception.
- **Keep the edge.** The allowlist entry stays, with its reason recorded beside it: a public constructor names its public facade, and the import is under `TYPE_CHECKING` alone, so no module is loaded upward at run time. Cost: one exception on the ladder.
- **Take the constructor off the public surface.** `open_session` stays the one way to build a `Session`, and `Session.__init__` is drawn without its annotation or the type check skips constructors of classes a caller does not build. Cost: a change to the docs export's rule, wider than this spec.

## Tests

`tests/lint/test_code_shape.py::test_imports_point_down_the_ladder` and `::test_the_ladder_names_a_stale_entry_and_an_unplaced_module` fail with the allowlist entry removed and the code unchanged, and pass once the protocol replaces the import. `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins` fails once the annotation names `SessionFacade` and passes with `STANDS_FOR`. `scripts/docs.sh export` exits 0. `tests/scripts/test_docs_export.py` passes, and `scripts/docs.sh check` passes.

## One line

The sync session twin types its facade by a protocol beside it, exported from `vfs`, and the ladder loses its one new exception; the export is the choice the branch waits on.
