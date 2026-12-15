# Part 9 Implementation Plan: Three Reference Pages Held to Their Tables and Queries

## Goal and Scope

Complete [Part 9 of Spec 2](../part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md) (Decisions 1 through 10) together with Part 8's deferred reference-page requirements ([Part 8 spec](../part-8-a-calls-row-is-kept-a-year-and-removed-by-destroy-and-a-host-may-keep-no-log.md)):

- Finalize the three hand-written reference pages (`documentation/reference/call-log.md`, `documentation/reference/rights-history.md`, `documentation/reference/trash-history.md`) in Decision 2's nine-section order with all 23 queries of Decision 7, exact shown results (`text` fences) for all 18 deterministic queries, runnable `python` ULID-conversion fences and Decision 8's 32-hex-digit parity note on all three pages, and Part 8's lifetime/off-switch/manual-delete prose on `call-log.md`.
- Add the three glossary entries (`Call log`, `Rights history`, `Trash history`) to `documentation/reference/glossary.md` and `documentation/reference/glossary.json`, update `tests/scripts/test_docs_export.py::test_the_real_glossary_exports`, and link the three pages and glossary entries (at first use) from `documentation/how-to/take-vfs-to-production.md`.
- Build the page parser and result formatter (`tests/support/pages.py`), the single shared scripted run (`tests/support/records_run.py`), the page-verification suite (`tests/documentation/test_record_pages.py`), and the support unit tests (`tests/test_pages_support.py`), running on SQLite and live PostgreSQL (`asyncpg` and `psycopg`).
- Zero changes under `src/`.

## Prior Art and Verified Constraints

- **Live tables (`src/vfs/models/kernel_rows.py`, `src/vfs/models/rows.py`):**
  - Call Log (`build_kernel_tables()`): `vfs_calls` (36 columns; PK `call_id`; indexes `ix_vfs_calls_started_at`, `ix_vfs_calls_actor`), `vfs_call_subjects` (3 columns; PK `call_id, principal_id`; index `ix_vfs_call_subjects_principal`), `vfs_call_writers` (10 columns; PK `writer`), `vfs_call_losses` (7 columns; PK `writer, episode`). Total: 4 tables, 56 columns, 4 PKs, 3 secondary indexes.
  - Rights History (`build_vfs_tables()`): `vfs_rights_history` (15 columns; PK `revision, ordinal`), `vfs_rights_history_subjects` (3 columns; PK `revision, ordinal, principal_id`; index `ix_vfs_rights_history_subjects_principal`). Total: 2 tables, 18 columns, 2 PKs, 1 secondary index.
  - Trash History (`build_vfs_tables()`): `vfs_trash_history` (8 columns; PK `change_id`; indexes `ix_vfs_trash_history_actor`, `ix_vfs_trash_history_call`), `vfs_trash_history_subjects` (2 columns; PK `change_id, principal_id`; index `ix_vfs_trash_history_subjects_principal`), `vfs_trash_history_entries` (5 columns; PK `change_id, entry_id`; indexes `ix_vfs_trash_history_entries_entry`, `ix_vfs_trash_history_entries_path`). Total: 3 tables, 15 columns, 3 PKs, 5 secondary indexes.
  - Grand total: 9 tables, 89 columns, 9 primary keys, 9 secondary indexes.
- **Navigation (`documentation/navigation.json`):** The Reference tab already contains the `"Records Read with SQL"` group directly after `"Planned API"` with `["/reference/call-log", "/reference/rights-history", "/reference/trash-history"]`. `documentation/reference/` holds 9 children (under the limit of 16).
- **Docs site renderer (`docs-app/src/lib/docs/markdown.server.ts`, `docs-app/src/lib/highlighter.ts`, `tests/scripts/test_docs_site.py`):**
  - `markdown.server.ts` refuses raw HTML blocks (`"html"` tokens), which includes `<!-- skip: next -->`. Because all 23 queries across the three pages execute (22 on both engines, 1 `-- Postgres` only), none of the three published pages emits `<!-- skip: next -->`; `tests/support/pages.py` still parses `<!-- skip: next -->` per Decision 6 and pins it in `tests/test_pages_support.py`.
  - `highlighter.ts` highlights `sql` and `python` fences and renders `text` fences as plain unhighlighted text lines.
  - `tests/scripts/test_docs_site.py` enforces `<= 64` characters per line for every non-`text` code fence across `documentation/`.
  - `markdown.server.ts` enforces unique heading anchors per page and a single `#` title heading.
- **Glossary validation (`documentation/maintainers/how-we-document.md`, `scripts/docs_export.py`, `tests/scripts/test_docs_export.py`):**
  - `glossary.md` and `glossary.json` must list the exact same terms in exact alphabetical order.
  - Each `glossary.json` entry has only keys `term`, `summary` (plain text, `<= 25` words, ending in `.`, no links), and `types` (`[]` for all three record terms).
  - Each `glossary.md` description names the term in its first paragraph and links every other glossary term it uses.
  - `tests/scripts/test_docs_export.py::test_the_real_glossary_exports` asserts the exact list of glossary terms and `related` lists for `Entry`, `Mount`, and `Page`, so adding the three terms requires updating those expected lists.
- **Event-loop scoping and SQLite guards (`tests/conftest.py`, `tests/support/server_schemas.py`):**
  - `pytest-asyncio` uses function-scoped test loops (`asyncio_default_test_loop_scope=function`), and `_dispose_test_local_storages` is function-scoped `autouse=True`.
  - The session-scoped `built_run` fixture is synchronous: it creates one SQLite file or one Postgres schema (`server_schema`), builds the run once via `asyncio.run(build_records_run(...))`, closes the file system and storage cleanly, and yields a `BuiltRun`.
  - Each test opens a fresh bare `create_async_engine(built_run.url)` on its own loop (avoiding SQLite's explicit `BEGIN` read-then-write guard on `SQLiteStorage._host.engine`), sets `search_path` on Postgres, executes every `sql` fence inside an explicitly rolled-back savepoint (`async with conn.begin_nested() as nested: ... await nested.rollback()`), and disposes the engine in `finally:`.
- **Probe model and plan-review fixes (`probes/part_9_a_page_held_to_its_tables_and_its_queries.py`, `plan-reviews/part-9-plan-review.md`):**
  - `as_shown` handles empty `rows == []` without `TypeError`.
  - `type_word` requires `DateTime.timezone is True` so naive `DateTime` fails.
  - One shared single-pass SQL scanner handles `'...'` (`''`-escaped) literals and `--...\n` comments for both `split_sql` and `extract_bind_names`.
  - Schema validators catch duplicate columns, duplicate `(table, index)` entries, and short table rows without `IndexError`.
  - `tables_on` and `fences` share one exact `` ``` `` / `~~~` fence matcher (matching marker character, closing length `>=` opening length, no info string on close).
  - `run_page` scopes `checks` and `not_run` per page, stops `shown` lookup at heading boundaries (`itertools.takewhile`), rejects empty/comment-only SQL fences, rejects duplicate same-engine SQL fences under one heading, binds parameters via SQLAlchemy `bindparam(..., type_=...)` (`ULIDKey`, `DateTime(timezone=True)`, `BigInteger`), and calls `await nested.rollback()` explicitly before exiting every savepoint.

## File-by-File Design

### 1. `tests/support/pages.py` (new)

Pure page-reading, schema-comparison, formatting, and SQL/Python fence execution helpers:

- **Constants and types:**
  - `CODE_WIDTH: Final = 64`
  - `TYPE_WORDS: Final[tuple[tuple[type, str], ...]]` mapping `ULIDKey -> "id"`, `BigInteger -> "big integer"`, `Integer -> "integer"`, `Boolean -> "boolean"`, `DateTime -> "time"` (only when `column.type.timezone` is true), `BytewiseString | String | Text -> "text"`. (`BigInteger` precedes `Integer` because `BigInteger` subclasses `Integer`.)
  - `class Fence(NamedTuple)`: `language: str`, `body: str`, `heading: str`, `skipped: bool`.
  - `class BindValue(NamedTuple)`: `value: object`, `type_: TypeEngine[Any] | None = None`.
  - `class SqlResult(NamedTuple)`: `columns: tuple[str, ...]`, `rows: tuple[tuple[object, ...], ...]`, `rowcounts: tuple[int, ...]`.
  - `SqlCheck = Callable[[SqlResult], bool]`.
- **Shared fence matcher and Markdown readers:**
  - `_fence_open(line: str) -> tuple[str, int, str] | None` and `_fence_close(line: str, marker: str, width: int) -> bool`: shared by both `fences()` and `tables_on()`, recognizing `` ``` `` and `~~~` (3+ identical characters; closing fence has matching character, length `>=` opening width, and trailing whitespace only).
  - `fences(page: str) -> list[Fence]`: tracks current heading (`#` lines) ONLY outside fences; recognizes `<!-- skip: next -->` outside fences and resets `skip` on headings or after attaching to the next fence.
  - `tables_on(page: str) -> dict[str, list[list[str]]]`: ignores all lines inside fences using the shared fence matcher; keys Markdown tables by the heading they sit under (stripping leading `#`, surrounding whitespace, and surrounding backticks); strips the header row and alignment rule row (`|---|...|`); splits each data row into stripped cells.
- **Schema comparison helpers (for the four distinct schema tests in `test_record_pages.py`):**
  - `type_word(column: Column[Any]) -> str`: returns the word plus `", key"` when `column.primary_key`, or an explicit diagnostic string for any unsupported type or naive `DateTime`.
  - `column_order_disagreements(page: str, live: Sequence[Table]) -> list[str]`: checks every live table has a column table under its name, no row is short (`len(row) < 4`), no column is duplicated, every live column is present, no extra column is listed, and order matches `in_code` exactly.
  - `column_metadata_disagreements(page: str, live: Sequence[Table]) -> list[str]`: checks every row has `>= 4` cells and each listed column's type word, primary-key marker, and `"yes"`/`"no"` null rule match `live`.
  - `description_disagreements(page: str, live: Sequence[Table]) -> list[str]`: checks every row has `>= 4` cells and cell 4 (`What it holds`) is non-empty.
  - `index_disagreements(page: str, live: Sequence[Table]) -> list[str]`: parses the `Indexes` table, reporting short rows (`len(row) < 3`) and duplicate `(table, index)` entries instead of silently overwriting them, then checks exact match for every live table's `"the key"` primary-key column list and every named secondary index (exact name and exact column order), flagging any missing or extra index entry.
  - `disagreements(page: str, live: Sequence[Table]) -> list[str]`: combines all four checks.
- **Single-pass SQL scanner, formatting, normalizer, and execution helpers:**
  - `ulid_from_raw(value: object) -> str`: normalizes raw SQL driver id values (`uuid.UUID -> str(ULID.from_uuid(value))`, `bytes | bytearray | memoryview -> str(ULID.from_bytes(bytes(value)))`, `str -> value`) so cross-engine checks compare ULID strings uniformly.
  - `as_shown(columns: Sequence[str], rows: Sequence[Sequence[object]]) -> str`: pads each column to `max([len(name), *(len(row[i]) for row in cells)])` (safe when `rows == []`), writes header, `"-+-"` separator, and rows joined by `" | "` with `.rstrip()` per line; renders `None -> "NULL"`, `True -> "true"`, `False -> "false"`, others `str(v)`.
  - `_scan_sql(sql: str) -> tuple[list[str], set[str]]`: single left-to-right pass over SQL handling `'...'` string literals (with `''` escapes) and `--...\n` comments in one pass, returning both semicolon-split non-empty statements (excluding pure-comment segments) and all `:name` bind parameters outside literals/comments and `::type` casts.
  - `split_sql(body: str) -> list[str]` and `extract_bind_names(sql: str) -> set[str]`: thin wrappers over `_scan_sql`.
  - `engine_tag(fence: Fence) -> str | None`: returns `"Postgres"` or `"SQLite"` when the first non-empty line is `-- Postgres` or `-- SQLite`, else `None`.
  - `run_page(conn: AsyncConnection, page: str, binds: Mapping[str, BindValue], checks: Mapping[str, SqlCheck], not_run: Mapping[str, str]) -> list[str]`:
    - Determines engine (`"Postgres"` if `conn.dialect.name == "postgresql"` else `"SQLite"`).
    - Iterates all `sql` fences: checks line width `<= CODE_WIDTH`; checks skipped fences against `not_run`; skips fences tagged for the other engine; flags duplicate fences targeting the same engine under one heading; verifies `split_sql(fence.body)` is non-empty; verifies all `:param` names exist in `binds`.
    - Finds any following `text` fence under the exact same heading using `itertools.takewhile(lambda b: b.heading == fence.heading, blocks[n + 1 :])` so lookup never crosses into another section.
    - Runs all statements sequentially inside ONE savepoint `async with conn.begin_nested() as nested:` and calls `await nested.rollback()` unconditionally before exiting.
    - Builds each statement with `text(stmt).bindparams(*(bindparam(k, value=binds[k].value, type_=binds[k].type_) for k in stmt_wanted))`.
    - Captures `(columns, rows)` when a single statement returns rows, or `rowcounts` per statement for DML (`UPDATE`/`DELETE`).
    - Compares `as_shown(columns, rows) == shown.body.rstrip()` when a `text` fence follows; otherwise requires `fence.heading in checks` and invokes `checks[fence.heading](outcome)`.
    - Flags any fence that has neither a shown result nor a check, and any check in `checks` whose heading did not run on this engine (skipping checks belonging strictly to a single-engine fence for the other engine).
  - `run_python_fences(page: str) -> list[str]`: executes every non-skipped `python` fence on `page` in one shared namespace dict in document order, returning failure diagnostics for any fence that raises or exceeds `CODE_WIDTH`.

### 2. `tests/support/records_run.py` (new)

Builds the ONE shared scripted run over a real database-backed `AsyncVirtualFileSystem` (SQLite file or Postgres schema) using `SteppedClock` (no `auto_step_ms`, avoiding any race with `BehindWriter`'s background `store.now()` reads; `ulid_at`'s `MonotonicUlid` guarantees strictly ascending `call_id` order within any single millisecond):

- **Principals:**
  - `ALICE = Authority.of(Principal("alice@example.com"))`
  - `BOB = Authority.of(Principal("bob@example.com"))`
  - `CAROL = Authority.of(Principal("carol@example.com"))`
  - `AGENT_FOR_ALICE = Authority.on_behalf_of({Principal("alice@example.com")}, actor=Principal("agent-7", kind="service"))`
  - `SYSTEM = Authority.system()`
  - Group: `"group:eng"`
- **Exact scripted sequence (every step explicitly advances `SteppedClock` across `2026-12-01` and `2026-12-02`):**
  - **Day 1 (`2026-12-01`, primary `fs` with `log_lifetime=timedelta(days=365)`):**
    1. `09:00` (`SYSTEM`): `set_posture("/", "none")` -> `first_touch` (rev `0`) + `set_posture` (rev `1`) + relabel completion gap (rev `2`).
    2. `09:01` (`SYSTEM`): `grant("/reports", "alice@example.com", "read_write")` (rev `3`).
    3. `09:02` (`SYSTEM`): `grant("/drafts", "alice@example.com", "read_write")` (rev `4`).
    4. `09:03` (`SYSTEM`): `add_member("group:eng", "alice@example.com")` (rev `5`).
    5. `09:04` (`ALICE`): `grant("/reports", "bob@example.com", "read")` (rev `6`).
    6. `09:05` (`ALICE`): multi-file batch `write(entries=[Entry(path="/reports/q3.md", ...), Entry(path="/reports/overview.md", ...), Entry(path="/reports/summary.md", ...), Entry(path="/drafts/notes.md", ...), Entry(path="/drafts/old.md", ...)], parents=True)` -> 5 files in one call; captures `:write_call_id` (and `/reports/q3.md` v1 records `grant_revision = 6`).
    7. Direct storage `await storage.rebuild()` (outside the kernel; writes zero call-log or trash-history rows) so lexical postings exist for `search`.
    8. `09:06` (`ALICE`): `read("/reports/q3.md")`.
    9. `09:07` (`AGENT_FOR_ALICE`): `write(path="/reports/q3.md", ...)` -> version 2 of `/reports/q3.md`.
    10. `09:08` (`AGENT_FOR_ALICE`): `search("revenue", paths=["/reports"])`.
    11. `09:09` (`AGENT_FOR_ALICE`): `cli("cat /reports/q3.md && ls /reports")` -> logs five rows in strict `MonotonicUlid` order (`cli`, `stat`, `read`, `stat`, `ls`); captures `:cli_call_id`.
    12. `09:10` (`AGENT_FOR_ALICE`): `grant("/reports/notes", "bob@example.com", "read")` (rev `7`) -> captures `:revision` dynamically from `result.grants[0].revision`.
    13. `09:11` (`BOB`): `read("/reports/q3.md")` (succeeds while Bob's `read` grant on `/reports` stands).
    14. `09:12` (`BOB`): `write(path="/reports/q3.md", content="unauthorized\n")` -> refused with `vfs.permission_denied` (Bob holds `read`, not `read_write`).
    15. `09:13` (`ALICE`): `revoke("/reports", "bob@example.com")` (rev `8`).
    16. `09:14` (`SYSTEM`): `remove_member("group:eng", "alice@example.com")` (rev `9`).
    17. `09:15` (`CAROL`): `read("/reports/q3.md")` -> refused with `vfs.not_found` (concealed under posture `"none"`).
    18. `09:16` (`BOB`): `read("/reports/q3.md")` -> refused with `vfs.not_found` after revocation.
    19. `09:20` (`ALICE`): `await fs._kernel_store.drain()`, then wrap `fs._kernel_store._write_kind` so any flush containing a row with `row.get("path") == "/drafts/scratch.md"` raises `RuntimeError("injected never_lands")` inside `_flush_a_kind_at_a_time`'s per-kind savepoint; run `write(path="/drafts/scratch.md", content="Scratch note.\n", authority=ALICE)`, catch `KernelStoreUnavailable` on `await fs._kernel_store.drain()`, restore `_write_kind`, and drain -> commits `/drafts/scratch.md` v1 in `vfs_versions` with non-null `call_id` absent from `vfs_calls` AND commits `vfs_call_losses` (`episode=1, reason='never_lands', rows=1`).
  - **Day 2 (`2026-12-02`, same primary `fs`):**
    20. `09:00` (`ALICE`): `delete(paths=["/reports/summary.md", "/drafts/notes.md"])` -> one 2-file trash change; captures `:change_id` and `:entry_id` (of `/reports/summary.md`).
    21. `09:01` (`ALICE`): `restore("/reports/summary.md", to="/reports/summary-restored.md")`.
    22. `09:02` (`AGENT_FOR_ALICE`): `delete("/drafts/old.md")`.
    23. `09:04` (`SYSTEM`): `destroy("/.vfs/trash/drafts/notes.md")`.
    24. `09:05` (`SYSTEM`): backdate `vfs_entries.deleted_at` of `/drafts/old.md` by `trash_days + 1` days via a write-only SQLAlchemy `update(storage._host.tables.entry)` inside `writer_engine(storage._host.engine).begin()` (respecting SQLite's read-then-write guard and Postgres schema qualification), then call `destroy()` at the root trash head -> retention pass expires `/drafts/old.md`, writing an `expire` trash-history row while leaving all calls intact (`log_lifetime = 365 days`).
    25. `09:06`: close primary `fs` cleanly (`ended_at = complete_through`). Capture `primary_writer`.
  - **Day 2 (`2026-12-02 10:00`, second kernel `fs_crashed`):**
    26. Open `fs_crashed` on the same root database (`SteppedClock` at `2026-12-02 10:00:00 UTC`), run `await fs_crashed.ls("/reports", authority=ALICE)` (succeeds cleanly, zero accidental refusal), `await fs_crashed._kernel_store.drain()`, capture `:crashed_writer = fs_crashed._call_log.writer`, then simulate crash shutdown via `fs_crashed._kernel_store._cut_short = True; fs_crashed._kernel_store._writer.cut_short(); await fs_crashed.close()` (leaves `ended_at IS NULL` with zero failed DB transactions, zero extra losses, and zero leaked tasks).
- **Typed binds returned by `BuiltRun.binds`:**
  - `:cli_call_id` (`ULIDKey`), `:write_call_id` (`ULIDKey`), `:crashed_writer` (`ULIDKey`), `:since` (`2026-12-01 09:00:00 UTC`, `DateTime(timezone=True)`), `:until` (`2026-12-02 11:00:00 UTC`, `DateTime(timezone=True)`), `:gone` (`2026-12-02 10:05:00 UTC`, `DateTime(timezone=True)`), `:cutoff` (`2026-12-02 09:30:00 UTC`, `DateTime(timezone=True)`), `:floor` (`floor_ulid(2026-12-02 09:30:00 UTC)`, `ULIDKey`), `:revision` (captured dynamically from Step 12, `BigInteger`), `:entry_id` (`ULIDKey`), `:change_id` (`ULIDKey`).
- **Expected counts captured on `BuiltRun`:** `primary_writer`, `crashed_writer`, `primary_call_count`, `primary_subject_count`, and `logged_verbs` (read directly from the committed run) so checked queries assert exact counts and normalized ULID values across SQLite and PostgreSQL.

### 3. The Three Reference Pages

All three pages follow Decision 2's exact nine-section order, stay prose outside their tables and fences, keep every non-`text` code line `<= 64` characters, contain zero raw HTML blocks, omit `elapsed_ns`, `started_at`, and `clipped` from all 18 `shown` `SELECT` lists, and satisfy every requirement of Parts 3–9:

#### A. `documentation/reference/call-log.md`
1. **Opening**: keeps Part 7's exact 5-point opening paragraph first, then explains the 4 tables, one-instance-per-process guidance, behind flushing vs atomic `call_id` stamping, and who may read it (Postgres `SELECT` on the four tables; SQLite file readers; database root required for SQL access).
2. **The run**: 4–5 sentences describing the shared run verbatim (Alice, Bob, Carol, `agent-7` acting for Alice, `group:eng`, `/reports` & `/drafts`, Alice's 5-file batch write, `agent-7`'s update, search, and two-command shell line logging `cli`, `stat`, `read`, `stat`, `ls`, Bob's write refusal and post-revoke/Carol read refusals, Alice's seam-dropped write to `/drafts/scratch.md`, trash operations, and a second writer that stopped without closing).
3. **Table sections**: `## \`vfs_calls\`` (36 columns), `## \`vfs_call_subjects\`` (3 columns), `## \`vfs_call_writers\`` (10 columns), `## \`vfs_call_losses\`` (7 columns + 5 loss reasons).
4. **`## Indexes`**: exact 4 primary keys and 3 secondary indexes.
5. **`## How values are stored`**: 6-word storage table, id byte-order and SQLite `hex(call_id)` / Postgres `uuid` parity sentence (`"The 32 hexadecimal digits are the same on both."`) / UTC literal notes, Postgres root-schema `search_path` and `:param` note (citing `:write_call_id` etc.), and runnable `python` ULID conversion fence with round-trip assertions.
6. **`## Queries`** (all 13 exact headings from Decision 7, with all prose parameter names matching the SQL binds):
   - `### Every call one actor made` (shown; omits `elapsed_ns`)
   - `### Every call made for one principal` (shown)
   - `### Calls for each actor on each day` (shown; `-- Postgres` using `CAST(started_at AT TIME ZONE 'UTC' AS date)` and `-- SQLite` using `date(started_at)`)
   - `### Refusals, by kind` (shown; displays both `vfs.not_found` and `vfs.permission_denied`)
   - `### The slowest verbs, by mean and by longest` (checked)
   - `### The slowest verbs, by percentile` (checked; `-- Postgres` only)
   - `### Every call of one shell line` (shown; uses `:cli_call_id`, displays all 5 rows: `cli`, `stat`, `read`, `stat`, `ls`)
   - `### The files one call wrote` (shown; uses `:write_call_id`; notes same-database vs two-query cross-database lookup, and notes that destroyed files leave `vfs_versions` while `/reports/summary.md` now appears at `/reports/summary-restored.md`, leaving 3 surviving rows)
   - `### Who wrote each version of a file` (shown; notes same-database requirement for joining `vfs_versions` and `vfs_calls`)
   - `### Changes whose call has no row` (shown; `UNION ALL` across `vfs_versions`, `vfs_rights_history`, `vfs_trash_history`, each branch filtering `call_id IS NOT NULL` and projecting only `BytewiseString` path columns `e.path`, `h.path_prefix`, `te.path` so Postgres collation stays uniformly `"C"`; notes same-database requirement)
   - `### Whether a window is complete` (checked; uses `[:since, :until)` in both SQL and prose; explains complete / lost / unknown)
   - `### Ending a writer known to be gone` (checked; `UPDATE` using `:gone`, `:crashed_writer` in both SQL and prose)
   - `### Removing rows by hand` (checked; four `DELETE` statements in Part 8's exact order: `vfs_call_subjects`, `vfs_calls`, `vfs_call_losses`, `vfs_call_writers` using `:floor` and `:cutoff`)
7. **`## What the record does not say`**: Part 6's behind-buffer loss semantics, shedding at 1,024 waiting rows, atomic `call_id` survival, the two cases that read complete (writer never landing a flush with 7–13 ms / 14–21 ms measured window; defect in the log's own account), **Part 8's three reasons a `call_id` has no row** (`log=False`, dropped row, aged past `log_lifetime` and removed), open-FS scope, unverified `client`, no principal scopes.
8. **`## How long rows are kept, and how they are removed`**: replaces the stale placeholder completely with Part 8's contract — default 365-day `log_lifetime` (`None` keeps forever), floor lifetime removed only by `destroy()` of the root's trash (never `rebuild` or timer), `log=False` off switch (still stamping `call_id`), memory root growth and three ways out, two processes with different lifetimes removing by the shorter (give every process the same lifetime), dead writer forgotten a lifetime after its last write (`written_at`) and the one doubt a pass can remove (a writer whose flushes failed for long before dying), idle live writer re-inserting its full row on next flush, removed rows returning space to the table with Postgres autovacuum reclaiming freed pages, `log_lifetime` independent of a mount's `history_days` (`set_history_days()`), and using a separate unmasked kernel or `### Removing rows by hand` when a root masks `destroy`.
9. **`## The promise`**: pre-release format refusal vs post-first-release column stability.

#### B. `documentation/reference/rights-history.md`
1. **Opening**: atomic history, who can read it, what it reveals.
2. **The run**: 4 sentences matching the shared run verbatim (root posture `none`, Alice granted `read_write` on `/reports` and `/drafts`, added to `group:eng`, Alice grants Bob `read` on `/reports`, writes `/reports/q3.md`, `agent-7` acting for Alice grants Bob `read` on `/reports/notes`, Alice revokes Bob on `/reports`, host removes Alice from `group:eng`).
3. **Table sections**: `## \`vfs_rights_history\`` (15 columns), `## \`vfs_rights_history_subjects\`` (3 columns).
4. **`## Indexes`**: exact 2 primary keys and 1 secondary index.
5. **`## How values are stored`**: 5-word table, `(revision, ordinal)` ordering, id byte-order / Postgres `uuid` vs SQLite `hex(call_id)` 32-hex-digit parity sentence / UTC literal notes, Postgres mount-schema `search_path` and `:param` note, and **new runnable `python` ULID conversion fence** (Decision 8).
6. **`## Queries`** (all 5 exact headings from Decision 7, each followed by its exact `text` shown-result fence, with `changed_at` omitted from every select list):
   - `### Every change to one principal`
   - `### Every change made for one principal`
   - `### The rights in force at a past revision` (uses `:revision`)
   - `### Who granted a grant that stands today`
   - `### The grants in force when a file version was written`
7. **`## What the record does not say`**, **`## How long rows are kept, and how they are removed`**, **`## The promise`**: verified compliant with Decision 2 and Part 3.

#### C. `documentation/reference/trash-history.md`
1. **Opening**: atomic history, who can read it, what it reveals.
2. **The run**: 4 sentences matching the shared run verbatim (Alice writes `/reports/q3.md`, `/reports/overview.md`, `/reports/summary.md`, `/drafts/notes.md`, `/drafts/old.md`, deletes `/reports/summary.md` and `/drafts/notes.md` in one call, and restores `/reports/summary.md` to `/reports/summary-restored.md`; `agent-7` acting for Alice deletes `/drafts/old.md`; the host destroys `/drafts/notes.md` and the retention pass expires `/drafts/old.md`).
3. **Table sections**: `## \`vfs_trash_history\`` (8 columns), `## \`vfs_trash_history_subjects\`` (2 columns), `## \`vfs_trash_history_entries\`` (5 columns).
4. **`## Indexes`**: exact 3 primary keys and 5 secondary indexes.
5. **`## How values are stored`**: 3-word table, `change_id` ordering / Postgres `uuid` vs SQLite `hex(change_id)` 32-hex-digit parity sentence / UTC literal notes, Postgres mount-schema `search_path` and `:param` note, and runnable `python` ULID conversion fence with round-trip assertions.
6. **`## Queries`** (all 5 exact headings from Decision 7, each followed by its exact `text` shown-result fence, with `changed_at` omitted from every select list):
   - `### Who deleted the file at a path` (filters `e.path = '/drafts/notes.md'`, showing Alice's `delete` and `system`'s `destroy` for a file whose live row is gone)
   - `### Everything that happened to one file` (uses `:entry_id` for `/reports/summary.md`, showing `delete` and `restore` with `to_path = '/reports/summary-restored.md'`)
   - `### Every trash change one actor made` (filters `h.actor = 'alice@example.com'`)
   - `### Every trash change made for one principal` (filters `s.principal_id = 'alice@example.com'`, showing Alice's changes plus `agent-7`'s delete of `/drafts/old.md`)
   - `### The files of one change` (uses `:change_id` for Alice's 2-file delete)
7. **`## What the record does not say`** (adding Part 4 Decision 8's note that an unmount delete's `call_id` leads to `vfs_calls`, where the `remove_mount` row names the caller), **`## How long rows are kept, and how they are removed`**, **`## The promise`**: verified compliant with Decision 2 and Part 4.

### 4. Glossary, Production Guide, and Docs Export Test

- **`documentation/reference/glossary.md` & `documentation/reference/glossary.json`:**
  - Insert `Call log` (between `Arm` and `Deleted row`), `Rights history` (between `Request key` and `Row`), and `Trash history` (between `Trash` and `Turn`) in exact alphabetical order in both files.
  - Each `glossary.json` entry has `types: []` and a plain-text single-sentence summary `<= 25` words ending in `.` with no links.
  - Each `glossary.md` description opens with the term name in paragraph 1, links every other glossary term it uses (`#kernel`, `#mount`, `#storage`, `#destroy`, `#trash`, `#deleted-row`, etc.), and links its corresponding reference page (`call-log.md`, `rights-history.md`, `trash-history.md`).
- **`documentation/how-to/take-vfs-to-production.md`:**
  - Link `[call log](../reference/glossary.md#call-log)` on first use at line 5, link `[rights history](../reference/glossary.md#rights-history)` and `[trash history](../reference/glossary.md#trash-history)` at their first uses in Steps 2 and 6, and link `[Call Log](../reference/call-log.md)`, `[Rights History](../reference/rights-history.md)`, and `[Trash History](../reference/trash-history.md)` from Steps 2 and 6 (keeping every non-`text` code fence line `<= 64` chars).
- **`tests/scripts/test_docs_export.py`:**
  - Update `test_the_real_glossary_exports` for the three added glossary terms and all affected `related` lists (`Entry`, `Mount`, `Page`, etc.).

### 5. `tests/documentation/test_record_pages.py` and `tests/test_pages_support.py` (new, TDD)

- **`tests/documentation/test_record_pages.py`** (all 9 spec-named tests, not marked `slow`):
  - `PageSpec(NamedTuple)`: `name`, `path`, `tables`, `checks`, `single_engine_reasons`, `not_run` — scoping `checks`, `single_engine_reasons`, and `not_run` per page so `run_page` checks only the current page's entries while Tests 8 and 9 validate every entry across all three pages.
  - `RECORD_PAGES`: maps `call-log.md`, `rights-history.md`, and `trash-history.md` to their live SQLAlchemy `Table` tuples from `build_kernel_tables()` / `build_vfs_tables()` and their per-page check/reason dicts:
    - `call-log.md` `checks`: all 5 checked headings (`The slowest verbs, by mean and by longest` normalizing `Decimal | float`, `The slowest verbs, by percentile` Postgres-only, `Whether a window is complete` normalizing raw writer `bytes`/`UUID` via `ulid_from_raw`, `Ending a writer known to be gone` asserting `rowcounts == (1,)`, `Removing rows by hand` asserting exact 4-statement rowcounts `(primary_subject_count, primary_call_count, 1, 1)`).
    - `call-log.md` `single_engine_reasons`: `{"The slowest verbs, by percentile": "SQLite has no percentile_cont aggregate function"}`.
    - `rights-history.md` and `trash-history.md`: empty `checks`, `single_engine_reasons`, `not_run` (all 10 queries show exact `text` results on both engines).
  - Session-scoped synchronous `built_run` fixture parametrized over `BOTH_ENGINES` (`SQLite`, live PostgreSQL `asyncpg`, live PostgreSQL `psycopg`) building the run once per engine via `asyncio.run(...)`.
  - Exact 9 spec-named tests:
    1. `test_every_table_of_the_page_has_its_columns_in_order` (3 pages)
    2. `test_every_columns_type_key_and_null_rule_are_the_tables` (3 pages)
    3. `test_no_column_is_left_undescribed` (3 pages)
    4. `test_the_pages_indexes_are_the_tables` (3 pages)
    5. `test_every_sql_fence_runs_and_answers_as_shown_or_as_checked` (3 pages × `BOTH_ENGINES`)
    6. `test_every_python_fence_runs` (3 pages)
    7. `test_every_table_of_the_three_records_is_on_one_page`
    8. `test_every_check_and_every_reason_names_a_fence_that_exists` (verifying exact role: `checks` -> non-skipped `sql` fence with no `text` result; `not_run` -> `skipped=True` `sql` fence; `single_engine_reasons` -> single-engine `sql` fence with no twin)
    9. `test_a_fence_for_one_engine_has_its_twin_or_a_reason` (also rejecting mixed untagged + tagged `sql` fences under one heading)
- **`tests/test_pages_support.py`**:
  - Pins `tables_on` ignoring tables inside `` ``` `` and `~~~` fences, `fences` ignoring headings inside fences, `<!-- skip: next -->` skipping only the next fence and resetting on headings, `as_shown` formatting `None`/`True`/`False`/padding/empty rows, `split_sql` and `extract_bind_names` handling `'...'` literals containing `--` or `;` and `--` comments containing apostrophes or `:param` in one pass, `type_word` refusing unknown types and naive `DateTime(timezone=False)`, `disagreements` reporting every drift kind (missing table, missing/extra/duplicate/reordered column, short row, wrong type/key/null rule, empty description, missing/wrong/duplicate/extra index), `ulid_from_raw` over `UUID`/`bytes`/`str`, and `run_page` reporting wide lines, empty SQL fences, duplicate same-engine fences, heading-bounded `shown` lookup, missing binds, mismatched shown rows, failing check, unnamed skip, unverified fence, and unused check.

## Verification Gates

1. **TDD**: write `tests/support/pages.py`, `tests/support/records_run.py`, `tests/test_pages_support.py`, and `tests/documentation/test_record_pages.py` first and observe `test_record_pages.py` go red against the pre-Part-9 reference pages before editing `documentation/`.
2. `uv run --no-sync ruff check src/ tests/` — 0 errors.
3. `uv run --no-sync ruff format --check src/ tests/` — 0 formatting diffs.
4. `uv run --no-sync ty check src/ tests/` — 0 diagnostics.
5. `scripts/docs.sh check` (running `docs_export.py`, static build, Svelte type check, and docs-app tests including `build.test.ts`; if the local `bun` version cannot read `docs-app/bun.lock`, run `scripts/docs.sh export` locally and verify `Docs site` green in CI).
6. `tests/test_pages_support.py`, `tests/documentation/test_record_pages.py` (SQLite + live PostgreSQL 19 `asyncpg` and `psycopg`, `-n 0`, no `--cov`), `tests/scripts/test_docs_site.py`, `tests/scripts/test_docs_export.py`, `tests/test_suite_guards.py`, and `tests/lint/` — 100% passing with 0 skipped on live PG19.
