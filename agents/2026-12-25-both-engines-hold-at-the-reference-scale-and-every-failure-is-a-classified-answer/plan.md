# Both engines hold at the reference scale and every failure is a classified answer: the plan

This page cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) into nine parts. It is part 1. It was written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed once on 2026-12-25 and amended: every finding of [the review](reviews/part-1-spec-review.md) is answered in the text. Nothing in it is built. Spec 9 has two halves. [Ranked search, grep, glob, the index build and the embedder](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/) are the other half and are not here. This half is everything else in spec 9: locks, failures, cancelled calls, several mounts, listings at a mount point, batches of 10,000, pools, and the schema's life. It serves stories K7, D2, D4, D7 and H6 of [the roadmap](../../context/standards/roadmap.md). Its sources are 26 directories of [the fold](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md), seven more, one of them on an unmerged branch, and three stories that have no directory: D2, D4 and D7. Each is linked where a part takes it.

Claims carry a label. EXECUTED means a probe ran, and its output is beside this page. READ means the code was read at `0b0dbfda`, and the line is given. INFERRED means neither.

## The outcome wanted

- **An agent over MCP** reads an error and knows what to do. The line says to retry only when a retry can help. A mount that does not answer costs a set time, and the answer names it. A `tree` costs what it returns.
- **A host developer** never catches a driver's exception from a verb. A wrong password, a missing database and a full connection table are answers with a kind. A store made by a newer or an older vfs says which it is. Under psycopg, which gives no code for a refused connect, a wrong password answers `vfs.unavailable.backend` and may be retried.
- **A pipeline** moves or copies 10,000 files in a number of statements that does not grow with the files. While it does, other callers delete, move and restore elsewhere on the same mount.
- **A person who approves a grant** reads one time for it from every verb and every engine, with its zone.

The same call, before and after, against a database whose password changed:

```text
before   asyncpg.exceptions.InvalidPasswordError: password authentication failed for user "vfs"

after    ERROR mount /data: Unavailable: The database refused the connection: the login was refused.
         — the deployment must change before this call can succeed; tell the person who runs it (retry: never)
         kind=vfs.unavailable.deployment  retryable=False
         data={"vfs.engine_error": {"dialect": "postgresql", "sqlstate": "28P01"}}
```

The sentence in the example is a sketch. The kind, the flag and the data are decided.

## Terms

- **Engine**: SQLite or Postgres, the two databases vfs supports. **Driver**: the library that speaks to one: `aiosqlite`, `asyncpg` or `psycopg`.
- **Kind**: the dotted name of an error, a member of `ErrorKind`. **Retry class**: what a retry can do for a kind: `never`, `transient` or `refresh`.
- **First touch**: the first call on a storage. It opens the database and makes or checks the tables.
- **Producer**: a place in the code that builds an error. **The flag**: the `retryable` field of that error.
- **Kernel store**: the tables that hold the kernel's own records: its sessions, its jobs and its log of calls.
- **Index pass**: one run of `rebuild` or `refresh`. It takes files a **slice** at a time, at most 256 entries and 1 MiB of text, or one larger entry.
- **Topology verb**: `delete`, `restore`, `move`, `copy` or `destroy`. It changes where entries are, not only what they hold.
- **Mount lock**: one database lock for a whole mount, the row of `vfs_lock`, taken by `serialize` (`src/vfs/storage/backends/database/serialized.py:129`).
- **Mounted root**: the root directory of a storage mounted beneath another. Its row stands in the listing of the directory that holds the **mount point**.
- **Schema format number**: the integer that names the shape of the tables, `SCHEMA_FORMAT_VERSION`. **Digest**: a hash of the statements that make those tables.
- **Statement pin**: a test that counts the statements of a call and compares the count with a formula written beside it.

## The one idea

A caller waits only for its own work, and is always told the truth about how it ended. Each part removes one wait that belongs to someone else, or one ending that is not an answer. A lock on a whole mount is somebody else's wait. So is a mount that never answers, and a statement for every deleted row. A raw exception, a line that says "retry" where no retry helps, and a commit sent twice are endings that are not the truth.

## Rulings in force

| Ruling | What it settles here | Where it is recorded |
|---|---|---|
| The supported engines are SQLite and Postgres 15 to 19. | Every pin runs on both. No part serves a third engine. | [AGENTS.md](../../AGENTS.md), "Production posture" |
| 0.1.0 ships with no beta and no target date (2026-12-08). | The first shipped schema number is the commitment. A name or answer that must change does so before 0.1.0. | [The plan of record](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) |
| Four audiences are first-class, the pipeline among them (2026-12-08). | 10,000 entries in one call is a contract of every verb. | The same page |
| A deleted file is kept a year (2026-12-12). | One path deleted 1,000 times a day holds 365,000 deleted rows, not 90,000. Part 10 is costed on that. | [A deleted file is kept a year](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md) |
| The call log is written behind and may lose rows; the rights and trash histories may not. | Part 5 may drop a log row whose commit is in doubt, and may not drop a history row. | [The rulings of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), ruling 13 |
| A read never waits on a writer or a rights change, and a lock others need is held for a commit. | Part 8 exists for this. | [AGENTS.md](../../AGENTS.md), "Per lock" |

No choice of the 26 sources is marked as ruled on. The choices this plan takes for them are in its last tables.

## What the tree holds on dev

The probes are [SQLite](probes/part-1/part_1_what_sqlite_answers_today_output.md), [Postgres](probes/part-1/part_1_what_postgres_answers_today_output.md) and [a cut connection](probes/part-1/part_1_what_an_idle_cut_and_a_range_answer_output.md). Postgres is 16.16 throughout.

**Failures.**

- EXECUTED: on asyncpg a wrong password, a missing database and a full connection table each raise the driver's own exception out of `write`. So does a read after the login is withdrawn from a mount that already served. On psycopg the same cases answer `vfs.unavailable`, retryable, with no engine code.
- EXECUTED: when the server ends idle pooled connections, the next `read` or `write` answers `vfs.unavailable.backend`, retryable, on both drivers. The call after it succeeds. A connection cut at a commit answers `vfs.unavailable.in_doubt` on both drivers, with no engine code.
- READ: `with_retry` runs an attempt again only for a stale snapshot or an engine's own retry code (`core.py:230`), so a lost connection is never run again. `classify_failure` answers a commit in doubt before it reads the engine's code (`core.py:256` to `259`).
- READ: the error line prints the kind's retry class and never reads `retryable` (`src/vfs/results/render.py`, `_error_line`). A server too old, a missing vector function and an inconsistent store all answer `vfs.unavailable` with `retryable=False` (`engine.py:583`, `:637`, `:730`), so their lines say to retry shortly.
- EXECUTED, in [a count of the producers](probes/part-1/part_1_which_producers_leave_the_retryable_flag_output.md): `classified` leaves the flag false unless a producer sets it, and most producers of a transient kind do not. That is 34 of 56 direct calls of `vfs.unavailable`, 16 of 17 of `vfs.unavailable.backend`, all 4 of `vfs.timeout`, and the one each of `vfs.busy` and `vfs.cancelled`.
- READ: the kernel store commits bare inside `with_retry` (`src/vfs/kernel_store/store.py:813`, `:822`), where a mount's commit goes through the guard of `commits.py`. EXECUTED for [the review](reviews/part-1-spec-review.md): a second attempt after a loss at that commit leaves two rows.
- READ: a refused privilege, SQLSTATE `42501`, answers plain `vfs.unavailable` at first touch (`schemas.py:167`, `:186`, `:204`). Inside a running verb it is taken for a defect and answers `vfs.internal`, since class `42` is read first (`dialects.py:932` to `:947`).
- EXECUTED: a database made with `SQL_ASCII` takes a write and a whole read, and then answers a byte range with `vfs.unavailable`, retryable, SQLSTATE `22021`. The same ranges succeed on `UTF8`.
- EXECUTED: of two storages on one shared-memory SQLite database, the second fails its first touch, and in one run of eight calls at once every call of the second failed.
- EXECUTED: a mount in an attached schema has a page of 4,096 bytes and a cache of 2,000 KiB, where the main database has 16,384 bytes and 262,144 KiB.

**Batches and locks.**

- EXECUTED: statements sent on SQLite, for 50, 100 and 200 files.

| Verb | 50 | 100 | 200 | Grows with files |
|---|---|---|---|---|
| `write` | 15 | 15 | 15 | no |
| `delete` | 12 | 12 | 12 | no |
| `restore` | 13 | 13 | 13 | no |
| `chmod` | 7 | 7 | 7 | no |
| `move` | 612 | 1,212 | 2,412 | 12 a file |
| `copy` | 711 | 1,411 | 2,811 | 14 a file |

- EXECUTED: on Postgres, while a delete of 500 files is held after its reads, a delete, a restore, a move and a copy in another directory all wait. A write, an edit, a `chmod`, a `read`, a `tree` and a `grep` return.
- EXECUTED: eight batches at once, each creating one file beneath the same 500 directories in its own order, all succeeded in four trials. The engine reported no deadlock.
- READ: an index pass splits the text of a slice inside the transaction that writes it (`indexing.py`, `chunk_dirty`). On SQLite that transaction is the one writer, so every write waits for the split.
- READ: `delete_by_life` and `purge_slice`, which end a session's folder, take the mount lock too (`trash.py:804`, `:842`). They are newer than the source of part 8.

**Several mounts and listings.**

- EXECUTED: `ls("/")` gives no answer while one mounted storage's `stat` hangs. No verb and no mount takes a time limit.
- EXECUTED: a `tree` drained in 34 pages asked each of two mounted roots for its row 34 times.
- EXECUTED: a named caller's `tree` of a directory with one live file took 4 ticks of SQLite's step counter with no deleted row beneath it, 362 with 300 deleted rows at one path, and 1,066 with 900. `ls` stayed at 6 or under.
- READ: a page under `max_depth` filters by counting the slashes of each path (`listings.py:482` and `:811`), so it reads every row beneath the root in path order.

**The schema.**

- READ: `SCHEMA_FORMAT_VERSION` is 45 (`src/vfs/models/rows.py:162`). Any other number answers `vfs.unavailable.schema` with `found` and `expected` and the words "re-provision the mount" (`engine.py:707` to `:714`). Nothing says which side is older, no garbage row is told apart, and no code moves a store from one number to the next.

## What moved in the tree since the sources were checked

| Source, or claim in the plan of record | What is true on `dev` now |
|---|---|
| [A close during the planning hop](../2026-12-04-a-close-during-the-planning-hop-raises-keyerror-under-two-workers/spec.md) and [a storage closed under a call](../2026-12-04-a-storage-closed-under-a-call-holds-no-connection-after-close/spec.md) | Built. READ: `SessionGate` in `closing.py`, pinned by `tests/storage/database/test_closing.py`. No part. |
| `remove_mount` deletes the directory after its lock, and a `close()` during cleanup is not handled | Built. READ: `remove_mount` files its cleanup in `_removals` and `close` waits for it (`src/vfs/base.py:901` to `:939`, `:1068`). No part. |
| `grants` and `grant` disagree on a row's revision | Settled as documented. EXECUTED: `grant` carries a revision and `grants` carries none. READ: the class says that a listing carries no `revision` (`src/vfs/results/grants.py:52` to `:54`). The time on the same row still differs, and part 2 takes it. |
| On SQLite a name with an unpaired surrogate raises | Seen in part. EXECUTED: `ext` of `glob`, `grep` and `search`, and `query` of `search`, raise `UnicodeEncodeError`; `ext_not` of `search` is `vfs.unavailable`; `ext_not` of `glob` and `grep`, and `columns`, are served. Part 3 refuses each as `vfs.invalid` and keeps one test over every text argument. |
| [A connection lost under psycopg](../2026-12-04-a-connection-lost-under-psycopg-is-called-lost-as-under-asyncpg/spec.md) | Mostly met. EXECUTED: both drivers answer alike for a cut inside a statement, at a commit and while idle. What is left is a code read off an error that has no lost-connection flag. Part 3. |
| [The topology lock](../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md) waits on the trash slices | READ: the slices are built (`retention.py`). The spec waits on nothing now. |
| [Two batches that bump the same parents](../2026-12-04-two-batches-that-bump-the-same-parents-take-their-row-locks-in-path-order/spec.md) would deadlock | Never observed, and not seen in the probe above. The order is still needed, for another reason that part 8 gives. |
| K7 criterion 4, the atomic unit of each verb | Built. READ: `Atomicity` and its table in `src/vfs/storage/protocol.py:161`. No part. |
| [The time limit for mounts](../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md) puts its code in `mounts.py` | READ: `MountListing` now stands in `src/vfs/listing.py`, and glob and grep over mounts pass through it. The decisions hold. The line numbers do not. |
| [A listing at a mount point](../2026-11-21-a-listing-at-a-mount-point-is-read-again/spec.md) lists defects by number | The trash view, the cursor and the readers of `listing.py` changed since. Each defect is run again before it is fixed. |
| [Whole read rights on Postgres](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md) says `dev` forces no custom plan | READ: `dev` now forces one for a caller with grants (`dialects.py:583`), and a caller with whole rights still returns before it is set (`backend.py:2086`). |

## The parts

| Part | What is true when it is done | Converted from | Size |
|---|---|---|---|
| 1 | This plan. | | |
| [2](part-2-an-error-line-and-its-flag-agree-about-a-retry-and-a-time-carries-its-zone.md) | An error's line, its flag and its kind say the same thing about a retry, and every time on an answer is in UTC with its zone. | [the refusal line](../2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly/spec.md), [the old server](../2026-12-04-a-server-too-old-to-serve-is-not-told-to-retry-shortly/spec.md), [the time's zone](../2026-12-07-a-time-on-an-answer-carries-its-zone-on-every-engine/spec.md) | core |
| [3](part-3-every-failure-to-reach-a-database-is-a-classified-answer-on-both-drivers.md) | No verb raises a driver's exception, whatever refuses or drops the connection, and a connection lost before a commit is tried once more. | [refused connects](../2026-12-04-a-connect-the-driver-refuses-is-answered-as-vfs-and-never-escapes-raw/spec.md), [psycopg](../2026-12-04-a-connection-lost-under-psycopg-is-called-lost-as-under-asyncpg/spec.md), [the code of a doubt](../2026-12-04-a-commit-in-doubt-carries-the-drivers-error-code/spec.md), [SQL_ASCII](../2026-12-04-a-postgres-database-in-sql-ascii-is-refused-at-first-touch/spec.md), [shared memory](../2026-12-04-two-storages-on-one-shared-memory-sqlite-database-lock-each-other-out/spec.md), [an attached schema](../2026-12-04-a-sqlite-mount-in-an-attached-schema-gets-its-own-settings/spec.md), [a write beside a batch](../2026-11-21-a-write-beside-a-batch-on-sqlite-is-refused-after-twenty-seconds/spec.md), [the seam's text](../2026-12-04-the-seam-docstring-states-its-fault-model-and-the-two-halves-of-the-gate/spec.md), story D7 criterion 2 | core |
| [4](part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md) | A store of another format says whether it is newer or older, a damaged one says so, and one older by a registered step can be migrated. | story D2, [the format number and its digest](../2026-12-06-the-schema-format-number-is-pinned-to-the-tables-it-names/spec.md) | core |
| [5](part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md) | A call that is cancelled, closed or carried across a fork leaves no lease, no lock and no record written twice, and an index pass holds SQLite's writer for its own statements and never for a split. | [cancelled calls](../2026-11-21-a-cancelled-call-is-whole-on-every-path/spec.md), [the kernel store's commit](../2026-12-03-a-kernel-store-commit-whose-connection-drops-is-not-retried-blindly/spec.md), [the fork](../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md), [the close test](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md), [the kernel store's side files](../2026-12-04-the-kernel-stores-close-test-left-side-files-once-in-a-full-run/spec.md), [the pass that splits text](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md), the held event loop of `upsert_rows` | core |
| [6](part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md) | `glob`, `tree`, `stat` and `read` answer at a mount point as `ls` does, and draining a listing asks each mounted root for its row about once. | [listings at a mount point](../2026-11-21-a-listing-at-a-mount-point-is-read-again/spec.md), [the roots a page asks](../2026-12-04-a-page-asks-no-mounted-root-whose-row-it-does-not-hold/spec.md) | full |
| [7](part-7-a-slow-mount-costs-a-call-a-set-time-and-is-named.md) | A read over several mounts waits a set time for each, returns what the others gave, and names the one that was late. | [several mounts](../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md), landings 2 to 4; story H6 criteria 1 and 5 | core |
| [8](part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md) | On Postgres a delete, restore, move, copy, or destroy of a named trash path waits only for a call on the same subtree. | [the topology lock](../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md), [parents in path order](../2026-12-04-two-batches-that-bump-the-same-parents-take-their-row-locks-in-path-order/spec.md), eight first makes (from `origin/claude/kind-keller-2rolsb`) | core |
| [9](part-9-ten-thousand-moves-or-copies-are-bounded-statements-and-every-verb-has-a-pin.md) | A batch of 10,000 moves or copies sends a bounded number of statements, one bad row in 10,001 changes nothing, and every verb has a statement pin. | [the batch move](../2026-12-13-a-batch-move-sends-a-number-of-statements-that-does-not-grow-with-its-files/spec.md), [one bad row](../2026-11-25-a-batch-with-one-bad-row-writes-nothing-on-any-engine/spec.md), [the pool](../2026-12-04-postgres-storage-states-its-pool-and-what-a-burst-beyond-it-gets/spec.md), stories D4 and D7 criterion 3 | core |
| [10](part-10-a-tree-costs-what-it-returns-whatever-was-deleted-and-however-deep.md) | A `tree` costs what it returns, whatever was deleted at a path, however deep the folder goes, and on the sixth call as on the first. | [no deleted row](../2026-12-04-a-tree-by-a-named-caller-reads-no-deleted-row/spec.md), [a shallow page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md), [whole read rights](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md) | full |

"Core" is what 0.1.0 needs for its promise. "Full" is what completes this half. Both are meant for 0.1.0.

## The order, and what waits on what

| Part | Waits on | Why |
|---|---|---|
| 2 | nothing | It adds the kinds the next parts answer with. |
| 3 | 2 and 5 | It answers with `deployment` and `database_busy`. Its second attempt is safe only where every commit under `with_retry` is guarded, and the kernel store's guard is part 5's. |
| 4 | 2 | It answers with `corrupt`. |
| 5 | 2 | A forked storage answers a transient kind with `retryable=False`, and the line must follow the flag. |
| 6 | nothing | |
| 7 | 6 | It times the calls that part 6 has cut down and bounded. |
| 8 | nothing | |
| 9 | 8 | Both rewrite `transfer_rows`. Part 9 batches the statements part 8 has ordered. |
| 10 | 4 and 9 | It changes a table, so the digest must be there to hold it to a new number. It writes `depth` in every statement that writes `path`, and part 9 has by then replaced those of a move and a copy. |

Three rows can be built at once: 2, then 4 and 5, then 3; 6 then 7; 8 then 9, then 10. This is the order of building. Every part can be written from this page at once. Part 4 is best early, since every later change of a table in any spec is then held to a number of its own. Parts 3 and 5 both edit `core.py`, and part 3 lands second. Part 2 sets a flag at producers in files that other parts own; it changes no name or argument there, and a part built beside it merges those lines. Pull request 140 is open and changes the tables. Its branch holds the number 45, which `dev` holds for other tables. It and part 10 each take the next free number on landing, and the digest makes a missed number a failing test.

The release commit that part 11 of [spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) describes sets `COMMITTED_FORMAT_VERSION`, as the second step of the release. Part 4 writes the test that fails when the package's version is 0.1.0 or later and the constant is `None`, and names the reference page on a change of stored format, which spec 10's `documentation/reference/versioning.md` links to and restates none of.

## What each part owns

A name in this table is decided. A part that needs a name of another part uses it and does not define it.

| Part | Names, tables, arguments and functions | Files |
|---|---|---|
| 2 | `ErrorKind.deployment` = `vfs.unavailable.deployment` (class `never`), `ErrorKind.corrupt` = `vfs.unavailable.corrupt` (class `never`), `ErrorKind.database_busy` = `vfs.unavailable.busy` (class `transient`). `_error_line` and `_error_hint`. `UTCDateTime`, the column type that `_timestamp()` returns. The default of `retryable` in `classified`, the flag of every producer of a transient kind, and `ResultError.retry_class`. The kinds of the refusals that exist. `deployment`: a server too old and a missing vector function (`engine.py:598`, `:637`), the four refusals of `schemas.py`, the kernel store's refused privilege (`store.py:1072`), and a text encoding vfs cannot serve, which keeps `found` and `expected`: a UTF-16 SQLite file today, and `SQL_ASCII` when part 3 adds it. `corrupt`: the inconsistent store (`engine.py:729`) and `meta_row_missing` (`retention.py:106`). | `result_errors.py`, `results/render.py`, `models/rows.py` (`_timestamp` alone), `replays.py` where it adds a zone by hand (`cutoffs.py` is read and not changed), `engine.py`, `schemas.py`, `retention.py` and `kernel_store/store.py` (the kinds alone), `storage/backends/database/writes.py` (`_typed_cell` alone), `base.py` (`_STORAGE_AWAY`), `programs/caller_files.py` (`ERRNO_OF`), `shell/budgets.py` (`ended_fact`), the carriers of `mcp_servers/` (a `retryable` field alone), and each producer listed by the probe (its flag alone) |
| 3 | `ConnectRefused(SQLAlchemyError)` with `sqlstate`, raised by one wrapper on the engine's `raw_connection`. `LOST_CONNECTION_REDRIVES = 1`. The branches of `classify_failure` for a refused connect, a busy writer and a doubt with a code. The profile's `text_encoding_probe` for Postgres. The register of shared-memory databases in use. The schema in the SQLite settings. "The fault model" and "The gate" in the seam's docstring. | `core.py` (`__init__`, `with_retry`, `classify_failure`, `apply_file_settings` and the two SQLite listeners), `dialects.py`, `drivers.py`, `closing.py` (`SessionGate.in_hand`), `durability.py` (`probe_durability`), `engine.py` (`ensure_ready`, `install_extensions`, `_first_touch`, `_probe_text_encoding`, whose kind part 2 has set, `_probe_vector_function`, and the release in `close`), `schemas.py` (`first_touch_refusal`, and `is_unwrapped_privilege_refusal`, which goes), `kernel_store/store.py` (`_first_touch`, `_unavailable`, `_classify`), `params.py` (the rule `Encodable`), `backend.py` (one docstring paragraph), `storage/protocol.py` (docstring) |
| 4 | `SCHEMA_FORMAT_DIGEST`, `KERNEL_FORMAT_DIGEST`, `COMMITTED_FORMAT_VERSION` (`None` until the release sets it). `migrations.py` with `Migration(from_version, to_version, statements)` and `MIGRATIONS`. `DatabaseStorage.migrate()`, the optional protocol `SupportsMigrate`, and `migrate(path, *, authority=None)` on both faces, which joins `MANAGEMENT_METHODS`. `data["direction"]`, `store_newer` or `store_older`. | `models/rows.py` and `models/kernel_rows.py` (constants), `engine.py` (`ensure_ready`, `_first_touch`, `_provisioning_pass`, and the new `migrate`, `_migration_step` and `_prove_database`), `schemas.py` (`step_refusal` alone), `result_errors.py` (the hint of `schema_mismatch` and the docstring), `backend.py` (`migrate`), new `migrations.py`, `kernel_store/store.py` (`_format_refusal` alone), `storage/protocol.py` (the protocol alone), `base.py`, `sync.py` and `ops.py` (the method alone), `results/__init__.py` and `shell/unavailable.py` (the name `migrate` alone), `documentation/reference/stored-format.md` and `documentation/maintainers/change-the-stored-format.md`, which restate the rules of the old record 020 |
| 5 | The claim made inside `_held_index_lease`, released by token when it raises or is in doubt, and the release as one step that a cancellation does not enter. `HeldLease`. `src/vfs/cancellation.py` with `wait_out`, which `_wait_out` calls, and the body of `gather_settled`. `queues.py` with `LeavableQueuePool`. `StorageOpenedElsewhere(StorageClosed)` and `EngineCore._opened_in`. The kernel store's commit guard and what it says of a doubt. `KernelStore.upsert_many`, which `write_stamps` calls. The three steps of a slice, read, split and write, in `chunk_dirty` and `_chunk_pass`. How a body is decoded there stays with part 9 of the other half, and the second to land merges the first. | `maintenance.py` (the lease functions and `_chunk_pass`), `indexing.py` (`chunk_dirty` and what it calls to write), `attempts.py`, `closing.py`, `commits.py`, `oneconnection.py`, `queues.py` (new), `src/vfs/cancellation.py` (new), `core.py` (constructor and `close`), `engine.py` (the head of `ensure_ready` and of `close`), `kernel_store/store.py` (the commit, `record_after`, `upsert_many`, `warm_confirm`, the head of `_first_touch` and `close`), `kernel_store/behind.py` (`FlushOutcome`, `_settle` and `_flush_at_close`), `kernel_store/stamps.py` (the last statement of `write_stamps`), `listing.py` (the body of `gather_settled` alone) |
| 6 | `MOUNTED_ROOTS_AT_ONCE = 16`, a module constant. `src/vfs/gathering.py`, the new home of `gather_settled` and `PathFilters`. Which roots a page asks, in `cursor.py`. | `listing.py`, `cursor.py`, `base.py` (`ls`, `tree`, `glob`, `_route_single`, `_route_fanout`, `_glob_dispatches`, `_dispatch_grouped_paths`, `_dispatch_grouped_slot`, `_dispatch_entry`, `_dispatch_read`, `_probe_location`, the new `_page_heads`, and the field `told` of `_Dispatches`), one import in `src/vfs/mcp_servers/fanout.py`, `LAYERS` in `tests/lint/test_code_shape.py` |
| 7 | `timeout=` on `add_mount` and `update_mount`, `mount_timeout=` on the constructor, default `MOUNT_TIMEOUT = 30.0`. `Mount.timeout`. `timed=` on `MountListing.called`. The class that keeps late calls, checks and marks, `LateCalls`, in `mounts.py`, with the constants `LINE_RESERVE` and `CHECK_WAIT`. `TIMEOUT_KEY`, the data key `timeout_ms`, and the first producer of `retry_after_ms`. `line_deadline` and `current_line_deadline` in `deadline.py`. | `mounts.py`, `listing.py` (`called`, `_heads`, `tree`, the new `several`, and what hands `timed=` on), `cursor.py` (`reaches`, `served`), `base.py` (the three signatures, `close`, and the routes of `tree`, `glob`, `grep` and `search`), `sync.py`, `deadline.py`, `shell/host.py`, `programs/limits.py`, `call_log.py`, `result_errors.py` (a docstring) |
| 8 | `lock_anchors` and `lock_roots` in `serialized.py`, and `bump_parents`, the one function that bumps parents for topology verbs. `hold_subtrees`, `prove_held`, `lock_parents` and `ParentBump` beside them. Guards on every topology claim. The lock order: ascending path in `"C"` order. | `serialized.py`, `topology.py`, `trash.py`, `edges.py`, `writes.py` (`_bump_by_values` alone), `membership.py` (the share-level form of `locked_lookup`), `segments.py` (the segment repair's lock), `dialects.py` (the level of `lock_rows`, and the profile field `subtree_locks`; part 3 edits this file too), `acceptance.py` (the level of `_lock_entry`), `labels.py` (`lock_relabel_rows` and the order of `Relabeller.step`), `retention.py` (one line of `reclaim_orphans`), `backend.py` (`restore`, `_settled`, which sets the isolation level of a relabel step, `_grant_write`, and `_seal_tmp` and `_seal_home`, which become one `_seal`, for the first makes) |
| 9 | `EXPECTED_STATEMENTS` in `tests/support/statement_budgets.py`. `AtomicityRows` in `tests/support/atomicity_contract.py` and `full_image` in `tests/support/images.py`. The set-based body of `transfer_rows`. The pages `run-vfs-on-sqlite.md` and `run-vfs-on-postgres.md`. | `topology.py`, `serialized.py` (`claim_values`, `parent_of`), `edges.py` (`repoint_fs_rows`), `segments.py` (the body of `move_postings`), `versions.py` (the two mints of a copy), `ranges.py` (`beneath_each`, `counted_beneath`), `rights.py` (the body of `WriteGate.subtrees`), `authorized.py` (`admit_beneath`, `admit_destinations`, `destination_postures`), `labels.py` (`postures_beneath_each`), tests, the docstring of `postgres.py`, `documentation/how-to/`, `documentation/navigation.json` |
| 10 | `entry.depth`, a small integer, never null, and three partial indexes over the live rows, on `depth, path`, on `0 + everyone_level, path` and on `'' \|\| owner_id, path`. The `side` argument of `visible_entries`, `visible_entries_through`, `Visibility.entries` and `Visibility.narrow`. `visible_page` and `PageWindow`. `range_settings`, renamed `read_settings` and sent by `_rows`. | `models/rows.py`, `ranges.py`, `listings.py`, `backend.py` (`_rows`), `rights.py` (`prepare`, which sends the settings today), `caller_rights.py`, `descent.py`, `dialects.py`, `search.py`, `lexical.py`, every writer of `path` |

Database files are under `src/vfs/storage/backends/database/`, and the rest under `src/vfs/`. A part that finds it must edit another part's function says so in its own spec and leaves the function's name and arguments as they are.

## What each part rules that its source left

**Part 2.** The flag is made to agree with the kind first, and then the line follows the flag.

- `classified` takes `retryable: bool | None = None`. `None` gives true where the kind's class is `transient` and false elsewhere.
- A producer of a transient kind that no retry can clear passes `False`, or moves to a kind of class `never`. The producers that leave the default today are read one at a time in this part, and its spec lists each with its side. They are the 56 that the probe lists, and the 18 calls it lists that choose their kind while running.
- A closed file system passes `False`. So does a stored text that cannot be decoded, since `slice_rows` in `src/vfs/storage/slicing.py` reads the false flag as a body that was not verified.
- When the flag is false on a kind whose class is `transient`, the line reads `retry: never`, the kind's hint gives way to the `never` hint, and `ResultError.retry_class` answers `never` too.
- A kind of class `refresh` keeps its own line, since its advice is not to send the same call again. A `conflict` keeps its flag as each producer sets it.

Three child kinds are added so that a program can branch without reading the flag. An older reader sees each as `vfs.unavailable`, its parent, by the rule of longest known prefix. The test that pins the number of kinds moves from 31 to 34 (`tests/results/test_execution.py:74`). Every time is UTC with its zone. The zone is put on at the column type, once, and the DDL does not change.

**Part 3.**

- One wrapper on the synchronous engine's `raw_connection` turns a driver's refusal into `ConnectRefused`, because a `do_connect` listener misses a pool the application made and a connection cut while it is being set up. It is a `SQLAlchemyError`, so every handler that exists already catches it.
- The SQLSTATE decides the kind and the driver's message never does. Class `28`, `3D000` and `42501` are `deployment`. `42501` is judged before the statement defects, so a privilege withdrawn from a mount that already serves is `deployment` too, and not `vfs.internal`. Any other code of class `22`, `42` or `0A`, a certificate that is not accepted, and an argument that the driver itself refuses are `deployment` too. `53300` and everything else, a failure of the application's own code inside the connect included, are `backend_unavailable`, retryable. psycopg gives no code for a refused connect, so it answers `backend_unavailable` there, and the reference page says so.
- A lost connection seen before the commit began is run once more, whole. Nothing of the first attempt can have landed. A second loss is answered as today. A doubt is never run again. The commits of first touch and of the schema step stay bare, because a second run finds what the first made.
- The SQLite writer that never came free is `database_busy` and not `conflict`. No row changed under the caller, and "read it again" is the wrong advice. The wait stays at four tries of five seconds, and a batch does not give up the writer half way.
- `SQL_ASCII` is refused at first touch as `deployment`. The profile's `text_encoding_probe`, which SQLite has, is set to `SHOW server_encoding` for Postgres. The function keeps its answer for both engines. No other Postgres encoding is refused, since the server converts each to UTF-8.
- A second storage on one shared-memory database is refused at its first touch as `deployment`, while the first is open. One storage on such a database is served as today. Shared memory means SQLite's shared cache. Two storages on one `memdb` database are served where its URL asks for no shared cache.

**Part 4.** The answer keeps the kind `vfs.unavailable.schema` and gains `direction`. An older store with a registered path is told to run `migrate()`. An older store with none is told to re-provision. A newer store is told to upgrade vfs. A meta table with no row beside other rows, more than one row, or a number that is no integer, is `corrupt`. First touch never migrates by itself. `migrate()` runs the steps in one transaction for each step, under the writer that first touch takes. It runs before first touch has accepted the store. On a face it takes one mount point and needs `read_write` there, as `install_extensions` does (`src/vfs/base.py:1008`). The storage that holds the mount point judges that right, and the root judges its own. A store that is itself of an older format cannot judge, so the system actor migrates it, and the refusal of a named caller says so. `COMMITTED_FORMAT_VERSION` starts as `None`, and while it is `None` a bump needs no migration. The release sets it once, and from then a bump with no entry in `MIGRATIONS` fails a test. The statements of every format from the committed one on are kept in `tests/fixtures/stored_formats/`, and a test migrates each to the tables of a new store. The pull request that cuts 0.1.0 sets it, by the steps that part 11 of [the release plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) writes. A test that reads the package's version fails when the version is 0.1.0 or later and the constant is `None`. The version is 0.0.22 today.

The kernel store's refusal gains the same `direction`, and a newer store is told to upgrade vfs and never to drop its tables. No step is registered for the kernel store, and `migrate()` does not touch it. An older one keeps today's remedy. A registry there can be added later.

**Part 5.** A second cancellation is delivered at the caller's next `await`. A checkout that is still in the pool's queue ends at the cancellation. The fork spec's nine decisions stand as written. A kernel-store commit in doubt raises `KernelStoreUnavailable` with `vfs.unavailable.in_doubt` and is not run again. The behind writer sends rows again only for a kind that has a key, and otherwise counts them as lost. The warning of `record_after` says "may or may not have been written". A wide flush of stamps goes through a new `KernelStore.upsert_many`, one single-row statement run by the driver for each row, so nothing wide is compiled on the event loop and no flush waits for a worker while it holds a writer; `upsert_rows` is unchanged. The close test's cause is found before its budget is touched. The side files are taken the same way: the connections each engine holds when `close()` returns are counted before anything is changed.

A slice of an index pass becomes three steps, on both engines. A transaction that is no writer reads the bodies and ends. The split runs with no transaction open. The leased and fenced transaction then writes. The write step writes chunk rows and links for the entries whose flag it has just turned, under the guard on version, on path and on being live, and for no other. An edit, a delete or a purge in between therefore leaves nothing of the old text behind, and the next pass takes what is still pending. A retry of the write keeps the split it has. Each race the source lists is a test on both engines.

**Part 6.** The rule is read again in full before any fix, and each listed defect is run on `dev` first. A storage is asked for the page plus the number of mount paths beneath the root, in place of a second question. The bound of 16 roots at once is a constant and not an argument, since an argument can be added later. A page is cut first, and then only the mounted roots whose mount points are on it are asked, so each root is asked once in a drain.

**Part 7.** The third draft of its source was reviewed "Fit to build", and its decisions 1 to 9 and 11 stand. Its landings 2, 3 and 4 are one pull request. Decision 10, a timeout that crosses a hop, stays out until a storage wraps a kernel. The deeper `tree` of a mount is asked only after that mount's root has answered, except on a page with a `limit` from a storage that pages itself, where the mount's own page call is the timed call (part 6, decision 14). A write is never timed.

**Part 8.** Both landings of its source are built in one pull request, the guards in the first commit and the locks in the second. The parent bump of a plain write takes its row locks in the same path order as a topology verb. The reason is not the deadlock between two writes, which no probe has shown. It is that two kinds of verb which lock the same rows need one order between them. `delete_by_life` takes anchors and roots as a delete does, and `purge_slice` takes them for the folder it names as a `destroy` does, since each names a path. A destroy and `purge_slice` take a root and no anchors, since they change deleted rows alone. The three slices of the retention pass, `destroy_expired_roots`, `reclaim_orphans` and `reclaim_history`, name no path and keep the mount lock. Each is safe beside a verb that no longer takes it. `destroy_expired_roots` is safe by its guard on the deleted side, and by a proof that it removed every row it reports, since a restore can take a row out of the set before the purge collects it. `reclaim_orphans` is safe by its proof that no entry has the id, and `reclaim_history` because a new history row is younger than the cutoff. One counted test for each shows that. A restore proves every row it brings back beneath a root, because no live directory stands above a delete set. A relabel step waits for its rows before it takes the lock on rights, so a grant elsewhere never waits for a batch.

On `dev` today a relabel step that loses its transaction is run again without its chunk, and leaves rows at their old, open level after `set_posture` answers success (EXECUTED, [the redriven relabel step](probes/part-8/after-review/what_a_redriven_relabel_step_skips_output.md)). Part 8 repairs it in its decision 14. It is a fault of rights and may be landed alone, before the part.

The eight first makes are a commit of their own, the last. They start with the cause: the attempts each call used are counted under load, and the remedy follows from that count. The cause is counted: every loser of the lock on rights runs again, and each writes the posture once more. The seal reads the posture before it asks for that lock, and goes on where one stands.

**Part 9.** `copy` is batched with `move`, because the probe shows it is worse and one function serves both. A batch is cut into runs, and each run is one set of statements. A pair starts a new run where its source meets an earlier destination, or its destination meets an earlier source or destination, so its answer is the one it gets today. Two paths meet when they are equal or one lies beneath the other. Two sources that meet do not cut, so one template copied to 10,000 places is one run. The bound is for each run, and 10,000 independent pairs are one run. Pins are written for the key lists that `membership_budget` cuts today. A crash injected at every mutating statement is left out, and the bad row in 10,001 stays. The pool's sizes are stated and do not change. The pins of `grep`, `glob` and `search` are written at the counts of the tree on the day part 9 lands. A part of the other half that changes a count changes the formula in the same pull request. The page for Postgres says that a transaction pooler, a proxy that lends one server connection for one transaction at a time, is not served in 0.1.0. It names a direct connection or a pooler in session mode.

**Part 10.** The side is an argument with no default, so no caller can forget it. The callers in `listings.py`, `search.py` and `lexical.py` pass the side they mean; `traverse.py` no longer reads the visible set. A named caller's page works out every visible row of the folder today, so the page's key, limit and level are pushed into each branch of a new read, `visible_page`. A page under `max_depth` reads one stream for each level. The planner settings are sent in the transaction of every Postgres read of a verb, whole rights or not, and not in the reads of an index pass. The cost of a named caller's `tree` is also counted on Postgres with no statistics gathered, since a draft on an unmerged branch found one that read millions of blocks for 4,000 files. If the count on `dev` agrees, this part drives that statement by key.

## Cost at the reference deployment

The multipliers are those of [AGENTS.md](../../AGENTS.md): 150,000 verb calls and about 1,050,000 file writes a day, about three reads to each write, 20 calls a second at peak.

| Part | Rides on | Arithmetic | Verdict |
|---|---|---|---|
| 2 | an answer | One zone put on each time read. No statement. | nothing |
| 3 | a connect, a first touch, a cut | One small statement at first touch. One more attempt for a call whose connection was cut. After a restart of the server at peak, that is one more attempt for each call in flight, about 20. | nothing |
| 4 | a first touch | One comparison more. A migration is a person's act and is paid once. | nothing |
| 5 | a session | One read of the process id. No statement. | nothing |
| 5, the slice | an index visit | One more short transaction for each slice. 11,000,000 visits a day in slices of at most 256 entries are about 43,000 transactions, and more where the byte bound cuts first. One locking read for each slice, about 43,000 statements a day. In return no write waits for a split. | pays |
| 6 | a page over mounts | Two roots over 34 pages are 68 questions today, and about 2 after. | saves |
| 7 | a read over mounts | One task and one timer for each timed call. No statement, with or without a limit, but for one `stat` of each mount entered by a `tree` that shows no heads and is not a page with a `limit` from a storage that pages itself, and one `stat` of a mount's root as the check after a late call or a slow failure. | nothing |
| 8 | a topology call | Two locking reads for each chunk of 32,668 paths, in place of one lock statement. 5,000 deletes a day make about 5,000 statements more. In return a rival no longer waits for a batch's body. | pays |
| 8, the parent bump | a write that creates | One locking read for each chunk of parents, in path order, and none where a call bumps one parent, since one row has no order. A nightly batch pays one; a single-file write pays none. | nothing |
| 9 | a batch move or copy | 10,000 moves are 120,012 statements today and 10,000 copies are 140,011, by the measured slope. After, each is a fixed number for each chunk of a run, and 10,000 independent pairs are one run. A batch whose every pair depends on the one before it still pays for each pair. | saves |
| 10, side | a named `tree` | One path deleted 1,000 times a day for a year holds 365,000 rows, and one `tree` across it visits them all today. After, none. | saves |
| 10, depth | a file write, an index visit | Two bytes a row, 20 MB at 10,000,000 files, and three new indexes over the live rows: about 1.1 GB for the depth, and about 3.5 GB for the everyone level and the owner (part 10, decision 3; 106, 173 and 173 bytes an entry, measured at 20,000 files and INFERRED at 10,000,000). Three more index entries for each new or moved row, and on Postgres at most three more for each row an index pass stamps. A directory's move already rewrites every descendant. | pays |
| 10, settings | a Postgres read with whole rights | One short statement for each read, at most about 112,000 a day if every caller had whole rights. | pays |

The slice of part 5, and on Postgres the index entries of part 10, are the only work added to an index visit or to the rebuild. No part adds a lock that a read waits for.

## Earlier decisions this work reverses

- **Archived spec 057, rule 7: the line prints the kind's class.** Part 2 reverses it, with the tests of `TestRetryableFlag` and `test_errors_append_after_body_on_partial_success`. The reason is the line that says "retry shortly" beside `retryable=False`.
- **`classified` builds an error with a false flag unless it is told otherwise.** Part 2 makes the default follow the kind.
- **A lost connection answers after one attempt.** Part 3 changes it to two, before a commit only. The tests in `tests/storage/database/test_commits.py` that cut one attempt move with it.
- **A SQLite writer that never came free is a `conflict`.** Part 3 makes it `vfs.unavailable.busy`.
- **A privilege refused inside a running verb is `vfs.internal`.** Part 3 makes it `deployment`.
- **One lock for each mount serializes the topology verbs.** Part 8 ends it on Postgres, for all but the retention pass.
- **Story H6 criterion 1 gives the call a `deadline=`.** Part 7 gives the mount a `timeout=`. Criterion 2, a refusal of a deadline on a change, then has nothing to refuse.
- **ADR 020 names `0.1.0b1` as the commitment point.** There is no beta. The record is no longer a page of the project; part 4 states its rules, with 0.1.0 as the commitment point, on `documentation/maintainers/change-the-stored-format.md`.

## What is left out, and where it goes

| Left out | Where it goes |
|---|---|
| [A small insert on Postgres sent as an insert](../2026-12-04-a-small-insert-on-postgres-goes-as-an-insert-not-a-copy/spec.md) | After 0.1.0. It changes no name and no answer. Its spec stands. |
| A crash injected at every mutating statement, K7 criterion 2 | After 0.1.0, as the plan of record's cut list says. |
| Verbs derived for a storage that lacks them, K7 criterion 5 | Spec 10, with the smallest surface of a storage. |
| `cancel(ticket)` and `cancel(run_id)`, H6 criterion 4 | Spec 3, with interrupts. |
| [SQLAlchemy 2.1](../2026-12-23-vfs-runs-on-sqlalchemy-2-1/spec.md) and [one model for every stored row](../2026-12-23-the-row-model-builds-every-stored-row/spec.md) | After 0.1.0. The version cap stands. |
| The three other directories of `origin/claude/kind-keller-2rolsb` | Part 8 takes the eight first makes. A host that closes its root is a change of rights, for spec 10 to place. The order of the open pull requests is out of date. |
| [A deep text window](../2026-12-16-a-deep-text-window-reads-only-its-own-bytes/spec.md) | After 0.1.0. It changes a cost and no name or answer. If it changes how a text is stored, `migrate()` carries a store across. Its spec stands. |
| The draft of 2026-12-10 on `origin/claude/cool-dijkstra-cxradg`, an unavailable error that no retry clears | Part 2 takes its list of producers and not its first decision, that the line stays with the kind. |
| The transaction pooler, the engine's worker pool and the rights cache, three drafts on `origin/claude/pensive-pasteur-uxfqb3` | After 0.1.0. Part 9's page for Postgres says so of the pooler. |
| `tree` and `search` before the store is analyzed, a draft on `origin/claude/pensive-pasteur-uxfqb3` | Part 10 counts its `tree`. Its `search` serves part 5 of the other half. |
| A listing that drops its hidden children in the statement, the benchmark's blind spots, and the embed tests under coverage of one module, three drafts on `origin/claude/pensive-pasteur-uxfqb3` | After 0.1.0. None changes an answer. |
| The four directories of `origin/claude/gifted-allen-vvp3zd` | None is taken. Glob over both sides of the tombstone, every deletion of a path, grep and search in the trash, and the versions of a deleted file all serve spec 7. |

## Choices to confirm

1. **Is spec 9 one spec or two?** The side taken: two plans in two directories, built side by side. They share little code and are read through different lenses. The other side joins them in one plan of about 18 parts.
2. **A mount's `timeout=` or a call's `deadline=`?** The side taken: the mount's. A `deadline=` can be added to any verb later and breaks nothing. The other side is what story H6 says, and it lets one caller wait less than another.
3. **Does a mount have a time limit when none is given?** The side taken: yes, 30 seconds, for reads that wait on several mounts. The other side sets none, and one dead mount then hangs every `ls("/")` until each host sets a number.
4. **Does a crash injected at every mutating statement stay in 0.1.0?** The side taken: no. The bad row in 10,001 and the commit guards are kept. It is a test and changes no name, so it can come later.
5. **What is the schema's life across versions?** The side taken: a direction on the refusal, a kind for a damaged store, a registry of steps and an explicit `migrate()`. The committed number is the one 0.1.0 ships. The other side ships the refusal alone and leaves the registry to 0.2, and then the first bump after the release strands every store. The method is a public name, and the release plan's list takes it.
6. **Does the error line follow the flag?** The side taken: yes, which reverses an archived rule. The other side leaves the line on the kind and moves every such refusal to a kind of class `never`. The side taken also makes the flag true by default for a kind that a retry can clear.
7. **Are three child kinds of `vfs.unavailable` added before the names freeze?** The side taken: yes, `deployment`, `corrupt` and `busy`. A child kind can be added later too, but an answer that changes its kind after the release breaks a caller who matches it.
8. **Is a busy SQLite writer `vfs.unavailable.busy` or `vfs.conflict`?** The side taken: `vfs.unavailable.busy`, after the same wait as today.
9. **Is a call whose connection was cut before its commit run once more by vfs?** The side taken: yes, once. The other side keeps today's answer, and every idle cut costs the caller one refused call.
10. **Is a `SQL_ASCII` database refused, or only documented?** The side taken: refused at first touch. A refusal can be lifted later. A store that was accepted cannot be refused later without stranding it.
11. **Is every time on an answer UTC with its zone?** The side taken: yes, on both engines. The other side gives no zone anywhere, which a caller must then guess.
12. **Is the stored `depth` column in 0.1.0?** The side taken: yes. It changes no name, and it changes a table. Before the release that costs a number. After it, that costs a migration of every row.
13. **Is a file system opened before a fork refused in the child in 0.1.0?** The side taken: yes. Today the child can hang, and a refusal loses nothing.
14. **Is a transaction pooler in front of Postgres served in 0.1.0?** The side taken: no, and the page for Postgres says so. A draft records that asyncpg fails under concurrency behind one. Serving it can be added later. The other side puts an engine leg behind a pooler and holds every later design to leaving nothing on a connection.
15. **Does `migrate()` also move the kernel's own tables?** The side taken: no. Its refusal says which side is older, and a registry can be added later. The other side carries sessions, jobs and the log across a change of format, where today they are dropped.
16. **Is a mount's time limit cut by the deadline of the line a call runs in?** The side taken by part 7: yes, because a line over MCP has 10 seconds and the default limit is 30. Such a cut sets no mark itself, and starts a check of the mount. The other side leaves the two numbers apart, and one dead mount then ends every line over the whole tree with no rows and no name.

## Not checked

- No probe ran on Postgres 15, 17, 18 or 19, or on a network. CI has the five legs.
- The probe held a delete at a seam in place of a delete of 10,000 rows. It shows who waits and not for how long.
- The growth of `move` and `copy` was counted to 200 files on SQLite. The figures at 10,000 are the same slope, INFERRED.
- The step counts of `tree` are SQLite's. The same growth on Postgres is INFERRED from the shared predicate.
- Whether psycopg gives a code for a refused connect in any version was not read. The probe saw none in the installed one.
- Part 6's source lists its defects against an older tree, and none was run again here but the count of root questions.
- The size of the three indexes of part 10 at 10,000,000 rows was not measured.
- A write beside a batch on SQLite was not run again. Its twenty seconds are the source's.
- The other half's plan leaves the split of text to this one, and part 5 takes it. The waits its source measured were not run again.
- Which of the producers listed by the probe a retry can clear was not judged here. Part 2 reads each.
- That `42501` inside a running verb answers `vfs.internal` is READ and was not run.
- The drafts on unmerged branches were read and not run. A `tree` with no statistics was counted on `dev` by [part 10's probe](probes/part-10/a_store_with_no_statistics_and_many_grants_output.md): 4,322,403 rows visited for five rows returned from a store of about 1,200.

## One line

Nine parts leave a caller waiting only for its own work, on SQLite and on Postgres, and turn every way that work can end into an answer that says what to do next.
