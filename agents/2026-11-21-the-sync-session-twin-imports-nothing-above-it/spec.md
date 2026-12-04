# The sync session twin imports nothing above it

Written on 2026-11-21 from finding M3 of `context/reviews/2026-11-21-a-listing-comes-back-a-page-at-a-time-code-review.md`, amended on 2026-12-04 by its [spec review](reviews/2026-12-04-spec-review.md), and built on the branch `the-sync-session-twin-imports-nothing-above-it`.

## The outcome wanted

`UPWARD_IMPORT_ALLOWANCE` in `tests/lint/allowlist.py` holds no entry for `("vfs.sync_session", "vfs.sync")`.

## The problem

The listing cursor moved the synchronous `Session` twin out of `src/vfs/sync.py` into `src/vfs/sync_session.py`, to keep `sync.py` under the module size ceiling. The twin's constructor takes the facade it forwards through, typed `VirtualFileSystem`, so `sync_session.py` imports `vfs.sync` under `TYPE_CHECKING`. That edge points up the layer ladder, from `vfs.sync_session` to `vfs.sync`, and the allowlist admits it. The reference is mutual by nature: `VirtualFileSystem.open_session` returns a `Session`, and the `Session` holds its facade, so one side must name the other by a shape rather than a class. `test_the_constructors_and_the_context_managers_are_twins` in `tests/test_sync.py` pins the twin's constructor annotation as the sync family's name of `AsyncSession`'s, `VirtualFileSystem`, so a protocol typed under another name fails that test.

## Decisions

1. **The twin's back-reference is typed by a protocol, `SessionFacade`, defined in `src/vfs/sync_session.py` beside its one reader,** holding the three members the twin reads: the kernel `_fs`, the verb hop `_result` and the shell's hop `_line`. The module already sits below `vfs.sync`, so the protocol needs no new module, and `sync.py` changes not at all, because `VirtualFileSystem` meets the protocol by shape and `ty` judges the call in `open_session` against it. `vfs.shell.programs.Router` is the same pattern beneath the router.
2. **`SessionFacade` is exported from `vfs` and drawn on `documentation/reference/python-api/sessions.md`,** because it is named in `Session.__init__`, a public signature, and the docs export refuses a public signature that names a type `vfs.__all__` does not export.
3. **The twin test reads the protocol as the facade by `STANDS_FOR = {"SessionFacade": "VirtualFileSystem"}`, beside `FAMILY`, applied to parameter annotations,** so the twins stay pinned and the edge goes.

## Tests

`tests/lint/test_code_shape.py::test_imports_point_down_the_ladder` and `::test_the_ladder_names_a_stale_entry_and_an_unplaced_module` fail with the allowlist entry removed and the code unchanged, and pass once the protocol replaces the import. `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins` fails once the annotation names `SessionFacade` and passes with `STANDS_FOR`. `scripts/docs.sh export` exits 0.

## One line

The sync session twin types its facade by a protocol beside it, and the ladder loses its one new exception.
