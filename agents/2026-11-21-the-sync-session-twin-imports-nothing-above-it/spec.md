# The sync session twin imports nothing above it

A draft, written on 2026-11-21 from finding M3 of `context/reviews/2026-11-21-a-listing-comes-back-a-page-at-a-time-code-review.md`. Reviewed on 2026-12-04, see `reviews/2026-12-04-spec-review.md`: not yet fit to build, because the change it decides is a change to the public API reference. Nothing is built.

## The outcome wanted

`UPWARD_IMPORT_ALLOWANCE` in `tests/lint/allowlist.py` holds no entry for `("vfs.sync_session", "vfs.sync")`.

## The problem

The listing cursor moved the synchronous `Session` twin out of `src/vfs/sync.py` into `src/vfs/sync_session.py`, to keep `sync.py` under the module size ceiling. The twin's constructor takes the facade it forwards through, typed `VirtualFileSystem`, so `sync_session.py` imports `vfs.sync` under `TYPE_CHECKING`. That edge points up the layer ladder, from `vfs.sync_session` to `vfs.sync`, and the allowlist admits it. `test_the_constructors_and_the_context_managers_are_twins` in `tests/test_sync.py` pins the twin's constructor annotation as the sync family's name of `AsyncSession`'s, `VirtualFileSystem`, so a protocol typed under another name fails that test.

## What the review found

- **The twin reads three members of the facade, not two.** `_fs`, the kernel, in the constructor; `_result`, the verb hop, for every verb; and `_line`, the shell's hop, for `cli`. Read at `src/vfs/sync_session.py:48-49`, `:363` and `:391-395`.
- **The docs export refuses a protocol that `vfs` does not export.** `Session` is exported and drawn on `documentation/reference/python-api/sessions.md`, and `_check_signatures` in `scripts/docs_export.py` refuses a public signature, a constructor's included, that names a type of the package no exported name reaches. With `Session.__init__` typed by a private `_Facade(Protocol)` in `sync_session.py`, the export answered "public signatures name types that vfs.__all__ does not export: vfs.sync_session._Facade, named by vfs.Session.__init__". The export over the unchanged tree passed. `tests/scripts/test_docs_export.py` runs the same export over the live tree, so the Python suite would go red as well as the `Docs site` workflow.
- **So decision 1 as drafted changes the public surface.** A protocol that passes the export is a new name in `vfs.__all__`, on an API page, and the reference then shows `Session(fs: <protocol>, authority)` where it showed `Session(fs: VirtualFileSystem, authority)`.

## Decisions, as drafted and held

1. **The twin's back-reference is typed by a protocol on a lower rung,** holding the members the twin reads: the kernel, the verb hop and the shell's hop.
2. **The twin test reads the protocol as the facade,** by a mapping beside `FAMILY`, so the twins stay pinned and the edge goes.

## Choices left open

- **Export the protocol.** A public protocol in `sync_session.py`, in `vfs.__all__` and on `documentation/reference/python-api/sessions.md`, with its three members spelled publicly or documented as private; the allowlist entry goes. Cost: a new public name and a changed constructor annotation in the reference, for a lint exception.
- **Keep the edge.** The allowlist entry stays, with its reason recorded beside it: a public constructor names its public facade, and the import is under `TYPE_CHECKING` alone, so no module is loaded upward at run time. Cost: one exception on the ladder.
- **Take the constructor off the public surface.** `open_session` stays the one way to build a `Session`, and `Session.__init__` is drawn without its annotation or the type check skips constructors of classes a caller does not build. Cost: a change to the docs export's rule, wider than this spec.

## Tests, once a choice is made

- The layer lint, `tests/lint/test_code_shape.py`, passes with the allowlist entry removed and fails with it removed on the tree before the change.
- `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins` passes.
- `tests/scripts/test_docs_export.py` passes, and `scripts/docs.sh check` passes.

## One line

The sync session twin can type its facade by a protocol below it only by adding that protocol to the public reference, so the choice comes first.
