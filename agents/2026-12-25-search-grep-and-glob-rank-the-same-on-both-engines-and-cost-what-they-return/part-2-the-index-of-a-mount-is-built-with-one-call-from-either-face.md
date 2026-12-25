# The index of a mount is built with one call from either face

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding is answered in the text ([the review](reviews/part-2-spec-review.md)), and nothing is built. It is part 2 of [the plan](plan.md), whose decisions for part 2 it carries out and does not make again. It serves spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md) and has no story of its own in [the roadmap](../../context/standards/roadmap.md); the nearest is D3, whose criterion 5 put `install_extensions` on the file system. Its sources are [check.md](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md) (finding L7), [today.md](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/today.md) (row 16) and choice 4 of [grep reads a pattern as its matcher does](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md). It rests on no unbuilt work. READ marks a fact read in the named file, EXECUTED a fact run by a named probe, INFERRED a conclusion that was not run.

## The outcome wanted

```python
from vfs import Authority, Entry, SQLiteStorage, VirtualFileSystem

system = Authority.system()
fs = VirtualFileSystem(storage=SQLiteStorage(path="notes.db"))
fs.write([Entry(path="/a.md", content="refunds within thirty days\n")], authority=system)

built = fs.rebuild("/", authority=system)      # the whole index of the mount at "/"
assert built.success
fs.write(path="/b.md", content="refunds by post\n", authority=system)
fs.refresh("/", authority=system)              # only what changed since
```

- **One call builds the index of one mount**, on the async face with `await` and on the sync face without it. The answer is the pass's own `Maintenance`.
- **A caller who may change the mount may run its pass**, and the answer names no file that the caller may not read. The words of an embedding service or of a database driver, which may quote a file's text, reach the system actor alone in an answer.
- **A storage that keeps no index says so**: `vfs.unsupported`, and never a success.
- **A `search` over an index built under other lexical options still answers, and says that a match can be missing** and that `rebuild` mends it. Today it loses every row for a term and says nothing.

## Builds on

- `install_extensions(path, *, authority=None)`, the precedent for a method that runs work on one mount's storage (`src/vfs/base.py:1008`, `src/vfs/sync.py:311`).
- `SupportsRebuild`, the storage's two methods and their contract (`src/vfs/storage/protocol.py:1111`).
- `ask_rungs`, the one place a view asks a storage which level a caller holds at a list of paths (`src/vfs/views.py:127`).
- The two halves of the options hash, which let `grep` compare the gram half alone (`src/vfs/storage/backends/database/indexing.py:160`).

Nothing waits on another part. Part 9 waits on this one. Parts 3, 4 and 6 edit other pieces of `search.py`, `embed.py` and `lexical.py`; the later to land merges the earlier.

## Terms

- **Pass**: one run of `rebuild` or `refresh`.
- **Record**: one `ResultError` among a pass's `errors`, a warning or a failure.
- **Outside words**: text that vfs did not write, from an embedding service or a database driver.
- **Lexical options**: what decides the bytes of the word index: the BM25 constants, the tokenizer's version, the longest term, the block size and the codec (`options_fingerprint()`, `src/vfs/models/lexical.py:186`).
- **Chunk generation**: the version of the rule that splits a file into chunks (`chunk_generation()`, `src/vfs/models/chunking.py:202`).

## What the code does today

- Neither face has `rebuild` or `refresh`. `asyncio.run(storage.rebuild())` beside a sync face never returns on the in-memory store (EXECUTED by the plan's probe, [output](probes/plan_what_dev_does_today_output.md)). The same pass sent to the sync face's own loop returns (EXECUTED, [output](probes/part-2/what_a_pass_answers_when_it_may_not_run_or_is_overtaken_output.md)).
- `vfs rebuild` reaches into `fs.mounts()[0].storage` and calls the storage itself (READ, `src/vfs/cli.py:226-252`).
- `search` reads which index generations are live and never which options built them (READ, `src/vfs/storage/backends/database/search.py:431`).

EXECUTED by [what_a_passes_records_name_today](probes/part-2/what_a_passes_records_name_today.py) ([output](probes/part-2/what_a_passes_records_name_today_output.md)), with a mount at `/kb` and a folder `/kb/hr` that everyone holds `none` at:

| Record of the pass | What it gives away |
|---|---|
| A text the service refused | the path of the hidden file; the service's words, which quoted the text; and `data["paths"]` as `['/hr/pay.md']`, which is not the file's address on the face, since `with_mount` changes `path` alone |
| A repaired path segment | the hidden path; the entry id in the message and the data; the segment names `['hr']` |
| A repaired directory edge, a removed orphan | the entry id in the message and the data |
| A stored body the driver cannot decode | the pass fails, and the driver's text quotes the body: "Could not decode to UTF-8 column 'content' with text 'salary 90000…'" |
| A stored chunk the driver cannot decode, met by the embed step | no answer at all: `rebuild` raises `OperationalError`, whose text quotes the chunk |

EXECUTED by [where_outside_words_still_leave_a_pass](probes/part-2/where_outside_words_still_leave_a_pass.py) ([output](probes/part-2/where_outside_words_still_leave_a_pass_output.md)), four more roads by which outside words leave a pass:

- A first touch that fails inside the pass answers "First touch failed: file is not a database".
- A commit in doubt answers "rebuild failed at its commit: " and the driver's text, with no `data`.
- The reclaim of kept answers warns with the driver's text inside its message.
- A provider whose `estimate_tokens` raises makes `rebuild` raise, with the file's text in the exception. With more than one request in the page, it also leaves two coroutines that nothing awaits.

EXECUTED by [what_search_says_over_an_index_of_other_options](probes/part-2/what_search_says_over_an_index_of_other_options.py) on SQLite and Postgres ([output](probes/part-2/what_search_says_over_an_index_of_other_options_output.md)). The stored index was made to look like another tokenizer's: one term renamed, and the search half of its hash replaced. `search` then gave 0 rows where it had given 5, with no record of it. `refresh` refused and named `rebuild`. One `rebuild` brought the 5 rows back.

## The problem

A program on the sync face cannot build its index. A program on the async face must keep a storage object beside the file system to do it, and the storage's methods judge nobody. Putting the methods on a face adds callers who are not the system actor. For them the records as they stand are a leak. And after an upgrade that changes the tokenizer, `search` answers short and gives no reason to run the pass that mends it.

## Decisions

### 1. Both methods are one private helper that follows `install_extensions` step by step

`rebuild(path: str = "/", *, authority: Authority | None = None) -> Maintenance` and `refresh` with the same shape go on `AsyncVirtualFileSystem`, beside `install_extensions`. Each calls `_run_pass(verb, path, authority)`, which does this in order:

1. `normalize_mount_path(path, allow_root=True)`, then `require_mount`. A path with no mount, a path below a mount point, a path through `.vfs` and a closed file system raise `ValueError`.
2. `_require_mount_rights("rebuild the index of", mount_path, authority)`, or `"refresh the index of"`. A caller without `read_write` at the mount point raises `MountError`. No storage has been asked for a pass.
3. The mount is read again, and `require_judgement_stands` raises `ValueError` when it was replaced meanwhile.
4. A storage that is no `SupportsRebuild` is refused (decision 3).
5. The pass runs. The mount object of step 3 is used to the end, whatever the table holds by then.
6. The paths under a deeper mount are dropped (decision 7), the answer is put in the caller's view (decision 6), and `with_mount` gives it its mount (decision 8).

No mount lock is held at any step, so a pass of hours stops no `add_mount`. A `TransportError` from a wire storage becomes `backend_unavailable`, and a failed answer from a file system that closed meanwhile becomes `closed_error()`, both as `_call_storage` does (READ, `src/vfs/base.py:6864-6921`).

The sync face has the two twins through `_await`, as `install_extensions` has. `MANAGEMENT_METHODS` in `src/vfs/ops.py` gains both names. Its docstring already covers "a mount's storage".

### 2. A storage's refusal is an answer, and nothing is tried again

A rival pass answers `vfs.conflict`, retryable. A `refresh` with no published index answers `vfs.unavailable`, "run rebuild". A pass that a `close()` overtook answers `backend_unavailable` (all EXECUTED, [output](probes/part-2/what_a_pass_answers_when_it_may_not_run_or_is_overtaken_output.md)). Each comes back in the `Maintenance` with `source` naming the mount. The face does not wait for a rival, because a pass can last hours and the caller knows its schedule.

### 3. A storage that keeps no index is `unsupported`

The answer is `refused(verb, classified(ErrorKind.unsupported, ROOT, detail="the storage of this mount keeps no index"))`, given its mount. `install_extensions` succeeds with nothing done in this case. A pass must not: a program that reads success believes that its files are indexed.

### 4. `permissions`, a read-only mount and `deny_ops` do not stop a pass

The reason is that of `install_extensions`: the pass changes derived tables and no live file. A read-only mount still needs an index. One effect is stated in the docstring, since it is not derived: a completed `rebuild` also removes deleted files whose `trash_days` have passed, as the system actor, as every rebuild does today (READ, `backend.py:1965-2008`). The caller chooses when that runs and not what it removes. `refresh` removes nothing.

### 5. The names are the host's

They are no MCP tools and no methods of a session. They leave no row in the call log, as `install_extensions` leaves none. In the shell both names join `DEVELOPER_VERBS` (`src/vfs/shell/unavailable.py:20`), so a line that types `rebuild` ends 127 with the hint that it is a developer's verb. The reason is that `grep` already tells an agent "run rebuild", and the agent then types it.

### 6. A face gives a caller who is not the system actor the records with four things taken out

The storage's own methods answer everything, and so does a face for the system actor. For any other caller `for_caller` in a new module, `src/vfs/index_passes.py`, returns a new `Maintenance`:

```python
SYSTEM_ONLY: Final = frozenset({"words", "entry_id", "missing", "excess"})

async def for_caller(answer: Maintenance, mount: Mount, who: Authority) -> Maintenance: ...
```

- **The caller judged** is `caller_for(authority, self._default_authority, op=verb)`, the one that step 2 of decision 1 judges, so a file system whose default is the system actor gets the whole answer.
- **Paths.** The paths a record names are its `path`, its `data["vfs.target"]`, and `data["paths"]` where that is a list. All distinct ones of the answer go in one `ask_rungs` question to the mount's own storage, in that storage's coordinates, before `with_mount`. A path is kept when its rung is at least `VERB_RUNGS["read"].primary`. Where no record names a path, nothing is asked. Each path is judged at `address_of(path).stored` (`src/vfs/paths.py:1110`), since `rungs_at` does not read a trash address as the file's own place: it answered `read_write` for `/.vfs/trash/hr/pay.md` where `/hr/pay.md` is `none` (EXECUTED, [output](probes/part-2/where_outside_words_still_leave_a_pass_output.md)). A file deleted before or during the pass is named by the live path it had, as the storage names it today.
- **A hidden `path`** becomes the first kept path of `data["paths"]`, or `None`. A hidden target is dropped from `data`. `data["paths"]` keeps its order and may be `[]`, which a storage also answers today when the refused files are gone.
- **The keys of `SYSTEM_ONLY` are dropped** from every record, readable or not. An entry id is an internal name, and `missing` and `excess` hold pieces of paths, a former hidden name among them.
- **Counts and reports stay the mount's.** Nothing says that a path was left out.
- **Where the question fails, every path is taken as hidden.** This covers an error answer and a storage that keeps grants but has no `rungs_at`. The pass did run, so its answer is still given.

The question is about rights at a path alone. A file that its creator may read only as its owner counts as hidden. That errs on the safe side and costs no read of the file's row.

The module goes in `LAYERS` (`tests/lint/test_code_shape.py:74`) on the rung of `vfs.caller_rights`, above `vfs.views`.

### 7. A path under a deeper mount is left out for every caller

With mounts at `/` and `/kb`, the root storage may hold a covered `/kb/x.md`. On the face that address is another storage's file, so a record that gave it would be wrong and not only a leak. `_run_pass` drops the paths for which `MountListing.covering_local` answers a mount, the system actor's included, and before the question of rights. The storage's own `rebuild` still names them. The table read is the one that stands when the pass ends. Where it is empty, because the file system closed meanwhile, a successful answer names no path, for the system actor too: every path is dropped, since which of them a deeper mount covered can no longer be read.

### 8. `Maintenance` gives `data["paths"]` its mount

`Maintenance.with_mount` and `without_mount` override the envelope's, and change each string of a list under `data["paths"]` by the rule used for `path` (`rebase_face_path`, `unrebase_face_path`). One whose full form would pass `MAX_PATH_LENGTH` is dropped. The override is on `Maintenance` and not on `ResultError`, because a policy's refusal uses the key `paths` for a number.

### 9. What a pass's record may hold is a contract on its producer

The filter of decision 6 can only remove what it can find. So the docstring of `SupportsRebuild` gains this rule, and the producers of the table are changed to keep it:

- **A file is named only by `path`, `data["vfs.target"]`, `data["paths"]` or `data["entry_id"]`, and never in the message.**
- **Outside words stand only in `data["words"]`, and never in the message.** The message keeps the exception's type name, which vfs chose or the library declares.

| Producer | Change |
|---|---|
| `segments.py:267` and `:281`, `edges.py:652` | the message says "an entry" in place of the id |
| `retention.py:210` | the same; `destroy` shares this record, so its message changes too |
| the refused chunks, `maintenance.py:937` | the message ends with `InputRefusedError`; its text goes to `words` |
| the stopped embedding, `maintenance.py:951` | "embedding stopped after 1 answered requests: RuntimeError"; the text goes to `words` |
| the reclaim of kept answers, `replays.py:438` | the warning copies `data["words"]` of the record it quotes, where there are any |
| a refused landing, `maintenance.py:571` | the stored `render_detail` takes each message and, where there are any, its words after it in brackets, as `message (words)`, so it still names the engine's reason; no record of the pass carries it |
| a driver's failure in a pass | decision 10 |

`report.refusal` and `report.stopped_by` (`embed.py:538`, `maintenance.py:914`) each become a small `NamedTuple` of the type name and the text.

**The words go to the system actor alone.** The plan ties a provider's words to the record's unreadable path. That tie does not hold. The words kept are those of the first refusal of the whole pass, and the refusal may be of a batch of many files (READ, `embed.py:487-503`, `:538`). The list of paths stops at 4,096. A stopped embedding names no path at all. So a record whose every path is readable can still quote a hidden file.

### 10. A driver's failure in a pass is an answer, with the driver's text in `words`

- `EngineCore.classify_failure` (`core.py:241`) gains `words_apart: bool = False`. When true, the detail ends with the driver error's type name, and its text goes to `data["words"]` beside `vfs.engine_error`. Every other verb passes nothing and answers as today.
- **This holds in every branch.** For a commit in doubt the type name and the text are those of `driver_origin` of the exception's cause, or of the `CommitInDoubt` itself where it has none, and the record gains `data["words"]`. A `StaleSnapshot` and a `StorageClosed` hold vfs's own words, which stay in the message. Those a pass can raise hold counts, epochs and table names (READ, `indexing.py:489`, `:571`, `:609`, `retention.py:202`, `trash.py:1669`, `:1680`, `core.py:236`).
- `EngineHost.ensure_ready` (`engine.py:329`) gains the same keyword and hands it to each `classify_failure` it calls, so a first touch that fails inside a pass keeps the rule. A pass can be the first call its own storage gets, since for a mount below the root the storage above judges the rights. `first_touch_refusal` carries no driver's text (READ, `schemas.py:156`) and is unchanged.
- `_execute_as`, `_execute_maintenance`, `_execute_leased` and `_mutate` gain the same keyword, and hand it to `ensure_ready` and to `classify_failure`. `_maintenance()` binds it true, with `partial`, for the three runners it gives the pass, and `_run_rebuild_retention` passes it on both of its calls, the reclaim of kept answers included. `_rows` gains nothing, since it classifies nothing. `set_posture` and `destroy`, which share a runner, pass nothing and are unchanged.
- `DatabaseStorage.rebuild` and `refresh` catch `StaleSnapshot`, `CommitInDoubt`, `SQLAlchemyError` and `OSError` around the whole pass, and answer `refused(verb, classify_failure(..., words_apart=True), answer=Maintenance)`. Each method keeps its `MaintenanceContext` in a local made before the `try`, because part 9 appends that context's record of damaged files to the refusal. Today the embed step's reads let a driver's exception out raw (EXECUTED, the last row of the table above). The lease is given back first: `_held_index_lease` releases it in a `finally` inside the call, through a runner that answers these four kinds of failure and does not raise them (READ, `maintenance.py:328-347`; a test below holds it). One failure is outside the catch and is still raised: a connection that the server refuses with the driver's own unwrapped error (Scope, Out).
- **What a provider raises while it counts tokens ends the page as its failure**, as what `embed_documents` raises does. `embed_page` runs `truncated_for` for every row, and `list(token_batched(pending, provider))`, inside one `try` whose `except Exception as exc` returns `Embedding(vectors, exc)`; the vectors lent from `known` still land. The batches are made a list before the first request, so a count that fails late leaves no coroutine unawaited and no request sent. The step then stops with the warning of a stopped embedding, the type name in the message and the text in `words`. A text that the provider can never count stops the step at its page on every pass, where today it makes every pass raise.

Without this, decision 6 would leave the largest leak open: the driver's text is where a whole body was quoted. Part 9 will make a damaged body a warning in place of a failure. The rule stays needed for every other driver text.

### 11. The command calls the new method

`_run_rebuild_async` calls `fs.rebuild("/", authority=Authority.system())` or `fs.refresh`. An answer whose failure is `vfs.unsupported` from a storage with no index prints "root storage backend does not support rebuild" and exits `EX_CONFIG`, as today. The check stays `isinstance(root_storage, SupportsRebuild)` before the call, since an engine's own failure can also be `unsupported`. A line on stderr is `kind: message`, and ` (words)` after it where `data` holds them, so an operator loses nothing.

### 12. The search half of the options hash becomes two quarters

`search_options_digest()` returns `lexical_options_digest() + chunk_generation_digest()`, each the first 16 hex digits of a sha256 of its own facts. `OPTIONS_QUARTER = 16` is declared beside `OPTIONS_HALF`. Digits 33 to 48 of the stored hash then say which lexical options built an index, and 49 to 64 which splitter. The column stays 64 characters, `INDEX_FORMAT_VERSION` stays 4, and no table changes.

- Sixteen digits are 64 bits, the width of the fold table's own digest. Two options that differ and share them is no practical event.
- **Every stored hash changes once.** After this part lands, an index built before it answers a `search` with the warning, refuses a `refresh`, and is mended by one `rebuild`. `grep` reads the gram half, which does not change. The project is before its release, so this is a cost and no break.
- A new column would change the schema and force the store to be made again. It was not taken.

`ANY_DRIFT`, the words of a refused `refresh`, becomes "a format, gram-option, lexical-option or chunk-generation change", since it leaves out the lexical options today.

### 13. `search` reads the flag in the statement it already sends

`LiveGenerations` and `live_generations` move from `grep.py:197-222` to `indexing.py`, beside `live_set`. The function gains one argument that says which digits are compared: `digits: Literal["gram", "lexical"]`. `grep.py` imports them and passes `digits` by position, since the test that replaces `grep_module.live_generations` takes positional arguments alone (READ, `test_grep.py:2151`). `search_rows` calls it in place of `live_set`. EXECUTED with a prototype on both engines: 9 statements before and after on SQLite, 8 and 8 on Postgres; the flag is 1 for the running code, 1 after a new chunk generation, and 0 after a new tokenizer version.

A generation counts as current when its format version and its lexical digits are those of the running code. The format version is included because a change to the lexical tables bumps it.

### 14. One warning, and never a refusal

Where an index is published and any live generation is not current, `search` adds:

```python
classified(
    ErrorKind.unavailable,
    severity=Severity.warning,
    detail="the published index was built under other index options (a format or lexical-option change), "
    "so a match can be missing; run rebuild",
    data={"leg": "lexical", "reason": "stale_index"},
)
```

- It stands after the call's own notes and before the signals' records. It is not retryable, since only a `rebuild` clears it. It is added when the answer holds rows too, because the lost row is the one that is not there.
- It says nothing of files or counts, so every caller gets the same words. Over several mounts, each mount with such an index adds its own, told apart by `source`.
- With no published index nothing is added. A query with no term is refused before the index is read, as today.
- **A change of the chunk generation alone adds nothing.** No result is lost by it, and `search` must rank through the rebuild that follows (choice 4 of the grep spec). `TestVanishedChunks::test_grep_and_search_stay_whole_through_a_generation_bump` stands as it is.
- Files written since the last pass are not affected. Their stored words carry a tag of their own, with the tokenizer's version in it (READ, `src/vfs/models/fresh.py:133-139`).

`grep` refuses in the same case because an old gram fold makes it leave out a file that matches exactly. A ranked answer is a best effort already, and a refusal would take `search` away for the hours of a rebuild.

## Cost

| Work | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The flag in `search` | per verb call | 0 statements more; one `CASE` a live generation, at most about 100 between two daily rebuilds | the live set, as today |
| The question of rights after a pass | per pass, about 100 a day | one read session: 3 statements on SQLite and 2 on Postgres, for 1, 100 and 4,096 paths alike (EXECUTED); none for the system actor or where no path is named | chunks of the membership budget, 32,668 keys, inside `rungs_at` |
| The one rebuild after landing | once a store | the daily rebuild, done on the day of the upgrade | none new |

The batches of one embed page are held as a list of references to rows already in memory, at most `EMBED_PAGE_ROWS`, 4,096. The refused-chunk record names at most 4,096 paths. The drift records are one an entry that drifted, as today, so a badly damaged store makes a long answer. The question over them is chunked and holds no lock.

**Locks.** No lock is added, and none is held by the face while the pass runs. The pass keeps the lease and the transactions it has. The question of rights is a plain read after the pass has ended.

## Tests

Each is written first and seen failing. The first group uses a new double in `tests/support/base_doubles.py`, `IndexingStorage`, a `BindableStorage` with `rebuild` and `refresh` that count their calls and answer a set `Maintenance`.

**`tests/base/test_index_passes.py`**, new:

- `test_a_pass_runs_on_the_mount_at_the_path_and_on_no_other[rebuild]`, `[refresh]`: calls counted on two mounts; no argument means `/`.
- `test_a_storage_without_an_index_is_unsupported`: kind, `source`, `success is False`.
- `test_a_caller_without_read_write_at_the_mount_point_raises_and_runs_nothing`: `MountError`, 0 calls; the same for a caller with no name.
- `test_a_path_that_is_no_mount_point_raises_and_runs_nothing[...]`, and the closed file system.
- `test_a_mount_replaced_while_the_rights_are_judged_raises`.
- `test_a_mask_and_a_read_only_mount_do_not_stop_a_pass`.
- `test_a_mount_is_added_while_a_pass_runs`: the double waits on an event, and `add_mount` returns before it is set.
- `test_a_dead_transport_and_a_close_are_answers`.
- `test_a_pass_names_no_file_the_caller_may_not_read`, the leak test, on SQLite, and on Postgres with `@pytest.mark.postgres` through `server_storage`. A mount at `/kb` holds a refused text and a drifted segment beneath a folder posed `none`, and one refused text beside it, with a service that quotes its input. The caller holds `read_write` at `/kb`. The dumped answer holds none of: the hidden path, its folder's name, the text, an entry id. It holds `/kb/open.md`, and `refused` is 2. The system actor's answer holds all of them.
- `test_a_drivers_text_reaches_the_system_actor_alone[damaged_body]`, `[commit_in_doubt]`, `[first_touch]`, `[reclaim]`: the four roads of the probes, each on a mount below the root and for both callers. The caller's dumped answer holds the driver error's type name and not its text; the system actor's holds the text in `words` and not in the message. In `[first_touch]` the pass is the first call its storage gets. Part 9 turns a damaged body into a warning, so the case `[damaged_body]` becomes `[damaged_chunk]` when part 9 lands: the bytes are planted in `vfs_chunks.content` of a file whose `encoded` is set to 0.
- `test_a_trash_address_is_judged_at_the_files_own_place`: a record of the double names `/.vfs/trash/hr/pay.md` beneath a folder posed `none`, and the caller's answer does not.
- `test_a_pass_that_ends_after_a_close_names_no_path`: a successful answer of the double, for the system actor too.
- `test_a_default_authority_that_is_the_system_actor_gets_the_whole_answer`: no authority named, and `words` is present.
- `test_no_question_is_asked_where_no_record_names_a_path`, and `test_many_paths_are_one_question`: `rungs_at` calls counted 0 and 1.
- `test_a_question_that_fails_hides_every_path_and_keeps_the_answer[error]`, `[no_rungs_at]`.
- `test_a_path_beneath_a_deeper_mount_is_left_out_for_every_caller`.

**`tests/results/test_maintenance.py`**: `data["paths"]` takes and loses its mount, a round trip is equal, a path too long is dropped, and an integer under `paths` is left alone.

**`tests/storage/database/test_indexing.py`**: a lexical option moves digits 33 to 48 alone, and a chunk generation digits 49 to 64 alone. The two landed tests at 2224 and 2245 hold as written.

**`tests/storage/database/test_search.py`**, class `TestIndexOptions`: a new tokenizer version gives the rows and one `stale_index` warning; a new format version the same; a new chunk generation gives none; no published index gives none; the warning goes after one `rebuild`; the statements are as many as before. The first runs on Postgres too, through `server_storage` with `@pytest.mark.postgres`.

**`tests/storage/database/test_embed.py`, `test_segments.py`, `test_edges.py`, `test_trash.py`**: no message of a pass holds an entry id or outside words; `data["words"]` holds the service's text; a chunk the driver cannot decode is an answer, after which a second pass can claim the lease. `test_embed.py` gains `test_an_estimator_that_raises_stops_the_step_and_is_an_answer`: with more texts than one request takes, the message ends with the type name, `words` holds the text, no request was sent, and no coroutine is left unawaited. `test_render.py` gains `test_a_landing_the_driver_refuses_keeps_the_drivers_words_in_the_stored_detail`.

**`tests/test_sync.py`**: `MANAGEMENT_CALLS` gains both names, which gives the parity and loop tests; and `test_the_sync_face_builds_the_index_of_an_in_memory_store`.

**`tests/test_cli.py`**: the words are printed after the message.

Landed tests that must change:

| Test | Why |
|---|---|
| `test_embed.py` `test_a_provider_failure_stops_the_step_and_the_next_run_resumes` | asserts the service's text in the message, and `data` equal to the provider alone |
| `test_indexing.py`, the doubles `labelled`, `writes_between_slices`, `stalled_write` and `landing`; `test_statistics.py`, the double `spied` | each takes `**kwargs` and hands it on where it calls the real runner, since a pass now calls its runners with `words_apart` |
| `tests/support/storage_contract.py:4009` and `tests/base/test_mounts.py:975`, the two doubles `overtaken` of `ensure_ready` | each takes `**kwargs` and hands it on, since the runners now call `ensure_ready` with `words_apart` |
| `test_refresh.py`, the constant `DRIFT` at line 65 | the words of `ANY_DRIFT` |
| `test_sync.py` `test_the_management_allowlist_is_owned_by_ops` | the list |
| `tests/shell/test_developer_verbs.py`, its tuple | two names |
| `tests/results/test_answers.py`, `_UNROUTED` | its comment only; the names stay unrouted |

## Scope

**In.**

- `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/ops.py`, `src/vfs/cli.py`, `src/vfs/shell/unavailable.py`: the two methods, the command and the names.
- `src/vfs/index_passes.py`, new, and its line in `LAYERS`.
- `src/vfs/results/maintenance.py`: the two overrides.
- `src/vfs/storage/protocol.py`: the docstring of `SupportsRebuild`.
- `src/vfs/storage/backends/database/`: `indexing.py` (the digests, `live_generations`), `grep.py` (the move), `search.py` (the call and the warning), `backend.py`, `core.py` and `engine.py` (decision 10), `embed.py` (decision 10 and its record), and the record lines of `maintenance.py`, `segments.py`, `edges.py`, `retention.py` and `replays.py`.
- The tests above and the pages below.

**Out.**

- Which records the embed step makes, and that a slow service ends with every file embedded: part 3. This part changes in `embed_page` only where tokens are counted. That one text a provider cannot count stops the texts after it is part 3's to change, if it is to change.
- How a damaged body is read, and the warning for it: part 9. Its record keeps the contract of decision 9 and goes through the same filter.
- The lease, a cancelled pass and the transactions of a pass: part 5 of [the other half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md).
- A call that builds every mount, and a pass that runs itself on a schedule. Either can be added over this one.
- The driver's text in the refusals of other verbs. The `MountError` of step 2 of decision 1 is one: it carries what the question of rights was answered, as `install_extensions` does today.
- A connection that the server refuses with the driver's own unwrapped error, at first touch or at any later point of a pass. It is raised unchanged, as for every verb today, unless first touch meets it as a refused privilege (READ, `engine.py:349-353`). A pass that already holds the lease then leaves it held until its five minutes pass (EXECUTED by [what_a_connection_refused_mid_pass_does](probes/part-2/what_a_connection_refused_mid_pass_does.py), [output](probes/part-2/what_a_connection_refused_mid_pass_does_output.md); READ, `INDEX_LEASE_TTL_MS`, `maintenance.py:106`). Its text speaks of the connection and quotes no file (INFERRED for the refusals that were not run). Part 3 of [the other half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) makes it a `SQLAlchemyError`, which the catch of decision 10 then answers. Whichever of the two lands second gives the new branch of `classify_failure` the keyword `words_apart`.

## What the docs must say

- `documentation/reference/python-api/results.md`: `rebuild` and `refresh` are methods of a storage and of both faces; what a caller who is not the system does not see; the key `words`; the shape of `stale_index`. `documentation/reference/glossary.md` and its table follow.
- `documentation/reference/access-levels.md`: `rebuild` and `refresh` join the row of calls that need `read_write` at the mount's path.
- `documentation/reference/call-log.md:479` and `documentation/reference/shell.md:334`: the two names in their lists.
- `documentation/how-to/take-vfs-to-production.md`, step 9: `fs.rebuild("/", authority=system)` for each mount; after an upgrade that changes the index's options, this release among them, run `fs.rebuild` once for each mount: until then `search` answers with a warning and `refresh` is refused.
- `documentation/tutorials/keep-your-files-in-a-database.md`: a short step that builds the index with `fs.rebuild` and then searches, since no tutorial names either call.
- `examples/search_walkthrough.ipynb`: the calls on the file system in place of the storage. Where part 7 of [the release plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) has landed, that is one line: section 2 calls `fs.rebuild` in place of `storage.rebuild`.
- The docstrings of the two methods: the rights, what is raised (a refused connection among them) and what is answered, the removal of expired deleted files, and that a mount's policy does not stop a pass.

## Earlier decisions this reverses

- Choice 4 of [the grep spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), "`search` is left as it is", only as far as a warning for the lexical options. That `search` keeps ranking through a rebuild stands.
- The sentence of `results.md` that `rebuild` and `refresh` are "no verbs of the file system" and methods of a storage alone.

## Not checked

- No code of this part was built. The prototype covered the flag of decision 13 alone.
- The older tokenizer was stood in for by a renamed term, since the tokenizer is compiled. A real change of tokenizer was not run.
- What each embedding library puts in its refusal was not read. The quoting service of the probe is a double.
- A pass cancelled from the sync face by an interrupt was not run. It ends as a cancelled `storage.rebuild()` ends today.
- Postgres's own texts were not made to quote a row. That they can, in the `DETAIL` of an error, is INFERRED.
- The commit in doubt was raised by a stand-in for the commit, and the reclaim's failure by a statement on a table that does not exist. The four roads were run on SQLite alone; the code that words them is shared by both engines (READ).
- The order in which part 3 of the other half, which also edits `core.py`, lands beside decision 10. Scope, Out, says what the second of the two does.
- The connection refused in the middle of a pass was stood in for by asyncpg's own exceptions, raised in place of its connect. No server was made to refuse one, and psycopg was not run.

## Choices to confirm

1. **One mount, and `read_write` there** (the plan's choice 6). Others: every mount in one call; the system actor alone. Side taken: as `install_extensions`.
2. **Outside words go to the system actor alone.** The other side is the plan's sentence, which drops them only beside a hidden path. It leaves the cases of decision 9 open. The cost of the side taken is that a mount's administrator sees `RateLimitedError` and not the service's sentence.
3. **The words leave the message for `data["words"]`**, for the storage's own callers too. The other side keeps the message and cuts it for a caller, which rests on finding one text inside another.
4. **`search` warns and does not refuse.** The other side refuses as `grep` does, and gives no search during the first rebuild after such an upgrade.
5. **The hash is split, at the price of one rebuild a store.** The other side is a column of its own, which changes the schema.
6. **A mount's mask and read-only map do not stop a pass**, though a completed `rebuild` removes expired deleted files there. The other side stops `rebuild` on a read-only mount, whose index then grows old.

## One line

`fs.rebuild(path)` and `fs.refresh(path)` run one mount's pass from both faces, tell a caller only of files that caller may read, and `search` says when the index was built by other rules.
