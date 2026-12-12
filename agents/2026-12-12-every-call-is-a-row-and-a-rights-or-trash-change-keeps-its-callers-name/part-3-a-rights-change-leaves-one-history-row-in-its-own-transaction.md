# A rights change leaves one history row, written in the change's own transaction

A draft, written on 2026-12-12. It holds no open choice: three were asked and ruled that day, and every other is decided below with its reason. It is not reviewed by a second reader, and nothing is built. It was checked against `dev` at `e1a5c77f`. It is part 3 of [the plan for spec 2](plan.md), and it is built after [part 2](part-2-a-principal-name-is-one-every-engine-stores-and-every-listing-prints-on-one-line.md). It is converted from [the rights history](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), whose decisions it keeps where the tree still agrees and restates in fewer words. It serves ruling 16 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md): the history of rights changes is kept by the mount, in the transaction of the change, and is built for 0.1.0. It rests on one probe, run on SQLite with Python 3.13.18: [the probe](probes/part_3_what_a_rights_change_leaves_today.py) and [what it printed](probes/part_3_output.md).

## The outcome wanted

An operator opens the database a mount runs on and reads one table, `vfs_rights_history`. It holds one row for every change ever made to the mount's rights: each grant, each revoke, each posture change, each member added, each member removed, and the posture the mount was given when it was first made.

A row says what was done, to which principal, on which path or in which group, at which level and from which level, who did it and for whom, and when.

Every answer is certain. A rights change and its row are written in one transaction, so both happened or neither did. A grant made on Monday and revoked on Tuesday is still two rows on Wednesday, and the revoke's row says what it took away.

The table is complete from the mount's first moment. Replaying its rows in order gives back the two rights tables exactly as they stand.

## Builds on

- **The rights tables and the grant revision, built on `dev`.** `vfs_grants` holds one row for each principal and path, and `vfs_memberships` one row for each member and group (`src/vfs/models/rows.py:861-887`). Every rights change first advances one counter, the grant revision, on the mount's single meta row, and that statement is also the lock that makes rights changes run one at a time (`src/vfs/storage/backends/database/revision.py:56-60`, `backend.py:1668-1675`).
- **The version rows, built on `dev`.** They are the precedent: a body change writes who made it, in its own transaction (`src/vfs/models/rows.py:559-572`). A version row names the grant revision in force when it was written (`:572`).
- **Part 2, accepted and not built.** Every value an authority holds can be stored on both engines, so this spec writes the actor, its kind, the provenance, the source identity and the subjects as given, with no check of its own (part 2, decisions 3, 5 and 7). Build order: part 2, then this.
- **Part 5, not written.** It gives every call an id and adds a `call_id` column to this table (decision 12).

## Terms

- **A rights change.** A commit that inserts, updates or deletes a row of `vfs_grants` or `vfs_memberships`.
- **The history.** The table `vfs_rights_history` and the code that writes it.
- **First touch.** The first use of a mount, which makes its tables and plants its starting posture.
- **A replay.** Reading the history in key order and applying each row to two empty rights tables.

## What the code does today

Each fact was run by the probe at `e1a5c77f` on SQLite unless marked READ.

- **Six statements write the rights tables, and no other.** First touch inserts the root's posture row (`src/vfs/storage/backends/database/engine.py:699`). A grant and a posture change update or insert one grant row (`rights.py:1532-1534`). A revoke deletes one (`:1108`). A member added inserts one membership and a member removed deletes one (`:1235`, `:1253`). No move, delete or destroy of a file touches either table (READ).
- **A grant made again overwrites who granted before.** `bob` on `/eng` went from `read` by `system` at revision 2 to `contribute` by `alice` at revision 3. Nothing kept the earlier level or grantor.
- **A grant made again at the same level still rewrites its row.** The grantor, the time and the revision are written again: revision 3 became 4.
- **A revoke deletes its row and keeps nothing.** After it, no table says `bob` ever held a grant on `/eng`. The revoke drops its caller unread (READ, `rights.py:1098`).
- **A member removed leaves nothing either.**
- **Three calls advance the revision and change no row.** A revoke of a grant nobody holds, a member added twice, and a member removed twice each succeeded and each moved the revision on by one.
- **A posture change advances the revision twice.** Once for the posture row and once when the labels beneath it have been rewritten.
- **A refused call changes nothing.** A grant by a caller without the right, and a member added by a named caller, each left the revision as it was.
- **A keyed grant sent again changes nothing.** It answered with its first answer and a `vfs.replayed` note, and the revision stayed at 7.
- **Only the system actor may change a membership** (READ, `rights.py:1495-1497`). A membership row's `granted_by` is always `system`.
- **A mount of another format is refused at first touch,** with "re-provision the mount" (READ, `engine.py:653-656`). The format is 36 (`src/vfs/models/rows.py:143`).

## The problem

A governed store is asked "who let them" as soon as it is asked "who did it". Today the mount holds the rights in force and nothing of how they came to be. A grant made again erases who granted first. A revoke erases that the grant existed. So after any dispute about access, the only honest answer is what the rights are now.

The call log of parts 5 to 8 will hold a row for each of these calls, but it is the cheap record: it may lose rows, and it is kept a year. A rights change is the one kind of call where a lost row is not acceptable, and it is rare enough to pay for a certain one. The reference deployment assumes a few rights changes a day, each a person's act.

## Decisions

### 1. The history is a table of the mount, written by the statements that change the rights

Decided 2026-12-05, ruling 16. A record is certain only when it commits with its change, and only the mount holds that transaction. So the table sits beside `vfs_grants`, in the mount's schema on Postgres and in the mount's file on SQLite, and `build_vfs_tables` makes it with the others.

### 2. Each rights change adds exactly one row, and no row is ever updated or deleted by vfs

A row is added when, and only when, a row of the rights tables changes. Nothing in vfs updates or removes a history row.

Reason: a row that is only ever added cannot be made wrong by a later change. The history is a list of facts, never a state that can drift from the tables.

The transaction is the one each change already runs.

| Change | The transaction its row commits in |
|---|---|
| `grant`, `revoke` | The one that advances the revision, judges the caller and writes the grant row (`backend.py:1652-1677`). |
| `set_posture` | The first of its transactions, the one that writes the posture row. The posture is in force for every reader from that commit. The later transactions rewrite labels, which are a derived copy, and write no history row. |
| `add_member`, `remove_member` | The one that advances the revision and writes the membership. |
| First touch | The one that makes the mount, beside the posture row it plants. |

### 3. The table is `vfs_rights_history`, with fifteen columns

| Column | Type | Null | What it holds |
|---|---|---|---|
| `revision` | big integer, key | no | The grant revision the change advanced to. 0 for first touch. |
| `ordinal` | integer, key | no | The row's place among the rows of one revision. Always 0 today. |
| `changed_at` | timestamp with zone | no | The same instant written to the rights row's `granted_at`. |
| `verb` | 16 characters | no | `grant`, `revoke`, `set_posture`, `add_member`, `remove_member` or `first_touch`. |
| `path_prefix` | a path, 1,024 bytes | yes | The path of a grant, a revoke, a posture change or first touch, relative to the mount. Null for a membership change. |
| `principal_id` | 255 characters | no | The grantee; `*` for a posture; the member for a membership change. |
| `group_id` | 255 characters | yes | The group of a membership change. Null otherwise. |
| `level` | 16 characters | yes | The level after the change. Null for a revoke and for a membership change. |
| `previous_level` | 16 characters | yes | The level of the grant row this change replaced or removed. Null where none stood. |
| `previous_revision` | big integer | yes | The revision of that replaced or removed row. |
| `actor` | 255 characters | no | Who made the call. |
| `actor_kind` | 16 characters | no | `user`, `service`, `system` or `anonymous`. |
| `provenance` | 16 characters | no | How the caller was proven: `edge`, `constructed`, `attested` or `system`. |
| `source_identity` | 255 characters | yes | The upstream identity the caller came from, where it has one. |
| `subjects` | text | no | The names the actor acted for, as sorted JSON; `[]` for the system actor. |

The last five columns say who made the change. Part 4 uses the same five, with the same names and types, so an operator reads one shape in both tables.

Reason for `previous_level` and `previous_revision`: a revoke's row then says what it took away with no second query, and `previous_revision` is the key of the row that wrote the grant being replaced.

Reason for `subjects` as JSON and not a child table: ruling 26 chose JSON for the call log's same column. The same authority then writes the same string in both tables, and a change is one insert.

Reason for one table and not one beside each rights table: one place to read, to document and to replay.

### 4. The key is `(revision, ordinal)`, and there is no other index

Rights changes run one at a time behind the revision's lock, so no two commits share a revision and the key is unique with nothing more. `ordinal` exists so that a later verb that changes many rights in one transaction can write one row for each without a change of key.

No second index is made. Reason: the key already orders the table by time, and every join an operator makes arrives by `revision`. Every other question is a scan of a table that gains a few rows a day. The earlier spec measured that scan on SQLite: under a millisecond at 10,000 rows, and 84 to 130 ms at 1,000,000 rows, which is far more than the reference deployment writes in ten years. The reference page says that an operator who keeps a much larger history adds an index on `principal_id`.

### 5. What each change writes

`changed_at` is one reading of the clock, written to the rights row and to the history row alike.

| Change | A row is written when | `verb` | `path_prefix` | `principal_id` | `group_id` | `level` | previous level and revision |
|---|---|---|---|---|---|---|---|
| A grant | it wrote its row | `grant` | the path | the grantee | null | the level granted | the replaced row's, or null |
| A revoke | it deleted a row | `revoke` | the path | the grantee | null | null | the removed row's |
| A posture change | it wrote the `*` row | `set_posture` | the path | `*` | null | the posture | the replaced `*` row's at that path, or null |
| A member added | it inserted the membership | `add_member` | null | the member | the group | null | null |
| A member removed | it deleted the membership | `remove_member` | null | the member | the group | null | null |
| First touch | it planted the root's posture | `first_touch` | `/` | `*` | null | the host's posture | null |

A grant made again at the same level writes a row, with `level` equal to `previous_level`. Reason: it rewrote the grant row's grantor, time and revision, so a replay must see it to give the row back as it stands. A posture set to the posture already in force writes one for the same reason.

First touch's row has revision 0, the actor `system`, the kind `system`, the provenance `system`, no source identity and the subjects `[]`.

### 6. A call that changes no row writes none

A revoke of a grant nobody holds, a member added who is already a member, and a member removed who is not one each write no history row. A refused call writes none: it rolls back, so a certain record of it would need a second transaction. A keyed call sent again writes none, because it changes nothing.

Reason: the history records changes to the rights. The call log records the call, refused or not.

Consequence: the history's revisions have gaps. The reference page says that a gap is a revision that changed no right.

### 7. The row being replaced is read first, by its unique key

A grant, a revoke and a posture change first read the level and the revision of the row for their principal and path, with one `SELECT` by the unique key (`rows.py:871`). They then write as they do today.

Reason: the history needs what is being replaced. The lock taken as the transaction's first statement holds every other rights change off, so the row read is the row written over. The read is the same statement on both engines.

### 8. A membership change names the system actor

Decided 2026-12-12. A membership row in the history says `actor = 'system'`, because only the system actor may change a membership. This spec changes no rule about who may. The reference page says that a membership change is the host's own act, and that a host that wants a person's name beside it keeps that in its own records.

Reason: letting a named caller change memberships is a decision about rights with risks of its own, and it is not needed to record what happens today.

### 9. Rows are kept for the life of the mount

Decided 2026-12-12. No statement of vfs removes a history row: not `destroy`, not the trash's retention pass, not a rebuild. A mount made again starts a new history.

Reason: at a few rows a day the table never needs a pass, and a history that expires is not one an audit can rest on.

Consequence: the history keeps the names of principals, and of paths that have since been destroyed. An operator who must erase a name deletes rows with SQL. The reference page says so, and says that a replay is then complete only from the first row kept.

### 10. The table is read with plain SQL, and its columns are promised

No verb, method, path or served tool reads the history. `grants` still reads `vfs_grants` alone. Reason: ruling 19 decided the same for the call log, and a verb that read the history would need a rights rule of its own, since a revoked grant names a principal who may no longer see the path.

From the first release no column is renamed, removed or changed in meaning. Columns may be added.

Whoever may read the mount's database may read the history. That reader can already read every grant and every body. The history adds who held what in the past, and who changed it.

### 11. The mount's format rises by one

`SCHEMA_FORMAT_VERSION` becomes 37 if no other format change lands first. A mount made under an earlier format is refused at first touch with "re-provision the mount", as at every format change before the first release. No migration is written. A mount gains the table by being made, and its history then begins at its first touch, complete.

### 12. A history row names its call, and part 5 adds the column

Decided 2026-12-12. A history row carries the id of the call that made it, in a `call_id` column, so an operator joins the history to the call log exactly. Part 5 owns the id. Part 5 adds the column to this table and to part 4's, and fills it. This part builds no such column.

Reason: the id does not exist until part 5 makes it. A column added then costs one more rise of the format, which before a release costs nothing.

Until part 5 lands, a history row is tied to its call by `verb`, `actor` and `changed_at`.

### 13. No statement grows with a batch

Each rights verb names one path and one principal, or one group and one member. So each change writes one row of fifteen values. A later verb that changes many rights in one call writes its rows through `bulk_insert`, which pages them by the engine's parameter budget, under one revision with ordinals from 0. That verb's spec decides the rest.

### 14. Every storage that keeps rights keeps the history

Every storage in `src/` that keeps rights is a `DatabaseStorage`, the in-memory one included, whose history lives and ends with its database. The docstring of the `SupportsGrants` protocol gains two sentences: a storage that keeps grants keeps a record of each change, committed with the change; and the database storage keeps it in `vfs_rights_history`.

### 15. Where the code lives

- **`src/vfs/storage/backends/database/rights_history.py`, new.** `history_row(...)`, which builds a row from a change, an authority, a revision and a time; `record(session, tables, row)`, which inserts it; and `first_touch_row(posture, now)`.
- **`src/vfs/storage/backends/database/rights.py`.** The grant write reads the row it replaces and records the change. `revoke_rows` keeps its authority, reads, deletes and records. The two membership writes record when they change a row.
- **`src/vfs/storage/backends/database/engine.py`.** First touch inserts `first_touch_row` beside the posture row, with the same time.
- **`src/vfs/models/rows.py`.** The table, in the section of the rights tables, and the format number.
- **`src/vfs/storage/protocol.py`.** The two sentences of decision 14.

`backend.py` and `base.py` are not changed.

## Cost

Every figure rides the rate of rights changes, which the reference deployment sets at a few a day.

| Change | Statements today | Statements added |
|---|---|---|
| A grant over no row | an update that finds nothing, then an insert | the key read replaces the empty update; one insert of the history row |
| A grant over a row | one update | one key read; one insert |
| A revoke | one delete | one key read; one insert |
| A posture change | as a grant | as a grant |
| A member added or removed | one insert or delete | one insert |
| First touch | the mount's making | one insert |

- **The lock.** The revision's lock is the first statement of a rights change and is held to its commit, as today. This spec adds at most two single-row statements inside it. Only another rights change, or a posture change's label rewrite, waits behind that lock (`rights.py:1214`, `:1248`, `backend.py:1670`, `labels.py:370`, `:388`, `:511`). No read and no file write takes it.
- **Size.** A row is about 183 bytes on SQLite by the earlier spec's measure. A few rows a day is thousands of rows in ten years.
- **Per verb call, per file write, per index visit: nothing.** No read path and no write path of a file touches the table.

## Left as it is

- **Who may change a membership.** Decision 8.
- **`vfs_grants.granted_by` and `granted_at`.** They stay, and the `grants` verb still answers from them.
- **The label rewrite after a posture change.** It changes no right and writes no row.
- **Who deleted a file.** Part 4.
- **A refused attempt.** The call log holds it.

## Tests

Each is written before the code and seen failing. Each test of `tests/support/grants_contract.py` runs on SQLite and on the Postgres leg.

- `tests/support/grants_contract.py::test_each_rights_change_writes_one_history_row`: for each row of decision 5's table, the change adds exactly one history row, and every one of its fifteen columns holds the value the table names.
- `::test_a_change_that_changes_no_row_writes_no_history_row`: a revoke of nothing, a member added twice, a member removed twice, a refused grant and a keyed grant sent again each leave the row count as it was.
- `::test_a_grant_made_again_records_what_it_replaced`: the second row's `previous_level` and `previous_revision` are the first row's `level` and `revision`, and a revoke's row names the level it removed.
- `::test_a_replay_of_the_history_gives_back_the_rights_tables`: after a scripted run of every kind of change, applying the history's rows in key order to two empty tables gives `vfs_grants` and `vfs_memberships` equal to the mount's, column for column.
- `::test_the_history_names_who_made_the_change`: a service actor acting for two subjects through a token writes its actor, kind, provenance, source identity and sorted subjects.
- `tests/storage/database/test_commits.py::test_a_rights_change_and_its_history_row_commit_together`: a failure injected after the rights row's write and before the commit leaves neither the rights row nor the history row, for each of the five verbs and for first touch.
- `tests/storage/database/test_rights.py::test_a_rights_change_adds_a_counted_number_of_statements`: the statements issued by each change are counted and equal the Cost table.
- `tests/storage/database/test_engine.py::test_first_touch_writes_the_history_s_first_row`, and `::test_a_mount_of_the_earlier_format_is_refused`.
- `tests/storage/database/test_rights.py::test_no_statement_of_vfs_removes_a_history_row`: after a destroy of the path, a retention pass and a rebuild, the row count is unchanged.

No leak test is named: no verb reads the table, so no caller can reach a row through vfs.

## Scope

In: the five source files of decision 15, the tests above, and a section of the reference page for the tables an operator reads, which part 9 completes.

Out:

- **`call_id`.** Part 5.
- **The trash history.** Part 4.
- **A verb that reads the history.** No spec; it is additive later.
- **A named caller changing memberships.** No spec.
- **An index on `principal_id`.** An operator's choice, said on the reference page.

## What the docs must say

The reference page lists the fifteen columns and what each holds. Before the list it says who can read the table and what it keeps: past rights, who changed them, and the names of paths since destroyed. It gives four queries: every change to one principal, the rights in force at a past revision by replay, who granted a grant that stands today, and the grants in force when a given file version was written. It says that a gap in the revisions is a revision that changed no right, that a membership change names the system actor, and that rows are never removed by vfs.

## Earlier decisions this reverses

- **The rights history spec, decision 14.** It carried no call id and joined by verb, actor and time. Decision 12 here gives the row a call id, through part 5.
- **The rights history spec, decision 15.** It left unstorable names undecided. Part 2 decides it.
- **The rights history spec, decision 8,** in part. It moved the grant write into the new module because `rights.py` was held to a line count. No lint holds it now, so the write sites stay where they are.

## Not checked

- Postgres was not run. Every Postgres claim is read from the code or inferred, and the contract tests name the Postgres leg.
- The 183 bytes a row and the scan times are the earlier spec's measurements, made on SQLite on 2026-12-05, and were not run again.
- The statement counts in the Cost table were read from the code and not counted by a run. A test pins them.
- The two reviews of the earlier spec were not read.
- What waits behind the revision's lock on Postgres was read from the call sites, not measured.

## One line

Every grant, revoke, posture change and membership change adds one row to `vfs_rights_history` in its own transaction, kept for the life of the mount, so the rights at any past moment can be replayed and every change names who made it.
