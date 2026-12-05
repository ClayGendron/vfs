# A rights change leaves a history row in its own transaction

A draft, written on 2026-12-05 from the ruling of that day on [the action log's spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decision 3, and written out in full the same day. It is not reviewed, and nothing is built. It was checked against the branch `the-rulings-of-2026-12-05-are-written-into-their-specs` at `a9867c86`, whose `src/`, `tests/` and `crates/` are those of `dev` at `64179203`. It serves no roadmap story: the roadmap has none for a history of rights, and the ruling puts it in 0.1.0. It rests on the rights tables and the grant revision as built, on the version rows' precedent, and on two probes run for it on SQLite 3.50.4 with SQLAlchemy 2.0.52 and Python 3.13.11; the probes and what they printed are in [probes/](probes/output.md). No Postgres server was reached, and every Postgres claim here is read or inferred.

## The outcome wanted

An operator opens the database a mount runs on and reads one table, `vfs_rights_history`. It holds one row for every change ever made to the mount's rights: each grant, revoke, posture change, member added and member removed, and the posture the mount was given when it was first provisioned. A row says what was done, on which path or to which group, to which principal, at which level and from which level, by which actor for which subjects with which provenance, and when.

Every answer is certain. A rights change and its history row are written in one transaction, so both happened or neither did. A crash, a lost connection or a refusal leaves no change without its row and no row without its change. A grant made on Monday and revoked on Tuesday is still two rows on Wednesday, and the revoke's row says what level it took away.

The table is complete from the mount's first touch. So the rights in force at any past moment are found by replaying the rows up to it, and a replay of every row gives back the rights tables exactly. A version row already names the grant revision it was written under (`vfs_versions.grant_revision`), so "which grants allowed this write" becomes one query.

No verb reads the table and no caller can reach it. It is read with SQL by whoever may read the mount's database.

## Builds on

- **The rights tables, built on `dev`.** `vfs_grants` holds one row for each principal and path prefix, with `level`, `granted_by`, `granted_at` and `revision` (`src/vfs/models/rows.py:837-850`). `vfs_memberships` holds one row for each direct membership, with `granted_by` and `granted_at` and no revision (`rows.py:855-864`). A posture is the grant row of the principal `*` (`src/vfs/authority.py`, `EVERYONE_NAME`).
- **The grant revision, built on `dev`.** `vfs_meta.grant_revision` is a mount-wide counter (`rows.py:668-670`). Every grant, revoke, posture change and membership change advances it as the first statement of its transaction, so rival rights changes serialize behind that row's lock (`src/vfs/storage/backends/database/revision.py:56-60`, `src/vfs/storage/backends/database/backend.py:1350`, `src/vfs/storage/backends/database/rights.py:1168`, `:1203`). This spec calls that lock the admin lock, as the code does.
- **One transaction for each rights change, built on `dev`.** `grant`, `revoke`, `set_posture`, `add_member` and `remove_member` each run their body in one writer transaction through `_execute_write` and `_mutate`, which commit only when the result has no fatal error (`backend.py:1418-1427`, `:1533-1543`). `METHOD_ATOMICITY` names four of them `whole_batch` and `set_posture` `resumable` (`src/vfs/storage/protocol.py:142-146`). How the posture change splits is under What the code does today.
- **The version rows, built on `dev`.** `vfs_versions` names the actor, the provenance, the source identity and the grant revision of each stored version, and `vfs_version_subjects` its subjects, written in the transaction of the change (`rows.py:539-579`, `src/vfs/storage/backends/database/versions.py:184-201`). This is the shape followed here: the record of who changed a thing is the mount's, and it commits with the change.
- **The commit guard's seams, built on `dev`.** Every mutation commits between the seams `mutate:before-commit` and `mutate:after-commit` (`src/vfs/storage/backends/database/commits.py:73-75`), where the tests of `tests/storage/database/test_commits.py` stage a lost connection. The fault tests below use them.
- **The action log, specified on `dev` and not built.** Its decision 3 rules that the log writes every row behind and may lose rows, and that a record that must be certain is the mount's to write with the change. Its row for a rights call holds the call's path and caller, and, by its choice 4 as ruled, the principal, the level, the posture, the group and the member in `arguments`, unless the host sets `log_text=False` (its decision 12). Its table is read with plain SQL and no method (its decision 20). Nothing here waits for it, and it waits for nothing here. The two are built in either order.

## Terms

- **A rights change.** A commit that inserts, updates or deletes a row of `vfs_grants` or `vfs_memberships`. The five verbs make them, and first touch makes one when it plants the root's posture.
- **The rights tables.** `vfs_grants` and `vfs_memberships`.
- **The history.** The table `vfs_rights_history` and the code that writes it.
- **A replay.** Reading the history in key order and applying each row to an empty pair of rights tables: a grant, a posture change and a first touch write the row for their principal and path, a revoke deletes it, a member added writes the membership and a member removed deletes it.

## What the code does today

- **A grant made again replaces its row in place.** `_upsert_grant` updates the row of the same principal and path, and inserts only when no row was updated (`rights.py:1467-1490`). The update writes `level`, `granted_by`, `granted_at` and `revision` over the old values. Run: `bob` on `/eng` went from `read` by `system` at revision 2 to `contribute` by `alice-granter` at revision 3, and nothing kept the earlier level or grantor ([probes/output.md](probes/output.md), section 1). A grant made again at the same level rewrites `granted_by` and `revision` all the same (run).
- **A revoke deletes its row and keeps nothing.** `revoke_rows` deletes the row and stamps the principal (`rights.py:1054-1071`). Its authority is accepted and dropped (`del authority`, `:1048`).
- **A member removed is the same.** `remove_member_rows` deletes the membership (`rights.py:1204-1210`).
- **A posture change overwrites its row, then relabels in later transactions.** `set_posture` writes the `*` row through `_upsert_grant` (`rights.py:1141-1142`), so the level it replaces is overwritten as a grant's is. Its first transaction holds the revision bump, the stamp of `*`, the relabel mark and the posture row; the posture is in force for every reader from that commit (`backend.py:1122-1145`, `src/vfs/storage/backends/database/labels.py:259-277`). The labels beneath it are then rewritten one chunk per transaction by `_settled` (`backend.py:1359-1386`), and the last chunk clears the mark and advances the revision again (`labels.py:387-388`). Run on 2,500 files: three transactions, the first holding `UPDATE vfs_grants`, the second the label updates, the mark's delete and a second bump, the third finding no mark (probes, section 2).
- **Some revisions change no right.** The relabel's end (`labels.py:388`) and the maintenance rebuild of labels (`labels.py:511`) each advance the revision. A revoke of a grant nobody holds, an `add_member` of a membership that exists and a `remove_member` of one that does not each succeed, commit, and advance the revision with no row changed (run, probes section 3). A refused change commits nothing and leaves the revision as it was (run).
- **First touch plants the root's posture.** `_provision` inserts the `*` row at `/` with `granted_by = 'system'` and `revision = 0`, inside a savepoint that a rival's first touch may roll back (`src/vfs/storage/backends/database/engine.py:590-593`, `:623`; `rights.py:1223-1232`).
- **A mount of another format is refused.** First touch compares `schema_format_version` with `SCHEMA_FORMAT_VERSION`, 29 today, and refuses a mismatch with `schema_mismatch` and "re-provision the mount" (`rows.py:138`, `engine.py:865-873`). An existing mount is never given a table it lacks (`engine.py:580-584`).
- **A delete, a restore and a destroy name no one.** `delete_rows` drops its authority (`src/vfs/storage/backends/database/trash.py:177`). `restore_rows` reads it only to find the caller's own deleted row (`trash.py:365`). `destroy_rows` reads it only to decide what the caller may remove (`trash.py:479`), and its purge deletes the entry's versions with it (`trash.py:834-838`). Run: after a delete, a restore, a second delete and a destroy by `carol-deleter`, no column of any table of the mount held that name (probes, section 4).
- **Only the database storage keeps rights.** `DatabaseStorage` is the one class in `src/` that implements `SupportsGrants` (`protocol.py:481-546`); `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage` are built on it. A mount whose storage lacks the family is not offered the grant verbs (`GRANT_OPS`, `src/vfs/ops.py:103`; `protocol.py:791`).
- **Two modules are held at their line count.** `rights.py` at 1,538 and `backend.py` at 1,551 (`tests/lint/allowlist.py:31-37`); a module that grows fails the lint.

## The problem

Changes to rights are the first thing a security review asks a governed store to account for, and they are the one kind of change vfs keeps no history of. The present state is certain and the past is gone: a grant made on Monday and revoked on Tuesday has left nothing by Wednesday, and a grant made again has erased who made it first. The action log will hold a row for each of those calls, but it may lose rows, and a host may leave its arguments out. So "who could read this folder last month, and who made it so" has no certain answer anywhere.

The scale makes the record cheap. The reference deployment makes a rights change a few times a day, each already a transaction of its own under the admin lock. One more row in that transaction is paid a few times a day, not on the 150,000 verb calls, the million file writes or the eleven million index visits.

## Decisions

### 1. Decided 2026-12-05: the history of rights changes is kept by the mount, in the transaction of the change

A record is certain only when it commits with its change, and only the mount holds that transaction. A row in the kernel's store, claimed before the change and completed after it, leaves a crash's row in doubt, and it is written in another database when the mount is not the root. The action log may lose rows by its own ruling. So the history is a table of the mount, beside `vfs_grants`, written by the statements that change the rights.

### 2. Each rights change adds exactly one row, in the change's own transaction, and no row is ever updated

A grant, a revoke, a posture change, a member added and a member removed each add one row when, and only when, they change a row of the rights tables. First touch adds one when it plants the root's posture. No statement of vfs updates or deletes a history row. Reason: an added row cannot be made wrong by a later change, so the history is a log of facts and never a state that drifts. The reference deployment calls these verbs a few times a day, so a row for each costs nothing a reader can see.

The transaction is the one each verb already runs:

| Change | The transaction its row commits in |
|---|---|
| `grant`, `revoke` | The one `_grant_write` runs: the revision bump, the gate, the row's write, the stamp, and now the history row (`backend.py:1333-1357`). |
| `set_posture` | The first of its transactions, the same `_grant_write` that writes the posture row and the relabel mark. The row records the posture row's commit, which puts the posture in force for every reader. The relabel transactions that follow write no history row, and a relabel that fails leaves the posture row, its mark and its history row standing. |
| `add_member`, `remove_member` | The one `_execute_write` runs: the bump, the checks, the membership's write, the stamp, and now the history row. |
| First touch | The provisioning transaction, inside the savepoint that a rival's first touch may roll back, so a lost race leaves neither the posture row nor its history row. |

Reason for the posture's row in its first transaction: that commit is the change. From it on, every reader compiles the new posture as a cover or a hole over the region still being relabelled (`rights.py:1-23`), so the rights in force changed there. The relabel rewrites labels, which are a derived copy of the posture rows; it changes no right.

### 3. The table is `vfs_rights_history`, a mount table of fifteen columns

It is built in `build_vfs_tables` with the mount's other tables, in the mount's schema on Postgres and the mount's file on SQLite. `VFSTables` gains the field `rights_history`. No kernel table prefix begins so (`src/vfs/models/kernel_rows.py:30`).

| Column | Type | Null | What it holds |
|---|---|---|---|
| `revision` | `BigInteger().with_variant(Integer, "sqlite")`, key | no | The grant revision the change's transaction advanced to; 0 for first touch. |
| `ordinal` | `Integer`, key | no | The row's place among the rows of one revision; 0 for every row written by this spec. |
| `changed_at` | `DateTime(timezone=True)` | no | When the change was made: the same instant written to the rights row's `granted_at`. |
| `verb` | `String(16)` | no | `grant`, `revoke`, `set_posture`, `add_member`, `remove_member` or `first_touch`. |
| `path_prefix` | `BytewiseString(MAX_PATH_LENGTH)` | yes | The mount-relative path of a grant, a revoke, a posture change or first touch, as `vfs_grants.path_prefix` holds it; null for the membership verbs. |
| `principal_id` | `String(MAX_PRINCIPAL_ID_LENGTH)` | no | The grantee of a grant or a revoke, `*` for a posture change and first touch, the member of a membership change. |
| `group_id` | `String(MAX_PRINCIPAL_ID_LENGTH)` | yes | The group of a membership change; null otherwise. |
| `level` | `String(16)` | yes | The level the row holds after the change: the grant's level or the posture; null for a revoke and for the membership verbs. |
| `previous_level` | `String(16)` | yes | The level of the grant row this change replaced or removed; null where no row stood, and for the membership verbs. |
| `previous_revision` | `BigInteger` | yes | The `revision` of the grant row this change replaced or removed, which is the key of the history row that wrote it; null where `previous_level` is. |
| `actor` | `String(MAX_PRINCIPAL_ID_LENGTH)` | no | The authority's actor, `authority.actor.sub`, the value `granted_by` holds. |
| `actor_kind` | `String(16)` | no | `user`, `service`, `system` or `anonymous` (`authority.py:48`). |
| `provenance` | `String(16)` | no | `edge`, `constructed` or `system` (`authority.py:53`). |
| `source_identity` | `String(MAX_PRINCIPAL_ID_LENGTH)` | yes | The authority's source identity, as `vfs_versions` holds it. |
| `subjects` | `Text` | no | The subjects' names as JSON, sorted: `json.dumps(list(authority.subject_names), ensure_ascii=False, separators=(",", ":"))`; `[]` for the system actor. |

The widths and types are the tree's own: a principal id is `String(255)` in every rights column (`rows.py:841`, `:844`, `:858-860`), a path prefix is `BytewiseString(1024)` (`rows.py:842`, `src/vfs/paths.py:41`), a level is `String(16)` (`rows.py:843`), and an instant is `_timestamp()` (`rows.py:213-215`). Reason for `previous_level` and `previous_revision`: a revoke's row then says what it took away without a second query, and the grantor of what a change replaced is one lookup by key, so the row is read alone. Reason for the subjects as sorted JSON in the row and not a child table: one insert and one table to read, and the same bytes the action log writes for the same authority (its decision 6), so an operator compares the two columns directly; the departure from `vfs_version_subjects`, which keeps subjects as rows, is named under Choices to confirm.

A name that a Postgres text column cannot hold, a NUL or an unpaired surrogate, is written as given and not cleaned. An authority from a token cannot carry one (`authority.py:87`, `:416-424`). One built in process can, and its rights change then fails whole on Postgres: as it already does today when the actor holds the name, since `granted_by` stores it, and newly when only a subject does, since no rights table stores subjects today. A write by such an authority already fails the same way at `vfs_version_subjects`. Reason: a certain record does not alter what it records, and the mount already refuses to store such a name rather than change it.

### 4. The key is `(revision, ordinal)`, and the table has no other index

The primary key is the pair. A rights change advances the revision once under the admin lock, so no two committed transactions hold one revision, and the key is unique without an arbiter. A change whose insert met an existing key would fail with the engine's integrity error and commit nothing. `ordinal` is 0 for every row this spec writes; it exists so that a later verb that changes many rights in one transaction writes one row for each under one revision, with no change to the key (decision 9).

No secondary index is made. Reasons: the key orders the table by revision, which is the order of the changes; `vfs_grants.revision` and `previous_revision` each join to it by equality on its leading column, and `vfs_versions.grant_revision` bounds a range of it; and every other question an operator asks is a scan of a table that holds a few rows a day. Run on SQLite with no index: at 10,000 rows a month's window, one principal's changes and one group's members each took under a millisecond, and at 1,000,000 rows, about a hundred times the reference deployment's rate for ten years, each took 84 to 130 ms ([probes/output.md](probes/output.md)). An operator who keeps a far larger history adds an index on `principal_id` or `changed_at`; the reference page says so.

### 5. What each change writes

Every row's last five columns are the authority's, as decision 3 gives them, the key is the change's revision and ordinal 0, and `changed_at` is one `datetime.now(UTC)` read by the change and written both to the rights row's `granted_at` and to the history row. The rest:

| Change | When a row is written | `verb` | `path_prefix` | `principal_id` | `group_id` | `level` | `previous_level`, `previous_revision` |
|---|---|---|---|---|---|---|---|
| A grant | It passed its gate and wrote its row | `grant` | the path | the grantee | null | the level granted | the replaced row's, or null |
| A revoke | It deleted a row | `revoke` | the path | the grantee | null | null | the removed row's |
| A posture change | It passed its gate and wrote the `*` row | `set_posture` | the path | `*` | null | the posture | the replaced `*` row's at that path, or null |
| A member added | It inserted the membership | `add_member` | null | the member | the group | null | null, null |
| A member removed | It deleted the membership | `remove_member` | null | the member | the group | null | null, null |
| First touch | It planted the root's posture | `first_touch` | `/` | `*` | null | the host's posture | null, null |

A grant made again at the level it already holds writes a row, with `level` equal to `previous_level`. Reason: it rewrote the grant row's `granted_by`, `granted_at` and `revision`, so a replay must see it to give back the row as it stands. A posture change to the posture already in force writes one for the same reason. First touch's row has `revision` 0, `actor` `system`, `actor_kind` `system`, `provenance` `system`, `source_identity` null and `subjects` `[]`, the values its posture row's `granted_by` and `revision` already state.

### 6. A call that changes no row writes none, and a refused call writes none

A revoke of a grant nobody holds, an `add_member` of a membership that exists and a `remove_member` of one that does not each commit their revision bump and nothing else; they write no history row. A call refused by its gate, by a lawful-principal check, by a cycle or depth check or by the system-actor check returns a fatal error, rolls back, and writes none. Reason: the history records changes to the rights, and these calls change none; the action log records the call itself. The consequence: the history's revisions have gaps, at these calls, at each relabel's end and at each maintenance rebuild of labels. The reference page says that a gap is a revision that changed no right.

### 7. The prior grant row is read under the admin lock, by its unique key

A grant, a revoke and a posture change first read the row of their principal and path, `level` and `revision`, with one `SELECT` by `uq_vfs_grants_key` (`rows.py:847`). A grant and a posture change then update that row or insert one; a revoke deletes it. Reason: the history needs the level and revision it replaces, and the admin lock, taken first in the same transaction, holds every other rights change off, so the row read is the row written over. The update-then-insert of `_upsert_grant` becomes read-then-write: over no row it is a `SELECT` and an `INSERT` where it was an `UPDATE` that found nothing and an `INSERT`, the same count; over an existing row it is a `SELECT` and an `UPDATE` where it was an `UPDATE` alone, one more. `UPDATE … RETURNING` does not return a row's old values on the Postgres versions served before 18, and the select is the same statement on every engine. A member's change reads nothing more: `add_member` already reads whether the membership exists (`rights.py:1178-1180`), and a membership has no level or revision to record.

### 8. Where the code lives

- **`src/vfs/storage/backends/database/rights_history.py`, new.** The statements that change the rights tables and record each change: `write_grant` (read, then update or insert, then record; it replaces `_upsert_grant` and serves `grant_rows` and `set_posture`), `remove_grant` (read, delete, record; it returns whether a row was removed), `add_membership`, `remove_membership`, the row builder `history_row(change, authority, revision, now)`, the `RightsChange` named tuple of decision 5's middle columns, and `first_touch_row(posture, now)`. Each change is recorded by one `insert(tables.rights_history).values(...)`. The module docstring says in words what decisions 2, 5 and 6 decide, and names no spec. Reason for a module of its own: `rights.py` is held at its line count, and the writes of the rights tables and their record are one concern that the gate and the resolver are not.
- **`src/vfs/storage/backends/database/rights.py`.** `grant_rows`, `revoke_rows`, `set_posture`, `add_member_rows` and `remove_member_rows` call the new module where they write today. `_upsert_grant` moves out. `revoke_rows` keeps its authority. The module shrinks, and its entry in `MODULE_LINE_BASELINE` is lowered to its new count.
- **`src/vfs/storage/backends/database/engine.py`.** `_provision` inserts `first_touch_row(self.posture, now)` beside the posture row, with the same `now`.
- **`src/vfs/models/rows.py`.** The table, in the section of the rights tables, with a two-line comment; `SCHEMA_FORMAT_VERSION` rises by one.
- **`src/vfs/storage/protocol.py`.** The docstring of `SupportsGrants` gains the obligation of decision 11.
- **`backend.py` and `base.py`** are not changed.

### 9. No statement grows with a batch, because no rights verb takes a batch; a batch form would record its rows in chunks

Each rights verb names one path and one principal, or one group and one member (`src/vfs/base.py:1835-1940`, `protocol.py:495-546`), so each change writes one row of fifteen bind parameters. When a verb that changes many rights in one call is specified, its rows share the transaction's revision, take ordinals from 0, and go in through `bulk_insert` (`src/vfs/storage/backends/database/bulk.py:87`), which pages them by the dialect's parameter budget. That verb's spec decides it; the key needs no change for it.

### 10. The mount's format rises by one, and an existing mount is provisioned again

`SCHEMA_FORMAT_VERSION` becomes the next number when this lands: 30 if no other format change lands first. A mount provisioned under 29 is refused at first touch with `schema_mismatch` and "re-provision the mount", as at every format change before the first release (`engine.py:865-873`). No migration is written. Reason: the design is not released and there are no mounts to migrate (AGENTS.md, Project stage); a mount gains the table by being provisioned, and its history then begins with its first touch, complete. From the first release, the table's format is promised as decision 12 says, and a change to it is a migration.

### 11. A storage that is not a database storage need keep no history of its own until one exists, and the protocol says what it must keep

Every storage in `src/` that keeps rights is a `DatabaseStorage`, so every one keeps the history by this spec, `InMemoryStorage` included, whose history lives and ends with its database. A storage without `SupportsGrants` has no rights to change. The `SupportsGrants` docstring gains two sentences: a storage that keeps grants keeps a record of each change to them that commits with the change, and the database storage keeps it in `vfs_rights_history`, documented on the reference page. Reason: the obligation is part of what a grant-capable storage promises, and it is written where a third-party author reads the family's contract; no test can hold a storage that is not in the tree to it.

### 12. The table is read with plain SQL; no verb reads it, and its columns are promised

No verb, method, `/.vfs` path, served tool or program reads `vfs_rights_history`. `grants` still reads `vfs_grants` alone. Reasons: the action log's decision 20 for the same question, and the constitution's first article, under which a record that is not addressed by a path has no method of its own; a verb that read the history would also need a rights rule of its own, since a revoked grant names a principal that may no longer see the path, and none is asked for. A verb is additive later.

From the first beta, no column of the table is renamed, removed or changed in meaning, and columns may be added, as the action log promises for `vfs_calls`. Who may read it is whoever may read the mount's database: on Postgres the table lies in the mount's schema and follows that schema's rights, and on SQLite whoever can open the file can read it. Such a reader can already read `vfs_grants`, `vfs_memberships` and every body; the history adds who held what in the past, who changed it, and the names of paths that hold grants. The reference page says this before it lists a column.

### 13. Rows are kept for the life of the mount

No vfs statement removes a history row: not `destroy`, not the trash's retention pass, not a maintenance rebuild, not the kernel store's destroy pass. An operator may `DELETE` rows with SQL, and the reference page says that a replay is then complete only from the first row kept. A mount provisioned again starts a new history. Reasons: at a few rows a day the table never needs a pass (decision 4's figures), and a history that expires is not one an audit can rest on.

### 14. The action log's row and the history row are joined by verb, actor and time, and the history carries no call id

The history row has no column naming the action log's call. A row of `vfs_calls` and a history row are the same call when `verb` and `actor` agree and the history's `changed_at` lies within the call's `started_at` and `started_at` plus `elapsed_ns`. The log's `path` is the kernel's path and the history's is the mount's, so the path is compared through the log's `mount`. The reference page gives the query and marks it as not run, since the log is not built. Reasons: the storage sits below the kernel's call log on the import ladder (`tests/lint/test_code_shape.py:59-87`), so a call id would have to be carried down through a new seam on every storage; the log may lose its row, so the join can only ever be from the history to a log row that may be missing; and the history row already holds who, what and when without it.

## Cost

Every figure marked run is in [probes/output.md](probes/output.md).

- **Per rights change: at most two statements more, inside the transaction it already holds.** Each change sends one `INSERT` of fifteen bind parameters into the history. A revoke, and a grant or a posture change over an existing row, also send one `SELECT` by the grant table's unique key; a grant or a posture change over no row sends that `SELECT` in place of the `UPDATE` that found nothing (decision 7). A member's change sends the `INSERT` alone. First touch sends one more `INSERT`. On SQLite an insert of one row and its commit took 0.5 to 1.0 ms at 10,000 and 1,000,000 rows (run). The reference deployment makes rights changes a few times a day; a deployment that syncs memberships from an identity provider makes one call, one transaction and now one row for each.
- **Per lock: the admin lock is held two statements longer.** Every rights change already holds the `vfs_meta` row's lock from its first statement to its commit (`revision.py:1-21`); the history adds a key lookup and a one-row insert to that hold, under a millisecond on SQLite. What waits behind the admin lock is unchanged: other rights changes, and, during a posture change on an engine whose profile declares the stamps door, calls that create a row (`labels.py:264-270`, read). No read waits on it: reads take no admin lock, and no verb reads the history. The insert takes a lock on its own new row only, on a table no other call writes. On SQLite the change already holds the file's one writer for its transaction, and the history adds the same two statements to it.
- **Per verb call, per file write, per index visit, per batch and per corpus: nothing.** No read, write, edit, delete, index pass or rebuild touches the table.
- **Statements that grow: none.** Each change writes one row (decision 9).
- **Rows standing.** A few a day at the reference deployment: about a thousand a year. On SQLite a row of made-up values took 174 to 183 bytes (run), so a year is under a megabyte, and a million rows, a hundred times that rate for ten years, took 174 MiB (run). Postgres was not measured; its row header adds about 24 bytes.
- **The test suite.** First touch builds one more table and inserts one more row. The SQLite template the conformance suite copies (`tests/storage/test_conformance.py:96-112`) builds it once for each worker.

## Left as it is

- **The relabel.** It writes no history row, and its end advances the revision as before. Which entries a posture change relabelled is not recorded; it is the labels' derived state, and the posture row's history row is the change.
- **`vfs_grants` and `vfs_memberships`.** Their columns are unchanged, and `granted_by` and `granted_at` still say who made the current row and when.
- **The results of the rights verbs.** No result gains a revision or a history row.
- **A mount's permission maps.** `add_mount` and `update_mount` set maps that are the kernel's configuration in memory and are not stored in any mount (`base.py:327-349`, `:460-479`). The action log's row for each of those calls is their record.
- **What a revoke of nothing, a second `add_member` and a second `remove_member` commit.** They still advance the revision. Whether a call that changes nothing should bump at all is not this spec's question.

## Tests

Each is written before the code. None reads a clock: `changed_at` is compared with the rights row's `granted_at`, never with the time of the test. Statements are counted with the engine's `before_cursor_execute` event, as `tests/storage/database/test_atomicity.py` counts transactions.

`tests/storage/database/test_rights_history.py`, new. Each test runs on SQLite and on the Postgres leg, through `@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])` (`tests/support/server_schemas.py:52`), as `tests/storage/database/test_engine.py::test_provisioning_seeds_the_everyone_stamp` does:

- `test_first_touch_records_the_posture_it_plants`: a fresh mount provisioned with `posture="list"` holds one row: revision 0, ordinal 0, `first_touch`, `/`, `*`, level `list`, actor `system`, subjects `[]`; its `changed_at` equals the posture row's `granted_at`.
- `test_a_grant_leaves_one_row_naming_who_gave_whom_what_where`: the row's revision equals the grant row's `revision`, its `changed_at` the row's `granted_at`, and its `actor` the row's `granted_by`.
- `test_a_grant_made_again_records_the_level_and_the_revision_it_replaced`: `read` by the system actor, then `contribute` by another caller; the second row has `previous_level` `read` and `previous_revision` the first row's revision.
- `test_a_grant_made_again_at_the_same_level_leaves_a_row`.
- `test_a_revoke_leaves_a_row_naming_the_level_it_removed`: and the row keyed by its `previous_revision` names the grantor of what was removed.
- `test_a_posture_change_leaves_one_row_with_the_posture_it_replaced`: two posture changes on one path; the second row holds the first's posture as `previous_level`; the relabel adds no row.
- `test_a_posture_change_whose_relabel_fails_keeps_its_row`: with `Relabeller.step` made to raise, as `tests/storage/database/test_rights.py::test_a_failed_relabel_chunk_returns_the_posture_with_its_grant` does, the call fails, and the posture row, its mark and its history row are all present.
- `test_add_member_and_remove_member_each_leave_a_row`: `group_id` and `principal_id` as given, `path_prefix` and `level` null.
- `test_a_call_that_changes_no_row_leaves_no_row`: a revoke of a grant nobody holds, a second `add_member` and a second `remove_member` each advance `grant_revision` and leave the history's count as it was.
- `test_a_refused_change_leaves_no_row`: a grant by a caller without `read_write`, a grant to `*`, a grant to a blank principal, an `add_member` by a named caller, and an `add_member` that would make a cycle each leave the history's count and `grant_revision` as they were.
- `test_a_row_says_who_made_the_change`: a service actor acting for two subjects, an authority from a token with a source identity, the system actor and the anonymous caller under an open posture each give `actor`, `actor_kind`, `provenance`, `source_identity` and `subjects` as decision 3 has them; `subjects` is sorted, and no scope of any principal is in any column.
- `test_the_history_replays_to_the_rights_tables`: a random world from `tests/support/grant_worlds.py` is built through the five verbs, with grants made again, revokes, posture changes and memberships added and removed in a random order and some refused; a replay of the history in key order gives `vfs_grants` exactly, by principal, path, level, `granted_by`, `granted_at` and `revision`, and `vfs_memberships` exactly, by member, group, `granted_by` and `granted_at`.
- `test_each_change_records_its_row_with_one_insert_of_fifteen_binds`: for each of the five verbs, the statements into `vfs_rights_history` are one `INSERT` with fifteen bind parameters; a grant, a revoke and a posture change send one `SELECT` of `vfs_grants` by principal and path before their write.
- `test_a_version_row_joins_to_the_grants_in_force_when_it_was_written`: a file overwritten after a grant and again after its revoke has two version rows whose `grant_revision` each find, by the reference page's query, the grants in force then.
- `test_the_reference_pages_queries_run` (SQLite leg only): each `sql` block of `documentation/reference/rights-history.md` but the join to the action log runs against a known history and returns the rows the page says.

`tests/storage/database/test_commits.py`, beside the commit guard's own tests:

- `test_a_rights_change_whose_connection_ends_before_its_commit_leaves_neither_it_nor_its_row`, parametrized by the five verbs and by `[pytest.param(None, id="sqlite"), *ENGINE_LEGS]`: the connection is ended at `mutate:before-commit` by `end_connection`, as `test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves` does; the call answers `in_doubt`; the rights tables are as they were before the call, the history's count is as it was, and the next call on the mount succeeds.
- `test_a_rights_change_whose_reply_is_lost_after_its_commit_has_both` (SQLite): `lost()` staged at `mutate:after-commit`; the call answers `in_doubt`, and the change and its history row are both present.

Elsewhere:

- `tests/support/grants_contract.py::GrantsContract::test_no_verb_returns_a_rights_history_row`, the leak test, on every leg the contract runs on: the in-memory storage, a SQLite file, and Postgres under asyncpg and under psycopg (`tests/storage/test_conformance.py:76-228`). A marker principal is granted `read` on `/eng` and revoked, and added to `group:eng` and removed. Then, as the system actor, as a caller holding `read_write` at `/`, and as the anonymous caller under an open posture, `grants` at `/eng` and at `/`, `holds`, `ls` of `/` and of `/.vfs`, `tree`, `glob` of `**`, `grep` and `search` for the marker, and `stat` and `read` of every path listed each return a result whose JSON does not contain the marker.
- `tests/storage/test_conformance.py::TestStatisticsStatements` is unchanged; `tests/storage/database/test_atomicity.py::test_a_method_commits_as_its_model_says` and its Postgres twin hold unchanged for the five verbs: one transaction each, and `set_posture` more than one.
- `tests/base/test_grant_routing.py::test_a_grant_through_a_mount_records_its_mount_relative_path`: `fs.grant("/data/eng", …)` on a mount at `/data` leaves a row whose `path_prefix` is `/eng`.
- `tests/models/test_rows.py`: `TABLE_ATTRS` gains `rights_history`; `TestBuildVFSTables::test_the_rights_history_has_its_documented_columns` pins the fifteen names, types, widths and nullability in order, the key `(revision, ordinal)` and no index; `test_the_schema_format_is_29` becomes `test_the_schema_format_is_30`, its comment naming the history.
- `tests/storage/database/test_engine.py::test_a_mount_of_the_format_before_the_history_is_refused`: a mount whose meta row says 29 is refused with `schema_mismatch` naming 29 and 30, and no table is created in it.
- `tests/lint/allowlist.py`: the entry for `rights.py` is lowered to its new count, and no entry is added.

## Scope

In: `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/rights_history.py` (new), `src/vfs/storage/backends/database/rights.py`, `src/vfs/storage/backends/database/engine.py`, `src/vfs/storage/protocol.py` (one docstring), the tests named above, `tests/lint/allowlist.py`, and the pages named below.

Out:

- **The action log's own row for a rights call**, which stays as its spec has it.
- **A verb, view or tool that reads the history.** Decision 12.
- **A history of the entries a posture change relabels.** Left as it is.
- **Who deleted, restored or destroyed an entry.** A delete is not a rights change, it rides the 5,000-a-day multiplier and the 10,000-file batch, and its record must survive a destroy that removes the entry's rows. It is [a spec of its own](../2026-12-05-a-delete-a-restore-and-a-destroy-leave-their-callers-name-in-the-mount/spec.md).
- **A batch form of a rights verb.** Decision 9 says how its rows are written; the verb is its own spec's.
- **A migration of an existing mount.** Decision 10.

## What the docs must say

- **`documentation/reference/rights-history.md`, new, in `documentation/navigation.json` beside `/reference/access-levels`.** First, who can read the table and what it tells them (decision 12). Then that it holds one row for each change since first touch, in the change's transaction, and nothing for a call that changed nothing; the fifteen columns with their types and meanings on each engine; that paths are mount-relative, as in `vfs_grants`; that `changed_at` is stored in UTC and is text on SQLite; that the revisions have gaps and why; that rows are never removed by vfs and what an operator's `DELETE` does to a replay; that a far larger history may want an index on `principal_id` or `changed_at`; and example queries, each run by a test but the last: every change at or beneath a path, newest first; every change to one principal's rights; who was in a group at a given time; the grants in force at a revision, and so under a version row's `grant_revision`; the grantor of what a revoke removed; and the join to `vfs_calls`, marked as not run.
- **`documentation/reference/access-levels.md`** and **`documentation/tutorials/control-who-can-access-files.md`.** One sentence each: every change to who may access what is kept in the mount's rights history, with a link.
- **Docstrings.** `SupportsGrants` (decision 11), the module docstring of `rights_history.py`, and the comment above the table in `rows.py`. The kernel's five rights verbs in `base.py` are unchanged: that module is held at its line count, and the reference page carries the fact. None names this spec.

## Earlier decisions this reverses

- **This draft's own Builds on**, which said the action log's row for a rights change never holds the principal, the level, the posture, the group or the member. The action log's choice 4, ruled the same day, keeps them in `arguments`; the history is still the certain record, and the one a host's `log_text=False` cannot empty.
- **This draft's Cost**, which allowed an index on the time. Decision 4 makes none.

## Not checked

- **Postgres.** No server was reached. That the table builds in a mount's schema, that the select and the insert run inside the rights transaction at the op pin, that the key is unique under rival rights changes at that isolation, the bytes a row, and that a name with a NUL fails the change whole on Postgres as `granted_by` would, are read or inferred, not run.
- **The table as decided.** The scan probe built the fifteen columns by hand in SQLite DDL with `revision` as the only key, before `ordinal` was added to it, and filled them with made-up values. The real table, built by `build_vfs_tables`, was not created.
- **`UPDATE … RETURNING` with old values** on Postgres 18 and 19 was not tried; decision 7 does not use it.
- **The statement counts of decision 7 and of the test named for them** were read from the code, not counted.
- **Whether a test of `tests/storage/database/test_rights.py` or of `tests/support/grants_contract.py` pins the statements a grant sends today**, and must change with decision 7, was searched for by name and not found; a count asserted inside a larger test may still exist.
- **The relabel failure test's world** was read, not run with the history in place.
- **The docs site** was not built; whether the new page needs a glossary term was not checked against `scripts/docs.sh check`.

## Choices to confirm

1. **In 0.1.0, or after. Ruled on 2026-12-05: in 0.1.0.** The table changes the mount's format, so adding it after a release would be a migration.
2. **Who deleted a file: here, or a spec of its own.** Taken: a spec of its own, now written ([its spec](../2026-12-05-a-delete-a-restore-and-a-destroy-leave-their-callers-name-in-the-mount/spec.md)). The facts read confirm it: none of the three trash verbs records its caller (run), a delete rides a multiplier a thousand times this one's, and a destroy removes the entry's own rows, so the record cannot live where this one does.
3. **Kept forever, or for a lifetime the host sets.** Taken: forever (decision 13). A lifetime can be added later as a destroyer; a history once expired cannot be got back.
4. **Read with plain SQL, or through a verb.** Taken: plain SQL (decision 12). A verb is additive later.
5. **The caller's subjects: as sorted JSON in the row, or as rows of a child table as `vfs_version_subjects` keeps them.** Taken: JSON (decision 3), for one insert, one table, and the same bytes as the action log's `subjects`. The other is the mount's own precedent, and makes "every change made for alice" an equality join rather than each engine's JSON function.
6. **One table for the five changes, or one beside each rights table.** Taken: one table, one place to read and to document.
7. **The key `(revision, ordinal)`, or `revision` alone.** Taken: the pair (decision 4). `revision` alone is a column smaller and holds while no verb changes two rights in one transaction; a batch verb would then change the key, which after the first release is a migration.
8. **A row for first touch, or a history that starts at the first verb.** Taken: a row (decision 5), so a replay gives back the rights tables whole and every grant row's `revision` names a history row.
9. **A row for a call that changes nothing, or none.** Taken: none (decision 6). The other: a row with `level` equal to `previous_level`, which would make the history a second log of calls.
10. **`previous_level` and `previous_revision` in the row, or neither.** Taken: both (decision 3), at one key lookup a change. The other: a reader finds them by looking back for the last row of the same principal and path, which every engine can do and few operators will write.
11. **No call id, or one carried to the storage.** Taken: none (decision 14). The other: a context variable on a rung below the storage that the call log sets and the history reads, which joins the two exactly where the log kept its row, and is a column and a seam to add later.
12. **The name `vfs_rights_history`, or `vfs_grant_history`.** Taken: `vfs_rights_history`, since it records memberships as well as grants. The name freezes at the first beta.

## One line

Each grant, revoke, posture change and membership change, and the posture a mount is first given, adds one row to the mount's `vfs_rights_history` in the change's own transaction, so that who changed whose rights, and from what to what, is certain and is still there after the right is gone.
