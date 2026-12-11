# `versions` lists every body version of a file newest first, with writer, timestamp and diff size

Built on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe`. It is the second small spec of piece 1 in [this work directory](overview.md), serving [roadmap story K8](../../context/standards/roadmap.md) and updating [the 2026-11-25 draft](../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md) to today's typed-answer architecture (`#122`: `Outcome`, `Rows[T]`, `paths=` in) and to the 2026-12-09 rulings. It builds on [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md).

## The outcome wanted

A caller holding `read` on a file calls `versions("/notes.md", limit=2)` and receives a `Versions` answer holding `VersionRow` rows newest first — including the current live version — each carrying the version number, `vid`, `created_at` (edit timestamp), `actor`, `subjects`, `provenance`, `source_identity`, `grant_revision`, `source`, `size_bytes`, `content_hash`, and for text versions `lines_added` and `lines_removed`. When more versions remain, `answer.next_versions["/notes.md"]` carries the continuation token to pass as `after=`. An ETL caller passes `paths=[...]` for up to 10,000 files in one bounded call, receiving the newest version per file by default and a per-file continuation map for files with deeper history.

```python
page = await fs.versions("/notes.md", limit=2, authority=who)
# page.rows -> (VersionRow(version=4, actor="bob", lines_added=3, lines_removed=1, ...),
#               VersionRow(version=1, actor="alice", lines_added=10, lines_removed=0, ...))

run = await fs.cli("versions -n 2 /notes.md", authority=who)
# run.stdout (headerless TSV, matching Plan 9 history(1) and vfs grants):
# v4	2026-12-09T11:55:00Z	bob	+3 -1	148B
# v1	2026-12-09T11:50:00Z	alice	+10 -0	112B
# (binary rows print "-" in the diff column)
# run.stderr (only when another page remains, keeping stdout pipe-clean):
# versions: more: after=1.a9f0c1e2b3d4e5f6a7b8
```

## Builds on

- [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md), which stores one body-start row per body version (live and completed) in `vfs_versions` with attribution, `created_at`, `source`, `lines_added` and `lines_removed`.
- Landed on `dev`: typed answers (`Outcome`, `Rows[R]`, `ANSWERS`) in `src/vfs/results/envelope.py:147-630` and `src/vfs/results/__init__.py:81-113`, `Ranking(Rows[SearchHit])` in `src/vfs/results/ranking.py:23-43`, `EntryRow` and `ENTRY_ROW_MIRROR_OWNERS` in `src/vfs/models/entry.py:488-760`, `Op`/`READ_OPS`/`VERB_RUNGS` in `src/vfs/ops.py:38-190`, `PARAMS` in `src/vfs/params.py`, `ROW_TYPES`/`_DEFAULT_PROJECTION` in `src/vfs/results/projection.py:33-80`, and `StorageBackend`/optional `Supports*` protocols in `src/vfs/storage/protocol.py:580-660`.

## Terms

- **Version key (`after` token).** The canonical string `f"{version}.{vid}"` — positive decimal version number, a literal dot, and the 20-character lowercase hex vid of that entry at that version.
- **Eligible version row.** Any `vfs_versions` row of an admitted live file (both `body_is_live=True` and `body_is_live=False`).

## What the code does today

- `Op` has 26 verbs and no `"versions"` (`src/vfs/ops.py:38-65`); `READ_OPS` has 8 verbs (`src/vfs/ops.py:99-101`).
- `ANSWERS` maps each verb to one `Outcome` subclass (`src/vfs/results/__init__.py:81-113`). `Rows` keys set algebra by `row.path` alone (`src/vfs/results/envelope.py:614-630`), which would collapse two versions of the same file.
- `base.py` (3,364 lines), `backend.py` (1,689 lines), `reads.py` (1,047 lines) and `render.py` (1,119 lines) are each at their exact `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30-37`).

## The problem

`vfs_versions` rows exist on disk but no verb exposes them. Callers cannot inspect a file's history, see who edited it and when, see how large each text edit was, or discover which version numbers exist to pass to `read(path, version=N)`.

At the reference deployment of `AGENTS.md`, 150,000 verb calls a day and 10,000-file audit batches are the multiplier. A listing must never join `vfs_content` or `vfs_blobs`, must never scan a file's whole history to return one page, and must issue bounded set-based statements for batches.

## Decisions

1. **Add `VersionRow(EntryRow)` and `Versions(Rows[VersionRow])`.**
   - `VersionRow` in `src/vfs/models/entry.py` (or `src/vfs/models/version_row.py`, re-exported from `vfs.models` and `vfs`) subclasses `EntryRow` and adds the seven version-only fields:
     - `actor: str | None = None`
     - `subjects: tuple[str, ...] = ()`
     - `provenance: Provenance | None = None`
     - `source_identity: str | None = None`
     - `grant_revision: int | None = None`
     - `lines_added: int | None = None`
     - `lines_removed: int | None = None`
   - Keep `EntryRow` itself unchanged so `ls`, `stat`, `read`, `glob` carry zero attribution bloat. Register `VERSION_ROW_MIRROR_OWNERS` so the model drift test holds every mirror field in type-lockstep with `Version`.
   - `Versions(Rows[VersionRow])` in a new module `src/vfs/results/versions.py` (exported from `vfs.results` and `vfs`) adds `next_versions: dict[Path, str] = Field(default_factory=dict)`.
   - **Identity in `Versions` algebra:** Override `_row_key` / set-algebra (`|`, `&`, `-`) on `Versions` to key by `(row.path, row.vid)` so two pages or two versions of one file never collapse into one row. Mixing `Versions` with `Rows[EntryRow]` raises `TypeError` via the existing `_one_row_type` check. Set algebra clears `next_versions`; `filter` and `model_copy` keep it; `with_mount` / `without_mount` rebase only the map keys (`Path`), leaving tokens unchanged and dropping keys whose rebased path overflows `MAX_PATH_LENGTH`. `to_payload` / `from_payload` preserve `next_versions`.

2. **Register `"versions"` as an optional read-only op across all four faces.**
   - Add `"versions"` to `Op`, `READ_OPS`, `VERB_RUNGS` (`Needs("read")`), `ANSWERS` (`"versions": Versions`), `PARAMS` and `_DEFAULT_PROJECTION`.
   - Add optional `@runtime_checkable class SupportsHistory(Protocol)` in `src/vfs/storage/protocol.py` matching `SupportsRead.read` / `stat`:
     ```python
     async def versions(
         self,
         *,
         path: Path | None = None,
         paths: Sequence[Path] | None = None,
         after: str | None = None,
         limit: int | None = None,
         authority: Authority | None = None,
     ) -> Versions: ...
     ```
   - `DatabaseStorage` implements `SupportsHistory` and includes `"versions"` in `capabilities()`. On a mount whose storage lacks `"versions"`, the router returns `vfs.unsupported` with zero storage calls.
   - Public signature on `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession` and `Session` (sessions omit `authority` and supply their bound authority):
     ```python
     async def versions(
         self,
         path: str | None = None,
         paths: Sequence[str] | None = None,
         *,
         after: str | None = None,
         limit: int | None = None,
         authority: Authority | None = None,
     ) -> Versions: ...
     ```
   - Exactly one of `path` and `paths` is required (same `ShapeRule` as `read`/`stat`). `after` is valid only with single `path` (supplying `after` beside `paths` is `vfs.invalid` at ingress). `limit` is an integer in `1..INT_CEILING` (booleans rejected). Default `limit`: `HISTORY_PAGE_ROWS = 100` for single `path`, `HISTORY_BATCH_PAGE_ROWS = 1` for `paths` (`HISTORY_PAGE_ROWS` and `HISTORY_BATCH_PAGE_ROWS` declared in `src/vfs/results/versions.py`). An empty `paths=[]` succeeds with zero rows. Duplicate canonical paths in `paths` count once in first-occurrence order.

3. **List every body version newest first, including the current live head.** Decided 2026-12-09: a file just created returns `[v1]`; after an overwrite at v2, `versions` returns `[v2, v1]`; after a move at v3 and overwrite at v4, `versions` returns `[v4, v2, v1]`. Every row's exact `populated` mask is `frozenset({"path", "kind", "version", "vid", "content_hash", "size_bytes", "source", "created_at", "actor", "provenance", "source_identity", "subjects", "grant_revision", "lines_added", "lines_removed"})`. `path` is the file's current path, `kind` is `"file"`, `created_at` is the version's edit timestamp, `subjects` is the sorted tuple of subject names (empty tuple for `system`).

4. **Bind `after` continuation tokens to `(entry, mount)` via the minted `vid`.**
   - When a file has more than `limit` eligible versions (detected by fetching `limit + 1` rows), omit the lookahead row and set `next_versions[path] = f"{last_shown.version}.{last_shown.vid}"`. An exact final page sets no key.
   - Validate `after` syntax strictly before integer parsing: positive canonical decimal integer (no leading zeros, max digits of `INT_CEILING`, value `1..INT_CEILING`), `.`, and `is_vid(vid_part)`. Reject malformed tokens as `vfs.invalid` at ingress before touching storage.
   - Inside storage, after admitting the live file at `path`, mint `vid_of(mint, entry_key, boundary_version)` and compare to the token's `vid`. A mismatch (foreign entry or foreign mount) returns `vfs.invalid` with detail `"version key belongs to another file; start again"`. Never route by token; passing a token to the same entry after a `move` succeeds once re-authorized at the new path. Fetch labels with `version_number < boundary_version`.

5. **Admit the live file at `read` before reading any version or subject row.** Use the same `_viewed` snapshot, ancestor classification, directory check and rights check as point `read` (`src/vfs/storage/backends/database/reads.py`): hidden and absent paths return identical `vfs.not_found`, list-only returns `vfs.permission_denied`, anonymous under `none` returns `vfs.unauthenticated`, a directory returns `vfs.wrong_kind`, a deleted file at its former name returns `vfs.not_found` (with `vfs.trashed` hint only for a visible tombstone), and explicit `/.vfs/trash/...` addresses return `vfs.not_found` without confirming a tombstone. Historic subjects never grant access.

6. **Use set-based, body-free SQL in a new module `src/vfs/storage/backends/database/history.py`.**
   - Resolve distinct live paths in `membership_budget` slices, selecting `entry_id`, `path`, `kind`, `owner_id`, `everyone_level` and `version` (never joining `vfs_content` or `vfs_blobs`). Classify unresolved paths via existing miss/ancestor/trash probes.
   - Single admitted file: one primary-key seek on `vfs_versions` (`WHERE entry_id = :id [AND version_number < :after] ORDER BY version_number DESC LIMIT :limit_plus_1`), selecting only metadata columns (never `content`, `version_diff`, `data`).
   - Batch of admitted files:
     - Postgres: `LATERAL` limited primary-key seek per admitted `entry_id` (`LIMIT :limit_plus_1`).
     - SQLite / generic floor: correlated descending floor subquery locating the `(limit + 1)`-th label per `entry_id` (or floor 1), range-joining back to `vfs_versions` on `(entry_id, version_number >= floor)` — bounded by page width, never scanning full history and never issuing one statement per file.
   - Subjects: load `vfs_version_subjects` only for emitted `(entry_id, version_number)` pairs, ordered by `(entry_id, version_number, principal_id)`, sliced by `tuple_in` / `arm_budget`.
   - Group emitted rows in the caller's input path order, newest first within each path.

7. **Render edit timestamp, actor, diff size and size by default (no hash noise).**
   - Add `VersionRow` to `ROW_TYPES` (`src/vfs/results/projection.py:33`).
   - Register `_DEFAULT_PROJECTION["versions"] = ("path", "version", "created_at", "actor", "lines_added", "lines_removed", "size_bytes")`. `content_hash` stays populated on every `VersionRow` and selectable via `projection=`, omitted from default text to avoid 64-character token noise.
   - Render Python text output as a Markdown table with column headers via a helper in `src/vfs/results/versions.py` (keeping `render.py` at or below its `MODULE_LINE_BASELINE` of 1,119 lines): format `lines_added`/`lines_removed` cleanly, format `created_at` in ISO-8601 UTC, and append one continuation line per key in `next_versions` (`more: <path> after=<token>`).

8. **Expose a `versions` shell builtin in `src/vfs/shell/programs.py`.** Register `"versions"` in `USAGE`, `_HELP` and `PROGRAMS` beside `grants`, following Plan 9 `history(1)` (`../plan9/sys/man/1/history`) and Unix `grants`:
   - Usage: `Usage: versions [-n LIMIT] [--after=KEY] PATH`
   - Options: `-n` / `--limit=LIMIT` (positive integer), `--after=KEY` (continuation token), `--help` (prints usage and column descriptions `VERSION DATE ACTOR DIFF SIZE`, exits 0).
   - Output: headerless tab-separated lines on `stdout` (one line per version, so `wc -l`, `head -1` and `cut` work natively): `v<version>\t<created_at_iso_utc>\t<actor>\t<+added -removed or ->\t<size_bytes>B` (omitting `content_hash` from default output). When `result.next_versions` holds a key for the path, print `versions: more: after=<token>\n` to `stderr` so an agent sees how to resume without polluting `stdout`.
   - Errors follow the `grants` builtin: misuse exits 2 with usage; refusals print `versions: <path>: <reason>` on `stderr` and exit 1.

9. **Respect `MODULE_LINE_BASELINE`.** Keep `base.py`, `backend.py`, `reads.py` and `render.py` at or below their committed baselines in `tests/lint/allowlist.py` by putting history queries in `src/vfs/storage/backends/database/history.py`, result/render helpers in `src/vfs/results/versions.py`, and trimming/delegating any thin wrapper code.

## Cost

- **Per verb call** (150,000 calls/day): one nonempty single-file `versions()` page issues 3 data statements past the rights gate (entry lookup, primary-key `LIMIT L+1` version seek, subjects lookup for returned rows) and reads zero body columns.
- **Per batch** (10,000-file default audit batch, `limit=1`): `ceil(10_000 / membership_budget)` = 1 entry statement, 1 batch version seek statement, and 1 chunked subjects statement on SQLite and Postgres (`membership_budget = 32,668`).
- **Per lock:** Read-only transaction; waits on no writer and no rights change.

## Left as it is

- Reading a prior version's body (`read(path, *, version=N)`) lives in [03-prior-version-read.md](03-prior-version-read.md).
- MCP tool registration for `versions` joins when Spec 1's tool registry lands.
- Actor/time filters are out of scope for 0.1.0.

## Tests

Write these tests before implementation, running the contract across memory, SQLite file and Postgres legs:

- `tests/models/test_models.py::test_version_row_mirrors_version_fields` — type-lockstep drift pin on `VersionRow` mirrors.
- `tests/results/test_versions.py::test_versions_algebra_wire_and_render` — `(path, vid)` union/intersection/difference, mixed-row-type `TypeError`, `next_versions` rebase/overflow/clear-on-algebra, `to_payload`/`from_payload` round-trip, default render showing timestamp, actor, `+added -removed`, size, hash and continuation lines.
- `tests/test_ops.py` & `tests/test_params.py::test_versions_param_validation` — `"versions"` in `Op`/`READ_OPS`/`VERB_RUNGS`/`ANSWERS`; `path` xor `paths`, `after` forbidden with `paths`, malformed `after` rejected before storage, `limit` bounds and bool rejection.
- `tests/support/history_contract.py::HistoryContract::test_versions_pages_newest_first_including_live_head` — 25 body versions drain as 10, 10, 5 with two continuations and zero repeats; exact multiple sets no `next_versions`; v1-only file returns `[v1]`; metadata/move gaps produce no extra rows; edit timestamp and `+added/-removed` match every write; zero body columns fetched.
- `tests/support/history_contract.py::HistoryContract::test_versions_batch_slices_and_statement_counts` — multi-file batch with duplicates, default `limit=1`, explicit `limit=3`, lowered budgets forcing multiple slices, statement count pins on SQLite and Postgres.
- `tests/support/history_contract.py::HistoryContract::test_versions_rights_isolation_and_key_binding` — hidden vs absent identical `not_found`, list-only `permission_denied`, anonymous `unauthenticated`, directory `wrong_kind`, deleted path + trash address `not_found`, foreign-file `after` token refused with `"version key belongs to another file; start again"`, token survives `move` of same entry, zero version/subject queries for denied paths.
- `tests/base/test_history.py::test_versions_routes_across_mounts_and_refuses_incapable_mount` — all four faces (`AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, `Session`), two mounts in interleaved order, path rebasing on rows and `next_versions`, incapable mount returns `vfs.unsupported`.
- `tests/shell/test_programs.py::test_versions_builtin_prints_tab_rows_and_pages_with_after` — `versions /notes.md`, `versions -n 2 /notes.md`, resuming with `--after=...`, binary `-` diff column, piping through `cut`, `--help`, misuse exit 2, and rights refusal exit 1.

## Scope

In: `src/vfs/{ops,params,base,session,sync,sync_session,__init__}.py`, `src/vfs/models/{entry,__init__}.py`, `src/vfs/results/{__init__,versions,projection,render}.py`, `src/vfs/shell/programs.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/{backend,history}.py`, and tests above.

Out: `read_versions` and `read(path, *, version=N)` ([03-prior-version-read.md](03-prior-version-read.md)), MCP server registration (Spec 1).

## Not checked

Postgres query-plan verification on `LATERAL` batch seeks and full `scripts/ci.sh` await implementation and CI.

## One line

`versions()` exposes every body version of a file newest first in bounded, body-free pages with writer attribution, edit timestamp and text diff size.
