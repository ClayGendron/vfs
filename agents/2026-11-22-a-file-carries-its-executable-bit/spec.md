# A file carries one stored executable bit: `chmod` sets and clears it, every verb that copies, moves or rewrites the file keeps it, and `stat`, `ls -F` and `test -x` show it

A draft, first written on 2026-11-22 and written out in full on 2026-12-06. It was reviewed on 2026-12-06 at `12298ff3`, "Not yet" ([the review](reviews/2026-12-06-spec-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-06" names where. Nothing is built. The facts were read and run on the branch `a-file-carries-its-executable-bit` at `a8861e6e`, whose tree is the tree of `dev` at `57c61c88` (the two differ in no file). It serves roadmap story F8 and decision D66 (`context/standards/roadmap.md:728`, `:1277`). It rests on the rulings of 2026-12-06 in [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md): ruling 2 (a script with the executable bit is one of the four kinds of thing that is executed), ruling 6 (a script runs as its caller and needs `read` and the bit), ruling 13 (the bit is asked only when the file itself is the command: `./s.py` needs it, `python3 s.py` and `bash s.sh` need `read` alone), and that spec's decision 4 (a stored file without the bit answers 126). Those are rulings 48, 52 and 59 of `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`. This file is the first cut of the draft and one pull request: the stored bit on both engines, how it is set and cleared, how `stat`, `ls -F` and `test -x` show it, and that `copy`, `move`, an overwrite, a restore and a rewind keep it. Running a script is not in it; that is a later piece of `exec`. Showing read and write from the caller's rights, and `ls -l`'s mode column, are the second cut, [its own spec](../2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/spec.md). The probes are under [probes/](probes/).

## The outcome wanted

A caller marks a file as meant to be run, clears the mark, and sees it, from Python and from a line.

```python
await fs.write(path="/work/report.sh", content="echo hi\n", executable=True)   # made with the bit
await fs.chmod("/work/report.sh", executable=False)                            # cleared
(await fs.stat("/work/report.sh")).observations[0].executable                  # False
await fs.write(entries=[Entry(path=f"/bin/t{i}.sh", content=..., executable=True) for i in range(10_000)])
```

```bash
printf 'echo hi\n' > s.sh
chmod +x s.sh            # one verb call of chmod, as the caller
test -x s.sh && echo yes # yes
ls -F                    # s.sh*
echo more >> s.sh; cp s.sh t.sh; mv s.sh u.sh
test -x t.sh && test -x u.sh && echo kept   # kept
chmod 644 u.sh; test -x u.sh || echo cleared
```

The bit survives every verb that rewrites, copies, moves, deletes and restores a file, on SQLite and on Postgres. A storage that keeps no bit says so in a refusal and never pretends to keep one.

## Builds on

- **The entries table**, `vfs_entries` (`src/vfs/models/rows.py:405-511`): one row for each file and directory, live or deleted, with no mode column. A deleted row keeps every column (`rows.py:464-470`), so a column added here is kept through a delete and a restore with no change to the trash code.
- **The write path** in `src/vfs/storage/backends/database/writes.py` and `staging.py`: a plan staged in memory from one snapshot of the targets (`writes.py:418-456`), inserts that arbitrate a name with `ON CONFLICT` (`writes.py:597-670`), and updates that guard each row by its version and path (`writes.py:806-918`).
- **The ladder and the owner floor**: the rung each verb needs (`src/vfs/ops.py:136-185`), and the rule that an owner may overwrite, edit and delete their own file at any rung (`documentation/reference/access-levels.md:45`).
- **The shell's machine and its two hosts**: requests and replies in `crates/vfs-shell/src/machine/mod.rs:165-290`, the WebAssembly wire in `crates/vfs-shell-wasm/src/wire.rs`, the native binding in `crates/vfs-core/src/shell_binding.rs:652-760`, the vfs host in `src/vfs/shell/host.py:542-618`, and the reference host in `crates/vfs-shell/src/host/memory.rs`.
- **Built after this spec, and reading it:** [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), whose decision 4 reads `Observation.executable` to refuse a stored file without the bit with 126; and [the second cut](../2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/spec.md).
- **Drafted, not built, and owed a line by this spec** (each is listed under "Earlier decisions this changes"): [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), [the cross-mount copy spec](../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md), [the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), [the spec that answers unavailable programs](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md), [the keyless replay table](../2026-11-25-every-mutating-verb-sent-twice-answers-as-a-pinned-replay-table-says/spec.md), [the stored answer](../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md) and [the request key](../2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md), [the serve spec](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), [the wire-adapter spec](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), and [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md).

## Terms

- **The bit.** The one mode bit a file stores: set, the file is marked as meant to be run by naming it; cleared, it is not. Read and write are never stored.
- **Stated.** An `Entry` states the bit when its `executable` is `True` or `False`; `None` states nothing. A write that states the bit sets it; one that states nothing keeps what the file holds, or stores `False` for a new file.
- **The owner floor.** The rule that a named caller may change a file it owns at any rung (`documentation/reference/access-levels.md:43-49`).

## What the code does today

- EXECUTED, 2026-12-06, [probes/today.py](probes/today.py) on the in-memory storage as a named caller: `chmod +x /s.sh` prints `bash: line 1: chmod: command not found` and exits 127; `test -x` is 1 for a file and 0 for a directory; `ls -F /` prints `d/` and `s.sh` with no mark; `ls -l /s.sh` prints `file      /s.sh`; `./s.sh` answers 127, `No such file or directory`. A `stat` row populates `content_hash`, `created_at`, `deleted_at`, `kind`, `mime_type`, `path`, `render_status`, `size_bytes`, `source`, `updated_at`, `version` and `vid`; `Observation` has no `executable` field, and the router has no `chmod`.
- READ: `test -x` is true only for a directory (`crates/vfs-shell/src/machine/test.rs:86`), and `test -r` and `test -w` are true for anything that exists (`:85`).
- READ: the `Stat` reply carries a kind and a size, and the `List` reply's entry a name and a kind (`crates/vfs-shell/src/machine/mod.rs:234-237`, `:274-277`).
- READ: the schema format is 29, and first touch refuses a database of any other format with `schema_mismatch`, "re-provision the mount" (`src/vfs/models/rows.py:138`, `src/vfs/storage/backends/database/engine.py:865-873`). Every column added before this one moved the format; the last move, to 29, came with the generation column of the name keys (`tests/models/test_rows.py:222-224`).
- READ: a version row holds a body that was replaced, numbered with the version it was replaced at; a create, a move and a write of the same bytes mint none (`src/vfs/storage/backends/database/versions.py:1-15`). `vfs_versions` carries no `mime_type` and no `owner_id` (`rows.py:546-567`).
- READ: a copy inserts fresh rows carrying the columns named in `_SUBTREE_COLUMNS` (`src/vfs/storage/backends/database/topology.py:97-113`, `:520-547`); a move rewrites the path, adds one to the version and sets `updated_at` (`topology.py:356-368`).
- READ: a write at a path that holds only deleted rows creates a new file (`staging.py:18-23`).
- READ: a storage declares its verbs, and a family of methods derives a set of them (`src/vfs/storage/protocol.py:784-811`); the router refuses an op a mount does not declare, or masks, with `unsupported` before any storage is called (`src/vfs/base.py:2860-2897`).
- EXECUTED, [probes/batch_statements.py](probes/batch_statements.py) on the in-memory storage: the parameter budget is 32,700 on both SQLite and asyncpg. A create of 10,000 files issues 8 inserts into `vfs_entries`, seven of 32,684 binds and one of 31,228: 1,257 rows of 26 binds each and 2 binds of the statement's own. An overwrite of the same 10,000 files with new bodies issues one `UPDATE` of `vfs_entries`, run by the driver for 10,000 parameter sets.
- EXECUTED, [probes/values_update.py](probes/values_update.py), compiled over the asyncpg dialect: on Postgres an overwrite takes the set-based `VALUES`-join update instead (`supports_values_update`, `src/vfs/storage/backends/database/dialects.py:770-779`; `writes.py:921-957`). Its row is 22 binds, the 4 of the address and the 18 of `_CLOBBER_COLUMNS`; the guarded arm has 0 fixed binds and the clobber arm 1, and the builder keeps a reserve of 8 (`dialects.py:729`, `:766`). So a statement carries `(32,700 - 0 - 8) // 22 = 1,486` rows, and a 10,000-file overwrite issues `ceil(10,000 / 1,486) = 7` updates.
- READ: an append is judged at `add` on an occupied target (`ADDITIVE_WRITE`, `src/vfs/ops.py:201-209`; `backend.py:757-759`), and so are a create-only write (`if_absent=True`) and a call whose every file carries `ABSENT`. A plain write judges a fresh name at `add` and an occupied row at `contribute` with the owner floor (`ops.py:171`). A create that lands on a rival's row made after the gate is judged again at `contribute` with the owner floor by `admit_landed` (`src/vfs/storage/backends/database/authorized.py:328-350`); a row beyond the caller's rights redrives the call, and the second attempt's gate sees the rival and refuses it. A copy judges an occupied destination at `read_write` and a fresh one at `add` (`ops.py:177`).

## The problem

- A caller writes a script, marks it, and runs it: "write, `chmod +x`, run" is a common sequence in a line, and its second step answers 127 today. The rulings of 2026-12-06 make the bit the thing `./s.sh` asks for, so `exec` cannot be built until a file can carry it.
- There is no place to keep the mark. Without a column, every verb that copies or rewrites a file would have to decide afresh, and a bit that a copy or an overwrite dropped would make a working script stop running for no reason the caller can see.
- At the reference deployment's scale the bit rides on every file write (about 1,050,000 a day, 100 batches of 10,000 a night) and every listing. It must add no statement to a write, no statement to a read, and nothing to an index visit.

## Decisions

1. **One bit is stored, as a column of the entries table: `executable`, a `Boolean`, `NOT NULL`, `default=False`, `server_default=false()`.** It is declared in `build_vfs_tables` beside `size_bytes` (`rows.py:423-424`). It carries no index, since no statement of this cut filters by it.
   - Reason: git stores this one bit of a file's mode and no other, and it is the bit the rulings ask for. A full stored mode would be a second permission system that nothing enforces. No bit at all would make every readable file runnable, which ruling 13 rejects.
   - The server default makes a statement that names no value land `false` on both engines, as `name_generation`'s server default does (`rows.py:470`).
   - A directory's row holds `false` and no verb changes it. Who may list a directory may enter it.
2. **Read and write are never stored.** They come from the caller's rights at the moment of asking. Showing them is the second cut.
3. **The schema format moves from 29 to 30, and a database of format 29 is refused at first touch with `schema_mismatch`, "re-provision the mount".** No migration is written.
   - Reason: the design is not released, and AGENTS.md's "Project stage" protects no legacy. Every column added before this one moved the format the same way (`engine.py:865-873`).
   - INFERRED and not run: a later migration would be cheap on both engines, since Postgres adds a column with a constant default by a catalog change alone, and SQLite adds one without rewriting a row.
4. **`Entry` gains `executable: bool | None = None`, and `Observation` gains the same field as a mirror.**
   - `None` on an `Entry` states nothing (see Terms). This is why the field admits `None` while its column does not. The drift test that matches each `Entry` field's optionality to its column (`tests/models/test_rows.py:127-134`) reads a new constant in `rows.py`, `ENTRY_UNSTATED_FIELDS: Final[frozenset[str]] = frozenset({"executable"})`: an `Entry` field whose `None` states nothing and whose column always holds a value. It sits beside `ENTRY_ROW_ONLY_COLUMNS` (`rows.py:85-90`).
   - The other choice was `executable: bool = False` with "stated" read from `model_fields_set`. It was not taken: an entry dumped and validated again, as a wire client does, would state `False` and clear every bit it passed.
   - `Entry._derive_and_measure` (`src/vfs/models/entry.py:212-265`) refuses a directory with `executable=True` (`ValueError`, "a directory carries no executable bit: whoever may list it may enter it") and sets a directory's `False` to `None`, as it sets a directory's content to `None` (`entry.py:244-245`).
   - `Entry.to_observation` projects it (`entry.py:271-309`).
   - `Observation._shape_row` nulls it for a kind that is not a content kind, as it nulls `size_bytes` (`entry.py:509-514`). A directory's row then says "fetched, and none".
5. **The reads return it.** `executable` joins `ENTRY_OBSERVATION_FIELDS` (`src/vfs/storage/backends/database/reads.py:114-117`), so `read`, `stat`, `ls` and `tree` return it by default and a projection names it as it names any column. A row the caller holds only `list` on stays bare: `LIST_FIELDS` is unchanged (`reads.py:137`), so such a caller never learns the bit. `stat`'s default projection for text becomes `("path", "kind", "size_bytes", "executable", "updated_at")` (`src/vfs/results/projection.py:60`).
6. **A new verb, `chmod`, sets and clears the bit.**
   - Signature, on `AsyncVirtualFileSystem`: `async def chmod(self, path: str | None = None, observations: list[Observation] | None = None, *, executable: bool, authority: Authority | None = None) -> Result`. The same, without `authority`, on the async session and the sync session; the same, blocking, on `VirtualFileSystem`.
   - The name follows `documentation/maintainers/how-we-name.md`: a file verb that shares its name with a Unix command is a bare verb, as `mkdir` and `ls` are.
   - It takes a path or the rows of an earlier result, as `delete` and `restore` take them, and one value for every target. A batch whose targets want different values is two calls, or a `write` of entries that each state their own.
   - Each target's row reports `path`, `kind`, `executable`, `version` and `vid`, with `status` `updated` when the bit changed and `unchanged` when the file already held it.
   - Its refusals: `not_found` for a path that holds no live row the caller may see, with the `vfs.trashed` hint where a deleted row stands; `permission_denied` (decision 7); `wrong_kind` for a directory, through the shared `wrong_kind` helper, whose data names the kind (`src/vfs/results/envelope.py:91-93`); `unsupported` where the storage keeps no bit (decision 11); `read_only` on a read-only mount; `invalid` for a path under `/.vfs`, a trash path, or a missing or non-boolean `executable`.
   - One call on one mount commits whole or not at all, as every mutation does (`protocol.py:55-67`): one refused target refuses every target on its mount, and nothing changes there. `METHOD_ATOMICITY` gains `"chmod": "whole_batch"` (`protocol.py:131-149`).
   - In `src/vfs/ops.py`: `chmod` joins the `Op` literal and `MUTATING_OPS`, so it is write-gated, refused on a read-only mount and resolved as a mutation path. A new constant `MODE_OPS: Final[frozenset[Op]] = frozenset({"chmod"})`, a subset of `MUTATING_OPS`, names the ops a storage serves only if it keeps the bit. `chmod` is not in `DEVELOPER_OPS`: any caller at the rung may call it.
   - In `src/vfs/params.py`: a `PARAMS` row of `path`, the shared observations row, `ParamSpec("executable", "bool", required=True, nullable=False, doc="True sets the file's executable bit, False clears it")` and the authority row; `RULES["chmod"] = (_ONE_TARGET,)`.
   - The result renders as `Changed the mode of /work/s.sh`, or `Changed the mode of N paths`: `_verb_for` gains the case (`src/vfs/results/render.py:852-878`, beside `case "move"` at `:864`).
7. **Setting or clearing the bit needs the rung of an edit: `VERB_RUNGS["chmod"] = Needs("contribute")`, judged as `edit` judges a file, so the file's owner may change it at any rung.**
   - Reason: under ruling 13 the bit is a mark that a file is meant to be run, not a wall, and a script runs as its caller. A caller who may overwrite the body already decides what the file does when run, so the bit can need no more than `contribute`. It needs no less, since `add` alters only the caller's own rows, which the owner floor already covers.
   - Linux lets the owner, and only the owner, change a mode; vfs's `contribute` is the right to change another's file, so the shape is the same.
   - `access-levels.md`'s table gains a `chmod` row equal to `edit`'s: not found at `none`, permission denied at `list`, `read` and `add`, yes at `contribute` and `read_write`.
   - No other door states the bit on a file the caller could not `chmod`. Each way a caller below `contribute` could state it is closed or is the caller's own new file, and each has its test:
     - **An append** may not state the bit (decision 12). An append is judged at `add` on an occupied file (`ops.py:201-209`), since `add` "appends to any file" (`ops.py:137-141`), so an append that stated the bit would set or clear another's bit at `add`.
     - **A create at `add`** may state the bit. Reason: `add` "creates beneath a prefix ... and otherwise alters only one's own rows" (`ops.py:137-141`); the new file is the caller's own act, its body and its bit chosen together, and a named caller owns it, so the owner floor would let it `chmod` the file a moment later. A caller with no name makes a file with no owner, which it could not `chmod` afterwards; it may still state the bit in the create, since it chose every byte of that file. Under ruling 13 a script runs as its caller, so the bit lends nothing the body does not. A create that finds the name taken by a rival is judged at `contribute` with the owner floor (`admit_landed`), so a create at `add` never lands its bit on another's file. A create-only write (`if_absent=True`, or every file `ABSENT`) never lands on an occupant.
     - **A copy onto a new path at `add`** carries the source's bit (decision 14). It needs `read` on the source and makes a new file of the caller's own, the same as reading the source and creating the file with its bit. A copy onto an occupied destination needs `read_write` (`ops.py:177`).
     - **A batch** judges each entry as its single form is judged: a fresh name at `add`, an occupied row at `contribute` or by the owner floor. One entry refused refuses the batch on its mount, so no entry's bit lands.
     - `move`, `restore` and `delete` need `read_write` and state no bit; `edit` states none; a directory carries none.
8. **A `chmod` that changes the bit changes it and nothing else of the file's content; a `chmod` to the value the file holds changes nothing.**
   - Only a real change adds one to the file's version and sets `updated_at`, as a move does (`topology.py:356-368`). Reason: a vid then names the file's state with its bit, so a change guarded by `if_vid` and made after a `chmod` it did not see is refused with `conflict`, and the rewind spec's rule that an entry is put back only while it is as the session left it sees a `chmod` made since.
   - Setting `updated_at` departs from Linux, where `chmod` changes the status time and leaves the modification time. vfs keeps one time, and a move sets it the same way, so a listing shows that the file changed.
   - It mints no version row, since it replaces no body (`versions.py:11-15`).
   - It does not add one to the parent's version, since no child was made, removed or renamed.
   - It clears no index stamp (`chunked`, `encoded`, `indexable`, the render stamps), so no index pass visits the file for it.
   - A `chmod` to the value the file holds answers success, reports the row `unchanged` at the version it had, and writes nothing. So `chmod` is idempotent: sent twice, the second call answers success with its row `unchanged` and leaves the state the first left.
   - **`chmod` takes no request key in 0.1.0, so the keyed verbs stay eleven (ruling 1).** Reason: a resend changes nothing, as the line above says, so a key would buy a caller nothing a resend does not. The row it owes the keyless replay table, in that table's columns, is `chmod | plain | success, its row unchanged | none | no | idempotent`, and `chmod` joins that spec's `IDEMPOTENT_OPS`. The relation that spec pins, `WRITE_GATED_OPS - IDEMPOTENT_OPS <= KEYED_OPS`, then holds with `chmod` write-gated and not keyed.
   - **It is served over MCP at `/mcp/verbs` with the other verbs outside `DEVELOPER_OPS`** (ruling 29), with the idempotent hint the wire-adapter spec gives `IDEMPOTENT_OPS`. It is not served at `/mcp`, where `cli` alone is served, and is reached there as the shell's `chmod`.
   - **For a policy, its step is a change, not a read:** `ChmodStep`, under `Mutation`, with the fields `path`, `observations` and `executable`, derived from its `PARAMS` row as the policy spec's decision 2 derives every step class.
9. **On the database backend, `chmod` runs in a module of its own, `src/vfs/storage/backends/database/modes.py`, as `chmod_rows`.** The backend's `chmod` method runs one writer transaction under `_execute_topology` (`src/vfs/storage/backends/database/backend.py:1498-1507`), as an append does and for the same reason: it locks rows and then reads them, and the reads must see what a rival committed while the lock was waited for (`backend.py:1490-1496`). In order:
   1. The gate: `self._gate(session, authority, VERB_RUNGS["chmod"])`, as `edit` opens (`backend.py:811-816`).
   2. The lock: the live rows at the target paths, by `locked_lookup(entry.c.path, keys, columns, profile)` with `tombstone_side(entry, trashed=False)`, as an append locks its row (`writes.py:361-362`). The keys are sorted and chunked by the membership budget, so rival lockers lock in one order (`src/vfs/storage/backends/database/membership.py:67-78`). The columns are `entry_id`, `path`, `kind`, `version`, `executable`, `owner_id` and `everyone_level`.
   3. The ladder: `gate.targets(session, targets, "modify")`, as `edit` runs it (`backend.py:815`), now over locked rows. It classifies a missing, hidden or denied target and applies the owner floor.
   4. A target the lock did not find is `not_found`, with the trashed hint read from the deleted side as `edit`'s refusal reads it. For a named caller the ladder of step 3 has already answered it; for the system actor, whom the gate passes whole and whose ladder reads nothing, this step does. A directory among the locked rows is `wrong_kind`.
   5. The seam `chmod:before-update`, which the race and fence tests stage a rival at, as `write:before-apply` is staged (`writes.py:482`).
   6. One `UPDATE vfs_entries SET executable = :x, version = version + 1, updated_at = :now WHERE entry_id IN (...) RETURNING entry_id, version` for each membership chunk of the locked rows whose bit differs from `:x`. A row the lock found that the update does not return raises `StaleSnapshot`, and the call is tried again from its first statement, as a move's missed claim is (`topology.py:369-377`).
   - `tests/lint/allowlist.py`'s `PATH_STATEMENT_SIDES` gains `"modes.py": {"chmod_rows": ("live",)}` for the lock's test of `path`.
10. **The storage protocol gains a family of its own, `SupportsModes`, with one method:** `async def chmod(self, *, executable: bool, path: Path | None = None, observations: list[Observation] | None = None, authority: Authority | None = None) -> Result`.
    - `_FAMILY_OPS` (`protocol.py:784-792`) gains `(SupportsModes, MODE_OPS)`, and the mutation family's entry becomes `MUTATING_OPS - MODE_OPS`. A storage that writes files and keeps no bit is then still a full mutating storage and declares no `chmod`.
    - `SupportsModes` is exported from `vfs.storage` beside `SupportsMutation`, and is documented in its own docstring and on no page, as `SupportsMutation` is.
    - The router's dispatch gains `case "chmod"`, which refuses a storage that is not `SupportsModes` with `_backend_unsupported`, as `case "copy"` refuses a storage that does not mutate (`base.py:3072-3075`).
    - `DatabaseStorage` implements it, so `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage` serve it.
11. **A storage that is not the database backend serves the bit only if it declares `chmod`. One that does not:**
    - answers `chmod` with `unsupported`, at the mount's path, from the router's gate (`base.py:2891-2897`);
    - returns rows with no `executable` populated, never a `False` it does not know;
    - has a write refused before any storage is called when an entry for one of its paths states the bit, `True` or `False`: `unsupported` at the mount's path, op `write`, "the storage mounted here keeps no executable bit". `_route_entry_batch` checks `"chmod" in terminal.mount.caps` for each entry that states the bit, beside its owner check (`base.py:2641-2642`). A mount that masks `chmod` with `deny_ops` is refused the same way, since its capabilities no longer hold it.
    - In a line, `chmod` there prints `chmod: changing permissions of 'f': Operation not supported` and exits 1, `test -x` is false, and `ls -F` marks nothing.
12. **`write` carries the bit.**
    - The single form gains a keyword, `executable: bool | None = None`, which `measured_entry` (`src/vfs/offload.py:186-201`) puts on the entry it builds. The batch form takes each entry's own field; `executable` given with `entries` is `invalid`, by a new `ShapeRule` in `RULES["write"]` (`params.py:501-`): "write takes executable with path; an entry states its own".
    - A new file stores the stated value, or `False`.
    - A write that lands on a stored file, by any arm (a plain overwrite, one guarded by `if_vid`, or an arbitration that lands on a rival's row), stores the stated value, or keeps the stored bit when the entry states none.
    - **An append states no bit.** A write with `append=True` that states `executable` is `invalid`, by a value rule in `VALUE_RULES["write"]` beside `NotBoth("append", "if_absent", ...)` (`src/vfs/params.py:590-596`): `OnlyWith("append", True, "executable", None, "an append keeps the file's executable bit; chmod sets it")`. The storage seam refuses the same shape with the same words, beside its "an append takes one file" (`backend.py:747-749`), so a caller of the storage directly meets it too. An append keeps the stored bit, and one that creates its file stores `False`. Reason: decision 7.
    - A write of the body a file holds that states a bit the file does not hold reports `updated` and adds one to the version; it mints no version row, since the body is the same. A write of the same body that states nothing, or states the bit the file holds, stays `unchanged`. `_same_material` (`staging.py:537-555`) compares the bit when it is stated, and `StagedEntry` (`staging.py:53-82`) carries `executable: bool | None`.
    - `edit` states nothing, so it keeps the bit. A write at a path that holds only deleted rows makes a new file, which starts without the bit unless the write states it.
    - A file written with `#!` as its first line starts without the bit, as on Linux (D66).
13. **The write path's statements carry the bit with no statement added, except one case.**
    - `_fetch_committed` selects `executable` (`writes.py:436-447`).
    - Every insert sends the stated value, or `False`.
    - Every update that lands on a stored row sets `executable = COALESCE(<the stated value, or NULL>, executable)`: the set-based `VALUES` join (`writes.py:960-986`), the `executemany` arms (`writes.py:891-902`, `_guarded_stmt` and `_guarded_params` at `:1093-1110`) and the row-by-row arm alike. A `NULL` in a `VALUES` row is never inserted, so the `NOT NULL` column is never offered one; `_typed_cell` already types an all-`NULL` column (`writes.py:989`).
    - `executable` is not added to `_CLOBBER_COLUMNS` (`writes.py:112-124`), whose meaning stays "material state is ours".
    - The one case: the arbitration insert (`_upsert_layer`, `writes.py:597-670`) clobbers a rival's row with `ON CONFLICT DO UPDATE`, whose `SET` is shared by every row of the statement. Its plain files are sent in two groups: the files whose entry states the bit, with `executable = excluded.executable` in the `SET`, and the files whose entry states nothing, without it, so a rival's bit is kept. A batch whose files all state the bit, or none do, issues no more statements than today. A mixed batch issues at most one more insert for each depth layer it writes.
    - A guard miss on any arm redrives the whole write from a fresh snapshot, as today (`writes.py:836-843`, `:1024-1025`, `:1073-1074`), so a redriven write that states nothing reads the rival's bit and keeps it.
14. **`copy` carries the bit, and `move`, `delete` and `restore` keep it.**
    - `executable` joins `_SUBTREE_COLUMNS` (`topology.py:97-111`), so every file a copy makes, a whole tree included, holds its source's bit. GNU `cp` gives a new file its source's mode under a umask, and a umask of `0022` keeps every execute bit.
    - A move rewrites a row's path and parent and leaves its other columns, so the bit stays.
    - A delete stamps the row and keeps its columns; a restore brings the row back with them (`rows.py:464-470`). No trash statement changes.
    - `destroy` removes the bit with its row.
15. **A version row does not carry the bit.** `vfs_versions` is unchanged.
    - Reason: a version row is a body that was replaced, and a `chmod` replaces no body. The bit is the entry's state, as `mime_type` and `owner_id` are, and version rows carry neither (`rows.py:546-567`). A bit on version rows would also be wrong for every version between two rows that a `chmod` passed through.
    - The history of the bit is the rewind's: [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md) records the declared type a row had before a write (its decision 2, `mime_before`), and owes the bit the same way. That spec is drafted and not built; what it owes is under "Earlier decisions this changes".
16. **In a line, `chmod` is a program of the shell's library, and each operand is one verb call of `chmod` as the line's caller.**
    - The program lives in a module of its own, `crates/vfs-shell/src/programs/modes.rs`, and `chmod` joins `NAMES` (`crates/vfs-shell/src/programs/mod.rs:21-25`), so `which chmod` prints `/usr/bin/chmod`.
    - The machine gains `Request::Chmod { path: String, executable: bool }` (`machine/mod.rs:172-232`). The native binding encodes it as op `chmod` with `path` and `executable` (`shell_binding.rs:698-760`); the WebAssembly wire encodes and decodes it as `{"key":K,"op":"chmod","path":P,"executable":B}` (`wire.rs:285-370`, `:576-655`).
    - The vfs host answers op `chmod` in `_mutate` (`src/vfs/shell/host.py:593-618`) by `fs.chmod(path, executable=..., authority=who)`. A `wrong_kind` that names a directory answers `done`, so a directory operand succeeds and changes nothing, as on a mount with no permission bits. Any other refusal reads through `_HOST_ERROR` (`host.py:113-121`).
    - Before each operand's `Chmod`, the program flushes the line's pending writes to that path (`sync_path`, `crates/vfs-shell/src/machine/exec.rs:1928-1934`), as `Prog::stat` does (`programs/mod.rs:150`), so `printf ... > s.sh; chmod +x s.sh` finds the file.
    - The request is counted against the line's `verb_calls` budget, as every request that calls a verb is.
    - The reference host (`crates/vfs-shell/src/host/memory.rs:15-18`) stores a file as `Node::File { data: Vec<u8>, executable: bool }`. It answers `Chmod`, and its copy carries the bit and its move and write keep it, as the verbs do.
    - The existing test `tests/shell/test_host.py::test_an_unknown_request_is_unsupported` (`:849-851`) names `chmod` as its unknown request; it names `chown` instead.
17. **The forms of `chmod` served, and the rule for the bit.**
    - Usage: `chmod [OPTION]... MODE[,MODE]... FILE...` and `chmod [OPTION]... OCTAL-MODE FILE...`.
    - The rule: the new bit is the user's execute bit (`0o100`) of the mode GNU's `chmod` would compute from a current mode of `0o755` when the bit is set and `0o644` when it is not, with the umask at `0o022`, the value the shell's `umask` prints (`crates/vfs-shell/src/machine/builtins.rs:263-268`). One rule covers every form: an octal mode, `+x`, `-x`, `u+x`, `a=rx`, `go+x`, `u=g`, `+X` and a comma list. A computation that changes only read, write, group, other, setuid, setgid or sticky bits leaves the bit as it was and succeeds. Reason: a mount with no permission bits answers so, and who may read or write a file is a grant.
    - An octal mode is one or more of `0` to `7` whose value is at most `0o7777`. A symbolic mode is a comma list of clauses, each of zero or more of `u`, `g`, `o` and `a`, then one or more actions: an operator, `-`, `+` or `=`, followed by zero or more of `r`, `w`, `x`, `X`, `s` and `t`, or by one of `u`, `g` and `o`.
    - A word that begins with `-` and is a valid symbolic mode is the mode, not an option, as GNU reads `chmod -x f`.
    - Options served: `-f`, `--silent` and `--quiet`. They silence the per-file messages, and the status is still 1 when a file failed.
    - Options known and not served, each printing `chmod: option '-R' is not supported` (with its own spelling) and exiting 1, by the convention of the standing program table's decision 2: `-R`, `--recursive`, `-c`, `--changes`, `-v`, `--verbose`, `--reference=RFILE`, `--preserve-root`, `--no-preserve-root`, `--help` and `--version`. `-R` would walk a tree a verb call at a time; `-c` and `-v` print a whole mode, which waits for the second cut.
    - Misuse, each followed by `Try 'chmod --help' for more information.` and status 1: no operand, `chmod: missing operand`; a mode and no file, `chmod: missing operand after ‘+x’`; a mode that parses as neither form, `chmod: invalid mode: ‘abc’`; an unknown option, `chmod: invalid option -- 'z'` or `chmod: unrecognized option '--zz'`. The curly quotes are GNU's under `LC_ALL=C.UTF-8`.
    - Per file, status 1 at the end: `chmod: cannot access 'f': No such file or directory`; `chmod: changing permissions of 'f': Operation not permitted` for a permission refusal, GNU's words for a caller who does not own the file; `chmod: changing permissions of 'f': Operation not supported` where the storage keeps no bit; any other host error by its message.
    - GNU's diagnosis for an option-style mode that the umask kept from applying in full (`chmod: f: new permissions are r--rw-rw-, not r--r--r--`) is never printed, since it prints a whole mode. This is a known difference.
18. **`test -x`, `[ -x ]` and `[[ -x ]]` read the bit.** A file is executable exactly when its `stat` row carries the bit; a directory stays executable (`test.rs:86`). The `Stat` reply gains `executable: bool` (`machine/mod.rs:274-277`), `FileFacts` gains it (`test.rs:20-23`), and the vfs host's `_stat` answers `(kind, size, executable)`, with `executable` false for a row that does not carry the bit (`host.py:542-549`). A caller who holds only `list` on a file sees a bare row, so `test -x` is false for it. `-r` and `-w` are unchanged in this cut.
19. **`ls -F` and `ls --classify` mark a file with the bit with `*`, as GNU does; `ls -p` does not.** The `List` reply's `Entry` gains `executable: bool` (`machine/mod.rs:234-237`), in the machine, the WebAssembly wire (`wire.rs:199-211`, `:460-470`), the native binding (`shell_binding.rs:666-677`) and the vfs host's `_list` (`host.py:551-559`). It is the first of the columns that decision 7 of the spec for the rest of the program table adds there. `Prog::stat` (`programs/mod.rs:147-158`) returns the bit with the kind and size, so a file operand is marked too. `ls` still asks one `Stat` for each operand and one `List` for each directory. `ls -l` keeps its kind column in this cut; with `-F`, its names are marked as well.
20. **Every wire field added is read with a default.** A `Stat` or an entry without `executable` decodes as `false`, as the WebAssembly wire reads a missing size as 0 (`wire.rs:195-198`). The native binding's `stat` and `entries` decoders extract fixed tuples today, `(kind, size)` and `(name, kind)` (`shell_binding.rs:659-677`); each takes a third field, `executable`, and reads a two-field tuple as `false`.
21. **Lines beyond a module's count raise its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30-36`) in the same commit, by ruling 74.** `chmod` is expected to add lines to `src/vfs/base.py`, `backend.py` and `writes.py`. The database statements of `chmod` live in `modes.py` and the shell's program in `modes.rs`, each a concern of its own, and not to meet a count.

## Cost

The reference deployment's multipliers, from AGENTS.md.

- **Per file write, about 1,050,000 a day.** No statement is added. An insert carries one more bind for each row: 27 in place of 26, so a page holds `32,700 // 27 = 1,211` rows in place of 1,257. A create of 10,000 files issues 9 inserts into `vfs_entries` in place of 8 (8 EXECUTED, 9 INFERRED from the same budget). A batch whose entries mix stated and unstated bits issues at most one more insert for each depth layer. An overwrite's update carries one more bind for each row. On SQLite the overwrite stays one driver `executemany`. On Postgres the `VALUES` join's row grows from 22 binds to 23, so a statement carries `(32,700 - 0 - 8) // 23 = 1,421` rows in place of 1,486, and a 10,000-file overwrite issues `ceil(10,000 / 1,421) = 8` updates in place of 7 (7 EXECUTED by compiling today's statement, 8 INFERRED by the same arithmetic one column wider, [probes/values_update.py](probes/values_update.py)). At 100 batches a night, the nightly cost is about 100 more insert statements in about 900 and, on Postgres, about 100 more update statements in about 700 where the batch overwrites, and nothing on the write's other tables.
- **Per verb call, about 150,000 a day.** No statement is added. A read, a `stat` and a listing fetch one more boolean column for each row they return.
- **Per index visit, about 11,000,000 a day.** Nothing. The bit is not indexed, the rebuild and the partial pass read no new column, and a `chmod` clears no index stamp (decision 8). A `chmod` that lands between an index pass's scan and its version-guarded flip (`indexing.py:895-965`) leaves that one file for the next pass, as a move does; a file already stamped is never visited for it.
- **Per corpus.** One boolean on each row of `vfs_entries`: about 10,000,000 live rows and 450,000 deleted ones. INFERRED: SQLite stores `0` and `1` in a record's header alone, one byte; Postgres stores a boolean in one byte, often inside a row's alignment padding. About 10 MB on either engine, with no index.
- **A `chmod` call.** Its frequency is not measured; the sequence of a write, a `chmod` and a run puts it at no more than the scripts written. One call issues the gate's reads as `edit` does, one lock and one update for each chunk of 32,668 targets, so 10,000 targets cost one lock and one update.
- **Per lock.** A `chmod` holds row locks on its targets from its first statement to its commit, a span of a few statements and no body; on SQLite the writer transaction holds the one write lock for the same span, as every write does. A read never waits: SQLite readers read in WAL mode and Postgres readers read their snapshot. No table lock is taken.
- **In a line.** One verb call for each operand of `chmod`, against the line's `verb_calls` budget. `ls -F` and `test -x` add no call: the bit rides on the replies they already ask for.

## Left as it is

- **Running a script.** `./s.sh` and `exec("/work/s.sh")` are the spec for `exec`, which reads the bit this spec stores.
- **Read and write in the shell, `ls -l`'s mode column, `stat -c %A`, `find -perm`, `find -executable`, and `chmod -c` and `-v`.** The second cut.
- **`chmod -R`.** Not served; additive, as a verb call over a tree or the library's walk.
- **`if_vid` on `chmod`.** Not taken in 0.1.0; additive.
- **The session's guard.** Whether a session's `write_guard` covers `chmod` is the read-memory spec's to say when it is written out. A `chmod` adds one to the version, so a session that read the file sees it as changed.
- **The action log and the policy step.** A `chmod` is one verb call, so it leaves one row and is one step, a change (decision 8), by those specs, with nothing added here.

### The draft's decision 5: how a script starts, which the script cut of `exec` builds and this pull request does not

This text was decision 5 of the draft of 2026-11-22. The spec for `exec` cites it as "the executable-bit spec's decision 5" (its decision 4 and its Not checked). It is kept here so that citation resolves; nothing of it is built in this pull request, and it is that spec's to carry. It is rewritten to the ruling that a script in command position is a call of `exec` (that spec's ruling 3), which reverses the draft's last paragraph. `./s.sh`, or any path in command position:

- with the bit set, it runs the file through the routine for running text under a name, in a new shell that starts from the line's exported variables and exported functions, its working directory and its open descriptors, as a new bash process does, and not in a subshell, when its first line is `#!/bin/bash`, `#!/usr/bin/env bash`, `#!/bin/sh` or there is no `#!` line;
- with any other interpreter, it fails with `bad interpreter: No such file or directory`, status 126;
- without the bit, it fails with `Permission denied`, status 126.

Running a script in command position is one call of `exec` as the caller (the `exec` spec's decision 8 and ruling 3), and every effect of the script is still a public verb called as the caller.

## Tests

Each test is written first and seen failing. Counts and states, never a clock.

The model and the schema:

- `tests/models/test_rows.py::TestEntryRowDrift::test_nullability_matches_entry_optionality_for_resident_fields`, amended to read `ENTRY_UNSTATED_FIELDS`, and `::test_every_unstated_field_is_a_column_that_is_never_null`.
- `tests/models/test_rows.py::test_the_executable_column_is_a_boolean_that_is_never_null_and_defaults_false`: type, nullability, `default` and `server_default`.
- `tests/models/test_rows.py::test_the_schema_format_is_30`, replacing `test_the_schema_format_is_29` (`:222-224`); `tests/support/cursor_contract.py:150` reads 30.
- `tests/models/test_models.py::test_an_entry_states_no_bit_by_default`, `::test_a_directory_entry_refuses_a_set_bit_and_drops_a_cleared_one`, `::test_to_observation_projects_the_bit`, `::test_an_observation_of_a_directory_carries_no_bit`.

The vocabulary and the protocol:

- `tests/test_ops.py::test_chmod_is_a_mutation_at_contribute_and_no_developer_op`: `MODE_OPS <= MUTATING_OPS`, `VERB_RUNGS["chmod"] == Needs("contribute")`, `"chmod" not in DEVELOPER_OPS`.
- `tests/test_params.py::test_chmod_requires_a_boolean_executable`, `::test_write_refuses_executable_with_entries` and `::test_write_refuses_executable_with_append`.
- `tests/storage/test_protocol.py::test_mutation_family_is_exactly_the_write_gated_ops` (`:167-201`), amended to `MUTATING_OPS - MODE_OPS`; `::test_mode_family_is_chmod_alone`; `::test_family_map_covers_the_whole_op_vocabulary` (`:145-148`), whose `Everything` gains `chmod`; `::test_method_atomicity_names_every_mutating_seam_method_and_nothing_else` (`:403-407`), which holds once `METHOD_ATOMICITY` has its `chmod` row.

The tables that list or count the verbs. Each fails until `chmod` has its row, or gains a row that pins a chosen behaviour; found by reading every test that compares a table with `ALL_OPS`, `MUTATING_OPS`, `WRITE_GATED_OPS`, `METHOD_ATOMICITY`, `PARAMS` or `VERB_RUNGS`, and by `grep -rn "25" tests/ | grep -i "op"`:

- `tests/test_ops.py::test_expected_vocabulary` (`:81-113`): the literal set gains `"chmod"`.
- `tests/test_ops.py::test_no_agent_surface_op_ever_dispatches_destroy` (`:251-274`): `calls` gains `"chmod": lambda: fs.chmod("/f.txt", executable=True)`, since `chmod` is outside `DEVELOPER_OPS`.
- `tests/test_params.py:29`, `set(PARAMS) == ALL_OPS`: met by the `PARAMS` row.
- `tests/base/test_authority.py`'s `CALLS` (`:36`, checked at `:95`): gains `"chmod": {"path": "/f.txt", "executable": True}`. The same table drives `test_authority.py`'s tests at `:103`, `:264`, `:278` and `:292`, and `tests/test_sync.py`'s at `:447`, `:840` and `:857`, which import it (`test_sync.py:23`).
- `tests/test_sync.py:319` (each verb has a sync twin) and `:342` (`len(SESSION_COROUTINES) == len(ALL_OPS) + 2`), and `tests/base/test_authority.py:321` (the session's public names): met by the facade's and the two sessions' `chmod`.
- `tests/support/base_doubles.py`: `RecorderStorage` (`:32-60`) gains a two-line `chmod`, so it satisfies `SupportsModes` and `tests/base/test_gates.py:149` (`full.capabilities() == ALL_OPS`) holds; `_mutate` and `_mutate_at_root` (`:458-491`) gain a `chmod` row, read by `tests/base/test_gates.py:222`, `:233`, `:257`, `:274` and `:392`.
- `tests/results/test_render.py:511`: `len(ALL_OPS) == 25` becomes 26.
- `tests/storage/database/test_authorized.py`: `_verbs` (`:82-99`) gains `"chmod": ("chmod:before-update", lambda: storage.chmod(path=Path("/g/d/f.txt"), executable=True, authority=BOB))` and `_effect` (`:102-117`) reads the bit, so `test_every_data_verb_redrives_when_the_callers_rights_move_after_its_gate` (`:181`) pins that the rights fence redrives a `chmod` once when the caller's rights move after its gate, and its effect stands once. `_AGREEMENT_CASES` (`:401-418`, checked at `:442`) gains `"chmod-owners-file"`: a partial caller's `chmod` of her own file at `add` succeeds in one attempt.
- `tests/storage/database/test_atomicity.py`'s `SCENARIOS` (`:63`, checked at `:105`): gains `"chmod"`, a call over a file and a directory, so `test_a_method_commits_as_its_model_says` and its Postgres twin pin that the refused batch commits nothing, counted by the engine's transactions.
- `tests/storage/database/test_ladder.py`'s `GATED_CALLS` (`:547`): gains `"chmod"`, so the closure bound is pinned for it. It does not fail without the row.
- `tests/storage/test_memory.py::test_capabilities_pin_the_landed_set` (`:22`) and `tests/storage/database/test_reads.py::test_the_derived_capability_set_is_whole` (`:811`), which compare `capabilities()` with a literal set: each gains `"chmod"`.
- `tests/support/grants_contract.py`'s `ANONYMOUS_CALLS` (`:88-106`), which has no completeness check: gains `"chmod": lambda s: s.chmod(path=Path("/pub/readme.md"), executable=True, authority=ANON)`, so an anonymous `chmod` on a private mount is pinned `unauthenticated`.
- Holding with no row, read and checked: `tests/test_ops.py::test_a_mutation_never_sits_below_add` (`:144-148`) and `::test_the_passing_rung_is_set_where_a_verb_reads_a_row_it_does_not_change` (`:180-187`); `tests/test_paths.py:298-343`; `tests/base/test_dispatch.py:1612`, whose `chmod` arm answers `unsupported` for a storage without `SupportsModes` through `case "chmod"`.

The contract, on both engines. A new mixin, `tests/support/mode_contract.py::ModeContract`, joins `TestMemoryConformance`, `TestSqliteConformance` and `POSTGRES_CONTRACTS` (`tests/storage/test_conformance.py:76-79`, `:115-117`, `:197`), so each test runs on SQLite and on Postgres under asyncpg and psycopg:

- `test_a_new_file_is_not_executable_and_a_directory_carries_no_bit`.
- `test_chmod_sets_and_clears_the_bit_and_adds_one_to_the_version_each_time`.
- `test_chmod_to_the_bit_a_file_holds_is_unchanged_and_issues_no_update`: zero `UPDATE` statements on `vfs_entries`, counted by a statement listener.
- `test_chmod_of_a_directory_is_wrong_kind_and_changes_nothing_on_the_mount`: a batch of a file and a directory leaves the file's bit and version as they were.
- `test_chmod_of_a_missing_or_deleted_path_is_not_found_with_the_trashed_hint`.
- `test_chmod_mints_no_version_row_and_clears_no_index_stamp`: rows of `vfs_versions` counted before and after; `chunked`, `encoded` and `indexable` read back unchanged.
- `test_an_overwrite_an_edit_and_an_append_keep_the_bit`.
- `test_a_write_that_states_the_bit_sets_or_clears_it`, including the same body with a new bit, which reports `updated` at the next version and mints no version row.
- `test_copy_carries_the_bit_through_a_tree_and_move_keeps_it`.
- `test_delete_and_restore_keep_the_bit`, and `test_a_write_at_a_deleted_path_starts_without_the_bit`.
- `test_contribute_or_the_owner_may_chmod_and_read_or_add_may_not`: a caller at `contribute`, an owner at `read`, a caller at `add` and one at `read` on another's file, and one at `none`, which gets `not_found`.
- `test_chmod_by_the_system_actor_of_a_missing_path_is_not_found`: step 4 of decision 9, for the caller whose ladder reads nothing.
- Each other way a caller below `contribute` could state the bit (decision 7), one test each:
  - `test_a_caller_at_add_cannot_change_anothers_bit`: at `add` on another's file with the bit set, an append that states nothing keeps the bit; an append given an `Entry` with `executable=False` straight at the storage is `invalid`; a `chmod` is `permission_denied`. The bit and the version read back as the owner left them.
  - `test_a_caller_at_add_may_create_a_file_with_the_bit`: a named caller and a caller with no name, each at `add`, create a file with `executable=True`, by a plain write and by `if_absent=True`; both read back set.
  - `test_a_write_at_add_that_states_the_bit_over_anothers_file_is_refused`: a plain write at `add` over another's file is `permission_denied` whether it states the bit or not, and leaves the bit.
  - `test_a_copy_at_add_carries_the_bit_to_a_new_path_and_is_refused_over_anothers_file`.
  - `test_a_batch_at_add_that_states_the_bit_creates_but_never_changes_anothers_file`: a batch of a new path and another's file is refused whole, and both paths read back as before; the same batch with `if_absent=True` answers `exists` for the other's file and creates nothing.
- The leak test, `test_a_caller_holding_list_is_shown_no_bit`: `ls` and `stat` rows for a caller at `list` do not carry `executable` in `populated`.
- `test_chmod_of_ten_thousand_files_is_one_lock_and_one_update`: statements counted by family. It counts the `UPDATE` statements on `vfs_entries` on every leg, and the lock as the `SELECT ... FOR UPDATE` on Postgres and as the `SELECT` of `vfs_entries` whose columns include `executable` on SQLite, where `FOR UPDATE` renders as nothing (`dialects.py:647-659`); the gate's reads are not counted. Marked `slow`, since it runs on three legs.

Scale and races:

- `tests/base/test_write_at_scale.py::test_a_ten_thousand_entry_write_that_states_the_bit_issues_the_statements_the_formula_names`: the existing formula (`:96-128`) holds for a batch whose every entry states the bit, since it reads each insert's columns from the statement; `::test_a_mixed_batch_issues_at_most_one_more_insert_for_each_layer`.
- `tests/storage/database/test_races.py::test_a_create_that_lands_on_a_rival_keeps_the_rivals_bit_unless_it_states_one`, over `ENGINE_LEGS` with a rival made at the `write:before-apply` seam, in the shape of `test_a_rival_with_the_same_body_leaves_the_write_unchanged` (`:605`): a victim that states nothing leaves the rival's `True`; one that states `False` clears it.
- `tests/storage/database/test_races.py::test_a_create_at_add_that_lands_on_a_rivals_file_is_refused_and_leaves_its_bit`, over `ENGINE_LEGS`: a caller at `add` creates with `executable=False` while a rival of another owner makes the file with the bit set at the same seam; the call is redriven once and refused `permission_denied`, and the rival's bit, body and version stand.
- The SQLite half of the create race: on SQLite a file write opens `BEGIN IMMEDIATE` before its first read (`backend.py:1419-1427`), so the gate and the insert run under one write lock: a rival create lands wholly before the gate, which judges it at `contribute`, or wholly after, where `admit_landed` judges the rival. No rival can be staged at the seam there, and `test_a_write_at_add_that_states_the_bit_over_anothers_file_is_refused`, which runs on SQLite, pins the serial order.
- `tests/storage/database/test_writes.py::TestWriteMechanics::test_a_ten_thousand_file_overwrite_issues_the_updates_the_budget_names`, on SQLite and over `ENGINE_LEGS` (`test_writes.py:39`) on Postgres: a statement listener counts the `UPDATE` statements on `vfs_entries` for an overwrite of 10,000 files whose entries state no bit, and asserts 1 on SQLite and `ceil(10,000 / rows)` on Postgres, where `rows` is read from `statement_budget` over the compiled `_values_update_stmt`, so the expected count is 8 with the bit's column and is computed, not written. `::TestWriteMechanics::test_the_values_join_row_carries_the_bit_as_one_bind`, which needs no server, as the file's existing compiles over `postgresql.dialect()` do (`:1240`): the statement compiled over the asyncpg dialect for one row and for two differs by 23 binds.

The router:

- `tests/base/test_chmod.py::test_a_storage_without_the_mode_family_answers_chmod_unsupported`, `::test_a_write_that_states_the_bit_is_refused_where_chmod_is_not_declared_or_masked` (both `True` and `False`, before any storage call, counted), `::test_rows_from_such_a_storage_carry_no_bit`, `::test_chmod_beneath_the_meta_root_or_in_the_trash_is_invalid`, `::test_chmod_on_a_read_only_mount_is_refused`, `::test_the_async_session_serves_chmod`, `::test_the_sync_facade_and_its_session_serve_chmod`.
- `tests/results/test_render.py::test_chmod_renders_as_a_change_of_mode` and `::test_stat_shows_the_bit_by_default`.

The shell:

- `crates/vfs-shell/tests/chmod.rs`, over the reference host: a table of modes against the bit before and after, covering every octal and symbolic form of decision 17 (`755`, `644`, `0`, `5`, `4755`, `+x`, `-x`, `u+x`, `a-x`, `go+x`, `u=rw`, `a=rx`, `u=g`, `+X`, `u+x,g-w`, `-rwx`); each misuse text and status; `-f`; each option not served; a directory operand; one `Chmod` request for each operand, counted in the outcome's requests; `ls -lF` printing `file      a*`; `test -x` on a file with and without the bit and on a directory.
- Unit tests in `modes.rs` of the GNU computation for the forms above.
- Recorded corpus cases, `tests/shell/cases/programs/chmod/*.sh`, `tier: program`, recorded with `scripts/shell_record.py` in the pinned image by the commands under Scope, passing on both hosts. Each case makes its own files, so no case depends on the seed world. The cases: `plus-x-and-minus-x-turn-test-x-on-and-off`, `octal-modes-set-and-clear-the-user-bit`, `group-and-other-bits-leave-the-owner-unable-to-run`, `option-style-minus-x-is-a-mode`, `ls-classify-marks-an-executable`, `copy-and-move-keep-the-bit`, `overwrite-and-append-keep-the-bit`, `a-directory-operand-succeeds`, `missing-operand-and-invalid-mode` and `missing-file-with-and-without-f`, the last two with `stderr: exact`.
- Two deliberate differences, each with bash's record, the shell's `.shell.json` and a line in `tests/shell/deltas.txt`: `recursive-is-not-served` (`chmod -R +x d`), and `read-and-write-bits-change-nothing` (`echo hi > f; chmod 000 f; cat f`, which bash refuses and vfs prints, since rights decide reading).
- `tests/shell/test_host.py::test_chmod_is_one_verb_call_as_the_caller_for_each_operand`, `::test_a_chmod_of_a_directory_is_done`, `::test_a_refused_chmod_reads_as_its_unix_error`, `::test_stat_and_list_replies_carry_the_bit`; `::test_an_unknown_request_is_unsupported` names `chown`. No existing test pins a host's `entries` reply: `test_stat_and_list_replies_carry_the_bit` is the first.
- `tests/shell/test_engines.py::test_chmod_lands_on_each_engine`: on file SQLite and on Postgres, `chmod +x s.sh` and then `fs.stat` reports `executable=True`.

## Scope

In, as one pull request:

- `src/vfs/models/rows.py`, `src/vfs/models/entry.py`, `src/vfs/ops.py`, `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`, `src/vfs/offload.py`, `src/vfs/results/projection.py`, `src/vfs/results/render.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`.
- `src/vfs/storage/backends/database/`: `modes.py` (new), `backend.py`, `writes.py`, `staging.py`, `reads.py`, `topology.py`.
- `src/vfs/shell/host.py`.
- `crates/vfs-shell/src/machine/mod.rs`, `machine/test.rs`, `machine/expand.rs`, `programs/mod.rs`, `programs/files.rs`, `programs/grep.rs`, `programs/text.rs`, `programs/modes.rs` (new), `host/memory.rs`; `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`; `crates/vfs-core/src/shell_binding.rs`. `expand.rs` builds an `Entry` for `.` and `..`, and `grep.rs` and `text.rs` call `Prog::stat`, whose tuple decision 19 widens. The round-trip test gains a `Stat` and an `Entry` with `executable: true` and one decoded without the field as `false`.
- `tests/lint/allowlist.py`, the tests above, `README.md`, and the pages below.

The corpus records. A case script with no record panics the Rust corpus loader ("case ... has no record; run scripts/shell_record.py", `crates/vfs-shell/tests/support/mod.rs:134-136`), the vfs host's corpus test reads the same files (`tests/shell/test_host.py:57-68`), and CI records nothing. So the build records the cases on its own machine, in this order:

```bash
# Start Docker Desktop if it is not running, and wait for it under a three-minute deadline.
docker info >/dev/null 2>&1 || open -a Docker
deadline=$((SECONDS + 180))
until docker info >/dev/null 2>&1; do
  [ "$SECONDS" -ge "$deadline" ] && { echo "Docker did not start"; exit 1; }
  sleep 5
done
# Record the twelve cases, each run twice in the pinned image (about two minutes; the recorder's own deadline is 30).
uv run python scripts/shell_record.py programs/chmod/
```

- Docker is left running afterwards, for other work on the machine.
- The build then writes the two `.shell.json` answers from the shell's own output and their two lines in `tests/shell/deltas.txt`, and commits each record with its script.
- If Docker does not start by the deadline, the build leaves the twelve cases out of the pull request, keeps every form in `crates/vfs-shell/tests/chmod.rs`, and writes the cases as a short spec of their own under `agents/`. A case is never committed without its record.

The gate for one green pull request. Locally: the reinstall after the Rust edits, `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`, `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings`, `cargo fmt -p vfs-shell -p vfs-shell-wasm --check`, the test files changed, `ruff check`, `ruff format --check`, `ty check` and `tests/lint`. In CI, which is the gate: the whole suite on every Python version, the Postgres legs for `ModeContract`, `test_races`, `test_writes`, `test_atomicity` and `test_engines`, the Rust job and the `Docs site` workflow.

Out, and where each belongs:

- Running a script: the spec for `exec`.
- Read and write shown from rights, `ls -l`'s mode column and the rest of decision 2 of the draft: the second cut.
- The other columns of `ls -l` and the shell's `stat` program: the spec for the rest of the program table.
- A cross-mount copy carrying the bit: its own spec, which writes through `write` and states the source's bit only where the destination declares `chmod`.
- How a script starts: the script cut of `exec` (the draft's decision 5, kept under "Left as it is").
- The rewind's record of the bit: the rewind spec.

## What the docs must say

- `AsyncVirtualFileSystem.chmod`'s docstring: what the bit is and is not (a mark that a file is meant to be run, not a right), the rung, the refusals, `unchanged`, that the version moves and no version row is kept, and that a storage that keeps no bit refuses it. `VirtualFileSystem.chmod` and both sessions' methods say the same in their own words.
- `write`'s docstring gains a paragraph on `executable`: stated, unstated, a new file, the same body, and the refusal on a storage that keeps no bit. `copy`'s and `move`'s say the bit travels.
- `Entry`'s docstring names the field and what `None` means; `Observation`'s names it as a mirror.
- `documentation/reference/access-levels.md`: the `chmod` row (decision 7) and the owner paragraph, which gains "and change its executable bit".
- `documentation/reference/shell.md`: `chmod` among the programs, with its forms, what it refuses in words, and that read and write bits change nothing; `ls -F`'s `*`; `test -x`; and the difference for an option-style mode.
- `documentation/reference/glossary.md` and `glossary.json`: the term "Executable bit", "The one mode bit a file stores: set, the file may be run by naming it; grants, not bits, decide who reads or writes it." The summary in `glossary.json` is one sentence of at most 25 words, as the docs export requires.
- `SupportsModes` is documented in its own docstring and on no page, as `SupportsMutation` is (no page under `documentation/` names `SupportsMutation`).
- `README.md:72`, the Mutate row of the verb table, gains `chmod`.
- `documentation/reference/planned-api/policies-and-steps.md:88-94`, a published page that counts the verbs: "27 step classes, one for each of the 26 verbs and one more, `RewindStep`", "the 17 that change something", and `ChmodStep` in the `Mutation` row. The page describes an API not yet built, and its counts are corrected here so that it is true of the verbs once this lands.

## Earlier decisions this changes

- **The draft's decisions 1 and 3, in part.** Decision 1 had `chmod +x` act "as an edit"; it is a verb of its own at the rung of an edit (decisions 6 and 7). Decision 1 had "a version keeps it, so `restore` brings it back"; a version row does not keep it, and `restore`, which brings back a deleted row, brings back its bit (decisions 14 and 15). Decision 3 stands as decision 17's rule.
- **The draft's decisions 2, 4, 5 and 6.** Decision 5 is the spec for `exec`'s, by its ruling 3; its text is kept under "Left as it is", rewritten to that ruling, and is not built here. Decisions 2, 4 and 6 are the second cut's.
- **Roadmap §1.3, "no mode bits"** (`context/standards/roadmap.md:51`). It reads "no mode bits but `x`", as D66 recommends. The F4 criterion "`ls -l` prints ... never mode bits" (`roadmap.md:706`) is the second cut's to change. Neither line is edited here: `context/` takes no new work.
- **The spec that answers unavailable programs** (`agents/2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md:40`) lists `chmod` among names answered with a hint about grants. `chmod` is served, so that row loses it. That spec is not built.
- **The rewind spec** (`agents/2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md:675`) asks whether a version row keeps the bit and whether a write keeps it: no, and yes. It owes `executable_before: bool | None` beside `mime_before` in its decision 2's `Change`, a `chmod` reported as `written`, and a put-back that writes `executable=executable_before`.
- **The cross-mount copy spec** (`agents/2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md:248`) leaves whether the bit travels to this spec: it travels, since a same-mount copy carries it. Its write states the source's bit only where the destination declares `chmod`, and states nothing elsewhere, since decision 11 refuses a stated bit there and every copy to such a storage would otherwise be refused.

The lines the other unbuilt specs owe. None of them is edited here; each is written into its spec when that spec is next written out:

- **The keyless replay table** (`agents/2026-11-25-every-mutating-verb-sent-twice-answers-as-a-pinned-replay-table-says/spec.md`, its table at `:124-143` and its facts row at `:58`): the row `chmod | plain | success, its row unchanged | none | no | idempotent`; `chmod` in `IDEMPOTENT_OPS`; its fact that the write-gated verbs outside `DEVELOPER_OPS` are eleven becomes twelve, of which eleven are keyed.
- **The stored answer and the request key** (`agents/2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md`, `agents/2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md`): `chmod` takes no request key in 0.1.0, as `set_posture` takes none (ruling 1), since it is idempotent (decision 8). `KEYED_OPS` stays eleven verbs.
- **The serve spec** (`agents/2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md`, decision 6): `chmod` is among the verbs served at `/mcp/verbs` (ruling 29).
- **The wire-adapter spec** (`agents/2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md`, decision 3): the `chmod` tool carries the idempotent hint, since `chmod` is in `IDEMPOTENT_OPS`.
- **The policy spec** (`agents/2026-11-22-a-policy-judges-each-step/spec.md`, decision 2): `STEPS` gains `chmod: ChmodStep`, a `Mutation` with `path`, `observations` and `executable`.
- **The spec for `exec`** (`agents/2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md:65`, `:93`): its two citations of "the executable-bit spec's decision 5" resolve to the text kept under "Left as it is", which was decision 5 of the draft of 2026-11-22; that spec carries it when its script cut is written out.
- **The rest of the program table, decision 7 and its choice** (`agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md:49-51`, `:70`), which leaves "the column order of `ls -l`" to be settled with this draft: the `List` entry's first new column is `executable`, and the mode column's place is the second cut's.

## Not checked

- No code of this spec was written or run. The Postgres legs were not run by this spec.
- GNU `chmod`'s messages, its reading of `-x` as a mode and its diagnosis for an option-style mode are quoted from GNU coreutils' documented behaviour and not run in the pinned image; the corpus records made in the build check them.
- That `gate.targets` over rows already locked by the same transaction issues no statement that waits on them, on Postgres.
- The insert count of 9 for a create of 10,000 files, and the Postgres update count of 8 for an overwrite of 10,000 files, after the column is added are arithmetic on the budget, not a run; the 7 updates of today were computed by compiling the statement, not counted against a server.
- That GNU's `chmod` run as user 1000 in the pinned image refuses `cat` after `chmod 000` on its own file, which the delta case `read-and-write-bits-change-nothing` relies on; the recorder runs a case as that user and chowns the working tree to it (`scripts/shell_record.py:57`, `:60`), so it is expected.
- The size of the column on 10,000,000 rows was not measured on either engine.
- How often callers call `chmod` is not measured.

## Choices to confirm

1. **The design: one stored bit, with read and write from rights** (D66). Taken, as the roadmap recommends; rulings 48, 52 and 59 already speak of "the executable bit". The other sides: a full stored mode, which nothing would enforce; no bit, with every readable file runnable.
2. **A file written with `#!` starts without the bit.** Taken, as on Linux and as D66 recommends.
3. **A new verb, `chmod`, rather than a write with no body or an edit.** Taken. A write needs a body (`writes.py:108`), and `Entry` fills an absent text body with `""` (`entry.py:253-254`), so a write cannot say "the bit and nothing else"; `edit` replaces text in a body. A new verb is additive, and a body-less write could still be added.
4. **A `chmod` that changes the bit adds one to the version; one that sets the bit to the value it already has changes nothing, adds nothing to the version and answers success.** Taken, so a vid names the bit with the body and a resend is idempotent (decision 8). The other side leaves the version on every `chmod`, which spares a guarded write a `conflict` after a `chmod` it did not see, and hides that `chmod` from the rewind.
5. **A directory given to the verb is `wrong_kind`, and one refused target refuses the mount's batch.** Taken, as `write` refuses a batch whole. The shell turns it into success for its operand. The other side reports a directory `unchanged` with a warning.
6. **An entry that states `False` on a storage that keeps no bit is refused, as `True` is.** Taken, for one rule. The other side accepts `False` there, which is true of every file it holds.
7. **`chmod -R` is not served.** Taken; additive.
8. **`if_vid` on `chmod` is not taken in 0.1.0.** Additive.
9. **An append may not state the bit.** Taken, as the review proposed, since an append is judged at `add` on another's file. The other side judges an append that states the bit at `contribute`, which gives one call two rungs.
10. **A create at `add` may state the bit.** Taken: the new file is the caller's own act, and the owner floor would let a named caller `chmod` it at once (decision 7). The other side refuses a stated `True` below `contribute` on a create, which makes a caller at `add` write a script it can mark only by asking someone else.
11. **`chmod` takes no request key in 0.1.0, and the keyed verbs stay eleven.** Taken, since `chmod` is idempotent (decision 8). Adding a key later is additive.
12. **`chmod` is served at `/mcp/verbs`, and its policy step is a change, `ChmodStep` under `Mutation`.** Taken, as every verb outside `DEVELOPER_OPS` is served and every write-gated verb is a `Mutation`.

## Answers to the review of 2026-12-06

Each finding of [the review](reviews/2026-12-06-spec-review.md), and where this text answers it. None was found wrong.

- **H1**, an append at `add` sets another's bit: decision 12's "An append states no bit", decision 7's list of every other way a caller below `contribute` could state the bit, and a test for each; choices 9 and 10.
- **M1**, the verb tables: the Tests section's list of every table that lists or counts the verbs, with the fence and atomicity rows that pin chosen behaviour.
- **M2**, `chmod` in other specs and one page: decision 8 (no request key, the replay row, `/mcp/verbs`, the step a change), the owed lines under "Earlier decisions this changes", and the planned-API page and `README.md` under "What the docs must say"; choices 11 and 12.
- **M3**, the corpus needs Docker: the commands and the fallback under Scope.
- **M4**, the `exec` spec's citation of decision 5: the draft's decision 5 kept under "Left as it is", with its old number, and the owed line to the `exec` spec.
- **L1**, the Postgres overwrite count: "What the code does today", Cost, and the two counted tests in `test_writes.py`.
- **L2**, a target the lock did not find: decision 9, step 4, and `test_chmod_by_the_system_actor_of_a_missing_path_is_not_found`.
- **L3**, `updated_at`: decision 8.
- **L4**, the gate: Scope, and the `slow` mark on the 10,000-target test.
- **L5**, a cross-mount copy to a storage with no bit: the owed line to the cross-mount copy spec, and Scope's Out list.
- **L6**, pages that do not exist: "What the docs must say" and decision 10.
- **L7**, the shell's flush and the native decoders: decisions 16 and 20.
- **L8**, a test not where it was said to be: the clause is dropped from the shell tests.

## Answers to the second review of 2026-12-06

Each Low of [the second review](reviews/2026-12-06-spec-review-2.md), written in before the build.

- **L1**, four Rust files outside the Scope: the Scope's Rust line names `expand.rs`, `grep.rs`, `text.rs` and `wire_roundtrip.rs`, with the round-trip cases.
- **L2**, two literal capability pins and the anonymous-calls table: the Tests section's list of verb tables names both pins and the `ANONYMOUS_CALLS` row.
- **L3**, the SQLite half of the create race: stated under "Scale and races", pinned by a test that runs on SQLite.
- **L4**, "one lock" on SQLite: defined in the 10,000-target test's line.
- **L5**, the gate's wording: the Scope's gate, local commands and CI's apart, with `cargo fmt --check`.
- **L6**, the recorder's reason: corrected in the shell tests and in "Not checked".
- **L7**, a `chmod` inside an index pass: Cost's index line.

## As built

The fixes after [the code review](reviews/2026-12-06-code-review.md), each proven by a test seen failing first or by the mutant it kills.

- **H1, a batch that names one path twice.** The fold of a repeat target into its one staged row (`StagedEntry.refresh_material`, `staging.py`) took the later entry's bit even when that entry stated none, so `[Entry(/a.sh, executable=True), Entry(/a.sh)]` left the bit `False`. A later entry that states no bit now keeps the bit an earlier one stated, and the batch leaves what the same writes made in turn leave. `ModeContract::test_a_batch_that_names_one_path_twice_leaves_the_bit_two_writes_in_turn_leave` failed on the memory and SQLite legs before the fix and compares each batch with the same writes made one after the other:

  | The bit before | First entry | Second entry | The bit after |
  |---|---|---|---|
  | no file | `True` | states none | `True` |
  | no file | states none | `True` | `True` |
  | no file | `True` | `False` | `False` |
  | `True` | `False` | states none | `False` |
  | `True` | states none | states none | `True` |
  | `False` | `True` | states none | `True` |

  The other places a batch is merged: the in-memory storage is the database storage on an in-memory SQLite, so it shares the fold and runs the test; the offload path builds one entry for each path and merges nothing (`offload.py:measured_entry`); the router passes both entries to the storage, pinned by `tests/base/test_chmod.py::test_a_routed_batch_that_names_one_path_twice_keeps_the_stated_bit`; a copy or move batch that names one destination twice is refused whole with `exists` and lands nothing, in either order, pinned by `ModeContract::test_a_copy_or_move_batch_that_names_one_destination_twice_is_refused_whole`.
- **H2, the `StaleSnapshot` raise in `_set_bits`.** It is unreachable by a real interleaving on either engine: on Postgres the rows are locked `FOR UPDATE` by the call's first statement, and a rival's delete waits for the commit; on SQLite the call holds the one write lock from `BEGIN IMMEDIATE`. It is kept as a guard, so a row that left the live side redrives the call rather than being reported `updated`, and is pinned by `tests/storage/database/test_modes.py::test_set_bits_raises_stale_snapshot_for_a_row_that_left_the_live_side`, a direct call with a deleted row's id and with an id no row holds. `modes.py` is at 100% line coverage.
- **H3, the storage seam's refusal of an append that states the bit.** `test_a_caller_at_add_cannot_change_anothers_bit` now sends `executable=True` over a file without the bit beside `executable=False` over a file with it. The mutant that refuses only a stated `False` (`backend.py`) fails it on both legs.
- **M1, what only the Postgres legs caught.** Two pins now run on SQLite. `tests/storage/database/test_modes.py::test_a_create_that_lands_on_a_rivals_row_sets_the_bit_it_states_or_keeps_the_rivals` stages a rival's row at `write:before-apply` on the verb's own session, so the arbitration insert's `ON CONFLICT DO UPDATE` lands on it: a stated `False` and a stated `True` land, and an entry that states none keeps the rival's `True`; the mutant that drops `executable` from the stating group's `SET` fails it. `test_writes.py::test_the_values_join_row_carries_the_bit_as_one_bind` asserts the compiled `SET executable=coalesce(CAST(incoming.v_executable AS BOOLEAN), vfs_entries.executable)`; the mutant without the `COALESCE` fails it. The rest of M1 closes on the pull request's Postgres legs.
- **L1.** `test_the_sync_facade_and_both_sessions_serve_chmod` is two tests: `test_the_async_session_serves_chmod`, and the plain `def` `test_the_sync_facade_and_its_session_serve_chmod`, which no longer warns.
- **L2 and L3, the two `modes.rs` mutants.** `7777` is in the forms table and `10000` among the words that are no mode, so the bound `>=` fails. The review's fix text expected `chmod -0 plain` to be an invalid mode; GNU reads digits after an operator as an octal mode over every class (`+100`, `-0700`, `=0`), as gnulib's `mode_compile` does and the GNU-compatible tests of uutils coreutils pin (`tests/by-util/test_chmod.rs`, `-0700` from `0700` to `0`). The shell refused those forms, so `compile` now reads them: digits after an operator, never beside a who letter and never followed by a letter, set at most `07777`. `chmod.rs::an_option_that_opens_with_a_digit_is_an_octal_mode_after_its_operator` runs `chmod -0` and `chmod -0100` as modes, and fails with the digits dropped from the option-style mode letters; `u+7`, `+7x`, `+8` and `+17777` are no mode. `documentation/reference/shell.md` names `+100` among the octal forms. Not run in the pinned image; the recorded case is owed by [the spec for the two owed recordings](../2026-12-06-two-chmod-and-cp-forms-are-recorded-against-gnu/spec.md).
- **L4, `cp` onto a file that exists.** This spec did not decide it, so GNU's behaviour is taken: the reference host's `cp`, of a file or of a tree, gives a file that already stands at the destination the source's body and keeps its own bit, as GNU `cp` keeps the destination's mode (`MemoryHost::copy_onto`, pinned by `chmod.rs::a_copy_onto_a_file_takes_its_body_and_keeps_its_bit`). The vfs `copy` verb refuses an occupied destination with `exists` (its docstring: "to a new path"), so on the vfs host `cp` onto a file that exists fails before any bit is read, and the three agree that no copy changes the bit of a file that already stands. That the vfs host refuses where GNU overwrites is the occupied-destination policy of [the shell file operations spec](../2026-11-22-shell-file-operations/spec.md), not this one. No corpus case copies onto a file that exists with a bit, and none was recorded, since Docker is not started in this pass; the owed case is in the same spec as L2's.
- **L5.** The `_upsert_layer` docstring paragraph is rewrapped.
- **Four findings of the pull request's gate.**
  - The 10,000-file overwrite test counted no update on the asyncpg legs. The code issues the 8 updates the budget names; the matcher looked for `UPDATE vfs_entries SET`, and a server leg runs in a schema of its own, so the statement reads `UPDATE vfs_t_<hex>.vfs_entries SET`. The matcher now takes an optional schema and still counts exactly, so a statement added per row fails it. Run against Postgres 19 with pgvector under asyncpg; the test is not on the psycopg leg, which is why that leg passed.
  - `test_projection.py::test_none_resolves_to_function_default` pinned `stat`'s default before decision 5 added `executable`; it now expects `("path", "kind", "size_bytes", "executable", "updated_at")`. No other test and no page pins that tuple.
  - The glossary summary of "Executable bit" was two sentences of 30 words, which the docs export refuses; it is one sentence of 25 in `glossary.json`, and the page keeps its longer description. `tests/scripts/test_docs_export.py::test_the_real_glossary_exports`, which lists every term, names it.
  - The router's refusal of a `chmod` whose arguments are out of shape (`base.py`, the return after `_gate_params`) was reached by no test; `test_chmod.py::test_chmod_with_no_target_or_two_or_a_bit_that_is_no_boolean_is_invalid_before_any_storage_call` reaches it.
- **One test the review did not run.** `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_statement_budget_charges_sparse_rows_at_the_declared_width` built its `VALUES`-join rows by hand at 22 cells and failed against the 23-cell row; its rows now carry the bit after the address.

## One line

A file stores one executable bit, false by default; `chmod` sets and clears it at the rung of an edit, every verb that copies, moves, overwrites, deletes or restores the file keeps it on SQLite and Postgres, and `stat`, `ls -F` and `test -x` show it, while read and write stay the caller's rights.
