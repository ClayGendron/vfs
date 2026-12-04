# Spec review: An append keeps only what it added

Reviewed: [the spec](../spec.md) at `bd9bc4d1` on `dev`, unchanged there since it was written on 2026-11-21. This review was written in the same pass that was to build the spec, so it is not a fresh reading; it was given the spec, the three choices under "Choices to confirm" as already ruled on the recommended side, and the live tree, and no account of how the spec was written. Read with it: [the review it comes from](../../../context/reviews/2026-11-20-write-takes-preconditions-and-an-append-code-review.md) at findings M2 and M3 (`:61-62`, `:138-139`), [the write-preconditions spec](../../2026-11-20-write-takes-preconditions-and-an-append/spec.md), [the archived draft](../../../context/specifications/archive/174-write-preconditions-and-the-guarded-append/spec.md), the four history specs that name this one ([180-1](../../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md), [180-2](../../2026-11-25-any-prior-version-of-a-file-is-read-back-whole-and-verified-by-its-hash/spec.md), [180-3](../../2026-11-25-the-full-index-pass-packs-cold-history-into-snapshots-and-verified-forward-diffs/spec.md), [the rewind spec](../../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md)), [the interrupted-line spec](../../2026-11-22-an-interrupted-line-replays-its-replies/spec.md), [the backlog ranking](../../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md), [the constitution](../../../context/standards/constitution.md) and `AGENTS.md`.

Probes run, all on `bd9bc4d1` through `uv`: (1) 200 appends of 10 bytes to a 10,001-byte file on in-memory SQLite keep 200 version rows holding 2,199,200 bytes of text, as M2 measured; (2) `bob` at `add` on `/inbox` appends `b"\xff"` to `carol`'s `/inbox/carol.md`, the append succeeds and `carol`'s read returns `content` `None`, as M3 measured; (3) 20 concurrent one-line edits of one 20-line file on Postgres 19 keep 9 and refuse 11 with retryable `vfs.conflict`, and the body holds exactly the 9 kept edits, so none is lost in silence; (4) a grep of `src/` finds no statement that reads `vfs_versions`: the only statements naming it are the mint's inserts (`src/vfs/storage/backends/database/versions.py:153-156`) and the trash sweep's delete (`src/vfs/storage/backends/database/trash.py:675`). Not reached: a run of decision 3's lock on Postgres, since nothing was built.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Has the vid or kernel-store landing moved what the spec cites?** READ: the spec cites no line of code. Its claims were checked against `bd9bc4d1` instead: the append still locks its row with `locked_lookup` and then reads its body (`src/vfs/storage/backends/database/writes.py:365-366`), runs under the topology runner at `READ COMMITTED` on Postgres (`src/vfs/storage/backends/database/backend.py:1501-1508`, `src/vfs/storage/backends/database/dialects.py:424-425`), and its docstring states the whole-body cost (`writes.py:356-360`). `edit` takes no row lock and runs at the op snapshot, `REPEATABLE READ` on Postgres (`backend.py:787-818`, `dialects.py:424`). The mint keeps the whole replaced body (`versions.py:1-15`). The problems stand as stated but for the engines named (M1).

## Decisions, one line each

1. Decision 1: does not hold as written: no read of an old version exists on `dev` (EXECUTED, probe 4), so "a read of an old version replays the appends" names a reader that four unbuilt specs are still to build, and the row form it implies collides with what they decide (H1); its Cost is not reachable under the chain bound those readers plan (H2).
2. Decision 2: holds in intent, but its line "a non-owner" disagrees with the spec's own outcome, "a caller who holds only `add`", and its error kind `invalid` adds a rule beside the ladder that already judges a body replacement (M3).
3. Decision 3: holds for an edit of one target; for an edit of many targets a lock taken first is held through the batch's body, and the lock needs the edit moved off the op snapshot; neither is recorded (H3).
4. Decision 4: overtaken: the draft is at `context/specifications/archive/174-write-preconditions-and-the-guarded-append/` marked replaced, and its notes for the shell, the WASI host and the adapters were carried by the backlog conversion (M2).

## Acceptance criteria, countable as written

1. "The bytes a series of appends keeps": countable, names no test node (M4).
2. "The statements a read of an old version sends": not countable on `dev`, which has no such read (H1).
3. "20 concurrent edits keep 20 edits on the Postgres leg": countable, names no test node, and has no leak test that a read returns while an edit holds its lock (M4).
4. Decision 2 has no criterion at all (M4).

## The tests and the scope

- Scope: not one landing on `dev` as it stands. Decisions 2 and 3 touch `writes.py`, `backend.py` and the ladder and can land now; decision 1 waits for a history reader that is specified and not built (M5).
- Depends on: [the write-preconditions spec](../../2026-11-20-write-takes-preconditions-and-an-append/spec.md), built; [180-2](../../2026-11-25-any-prior-version-of-a-file-is-read-back-whole-and-verified-by-its-hash/spec.md) decision 6 and the rewind spec's decision 5 reader, specified and not built; [180-1](../../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md) decision 5, which rewrites the mint, specified and not built. The spec names only the first.

## Scale and the production posture

- Decision 1 adds, per append, one bounded metadata seek of the rows below the replaced version (at most `SNAPSHOT_INTERVAL` rows, one statement) and a hash of a prefix of a body already in hand; it rides the per-file-write multiplier on appends only (INFERRED from the fixed design under H1).
- Decision 3 adds one locking read per one-target edit, one statement of one key; it rides the per-verb-call multiplier on edits, about one call in eight at the reference deployment's three reads per write (INFERRED).
- An edit of many targets that locked every target first would hold up to 10,000 row locks from its snapshot read through the matching on the worker to its commit: the batch's body, which `AGENTS.md` "Per lock" forbids for a lock other callers need (H3).
- No statement grows with batch size in any decision as fixed: the locking read of one target is one key, and the many-target edit keeps today's chunked statements (READ, `writes.py:308-320`).
- Reads never wait: a Postgres `SELECT` takes no row lock, and SQLite readers in WAL never wait on the writer (READ, `dialects.py:518-530`; INFERRED for the engines' MVCC).

## Constitution and AGENTS.md checks

- Primitives: Entry and Revision; no sixth thing.
- Article 5, "writes declare their conflict mode": decision 3 changes `edit` from revision-guarded to serialized on its row for one target; the departure is to be named in the spec (H3).
- Posture: the lock rule holds only with the one-target scope of H3; no numpy, no designed cap, counts not clocks.

## Premortem

1. Tail rows land before any reader decodes them, and the rewind or a resumed line refuses every version an append left, as the rewind spec's `:300` and the interrupted-line spec's `:57` already say it would (H1).
2. An ETL edit of 10,000 files on Postgres locks every row first, and each caller's single-file write to one of them waits for the whole batch's matching (H3).
3. The Cost's "about 2 KB" is promised to a caller and the built history is about a hundred times that, because the planned reader bounds a chain at `SNAPSHOT_INTERVAL` rows (H2).

## Findings, most severe first

1. **H1. Decision 1 rests on a history read that is not on `dev`, and its row form is shared with four unbuilt specs** ([Decisions](../spec.md#decisions), [Tests](../spec.md#tests)): no code reads `vfs_versions` (EXECUTED, probe 4); 180-2 decision 6 is to decode a forward chain with `LIMIT SNAPSHOT_INTERVAL` and refuse a longer one as an integrity fault; the rewind spec answers `not_found` for any row with `is_snapshot` false (`:300`), and the interrupted-line spec turns that into a refused resume (`:57`); 180-1 decision 5 rewrites the mint into a live head row completed on replacement; and the `Version` class refuses a bytes version that is not a snapshot (`src/vfs/models/version.py:138-140`, `src/vfs/models/rows.py:548`). Consequence if built now: rows that no reader on `dev` reads, which the planned readers refuse. Fix text: Builds on names 180-2 decision 6, the rewind spec's decision 5, 180-1 decision 5 and the interrupted-line spec's decision 15 with their states, and decision 1 is built after 180-2's reader lands, as an extension of that reader; decision 1 states its row form (a tail row: `is_snapshot` false, `version_diff` null, the tail in `content` or `data`, its offset the size of the row below it, minted only when the replaced body's prefix of that size hashes to that row's `content_hash`) and names its departure from "a bytes version is always a snapshot".
2. **H2. The cadence of whole rows is undecided, and the Cost's figure is not reachable under the planned reader** ([Cost](../spec.md#cost), [Not checked](../spec.md#not-checked)): "how many appends a full version should be kept after" is left to the build; with a whole row every `SNAPSHOT_INTERVAL` = 10 rows (`src/vfs/models/versioning.py:23`), the bound 180-2 decision 6 seeks by, the measured series keeps 20 whole rows of about 11 KB and 180 tails of 10 bytes, about 222 KB, not about 2 KB (INFERRED from probe 1). Consequence if built: the build picks a number silently and the Cost promises a hundredfold more than it gives. Fix text: "A whole row is kept when the row below the replaced version is whole and `SNAPSHOT_INTERVAL - 1` tail rows stand above it, or when no row stands below, so the chain a reader decodes is the one 180-2 decision 6 bounds. The measured series keeps about 222 KB, a tenth of today's 2.2 MB; history still grows with the file's size divided by ten per append, and a chain bounded in bytes rather than rows is the direction past it."
3. **H3. Decision 3 does not say what an edit of many targets locks, nor at what isolation the lock is read** ([Decisions](../spec.md#decisions), [Not checked](../spec.md#not-checked)): `edit_rows` takes a list of targets (`writes.py:281-320`); a lock taken first on each is held through the snapshot read, the matching on the worker and the commit, which for 10,000 targets is the batch's body; and at Postgres's op snapshot, `REPEATABLE READ`, taken before the wait, a locking read of a row a rival committed raises a serialization failure instead of reading the winner's body, which is why the append runs at `READ COMMITTED` (READ, `backend.py:1501-1507`; INFERRED for the engine's rule). Consequence if built as written: either a lock other callers need is held for a batch's body, or the lock does not make a loser apply to the winner's body. Fix text: "An edit of one target runs under the append's runner and locks its row with `locked_lookup` before its snapshot read; an edit of more than one target keeps the op snapshot and the version guard. Behind the lock, on Postgres, queue only the calls that update or lock that same entry row: a `write`, `edit`, append, `delete`, `move` or `copy` onto that file; no read, list, glob, grep or search queues, since a plain `SELECT` takes no row lock. On SQLite nothing changes: `FOR UPDATE` renders as nothing and every writer already waits for the one writer lock, which readers in WAL never wait on." The many-target side is entered under Choices to confirm.
4. **M1. The problem names engines `dev` no longer serves** ([The problem](../spec.md#the-problem)): MariaDB, SQL Server and Oracle were dropped (READ, [the two-engine spec](../../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md)), and the Postgres claim was "read, and not run". Closes with the bullet restated from probe 3: on Postgres 19, 20 concurrent edits of one file keep 9 and refuse 11 with retryable `vfs.conflict`, and none is lost; on SQLite all 20 are kept.
5. **M2. Decision 4 is already done another way** ([Decisions](../spec.md#decisions)): the draft is archived and marked replaced (READ, `context/specifications/archive/174-write-preconditions-and-the-guarded-append/spec.md:3`), and the backlog conversion split it into four units whose consumers name the built spec (READ, `agents/2026-11-25-the-backlog-converted/units.md:169-176`, `agents/2026-11-25-the-backlog-converted/reassessment/shell.md:49`). Closes with decision 4 and its problem bullet removed and the archive named under Builds on.
6. **M3. Decision 2's line and kind** ([Decisions](../spec.md#decisions)): "a non-owner's append" refuses a `contribute` holder who may replace the same body with a `write`, while the outcome names "a caller who holds only `add`"; and `invalid` adds a second rule beside the ladder, where a body replacement is already judged at the write's rung, `contribute`, with the owner floor (READ, `src/vfs/ops.py:139-142`, `:160`, `:183-185`). Closes with: "An append whose joined body would change the row's source is judged at the rung of a `write` over that row, `contribute` or the owner floor, and is refused `permission_denied` below it, before any statement changes a row", a contract row for it on both legs, and `documentation/reference/access-levels.md:41` saying so.
7. **M4. No test is named by node, and decision 2 has none** ([Tests](../spec.md#tests)). Closes with each behaviour named by file and node, a leak test that a read and a write of another file return while an edit holds its lock, and a mutation that each goes red under.
8. **M5. The spec is two landings** ([Scope](../spec.md#scope)): decisions 2 and 3 can land on `dev` now; decision 1 waits for 180-2's reader (H1). The backlog ranking says the same: "the edit lock and the bytes-flip refusal change behaviour and are cheap, while delta versions could slip" (READ, `agents/2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md:50`). Cut proposed: decisions 2 and 3 as this unit's pull request; decision 1 as a spec of its own built with or after 180-2. Closes with a ruling on the cut.

## Checked and found clean

The outcome's three behaviours against the probes: each problem stands at `bd9bc4d1` (EXECUTED, probes 1 to 3). The append's lock and its read-after-lock shape are the precedent decision 3 needs (READ, `writes.py:331-344`, `:365-366`). No decision adds a statement that grows with batch size. No decision needs numpy, a designed cap or a clock.

## Disposition

- H1: fixed: Builds on names the four history specs with their states and the build order; decision 1 states its tail row, its prefix proof, its bytes departure, and that it is built after 180-2's reader.
- H2: fixed: decision 1 states the cadence on `SNAPSHOT_INTERVAL`, and the Cost states about 222 KB for the measured series with the growth and its direction; the outcome is restated to match.
- H3: fixed: decision 3 is the fix text, with the queue on each engine; the many-target lock is under Choices to confirm, the guard side taken, with its cost.
- M1: fixed: the problem's third bullet is restated from probe 3.
- M2: fixed: decision 4 and its problem bullet are removed; the archive is named under Builds on.
- M3: fixed: decision 2 is the closing text; the departure from the draft's `invalid` is named in it.
- M4: fixed: Tests names each node, the leak test and the mutation each is to go red under.
- M5: kept for a ruling on the cut: the spec states the cut and builds nothing until it is ruled.

## Verdict

Not yet: H1, H2, H3 and M1 to M5. On `bd9bc4d1`.

2026-12-04, re-read on the amended draft: Not yet: M5. H1 to H3 and M1 to M4 are closed in the spec's text as the Disposition says (READ). M5 stands: decision 1 cannot be built on `dev` until 180-2's reader lands, and decisions 2 and 3 are ready, so the unit is two landings until the cut is ruled.
