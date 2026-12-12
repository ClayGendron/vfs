# How others record who made a change that touches many objects, and what each layout costs a batch here

A research memo, written on 2026-12-12 for part 4 of [the plan for spec 2](plan.md), the trash history. It informs one decision: how the history of a delete, a restore and a destroy is laid out when one call acts on 10,000 files for one caller. Twenty-seven systems were read in four groups, each from a shallow clone made that day or from documents mirrored on GitHub, and two layouts were run on SQLite and on Postgres 16. Nothing was copied from any clone. The decision is not made here.

## The question

One call can delete 10,000 files in one transaction, all for the same caller. Two layouts were weighed.

- **Wide.** One history row a file. Each row repeats the verb, the time and the caller, and each has its own subject rows.
- **Header and lines.** One row a change says who, which verb and when. One short row a file points at it. The subjects are rows of the change.

A third shape came out of the reading: one record a request with the names nested inside it, or with no names at all.

## What the reading found

### 1. Who is stored once a change wherever the system was designed around a change to many objects

| Group | Who once a change | Who repeated on each object's row |
|---|---|---|
| Version control and table formats | Delta Lake (`commitInfo`), Iceberg (snapshot summary), Subversion (revision properties), Git (commit object), Mercurial (changelog entry), Hudi (action metadata) | none |
| Storage and infrastructure audit logs | MinIO audit entry, HDFS audit line, Kubernetes audit event, Ceph RGW ops log, AWS CloudTrail | none in the audit record itself |
| Database audit libraries | Hibernate Envers (`REVINFO`), pgMemento (`transaction_log`), MariaDB transaction-precise versioning | the 2ndQuadrant audit trigger, PaperTrail, django-simple-history, django-auditlog |
| File sharing and content systems | Seafile's commit, MediaWiki's revision delete, Google Drive Activity, Dropbox team log | Nextcloud's activity table, MediaWiki's page delete, the Microsoft 365 audit schema |

The systems that repeat the caller are mostly those whose hook sees one object at a time: a model callback, a signal or a row trigger. Their shape follows from the hook. Those same systems are the ones with a reported cost on bulk work.

- PaperTrail issue 1544, opened 2026-01-12, reports that destroying 100 records issues 100 inserts into `versions`, "becoming a bottleneck", and asks to capture the caller once before the loop.
- Nextcloud's activity documentation says its table "can grow into hundreds of millions of rows and dominate the size and write load of the main database" (`nextcloud-activity/docs/database.md:11-16`).
- The audit trigger's own comment says "every column you add takes up more audit table space and slows audit inserts. Every index you add has a big impact too" (`audit-trigger/audit.sql:28-33`).
- MediaWiki writes one log row a page and moved the name out of every row into an `actor` table, with the reason stated: rows refer "to the actor ID instead of storing the user ID and name/IP in every row" (`mediawiki/HISTORY:18418-18421`).

### 2. The detail for each object takes one of three forms

| Form | Systems | What it cannot answer |
|---|---|---|
| None: the record names the request's target only | HDFS (one line for a recursive delete of a million files), Kubernetes at the `Metadata` level, AWS CloudTrail for `DeleteObjects` | "What happened to object Y" |
| Nested: the names are an array or a list inside the one record | MinIO (up to 1,000 names), Ceph RGW (with each object's outcome), Mercurial (file names in the changelog entry), Seafile's merged activity (capped at 200 items) | A lookup by object without scanning records |
| Lines: one short record an object beside the header | Delta (`remove` actions), Iceberg (manifest entries), Envers (`_AUD` rows), pgMemento (`row_log`), MediaWiki revision delete (`log_search`), Subversion (changed-path items) | nothing, at the price of a join |

MediaWiki's revision delete gives its reason for the lines in a comment: "Allow for easy searching of deletion log items" (`mediawiki/includes/RevisionDelete/RevDelList.php:377-404`).

### 3. What a line repeats decides its cost

A line that points at its header repeats something on every row. Iceberg lets a manifest entry leave its snapshot id null and inherit it (`iceberg/format/spec.md:1260`). Delta repeats only a deletion time on each `remove` (`delta/PROTOCOL.md:551`). pgMemento repeats a long text key built from two times, a transaction id, an operation, a table and a schema on every row (`pgMemento/src/SETUP.sql:1005`).

### 4. A folder is one record, not one a descendant

Subversion records one change for a deleted directory (`subversion/subversion/libsvn_fs_fs/tree.c:2600-2604`). HDFS writes one audit line and one edit-log operation. Nextcloud's trash writes one row for a deleted folder, and children read the deleter from it (`nextcloud-server/apps/files_trashbin/lib/Helper.php:121-160`). The trash here already names a deleted directory's descendants by their root.

### 5. A name on the item's own row is not a history

Nextcloud's `files_trash.deleted_by` and Seafile's `FileTrash.user` sit on the trashed item's row, and both rows are removed by a restore, a permanent delete and an expiry (`nextcloud-server/apps/files_trashbin/lib/Trashbin.php:615`, `:771`; `seafevents/events/db.py:395-421`). Every system that keeps a lasting record keeps it in a separate log.

### 6. Certain records are written in the change's transaction; request records are written behind it and dropped under load

- **In the transaction.** Envers, pgMemento, the audit trigger, the temporal tables, MediaWiki's page delete, and the table formats, where the commit file is the change.
- **Behind the change.** Every storage and infrastructure audit log read. MinIO drops an entry when its buffer is full and counts it (`minio/internal/logger/target/http/http.go:597-610`). Kubernetes drops and counts by default, and its strict mode guards only the record that a request arrived (`kubernetes/staging/src/k8s.io/apiserver/pkg/endpoints/filters/audit.go:61-65`, `:107`). HDFS's audit interface says the call "must return as quickly as possible" (`hadoop/.../namenode/AuditLogger.java:44-45`), and its only certain record of a delete, the edit log, holds no caller.

This is the split spec 2 already makes: a certain record in the mount, and a cheap record behind the call.

### 7. A lookup by user is rarely indexed, and the history is often short

Only MediaWiki ships an index that leads with the actor, `(log_actor, log_timestamp)`, beside one by page and time. Envers, pgMemento, the audit trigger and PaperTrail ship none on the user. The table formats and version control scan headers. Delta keeps its log 30 days by default and its checkpoints drop `commitInfo`, so the who goes first (`delta/PROTOCOL.md:931`). Iceberg expires snapshots at 5 days by default. Nextcloud's activity rows expire at 365 days. MediaWiki's log and the version control systems keep everything.

### 8. Bulk calls lose their history where the history rides a per-object hook

Envers does not capture bulk criteria updates and deletes (`hibernate-orm/documentation/.../Envers.adoc:31-36`). PaperTrail and django-simple-history write nothing for the bulk calls that skip callbacks and signals; django-simple-history ships helpers that insert the history rows in one bulk insert. The trash verbs here are set-based already, so no such gap exists to close.

## What was measured here

Run on 2026-12-12 at `dev` `e1a5c77f`, on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1, on one four-core machine ([the probe](probes/part_4_what_each_layout_costs_a_batch.py), [its output](probes/part_4_output.md)). The probe writes 10,000 files in one call and deletes them in one call. It then inserts, through the tree's `bulk_insert` and in one transaction, the rows a 10,000-file delete for one caller would write under each layout, five times on fresh tables, and reports the median. The times are one machine's; the proportions are what is read from them.

| | SQLite | Postgres |
|---|---|---|
| Write 10,000 files, as built | 6,113 to 6,635 ms | 8,236 to 8,779 ms |
| Delete 10,000 files, as built | 1,656 to 1,740 ms, 20 statements | 2,506 to 2,536 ms, 14 statements |
| Wide, with lookup indexes: 20,000 rows | 272 to 300 ms, 4 inserts, 4,304 KiB | 249 to 272 ms, 5,048 KiB |
| Header and lines, with lookup indexes: 10,002 rows | 132 to 133 ms, 3 inserts, 2,432 KiB | 143 to 167 ms, 3,192 KiB |
| Wide, keys only | 214 to 242 ms, 2,784 KiB | 248 to 257 ms, 3,792 KiB |
| Header and lines, keys only | 120 to 128 ms, 1,456 KiB | 130 to 132 ms, 2,064 KiB |

- **A write batch writes no trash history under either layout.** Only a delete, a restore, a destroy and a move that replaces a live file write it.
- **Header and lines adds 6 to 8% to a 10,000-file delete; wide adds 10 to 17%.** That is about 13 to 17 microseconds a file against about 25 to 30.
- **Header and lines takes a little over half the space:** about 243 bytes a file on SQLite and 319 on Postgres, against 430 and 505.
- **The lookup indexes cost little:** 5 to 60 ms in 10,000 rows.

A second probe ([the same output](probes/part_4_output.md)) ran a delete, a restore, a second delete, a delete of a directory, a move that replaces a live file and a destroy as one caller on SQLite. The caller's name was in no column of any table afterwards. The move left the file it replaced in the trash as a root of its own.

## What this means for the decision

- Storing the caller once a change is what every system built around multi-object changes does, and it measured at about half the cost here.
- Lines are what make "who deleted this file" a lookup. Without them the question cannot be answered, and with the names nested it is a scan.
- A line should repeat only a short fixed-width pointer. The change's id is a 16-byte value on both engines.
- The record belongs in the change's transaction, in its own tables, and one row a root with none for a descendant matches the prior art.
- The evidence against header and lines is on the read side: "who deleted this file" is a join, where a wide row answers alone. Envers and pgMemento both pay that join.

## Sources

Clones are siblings of the checkout under `/home/user/`, shallow and sparse, refreshed on 2026-12-12, unmodified.

| Clone | License | Commit |
|---|---|---|
| `delta` | Apache-2.0 | 260694f |
| `iceberg` | Apache-2.0 | f875c6d |
| `subversion` | Apache-2.0 | 6103c25 |
| `git` | GPL-2.0 | effcdde |
| `hudi` | Apache-2.0 | e8ca640 (docs), f32a728 (schema) |
| `minio` | AGPL-3.0 | 7aac2a2 |
| `hadoop` | Apache-2.0 | 3ba0079 |
| `kubernetes` | Apache-2.0 | b63bb47 |
| `ceph` | LGPL-2.1 or LGPL-3 | 6b78e82 |
| `juicefs` | Apache-2.0 | 85df3c1 |
| `hibernate-orm` | Apache-2.0 | bbf4da2 |
| `pgMemento` | LGPL-3.0 | f09c44c |
| `audit-trigger` | PostgreSQL License | fdc3ade |
| `paper_trail` | MIT | 86ce1b8 |
| `django-simple-history` | BSD-3-Clause | 2ab3ee4 |
| `django-auditlog` | MIT | 6a2a88f |
| `sql-docs` | CC BY 4.0 | ca50182 |
| `mariadb-docs` | CC BY-SA or GNU FDL | a3fd5a9 |
| `nextcloud-server` | AGPL-3.0-or-later | 038fcd1 |
| `nextcloud-activity` | AGPL-3.0-or-later | 2b1af67 |
| `mediawiki` | GPL-2.0-or-later | 64d034a |
| `seafile-server` | AGPL-3.0 with an OpenSSL exception | 85eefa2 |
| `seafevents`, `seahub` | Apache-2.0 | 87acb12, 6716e19 |
| `office-365-management-api` | CC-BY-4.0 | f22300e |
| `dropbox-api-spec` | MIT | 7a97802 |
| `google-api-go-client` | BSD-3-Clause | 748cdd4 |

Mercurial 7.2.6 was read from its source archive on PyPI. The AWS statements are from the archived `awsdocs/amazon-s3-userguide` mirror at 838da1b, whose date could not be read.

## Not checked

- No other system was run. Every row count for another system is read from its code or its documents.
- The vendor sites of AWS, Google and Microsoft were not reachable. Their current behaviour for a batch delete was not verified, and Perforce was not read at all.
- The comments on the PaperTrail issues were not read, only the issue bodies.
- The probe inserts the history rows in a transaction of their own, beside the delete and not inside it. The delete itself was timed once on each engine in each run.
- No read was measured: neither the join that header and lines needs, nor a lookup by actor, by subject or by path at the table's standing size.
- A restore, a destroy, a retention slice and a replacing move were not timed. Only a delete was.
- Postgres 16 alone was run, of the versions the project supports.

## One line

Systems built around a change to many objects store the caller once and keep one short record an object beside it, and here that layout adds 6 to 8% to a 10,000-file delete where one wide row a file adds 10 to 17%.
