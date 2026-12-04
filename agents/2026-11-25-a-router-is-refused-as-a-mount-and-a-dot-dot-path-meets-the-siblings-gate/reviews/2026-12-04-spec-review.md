# Spec review: A router is refused as a mount, and a `..` path meets the sibling's gate

Reviewed: [the spec](../spec.md), the draft written on 2026-11-25 against `dev` at `27f3d24d`, read on the branch `a-router-is-refused-as-a-mount-and-a-dot-dot-path-meets-the-siblings-gate` cut from `origin/dev` at `bd9bc4d1`, at reduced depth (a 25-minute box, all thirteen steps of the spec review procedure reached, the premortem kept to three lines). Read with it: [AGENTS.md](../../../AGENTS.md), [the constitution](../../../context/standards/constitution.md), and the live tree. Not read: any summary of the spec or account of how it was written; no expected verdict was given. Labels: EXECUTED means run on the tree at `bd9bc4d1`; READ means the file cited was read; INFERRED means reasoning.

Probes, kept under [probes/](../probes/): [kernel_as_storage.py](../probes/kernel_as_storage.py) hands each face and a subclass to every intake; [dot_dot_faces.py](../probes/dot_dot_faces.py) runs every mutating op, the batch write, the grant writes, the session, the synchronous face and the shell through `..` into a read-only sibling and into a sibling the caller holds no grant on; [dot_dot_as_system.py](../probes/dot_dot_as_system.py) runs the listing spellings as the system caller, to tell a rights answer from a routing one.

## Decisions, one line each

1. Refuse a kernel, build no adapter: holds; the glossary's rule at `documentation/reference/glossary.md` and the `glob` crash (EXECUTED: `TypeError ... unexpected keyword argument 'patterns'` after `add_mount(AsyncVirtualFileSystem(), "/n")` and after `add_mount(RecorderFS(), "/n")`) are its reason.
2. The refusal is the first test inside `require_storage`: holds; the three callers are now at `src/vfs/base.py:300`, `:399` and `:720` (READ), not the lines the spec cites.
3. A nominal check by a marker both faces inherit: holds; `src/vfs/mounts.py` still imports nothing of `vfs.base` or `vfs.sync` (READ), and `vfs.sync` imports `vfs.base` at run time (`src/vfs/sync.py:33`, READ).
4. `Kernel` in `src/vfs/mounts.py` with `__slots__ = ()`, exported from nowhere: holds; `VirtualFileSystem` declares `__slots__` at `src/vfs/sync.py:104` (READ), so an unslotted base would give it a `__dict__` (INFERRED).
5. The two class statements and the two imports: holds; `src/vfs/sync.py` imports `vfs.mounts` names only under `TYPE_CHECKING` today (`:47`, READ).
6. The `TypeError` text: holds; it matches the structural message's shape at `src/vfs/mounts.py:143` (READ).
7. The kernel test before the structural test: holds; EXECUTED: the asynchronous face passes the structural test and is accepted, the synchronous face fails it with the read-family words.
8. The `..` rule pinned by two `write` tests: holds as far as it goes, but it pins one verb where the rule is the router's for every verb; see M2.
9. Each test names its mutation: holds; EXECUTED: deleting `resolved.pop()` from `normalize_path` turns every new kernel-path `..` test red; the shell's own `..` resolution is not reached by that mutation (see Checked and found clean).
10. README bullet and docstrings: holds; the README still holds the dead link at `README.md:141` (READ).
11. `src/vfs/base.py`'s size entry: the figure is stale; the entry is 3,222 today (`tests/lint/allowlist.py:27`, READ), not 3,090; see M1.
12. Tests beside their neighbours: holds; the facade's neighbour is now at `tests/test_sync.py:599` (READ).

## Acceptance criteria, countable as written

Every criterion in the spec's Tests section names a file and a node id and counts calls, rows or threads; none names a clock (READ). The admission tests were written as the spec gives them and seen red on the tree (EXECUTED: 12 failed, the session test passed, `tests/test_sync.py` failed to import `vfs.mounts.Kernel`).

## The tests and the scope

One landing, green at its end (INFERRED). Dependencies: the commits that gave `require_storage` its one home, landed (READ); nothing unbuilt.

## Scale and the production posture

Nothing rides a verb call, a write, an index visit or a batch: one `isinstance` per mount change (READ, `src/vfs/mounts.py:140-148`). The `..` work adds tests only; the canonical path is computed once at the router's ingress by `resolve_path` (`src/vfs/paths.py:396-427`, READ), so no statement is added per path element.

## Constitution and AGENTS.md checks

The spec manipulates the Mount primitive and adds no first-class thing (READ). The marker holds no behaviour. Imports stay at the top. The refusal is a constructor-time `TypeError`, a programming error at a management call, as the structural refusal beside it already is; no verb gains a raise.

## Premortem

1. A subclass of a face that overrides the verbs to the storage protocol's names, written as an adapter, is refused by the nominal check; the spec's choice 3 accepts this, since no adapter exists and a storage that wraps a kernel is the planned shape (INFERRED).
2. A later change to the verb funnel judges a path as typed on some verb the spec's two `write` tests do not reach, and nothing fails: M2.
3. The build edits the size allowlist to the stale figure the spec states and the lint fails: M1.

## Findings, most severe first

M1. [What the code does today](../spec.md#what-the-code-does-today) and decisions 2, 11 and 12 cite line numbers and a size figure from `27f3d24d` that are false at `bd9bc4d1`: `require_storage`'s callers are at `src/vfs/base.py:300`, `:399`, `:720`; `src/vfs/base.py` is held at 3,222 lines; the facade's neighbour test is at `tests/test_sync.py:599`. The decisions do not rest on the numbers, so the defect is the citation, not the design. Closed by the amended spec citing the tree it is built on.

M2. [Decision 8](../spec.md#decisions) pins the `..` rule with two `write` tests, while the rule is the router's for every verb that takes a path and for both kinds of gate, a mount's `permissions` and a caller's grants. EXECUTED today: every op in `MUTATING_OPS`, the batch write, `grant`, `revoke` and `set_posture` through `/mine/../course` are refused `read_only` at the `/course` path with no call on either storage, and the out-of-read-only direction dispatches once on `/mine`; with no grant on `/course`, `read`, `stat`, `edit` and `delete` answer `not_found`, `write` and `mkdir` answer `permission_denied` at the `/course` path, `ls`, `tree`, `glob` and `grep` with a `..` scope show the caller nothing while the system caller sees `/course/secret.md`, the session's `write` answers `permission_denied`, the synchronous face answers `read_only`, and the shell's `cat ../course/secret.md` and `echo x > ../course/x.md` from `/mine` both exit 1. The behaviour holds; only the pin is narrow. Closed by a test per verb family, both gates, and the session and shell faces.

L1. [Not checked](../spec.md#not-checked) lists `ruff`, `ty` and the mutations as unrun; fix text: the build records each under "As built".

## Checked and found clean

The kernel refusal is not built on `dev`: EXECUTED, `AsyncVirtualFileSystem(storage=AsyncVirtualFileSystem())` and `add_mount(RecorderFS(), "/n")` are accepted, the latter after `holds`, `mkdir`, `stat`, `ls` on the root; `VirtualFileSystem(storage=AsyncVirtualFileSystem())` is accepted and starts a loop thread; `add_mount(AsyncVirtualFileSystem())` with no path raises `ValueError: add_mount needs a path or a named storage`; the synchronous face is refused everywhere with the read-family words; an `AsyncSession` is refused with the read-family words.

The `..` half is already true on `dev` on every face probed (M2); the spec's build for it is tests only, as it says.

Every caller-supplied path passes `resolve_path` before routing (READ, `src/vfs/base.py:810`, `:1036`, `:1954`, `:2016`, `:2083`, `:2215`, `:2296`, `:2364`, `:2476`), and `resolve_path` normalizes before it validates (READ, `src/vfs/paths.py:417-418`), so the mount is chosen and rights are judged on the canonical path; the normalization is one pass over the string with no statement per element.

The shell resolves `..` against its working directory before calling a verb: EXECUTED, its line test still passes with `resolved.pop()` deleted from `normalize_path`, so the shell face carries two resolutions, its own and the kernel's.

A `glob` whose pattern holds `..` (`glob("/mine/../course/*.md")`) matches nothing, for the system caller too (EXECUTED). It refuses rather than permits, so it is no leak; it is a silent empty answer rather than a classified one, outside this spec, and is written as a draft of its own.

## Disposition

M1: fixed: the amended spec cites the tree at `bd9bc4d1` and the size entry is set to its exact new count in the build.

M2: fixed: decision 8 and the Tests section now pin every verb family through `..`, against a read-only sibling and against a sibling the caller holds no grant on, on the kernel, the session and the shell.

L1: fixed: "As built" records the gates run and the mutations applied.

## Verdict

Not yet: M1 (stale citations) and M2 (the `..` pin covers one verb).

2026-12-04, re-read on the amended draft: Fit to build.
