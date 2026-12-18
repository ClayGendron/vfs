# Rights History

The rights history records every change ever made to a mount's access rights, written in the same transaction as the change itself. Every grant, revoke, posture change, membership addition, membership removal, and initial root posture planted at first touch appends one row to `vfs_rights_history` and one row per authority subject to `vfs_rights_history_subjects`. Because both commit together, a crash, rollback, or refusal leaves no change without a history row and no history row without a change.

Anyone who may read the mount's database may read the rights history. On Postgres, a role needs `SELECT` on both `vfs_rights_history` and `vfs_rights_history_subjects` (a grant on every table in the mount's schema includes both; a grant on `vfs_grants` alone does not). On SQLite, anyone who can open the database file can read both tables. A reader of the history sees past grants and memberships, who changed them and on whose behalf, and the paths that held grants, including paths whose files have since been destroyed.

The example queries below read one short run. The host sets the root posture to `none`, grants `alice@example.com` `read_write` on `/reports` and `/drafts`, briefly grants and revokes `bob@example.com` on `/scratch`, adds Alice to `group:eng`, and adds and removes `carol@example.com` in `group:reviewers`. Alice grants `bob@example.com` `read` on `/reports` and writes `/reports/q3.md`, an agent (`agent-7`) acting for her grants `bob@example.com` `read` on `/reports/notes`, and the host replaces a superseded draft at `/reports/q3.md` with the original live file. Alice then revokes Bob's grant on `/reports`, and the host removes her from `group:eng`.

## `vfs_rights_history`

One row for each committed change to `vfs_grants` or `vfs_memberships`.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `revision` | big integer, key | no | The grant revision the change advanced to; `0` for first touch. |
| `ordinal` | integer, key | no | The row's position among changes under one revision; `0` for single-change verbs. |
| `changed_at` | time | no | When the change was made; matches `granted_at` when the change wrote a rights row. |
| `verb` | text | no | `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`, or `first_touch`. |
| `path_prefix` | text | yes | The mount-relative path of a grant, revoke, posture change, or first touch; null for membership changes. |
| `principal_id` | text | no | The grantee of a grant or revoke, `*` for a posture change or first touch, or the member of a membership change. |
| `group_id` | text | yes | The group id of a membership change; null for grants, revokes, posture changes, and first touch. |
| `level` | text | yes | The access level after the change; null for a revoke and for membership changes. |
| `previous_level` | text | yes | The level of the grant or posture row replaced or removed; null when no prior row stood or for membership changes. |
| `previous_revision` | big integer | yes | The `revision` of the grant or posture row replaced or removed; null when `previous_level` is null. |
| `actor` | text | no | The caller's actor name (`authority.actor.sub`). |
| `actor_kind` | text | no | The actor's kind: `user`, `service`, `system`, or `anonymous`. |
| `provenance` | text | no | How the caller was proven: `edge`, `constructed`, `attested`, or `system`. |
| `source_identity` | text | yes | The upstream identity the caller came from, when present. |
| `call_id` | id | yes | The id of the call in `vfs_calls` that made the change; null for first touch or direct storage calls. |

## `vfs_rights_history_subjects`

One row for each subject principal an authority acted for when making a rights change; empty under the system actor.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `revision` | big integer, key | no | The history row's `revision`. |
| `ordinal` | integer, key | no | The history row's `ordinal`. |
| `principal_id` | text, key | no | One subject principal the change was made for. |

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `vfs_rights_history` | `revision`, `ordinal` |
| the key | `vfs_rights_history_subjects` | `revision`, `ordinal`, `principal_id` |
| `ix_vfs_rights_history_subjects_principal` | `vfs_rights_history_subjects` | `principal_id` |

## How values are stored

| Word | On Postgres | On SQLite |
|---|---|---|
| id | `uuid` | `BLOB` (16 big-endian bytes) |
| text | `text` or `varchar` (`COLLATE "C"` on `path_prefix`) | `TEXT` |
| integer | `integer` | `INTEGER` |
| big integer | `bigint` | `INTEGER` |
| time | `timestamp with time zone` | `TEXT` in UTC (`YYYY-MM-DD HH:MM:SS.ffffff`, no zone suffix) |

Changes are ordered by `(revision, ordinal)`, which follows commit order under the mount's revision lock. Because `changed_at` comes from the calling process's clock, replay always follows `(revision, ordinal)` rather than timestamps. Every `call_id` is stored in 16 big-endian bytes matching `vfs_calls.call_id`: Postgres displays an id as a `uuid` and SQLite displays raw id bytes through `hex(call_id)`. The 32 hexadecimal digits are the same on both, and the first twelve hex digits encode the UTC millisecond the call began so ids sort by start. On SQLite, compare `changed_at` against UTC literals formatted as `YYYY-MM-DD HH:MM:SS.ffffff` (with a space, not `T` or `Z`).

On Postgres, both tables live in the mount's schema; set `search_path` to that schema or qualify each table name. In the queries below, any colon-prefixed token such as `:revision` is a parameter whose value you supply.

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

### Every change to one principal

```sql
SELECT revision, verb, path_prefix, group_id, level,
       previous_level, actor
  FROM vfs_rights_history
 WHERE principal_id = 'alice@example.com'
 ORDER BY revision, ordinal;
```

```text
revision | verb          | path_prefix | group_id  | level      | previous_level | actor
---------+---------------+-------------+-----------+------------+----------------+-------
5        | grant         | /reports    | NULL      | read_write | NULL           | system
6        | grant         | /drafts     | NULL      | read_write | NULL           | system
9        | add_member    | NULL        | group:eng | NULL       | NULL           | system
15       | remove_member | NULL        | group:eng | NULL       | NULL           | system
```

### Every change made for one principal

```sql
SELECT h.revision, h.verb, h.path_prefix, h.principal_id,
       h.level, h.actor
  FROM vfs_rights_history_subjects AS s
  JOIN vfs_rights_history AS h
    ON h.revision = s.revision AND h.ordinal = s.ordinal
 WHERE s.principal_id = 'alice@example.com'
 ORDER BY h.revision, h.ordinal;
```

```text
revision | verb   | path_prefix    | principal_id    | level | actor
---------+--------+----------------+-----------------+-------+------------------
12       | grant  | /reports       | bob@example.com | read  | alice@example.com
13       | grant  | /reports/notes | bob@example.com | read  | agent-7
14       | revoke | /reports       | bob@example.com | NULL  | alice@example.com
```

### The rights in force at a past revision

```sql
WITH ranked_grants AS (
  SELECT path_prefix, principal_id, level, verb,
         ROW_NUMBER() OVER (
           PARTITION BY principal_id, path_prefix
           ORDER BY revision DESC, ordinal DESC
         ) AS rn
    FROM vfs_rights_history
   WHERE revision <= :revision
     AND path_prefix IS NOT NULL
),
ranked_members AS (
  SELECT group_id, principal_id, verb,
         ROW_NUMBER() OVER (
           PARTITION BY principal_id, group_id
           ORDER BY revision DESC, ordinal DESC
         ) AS rn
    FROM vfs_rights_history
   WHERE revision <= :revision
     AND group_id IS NOT NULL
)
SELECT path_prefix, principal_id, NULL AS group_id, level
  FROM ranked_grants
 WHERE rn = 1 AND verb <> 'revoke'
UNION ALL
SELECT NULL, principal_id, group_id, NULL
  FROM ranked_members
 WHERE rn = 1 AND verb = 'add_member'
 ORDER BY path_prefix NULLS LAST, principal_id,
          group_id NULLS LAST;
```

```text
path_prefix    | principal_id      | group_id  | level
---------------+-------------------+-----------+-----------
/              | *                 | NULL      | none
/.vfs/bin      | *                 | NULL      | read
/drafts        | alice@example.com | NULL      | read_write
/reports       | alice@example.com | NULL      | read_write
/reports       | bob@example.com   | NULL      | read
/reports/notes | bob@example.com   | NULL      | read
NULL           | alice@example.com | group:eng | NULL
```

### Who granted a grant that stands today

```sql
SELECT g.path_prefix, g.principal_id, g.level,
       h.actor, h.actor_kind, h.provenance, h.source_identity
  FROM vfs_grants AS g
  JOIN vfs_rights_history AS h
    ON h.revision = g.revision
   AND h.principal_id = g.principal_id
   AND h.path_prefix = g.path_prefix
 ORDER BY g.path_prefix, g.principal_id;
```

```text
path_prefix    | principal_id      | level      | actor   | actor_kind | provenance  | source_identity
---------------+-------------------+------------+---------+------------+-------------+----------------
/              | *                 | none       | system  | system     | system      | NULL
/.vfs/bin      | *                 | read       | system  | system     | system      | NULL
/drafts        | alice@example.com | read_write | system  | system     | system      | NULL
/reports       | alice@example.com | read_write | system  | system     | system      | NULL
/reports/notes | bob@example.com   | read       | agent-7 | service    | constructed | NULL
```

### The grants in force when a file version was written

```sql
WITH target AS (
  SELECT v.grant_revision
    FROM vfs_entries AS e
    JOIN vfs_versions AS v ON v.entry_id = e.entry_id
   WHERE e.path = '/reports/q3.md'
     AND e.deleted_at IS NULL
     AND v.version_number = 1
),
ranked AS (
  SELECT h.path_prefix, h.principal_id, h.level, h.verb,
         ROW_NUMBER() OVER (
           PARTITION BY h.principal_id, h.path_prefix
           ORDER BY h.revision DESC, h.ordinal DESC
         ) AS rn
    FROM vfs_rights_history AS h
    JOIN target AS t ON h.revision <= t.grant_revision
   WHERE h.path_prefix IS NOT NULL
)
SELECT path_prefix, principal_id, level
  FROM ranked
 WHERE rn = 1 AND verb <> 'revoke'
 ORDER BY path_prefix, principal_id;
```

```text
path_prefix | principal_id      | level
------------+-------------------+-----------
/           | *                 | none
/.vfs/bin   | *                 | read
/drafts     | alice@example.com | read_write
/reports    | alice@example.com | read_write
/reports    | bob@example.com   | read
```

## What the record does not say

Revisions in `vfs_rights_history` can have gaps. A gap is a revision that changed no right: revoking a grant nobody held, adding a membership that already existed, removing a membership that did not exist, finishing a posture relabel pass, or rebuilding labels during maintenance. Refused calls and resent keyed calls change nothing and write no row either.

Membership changes are reserved to the system actor, so every `add_member` and `remove_member` row records `actor = 'system'` and writes no rows to `vfs_rights_history_subjects`. A host that wants a human operator's name beside a membership change records that in its own audit log.

## How long rows are kept, and how they are removed

Rows in `vfs_rights_history` and `vfs_rights_history_subjects` are kept for the life of the mount. No statement of VFS ever updates or deletes them: neither `destroy`, nor trash retention, nor a maintenance rebuild touches either table.

Because VFS never removes rows, names of principals and paths that have since been destroyed remain in the history. An operator who must erase a principal or path deletes matching rows directly with SQL from both `vfs_rights_history_subjects` and `vfs_rights_history`. Once rows are deleted, a replay is complete only from the first row kept.

Deployments with very large histories that frequently filter `vfs_rights_history` by grantee or actor may add their own secondary index on `principal_id` or `actor`.

## The promise

Until the first release, columns may change, and a mount provisioned under an earlier format is refused at first touch until re-provisioned. From the first release, no column of `vfs_rights_history` or `vfs_rights_history_subjects` will be renamed, removed, or changed in meaning; new columns may be added.
