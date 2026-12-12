# Call Log

The call log records every call made through a kernel — every routed verb, every `cli` shell line, and every mount-table change (`add_mount`, `remove_mount`, `update_mount`). Each call leaves one row in `vfs_calls` and one row per authority subject in `vfs_call_subjects`, kept in the kernel store at the root storage's database. Rows are written behind the call after it returns so no call waits on its log row; meanwhile, every version row (`vfs_versions`), trash change (`vfs_trash_history`), and rights change (`vfs_rights_history`) on a mount stamps the same `call_id` inside the change's own transaction so that link commits atomically even if a call-log row is lost.

Anyone who may read the root's database may read the call log. On Postgres, a role needs `SELECT` on both `vfs_calls` and `vfs_call_subjects` in the root's schema. On SQLite, anyone who can open the root's database file can read both tables. A reader sees every verb called, who called it and on whose behalf, which paths and mounts it touched, how long it took, and whether it succeeded, failed, raised, or was cancelled.

The example queries below read one short run. Alice (`alice@example.com`) writes `/reports/q3.md`, and an agent (`agent-7`) acting for her reads `/reports/q3.md`.

## `vfs_calls`

One row for each call to a routed verb, `cli`, or a mount-table mutation.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's id, made from `started_at`, so the key's order is time order. |
| `parent_call_id` | id | yes | The `call_id` of the enclosing call on the same kernel; null at the top level. |
| `started_at` | time | no | When the call began, read from the kernel store's clock. |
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
| `arguments` | text | yes | Reserved for bounded argument text; null until logged text is enabled. |
| `line` | text | yes | Reserved for bounded `cli` command text; null until logged text is enabled. |
| `stdout` | text | yes | Reserved for bounded `Run.stdout` text; null until logged text is enabled. |
| `stderr` | text | yes | Reserved for bounded `Run.stderr` text; null until logged text is enabled. |
| `error_message` | text | yes | Reserved for bounded error text; null until logged text is enabled. |
| `stdout_chars` | integer | yes | Reserved for original `stdout` character length; null until logged text is enabled. |
| `stderr_chars` | integer | yes | Reserved for original `stderr` character length; null until logged text is enabled. |
| `clipped` | boolean | no | Whether any text column was clipped; `false` until logged text is enabled. |
| `version` | integer | yes | Reserved for the new entry version of a single-file change; null until populated. |
| `vid` | text | yes | Reserved for the new version identifier of a single-file change; null until populated. |

## `vfs_call_subjects`

One row for each subject principal an authority acted for on a call; empty under the system actor.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's `call_id`. |
| `principal_id` | text, key | no | One subject principal the call was made for. |
| `started_at` | time | no | Copy of `vfs_calls.started_at` so subject queries scan one range of one index. |

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `vfs_calls` | `call_id` |
| `ix_vfs_calls_started_at` | `vfs_calls` | `started_at` |
| `ix_vfs_calls_actor` | `vfs_calls` | `actor`, `started_at` |
| the key | `vfs_call_subjects` | `call_id`, `principal_id` |
| `ix_vfs_call_subjects_principal` | `vfs_call_subjects` | `principal_id`, `started_at` |

## How values are stored

| Word | On Postgres | On SQLite |
|---|---|---|
| id | `uuid` | `BLOB` (16 big-endian bytes) |
| text | `text` or `varchar` (`COLLATE "C"` on key and path columns) | `TEXT` |
| integer | `integer` | `INTEGER` |
| big integer | `bigint` | `INTEGER` |
| time | `timestamp with time zone` | `TEXT` in UTC (`YYYY-MM-DD HH:MM:SS.ffffff`, no zone suffix) |
| boolean | `boolean` | `INTEGER` (`0` or `1`) |

Every `call_id` and `parent_call_id` is stored in 16 big-endian bytes matching `vfs_versions.call_id`, `vfs_trash_history.call_id`, and `vfs_rights_history.call_id`. The first twelve hex digits encode the UTC millisecond. On SQLite, display raw id bytes with `hex(call_id)` and compare timestamps against UTC literals formatted as `YYYY-MM-DD HH:MM:SS.ffffff` (with a space, not `T` or `Z`).

On Postgres, both tables live in the root storage's schema; set `search_path` to that schema or qualify each table name. In the queries below, any colon-prefixed token such as `:call_id` is a parameter whose value you supply.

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

## What the record does not say

Call-log rows are written behind through a bounded buffer so a call never blocks on its own audit row. A process crash, a full behind buffer, a permanent flush error, or a close timeout can drop buffered rows from `vfs_calls` and `vfs_call_subjects`. By contrast, `call_id` on `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history` commits in the change's own transaction and survives even when the call's row in `vfs_calls` was dropped.

Management and inspection helpers that route no op (`install_extensions`, `close`, `locate`, `locate_edge`, and `open_mounts`) and direct calls on a storage object (such as `rebuild` or an index pass) write no row here. Principal scopes are never stored.

The `client` column records the name and version an MCP client self-reported when opening its connection. It is not verified by VFS and is never consulted for access control; values that fail principal-name validation are stored as null.

## How long rows are kept, and how they are removed

Automatic retention and a setting to turn call logging off are not yet built. Until they are, rows stay in `vfs_calls` and `vfs_call_subjects` until removed directly with SQL. When erasing rows manually, delete from `vfs_call_subjects` before `vfs_calls`.

## The promise

Until the first release, columns may change, and a kernel store provisioned under an earlier format is refused at first touch until its tables are dropped and made again. From the first release, no column of `vfs_calls` or `vfs_call_subjects` will be renamed, removed, or changed in meaning; new columns may be added.
