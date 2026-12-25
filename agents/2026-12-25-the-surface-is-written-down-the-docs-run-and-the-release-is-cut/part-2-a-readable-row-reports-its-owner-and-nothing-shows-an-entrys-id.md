# A readable row reports its owner and nothing shows an entry's id

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-2-spec-review.md) is answered in the text. Nothing is built. It is part 2 of [the plan for the surface, the docs and the release](plan.md), which is the tenth of the ten specs that 0.1.0 waited for. It serves roadmap story K9 at gate b, criterion 3 ([the roadmap](../../context/standards/roadmap.md)). Its other source is [the draft of 2026-11-25 on the row's owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md), called "the source" below; every fact it states was checked again and each decision is restated or replaced here. It rests on part 4 and part 5 of the plan, which land before it. EXECUTED means a probe printed it, and the probe is named; READ cites `path:line` at `0b0dbfda`; INFERRED is reasoning and says so.

## The outcome wanted

A caller who may read a file is told who owns it, by every verb that reads:

```pycon
>>> fs.stat("/plan.md", authority=Authority.of(ada)).rows[0].owner_id
'ada'
>>> print(fs.cli("ls -l /", authority=Authority.of(ada)).stdout)
-rw-rw-rw- file      ada plan.md
-r--r--r-- file      - readme.md
>>> print(fs.cli("stat -c %U /plan.md", authority=Authority.of(ada)).stdout)
ada
```

- A program that has a row knows three cases apart. The row names an owner, the row says no one owns the file, or the row says the owner was not shown.
- An agent over MCP that lists a directory finds the owner of each file in the structured reply, with no argument added.
- A caller who may only list a file, or sees a directory only because something beneath it is visible, learns no owner.
- No row, no entry and no refusal shows an entry's internal id. The identity a caller holds is the `vid`.

It is seen by the tests below: one matrix over the read verbs on both engines, a leak test, a search for stored ids in every answer, and the printed lines of `ls -l` and `stat -c %U`.

## Builds on

- [Part 4](part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md), specified and not built: a storage's verb families. The shape relied on is that the read family keeps `read`, `stat`, `ls` and `tree` with their `columns=`. This part adds no method and no member to a protocol.
- [Part 5](part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md), specified and not built. Two shapes are relied on, both from the plan's section "Seams between the parts" and from part 5's decisions 8 and 11. `Entry` and `Edge` refuse a keyword they do not have with a `pydantic.ValidationError` that names the key, `entry_id` among them, while `parent_dir` is still taken and dropped. And part 5 decides the printed forms of `src/vfs/results/render.py` and the messages of the gates. This part changes neither.
- The model's owner, landed. `Entry.owner_id` is a field (READ `src/vfs/models/entry.py:174`) and `vfs_entries.owner_id` is a column. `owner_for` decides what a create stores (READ `src/vfs/authority.py:638`).
- The rights columns, landed. Every read judged for a named caller already selects `owner_id` and `everyone_level`, which are `RIGHTS_FIELDS` (READ `src/vfs/storage/backends/database/rights.py:228`).
- The `vid`, landed. It sits beside `version` on every row an entry backs, and is a keyed digest that does not give back the entry it was made from (READ `src/vfs/vid.py:7`).
- `can_read`, `can_write` and the mode column of `ls -l`, landed ([the spec](../2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/spec.md)).
- The build order is the plan's: 4, 5, then this part, then 3. Part 3 gives a principal a display name and changes sentences only, so nothing here waits for it.

## Terms

- **The mask** is a row's `populated` set: the names of the fields the call fetched. A field in the mask that is `None` is a fact. A field outside it says nothing.
- **A bare row** is a row with `path` and `kind` in its mask and nothing else. A caller who holds only `list` on a file gets one, and so does a caller for **a road directory**, which is a directory shown only because something beneath it is visible.
- **The internal id** is `entry_id`, the 26-character key the tables use for one entry.
- **The owner's id** is the principal id stored on the entry when a named caller created it, such as `ada`. It is never a display name.

## What the code does today

- No read verb reports an owner. `EntryRow` has no such field, and `columns={"owner_id"}` against a storage answers the always-present fields alone (EXECUTED, [`owner_questions.py`](probes/part-2/owner_questions.py), [output](probes/part-2/owner_questions_output.md)).
- The servable set is `ENTRY_OBSERVATION_FIELDS`, twelve names without the owner (READ `src/vfs/storage/backends/database/reads.py:116`). A test holds it equal to the fields that `EntryRow` and the entries table share, so a new field on the row turns that test red until the set takes it (READ `tests/storage/database/test_reads.py:297`).
- Three refusals of `copy` show an internal id, and all are `vfs.conflict`, retryable, after four attempts. A copy to a new path ends "a rival write changed <26 characters> under the copy" (READ `src/vfs/storage/backends/database/topology.py:1072`, `core.py:261`). A copy with `replace=True` ends "a rival write changed <26 characters> under the replacing copy", with the source's id (READ `topology.py:1142`) or the id of the file it replaces (READ `topology.py:1159`). EXECUTED for all three, on SQLite and on Postgres 16.16 ([`what_a_replacing_copy_and_the_other_verbs_show.py`](probes/part-2/what_a_replacing_copy_and_the_other_verbs_show.py), [output](probes/part-2/what_a_replacing_copy_and_the_other_verbs_show_output.md)).
- No other answer showed one. Each of the 23 verbs of `AGENT_OPS` was asked for one success and one refusal, and no stored id was found in the 46 payloads, in its 26 characters or as a uuid, on either engine (EXECUTED, the same probe, its second table). Every other reason given for a lost attempt in `src/vfs/storage` holds a path, a number, a table's name or fixed words (READ, each `raise StaleSnapshot` and each `miss=`).
- `ls -l` prints the mode, the kind and the name. `stat -c %U` is refused with status 1 and "the host's stat carries no times or owners", although `%y` has served a time since (EXECUTED, `owner_questions.py`; READ `crates/vfs-shell/src/programs/inspect.rs:61`).
- [The how-to on bulk loads](../../docs/how-to/bulk-load-as-the-system-actor.md) tells a reader to query the entry table with SQLAlchemy to see who owns a file.

## The problem

Ownership decides access. An owner may always read, overwrite, edit and delete a file, whatever level is held at its path. vfs stores the owner, judges by it on every call, and never says who it is. A person who loads a million files on behalf of others, the nightly batch of the reference deployment, can check the result only with SQL on a private table. An agent that is refused a write cannot tell whose file it is.

The three messages that show an internal id are a leak of the opposite kind. Each hands a caller a key that no verb takes, that changes when the file is deleted and made again, and that a caller would learn to rely on.

## Decisions

### 1. No row carries `entry_id`; the identity a caller holds is the `vid`

K9 criterion 3 asks for `entry_id` on the rows of `stat` and `ls`, and the plan reverses it. Reason: no verb takes an `entry_id`, so a caller could do nothing with one, while `if_vids=` and `restore` take a `vid`. The constitution's Article 3 rejects "raw inode exposure", and the internal id is exactly that. The `vid` names one entry at one version and is compared, never taken apart, which leaves the tables free to change their key.

### 2. `EntryRow` gains `owner_id: str | None = None`, placed directly before `created_at`

- The place in the class is after `vid` and before `created_at` (`src/vfs/models/entry.py:602-603`). The order of the fields is the order of the keys in a payload. The three times stay together.
- `Entry.to_row` passes `owner_id=self.owner_id`. The sets the module derives, `ENTRY_ROW_MIRROR_FIELDS`, `ENTRY_ROW_MIRROR_OWNERS` and `ENTRY_OWNED_MIRRORS`, take the name with no edit (READ `src/vfs/models/entry.py:904-915`; EXECUTED over the scratch copy, where the drift tests of `TestRowMirrors` pass).
- `Node`, `GrepHit`, `SearchHit`, `Change` and `VersionRow` inherit the field. `EdgeRow` is another class and has no such field at all, so an edge row holds no owner in any form.
- The field is typed as the model's is, `str | None`. No new type is made: a principal id is a plain string everywhere else.

Reason: every other stored fact of an entry is a mirror on this row, and a mirror is held to its owner by tests that exist.

### 3. `owner_id` joins `ENTRY_OBSERVATION_FIELDS`, so every read verb serves it by default and a narrower `columns` drops it

- `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search` and `traverse` all resolve `columns` through `effective_columns` over that set, so one name in one set reaches the eight of them. EXECUTED over a scratch copy of the package with this one change: all eight report `carol` with no `columns`, report `carol` with `columns={"owner_id"}`, and leave the field out of the mask with `columns={"kind"}`, for the system actor and for a named caller, on SQLite and on Postgres 16.16 ([`with_the_owner_served.py`](probes/part-2/with_the_owner_served.py), [SQLite output](probes/part-2/with_the_owner_served_output.md), [Postgres output](probes/part-2/with_the_owner_served_postgres_output.md)).
- It is not one of `ALWAYS_ON_FIELDS`. Those are what a caller needs to name a row and guard a change, and the owner is neither.
- The router's vocabulary, `ROW_FIELDS`, and the list of names a served tool offers for `columns` are derived from the row, so both gain `owner_id` with no edit (READ `src/vfs/mcp/schemas.py:393`).

Reason: the outcome is that an agent sees the owner without knowing to ask. A default that left it out would be a fact nobody finds.

### 4. The owner is served to a caller who holds `read` on the row, and to no one below it

- A row judged at `read` carries it, as it carries `content_hash` and `created_at`. A bare row does not, whatever `columns` names.
- No check is added. The functions that shape a row below `read` build it from `LIST_FIELDS`, which holds `path` and `kind` (READ `reads.py:139`, `reads.py:352`). EXECUTED: `stat` with `columns={"owner_id"}` by a caller who holds only `list`, and of a road directory, answers two fields and no owner, on both engines.
- The anonymous caller is served the owner where everyone holds `read`. A principal id is what the host chose to call a person, so a host that uses e-mail addresses as ids shows them there. The page on access levels says so.

Reason: the plan decides the rung. The owner explains why the caller may or may not change a file it can already read whole.

### 5. A file no one owns answers `None` with `owner_id` in the mask

The system actor's writes with no declared owner, an anonymous caller's writes and a write by several people at once store no owner. The row then says `None`, and the mask holds `owner_id`. A row that was not shown the owner leaves the name out of the mask. So a program reads the mask to tell the two apart, which is the rule every field of a row already follows (EXECUTED: a file no one owns answers `None` with 14 fields in the mask, where `dev` has 13).

### 6. A mutation's row carries no owner, and no statement of a write changes

`Change` inherits the field, and the ten verbs that answer with one, `accept_body` among them, leave it `None` and out of the mask. EXECUTED: the rows of `write` and `delete` over the scratch copy. Reason: a change reports what it did, from facts the write has in hand. Filling the owner on an overwrite would add a column to the write path's fetch for 1,100,000 file writes a day, to say what one `stat` says. A create's owner is the caller's own id, which the caller knows.

### 7. A row that no stored entry backs leaves the owner out of its mask

The trash view's head, a row of `versions`, `/dev/null`, `/home` before anything is in it, `/mcp`, and the rows a server's tools and resources are shown by are built by the program and not read from `vfs_entries`. Each leaves the name out (EXECUTED for `/.vfs/trash`, `/trash`, `versions`, `/dev/null`, `/home` and `/mcp`; READ `src/vfs/mcp_servers/directory.py:401-455` for a tool's row). Nothing invents an owner for them.

- A program under `/bin` is a stored row that vfs wrote itself, so it answers `None` in the mask: no one owns it (EXECUTED).
- A deleted file in the trash keeps its owner, and the row of the trash view reports it (EXECUTED).
- A row of `versions` leaves it out because a version stores its author, `authored_by`, and not the file's owner. A caller that wants the owner asks `stat`.

### 8. The point fetch selects each column once

`mappings_by_path` builds its column list from what was asked and then appends the two rights columns when the call is judged (READ `reads.py:231-232`). Once the owner is servable, a judged point read selects it twice, and SQLAlchemy labels the second `owner_id__1`. EXECUTED: with decision 3 and without this one, `read`, `stat`, `ls` and `tree` by a named caller each send such a statement for two of the three `columns` asked, and the system actor sends none ([output, last table](probes/part-2/with_the_owner_served_output.md)). The answer is right either way, so no existing test notices.

- The function makes one set: `wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if judged else frozenset())`, and the append is removed.
- The guard on bodies and the cut of a ranged read take `fetched`, not `wanted`, so neither changes.
- EXECUTED: with it, no statement of the eight verbs selects a column twice.
- The other builders already make one set: `listings.py`, `traverse.py`, `grep.py` and `search.py` (EXECUTED for all four, no doubled label; READ `listings.py:239`, `traverse.py:249`, `grep.py:724`, `search.py:656`).

Reason: a doubled column is a byte cost on every judged read, and a trap for a reader of the mapping, who would find two keys for one fact.

### 9. The merge of two rows, and the row at a mount point, need no change

- `fused_with` takes each field from the row whose mask names it, so an owner that one row fetched survives a merge with a row that did not.
- The row at a mount point is the row `stat` answers for the mounted storage's root, so it reports that root's owner and never the owner of the directory beneath the mount. EXECUTED: `stat`, `ls`, `tree` and `glob` agree on a mount point.
- A chained `glob` or `grep` answers a row it was handed as it came, the owner with it, and reads nothing. No code judges a call by a row's `owner_id`; every judgement reads the stored column.

### 10. The wire carries the owner where there is one, and no default text changes

- A payload is written without its nulls, so a row with an owner has `"owner_id": "ada"` and the name in `populated`, and a file no one owns has only the name in `populated` (READ `src/vfs/mcp/budgets.py:147`; EXECUTED for `ls`).
- `to_str`, `to_table`, `to_json` and `to_columns` accept `owner_id` as a column name, because it is a field of the row. The columns each verb prints when none is named stay as they are. The words of a printed cell are part 5's.
- A reply over MCP that is cut by its byte budget is cut as today. The added bytes are counted, because the budget measures the written payload.

### 11. The refusal of `entry_id` is part 5's, and this part holds it with a test

`Entry(entry_id="x")` is refused by the one rule part 5 writes for every keyword a model does not have. This part adds no check. It adds the test that names `entry_id`, for a plain construction, for `model_validate`, for `model_validate_json`, and for a generator given to `write(entries=)` that raises before anything is stored. The source's own check, and its test that every other unknown key is ignored, are not carried over.

### 12. The conflict of a copy names no id and no path

- The message of the signal at `topology.py:1072` becomes `a rival write changed a file under the copy`. A caller reads "Conflict: copy kept losing to concurrent changes: a rival write changed a file under the copy".
- The two messages of a replacing copy, at `topology.py:1142` and `topology.py:1159`, become `a rival write changed the source under the replacing copy` and `a rival write changed the destination under the replacing copy`. The caller named both files, so neither word tells it anything new. "The destination" is the word the same function already uses when its guarded update misses (READ `topology.py:1200`).
- EXECUTED over a scratch copy that holds the three new messages: each is read word for word after four attempts, with no id and no path in the payload ([output, second run](probes/part-2/what_a_replacing_copy_and_the_other_verbs_show_output.md)).
- The kind, `retryable=True` and the four attempts stay.
- This departs from the source, whose decision 15 put the path there. The contract of a `vfs.*` error is that a message may never carry a path, because a mount changes the paths of an answer and never its messages (READ `src/vfs/result_errors.py:475-480`). A path in it would be the mounted storage's own, and wrong for the caller.
- Other messages of the same signal do carry a path (READ `writes.py:410`, `writes.py:787`, `authorized.py:385`). They are not this part's: none shows an id.

### 13. Four places keep the internal id, and none of them is a verb's row or refusal

1. The documented table `vfs_trash_history_entries` has an `entry_id` column ([its page](../../documentation/reference/trash-history.md)). It is SQL that an operator joins to the entries table, and a join needs the key.
2. The warnings of maintenance keep it: a path segment rebuilt, an edge judged broken, and an orphan reclaimed by `rebuild` or by `destroy` (READ `edges.py:654-661`, `segments.py:269-287`, `retention.py:212-214`). An orphan has no path, so the id is the only name it has. `destroy` is registered on no surface an agent is served (READ `src/vfs/ops.py:286`).
3. The record a session keeps for its rewind names entries by id, in types that only the file system and a storage pass to each other (READ `src/vfs/storage/session_changes.py:140`). No verb answers with one.
4. Logs at `DEBUG` and the tables themselves.

Reason: each is read by an operator or a program that already has the database. Taking the id out would leave the first two unusable.

A failure vfs did not foresee answers with the engine's own words (READ `core.py:263-275`). On Postgres those may name the key of a broken constraint, an entry's id among them, written as a uuid, because asyncpg puts the server's `DETAIL` line in its message (READ `asyncpg/exceptions/_base.py`, `PostgresError.__str__`). No verb is known to reach one (INFERRED), and this part does not change it. Test 13 looks for the uuid form too.

### 14. The shell's two replies carry the owner as one new value with three cases

- The Rust machine gains a type beside `EntryKind` in `crates/vfs-shell/src/machine/mod.rs`:

```rust
/// Who owns an entry, as far as the caller was shown.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub enum Owner {
    /// The caller may not see it, or no stored entry stands behind the name.
    #[default]
    Unshown,
    /// No one owns it.
    Nobody,
    /// The principal id of its owner.
    Named(String),
}
```

- `machine::Entry` and `Reply::Stat` each gain `owner: Owner` as their last field. `programs::Stat` gains the same, filled by `stat_entry`. One match outside `programs/` names every field of `Reply::Stat` and has no `..`: the one that builds `FileFacts` for `test`, at `machine/test.rs:63`. It takes `owner: _`. `Mode` stays as it is, and stays `Copy`.
- On the wire the value is an optional text: absent or null is `Unshown`, the empty text is `Nobody`, and any other text is `Named`. A principal id is never empty (READ `src/vfs/authority.py:151`), so the empty text is free. `Owner::from_wire(Option<&str>) -> Owner` and `Owner::as_wire(&self) -> Option<&str>` hold the rule once, beside the same pair on `EntryKind`.
- The WebAssembly module's messages carry it under the key `owner` in both replies (`crates/vfs-shell-wasm/src/wire.rs`).
- The Python tuples gain a last element: `(kind, size, executable, modified, can_read, can_write, owner)` for a stat, and `(name, kind, executable, can_read, can_write, owner)` for each child. A tuple of the old length is refused by the binding as any wrong shape is.
- `src/vfs/shell/host.py` adds `owner_id` to `STAT_COLUMNS` and `LIST_COLUMNS`, and one helper, `_owner_of(row) -> str | None`, answers `row.owner_id or ""` when `"owner_id" in row.populated` and `None` otherwise. `src/vfs/programs/caller_files.py` has column sets of its own and is not touched.
- A listing asks for the owner whether or not `-l` was typed, because a `List` request does not say what the line will print. No request and no statement is added.

Reason: a plain optional string would fold "no one" into "not shown", which is the difference the mask exists to keep.

### 15. The word printed for an owner is the id, `-` for no one, and `?` for not shown

- One function, `owner_word(&Owner) -> String` in `crates/vfs-shell/src/programs/modes.rs`, serves both `ls -l` and `stat -c %U`, so the two never differ.
- An id prints as `shell_escaped` prints a name for `%N`: as it stands when no shell would read it otherwise, else quoted. `Ada Lovelace` prints `'Ada Lovelace'`. `shell_escaped` becomes `pub(super)`.
- `-` is what `stat` already prints for a time vfs does not keep (READ `inspect.rs`, the `%y` arm). `?` is what GNU's `ls -l` prints for a field it could not read.
- An owner whose id is the text `-` prints `'-'`, by one line in `owner_word`, since `shell_escaped` leaves a lone `-` as it is. An id of `?` is quoted already. So neither word can be forged by naming a principal.
- The source notes an earlier wish to print `root` where no one owns a file. It is not taken. `root` is a lawful principal id (EXECUTED: a file was written with the owner `root` and listed), so the word would name a person who has nothing to do with the file.

### 16. `ls -l` prints the owner between the kind and the name, with one space on each side and no padding

- The line is `{mode} {kind, nine wide} {owner} {name}`: `-rw-rw-rw- file      ada notes.md`.
- The owner column is not padded. A listing is printed a page at a time, each page before the next is asked for, so the widest owner is not known when the first line is printed. Holding a directory of 10,000 children to line up a column would undo that.
- `.` prints the owner of the listed directory and `..` that of its parent, from the one `stat` that `-a` with `-l` already asks. A refused parent prints `?` beside the mode `d--x--x--x`, as today.
- Inside `ls`, the pair of a name and a mode becomes a name and `Shown { mode: Mode, owner: Owner }`. Without `-l` the owner is dropped as each entry is read. `parent_mode` becomes `parent_shown`, and `ls` reads its operands with `stat_entry`.
- A reversed listing holds the directory before it prints. Its count of held bytes adds the owner's length and takes the size of the new pair, so the memory budget still sees what is held.
- `ls -n`, `-o`, `-g` and `-G` stay refused as unknown options.

### 17. `stat -c` serves `%U`, and the refusal of the others stops saying there is no owner

- `%U` prints `owner_word`. It joins the served sequences in `unserved_sequence` and in `render_stat`, for `-c` and for `--printf`.
- `%u`, `%G` and `%g` stay refused: vfs has no numeric id and no group of a file. `%x`, `%w` and `%z` stay refused.
- The refusal reads: `the format sequence %u is not supported: the host's stat carries no numeric id, no group and no other time`. Exit status 1 stays.
- `stat` with no format prints what it prints today, two lines and no owner.

### 18. An answer kept for a `request_key` carries the field, and its format number stays 4

- The answer of a write sent with a `request_key` is kept as JSON and given back when the call is sent again. Its layout has a number, `_FORMAT`, which is 4, and a reader refuses any other (READ `src/vfs/storage/backends/database/replays.py:92-93`). The codec reads its fields off the models, so it takes `owner_id` with no edit, and `replays.py` does not change.
- An answer kept before this part reads back after it, with no owner and the name out of its mask. That is what decision 6 says of a change's row (EXECUTED over the scratch copy, [`what_a_kept_answer_does_with_the_owner.py`](probes/part-2/what_a_kept_answer_does_with_the_owner.py), [output](probes/part-2/what_a_kept_answer_does_with_the_owner_output.md)).
- Under a moved number the same answer reads as damaged (EXECUTED, the same probe). Its caller would be told that the kept answer is damaged and that the call must not be sent again under a new key.

Reason: a number moves when an old record can no longer be read rightly, and here it can.

## Cost

| Thing added | Rides on | Arithmetic | Bound |
|---|---|---|---|
| One column in the select list of a read | per verb call, 150,000 a day | No statement is added. EXECUTED: for each of the eight verbs the count is the same with the owner, with it alone and without it, and equal to the count on `dev`, on SQLite. A judged read already selected the column | The page or the batch the read already has |
| Bytes in a served row | per verb call | 25 bytes and the id itself (EXECUTED), so about 35 for a ten-letter id. At 100 rows a call, INFERRED, about 0.5 GB a day over all callers | The reply budgets that exist; a narrower `columns` drops it |
| A 10,000-path `stat` by a named caller | per batch | 3 statements with the owner and 3 without, 10,000 rows, on SQLite and on Postgres (EXECUTED) | The membership budget, unchanged |
| The owner in a listing the shell asks for | per `ls` line | At most 1,000 owners a page of at most 255 characters each | `LISTING_PAGE`, and `held_bytes` for a reversed listing |

- Per file write: no statement changes. The answer kept for a call sent with a `request_key` holds its nulls, so each row of it grows by 16 bytes before compression (EXECUTED, the probe of decision 18). That is 160 KB for a batch of 10,000 files, and about 18 MB a day if each of the 1,100,000 file writes carried a key. The pages that hold a kept answer are bounded as today, by `ANSWER_PAGE_BYTES`.
- Per index visit and per corpus: nothing. No index, no table and no stored column is added, and `SCHEMA_FORMAT_VERSION` stays 45. No statement filters or sorts by the owner in a new way, so no plan changes shape (INFERRED).
- Per lock: none is taken. A read waits on nothing it does not wait on today.

## Left as it is

- The rights ladder, the owner floor, and what each create stores as the owner.
- `test -O` and `test -G`, which are true for anything that exists. Making `-O` true only for the caller's own files is a change of a test's answer, not of a printed row.
- The default columns of every printed answer, and the default output of `stat`.
- The maintenance warnings, the trash history table and the session record (decision 13).
- The path in other conflict messages (decision 12).

## Tests

Each is written first. Tests 4, 7, 11, 13, 14 and 15 hold what is already so once part 5 has landed, and pass before this part's code. Tests 5 and 10 pass at the start too: 5 is red after decision 2 and green after decision 3, and 10 is red after decision 3 and green after decision 8. Every other fails before the code. Where a class is named for SQLite, the same test runs for `TestPostgresConformance`, the Postgres leg, which needs `VFS_TEST_POSTGRES_URL`.

**The row and its models**

1. `tests/models/test_models.py::TestEntryToRow::test_projection_covers_every_entry_owned_mirror`, amended: the text entry of the test is given `owner_id="ada"`. EXECUTED: unamended, it goes red over the scratch copy.
2. `tests/models/test_models.py::TestEntryRowPopulatedMask::test_an_owner_of_none_is_in_the_mask_only_when_fetched`, new: a row built with `populated` naming `owner_id` keeps it through a dump and back, and a row built without it does not gain it. The payload's keys put `owner_id` directly before `created_at`.
3. `tests/results/test_rows.py::test_each_row_holds_its_own_facts_and_no_other`, amended: `_ENTRY_FACTS` gains `owner_id`. EXECUTED: unamended, it goes red over the scratch copy.
4. `tests/results/test_rows.py::test_no_model_a_verb_answers_with_has_an_entry_id_field`, new: walks every row type and answer type of `ANSWERS` and finds no field named `entry_id` or `parent_id`. It passes on `dev` and holds decision 1.
5. `tests/storage/database/test_reads.py::TestReadFamily::test_entry_observation_fields_track_the_column_vocabulary`, unchanged: red between decisions 2 and 3, green after both.

**The verbs, on both engines**

6. `tests/storage/test_conformance.py::TestSqliteConformance::test_every_read_verb_reports_the_owner_and_a_narrower_projection_drops_it`, new, in `tests/support/grants_contract.py`: the eight verbs, each with no `columns`, with `{"owner_id"}` and with `{"kind"}`, for the system actor and a named reader, for an owned file and one no one owns.
7. `...::test_no_verb_shows_the_owner_of_a_row_below_read`, new, same file: **the leak test.** A caller who holds `list`, a caller who sees a road directory and a caller who sees nothing ask the eight verbs with no `columns` and with `{"owner_id"}`. The mask never holds `owner_id`, and the payload never holds the owner's name, which is a word used nowhere else in the test's world.
8. `...::test_a_change_and_a_version_row_leave_the_owner_out_of_the_mask`, new, in `tests/support/storage_contract.py`: `write`, `edit`, `chmod`, `mkdir`, `move`, `copy`, `delete`, `restore`, `destroy`, `accept_body`, and `versions`. Each row's `owner_id` is read as `None` and its mask lacks the name.
9. `...::test_a_deleted_file_reports_its_owner_in_the_trash_and_the_head_reports_none`, new, in `tests/support/grants_contract.py`.
10. `tests/storage/database/test_reads.py::TestReadFamily::test_a_judged_point_fetch_selects_each_column_once`, new: compiles the statements that `read`, `stat`, `ls` and `tree` send for a named caller and asserts no output name occurs twice and none ends in `__1`. It is red with decision 3 alone.
11. `tests/storage/database/test_reads.py::TestReadFamily::test_the_owner_adds_no_statement`, new: the count of statements of a `stat` of 10,000 paths is equal with `{"owner_id"}` and with `{"kind"}`. Marked `slow`.

**No internal id**

12. `tests/storage/database/test_coherence.py`, beside the test at line 255: `test_a_copy_that_loses_every_attempt_names_no_id_and_no_path`, new, one test of three cases, each red on `dev`. A wrapper set with `monkeypatch` bumps a row's version in the copy's own session before each guarded read of that row, as the probe does, because SQLite admits no second writer.
    - A copy to a new path: the wrapper is over `topology._copy_bodies` and bumps the source.
    - A `copy(replace=True)`: the wrapper is over `topology._read_guarded_body` and bumps the source before each call that reads the source.
    - A `copy(replace=True)` between two files of one body, since only then is the replaced file's body read under a guard: the same wrapper bumps the replaced file before each call that reads that file.
    - Each case asserts four attempts, `vfs.conflict`, retryable, the case's own sentence of decision 12, no stored id in the payload, and neither path in the message. The existing `test_copy_refuses_a_torn_pair_when_a_rival_lands_between_its_reads` matches the whole new sentence instead of its last three words.
13. `tests/storage/database/test_coherence.py`, same class: `test_no_answer_of_an_agents_verb_holds_a_stored_entry_id`, new. Through a file system it makes one success and one refusal of each of the 23 verbs of `AGENT_OPS`, `exec` included, and asserts that the one succeeded and the other was refused. It reads every `entry_id` from the tables before and after each pair, and searches both payloads for the 26 characters and for the same id written as a uuid. Where a missing path is no refusal, as for `traverse`, `grant`, `grants` and `revoke`, the refused call passes a path of the wrong type. The calls are a mapping by verb whose keys are asserted equal to `AGENT_OPS`, so a verb added later must be given its two calls or the test fails. The calls the probe makes serve as they stand.
14. `tests/models/test_models.py::TestConstructionValidation::test_an_entry_that_names_an_entry_id_is_refused`, new: the constructor, `model_validate` and `model_validate_json`, each a `ValidationError` that names `entry_id`. It needs part 5.
15. `tests/storage/test_conformance.py::TestSqliteConformance::test_a_batch_that_builds_an_entry_with_an_entry_id_stores_nothing`, new, in `tests/support/storage_contract.py`: a generator yields one good entry and then builds the refused one. Neither path exists afterwards. The `pydantic.ValidationError` that the generator raises comes out of `write`, as part 5's decision 11 states; the test asserts that it names `entry_id`.

**Mounts, MCP and the shell**

16. `tests/base/test_mount_listing.py::test_the_row_at_a_mount_point_reports_the_owner_of_the_mounted_root`, new: `stat`, `ls`, `tree` and `glob` agree, and none reports the owner of the directory beneath the mount.
17. `tests/mcp/test_reply.py::test_a_listing_names_each_files_owner_in_its_structured_reply`, new: an owned row has the key and the mask; a row no one owns has only the mask; the text is the text it had.
18. `crates/vfs-shell/tests/rights.rs`: `ls_long_prints_the_owner_between_the_kind_and_the_name`, `ls_long_prints_a_dash_for_no_owner_and_a_question_mark_for_one_not_shown`, `an_owner_named_like_a_mark_or_holding_a_space_is_quoted` and `stat_prints_the_owner_as_ls_long_prints_it`, new. `stat_still_refuses_an_owner_or_a_time` becomes `stat_still_refuses_a_numeric_id_a_group_and_the_other_times`. The expected lines of the five `ls_long_*` tests gain ` -` or the owner a test sets.
19. `crates/vfs-shell/tests/listing_pages.rs::a_reversed_long_listing_counts_the_owners_it_holds`, new: with long owners, `ls -lr` reaches the memory budget and `ls -l` of the same directory does not.
20. `crates/vfs-shell-wasm/tests/wire_roundtrip.rs::every_reply_reads_back_as_itself`, amended to hold the three cases of `Owner` in both replies, and `a_reply_with_no_owner_key_reads_as_not_shown`, new.
21. `tests/shell/test_caller_rights.py::test_ls_long_prints_each_rows_mode_as_the_caller_is_shown_it`, amended: the row the caller may only list prints `?`. `::test_ls_and_stat_print_the_owner_the_row_reports`, new: an owned file, one no one owns, one only listed, and an owner with a space, through `ls -l` and `stat -c %U`.
22. `tests/shell/test_host.py::test_shell_machine_rejects_short_or_unknown_reply_shapes`, amended: a stat of the old length is refused, and the `symlink` case gains the last element, so that it still fails for its kind.

**The kept answer**

23. `tests/storage/database/test_replays.py::test_the_codec_has_a_rule_for_every_field_an_answer_can_carry`, amended: its `_ENTRY_ROW_RULES` gains `"owner_id": "text"`. EXECUTED: unamended, it goes red over the scratch copy.
24. `tests/storage/database/test_replays.py::test_an_answer_kept_before_the_owner_reads_back`, new, beside it: takes the encoded answer of a `write` with one row, removes the row's `owner_id` key, which must be there, and decodes the rest to an equal answer. The record it decodes still says format 4.

**Existing tests that change, beyond those named above.** `crates/vfs-shell/tests/standing_programs.rs`, `chmod.rs`, `file_operands.rs` and `manuals.rs` print or name an `ls -l` line, `%U` or the refusal's words. `tests/shell/test_refusal_words.py` and `file_operands.rs` match `d--x--x--x directory ..`, which becomes `d--x--x--x directory ? ..`.

- In the same two files, the two assertions that `drwxrwxrwx directory ..` is absent become assertions that no line begins with `drwxrwxrwx directory` and ends with ` ..`. As they stand they could never fail once an owner is printed between the two words.
- Three Python tests take the new last element, the empty text for a file the system wrote and `None` for one the caller may only list: `tests/shell/test_file_times.py::test_a_stat_answers_with_its_time_in_microseconds`, `tests/shell/test_host.py::test_stat_and_list_replies_carry_the_bit` and `tests/shell/test_listing_pages.py::test_a_page_answers_with_the_key_of_the_next`.
- `crates/vfs-shell/tests/listing_pages.rs` builds one `Entry` by its fields, which gains `owner`.

No expected judgement changes: `tests/storage/database/test_judgement_answers.py` passes over the scratch copy (EXECUTED).

## Scope

In:

- `src/vfs/models/entry.py`: the field, `to_row`, the docstring.
- `src/vfs/storage/backends/database/reads.py`: the servable set and the one select list.
- `src/vfs/storage/backends/database/topology.py`: three messages.
- `src/vfs/shell/host.py`: two column sets, one helper, two replies.
- `crates/vfs-shell/src/machine/mod.rs`, `machine/test.rs` (its `FileFacts` match takes `owner: _`), `machine/expand/glob.rs` (its two built entries are `Unshown`), `programs/mod.rs`, `programs/modes.rs`, `programs/files/mod.rs`, `programs/inspect.rs`, `host/memory.rs` (a `set_owner(path, Owner)`, with `Nobody` for a path no test set), `manuals/files.rs`, `specs/files.rs`.
- `crates/vfs-core/src/shell_binding.rs` and `crates/vfs-shell-wasm/src/wire.rs`.
- The tests and pages named here. `src/vfs/storage/backends/database/replays.py` is not among the files that change (decision 18).

Out:

- The refusal of unknown keywords, and the printed forms of answers: part 5.
- A display name in a sentence: part 3.
- The page tests, and the removal of `docs/`: part 7. The generated surface page: part 6. The glossary as a whole: part 8. The roadmap's own lines: part 10.
- A verb or an option that changes a file's owner. No verb does it today, and `chown` stays a word the shell refuses.
- `find -user`, `find -printf %u`, `test -O` by ownership, and a filter on the owner in a verb. Each needs a decision about a query over owners.

It is one pull request. The Rust crates change, so the build reinstalls the extension and the WebAssembly module is compiled again.

## What the docs must say

- `documentation/reference/shell.md`, line 163: "`ls -l` prints each entry's mode in GNU's ten characters, then its kind, `file` or `directory`, in a column of nine characters, then its owner, then its name: `-rw-rw-rw- file      ada notes.md`." Then: "The owner is the id of the principal who owns the file, quoted as `stat -c %N` quotes a name. `-` means no one owns it. `?` means it was not shown to the caller. The owner is not padded, because a long directory is printed a page at a time." And "It prints no size or time yet."
- The same page, line 177: `%U` joins the served list with "the owner, as `ls -l` prints it". The sentence "No other time and no owner is carried, so ..." becomes "No other time, no numeric id and no group is carried, so `%x`, `%z`, `%u`, `%G` and the other sequences are refused." The module comment of `crates/vfs-shell/src/programs/inspect.rs`, lines 8 to 12, says the same, and names `%U` among the served.
- `documentation/reference/access-levels.md`, under "Files the Caller Created": "Every row a caller may read reports the owner in `owner_id`. `None` means that no one owns the file. A caller who may only list a file is not shown its owner. The owner is a principal's id, so where everyone may read a file, everyone may see that id."
- `docs/how-to/bulk-load-as-the-system-actor.md`, line 53: "To confirm the owner, ask for the file: `fs.stat("/plan.md", authority=Authority.system()).rows[0].owner_id`." This part lands before part 7 removes `docs/`, and a false sentence is not left standing until then.
- `documentation/reference/glossary.md`: one entry, **Owner of a file**, beside "Owner id", which today means the owner of a session only: "The owner of a file is the principal who created it. A row reports it in `owner_id`, as the principal's id. The owner id of a session is another thing."
- The docstring of `EntryRow`: "`owner_id` is the id of the principal who owns the entry; `None` in the mask says that no one does, and a row the caller may only list leaves it out of the mask. No row carries the key the tables use for an entry: `vid` is the identity a caller holds." The page `entry.md` of the Python reference is drawn from it.
- The manuals. `ls`: "Names print one a line, in byte order; -l adds no size or time." `ls -l`: "print the mode, the kind and the owner before each name". `stat`: `%U, the owner, - for no one and ? where it is not shown` joins the list, and the next sentence becomes "The host keeps no numeric id, no group and no other time, so any other sequence, such as %x or %u, is refused."

## Earlier decisions this reverses

- K9 criterion 3 of the roadmap, in its half on `entry_id`. The half on the owner is met. The plan makes the reversal; this part builds it.
- Decision 11 of the source, a check of its own on `entry_id`. Part 5's one rule takes its place.
- Decision 15 of the source, which put the path in the message of a losing copy. The message names nothing (decision 12).
- The wish, recorded in the source, that `ls -l` print `root` for a file no one owns (decision 15 here).
- The roadmap's line of columns for `ls -l`, `kind size_bytes updated_at owner_id version`, in its half on the owner's place. The landed line already begins with the mode; the owner now follows the kind.

## Not checked

- No Rust was changed, compiled or run. Decisions 14 to 17 are READ from the source and have no prototype.
- Postgres was run at 16.16 with pgvector 0.8.0 only. The other supported majors were not. Nothing here depends on a version (INFERRED).
- The probe that serves the owner is a scratch copy of `src/vfs` with six text edits, not the build. Eight test files and three test classes of others were run to the end over it, on SQLite ([outcomes](probes/part-2/existing_tests_over_the_copy_output.md)). Tests 1 and 3 above went red as expected. So does test 23, the test of the replay codec, which the second review found. Two tests of `tests/mcp/test_wire.py` ended at a line's deadline, and the same two failed in the same way on the untouched checkout, on a loaded machine. `tests/mcp/test_reply.py` was stopped by its time limit. The whole suite was not run, so a test not named above may also change.
- The effect of the added bytes on how often a served listing is cut by its budget was not counted.
- `cli` was not searched for ids by a probe beyond the lines this part prints. It answers with what its verbs answer, and its refusals print their messages (INFERRED). A rewind's refusals name a path and a reason (READ `src/vfs/rewind.py:916-919`). Only one refusal of each verb was searched, and the three lost copies; the rest were READ.
- No call was found that makes an engine's own words name an entry's id (decision 13), and none was forced.
- Parts 4 and 5 are not built, so test 14 and test 15 were not tried against their rule.

## Choices to confirm

1. **What stands in the owner column where there is no name to print.** Options: `-` for no one and `?` for not shown; `root` or `system` for no one; an empty column. Taken: `-` and `?`. `root` can be a person's id, and an empty column shifts every later word of the line. A word can be changed before the first release at the cost of one function.
2. **Whether the anonymous caller sees an owner's id.** Options: every caller who holds `read`; every caller but the anonymous one; only a caller who may write. Taken: every caller who holds `read`, which is the plan's rung applied with no exception. A host whose ids are e-mail addresses, and which opens files to everyone, shows those addresses. The other sides need a second rule about one column on every read verb. This is the choice that is hard to reverse after the release in one direction only: showing less later breaks a caller, showing more does not.
3. **Whether the owner is on by default.** Options: in the default of every read verb; only when `columns` names it. Taken: the default, as the plan has it, for about 35 bytes a row. A caller that wants none names its columns.
4. **Whether a row of `versions` reports the file's owner.** Options: leave it out; look it up for each page. Taken: leave it out. The row has the version's author, and adding the owner later breaks nothing.
5. **What the message of a losing copy names.** Options: nothing; the path, in the message; the path, as a field of the error. Taken: nothing by name; a replacing copy says "the source" or "the destination". A field is the lawful home of a path and can be added later; it needs the mount to move it as it moves the others.
6. **Whether an operator's warnings and the trash history table keep the internal id.** Options: keep it in both; take it out of the warnings. Taken: keep it. An orphan has no other name, and the table is joined by it.
7. **Whether the owner column lines up.** Options: one space and no padding; hold each page and pad to its widest owner; hold the whole directory. Taken: no padding. Padding by page would shift the column at every page, and holding the directory would end the listing by pages.

## One line

Every row a caller may read says who owns the file, `ls -l` and `stat -c %U` print it, a caller below `read` never learns it, and no answer of a verb shows the key the tables use for an entry.
