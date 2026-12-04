# Spec review: The sync session twin imports nothing above it

Reviewed: [the spec](../spec.md), as drafted on 2026-11-21 and read at `origin/dev` `bd9bc4d1`. This review is not a fresh reading: the same run wrote it, then amended the spec and built it, so a fresh code review is still owed before the branch reaches `dev`. Read with it: [AGENTS.md](../../../AGENTS.md) (Imports, Tooling), `src/vfs/sync_session.py`, `src/vfs/sync.py`, `src/vfs/__init__.py`, `tests/lint/allowlist.py`, `tests/lint/test_code_shape.py`, `tests/test_sync.py`, `scripts/docs_export.py` and `documentation/reference/python-api/sessions.md`. Probes: the allowlist entry is present on `dev` (EXECUTED, `tests/lint/allowlist.py:19`); removing it turns `test_imports_point_down_the_ladder` red with `src/vfs/sync_session.py:29: vfs.sync_session imports vfs.sync, which sits above it` (EXECUTED); the only name `vfs.sync_session` takes from `vfs.sync` is `VirtualFileSystem`, under `TYPE_CHECKING`, as the annotation of `Session.__init__`'s `fs` (READ, `sync_session.py:29`, `:47`); a protocol named in that signature and not exported makes `scripts/docs.sh export` refuse (EXECUTED). The box was 25 minutes; all thirteen steps were reached.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1, a protocol on a lower rung types the back-reference: holds as a direction; it counts two members where the twin reads three, and it leaves the protocol's name and home undecided (H1, H2).
2. Decision 2, the twin test reads the protocol as the facade by a mapping beside `FAMILY`: holds. READ: `_normalized` in `tests/test_sync.py` maps annotations through `FAMILY`; the mapping's name and contents are not given (L1).

## Acceptance criteria, countable as written

1. "The layer lint passes with the allowlist entry removed": countable once the node ids are named (M1). EXECUTED: both ladder tests fail with the entry removed and the code unchanged.
2. "The twin test passes": countable, `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins`. EXECUTED: it fails once the annotation changes and before the mapping exists.
3. Missing: the docs export, which judges every public signature, is named by no criterion (H2).

## The diagram and the scope

No Architecture section and no diagram; the change moves no component across a page, so none is asked for (note). Scope is one landing: about twenty lines are added to `sync_session.py` and two changed, two lines are added to `vfs/__init__.py`, two to the sessions page, and `sync.py` changes not at all (INFERRED, structural typing; EXECUTED, `ty` judges the call `Session(self, authority)` in `open_session` against the protocol and fails when a protocol member is renamed).

## Scale and the production posture

Nothing grows with input: a type annotation and a protocol class. No statement, loop or structure is added. Clean.

## Constitution and CLAUDE.md checks

No primitive is touched. Imports stay at the top; the cycle is broken by moving the type down, never by a deferred import. No size entry rises: `sync_session.py` grows by 20 lines to about 415, under the 1,000-line ceiling (EXECUTED, `wc -l`).

## Premortem

1. The protocol is named in a public signature and the docs gate refuses it: H2.
2. The protocol omits a member the twin reads, so `ty` passes on the protocol and fails on `Session.cli`: H1.
3. The twin test is widened so far that it no longer pins the constructor: L1 keeps the mapping to one entry, applied to parameter annotations.

## Findings, most severe first

- **H1.** [Decision 1](../spec.md#decisions) says the twin reads two members, the kernel and the verb hop; it reads three: `_fs` (`sync_session.py:49`), `_result` (`:395`) and `_line`, the shell's hop (`:363`). Built as written, `ty` refuses `self._facade._line`. Fix text: "holding the three members the twin reads: the kernel `_fs`, the verb hop `_result` and the shell's hop `_line`".
- **H2.** [Decision 1](../spec.md#decisions) leaves the protocol's name and module to the build, and the name lands in `Session.__init__`, a public signature. `scripts/docs_export.py` refuses a public signature naming a type `vfs.__all__` does not export (EXECUTED: `docs export refused: public signatures name types that vfs.__all__ does not export: vfs.sync_session.Facade, named by vfs.Session.__init__`). Fix text: the protocol is `SessionFacade`, defined in `src/vfs/sync_session.py` beside its one reader, as `vfs.shell.programs.Router` sits beneath the router; it is exported from `vfs` and drawn on `documentation/reference/python-api/sessions.md`.
- **M1.** [Tests](../spec.md#tests) names no node id or command. Evidence that closes it: the two ladder tests, the twin test and `scripts/docs.sh export` named with their outcome.
- **L1.** [Decision 2](../spec.md#decisions) names no mapping. Fix text: "`STANDS_FOR = {\"SessionFacade\": \"VirtualFileSystem\"}`, beside `FAMILY`, applied to parameter annotations".

## Checked and found clean

The entry still stands on `dev` and admits exactly this one edge (EXECUTED). No other module imports `vfs.sync_session` but `vfs.sync` (EXECUTED, a search of `src/`, `tests/`, `scripts/`). `Session` and `VirtualFileSystem` stay importable from `vfs` and from `vfs.sync` (READ, `vfs/__init__.py:30`, `tests/test_sync.py:36`). `sync.py` needs no edit, which matters because several open branches touch it.

## Verdict

Not yet: H1, H2, M1.

2026-12-04, re-read on the amended spec: Fit to build. H1, H2, M1 and L1 are answered in the spec's Decisions and Tests, READ, confirmed.
