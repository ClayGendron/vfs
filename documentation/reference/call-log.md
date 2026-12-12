# Call Log

The call log keeps what callers typed: a shell line's text, a pattern, a query, and a tool's arguments; any secret typed there is stored. It also keeps the first 8,192 characters a shell line or a program printed, a file's text included; that copy outlives a `destroy` of the file and is read by whoever may read the table. A body passed to a write or an edit is never stored; the row gives its size and names the version instead. An environment's values are never stored. Pass `log_text=False` to store none of the text while keeping counts, lengths, and version links.

Every call made through an open kernel — every routed verb, every `cli` shell line, and every mount-table change (`add_mount`, `remove_mount`, `update_mount`) — leaves one row in `vfs_calls` and one row per authority subject in `vfs_call_subjects`, kept in the kernel store at the root storage's database. Beside them, `vfs_call_writers` records each writer's completeness watermark and lifecycle, and `vfs_call_losses` records every episode of dropped rows. Keep one file system instance for a process rather than building a new file system per request, so the process writes one writer row for its life instead of one per request. Rows are written behind the call after it returns so no call waits on its log row; meanwhile, every version row (`vfs_versions`), trash change (`vfs_trash_history`), and rights change (`vfs_rights_history`) on a mount stamps the same `call_id` inside the change's own transaction so that link commits atomically even if a call-log row is lost.

Anyone who may read the root's database may read the call log. On Postgres, a role needs `SELECT` on `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, and `vfs_call_losses` in the root's schema. On SQLite, anyone who can open the root's database file can read all four tables. A reader sees every verb called, who called it and on whose behalf, which paths and mounts it touched, how long it took, whether it succeeded, failed, raised, or was cancelled, and whether the record for any time window is complete, has known losses, or has an unclosed writer gap.

The example queries below read one short run. Alice (`alice@example.com`) writes `/reports/q3.md`, and an agent (`agent-7`) acting for her reads `/reports/q3.md`.

## `vfs_calls`

One row for each call to a routed verb, `cli`, or a mount-table mutation on an open kernel.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's id, made from `started_at`, so the key's order is time order. |
| `parent_call_id` | id | yes | The `call_id` of the enclosing call on the same kernel; null at the top level. |
| `started_at` | time | no | When the call began, read from the kernel store's clock and clamped to the writer's last `complete_through`. |
| `elapsed_ns` | big integer | yes | Wall duration of the call in nanoseconds, including waits. |
| `verb` | text | no | The op name, `cli`, or the mount method name (`add_mount`, `remove_mount`, `update_mount`). |
| `status` | text | no | `ok`, `error`, `raised`, or `cancelled`. |
| `error_kind` | text | yes | The kind of the first fatal error; null when none occurred or for `raised` and `cancelled`. |
| `exit_code` | integer | yes | Exit code of a `cli` or `exec` run; null for every other verb. |
| `rows` | integer | yes | Length of a `Rows` answer; null for `Run`, rowless outcomes, and mount changes. |
| `rows_changed` | integer | yes | Count of answer rows with status `created`, `updated`, `deleted`, or `destroyed`; null for read verbs and rowless answers. |
| `actor` | text | no | The caller's actor name (`authority.actor.sub`). |
| `actor_kind` | text | no | The actor's kind: `user`, `service`, `system`, or `anonymous`. |
| `provenance` | text | no | How the caller was proven: `edge`, `constructed`, `attested`, or `system`. |
| `owner_key` | text | yes | Stable hash identifying the actor together with its exact subject set. |
| `source_identity` | text | yes | The upstream identity the caller came from, when present. |
| `mount` | text | yes | Path of the single mount the call reached; null when it reached zero or several mounts. |
| `mounts` | integer | no | Number of distinct mounts the call itself reached. |
| `path` | text | yes | Normalized path when the call named one path or a one-item batch; null otherwise. |
| `target` | text | yes | Normalized second path of a single `move`, `copy`, `mkedge`, or `rmedge`; null otherwise. |
| `path_count` | integer | no | Total number of paths the call named, including unnormalizable paths. |
| `paths` | text | yes | Compact JSON array of up to 16 normalized paths (at most 2,048 characters) for multi-item batches; null otherwise. |
| `session_id` | text | yes | Session id when called through a session handle on the same kernel; null otherwise. |
| `turn_id` | text | yes | Turn id when a turn is open; null until turns are built. |
| `job_id` | text | yes | Job id when a job made the call; null until jobs are built. |
| `request_key` | text | yes | Valid caller `request_key` on keyed verbs; null when absent, unkeyed, or invalid. |
| `client` | text | yes | Unverified `name/version` (or `name`) self-reported by an MCP client when lawful; null otherwise. |
| `arguments` | text | yes | Compact JSON object (at most 8,192 characters) of non-default call arguments, with bodies and environment values as sizes; null when none, shed, or `log_text=False`. |
| `line` | text | yes | Shell line text handed to `cli`, cut at 8,192 characters; null for other calls, when shed, or when `log_text=False`. |
| `stdout` | text | yes | First 8,192 characters printed to standard output by `cli` or `exec`; null for other calls, when shed, or when `log_text=False`. |
| `stderr` | text | yes | First 8,192 characters printed to standard error by `cli` or `exec`; null for other calls, when shed, or when `log_text=False`. |
| `error_message` | text | yes | First fatal core-vocabulary error message (excluding internal, unsupported, unavailable, engine, and edit-body context) or raised exception class name, cut at 8,192 characters; null otherwise, when shed, or when `log_text=False`. |
| `stdout_chars` | integer | yes | Unclipped character length of standard output for a `cli` or `exec` run; null otherwise. |
| `stderr_chars` | integer | yes | Unclipped character length of standard error for a `cli` or `exec` run; null otherwise. |
| `clipped` | boolean | no | Whether any text column was cut, omitted to fit 8,192 characters, or shed under backpressure; `false` when `log_text=False`. |
| `version` | integer | yes | New entry version number when the call changed exactly one entry; null otherwise. |
| `vid` | text | yes | New 20-character version identifier when the call changed exactly one entry; null otherwise. |

## `vfs_call_subjects`

One row for each subject principal an authority acted for on a call; empty under the system actor.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's `call_id`. |
| `principal_id` | text, key | no | One subject principal the call was made for. |
| `started_at` | time | no | Copy of `vfs_calls.started_at` so subject queries scan one range of one index. |

## `vfs_call_writers`

One row for each call-log writer (one open file system instance, or a forked child process) for its life, updated in the same transaction as each behind flush.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `writer` | id, key | no | The writer's ULID id, minted when the writer activates (and renewed in a forked child). |
| `host` | text | yes | Host name reported by the process, clipped to 255 characters. |
| `pid` | integer | yes | Operating-system process id of the writer. |
| `started_at` | time | no | When the writer was initialized. |
| `written_at` | time | no | Store clock time when this writer row was last updated. |
| `complete_through` | time | no | Watermark before which every call begun by this writer is in `vfs_calls` or counted in `vfs_call_losses`. |
| `ended_at` | time | yes | Null while the writer is open or if it crashed or closed unfinished; equals `complete_through` on a clean close. |
| `rows_put` | big integer | no | Total call records handed to the call log over this writer's life. |
| `rows_written` | big integer | no | Total call records committed to `vfs_calls` by this writer. |
| `rows_dropped` | big integer | no | Total call records lost by this writer across all reasons. |

## `vfs_call_losses`

One row for each continuous episode of dropped call-log records for one reason by one writer.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `writer` | id, key | no | The writer id from `vfs_call_writers.writer` that lost the rows. |
| `episode` | integer, key | no | Sequential episode number for this writer, starting at 1. |
| `reason` | text | no | Why the rows were lost: `bound`, `never_lands`, `refused`, `close`, or `failed`. |
| `rows` | integer | no | Number of call records lost in this episode. |
| `first_started_at` | time | no | Earliest `started_at` among the calls lost in this episode. |
| `last_started_at` | time | no | Latest `started_at` among the calls lost in this episode. |
| `recorded_at` | time | no | Store clock time when this episode row was last updated. |

The five loss reasons are:

- **`bound`**: the behind buffer was full (past 16,384 waiting rows) and the oldest records were dropped.
- **`never_lands`**: a flush failed permanently in a way no retry can clear, such as a value no column accepts.
- **`refused`**: the kernel store had a different format version; the episode is written only if a store of this format is provisioned again.
- **`close`**: a close ran out of budget, a flush at close failed, or a record arrived after close began.
- **`failed`**: the call log's own code raised while building or buffering a call record.

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `vfs_calls` | `call_id` |
| `ix_vfs_calls_started_at` | `vfs_calls` | `started_at` |
| `ix_vfs_calls_actor` | `vfs_calls` | `actor`, `started_at` |
| the key | `vfs_call_subjects` | `call_id`, `principal_id` |
| `ix_vfs_call_subjects_principal` | `vfs_call_subjects` | `principal_id`, `started_at` |
| the key | `vfs_call_writers` | `writer` |
| the key | `vfs_call_losses` | `writer`, `episode` |

## How values are stored

| Word | On Postgres | On SQLite |
|---|---|---|
| id | `uuid` | `BLOB` (16 big-endian bytes) |
| text | `text` or `varchar` (`COLLATE "C"` on key and path columns) | `TEXT` |
| integer | `integer` | `INTEGER` |
| big integer | `bigint` | `INTEGER` |
| time | `timestamp with time zone` | `TEXT` in UTC (`YYYY-MM-DD HH:MM:SS.ffffff`, no zone suffix) |
| boolean | `boolean` | `INTEGER` (`0` or `1`) |

Every `call_id`, `parent_call_id`, and `writer` is stored in 16 big-endian bytes matching `vfs_versions.call_id`, `vfs_trash_history.call_id`, and `vfs_rights_history.call_id`. The first twelve hex digits encode the UTC millisecond. On SQLite, display raw id bytes with `hex(call_id)` and compare timestamps against UTC literals formatted as `YYYY-MM-DD HH:MM:SS.ffffff` (with a space, not `T` or `Z`).

On Postgres, all four tables live in the root storage's schema; set `search_path` to that schema or qualify each table name. In the queries below, any colon-prefixed token such as `:call_id` is a parameter whose value you supply.

To convert a 26-character ULID string into SQL literals for either engine and back from hex bytes:

```python
from uuid import UUID
from ulid import ULID

raw = ULID.from_str("01J9X7M4P0K2N8Q5R6S7T8V9W0").bytes
pg_literal = f"'{UUID(bytes=raw)}'::uuid"
sqlite_literal = f"x'{raw.hex()}'"
back = str(ULID.from_bytes(bytes.fromhex(raw.hex())))
```

## Queries

### Every call one actor made

```sql
SELECT verb, status, error_kind, path, mounts, elapsed_ns
  FROM vfs_calls
 WHERE actor = 'alice@example.com'
 ORDER BY started_at DESC, call_id DESC;
```

### Every call made for one principal

```sql
SELECT c.verb, c.actor, c.actor_kind, c.status, c.path
  FROM vfs_call_subjects AS s
  JOIN vfs_calls AS c
    ON c.call_id = s.call_id
 WHERE s.principal_id = 'alice@example.com'
 ORDER BY s.started_at DESC, s.call_id DESC;
```

### The files one call wrote

Run this query on the mount's database with the `call_id` of a write or copy call. When the root and the mount share one database and schema, `vfs_versions` can also be joined directly to `vfs_calls` on `call_id`; when a mount lives in a separate database, query `vfs_calls` on the root database first and then run this query on the mount database.

```sql
SELECT e.path, v.version_number
  FROM vfs_versions AS v
  JOIN vfs_entries AS e
    ON e.entry_id = v.entry_id
 WHERE v.call_id = :call_id
 ORDER BY e.path, v.version_number;
```

### Whether a window is complete

Run this query for a half-open window `[:a, :b)` to check whether `vfs_calls` is complete across that interval:

```sql
SELECT 'lost' AS state, l.writer, w.host, w.pid, w.written_at,
       l.first_started_at AS since, l.last_started_at AS until,
       l.rows, l.reason
  FROM vfs_call_losses AS l
  LEFT JOIN vfs_call_writers AS w
    ON w.writer = l.writer
 WHERE l.last_started_at >= :a
   AND l.first_started_at < :b
UNION ALL
SELECT 'unknown', writer, host, pid, written_at,
       complete_through, ended_at, NULL, NULL
  FROM vfs_call_writers
 WHERE complete_through < :b
   AND (
     ended_at IS NULL
     OR (ended_at > complete_through AND ended_at > :a)
   );
```

The query returns one of three answers:

- **Complete** (zero rows): every writer that landed a flush stored or counted every call it began during `[:a, :b)`.
- **Lost** (`state = 'lost'`): the named writer dropped `rows` records between `since` and `until` for `reason`.
- **Unknown** (`state = 'unknown'`): the named writer has not confirmed calls after `complete_through` (either it is still open and idle since `written_at`, it crashed, or its close could not finish). Inspect `host`, `pid`, and `written_at` to tell a live idle writer from a stopped one.

### Ending a writer known to be gone

A crashed writer leaves `ended_at` null and appears as `unknown` for every later window. Once you confirm the process is gone, stamp the time it exited so windows after `:gone` stop naming it while windows up to `:gone` remain flagged:

```sql
UPDATE vfs_call_writers
   SET ended_at = :gone
 WHERE writer = :w
   AND ended_at IS NULL;
```

## What the record does not say

Call-log rows are written behind through a bounded buffer so a call never blocks on its own audit row. A process crash, a full behind buffer, a permanent flush error, or a close timeout can drop buffered rows from `vfs_calls` and `vfs_call_subjects`. While 1,024 or more records wait to flush (including any flush in flight), newly recorded rows shed `arguments`, `line`, `stdout`, `stderr`, and `error_message` with `clipped` set to true while keeping counts, lengths, and version links. By contrast, `call_id` on `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history` commits in the change's own transaction and survives even when the call's row in `vfs_calls` was dropped.

Two cases read as complete in the completeness query even though calls were lost:

- **A writer that never landed a flush.** A process killed before its first flush completes leaves no row in `vfs_call_writers` or `vfs_call_losses`. On a warm database whose kernel tables already exist, the first flush lands roughly 7 to 13 ms after the first call begins (roughly 14 to 21 ms on a brand-new database). When every flush fails from the writer's start — including a kernel store of another format — that blind window stays open until a flush lands, and the process's own log carries a `WARNING`.
- **A defect in the call log's own account.** If the in-memory accounting code itself raises an unexpected exception, the error is caught so it never stops calls or behind flushes, counted in `CallLog.failed`, and logged once at `ERROR` level with its traceback, without a row in `vfs_call_losses`.

The call log covers the calls of an open file system. A call that begins after `close()` has begun is refused as closed, reads and changes nothing, and leaves no row in `vfs_calls` or `vfs_call_losses`. Management and inspection helpers that route no op (`install_extensions`, `close`, `locate`, `locate_edge`, and `open_mounts`) and direct calls on a storage object (such as `rebuild` or an index pass) write no row here. Principal scopes are never stored.

The `client` column records the name and version an MCP client self-reported when opening its connection. It is not verified by VFS and is never consulted for access control; values that fail principal-name validation are stored as null.

## How long rows are kept, and how they are removed

Automatic retention and a setting to turn call logging off are not yet built. Until they are, rows stay in `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, and `vfs_call_losses` until removed directly with SQL. When erasing rows manually, delete from `vfs_call_losses`, `vfs_call_writers`, `vfs_call_subjects`, and `vfs_calls` in that order.

## The promise

Until the first release, columns may change, and a kernel store provisioned under an earlier format is refused at first touch until its tables are dropped and made again. From the first release, no column of `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, or `vfs_call_losses` will be renamed, removed, or changed in meaning; new columns may be added.
