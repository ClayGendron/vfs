# Spec review of The sync session twin imports nothing above it

A light review, following `.claude/skills/spec_review/SKILL.md` in short form, of the draft at `bd9bc4d1` on branch `an-interrupted-sync-call-closes-the-coroutine-it-never-ran`. The box was 15 minutes, shared with one other spec. EXECUTED means run; READ means the file cited was read; INFERRED means reasoned.

## Claims against the tree

- `sync_session.py` imports `vfs.sync` under `TYPE_CHECKING`: holds, READ, `src/vfs/sync_session.py:29`.
- The allowlist admits the edge: holds, READ, `tests/lint/allowlist.py:19`, and the ladder places `vfs.sync_session` one rung below `vfs.sync`, `tests/lint/test_code_shape.py:74-75`.
- The twin test pins the constructor's annotation as `VirtualFileSystem`: holds, READ, `tests/test_sync.py:41` and `_normalized`, and the `_assert_twins(AsyncSession.__init__, Session.__init__)` line of the test.
- Decision 1, "the two members the twin reads": does not hold, READ; the twin reads three, `_fs`, `_result` and `_line`.

## Findings

- **H1** Decision 1 makes the docs export refuse the tree. EXECUTED: `scripts/docs_export.py --out` over a copy of the tree at `bd9bc4d1` exported 60 names; over the same copy with `Session.__init__` typed by a private `_Facade(Protocol)` in `sync_session.py` and the `vfs.sync` import gone, it refused with "public signatures name types that vfs.__all__ does not export: vfs.sync_session._Facade, named by vfs.Session.__init__". `tests/scripts/test_docs_export.py` runs that export over the live tree, so the suite goes red too. READ: any protocol that passes must be reached by a name in `vfs.__all__` and drawn on an API page, which adds a public name and changes the constructor the reference shows. That is a change to the public surface, not a lint cleanup, and it is not taken without a decision on the public surface.
- **M1** Decision 1 names two members where the twin reads three. Amended in the spec.
- **M2** No test was named, and the docs gate was not among the checks. Amended: the tests are named, the docs export among them.

## Disposition

M1 and M2 are amended into the spec. H1 is recorded in the spec as a finding with three choices left open: export the protocol, keep the edge with its reason, or change the docs export's rule for constructors. None is built.

## Verdict

Not yet: the outcome needs a public surface change or a decision to keep the edge, and that choice is made before the build.
