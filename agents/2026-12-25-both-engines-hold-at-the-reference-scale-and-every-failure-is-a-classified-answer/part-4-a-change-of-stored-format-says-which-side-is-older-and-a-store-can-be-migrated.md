# A change of stored format says which side is older, and a store can be migrated

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-4-spec-review.md) is answered in the text. Nothing is built. It is part 4 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves story D2 of [the roadmap](../../context/standards/roadmap.md), gate b. It is converted from that story, which has no directory of its own, and from [the format number and its digest](../2026-12-06-the-schema-format-number-is-pinned-to-the-tables-it-names/spec.md). It rests on part 2, which adds the kinds `vfs.unavailable.corrupt` and `vfs.unavailable.deployment`.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. The seven probes are [what a store of another format answers](probes/part-4/what_a_store_of_another_format_answers_today_output.md) (the answers probe), [what a digest of the tables sees](probes/part-4/what_a_digest_of_the_tables_sees_output.md) (the digest probe), [what a step run under first touch's lock does](probes/part-4/what_a_step_run_under_the_first_touch_lock_does_output.md) (the step probe), [what a first touch sends](probes/part-4/what_a_first_touch_sends_and_what_a_rowless_store_keeps_output.md) (the first-touch probe), [what a count of names refuses](probes/part-4/what_the_count_of_names_refuses_output.md) (the count probe), [what the kept statements of a format make again](probes/part-4/what_the_kept_statements_of_a_format_rebuild_output.md) (the kept-format probe) and [what the comparison of two stores names](probes/part-4/what_the_comparison_of_two_stores_names_output.md) (the comparison probe). Postgres is 16.16 in each.

## The outcome wanted

- **A host that opens a store of another format is told which side is older.** A program reads it at `data["direction"]`, and a person reads what to do in the message.
- **A host whose store is older by registered steps brings it forward with one call**, on the async face or the sync one, and keeps its files.
- **A damaged store says that it is damaged.** It is not served, and its remedy is not the one for a mismatch.
- **A change of the tables that forgets the format number fails a test**, and two branches that take the same number for different tables meet a git conflict.
- **After 0.1.0, a bump of the number with no step fails a test, and so does a step that leads to other tables than a new store has.**

```python
from vfs import Authority, PostgresStorage, VirtualFileSystem

system = Authority.system()
fs = VirtualFileSystem(storage=PostgresStorage(url=url, schema="vfs"))

fs.read("/a.md").errors[0].data    # {"found": 46, "expected": 47, "direction": "store_older"}
fs.migrate("/", authority=system)  # one transaction for each step
fs.read("/a.md").success           # True
```

The numbers of the example are invented. No step is registered by this part.

## Builds on

- **Part 2 of [the plan](plan.md), specified in the plan and not built.** It adds `ErrorKind.corrupt` and `ErrorKind.deployment`, both of class `never`. It moves the inconsistent store (`engine.py:729`) and `meta_row_missing` (`retention.py:106`) to `corrupt`, a refused privilege at first touch to `deployment`, and the wrong text encoding to `deployment`, which keeps `found` and `expected`. So `vfs.unavailable.schema` is left with format numbers alone. The names are the plan's, "What each part owns".
- **First touch, built**: `EngineHost.ensure_ready`, `_first_touch` and `_provisioning_pass` (`src/vfs/storage/backends/database/engine.py`), and `serialization_point` (`core.py`).
- **`install_extensions(path)`, built**: the precedent for a developer's act on one mount (`src/vfs/base.py:1008` to `:1028`), with `SupportsInstallExtensions` (`src/vfs/storage/protocol.py:1177`).

The build order is part 2, then this part. Part 3 lands after it and edits the same exception handlers; decision 13 gives it one place to edit. Part 10 changes a table and waits for this part.

## Terms

The plan's terms hold. This part adds six.

- **Format number**: `SCHEMA_FORMAT_VERSION`, the integer first touch writes to the one row of `vfs_meta`. The kernel store has its own, `KERNEL_FORMAT_VERSION`.
- **Meta row**: the one row of `vfs_meta`.
- **Step**: a `Migration`, the statements that turn a store of one format into the next.
- **Path**: the steps that lead from a store's number to this build's, with none missing.
- **Kept format**: a file that holds the statements which made a store of one format, so that a test can make such a store again (decision 24).
- **Committed format**: the format number the first release ships. A store of it, or of any later one, is never stranded.

## What the code does today

First touch compares numbers and nothing else (READ, `engine.py:706` to `:715`). EXECUTED, by the answers probe, on SQLite:

| What the meta table holds | First touch answers |
|---|---|
| 46, or 44, where the build keeps 45 | `vfs.unavailable.schema`, "re-provision the mount", for both |
| `'abc'`, `45.5`, a blob, 0 or -1 | the same kind and words |
| `'45'` as text | served, since the column turns it into the number 45 |
| a null number, in a table made again without its constraints | **served** |
| two rows, in such a table | `vfs.unavailable`, **retryable**, "Multiple rows were found when one or none was required" |
| no row, with the rows of the other tables there | `vfs.unavailable`, not retryable, "inconsistently provisioned" |
| no row, with the other single rows and the root gone, and one file left | **served** |

The last case is worse than a refusal. EXECUTED, by the first-touch probe: the store is given a new identity and a new root, the old file is still read by its path, and it is missing from the listing of `/`.

- READ: the refusal's hint is "upgrade or re-provision it" (`src/vfs/result_errors.py:369` to `:374`). For a store that is newer, to re-provision is to destroy good data for nothing.
- READ: no code moves a store from one number to the next.
- EXECUTED: where the root's store is older, a named caller and a caller with no name are both refused by `install_extensions("/")`, because the store that would judge them is the older one. The system actor is not asked about. `add_mount` on such a root is refused, even for the system actor. A mounted store that is older is mounted without a question, and its first verb is refused.
- READ: the kernel store refuses another format in one place, `_format_refusal` (`src/vfs/kernel_store/store.py:1031` to `:1043`), and tells the host to drop its tables whichever side is older.
- READ: the tests that name the number compare it with a literal (`tests/models/test_rows.py:278`, `tests/support/cursor_contract.py:154`, `tests/storage/database/test_versions.py:303`). Two branches that each write 46 change those lines alike, and git merges them.
- READ: the branch of pull request 140, `origin/perf/arch-3-path-ordered-search`, holds the number 45 (`rows.py:166`), which `dev` holds for other tables. The case the source foresaw is on an open branch today.

The decision record the roadmap calls ADR 020 is not a page of the project any more. READ: `context/decisions/` does not exist, and the one copy of the record is test data, `tests/fixtures/ranking/vfs_native/corpus/context/decisions/020-schema-format-version-policy.md`. It is left as it is. Decisions 22 and 23 put its rules, as they now stand, on two pages.

## The problem

Every change of a table strands every store today. Before a release that costs nothing. After 0.1.0 it costs a deployment its files: at the reference deployment that is 10,000,000 files and 3 to 7 TB of bodies to write again. The refusal also gives one advice for two opposite cases, and in one of them the advice destroys data.

## Decisions

### The number and what it names

1. **`models/rows.py` holds `SCHEMA_FORMAT_DIGEST: Final`, a string, on the line after `SCHEMA_FORMAT_VERSION`, and `models/kernel_rows.py` holds `KERNEL_FORMAT_DIGEST: Final` on the line after `KERNEL_FORMAT_VERSION`.** No line stands between a number and its digest. Reason: git reports a conflict when two branches change one line differently. Two branches that change the tables differently write different digests, so the second to merge meets a conflict at the number and takes the next. The kernel's docstring moves below the digest and says what both are.
2. **A digest is the first 16 hexadecimal characters of the SHA-256 of every statement `create_all` sends, on both engines.** It is made so:
    - The families are, for a mount, `build_vfs_tables()` and then `build_vfs_tables(native_embedding=NativeEmbeddingConfig(dimension=8))`. For the kernel, `build_kernel_tables()` alone.
    - For each family in that order, and for `sqlite://` and then `postgresql://`, the statements are taken with `sqlalchemy.create_mock_engine(url, executor)` and `metadata.create_all(engine, checkfirst=False)`. The executor compiles each element with the engine's dialect.
    - The statements of one family on one engine are **sorted** as text. All are joined with a newline and hashed as UTF-8.

    This departs from the source in three ways, each EXECUTED by the digest probe. The source compiled `CreateTable` and `CreateIndex` alone. That misses four things Postgres is sent by listeners: the range type, two storage settings and the vector index. A mock engine sends them, needs no server and imports no driver. The source left the native vector column out as untried; it compiles. The source relied on the order of the metadata. SQLAlchemy keeps a table's indexes in a set, so twelve families built one after another gave twelve digests unsorted and one digest sorted.

    By this rule the mount's digest at `0b0dbfda` is `05e169209ecc6c84` and the kernel's is `129e741dce8342c3`. The build computes both again on its own tree.
3. **The digests are computed by tests alone.** `tests/support/stored_formats.py` holds `create_statements(metadata, url) -> list[str]`, in the order sent, and `format_digest(*families) -> str`, which sorts them. Nothing in `src/` reads a digest, and none is stored in a database. Reason: the guard is for the tree. First touch compares a number, and never sniffs a catalogue.
4. **A digest that differs fails with these words**: "the tables changed: add one to SCHEMA_FORMAT_VERSION and set SCHEMA_FORMAT_DIGEST to {digest}; when the tables are the same and only SQLAlchemy spells them another way, set the digest alone". The kernel's test names its own two constants. Reason: SQLAlchemy may change a spelling within the range `pyproject.toml` allows, and such a change makes no new format.
5. **`models/rows.py` holds `COMMITTED_FORMAT_VERSION: Final[int | None] = None`, under the digest.** The release sets it to the value `SCHEMA_FORMAT_VERSION` has in the release commit, and nothing moves it afterwards. While it is `None`, a bump needs no step. It is read by tests alone. The kernel store has no such constant, because it registers no step.

### What a store of another format answers

6. **A new module, `src/vfs/storage/backends/database/migrations.py`, holds the steps, the direction and the refusals of a format.** `engine.py` and `kernel_store/store.py` import from it. `kernel_store/store.py` already imports from its neighbours there. Its public names are:

    | Name | What it is |
    |---|---|
    | `Direction` | `Literal["store_newer", "store_older"]` |
    | `direction_of(found: object, expected: int) -> Direction \| None` | which side is older; `None` where `found` is no format number (decision 8) or equals `expected` |
    | `Migration` | a step (decision 10) |
    | `MIGRATIONS: Final[tuple[Migration, ...]] = ()` | every step, oldest first |
    | `path_from(found: int, expected: int, dialect: str) -> tuple[Migration, ...] \| None` | the path, or `None` where a step is missing or has no entry for `dialect` (an empty entry is a step with nothing to send on that engine); it reads `MIGRATIONS` when called |
    | `format_refusal(found: int, dialect: str) -> ResultError` | the refusal of decision 7 |
    | `damaged_format(found: Sequence[object]) -> ResultError` | the refusal of decision 8 |

7. **A store of another format answers `vfs.unavailable.schema` with `data` of `found`, `expected` and `direction`, in that order.** The detail follows the phrase "Schema mismatch: ".

    | Case | Detail |
    |---|---|
    | newer | "the database's schema format is {found}, newer than {expected}, the one this build keeps; upgrade vfs, and change nothing in the database" |
    | older, with a path | "the database's schema format is {found}, older than {expected}, the one this build keeps; stop every other process on it, then call migrate() on this mount" |
    | older, with no path | "the database's schema format is {found}, older than {expected}, the one this build keeps; no migration leads from {found}, so re-provision the mount" |

    Reason: a program branches on `direction`, and only the message changes with the registry. The refusal stays `retryable=False`.
8. **A meta table that holds anything but one whole number of 1 or more answers `vfs.unavailable.corrupt`.** The read of the number becomes `select(meta.c.schema_format_version).limit(2)`, and all its rows are taken. A format number is an `int` that is no `bool` and is at least 1. First touch alone writes it, from the constant (READ, `engine.py:746`). `data` is `None`, because a damaged value may be bytes or a long text.

    | Case | Detail, after the phrase of the kind |
    |---|---|
    | two rows | "the mount's metadata table holds more than one row where vfs keeps one; restore the database from a backup, or re-provision the mount" |
    | null, a fraction, text, bytes, 0 or less | "the mount's stored format is {found!r, cut at 40 characters}, which is no format number; restore the database from a backup, or re-provision the mount" |

    Reason: a null number is served today, and two rows tell a caller to retry for ever.
9. **A store whose meta row this pass writes is provisioned only where it holds no name.** Where the other single rows are there, the unique violation refuses it as it does today, with part 2's kind. Wherever the pass's own insert of the meta row succeeds, a new meta table included, one statement more, `select(entry.c.id).limit(2)`, is sent before the commit, and before `_adopt` sets the mount's identity on the host. A new store sends it once in its life. Two ids are the new root and a name that was there. The pass then answers the same `corrupt` refusal as the unique violation, and the refusal is built in one private function, so its words stand once. Both refusals leave without a commit, which rolls the pass back. The unique violation commits today, and leaves an empty meta table behind where there was none. Reason: a store re-made over its own files loses them from every listing, whether its meta table lost its row or is gone. EXECUTED by the count probe, on SQLite and on Postgres: with the other single rows and the root gone and one file left, the count refused the store in both cases, and where the meta table had been dropped none was left behind.

### A step

10. **`Migration` is a frozen dataclass with slots: `from_version: int`, `to_version: int` and `statements: Mapping[str, tuple[str, ...]]`.** `statements` is keyed by the dialect's name, `"sqlite"` and `"postgresql"`. `to_version` is always `from_version + 1`. A test holds the shape. Reason for text and not table objects: the tables of the tree are always the newest shape, so a step built from them would change its meaning with the next step. Reason for one entry each engine: SQLite cannot alter a constraint in place, and qualifies an index's name where Postgres qualifies its table.
11. **Each statement is sent as `sqlalchemy.DDL(statement, context={"schema": prefix})`.** `%(schema)s` stands for the mount's schema quoted by the dialect, with its dot, or for nothing where the mount names no schema. A literal percent sign is written `%%`. Reason: `rows.py` writes its own listeners' statements this way. EXECUTED by the step probe: a default holding a percent sign, a colon and a brace was stored whole under aiosqlite, asyncpg and psycopg.
12. **A step holds statements and no Python.** A step that must compute in Python is not served by this part. A field for a function can be added to `Migration` later, with a default, and breaks no step written before it.

### Running the steps

13. **`EngineHost.migrate() -> ResultError | None` runs the path, and `None` means that no step is left to run.** It follows `ensure_ready` in every way but one: it does not provision. In order:
    - A closed host is refused as `ensure_ready` refuses it, and is not opened.
    - It takes the host's own `_lock`, so it and a first touch in one process take turns.
    - It proves the database. `_first_touch`'s statements before `_verify_or_provision` move unchanged into `_prove_database() -> ResultError | None`, which both call: the file settings, the text encoding, the look at whether the database lives in memory, the server's version and the vector function. `migrate` runs it once, before the first step, under `with_retry` too. Where [part 3](part-3-every-failure-to-reach-a-database-is-a-classified-answer-on-both-drivers.md) has landed, `migrate` also makes the claim of a shared-memory name that `_first_touch` makes before its first statement (part 3, decision 14), before it proves the database, and answers a refused claim as `_first_touch` does. Without it, a `migrate` beside an open storage on the same shared-memory database would be locked out with no refusal. The reset of `durability` stays in `_first_touch`.
    - It then runs `_migration_step` until none is left. Each run is under `with_retry`, with a retry budget of its own. The first refusal ends the run and is the answer.
    - It calls `_rearm()` after each step that has committed, whether or not a later one fails, so the next call verifies the store.

    The exception handlers of `ensure_ready` move into one private method that takes the work and the context, and both callers use it. The context of a migration is "Migration". So a failure to reach the database is answered as at first touch.
14. **`_migration_step() -> bool | ResultError` is one transaction for at most one step.** `True` says that a step ran, `False` that none was due. In order:
    - It opens a session with `topology_execution_options` and takes `_serialization_point`, as `_provisioning_pass` does. So a step excludes a first touch, and a rival migration waits.
    - No meta table, or one with no row, is nothing to migrate, and answers `False`. Nothing is made.
    - It reads the number as decision 8 does, and refuses a damaged one.
    - A number equal to this build's answers `False`. A newer one, or an older one with no path to this build's number, answers `format_refusal`. The whole path is looked for before the first step runs.
    - It sends the statements of the first step of the path, in order. It then updates the number to `to_version` and commits. The `UPDATE` is vfs's own, and no step writes the number.
    - It logs one `INFO` on `engine.py`'s logger: "migrated the mount's schema from format %d to %d".

    Reason: the number is read again under the lock in every transaction, so a second runner does only what is left. EXECUTED by the step probe, on SQLite and on Postgres under both drivers: two runners at once ran two steps between them, and never one step twice. A step whose second statement failed left neither its first statement nor the number. A run after the last step sent no `CREATE` and no `ALTER`.
15. **The commit of a step is bare, as first touch's is.** A connection lost at it is answered `vfs.unavailable.backend`, and the call is safe to send again. Reason: the next run reads the number and finds what landed. This is the plan's rule for first touch in part 3.
16. **A role that may not alter the tables is refused with `ErrorKind.deployment`.** A step's statement that fails with SQLSTATE `42501` answers "this database role may not change the tables of the schema {schema}; run the migration as the role that made them". Its `data` holds `schema`, where one is known, and then the engine's code, by the same helpers as `table_refusal`, beside which it stands in `schemas.py` as `step_refusal(exc, schema, profile)`. Reason: on Postgres only a table's owner may alter it. EXECUTED: a role with every right on the rows was refused "must be owner of table vfs_lock", on both drivers.
17. **First touch never runs a step.** Reason: a migration is a person's act. It needs a role that serving does not need, and it breaks every older process on the store.

### Reaching it

18. **`migrate` is a method of the storage and of both faces, and no routed verb.**
    - `DatabaseStorage.migrate() -> Outcome` answers `Outcome(ops=("migrate",))`, or `refused("migrate", refusal)`.
    - `SupportsMigrate`, a runtime-checkable protocol with `async def migrate(self) -> Outcome`, stands beside `SupportsInstallExtensions` and is exported from `vfs.storage`. Its contract: the call is safe to repeat, first touch never makes it, and it answers and never raises.
    - `AsyncVirtualFileSystem.migrate(path: str, *, authority: Authority | None = None) -> Outcome` has the body of `install_extensions`, with "migrate the mount at" as the words of the change. The outcome names the mount in `source`. A storage without the protocol succeeds with nothing done. A path that is no mount point raises `ValueError`.
    - `VirtualFileSystem.migrate` is its twin through `_await`.
    - `"migrate"` joins `MANAGEMENT_METHODS`, `ANSWERS` with `Outcome`, the overload of `refused` that names `install_extensions`, and `DEVELOPER_VERBS` of the shell, so an agent that types it is told that it is a developer's verb.
19. **The caller needs `read_write` at the mount point, judged as for `install_extensions`, and a store that is older cannot judge.** The storage that holds the mount point judges, so an older mounted store beneath a root that serves is migrated by any caller who holds `read_write` there. An older root judges nobody, and the system actor alone migrates it. Where the judging store refuses with `vfs.unavailable.schema` and `direction` is `store_older`, `migrate` raises the same `MountError` with one sentence added to its text: "A store of an older format cannot judge a caller. Where the message names migrate(), only the system actor may call it: pass authority=Authority.system()." The condition keeps one remedy where no path leads from the store, since the message then says to re-provision and names no `migrate()`. The errors it carries are unchanged. `migrate` on a mounted store whose root is older raises the same. Reason: a rights table in an older shape cannot be trusted to answer, and a closed store must not be altered by whoever asks.
20. **The kind's hint stops telling every reader to re-provision.** The hint of `schema_mismatch` in `KIND_CONTRACTS` becomes "Do what the message says: upgrade vfs, or migrate, re-provision or drop what it names. A retry cannot help." It holds for a kernel store whose number is no format number too, where the message gives no direction. The docstring of `ErrorKind` says of the kind: "`data` holds `found` and `expected`, and `direction` where `found` is a format number." The phrase and the class stay.

### The kernel store

21. **`_format_refusal` gains `direction`, and a newer kernel store is told to upgrade vfs and never to drop its tables.** It keeps its kind for every case, because two readers branch on it (`store.py:884`, `src/vfs/mcp_servers/call.py:448`). Its parameter is typed `object`.
    - **Older**: today's words, with `direction` of `store_older` last in `data`.
    - **Newer**: "the kernel store at {label} has format {found}, newer than {expected}, the one this build keeps; no session, job or call is kept until vfs is upgraded; leave its tables as they are", with `store_newer`. No table is named.
    - **No format number**: today's words and data, with no `direction`. Its remedy, to drop the tables, is the right one for a damaged kernel store, which holds no file.

    `migrate()` does not touch the kernel's tables. A root that was migrated and whose kernel tables are older serves its files and keeps no records until they are dropped, as today.

### What is written down

22. **`documentation/reference/stored-format.md`, "The Stored Format", says what a host does when the format changes.** It holds: what the number is; the three refusals and the corrupt one, with the data keys; how to migrate; and the promise. The promise is that from 0.1.0 every store of a released format has a path to every later one. It is the page [the release plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md)'s `versioning.md` links to. If `documentation/reference/versioning.md` is on the tree and lacks the link to this page, this part adds the sentence that links it. This part also runs `scripts/public_surface.py` if part 6 of that plan has landed. The page's order of work for a host is:
    - back up the database;
    - stop every process of the older vfs on it;
    - migrate `/` as the system actor, before anything is mounted, then mount each store and migrate it;
    - mount an older store without `posture=`, migrate it, and set the posture afterwards: a posture is written to the store, and an older store refuses it. EXECUTED by the count probe: `add_mount` with a posture raised `MountError`, and without one it succeeded;
    - start the new processes when every `migrate()` has returned. One started earlier waits while a step runs, for as long as the step takes on Postgres (READ, `core.py:299`: the advisory lock has no limit), and is refused as `store_older` between two steps. It has changed nothing, and its next call after the last step is served.
23. **`documentation/maintainers/change-the-stored-format.md`, "Change the Stored Format", holds the rules of a change.** They are the rules of the old record as they now stand, and those of a step:
    - A change of a table, an index, or the meaning of a stored value adds one to the number and sets the digest. A change of meaning alone does not move the digest, so no test asks for it.
    - From the committed format on, the same change registers a step, with statements for both engines.
    - A step never names a table object, never writes the number, and never sends a statement that cannot run in a transaction, such as `CREATE INDEX CONCURRENTLY` or `VACUUM`.
    - From the committed format on, the same change keeps the new format's statements, by the command of decision 24. The tests then hold the step to the tables of a new store. A column is held to its default too, so where SQLite's `ADD COLUMN` needs a default that a new store's column has not, the step makes the table again.
    - A step's statements are never edited once released, and neither is a kept format. The file of a format that no release carried is deleted and written again when its tables change once more.
    - The change brings a test that a file written before it is still served, on both engines.
    - `vfs_meta`, its `id` and its `schema_format_version` keep their names for ever, because a build of any format reads them first.
    - A step's cost is stated against the reference deployment, since it holds its tables until its commit.
24. **The statements of every format from the committed one on are kept, and a test migrates each to the tables of a new store.**
    - **The file.** `tests/fixtures/stored_formats/<number>.json` holds three lists of statements under the keys `sqlite`, `postgresql` and `postgresql_native`. The first two are the default family, and the third is the family with a native vector of 8 dimensions, whose table and index differ on Postgres alone. No list names a schema. Each list is what `create_statements` gives, and then one `INSERT` of the meta row, compiled with `literal_binds`, so that an older row needs no table object of its day. The row's values are the same at each run: `id` 1, the tree's number, a `mount_identity` of 26 zeros, `grant_revision` 0, 365 for `trash_days` and for `history_days`, and `created_at` at the start of 2026 in UTC. It is JSON and no SQL script, because the statement that makes the range type holds a semicolon.
    - **The command.** `uv run python -m tests.support.stored_formats` writes the file of the number the tree holds. It takes no argument, so a file cannot be written under a number that is not its own. It is `write_kept_format(folder: Path) -> Path`, called with the folder of the tree, which it makes where it is missing. It refuses to write over a file that stands: it raises `SystemExit` with the words "{path} is kept already: add one to SCHEMA_FORMAT_VERSION; where this format was never released, delete the file and run the command again". Reason: a table changed with no new number would otherwise replace a released format, and every test would be green over a store with a column missing.
    - **Which files stand.** One for each number from the committed one to the current one. The release commit adds the first, and each later bump adds its own. While `COMMITTED_FORMAT_VERSION` is `None` there is none.
    - **The test.** For each file and each list, the statements are run one at a time in an empty database, `migrate()` is called, and the store's shape is compared with a new store's. The current number's file has an empty path, so a file that stands while the tables are edited fails too, until the number moves or the file of an unreleased format is made again. On Postgres the empty database is a schema of the test's own, the statements run with `search_path` set to it and `public`, and the third list is migrated and compared by storages given `native_embedding=NativeEmbeddingConfig(dimension=8)`.
    - **The comparison.** `stored_shape(connection, schema) -> dict[str, str]` gives each thing the database holds a name and a definition, and `shape_difference(old, new) -> list[str]` gives the names that differ. It reads the engine's catalogue: tables with their options; columns with type, nullability, default, collation, storage and identity, where the engine records them; keys, unique and check constraints; foreign keys; triggers; indexes with their whole definition; and the range type. On SQLite the pragma of the columns gives no collation, so whether a table's statement holds `COLLATE` is read beside it. Foreign keys there come from `pragma_foreign_key_list`, and triggers from `sqlite_master`. Every table is taken whose name does not begin with `sqlite_`, and not those named `vfs` alone, so a table that a step left behind is named. On Postgres every table of the schema is taken, foreign keys are among its constraints, and triggers come from `pg_trigger` without the internal ones. A column's position is left out, since a step can only add at the end. Schema names and double quotes are taken off, and so are runs of spaces. The `NOT NULL` constraints that Postgres 18 lists by name are left out, because the column says it.

    Reason: the shape of a released store cannot be read from the tree once the tables move, and a step that is wrong or empty would otherwise stamp the new number over the wrong tables with every test green. EXECUTED by the kept-format probe, on SQLite and on both Postgres families: the kept statements made a store with no difference from a new one; with one index dropped the comparison named that index and nothing else; after a statement that made it again there was no difference; a column no new store has was named. EXECUTED by the comparison probe, on SQLite and on Postgres: a collation, a foreign key, a check, a trigger and a table left behind were each named, and a new store showed no difference. No kept statement holds a foreign key or a trigger, and none holds `COLLATE` on SQLite.

## Cost

- **Per first touch.** No statement is added on a store that is healthy. A new store sends one more, beside 160 on SQLite and 128 on Postgres (EXECUTED, the count probe: 161 and 129). EXECUTED: a first touch over a provisioned store sends 10 statements on SQLite and 6 on Postgres, one of them the read of the number. That read gains `LIMIT 2`. The statement of decision 9 is sent only where the pass wrote the meta row, and reads two rows at most.
- **Per migration: once a bump, by a person.** Each step is one transaction of its own statements, one existence check, one read and one update. No statement grows with a parameter list, so neither engine's variable cap is near.
- **Per corpus.** A step that rewrites `vfs_entries` visits 10,000,000 rows, and one that rewrites the chunks about 100,000,000. This part registers none. The maintainers page makes the author state it.
- **Per lock.** A step holds first touch's serialization point, and on Postgres the locks its own statements take, until its commit. EXECUTED: while a step that adds a column to one table was held, a read of that table waited, a read of another returned, and a first touch waited. On SQLite a step holds the one writer, and a reader is served beside it (READ, the store runs in WAL). This departs from the rule that a read never waits on a writer. It is accepted because the readers of an older build must be stopped first in any case, and those of the new build are refused until the last step has landed. A store between two steps is whole, at a real format, and its number is true.
- **In the repository.** A kept format is a file of about 44 KB (EXECUTED, the kept-format probe). It ships in no wheel.

## Left as it is

- **An older process that already serves is not stopped.** EXECUTED: a storage that was serving wrote on after the number moved beneath it, on both engines, since the number is read at first touch alone. A check at each call would be 150,000 reads a day for an event of once a release. The page tells the host to stop those processes, and the refusal says it too.
- **A meta table with no `schema_format_version` column** answers `vfs.unavailable`, retryable, on SQLite (EXECUTED). It is taken for another program's table (INFERRED).
- **A store whose `vfs_entries` holds no row, whatever other tables hold,** is provisioned as a new one (EXECUTED, the count probe): no name is left to lose.
- **A store whose number is right and whose tables are damaged** is found by the first statement that meets the damage.
- **A dialect on the generic floor** has no path from any older number, since no step holds statements for it.
- **The start of `/bin` that failed over an older root** is tried again by its own rule (READ, `base.py:6730`).

## Tests

Each is written first and fails before the code. A test that needs a step registers it with `monkeypatch.setattr(migrations, "MIGRATIONS", ...)`, over a store whose number was set back by two. The pair of steps is the step probe's: a column added to `vfs_lock`, then `ix_vfs_entries_live_name`, dropped beforehand, made again. "Both engines" is SQLite in a file and `ENGINE_LEGS`, which is Postgres.

`tests/support/stored_formats.py` also holds `missing_steps(committed, current, migrations) -> list[int]`: the numbers from `committed` to `current - 1` that no step leaves, and an empty list where `committed` is `None`. Beside it stands `missing_formats(committed, current, kept) -> list[int]`: the numbers from `committed` to `current` that have no file, and an empty list where `committed` is `None`. `kept_formats() -> dict[str, list[str]]` gives the three lists of the tree, which `write_kept_format` writes.

`tests/models/test_rows.py`:

- `test_the_schema_format_digest_names_its_tables`: the digest of the tree equals the constant, and fails with decision 4's words.
- `test_a_column_an_index_and_a_listener_each_move_the_digest`: on families from `build_vfs_tables.__wrapped__`, so the cached ones are not changed.
- `test_the_digest_does_not_follow_the_order_of_a_set`: twelve families give one digest.

`tests/models/test_kernel_rows.py::test_the_kernel_format_digest_names_its_tables`.

`tests/storage/database/test_migrations.py`, new:

- `test_no_bump_since_the_committed_format_lacks_a_step`: `missing_steps` is empty for the tree's own constants, and the committed number is not above the current one.
- `test_a_committed_format_with_no_step_after_it_is_named`: `missing_steps(45, 47, (step 45 to 46,))` is `[46]`, so the test above can fail.
- `test_every_step_moves_one_and_speaks_to_both_engines`: over `MIGRATIONS`, and over a bad step the test makes.
- `test_every_committed_format_has_its_statements`: `missing_formats` is empty for the tree and its files, and is `[45, 46]` for `(45, 46, ())`. It fails with the words "no kept format for {numbers}: run uv run python -m tests.support.stored_formats, which writes the file of the number the tree holds".
- `test_the_command_writes_over_no_kept_format`: with the folder in `tmp_path`, the first run writes the file of the tree's number, and a second fails with decision 24's words and leaves the file unchanged.
- `test_the_comparison_names_each_sort_of_difference`, both engines: a column with another collation (`NOCASE` on SQLite, `"POSIX"` on Postgres), a foreign key, a check, a trigger and a table left behind are each named.
- `test_every_committed_format_migrates_to_the_tables_of_a_new_store`, both engines, over every kept file: the number the store starts with is the file's name, and after `migrate()` `shape_difference` is empty. It has no case until the release adds the first file.
- `test_a_step_that_leads_to_other_tables_is_named`, both engines, over the tree's own `kept_formats()`: a store made of them differs from a new store in nothing. Its number is then set back by one and `ix_vfs_entries_live_name` is dropped. After `migrate()` with a step of two empty tuples the difference is `["index ix_vfs_entries_live_name"]`; on a second such store, after a step that makes the index again, it is empty. So the test above can fail, and this one runs before there is any file.
- `test_direction_of`: each side, equality, and each value that is no number.
- `test_a_path_with_a_step_missing_is_no_path`: a step with no entry for the dialect breaks the path too, and one with an empty entry does not.
- `test_a_store_two_steps_behind_is_migrated_and_adopted`, both engines: the refusal names `migrate()`; after the call the column and the index are there; the counted `CREATE` and `ALTER` statements are two; the identity and a file written before are kept; two `INFO` records are logged; a second call sends neither statement.
- `test_a_step_that_fails_leaves_the_store_as_it_was`, both engines: no column, and the old number.
- `test_a_second_step_that_fails_leaves_the_first_landed`: the number is one further, and the next verb on the same storage is refused with that number as `found`.
- `test_the_proof_of_the_database_is_run_again_after_a_transient_failure`: a retryable error raised once by the proof leaves `migrate()` a success.
- `test_two_migrations_at_once_run_each_step_once`, both engines, by a count of statements.
- `test_migrate_makes_no_table_on_an_empty_database`, both engines.
- `test_migrate_refuses_a_newer_store_a_damaged_one_and_one_with_no_path`: no statement that changes anything is sent.
- `test_a_broken_path_runs_no_step`: the first step is registered and the second is not, and the number stands.
- `test_migrate_on_a_closed_storage_is_refused_and_opens_nothing`.
- `test_a_role_that_owns_no_table_is_told_to_use_the_one_that_does`, Postgres on `DRIVER_LEGS`, with `server_role`: `vfs.unavailable.deployment`, with the schema and `42501`.
- `test_a_statement_keeps_its_percent_sign`, `DRIVER_LEGS` and SQLite.

`tests/storage/database/test_engine.py`, `TestFirstTouch`:

- `test_a_store_of_another_format_says_which_side_is_older`, both engines: one newer and one older, by `data` whole.
- `test_a_newer_store_is_never_told_to_re_provision`.
- `test_a_number_that_is_no_format_is_corrupt`: `'abc'`, `45.5`, bytes, 0, -1 and null; a long text is cut.
- `test_two_meta_rows_are_corrupt`.
- `test_a_store_without_its_meta_row_is_not_made_again_over_its_files`, both engines: the first-touch probe's case, and the same with the meta table dropped. Each is refused as `corrupt`, and the file's row is kept. The meta table is still empty in the first and still absent in the second.
- `test_half_provisioned_database_leaves_no_meta_table_behind`: the meta table dropped alone, which the unique violation refuses.
- `test_tables_made_empty_beforehand_are_provisioned`: `create_all` and then first touch still serves.

`tests/storage/test_cancelled_call.py::TestACancelledMigration::test_a_migration_cancelled_inside_a_step_changes_nothing`: SQLite, in a file and in memory. No connection is lost.

`tests/base/test_migrate.py`, new, with `MigratingStorage` in `tests/support/base_doubles.py`, as `InstallingStorage` is:

- the mount at the path is asked and no other; a storage without the method succeeds; the storage's refusal comes back with its mount; a path that is no mount point raises.
- `test_an_older_root_is_migrated_by_the_system_actor_alone`: a named caller and one with no name raise `MountError` with the added sentence, and the number stands; the system actor then succeeds.
- `test_an_older_root_with_no_path_is_told_one_remedy`: the text says to re-provision, and speaks of `migrate()` only on the condition that the message names it.
- `test_a_newer_root_adds_no_such_sentence`.
- `test_an_older_mounted_store_is_migrated_by_a_caller_the_root_allows`.
- The leak test, `test_a_caller_without_read_write_migrates_nothing`: a caller with `contribute` is refused `permission_denied`, one with nothing `not_found`, and one with no name `unauthenticated`. The refusals carry neither number nor direction, and the storage is not asked.

`tests/kernel_store/test_store.py::test_a_newer_kernel_store_is_never_told_to_drop_a_table` and `::test_a_kernel_store_with_no_format_number_keeps_the_remedy_and_gives_no_direction`.

`tests/test_version.py::test_a_release_commits_its_stored_format`: with `packaging.version.Version`, fails when `vfs.__version__` is at least 0.1.0 and `COMMITTED_FORMAT_VERSION` is `None`. A pre-release of 0.1.0 sorts below it and passes. The rule is a function of the two values, called for the tree and for `("0.1.0", None)`.

**Existing tests that change:**

| Test | Change |
|---|---|
| `test_engine.py::TestFirstTouch::test_version_mismatch_refuses_loudly` | a newer store: "upgrade vfs", and `direction` |
| `test_engine.py`, the tests at formats 28 and 37; `test_versions.py::test_schema_refuses_v35_mount`; `test_trash.py`, the format-35 case at `:3898` | `direction` in `data` |
| `test_store.py`, the store aged by 6 (`:342` to `:346`) | newer: names no table, and `direction` |
| `test_store.py::test_the_refusal_of_another_format_names_each_engines_remedy` | uses one number less, since the remedy is an older store's |
| `test_store.py::test_the_format_moves_by_one_and_a_store_at_the_last_refuses`; `test_calls.py::test_a_kernel_store_of_the_earlier_format_is_refused` | `direction` in `data` |
| `tests/results/test_answers.py`, `tests/test_sync.py`, `tests/base/test_mount_authority.py` (`MOUNT_METHODS`), `tests/shell/test_developer_verbs.py`, `tests/storage/test_protocol.py` | `migrate` joins each list |

## Scope

One pull request.

In:

- `src/vfs/models/rows.py`, `src/vfs/models/kernel_rows.py`: the constants.
- `src/vfs/storage/backends/database/migrations.py`, new.
- `src/vfs/storage/backends/database/engine.py`: `ensure_ready`, `_first_touch`, `_provisioning_pass`, the new `migrate`, `_migration_step` and `_prove_database`, and the module docstring.
- `src/vfs/storage/backends/database/schemas.py`: `step_refusal`. `backend.py`: `migrate`.
- `src/vfs/kernel_store/store.py`: `_format_refusal`.
- `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`: `SupportsMigrate`.
- `src/vfs/base.py`, `sync.py`, `ops.py`, `results/__init__.py`, `shell/unavailable.py`: the method and its lists.
- `src/vfs/result_errors.py`: the one hint and the docstring.
- `tests/support/stored_formats.py`, new. The folder `tests/fixtures/stored_formats/` is made by the release commit, with its first file.
- The tests and the pages named here.

Out:

- Any registered step. The tables do not change, and the number stays 45.
- Setting `COMMITTED_FORMAT_VERSION`, and writing the first kept format in the same commit: part 11 of [the release plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md). On 2026-12-25 [its decision 26](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) names the constant, the file `tests/fixtures/stored_formats/<that number>.json` and the command that writes it. `test_every_committed_format_has_its_statements` fails in the release commit until the file is there, and its message gives the command: `uv run python -m tests.support.stored_formats`.
- A registry for the kernel store: after 0.1.0.
- A step whose statements depend on a mount's vector width. The kept native family has 8 dimensions, and a step is one text for every mount.
- A change of vector width, story E7 of the roadmap, gate 0.2. It needs statements that depend on the mount's own configuration.
- Making a schema or an extension: built, in `schemas.py` and `install_extensions`.

## What the docs must say

- The two pages of decisions 22 and 23, each added to `documentation/navigation.json`: the first in a group of its own after `/reference/access-levels`, the second after `/maintainers/kernel-store`.
- `documentation/how-to/take-vfs-to-production.md`, Step 9: migrate before `rebuild` where a store is refused as older, with a link.
- `documentation/maintainers/kernel-store.md`, "First touch": the digest, and the two directions.
- `documentation/reference/python-api/results.md` and `documentation/reference/glossary.md`: `migrate` beside `install_extensions` in the table of answers.
- `documentation/reference/shell.md`: `migrate` in the row of developer's verbs. `documentation/reference/call-log.md`: `migrate` among the methods that write no row.
- The docstrings of the new names. That of `AsyncVirtualFileSystem.migrate` says who may call it, that older processes must be stopped, and that each step lands whole.

`documentation/reference/rights-history.md` and `trash-history.md` stay true: before the first release an older mount has no path.

## Earlier decisions this reverses

- **The old schema record, point 1: the number stays 1 until the first release.** It is 45. The number moves with every change, before the release too, and the first shipped number is the commitment. The plan's rulings say so: there is no beta, so story D2's `0.1.0b1` reads 0.1.0.
- **The same record, point 2: an additive change does not bump.** Every change of the tables bumps. First touch makes no table on a store that has a meta table (READ, `engine.py:693`), so a build that reads a new column fails on a store without it.
- **[The format number and its digest](../2026-12-06-the-schema-format-number-is-pinned-to-the-tables-it-names/spec.md), decision 1**: the statements, their order and the native column, as decision 2 says.
- **Story D2, criterion 2**: "a meta table present with no row is corrupt" holds only where the store holds something. Empty tables made beforehand are provisioned, as today.

## Not checked

- Whether the digest is the same on every Python and every SQLAlchemy that CI runs. It was computed on Python 3.13 and SQLAlchemy 2.0.52. A difference between versions would show as a red leg of the build's own pull request.
- Postgres 15, 17, 18 and 19. CI has the legs.
- The kept statements on a second release: no step is registered, so no file was carried from one real format to another.
- Which column of a SQLite table holds a collation: the comparison reads only whether the table's statement has one. No table has one there today.
- The answers of a damaged meta table on Postgres. Its `INTEGER` column holds no text, fraction or bytes; null, two rows and 0 were not run there.
- A step over 10,000,000 rows, on either engine: neither its length nor its log was measured.
- A connection lost at a step's commit was not cut in a probe.
- `migrate` through a face was not prototyped. The step probe ran the transaction on the storage's host.

## Choices to confirm

1. **Is there a registry and a `migrate()` in 0.1.0 at all?** The plan's choice 5. The side taken: yes. The other side ships the direction alone, and the first bump after the release strands every store.
2. **Does `migrate()` also carry the kernel's own tables?** The plan's choice 15. The side taken: no. A registry there can be added later. The other side keeps sessions, jobs and the log across a change of format.
3. **Is a step SQL text alone, or may it hold a Python function?** The side taken: text alone. A function can be added as a field with a default. The other side serves a step that must compute in Python, and must then bound its batches and its restarts.
4. **Is an older process that still serves only warned about, or fenced off?** The side taken: the page and the message say to stop it. A fence can be added later. The other side reads the number in every write's transaction, about 1,050,000 reads a day.
5. **May a caller with `read_write` at a mount point migrate the store there?** The side taken: yes, as for `install_extensions`. The other side keeps it for the system actor alone, which is stricter, and a host that opens its root today would then change its call.

## One line

A store of another format says whether it is newer or older, a damaged one says so, `migrate()` carries an older one forward a step at a time, and a test fails when the tables, the number or a step is forgotten, or when a step leads to the wrong tables.
