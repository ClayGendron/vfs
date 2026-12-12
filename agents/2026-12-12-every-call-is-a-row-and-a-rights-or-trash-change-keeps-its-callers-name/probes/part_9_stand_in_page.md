# Call Log (a stand-in page for the probe)

The examples on this page come from one short run. Alice wrote `/reports/q3.md` and read it back. An agent acting for Alice searched `/reports` twice and wrote one file. Bob read `/reports/q3.md` the next day.

## `probe_calls`

One row for each call.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call's id. |
| `started_at` | time | no | When the call began. |
| `elapsed_ns` | big integer | yes | How long it ran. |
| `verb` | text | no | The verb called. |
| `status` | text | no | How it fared. |
| `actor` | text | no | Who called. |
| `path` | text | yes | The one path asked for. |
| `clipped` | boolean | no | Whether text was cut. |

## `probe_call_subjects`

One row for each subject of a call.

| Column | Type | Null | What it holds |
|---|---|---|---|
| `call_id` | id, key | no | The call. |
| `principal_id` | text, key | no | The subject. |
| `started_at` | time | no | When the call began. |

## Indexes

| Index | Table | Columns |
|---|---|---|
| the key | `probe_calls` | `call_id` |
| `ix_probe_calls_started_at` | `probe_calls` | `started_at` |
| `ix_probe_calls_actor` | `probe_calls` | `actor`, `started_at` |
| the key | `probe_call_subjects` | `call_id`, `principal_id` |
| `ix_probe_call_subjects_principal` | `probe_call_subjects` | `principal_id`, `started_at` |

## Queries

### Every call one actor made

```sql
SELECT verb, path, status
  FROM probe_calls
 WHERE actor = 'alice@example.com'
 ORDER BY started_at;
```

```text
verb  | path           | status
------+----------------+-------
write | /reports/q3.md | ok
read  | /reports/q3.md | ok
```

### Every call made for one principal

```sql
SELECT c.actor, c.verb, c.path
  FROM probe_call_subjects AS s
  JOIN probe_calls AS c ON c.call_id = s.call_id
 WHERE s.principal_id = 'alice@example.com'
   AND c.actor <> 'alice@example.com'
 ORDER BY s.started_at;
```

```text
actor   | verb  | path
--------+-------+------------------
agent-7 | grep  | /reports
agent-7 | grep  | /reports
agent-7 | write | /reports/notes.md
```

### Calls for each actor on each day

```sql
-- Postgres
SELECT CAST(started_at AS date) AS day, actor,
       count(*) AS calls
  FROM probe_calls
 GROUP BY 1, 2
 ORDER BY 1, 2;
```

```sql
-- SQLite
SELECT date(started_at) AS day, actor,
       count(*) AS calls
  FROM probe_calls
 GROUP BY 1, 2
 ORDER BY 1, 2;
```

```text
day        | actor             | calls
-----------+-------------------+------
2026-12-01 | agent-7           | 3
2026-12-01 | alice@example.com | 2
2026-12-02 | bob@example.com   | 1
```

### Whether a window is complete

```sql
SELECT 'lost' AS state, l.writer, l.rows, l.reason
  FROM probe_call_losses AS l
 WHERE l.last_started_at >= :since
   AND l.first_started_at < :until
UNION ALL
SELECT 'unknown', writer, NULL, NULL
  FROM probe_call_writers
 WHERE complete_through < :until
   AND (ended_at IS NULL
        OR (ended_at > complete_through
            AND ended_at > :since));
```

### The slowest verbs, by percentile

<!-- skip: next -->

```sql
-- Postgres
SELECT verb,
       percentile_cont(0.95) WITHIN GROUP
         (ORDER BY elapsed_ns) AS p95
  FROM probe_calls
 GROUP BY verb;
```
