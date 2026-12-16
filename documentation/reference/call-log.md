# Call Log

The call log keeps what callers typed: a shell line's text, a pattern, a query, and a tool's arguments; any secret typed there is stored. It also keeps the first 8,192 characters a shell line or a program printed, a file's text included; that copy outlives a `destroy` of the file and is read by whoever may read the table. A body passed to a write or an edit is never stored; the row gives its size and names the version instead. An environment's values are never stored. Pass `log_text=False` to store none of the text while keeping counts, lengths, and version links.

Every call made through an open kernel — every routed verb, every `cli` shell line, and every mount-table change (`add_mount`, `remove_mount`, `update_mount`) — leaves one row in `vfs_calls` and one row per authority subject in `vfs_call_subjects`, kept in the kernel store at the root storage's database. Beside them, `vfs_call_claims` commits one row before each `tools/call` sent to a connected MCP server (even when `log=False`) so callers and operators can always see calls still in doubt; `vfs_call_writers` records each writer's completeness watermark and lifecycle; and `vfs_call_losses` records every episode of dropped rows. Keep one file system instance for a process rather than building a new file system per request, so the process writes one writer row for its life instead of one per request. Rows in `vfs_calls` are written behind the call after it returns so no call waits on its log row; meanwhile, every version row (`vfs_versions`), trash change (`vfs_trash_history`), and rights change (`vfs_rights_history`) on a mount stamps the same `call_id` inside the change's own transaction so that link commits atomically even if a call-log row is lost.

Anyone who may read the root's database may read the call log and `vfs_call_claims`. A call log read with SQL needs a root on a database; a root in memory keeps its records only in its process's private memory store. On Postgres, a role needs `SELECT` on `vfs_calls`, `vfs_call_claims`, `vfs_call_subjects`, `vfs_call_writers`, and `vfs_call_losses` in the root's schema. On SQLite, anyone who can open the root's database file can read all five tables. A reader sees every verb called, who called it and on whose behalf, which paths and mounts it touched, how long it took, whether it succeeded, failed, raised, or was cancelled, which connected-server tool calls were claimed and remain unsettled, and whether the record for any time window is complete, has known losses, or has an unclosed writer gap.

The example queries below read one short run spanning two days on a database root. On day one the host sets the root posture to `none`, grants `alice@example.com` `read_write` on `/reports` and `/drafts`, briefly grants `bob@example.com` `/scratch` (where he writes and deletes `/scratch/bob.md` before the grant is revoked), adds Alice to `group:eng`, and adds and removes `carol@example.com` in `group:reviewers`. Alice grants `bob@example.com` `read` on `/reports`, writes five files under `/reports` and `/drafts` in one call, and reads `/reports/q3.md`; an agent (`agent-7`) acting for Alice updates `/reports/q3.md`, searches `/reports`, runs `cat /reports/q3.md && ls /reports` (logging `cli`, `stat`, `read`, `stat`, and `ls`), and grants Bob `read` on `/reports/notes`, after which the host leaves a superseded draft in trash at `/reports/q3.md` via a replacing move. Bob reads `/reports/q3.md`, is refused when he tries to write it, and after Alice revokes his grant on `/reports` and the host removes her from `group:eng`, both `carol@example.com` and Bob are refused reading `/reports/q3.md`. Alice's write to `/drafts/scratch.md` loses its call-log row (`never_lands`) while committing its version; on day two Alice deletes `/reports/summary.md` and `/drafts/notes.md` and restores `/reports/summary.md` to `/reports/summary-restored.md`, `agent-7` deletes `/drafts/old.md`, the host destroys `/drafts/notes.md` and runs the retention pass expiring `/drafts/old.md`, and a second writer lists `/reports` as Alice before stopping without closing cleanly.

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
| `path` | text | yes | Normalized path when the call named one path or a one-item batch; null otherwise. A `cli` line holds its `cwd` here, and a line through a session that gave no `cwd` holds null: it starts where the session's shell stood. |
| `target` | text | yes | Normalized second path of a single `move`, `copy`, `mkedge`, or `rmedge`; null otherwise. |
| `path_count` | integer | no | Total number of paths the call named, including unnormalizable paths. |
| `paths` | text | yes | Compact JSON array of up to 16 normalized paths (at most 2,048 characters) for multi-item batches; null otherwise. |
| `session_owner_id` | text | yes | Owner id of the session when called through a session handle on the same kernel; null otherwise. With `session_id` it names one session. |
| `session_id` | text | yes | Session id when called through a session handle on the same kernel; null otherwise. |
| `turn_id` | text | yes | Id of the turn the handle was in when it made the call; null for a call outside every turn. |
| `turn_number` | big integer | yes | Number of that turn in its session; null for a call outside every turn. |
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

## `vfs_call_claims`

One row committed before each `tools/call` sent to a connected MCP server, and settled when a reply or known pre-send refusal completes. Written for every caller — including the system actor, anonymous callers, and file systems constructed with `log=False` — so calls still in doubt are always discoverable by whoever may read the root database.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's `call_id`, matching `vfs_calls.call_id`. |
| `claimed_at` | time | no | Store clock time when the claim committed before sending. |
| `server` | text | no | Name of the connected MCP server. |
| `tool` | text | no | Name of the tool invoked on that server. |
| `actor` | text | no | The caller's actor name (`authority.actor.sub`). |
| `actor_kind` | text | no | The caller's actor kind: `user`, `service`, `system`, or `anonymous`. |
| `session_owner_id` | text | yes | Owner id of the session when called through a session handle; null otherwise. |
| `session_id` | text | yes | Session id when called through a session handle; null otherwise. |
| `answered_at` | time | yes | Store clock time when the claim settled; null while the call is in flight or in doubt. |
| `exit_code` | integer | yes | Exit code recorded when the claim settled; null while unsettled. |
| `error_kind` | text | yes | Error kind recorded when the claim settled (or `None`/null on clean success); null while unsettled. |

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
| `ix_vfs_calls_session` | `vfs_calls` | `session_owner_id`, `session_id`, `turn_id` |
| the key | `vfs_call_claims` | `call_id` |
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

Every `call_id`, `parent_call_id`, and `writer` is stored in 16 big-endian bytes matching `vfs_versions.call_id`, `vfs_trash_history.call_id`, and `vfs_rights_history.call_id`. Postgres displays an id as a `uuid` and SQLite displays raw id bytes through `hex(call_id)`. The 32 hexadecimal digits are the same on both. The first twelve hex digits encode the UTC millisecond the call began, so ids sort in start order on both engines. On SQLite, compare timestamps against UTC literals formatted as `YYYY-MM-DD HH:MM:SS.ffffff` (with a space, not `T` or `Z`).

On Postgres, all five tables live in the root storage's schema; set `search_path` to that schema or qualify each table name. In the queries below, any colon-prefixed token such as `:write_call_id` or `:since` is a parameter whose value you supply.

To convert a printed 26-character ULID string into those 32 hexadecimal digits, into SQL literals for either engine, and back:

```python
from uuid import UUID
from ulid import ULID

printed = "01J9X7M4P0K2N8Q5R6S7T8V9W0"
raw = ULID.from_str(printed).bytes
pg_literal = f"'{UUID(bytes=raw)}'::uuid"
sqlite_literal = f"x'{raw.hex()}'"
back = str(ULID.from_bytes(bytes.fromhex(raw.hex())))
assert back == printed
```

## Queries

### Every call one actor made

```sql
SELECT verb, status, error_kind, path, mounts
  FROM vfs_calls
 WHERE actor = 'alice@example.com'
 ORDER BY started_at, call_id;
```

```text
verb    | status | error_kind | path                | mounts
--------+--------+------------+---------------------+-------
grant   | ok     | NULL       | /reports            | 1
write   | ok     | NULL       | NULL                | 1
read    | ok     | NULL       | /reports/q3.md      | 1
revoke  | ok     | NULL       | /reports            | 1
delete  | ok     | NULL       | NULL                | 1
restore | ok     | NULL       | /reports/summary.md | 1
ls      | ok     | NULL       | /reports            | 1
```

### Every call made for one principal

```sql
SELECT c.actor, c.actor_kind, c.verb, c.status, c.path
  FROM vfs_call_subjects AS s
  JOIN vfs_calls AS c
    ON c.call_id = s.call_id
 WHERE s.principal_id = 'alice@example.com'
 ORDER BY s.started_at, s.call_id;
```

```text
actor             | actor_kind | verb    | status | path
------------------+------------+---------+--------+--------------------
alice@example.com | user       | grant   | ok     | /reports
alice@example.com | user       | write   | ok     | NULL
alice@example.com | user       | read    | ok     | /reports/q3.md
agent-7           | service    | write   | ok     | /reports/q3.md
agent-7           | service    | search  | ok     | /reports
agent-7           | service    | cli     | ok     | /
agent-7           | service    | stat    | ok     | /reports/q3.md
agent-7           | service    | read    | ok     | /reports/q3.md
agent-7           | service    | stat    | ok     | /reports
agent-7           | service    | ls      | ok     | /reports
agent-7           | service    | grant   | ok     | /reports/notes
alice@example.com | user       | revoke  | ok     | /reports
alice@example.com | user       | delete  | ok     | NULL
alice@example.com | user       | restore | ok     | /reports/summary.md
agent-7           | service    | delete  | ok     | /drafts/old.md
alice@example.com | user       | ls      | ok     | /reports
```

### Calls for each actor on each day

```sql
-- Postgres
SELECT CAST(started_at AT TIME ZONE 'UTC' AS date) AS day,
       actor, count(*) AS calls
  FROM vfs_calls
 GROUP BY 1, 2
 ORDER BY 1, 2;
```

```sql
-- SQLite
SELECT date(started_at) AS day, actor, count(*) AS calls
  FROM vfs_calls
 GROUP BY 1, 2
 ORDER BY 1, 2;
```

```text
day        | actor             | calls
-----------+-------------------+------
2026-12-01 | agent-7           | 8
2026-12-01 | alice@example.com | 4
2026-12-01 | bob@example.com   | 5
2026-12-01 | carol@example.com | 1
2026-12-01 | system            | 12
2026-12-02 | agent-7           | 1
2026-12-02 | alice@example.com | 3
2026-12-02 | system            | 2
```

### Refusals, by kind

```sql
SELECT error_kind, verb, count(*) AS calls
  FROM vfs_calls
 WHERE status = 'error'
 GROUP BY error_kind, verb
 ORDER BY calls DESC, error_kind, verb;
```

```text
error_kind            | verb  | calls
----------------------+-------+------
vfs.not_found         | read  | 2
vfs.permission_denied | write | 1
```

### The slowest verbs, by mean and by longest

```sql
SELECT verb, count(*) AS calls,
       AVG(elapsed_ns) AS mean_ns,
       MAX(elapsed_ns) AS max_ns
  FROM vfs_calls
 WHERE elapsed_ns IS NOT NULL
 GROUP BY verb
 ORDER BY max_ns DESC, verb;
```

### The slowest verbs, by percentile

```sql
-- Postgres
SELECT verb,
       percentile_cont(0.95) WITHIN GROUP
         (ORDER BY elapsed_ns) AS p95_ns
  FROM vfs_calls
 WHERE elapsed_ns IS NOT NULL
 GROUP BY verb
 ORDER BY p95_ns DESC, verb;
```

### Every call of one shell line

```sql
SELECT CASE WHEN parent_call_id IS NULL THEN 'line'
            ELSE 'verb' END AS level,
       verb, status, path, exit_code
  FROM vfs_calls
 WHERE call_id = :cli_call_id
    OR parent_call_id = :cli_call_id
 ORDER BY started_at, call_id;
```

```text
level | verb | status | path           | exit_code
------+------+--------+----------------+----------
line  | cli  | ok     | /              | 0
verb  | stat | ok     | /reports/q3.md | NULL
verb  | read | ok     | /reports/q3.md | NULL
verb  | stat | ok     | /reports       | NULL
verb  | ls   | ok     | /reports       | NULL
```

### The files one call wrote

Run this query on the mount's database with `:write_call_id`. When the root and the mount share one database and schema, `vfs_versions` can also be joined directly to `vfs_calls` on `call_id`; when the mount lives in another database, query `vfs_calls` on the root first and then run this query on the mount. Files destroyed after the write no longer stand in `vfs_versions`, and a file restored to another path appears under its restored path (`/reports/summary-restored.md`).

```sql
SELECT e.path, v.version_number
  FROM vfs_versions AS v
  JOIN vfs_entries AS e
    ON e.entry_id = v.entry_id
 WHERE v.call_id = :write_call_id
 ORDER BY e.path, v.version_number;
```

```text
path                         | version_number
-----------------------------+---------------
/reports/overview.md         | 1
/reports/q3.md               | 1
/reports/summary-restored.md | 1
```

### Who wrote each version of a file

This query joins `vfs_versions` to `vfs_calls`, so the root's database and the mount's database must be the same one; otherwise, read `call_id` from `vfs_versions` on the mount and look those ids up in `vfs_calls` on the root.

```sql
SELECT v.version_number, c.actor, c.actor_kind, c.verb
  FROM vfs_entries AS e
  JOIN vfs_versions AS v
    ON v.entry_id = e.entry_id
  LEFT JOIN vfs_calls AS c
    ON c.call_id = v.call_id
 WHERE e.path = '/reports/q3.md'
   AND e.deleted_at IS NULL
 ORDER BY v.version_number;
```

```text
version_number | actor             | actor_kind | verb
---------------+-------------------+------------+------
1              | alice@example.com | user       | write
2              | agent-7           | service    | write
```

### Changes whose call has no row

This query joins mount tables to `vfs_calls`, so the root's database and the mount's database must be the same one; otherwise, collect non-null `call_id` values on the mount and look them up on the root.

```sql
SELECT 'version' AS kind, e.path AS target
  FROM vfs_versions AS v
  JOIN vfs_entries AS e ON e.entry_id = v.entry_id
  LEFT JOIN vfs_calls AS c ON c.call_id = v.call_id
 WHERE v.call_id IS NOT NULL AND c.call_id IS NULL
UNION ALL
SELECT 'rights', h.path_prefix
  FROM vfs_rights_history AS h
  LEFT JOIN vfs_calls AS c ON c.call_id = h.call_id
 WHERE h.call_id IS NOT NULL AND c.call_id IS NULL
UNION ALL
SELECT 'trash', te.path
  FROM vfs_trash_history AS th
  JOIN vfs_trash_history_entries AS te
    ON te.change_id = th.change_id
  LEFT JOIN vfs_calls AS c ON c.call_id = th.call_id
 WHERE th.call_id IS NOT NULL AND c.call_id IS NULL
 ORDER BY 1, 2;
```

```text
kind    | target
--------+-------------------
version | /drafts/scratch.md
```

### Whether a window is complete

Run this query for a half-open window `[:since, :until)` to check whether `vfs_calls` is complete across that interval:

```sql
SELECT 'lost' AS state, l.writer, w.host, w.pid,
       w.written_at, l.first_started_at AS since,
       l.last_started_at AS until, l.rows, l.reason
  FROM vfs_call_losses AS l
  LEFT JOIN vfs_call_writers AS w
    ON w.writer = l.writer
 WHERE l.last_started_at >= :since
   AND l.first_started_at < :until
UNION ALL
SELECT 'unknown', writer, host, pid, written_at,
       complete_through, ended_at, NULL, NULL
  FROM vfs_call_writers
 WHERE complete_through < :until
   AND (
     ended_at IS NULL
     OR (ended_at > complete_through
         AND ended_at > :since)
   );
```

The query returns one of three answers:

- **Complete** (zero rows): every writer that landed a flush stored or counted every call it began during `[:since, :until)`.
- **Lost** (`state = 'lost'`): the named writer dropped `rows` records between `since` and `until` for `reason`.
- **Unknown** (`state = 'unknown'`): the named writer has not confirmed calls after `complete_through` (either it is still open and idle since `written_at`, it crashed, or its close could not finish). Inspect `host`, `pid`, and `written_at` to tell a live idle writer from a stopped one.

### Calls to connected servers still in doubt

Every call sent to a connected MCP server commits a claim row before sending and sets `answered_at` once a reply is read. A row with `answered_at IS NULL` is either currently in flight or in doubt (lost connection, HTTP 5xx, timeout after send, or process crash before settling):

```sql
SELECT call_id, claimed_at, server, tool, actor,
       session_owner_id, session_id
  FROM vfs_call_claims
 WHERE answered_at IS NULL
 ORDER BY claimed_at, call_id;
```

### Ending a writer known to be gone

A crashed writer leaves `ended_at` null and appears as `unknown` for every later window. Once you confirm the process is gone, stamp `:gone` on `:crashed_writer` so windows after `:gone` stop naming it while windows up to `:gone` remain flagged:

```sql
UPDATE vfs_call_writers
   SET ended_at = :gone
 WHERE writer = :crashed_writer
   AND ended_at IS NULL;
```

### Removing rows by hand

When a root masks `destroy` with `deny_ops` and no unmasked kernel runs the retention pass, remove expired rows directly in this order — `vfs_call_claims`, `vfs_call_subjects`, `vfs_calls`, `vfs_call_losses`, then `vfs_call_writers` — supplying the cutoff timestamp `:cutoff` and its floor id `:floor`:

```sql
DELETE FROM vfs_call_claims WHERE call_id < :floor;
DELETE FROM vfs_call_subjects WHERE call_id < :floor;
DELETE FROM vfs_calls WHERE call_id < :floor;
DELETE FROM vfs_call_losses
 WHERE writer < :floor AND last_started_at < :cutoff;
DELETE FROM vfs_call_writers
 WHERE writer < :floor
   AND (
     (ended_at IS NOT NULL AND ended_at < :cutoff)
     OR (ended_at IS NULL AND written_at < :cutoff)
   )
   AND NOT EXISTS (
     SELECT 1 FROM vfs_call_losses AS l
      WHERE l.writer = vfs_call_writers.writer
   );
```

## What the record does not say

Call-log rows are written behind through a bounded buffer so a call never blocks on its own audit row. A process crash, a full behind buffer, a permanent flush error, or a close timeout can drop buffered rows from `vfs_calls` and `vfs_call_subjects`. While 1,024 or more records wait to flush (including any flush in flight), newly recorded rows shed `arguments`, `line`, `stdout`, `stderr`, and `error_message` with `clipped` set to true while keeping counts, lengths, and version links. By contrast, `call_id` on `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history` commits in the change's own transaction and survives even when the call's row in `vfs_calls` was dropped, and `vfs_call_claims` commits synchronously before a connected MCP server tool call is sent (even when `log=False`).

A non-null `call_id` on `vfs_versions`, `vfs_trash_history`, or `vfs_rights_history` can lack a matching row in `vfs_calls` for three reasons: the file system ran with `log=False` (every call still mints a `call_id` without writing a call-log row), the row was lost before landing (check `vfs_call_losses` and `vfs_call_writers` for that window), or the row aged past `log_lifetime` and was removed by `destroy` or manual SQL deletion.

Two cases read as complete in the completeness query even though calls were lost:

- **A writer that never landed a flush.** A process killed before its first flush completes leaves no row in `vfs_call_writers` or `vfs_call_losses`. On a warm database whose kernel tables already exist, the first flush lands roughly 7 to 13 ms after the first call begins (roughly 14 to 21 ms on a brand-new database). When every flush fails from the writer's start — including a kernel store of another format — that blind window stays open until a flush lands, and the process's own log carries a `WARNING`.
- **A defect in the call log's own account.** If the in-memory accounting code itself raises an unexpected exception, the error is caught so it never stops calls or behind flushes, counted in `CallLog.failed`, and logged once at `ERROR` level with its traceback, without a row in `vfs_call_losses`.

The call log covers the calls of an open file system. A call that begins after `close()` has begun is refused as closed, reads and changes nothing, and leaves no row in `vfs_calls` or `vfs_call_losses`. Management and inspection helpers that route no op (`install_extensions`, `close`, `locate`, `locate_edge`, and `open_mounts`) and direct calls on a storage object (such as `rebuild` or an index pass) write no row here. Principal scopes are never stored.

The `client` column records the name and version an MCP client self-reported when opening its connection. It is not verified by VFS and is never consulted for access control; values that fail principal-name validation are stored as null.

## How long rows are kept, and how they are removed

Rows are kept for at least `log_lifetime` (365 days by default; `log_lifetime=None` keeps every row until an operator removes it) and are removed only when `destroy()` runs on the root's trash (`/trash`), never on a background timer and never by `rebuild()`. Because nothing runs until `destroy()` is called, `log_lifetime` is a floor; a host that never calls `destroy()` keeps every row. Pass `log=False` to disable `vfs_calls` call-log storage while still stamping a `call_id` on every change; the kernel store is not opened by `log=False` until a session is used or a connected MCP server tool is called (which commits a row to `vfs_call_claims`). A root in memory keeps its call log and claims in memory until `destroy()` runs or the process ends, so a long-lived process should put its root on a database, pass `log=False`, or set a short `log_lifetime` and call `destroy()` on a schedule.

`log_lifetime` is a setting of each file system instance and is not stored in the database. Two processes sharing one database with different lifetimes each remove by their own `log_lifetime`, so the shorter lifetime wins; give every process on one database the same `log_lifetime`. `log_lifetime` does not change any mount's stored `history_days`; update each mount separately with `set_history_days()`.

Each `destroy()` pass on the root's trash removes expired rows in bounded transactions of at most 5,000 calls, claims, and subjects by key, followed by expired loss episodes and unreferenced stale writers. A dead or unended writer (`ended_at IS NULL`) is forgotten a lifetime after its last write (`written_at`) once all its expired calls and loss episodes are gone; an idle live writer whose row was removed writes its full row back on its next flush. Removing a dead writer removes its `unknown` doubt from the completeness query as well, which is the one doubt a pass can clear if a writer's flushes failed for a long stretch before it died. Removed rows return space to the table rather than immediately shrinking disk files; on Postgres, autovacuum makes freed pages reusable inside the table. When a serving kernel masks `destroy` with `deny_ops`, run `destroy()` from a separate unmasked kernel over the same database, or run the five `DELETE` statements under [Removing rows by hand](#removing-rows-by-hand).

## The promise

Until the first release, columns may change, and a kernel store provisioned under an earlier format is refused at first touch until its tables are dropped and made again. From the first release, no column of `vfs_calls`, `vfs_call_claims`, `vfs_call_subjects`, `vfs_call_writers`, or `vfs_call_losses` will be renamed, removed, or changed in meaning; new columns may be added.
