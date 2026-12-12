# Trash History

The trash history records every committed change to a mount's trash, written in the same transaction as the change itself. Every delete, replacing move, restore, destroy, and retention expiry writes one row to `vfs_trash_history`, one row per authority subject to `vfs_trash_history_subjects`, and one short row per acted-on file or root to `vfs_trash_history_entries`. Because the history commits with the change, a crash, rollback, or refusal leaves no change without a history row and no history row without a change.

Anyone who may read the mount's database may read the trash history. On Postgres, a role needs `SELECT` on all three tables (`vfs_trash_history`, `vfs_trash_history_subjects`, and `vfs_trash_history_entries`; a grant on every table in the mount's schema includes all three, while a grant on `vfs_entries` alone does not). On SQLite, anyone who can open the database file can read all three tables. A reader sees who deleted, restored, replaced by move, destroyed, and expired each file, on whose behalf they acted, and the paths of files that have since been destroyed.

The example queries below read one short run. Alice (`alice@example.com`) writes `/reports/q3.md`, `/reports/summary.md`, `/reports/notes.md`, and `/reports/draft.md`, deletes `/reports/q3.md` and `/reports/summary.md` in one call, and restores `/reports/q3.md` to `/reports/q3-final.md`. An agent (`agent-7`) acting for Alice replaces `/reports/notes.md` with a move and deletes `/reports/draft.md`, and Bob (`bob@example.com`) destroys `/reports/draft.md` from trash.

## `vfs_trash_history`

One row for each committed trash change.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change's id, made from `changed_at`, so the key's order is time order. |
| `changed_at` | time | no | When the change was made; matches `deleted_at` on `delete` and replacing `move`, and `updated_at` on a moved `restore`. |
| `verb` | text | no | `delete`, `move`, `restore`, `destroy`, or `expire`. |
| `actor` | text | no | The caller's actor name (`authority.actor.sub`). |
| `actor_kind` | text | no | The actor's kind: `user`, `service`, `system`, or `anonymous`. |
| `provenance` | text | no | How the caller was proven: `edge`, `constructed`, `attested`, or `system`. |
| `source_identity` | text | yes | The upstream identity the caller came from, when present. |
| `call_id` | id | yes | The id of the call in `vfs_calls` that made the change; null for direct storage calls or `rebuild`. |

## `vfs_trash_history_subjects`

One row for each subject principal an authority acted for when making a trash change; empty under the system actor.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change's `change_id`. |
| `principal_id` | text, key | no | One subject principal the change was made for. |

## `vfs_trash_history_entries`

One short row for each file or deleted root a trash change acted on.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `change_id` | id, key | no | The change's `change_id`. |
| `entry_id` | id, key | no | The file's id, the value of `vfs_entries.entry_id`. |
| `kind` | text | no | The row's kind. A `directory` row stands for everything beneath it. |
| `path` | text | no | Where the file stood when the change was made, relative to the mount. |
| `to_path` | text | yes | Where a restore moved the file when different from `path`; null otherwise. |

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `vfs_trash_history` | `change_id` |
| `ix_vfs_trash_history_actor` | `vfs_trash_history` | `actor`, `change_id` |
| `ix_vfs_trash_history_call` | `vfs_trash_history` | `call_id` |
| the key | `vfs_trash_history_subjects` | `change_id`, `principal_id` |
| `ix_vfs_trash_history_subjects_principal` | `vfs_trash_history_subjects` | `principal_id`, `change_id` |
| the key | `vfs_trash_history_entries` | `change_id`, `entry_id` |
| `ix_vfs_trash_history_entries_entry` | `vfs_trash_history_entries` | `entry_id`, `change_id` |
| `ix_vfs_trash_history_entries_path` | `vfs_trash_history_entries` | `path`, `change_id` |

## How values are stored

| Word | On Postgres | On SQLite |
|---|---|---|
| id | `uuid` | `BLOB` (16 big-endian bytes) |
| text | `text` or `varchar` (`COLLATE "C"` on `path` and `to_path`) | `TEXT` |
| time | `timestamp with time zone` | `TEXT` in UTC (`YYYY-MM-DD HH:MM:SS.ffffff`, no zone suffix) |

Every `change_id` and `entry_id` is stored in big-endian byte order, so sorting or ranging by `change_id` follows chronological order on both engines without joining `changed_at`; the first twelve hex digits encode the UTC millisecond, and SQLite displays raw id bytes cleanly with `hex(change_id)`. On SQLite, compare `changed_at` against UTC literals formatted as `YYYY-MM-DD HH:MM:SS.ffffff` (with a space, not `T` or `Z`).

On Postgres, all three tables live in the mount's schema; set `search_path` to that schema or qualify each table name. In the queries below, any colon-prefixed token such as `:entry_id` or `:change_id` is a parameter whose value you supply.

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

### Who deleted the file at a path

```sql
SELECT h.verb, h.actor, h.actor_kind, h.provenance,
       h.source_identity, e.kind, e.to_path
  FROM vfs_trash_history_entries AS e
  JOIN vfs_trash_history AS h
    ON h.change_id = e.change_id
 WHERE e.path = '/reports/q3.md'
 ORDER BY e.change_id;
```

### Everything that happened to one file

```sql
SELECT h.verb, h.actor, h.actor_kind, h.provenance,
       e.path, e.to_path
  FROM vfs_trash_history_entries AS e
  JOIN vfs_trash_history AS h
    ON h.change_id = e.change_id
 WHERE e.entry_id = :entry_id
 ORDER BY e.change_id;
```

### Every trash change one actor made

```sql
SELECT h.verb, h.actor, e.kind, e.path, e.to_path
  FROM vfs_trash_history AS h
  JOIN vfs_trash_history_entries AS e
    ON e.change_id = h.change_id
 WHERE h.actor = 'alice@example.com'
 ORDER BY h.change_id, e.path;
```

### Every trash change made for one principal

```sql
SELECT h.verb, h.actor, h.actor_kind, e.kind, e.path,
       e.to_path
  FROM vfs_trash_history_subjects AS s
  JOIN vfs_trash_history AS h
    ON h.change_id = s.change_id
  JOIN vfs_trash_history_entries AS e
    ON e.change_id = h.change_id
 WHERE s.principal_id = 'alice@example.com'
 ORDER BY h.change_id, e.path;
```

### The files of one change

```sql
SELECT kind, path, to_path
  FROM vfs_trash_history_entries
 WHERE change_id = :change_id
 ORDER BY path;
```

## What the record does not say

A deleted directory is recorded as one `directory` row that stands for everything beneath it; individual descendants are not listed in `vfs_trash_history_entries`, and targets covered by another target's cascade in the same delete batch get no row of their own. A parent directory minted by `restore(..., parents=True)` is a create and gets no row either.

A `move` with `replace=True` that replaces live files puts those replaced files in the trash and writes one change with `verb = 'move'` naming the replaced files. A `copy`, write, edit, overwrite, or non-replacing move writes nothing here.

An `expire` row is written by the retention pass when it destroys expired roots: its actor is the caller of `destroy` at the trash's head, or `system` when `rebuild` runs the pass. Removing a mount deletes its mount point as `system`, so the change row names `actor = 'system'` with no subject rows. Refused calls, resent keyed calls, and retention passes that find no expired root change nothing and write no row.

## How long rows are kept, and how they are removed

Rows in the three tables are kept for the mount's `history_days` (365 days by default, set at first touch and updated with `set_history_days()`), and never for less than the mount's `trash_days` so a file still in the trash keeps the row of its delete.

The retention pass — run by `destroy` at the trash's head and automatically during `rebuild` — removes expired history in its fifth phase, oldest first, in serialized slices of at most 5,000 file rows per commit, reporting the removed file-row count on `RetentionReport.history_removed`. No other statement of VFS updates or deletes trash history rows.

An operator who must erase a principal or path sooner deletes matching rows directly with SQL from `vfs_trash_history_entries`, `vfs_trash_history_subjects`, and `vfs_trash_history` in that order.

## The promise

Until the first release, columns may change, and a mount provisioned under an earlier format is refused at first touch until re-provisioned. From the first release, no column of `vfs_trash_history`, `vfs_trash_history_subjects`, or `vfs_trash_history_entries` will be renamed, removed, or changed in meaning; new columns may be added.
