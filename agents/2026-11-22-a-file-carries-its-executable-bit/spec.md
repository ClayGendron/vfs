# A file carries one stored executable bit: `chmod` sets and clears it, every verb that copies, moves or rewrites the file keeps it, and `stat`, `ls -F` and `test -x` show it

A draft, first written on 2026-11-22 and written out in full on 2026-12-06. It is not reviewed, and nothing is built. The facts were read and run on the branch `a-file-carries-its-executable-bit` at `a8861e6e`, whose tree is the tree of `dev` at `57c61c88` (the two differ in no file). It serves roadmap story F8 and decision D66 (`context/standards/roadmap.md:728`, `:1277`). It rests on the rulings of 2026-12-06 in [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md): ruling 2 (a script with the executable bit is one of the four kinds of thing that is executed), ruling 6 (a script runs as its caller and needs `read` and the bit), ruling 13 (the bit is asked only when the file itself is the command: `./s.py` needs it, `python3 s.py` and `bash s.sh` need `read` alone), and that spec's decision 4 (a stored file without the bit answers 126). Those are rulings 48, 52 and 59 of `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`. This file is the first cut of the draft and one pull request: the stored bit on both engines, how it is set and cleared, how `stat`, `ls -F` and `test -x` show it, and that `copy`, `move`, an overwrite, a restore and a rewind keep it. Running a script is not in it; that is a later piece of `exec`. Showing read and write from the caller's rights, and `ls -l`'s mode column, are the second cut, [its own spec](../2026-12-06-the-shell-shows-read-and-write-from-the-callers-rights/spec.md). The probes are under [probes/](probes/).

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
- **Drafted, not built, and owed a line by this spec** (each is listed under "Earlier decisions this changes"): [the rewind spec](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), [the cross-mount copy spec](../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md), [the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), and [the spec that answers unavailable programs](../2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md).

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
8. **A `chmod` changes the bit and nothing else of the file's content.**
   - It adds one to the file's version and sets `updated_at`, as a move does (`topology.py:356-368`). Reason: a vid then names the file's state with its bit, so a change guarded by `if_vid` and made after a `chmod` it did not see is refused with `conflict`, and the rewind spec's rule that an entry is put back only while it is as the session left it sees a `chmod` made since.
   - It mints no version row, since it replaces no body (`versions.py:11-15`).
   - It does not add one to the parent's version, since no child was made, removed or renamed.
   - It clears no index stamp (`chunked`, `encoded`, `indexable`, the render stamps), so no index pass visits the file for it.
   - A `chmod` to the value the file holds reports `unchanged`, at the version it had, and writes nothing.
9. **On the database backend, `chmod` runs in a module of its own, `src/vfs/storage/backends/database/modes.py`, as `chmod_rows`.** The backend's `chmod` method runs one writer transaction under `_execute_topology` (`src/vfs/storage/backends/database/backend.py:1498-1507`), as an append does and for the same reason: it locks rows and then reads them, and the reads must see what a rival committed while the lock was waited for (`backend.py:1490-1496`). In order:
   1. The gate: `self._gate(session, authority, VERB_RUNGS["chmod"])`, as `edit` opens (`backend.py:811-816`).
   2. The lock: the live rows at the target paths, by `locked_lookup(entry.c.path, keys, columns, profile)` with `tombstone_side(entry, trashed=False)`, as an append locks its row (`writes.py:361-362`). The keys are sorted and chunked by the membership budget, so rival lockers lock in one order (`src/vfs/storage/backends/database/membership.py:67-78`). The columns are `entry_id`, `path`, `kind`, `version`, `executable`, `owner_id` and `everyone_level`.
   3. The ladder: `gate.targets(session, targets, "modify")`, as `edit` runs it (`backend.py:815`), now over locked rows. It classifies a missing, hidden or denied target and applies the owner floor.
   4. A directory among the locked rows is `wrong_kind`.
   5. One `UPDATE vfs_entries SET executable = :x, version = version + 1, updated_at = :now WHERE entry_id IN (...) RETURNING entry_id, version` for each membership chunk of the locked rows whose bit differs from `:x`. A row the lock found that the update does not return raises `StaleSnapshot`, and the call is tried again from its first statement, as a move's missed claim is (`topology.py:369-377`).
   - `tests/lint/allowlist.py`'s `PATH_STATEMENT_SIDES` gains `"modes.py": {"chmod_rows": ("live",)}` for the lock's test of `path`.
10. **The storage protocol gains a family of its own, `SupportsModes`, with one method:** `async def chmod(self, *, executable: bool, path: Path | None = None, observations: list[Observation] | None = None, authority: Authority | None = None) -> Result`.
    - `_FAMILY_OPS` (`protocol.py:784-792`) gains `(SupportsModes, MODE_OPS)`, and the mutation family's entry becomes `MUTATING_OPS - MODE_OPS`. A storage that writes files and keeps no bit is then still a full mutating storage and declares no `chmod`.
    - `SupportsModes` is exported from `vfs.storage` beside `SupportsMutation`.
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
    - A write that lands on a stored file, by any arm (a plain overwrite, one guarded by `if_vid`, an append, or an arbitration that lands on a rival's row), stores the stated value, or keeps the stored bit when the entry states none.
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
20. **Every wire field added is read with a default.** A `Stat` or an entry without `executable` decodes as `false`, as the wire reads a missing size as 0 (`wire.rs:195-198`).
21. **Lines beyond a module's count raise its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:30-36`) in the same commit, by ruling 74.** `chmod` is expected to add lines to `src/vfs/base.py`, `backend.py` and `writes.py`. The database statements of `chmod` live in `modes.py` and the shell's program in `modes.rs`, each a concern of its own, and not to meet a count.

## Cost

The reference deployment's multipliers, from AGENTS.md.

- **Per file write, about 1,050,000 a day.** No statement is added. An insert carries one more bind for each row: 27 in place of 26, so a page holds `32,700 // 27 = 1,211` rows in place of 1,257. A create of 10,000 files issues 9 inserts into `vfs_entries` in place of 8 (8 EXECUTED, 9 INFERRED from the same budget). A batch whose entries mix stated and unstated bits issues at most one more insert for each depth layer. An overwrite's update carries one more bind for each row in the statements it issues today: the probe's overwrite issued one. At 100 batches a night, the nightly cost is about 100 more insert statements in about 900, and nothing on the write's other tables.
- **Per verb call, about 150,000 a day.** No statement is added. A read, a `stat` and a listing fetch one more boolean column for each row they return.
- **Per index visit, about 11,000,000 a day.** Nothing. The bit is not indexed, the rebuild and the partial pass read no new column, and a `chmod` clears no index stamp (decision 8).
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
- **The action log and the policy step.** A `chmod` is one verb call, so it leaves one row and is one step, by those specs, with nothing added here.

## Tests

Each test is written first and seen failing. Counts and states, never a clock.

The model and the schema:

- `tests/models/test_rows.py::TestEntryRowDrift::test_nullability_matches_entry_optionality_for_resident_fields`, amended to read `ENTRY_UNSTATED_FIELDS`, and `::test_every_unstated_field_is_a_column_that_is_never_null`.
- `tests/models/test_rows.py::test_the_executable_column_is_a_boolean_that_is_never_null_and_defaults_false`: type, nullability, `default` and `server_default`.
- `tests/models/test_rows.py::test_the_schema_format_is_30`, replacing `test_the_schema_format_is_29` (`:222-224`); `tests/support/cursor_contract.py:150` reads 30.
- `tests/models/test_models.py::test_an_entry_states_no_bit_by_default`, `::test_a_directory_entry_refuses_a_set_bit_and_drops_a_cleared_one`, `::test_to_observation_projects_the_bit`, `::test_an_observation_of_a_directory_carries_no_bit`.

The vocabulary and the protocol:

- `tests/test_ops.py::test_chmod_is_a_mutation_at_contribute_and_no_developer_op`: `MODE_OPS <= MUTATING_OPS`, `VERB_RUNGS["chmod"] == Needs("contribute")`, `"chmod" not in DEVELOPER_OPS`.
- `tests/test_params.py::test_chmod_requires_a_boolean_executable` and `::test_write_refuses_executable_with_entries`.
- `tests/storage/test_protocol.py::test_mutation_family_is_exactly_the_write_gated_ops`, amended to `MUTATING_OPS - MODE_OPS`; `::test_mode_family_is_chmod_alone`; `::test_family_map_covers_the_whole_op_vocabulary`, whose `Everything` gains `chmod`; `::test_method_atomicity_names_every_mutating_seam_method_and_nothing_else` with `chmod`.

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
- The leak test, `test_a_caller_holding_list_is_shown_no_bit`: `ls` and `stat` rows for a caller at `list` do not carry `executable` in `populated`.
- `test_chmod_of_ten_thousand_files_is_one_lock_and_one_update`: statements counted by family.

Scale and races:

- `tests/base/test_write_at_scale.py::test_a_ten_thousand_entry_write_that_states_the_bit_issues_the_statements_the_formula_names`: the existing formula (`:96-128`) holds for a batch whose every entry states the bit, since it reads each insert's columns from the statement; `::test_a_mixed_batch_issues_at_most_one_more_insert_for_each_layer`.
- `tests/storage/database/test_races.py::test_a_create_that_lands_on_a_rival_keeps_the_rivals_bit_unless_it_states_one`, over `ENGINE_LEGS` with a rival made at the `write:before-apply` seam, in the shape of `test_a_rival_with_the_same_body_leaves_the_write_unchanged` (`:605`): a victim that states nothing leaves the rival's `True`; one that states `False` clears it.

The router:

- `tests/base/test_chmod.py::test_a_storage_without_the_mode_family_answers_chmod_unsupported`, `::test_a_write_that_states_the_bit_is_refused_where_chmod_is_not_declared_or_masked` (both `True` and `False`, before any storage call, counted), `::test_rows_from_such_a_storage_carry_no_bit`, `::test_chmod_beneath_the_meta_root_or_in_the_trash_is_invalid`, `::test_chmod_on_a_read_only_mount_is_refused`, `::test_the_sync_facade_and_both_sessions_serve_chmod`.
- `tests/results/test_render.py::test_chmod_renders_as_a_change_of_mode` and `::test_stat_shows_the_bit_by_default`.

The shell:

- `crates/vfs-shell/tests/chmod.rs`, over the reference host: a table of modes against the bit before and after, covering every octal and symbolic form of decision 17 (`755`, `644`, `0`, `5`, `4755`, `+x`, `-x`, `u+x`, `a-x`, `go+x`, `u=rw`, `a=rx`, `u=g`, `+X`, `u+x,g-w`, `-rwx`); each misuse text and status; `-f`; each option not served; a directory operand; one `Chmod` request for each operand, counted in the outcome's requests; `ls -lF` printing `file      a*`; `test -x` on a file with and without the bit and on a directory.
- Unit tests in `modes.rs` of the GNU computation for the forms above.
- Recorded corpus cases, `tests/shell/cases/programs/chmod/*.sh`, `tier: program`, recorded with `scripts/shell_record.py` in the pinned image (Docker must run), passing on both hosts: `plus-x-and-minus-x-turn-test-x-on-and-off`, `octal-modes-set-and-clear-the-user-bit`, `group-and-other-bits-leave-the-owner-unable-to-run`, `option-style-minus-x-is-a-mode`, `ls-classify-marks-an-executable`, `copy-and-move-keep-the-bit`, `overwrite-and-append-keep-the-bit`, `a-directory-operand-succeeds`, `missing-operand-and-invalid-mode` and `missing-file-with-and-without-f`, the last two with `stderr: exact`.
- Two deliberate differences, each with bash's record, the shell's `.shell.json` and a line in `tests/shell/deltas.txt`: `recursive-is-not-served` (`chmod -R +x d`), and `read-and-write-bits-change-nothing` (`echo hi > f; chmod 000 f; cat f`, which bash refuses and vfs prints, since rights decide reading).
- `tests/shell/test_host.py::test_chmod_is_one_verb_call_as_the_caller_for_each_operand`, `::test_a_chmod_of_a_directory_is_done`, `::test_a_refused_chmod_reads_as_its_unix_error`, `::test_stat_and_list_replies_carry_the_bit`; `::test_an_unknown_request_is_unsupported` names `chown`; `tests/base/test_mount_listing.py`'s pinned `entries` reply carries the bit.
- `tests/shell/test_engines.py::test_chmod_lands_on_each_engine`: on file SQLite and on Postgres, `chmod +x s.sh` and then `fs.stat` reports `executable=True`.

## Scope

In, as one pull request:

- `src/vfs/models/rows.py`, `src/vfs/models/entry.py`, `src/vfs/ops.py`, `src/vfs/params.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`, `src/vfs/offload.py`, `src/vfs/results/projection.py`, `src/vfs/results/render.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`.
- `src/vfs/storage/backends/database/`: `modes.py` (new), `backend.py`, `writes.py`, `staging.py`, `reads.py`, `topology.py`.
- `src/vfs/shell/host.py`.
- `crates/vfs-shell/src/machine/mod.rs`, `machine/test.rs`, `programs/mod.rs`, `programs/files.rs`, `programs/modes.rs` (new), `host/memory.rs`; `crates/vfs-shell-wasm/src/wire.rs`; `crates/vfs-core/src/shell_binding.rs`.
- `tests/lint/allowlist.py`, the tests above, and the pages below.

Out, and where each belongs:

- Running a script: the spec for `exec`.
- Read and write shown from rights, `ls -l`'s mode column and the rest of decision 2 of the draft: the second cut.
- The other columns of `ls -l` and the shell's `stat` program: the spec for the rest of the program table.
- A cross-mount copy carrying the bit: its own spec, which writes through `write` and so states the source's bit.
- The rewind's record of the bit: the rewind spec.

## What the docs must say

- `AsyncVirtualFileSystem.chmod`'s docstring: what the bit is and is not (a mark that a file is meant to be run, not a right), the rung, the refusals, `unchanged`, that the version moves and no version row is kept, and that a storage that keeps no bit refuses it. `VirtualFileSystem.chmod` and both sessions' methods say the same in their own words.
- `write`'s docstring gains a paragraph on `executable`: stated, unstated, a new file, the same body, and the refusal on a storage that keeps no bit. `copy`'s and `move`'s say the bit travels.
- `Entry`'s docstring names the field and what `None` means; `Observation`'s names it as a mirror.
- `documentation/reference/access-levels.md`: the `chmod` row (decision 7) and the owner paragraph, which gains "and change its executable bit".
- `documentation/reference/shell.md`: `chmod` among the programs, with its forms, what it refuses in words, and that read and write bits change nothing; `ls -F`'s `*`; `test -x`; and the difference for an option-style mode.
- `documentation/reference/glossary.md` and `glossary.json`: the term "Executable bit", "The one mode bit a file stores: set, the file may be run by naming it. Who may read or write a file is decided by grants, not by bits."
- The storage page or the Maintainers page that documents `SupportsMutation` documents `SupportsModes` beside it.

## Earlier decisions this changes

- **The draft's decisions 1 and 3, in part.** Decision 1 had `chmod +x` act "as an edit"; it is a verb of its own at the rung of an edit (decisions 6 and 7). Decision 1 had "a version keeps it, so `restore` brings it back"; a version row does not keep it, and `restore`, which brings back a deleted row, brings back its bit (decisions 14 and 15). Decision 3 stands as decision 17's rule.
- **The draft's decisions 2, 4, 5 and 6.** Decision 5 is the spec for `exec`'s, by its ruling 3. Decisions 2, 4 and 6 are the second cut's.
- **Roadmap §1.3, "no mode bits"** (`context/standards/roadmap.md:51`). It reads "no mode bits but `x`", as D66 recommends. The F4 criterion "`ls -l` prints ... never mode bits" (`roadmap.md:706`) is the second cut's to change. Neither line is edited here: `context/` takes no new work.
- **The spec that answers unavailable programs** (`agents/2026-11-25-the-shell-resolves-trav-explains-unavailable-programs-and-reports-a-busy-mount/spec.md:40`) lists `chmod` among names answered with a hint about grants. `chmod` is served, so that row loses it. That spec is not built.
- **The rewind spec** (`agents/2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md:675`) asks whether a version row keeps the bit and whether a write keeps it: no, and yes. It owes `executable_before: bool | None` beside `mime_before` in its decision 2's `Change`, a `chmod` reported as `written`, and a put-back that writes `executable=executable_before`.
- **The cross-mount copy spec** (`agents/2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md:248`) leaves whether the bit travels to this spec: it travels, since a same-mount copy carries it; its write states the source's bit.
- **The rest of the program table, decision 7 and its choice** (`agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md:49-51`, `:70`), which leaves "the column order of `ls -l`" to be settled with this draft: the `List` entry's first new column is `executable`, and the mode column's place is the second cut's.

## Not checked

- No code of this spec was written or run. The Postgres legs were not run by this spec.
- GNU `chmod`'s messages, its reading of `-x` as a mode and its diagnosis for an option-style mode are quoted from GNU coreutils' documented behaviour and not run in the pinned image; the corpus records made in the build check them.
- That `gate.targets` over rows already locked by the same transaction issues no statement that waits on them, on Postgres.
- The insert count of 9 for a create of 10,000 files after the column is added is arithmetic on the budget, not a run.
- The size of the column on 10,000,000 rows was not measured on either engine.
- How often callers call `chmod` is not measured.

## Choices to confirm

1. **The design: one stored bit, with read and write from rights** (D66). Taken, as the roadmap recommends; rulings 48, 52 and 59 already speak of "the executable bit". The other sides: a full stored mode, which nothing would enforce; no bit, with every readable file runnable.
2. **A file written with `#!` starts without the bit.** Taken, as on Linux and as D66 recommends.
3. **A new verb, `chmod`, rather than a write with no body or an edit.** Taken. A write needs a body (`writes.py:108`), and `Entry` fills an absent text body with `""` (`entry.py:253-254`), so a write cannot say "the bit and nothing else"; `edit` replaces text in a body. A new verb is additive, and a body-less write could still be added.
4. **A `chmod` adds one to the version.** Taken, so a vid names the bit with the body (decision 8). The other side leaves the version, which spares a guarded write a `conflict` after a `chmod` it did not see, and hides that `chmod` from the rewind.
5. **A directory given to the verb is `wrong_kind`, and one refused target refuses the mount's batch.** Taken, as `write` refuses a batch whole. The shell turns it into success for its operand. The other side reports a directory `unchanged` with a warning.
6. **An entry that states `False` on a storage that keeps no bit is refused, as `True` is.** Taken, for one rule. The other side accepts `False` there, which is true of every file it holds.
7. **`chmod -R` is not served.** Taken; additive.
8. **`if_vid` on `chmod` is not taken in 0.1.0.** Additive.

## One line

A file stores one executable bit, false by default; `chmod` sets and clears it at the rung of an edit, every verb that copies, moves, overwrites, deletes or restores the file keeps it on SQLite and Postgres, and `stat`, `ls -F` and `test -x` show it, while read and write stay the caller's rights.
