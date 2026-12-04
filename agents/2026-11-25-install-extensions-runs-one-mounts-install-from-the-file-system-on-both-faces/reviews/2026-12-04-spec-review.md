# Spec review: `install_extensions(path)` runs one mount's install from the file system, on both faces

Reviewed: [the spec](../spec.md), at commit `bd9bc4d1` of `dev`, the draft as written on 2026-11-25 against `27f3d24d`. Read with it: [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the constitution](../../../context/standards/constitution.md), `AGENTS.md`, [how we work](../../../documentation/maintainers/how-we-work.md), [how we name](../../../documentation/maintainers/how-we-name.md), [the database tutorial](../../../documentation/tutorials/keep-your-files-in-a-database.md), and the live tree at `bd9bc4d1`, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict; no question was put. Probes run: `wc -l` of the five modules the spec names and the size entries of `tests/lint/allowlist.py`; `git diff origin/dev...<branch>` over every open branch of `origin` for the files in the spec's scope; a scratch script that closes an `InMemoryStorage` and calls its `install_extensions`; a connection to the Postgres 19 test server with pgvector 0.8.7. Not reached: the docs site build, which `scripts/docs.sh check` runs and this review did not.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1, the signature and its place: holds. READ: `update_mount` takes `path` with no default and a keyword-only `authority` (`src/vfs/base.py:471-480`); `tests/base/test_mount_authority.py:41-44` pins the `authority` shape for every name in `MOUNT_METHODS`.
2. Decision 2, `path` is a mount point exactly: holds. READ: `normalize_mount_path(path, allow_root=True)` refuses `.vfs` anywhere (`src/vfs/mounts.py:151-169`) and `_require_mount` raises `ValueError` for a path with no mount and for an empty table (`base.py:2903-2909`), so a closed kernel raises as the decision says.
3. Decision 3, `read_write` at the mount point through `_require_mount_rights`: holds. READ: `base.py:2911-2932` and `rights_refusal` (`mounts.py:355-375`) say what the decision quotes.
4. Decision 4, no mount lock and no second judgment: holds, on the reason given. EXECUTED: a closed `InMemoryStorage` answers its `install_extensions` with a success, so a storage closed under the call answers a `Result` and does not raise; the spec lists this under Not checked (L2).
5. Decision 5, a `runtime_checkable` protocol: holds. READ: `close()` uses `isinstance(mount.storage, SupportsClose)` (`base.py:569`), and `SupportsRecordPlace` is now on `dev` (`src/vfs/storage/protocol.py:633`), so the precedent is landed and not only on a branch (M1).
6. Decision 6, the storage's `Result` returned through `with_mount`: holds. READ: `Result.with_mount` takes a `str` and stamps `source` on every error (`src/vfs/results/envelope.py:702-722`); `DatabaseStorage.install_extensions` answers a `Result` for every outcome (`src/vfs/storage/backends/database/backend.py:1177-1194`).
7. Decision 7, `MANAGEMENT_METHODS` gains the name: holds. READ: `src/vfs/ops.py:110-113`; `tests/test_sync.py:765-769` pins the six names.
8. Decision 8, the name and the naming page's row: holds. READ: the verb table at `documentation/maintainers/how-we-name.md:28-35` has no `install`.
9. Decision 9, the sync hop: holds. READ: `_await` is at `src/vfs/sync.py:741-747`, not `:709-715` (M1).
10. Decision 10, raise `base.py`'s size entry: does not hold. EXECUTED: `base.py` holds 3,222 lines and its entry is 3,222, and the entry may not be raised in this change, while four open branches set the same entry to 3,218, 3,211, 3,221 and 3,223 (H1).
11. Decision 11, the docstring: holds.
12. Decision 12, the changelog line: holds.

## Acceptance criteria, countable as written

1. `test_the_install_runs_on_the_mount_at_the_path_and_on_no_other`: countable, install counts per mount.
2. `test_a_storage_without_the_install_succeeds_with_nothing_done`: countable, no call recorded after the mount was added.
3. `test_the_storages_refusal_comes_back_in_the_result_with_its_mount`: countable, one error, its kind and its `source`.
4. `test_a_path_that_is_not_a_mount_point_raises_and_installs_nothing`: countable, four parameters and a count of 0.
5. `test_a_closed_kernel_raises_and_installs_nothing`: countable.
6. `test_on_sqlite_the_install_issues_no_create_statement`: countable once the attribute is named right. READ: `vector_version` is on `storage._host`, not on the storage (`tests/storage/database/test_sqlite_vec.py:126`) (L1).
7. `test_on_postgres_the_install_through_the_router_succeeds_and_first_touch_follows`: countable, and the leg is deselected without `VFS_TEST_POSTGRES_URL` (`tests/conftest.py:250`); the same attribute applies (L1).
8. The rights tests in `tests/base/test_mount_authority.py`: countable, kinds and counts, with a leak test for the `not_found` case.
9. `tests/storage/test_protocol.py::test_supports_install_extensions_is_optional_and_detected`: countable.
10. The three `tests/test_sync.py` edits: countable.
11. The size lint: countable, and held by H1's fix.

## The tests and the scope

- Scope: one pull request, green at its end, once H1 names where the lines are paid.
- Depends on: the storage's verb, built (READ, `backend.py:1177`); the two-engine spec, landed; unit 157-1, a draft that shares no code site. The open branches named under Builds on are stale (M1).

## Scale and the production posture

- Nothing grows with input. One dictionary read, at most one `holds` question, and one call to the storage's install, on a developer's act at deployment that rides none of the reference deployment's multipliers. No lock is taken at the router, so no read waits on the call there. The storage's own `CREATE EXTENSION IF NOT EXISTS` is unchanged by this spec.

## Constitution and AGENTS.md checks

- Primitives: Mount, composed; no sixth thing is added. The protocol is an optional storage member, as `SupportsClose` is.
- Articles touched: Article 2's one envelope carries the storage's outcome; the rights refusal stays a raise as on the sibling methods, and Choice 2 records the other side.
- Posture: no numpy, no designed cap, no statement added, imports at the top, no `assert` that validates, counts and never clocks.

## Premortem

1. The build lands and the size lint fails because the entry could not be raised, or it raises the entry and conflicts with every open branch on the same line: H1.
2. A builder trusts the line numbers and the counts of What the code does today and edits the wrong place, or believes `sync.py` and `protocol.py` hold their old sizes: M1.
3. The SQLite and Postgres tests read `storage.vector_version`, which does not exist, and fail for the wrong reason: L1.

## Findings, most severe first

1. **H1. The size entry of `base.py` cannot be raised** ([Decisions](../spec.md#decisions), decision 10): `base.py` sits at its entry, 3,222 (EXECUTED), and the change may not raise it. Consequence if built: the method and its docstring, about twenty lines, fail `test_a_listed_module_never_grows_and_an_unlisted_one_stays_under_the_ceiling`. Fix text: "The lines are paid inside `base.py`. `_require_mount` moves to `src/vfs/mounts.py` as `require_mount(mounts, mount_path)`, and the body of `_require_mount_rights` moves there as `require_mount_rights(mounts, mount_path, who, change)`; the router keeps `_require_mount_rights` as a two-line method that binds its default authority, so its three call sites stay as they are. The entry is lowered to the module's new exact count, and is never raised."
2. **M1. The tree has moved since `27f3d24d`** ([What the code does today](../spec.md#what-the-code-does-today), [Builds on](../spec.md#builds-on)): `base.py` holds 3,222 lines, not 3,090; `sync.py` 791, not 759; `protocol.py` 699, not 630; `update_mount` is at `base.py:471-537`, `_require_mount` at `:2903-2909`, `_require_mount_rights` at `:2911-2932`, `close()`'s protocol check at `:569`, `SupportsClose` at `protocol.py:589-599`, the storage's verb at `backend.py:1177-1194`, the engine's at `engine.py:257-288`, `_await` at `sync.py:741-747`, and the management tests at `tests/test_sync.py:430`, `:599` and `:765`; `SupportsRecordPlace` is on `dev` (EXECUTED and READ). Closes with: every citation re-read at `bd9bc4d1`.
3. **L1. `vector_version` is the host's** ([Tests](../spec.md#tests)): fix text: "and `storage._host.vector_version` is set", in both engine tests.
4. **L2. A closed storage answers** ([Not checked](../spec.md#not-checked)): fix text: "A closed `InMemoryStorage` answers `install_extensions` with a success (EXECUTED at `bd9bc4d1`): the engine is built again on use, so a mount removed and closed under the call answers a `Result` and raises nothing."

## Checked and found clean

The outcome, decisions 1 to 9 and 11 to 12, Cost, Left as it is, Scope's file list, the sync twin's forwarding, and the agent faces: the shell's `Router` protocol names verbs only, and no MCP package exists. The documentation edits are fixed word for word by the spec, so the build transcribes them. `sync.py`, `ops.py`, `protocol.py` and `mounts.py` are under the 1,000-line ceiling with room for what the spec adds to each (EXECUTED).

## Disposition

1. H1: fixed: decision 10 now pays the lines inside `base.py` by moving `_require_mount` and the body of `_require_mount_rights` to `src/vfs/mounts.py`, and lowers the entry to the new count. READ, confirmed.
2. M1: fixed: What the code does today and Builds on are re-cited at `bd9bc4d1`. READ, confirmed.
3. L1: fixed: both engine tests read `storage._host.vector_version`. READ, confirmed.
4. L2: fixed: Not checked records the probe. READ, confirmed.

## Verdict

Not yet: H1, M1. On `bd9bc4d1`.

2026-12-04, re-read on the amended draft over `bd9bc4d1`: Fit to build.
