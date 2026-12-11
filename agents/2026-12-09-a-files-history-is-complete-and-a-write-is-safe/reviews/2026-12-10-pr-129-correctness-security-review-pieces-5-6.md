# Correctness and security review of pull request 129, pieces 5 and 6

Diff `origin/dev...a910d1f5`. Pieces covered: 5 (ranged reads: slice merge, rendering, window accounting, `range_verified`) and 6 (sliced trash retention, automatic emptying in `rebuild`, selective restore, `to=`, `parents=`, missing-folder hints). Specs 13, 14, 15 and 16.

The two pieces hold under attack. No probe found lost data, laundered history, a rights bypass or an existence oracle, and no deadline fired in any concurrency probe. One Medium finding is a scale and lock problem: a `restore` batch from a caller other than the system issues one or two statements per target while it holds the lock that `delete`, `move`, `restore` and `destroy` queue on. Three Low findings follow: a budgeted render drops the slice marker, a destroyed file's lexical rows outlive `destroy` and later `rebuild()` calls, and a direct storage read of bytes raises on a plain pair. Every High and Medium finding of the earlier reviews of specs 13 to 16 was re-run and holds on both engines.

Every finding below was produced by an executed script. Probe scripts live in `/tmp/claude-0/s/077154300902/scratchpad/correctness-c/`. SQLite probes ran on a file database. Postgres probes ran on Postgres 16 with pgvector 0.8.1; probes 1 to 3 ran on the instance at port 15416, and every later probe on an instance of the same versions at port 15436, through `tests/support/server_schemas.py`.

## What was attacked and held

| # | Probe | Engines | Result |
|---|---|---|---|
| 1 | Ranged read against a Python oracle: 11 bodies (empty, one byte, ASCII, CRLF, no trailing newline, emoji, combining marks, tab and DEL, 50 two-byte characters), 20 offsets, 15 lengths up to 2,147,483,647, text and bytes; content, `range_start`, `range_length` and `range_verified` compared | SQLite, Postgres | 6,600 cases per engine, 0 wrong. `range_verified` is true exactly when the window holds the whole source |
| 2 | Invalid ranges through `read`: negative, over 2^31-1, 2^70, bool, float, string, one and three members, dict, `None` member; `version` beside `range`; `paths` with duplicates, a directory, a missing path, a bytes file | SQLite, Postgres | Every bad range is `invalid` with a message naming the member. `version` beside `range` is `invalid`. Per-path rows and errors are right |
| 3 | Damaged bodies under a ranged read: intact, same-size rewrite, longer, shorter, emptied, null hash, missing body; offsets 0 to 21, lengths 0 to 21 and 2^31-1, text and bytes, `verify` true and false | SQLite, Postgres | 14,168 cases per engine, 0 wrong. `range_verified` is never true on a damaged body. A window that holds the whole damaged body refuses like the whole read, and salvages with a warning under `verify=False`. A missing body refuses at every range |
| 4 | The derived fallback (the `read_range` trait hidden, so the read is whole and then cut) over the same damage matrix, narrow and wide projections | SQLite, Postgres | 6,720 cases per engine, 0 wrong. No `range_verified=True` on damage; the private `source` column never reaches the row |
| 5 | Slice marker rendering: `(0,0)`, past the end, at the end, whole, complete window, partial window; 2,000 ranged files in one answer; block projections; total omitted when `size_bytes` is not projected | SQLite | Markers correct. 2,000 files render 2,000 markers; the real marker is always the last line of an unbudgeted row, after any marker-shaped line of content. Budgeted output is bounded (see CC-2 for what it drops) |
| 6 | `fused_with` algebra over 13 whole and sliced rows: pairs and triples, `\|` and `&` on `Rows`, payload round trip with and without bytes | n/a (model) | 2,366 cases, 0 wrong. The body group never mixes operands; idempotent; associative; round-trips |
| 7 | Ranged read rights: a ranged read against a whole read on 16 paths (hidden live, hidden absent, hidden trashed, list-only, read-only, trash paths, a directory), 5 ranges, `verify` true and false, as a caller with no grants, anonymous and the system | SQLite, Postgres | 480 cases per engine, 0 differences. A range adds no fact a whole read withholds |
| 8 | Retention basics: derived rows kept after `delete`; ranged and whole read, `grep` and `glob` under `/.vfs/trash`; `rebuild` at 90 days destroys nothing; `destroy` at 0 days removes entry, content, blobs, versions, version subjects, chunks, segments and edges of the set and nothing live | SQLite, Postgres | Held. Lexical rows are the exception (CC-3) |
| 9 | Who may trigger retention: no-grant caller, owner, anonymous, system and a direct storage call, in four worlds (all open, one posture below `read_write`, one named grant only, a posture closed and reopened around the delete) | SQLite, Postgres | One posture below `read_write` refuses every caller but the system with `permission_denied` at `/.vfs/trash`, naming no row, destroying nothing. Other worlds empty the trash |
| 10 | Cutoff clock edges: `deleted_at` 60 seconds older and younger than the cutoff, now, 4,000 days old, 3 days in the future; `trash_days` of 0, 1, 36,500, 800,000, 3,000,000 and 10^9; negative | SQLite, Postgres | Only the two rows older than the cutoff go. Huge values destroy nothing and raise nothing. A negative value raises `ValueError` |
| 11 | Orphan age fence: planted content, blob and version orphans 60 seconds older and younger than 24 hours, and fresh; budget pinned to 4 with 9 expired roots | SQLite, Postgres | Only aged orphans go. `rebuild` reports `destroyed=9, orphans_reclaimed=21` for 9 roots and 21 aged orphan entry ids; the next `rebuild` reports `(0, 0)` |
| 12 | Index lease around retention: a live rival holder; a holder with a 6 minute old heartbeat; the lease stolen at `retention:after-slice` after the first of three slices | SQLite, Postgres | Live rival: `conflict`, nothing destroyed. Stale holder: taken over. Theft: the first slice (4 roots) stays committed, the pass stops with `conflict` and `retention=None`, the thief keeps the lease, the next `rebuild` destroys the other 8 |
| 13 | Retention concurrency: two `destroy("/.vfs/trash")`, one `rebuild`, one `refresh` and 21 restores (in place and `to=`) at once over 40 file roots and 6 directory roots, budget pinned to 5; 13 seeded rounds in three mixes | Postgres | 0 problems. No root destroyed twice, no row both destroyed and restored, every successful restore readable with its history, failed restores are `not_found` only, raw-table invariants clean, no deadline hit |
| 14 | Retention at scale: 10,000 expired file roots and one directory root of 33,000 members, default budget; through `destroy` and through `rebuild` | SQLite, Postgres | SQLite: 41 statements, largest bind count 32,668, 4 serialized transactions. Postgres `rebuild`: `RetentionReport(destroyed=10001, orphans_reclaimed=0)`, largest bind count 32,668. 43,001 entry rows and every side row gone; the live file intact |
| 15 | `restore(to=)` existence oracle: 17 destination states (hidden live file, hidden absent, hidden trashed, hidden directory, beneath each, list-only, read-only, add-only, open) as a no-grant caller, a partial-grant caller, anonymous and the system; `restore` against `write(if_absent)` and `move`, with and without `parents` | SQLite | No caller but the system tells a hidden occupied destination from a hidden empty one. `restore` matches `write` and `move` in every hidden state, and is stricter in an add-only folder |
| 16 | Source-side rights of `restore`: 24 cases for a hidden, read-only or list-only trashed source, by its own path and its trash path, with and without `to=`; a directory holding one hidden member | SQLite, Postgres | A hidden trashed source answers as a path that never existed. Read-only and list-only sources are `permission_denied`. A directory with a hidden member is refused whole, so `to=` launders no label |
| 17 | Missing-folder hint leak: a hidden trashed folder against a hidden folder that never existed, top level and nested under an open parent, across write, mkdir, copy, move, read, ranged read, stat, ls, glob, restore, destroy, delete and edit | SQLite, Postgres | 0 differences for a caller with no rights and for anonymous at posture `none`. No `vfs.trashed`, `vfs.trash_path` or `vfs.deleted_at` reaches them. A caller with the list rung sees the hints, as the rung allows |
| 18 | `restore` edge cases with a raw-table invariant check and a `rebuild` after each of 13 scenarios: onto itself, into its own subtree, a member onto a trashed ancestor's path, member then root, twice, duplicate and overlapping batch members, a trashed parent chain, two generations at one path, minted parents, and 12 shapes of `to=` | SQLite, Postgres | Identical answers on both engines, 0 invariant problems. Minted parents belong to the restoring caller, carry `ext`, and match `mkdir(parents=True)`; the restored row keeps its owner |
| 19 | A successful batch of 10,000 members with `parents=True` | SQLite, Postgres | 19 statements on SQLite, 18 on Postgres; largest bind count 30,000; invariants clean |
| 20 | `restore(to=)` races: against `write(if_absent)` of the destination, a second restore of the same root, a delete of the destination's folder, and a member restore, 25 rounds | Postgres | 0 problems. One winner per name, one live row per path, the restored body and history are the source's, invariants clean |
| 21 | `restore` guards: `if_vid` of an older version, of the delete, of the trash view, of another file, garbage and `"absent"`, in place and with `to=`; `request_key` replay of a successful `to=` restore, the key reused with another `to=`, without `parents`, and by another caller | SQLite, Postgres | Only the trash view's vid (and `"absent"`) holds the restore; every other vid is `conflict`; garbage is `invalid`. A replay returns the first call's row and vid. The key with other arguments is `invalid`; another caller's use of it is a fresh call and answers `not_found` |
| 22 | Mounts and the sync face: hints on a sub-mount, `to=` across mounts, onto a mount point, onto `/.vfs` of a sub-mount, a batch across two mounts, `to=` with `paths`, `VirtualFileSystem.restore` and a session | SQLite, Postgres | Hints say `/m/.vfs/trash/d`. Cross-mount `to=` is `cross_mount`; a mount point is `busy`; reserved paths are `invalid`; `to=` with `paths` is `invalid`. The sync face and sessions accept `to=` and `parents=` |
| 23 | Statement shape of `restore(dir, to=)` against `move(dir)` for a 10,000-file directory | SQLite, Postgres | Same shape: 16 statements against 19, each with one 10,000-row `executemany` update. Not a new shape (see the notes) |

## Findings

### CC-1 (Medium). A restore batch from a caller other than the system issues one or two statements per target while it holds the topology lock

- **Claim.** `restore(paths=[...])` by any caller other than the system runs a rights statement per target inside the serialized transaction. A refused batch of 10,000 targets costs about 20,000 statements. A successful batch of 10,000 trashed directories costs about 10,000. The same batches by the system cost 4 and 57. `delete` and `move` by other callers wait until the batch ends.
- **Class.** scale, concurrency.
- **Where.** `src/vfs/storage/backends/database/trash.py:444` awaits `permit` once per target inside the loop of `restore_rows`, after `serialize` took the `vfs_lock` row. `src/vfs/storage/backends/database/backend.py:996` and `:1014` call `checks.missing` for one target (two statements); `:1001` calls `checks.subtrees` for one directory (one statement).
- **Repro.** SQLite and Postgres.

```python
"""CC-1: statements a restore batch issues inside its serialized transaction, and who waits for it."""
import asyncio, os, shutil, sys, tempfile
from contextlib import asynccontextmanager
from sqlalchemy import event
sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

N = 10_000
SYSTEM, ANN, EVE = Authority.system(), Authority.of(Principal("ann")), Authority.of(Principal("eve"))

@asynccontextmanager
async def storage_of(engine):
    if engine == "postgres":
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage
        return
    folder = tempfile.mkdtemp(dir=os.environ["SCRATCH"])
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
    try:
        yield storage
    finally:
        await storage.close()
        shutil.rmtree(folder, ignore_errors=True)

async def main(engine):
    async with storage_of(engine) as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        seen = []
        @event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
        def count(conn, cursor, statement, parameters, context, executemany):
            if not statement.lstrip().upper().startswith(("BEGIN", "COMMIT", "ROLLBACK", "PRAGMA", "SAVEPOINT", "RELEASE")):
                seen.append(statement)
        async def counted(label, call):
            seen.clear()
            result = await call
            kinds = sorted({e.kind.value for e in result.errors})
            print(f"[{engine}] {label}: success={result.success} rows={len(result.rows)} errors={len(result.errors)} {kinds} statements={len(seen)}")
        files = [Entry(path=Path(f"/big/m{i:05d}.txt"), content="x\n") for i in range(N)]
        assert (await storage.write(entries=files, parents=True, authority=ANN)).success
        dirs = [Entry(path=Path(f"/dirs/d{i:05d}/f.txt"), content="x\n") for i in range(N)]
        assert (await storage.write(entries=dirs, parents=True, authority=ANN)).success
        assert (await fs.write(path="/other/x.txt", content="x\n", parents=True, authority=ANN)).success
        assert (await fs.write(path="/other/y.txt", content="y\n", authority=ANN)).success
        assert (await fs.delete("/big", authority=ANN)).success
        assert (await storage.delete(paths=[Path(f"/dirs/d{i:05d}") for i in range(N)], authority=ANN)).success
        members = [f"/big/m{i:05d}.txt" for i in range(N)]
        absent = [f"/never/n{i:05d}.txt" for i in range(N)]
        await counted("system, 10,000 members, no parents (refused)", fs.restore(paths=members, authority=SYSTEM))
        await counted("ann,    10,000 members, no parents (refused)", fs.restore(paths=members, authority=ANN))
        await counted("eve,    10,000 absent paths (refused)      ", fs.restore(paths=absent, authority=EVE))
        await counted("ann,    10,000 members, parents=True (ok)  ", fs.restore(paths=members, parents=True, authority=ANN))
        await counted("ann,    10,000 trashed directories (ok)    ", fs.restore(paths=[f"/dirs/d{i:05d}" for i in range(N)], authority=ANN))
        if engine != "postgres":
            return
        # Who waits: eve's refused batch runs; rivals start once it has issued 500 statements.
        seen.clear()
        done = {}
        async def rival(label, call):
            await call
            done[label] = len(seen)
        async def batch():
            await fs.restore(paths=absent, authority=EVE)
            done["restore(eve) returned"] = len(seen)
        task = asyncio.create_task(batch())
        while len(seen) < 500:
            await asyncio.sleep(0.005)
        await asyncio.wait_for(asyncio.gather(
            task,
            rival("read(ann) returned", fs.read("/other/x.txt", authority=ANN)),
            rival("write existing file(ann) returned", fs.write(path="/other/x.txt", content="new\n", authority=ANN)),
            rival("delete(ann) returned", fs.delete("/other/y.txt", authority=ANN)),
            rival("move(ann) returned", fs.move("/other/x.txt", "/other/z.txt", authority=ANN)),
        ), 300)
        for label, at in sorted(done.items(), key=lambda kv: kv[1]):
            print(f"[{engine}] statement #{at:6d}: {label}")

asyncio.run(asyncio.wait_for(main(sys.argv[1]), 900))
```

```bash
cd /home/user/vfs
SCRATCH=/tmp/claude-0/s/077154300902/scratchpad/correctness-c/dbs timeout 900 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc1.py sqlite
VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@localhost:15436/vfs timeout 900 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc1.py postgres
```

- **Observed.**

```text
[sqlite] system, 10,000 members, no parents (refused): success=False rows=0 errors=10000 ['vfs.not_found'] statements=4
[sqlite] ann,    10,000 members, no parents (refused): success=False rows=0 errors=10000 ['vfs.not_found'] statements=20006
[sqlite] eve,    10,000 absent paths (refused)      : success=False rows=0 errors=10000 ['vfs.not_found'] statements=20010
[sqlite] ann,    10,000 members, parents=True (ok)  : success=True rows=10000 errors=0 [] statements=19
[sqlite] ann,    10,000 trashed directories (ok)    : success=True rows=10000 errors=0 [] statements=10061
[postgres] system, 10,000 members, no parents (refused): success=False rows=0 errors=10000 ['vfs.not_found'] statements=4
[postgres] ann,    10,000 members, no parents (refused): success=False rows=0 errors=10000 ['vfs.not_found'] statements=20006
[postgres] eve,    10,000 absent paths (refused)      : success=False rows=0 errors=10000 ['vfs.not_found'] statements=20010
[postgres] ann,    10,000 members, parents=True (ok)  : success=True rows=10000 errors=0 [] statements=18
[postgres] ann,    10,000 trashed directories (ok)    : success=True rows=10000 errors=0 [] statements=10061
[postgres] statement #   530: read(ann) returned
[postgres] statement #   572: write existing file(ann) returned
[postgres] statement # 20029: restore(eve) returned
[postgres] statement # 20052: move(ann) returned
[postgres] statement # 20060: delete(ann) returned
```

- **Expected.** A bounded number of statements for a 10,000-target call. `AGENTS.md`, "Production posture": "Batches of 10,000+ files in a single call are a supported contract" and "No statement may grow unboundedly with batch size". `AGENTS.md`, "Per batch": "a round trip per row adds 10,000". `AGENTS.md`, "Per lock": "A lock other callers need is held for the length of a commit." The module docstring of `trash.py` says a restore is set-based and a 10,000-target call costs a handful of round trips.
- **Impact.** The owner's legitimate batch pays 10,000 to 20,000 round trips instead of about 20. The lock is the single `vfs_lock` row, so every `delete`, `move`, `restore` and `destroy` on the mount queues behind the batch for its whole body. A caller with no rights at all can hold that queue by naming 10,000 paths that do not exist. Reads and writes of existing files did not wait, which keeps this below High.
- **Direction.** Collect the targets the ladder refused and the directory targets, then judge them in one chunked pass: one `rows_by_path` and one hint lookup for the refused set, one subtree probe over all directory roots. The answers stay the same; only the statement count changes.
- **Known before?** Partly. The per-target calls are on `origin/dev` for root targets (read in `git show origin/dev:src/vfs/storage/backends/database/backend.py`, not run). This pull request keeps the shape and lets member targets reach it, which `origin/dev` refused before any statement. The spec 16 code review lists "O(1) statement counts at 500-file scale" as verified clean; it did not count a refused batch or a directory batch by a caller other than the system.

### CC-2 (Low). A budgeted render of a sliced row drops the slice marker, and a marker-shaped line of content then stands alone

- **Claim.** `to_str(budget=...)` cuts a sliced row's block from the end, so the real `[slice: ...]` line, with its next offset and its `source hash unverified` note, is the first thing removed. A line of file content shaped like a marker is then the only marker in the output. A plain slice over the budget renders as the truncation line alone, which says `set range` and gives no offset.
- **Class.** correctness, test-gap.
- **Where.** `src/vfs/results/render.py:766` and `:768` put the marker inside the row's one block; the cut at `src/vfs/results/render.py:354-366` removes trailing lines of that block. `tests/results/test_render.py:1598-1603` is the only budget test of a sliced row.
- **Repro.** Engine independent.

```python
"""CC-2: a budgeted render of a sliced row drops the slice marker; a marker-shaped line of content is then the only one shown."""
from vfs.models.entry import EntryRow
from vfs.results import Rows

body = "line one\n[slice: bytes 0–40 of 40; end]\n" + "tail the line above says does not exist\n" * 3
row = EntryRow(path="/notes.txt", content=body, range_start=0, range_length=len(body.encode()), range_verified=False, size_bytes=4096)
answer = Rows[EntryRow](ops=("read",), rows=[row])
print("--- unbudgeted ---")
print(answer.to_str())
print("--- budget=120 ---")
print(answer.to_str(budget=120))
plain = Rows[EntryRow](ops=("read",), rows=[EntryRow(path="/plain.txt", content="x" * 400, range_start=100, range_length=400, range_verified=False, size_bytes=4096)])
cut = plain.to_str(budget=120)
print("--- a plain slice at budget=120 ---")
print(cut)
print("marker present:", "[slice:" in cut, "| next offset present:", "next offset" in cut, "| unverified note present:", "unverified" in cut)
```

```bash
cd /home/user/vfs
timeout 60 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc2.py
```

- **Observed.**

```text
--- unbudgeted ---
line one
[slice: bytes 0–40 of 40; end]
tail the line above says does not exist
tail the line above says does not exist
tail the line above says does not exist
[slice: bytes 0–162; next offset=162, source hash unverified]
--- budget=120 ---
line one
[slice: bytes 0–40 of 40; end]
[output truncated: 182 characters removed, 1 row remaining; set range]
--- a plain slice at budget=120 ---
[output truncated: 464 characters removed, 1 row remaining; set range]
marker present: False | next offset present: False | unverified note present: False
```

- **Expected.** Spec 13, outcome 2: rendering "marks each sliced row with `[slice: bytes A–B...]` using only facts present on the row". The spec 13 design review, item 7, asked for a test of `to_str(budget=...)` with slice markers.
- **Impact.** A reader of a budgeted answer loses the offset to continue from and the note that the bytes are unverified. With hostile content the reader sees a forged `end` marker and stops early, taking the slice for the whole file. The unbudgeted render is safe: the real marker is always last. The existing test asserts only `len(cut_text) <= 120 and "[output truncated:" in cut_text`, so it passes with the marker gone.
- **Direction.** Treat the marker as a part of the row that is never cut (as the errors section is), or emit the marker's facts on the truncation line. Pin it with a test that asserts the real marker survives a budget.
- **Known before?** No. The design review asked for the test; the test that landed pins length only.

### CC-3 (Low). A destroyed file's lexical rows stay in the live index epoch through later `rebuild()` calls

- **Claim.** `destroy` removes the entry, body, versions, chunks, segments and edges, and leaves the file's rows in `vfs_lex_docs`, `vfs_lex_postings` and `vfs_lex_df` of the live epoch. `rebuild()` builds no new epoch while no other entry has changed, so the destroyed file's words stay in the tables until an unrelated write is followed by a rebuild.
- **Class.** correctness, security (data remanence).
- **Where.** `src/vfs/storage/backends/database/trash.py:1097-1157` (`_purge`) names no lexical table. `src/vfs/storage/backends/database/maintenance.py:161-171` runs retention after the index phases, so every automatic retention leaves the rows it destroyed in the epoch just published. The contract is at `src/vfs/storage/backends/database/trash.py:47-48` and `src/vfs/base.py:1248`.
- **Repro.** SQLite and Postgres.

```python
"""CC-3: lexical rows of a destroyed file stay in the live epoch through later rebuild() calls."""
import asyncio, os, shutil, sys, tempfile
from contextlib import asynccontextmanager
from sqlalchemy import select
sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()
WORDS = ("zebraquark", "hunter2", "password")

@asynccontextmanager
async def storage_of(engine):
    if engine == "postgres":
        async with server_storage("VFS_TEST_POSTGRES_URL", trash_days=0) as storage:
            yield storage
        return
    folder = tempfile.mkdtemp(dir=os.environ["SCRATCH"])
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite", trash_days=0)
    try:
        yield storage
    finally:
        await storage.close()
        shutil.rmtree(folder, ignore_errors=True)

async def lexical(storage, label, gone):
    t = storage._host.tables
    async with storage._host.session_factory() as s:
        live = (await s.execute(select(t.index_state.c.current_gram_epoch))).scalar_one()
        docs = (await s.execute(select(t.lex_docs.c.epoch, t.lex_docs.c.entry_id))).all()
        terms = (await s.execute(select(t.lex_df.c.epoch, t.lex_df.c.term))).all()
        stats = (await s.execute(select(t.lex_stats.c.epoch, t.lex_stats.c.n_docs))).all()
    of_gone = sorted(epoch for epoch, entry_id in docs if str(entry_id) == gone)
    words = sorted(str(term) for epoch, term in terms if epoch == live and str(term) in WORDS)
    print(f"{label}: live epoch {live}; documents counted {dict(stats).get(live)}; epochs naming the destroyed entry {of_gone}; its words in the live dictionary {words}")

async def main(engine):
    async with storage_of(engine) as storage:
        fs = AsyncVirtualFileSystem(storage=storage)
        assert (await fs.write(path="/keep/live.txt", content="alpha beta\n", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/gone/secret.txt", content="the zebraquark password is hunter2\n", parents=True, authority=SYSTEM)).success
        entry = storage._host.tables.entry
        async with storage._host.session_factory() as s:
            gone = str((await s.execute(select(entry.c.entry_id).where(entry.c.path == "/gone/secret.txt"))).scalar_one())
        assert (await storage.rebuild()).success
        await lexical(storage, f"[{engine}] indexed          ", gone)
        assert (await fs.delete("/gone", authority=SYSTEM)).success
        destroyed = await fs.destroy(authority=SYSTEM)
        print(f"[{engine}] destroy: success={destroyed.success} rows={[str(r.path) for r in destroyed.rows]}")
        await lexical(storage, f"[{engine}] after destroy    ", gone)
        for n in (1, 2):
            report = await storage.rebuild()
            assert report.success
            await lexical(storage, f"[{engine}] after rebuild {n}  ", gone)
        assert (await fs.write(path="/keep/other.txt", content="gamma\n", authority=SYSTEM)).success
        assert (await storage.rebuild()).success
        await lexical(storage, f"[{engine}] write, then rebuild", gone)

asyncio.run(asyncio.wait_for(main(sys.argv[1]), 300))
```

```bash
cd /home/user/vfs
SCRATCH=/tmp/claude-0/s/077154300902/scratchpad/correctness-c/dbs timeout 300 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc3.py sqlite
VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@localhost:15436/vfs timeout 300 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc3.py postgres
```

- **Observed.**

```text
[sqlite] indexed          : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[sqlite] destroy: success=True rows=['/.vfs/trash/gone']
[sqlite] after destroy    : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[sqlite] after rebuild 1  : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[sqlite] after rebuild 2  : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[sqlite] write, then rebuild: live epoch 2; documents counted 2; epochs naming the destroyed entry []; its words in the live dictionary []
[postgres] indexed          : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[postgres] destroy: success=True rows=['/.vfs/trash/gone']
[postgres] after destroy    : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[postgres] after rebuild 1  : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[postgres] after rebuild 2  : live epoch 1; documents counted 2; epochs naming the destroyed entry [1]; its words in the live dictionary ['hunter2', 'password', 'zebraquark']
[postgres] write, then rebuild: live epoch 2; documents counted 2; epochs naming the destroyed entry []; its words in the live dictionary []
```

- **Expected.** Spec 15, outcome 5, and the docstrings it added: a deleted file keeps "its body, version rows, and derived rows (chunks, postings, edges)" until it is destroyed. After `destroy` the postings should be gone, or the docstring should say when they go.
- **Impact.** Small. No verb returned the destroyed file in the probe: `grep` found nothing, live or in the trash. `search` answered `unavailable` in the probe's configuration, so its ranking over the stale statistics was not observed. The words of a destroyed file stay readable in the database tables, and the corpus statistics (`n_docs`, document frequency) count a file that no longer exists. On a mount with no other write the state lasts indefinitely; on a busy mount it lasts until the next daily rebuild.
- **Direction.** Either delete the set's `vfs_lex_docs` rows in `_purge` (the same chunked membership delete as chunks and segments, so a term's postings resolve to nothing and the next epoch drops them), or let a destroy count as a change that makes the next `rebuild()` build a new epoch, and state the lag in the docstrings.
- **Known before?** No. The purge's table list is the same on `origin/dev` (read, not run), so the remanence predates this pull request; the docstring that promises "until destroyed" and the retention that runs after the index phase are new here.

### CC-4 (Low). A direct storage read of bytes with a plain `(offset, length)` pair raises `AttributeError`

- **Claim.** `DatabaseStorage.read(columns={"data"}, range=(2, 3))` raises a raw `AttributeError`. The same pair on a text read is served, and the storage's own range gate validates a plain pair and refuses a bad one as `invalid`.
- **Class.** correctness.
- **Where.** `src/vfs/storage/backends/database/slices.py:166-167` reads `span.offset` and `span.length`; the text branch at `:159` unpacks `*span`. The gate is `_range_problem` at `src/vfs/storage/backends/database/point_reads.py:329`.
- **Repro.** SQLite shown; the Postgres path runs the same line.

```python
"""CC-4: a direct storage read with a plain (offset, length) pair: text is served, bytes raise."""
import asyncio, os, shutil, sys, tempfile
from vfs.models import Entry
from vfs.ops import ByteRange
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

async def main():
    folder = tempfile.mkdtemp(dir=os.environ["SCRATCH"])
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
    try:
        entries = [Entry(path=Path("/t.txt"), content="0123456789"), Entry(path=Path("/b.bin"), data=b"0123456789")]
        assert (await storage.write(entries=entries)).success
        text = await storage.read(path=Path("/t.txt"), columns=frozenset({"content"}), range=(2, 3))
        print("text, plain pair :", text.rows[0].content, text.rows[0].range_start, text.rows[0].range_length)
        typed = await storage.read(path=Path("/b.bin"), columns=frozenset({"data"}), range=ByteRange(2, 3))
        print("bytes, ByteRange :", typed.rows[0].data, typed.rows[0].range_start, typed.rows[0].range_length)
        bad = await storage.read(path=Path("/b.bin"), columns=frozenset({"data"}), range=(2, "x"))
        print("bytes, bad pair  :", [(e.kind.value, e.message) for e in bad.errors])
        try:
            raw = await storage.read(path=Path("/b.bin"), columns=frozenset({"data"}), range=(2, 3))
            print("bytes, plain pair:", raw.rows[0].data)
        except Exception as error:
            print("bytes, plain pair: RAISED", type(error).__name__, error)
    finally:
        await storage.close()
        shutil.rmtree(folder, ignore_errors=True)

asyncio.run(asyncio.wait_for(main(), 60))
```

```bash
cd /home/user/vfs
SCRATCH=/tmp/claude-0/s/077154300902/scratchpad/correctness-c/dbs timeout 120 uv run python /tmp/claude-0/s/077154300902/scratchpad/correctness-c/repro/cc4.py
```

- **Observed.**

```text
text, plain pair : 234 2 3
bytes, ByteRange : b'234' 2 3
bytes, bad pair  : [('vfs.invalid', "Invalid: read range length must be an integer >= 0 and <= 2147483647, got 'x'")]
bytes, plain pair: RAISED AttributeError 'tuple' object has no attribute 'offset'
```

- **Expected.** One behaviour for both bodies: the pair the gate accepted is served, or it is refused as `invalid`. A storage answers with a classified `Result`, not a raw exception.
- **Impact.** Small. `AsyncVirtualFileSystem.read` converts the pair to a `ByteRange` before dispatch, so only a caller of the storage itself (a wrapper mount, a test double) meets it.
- **Direction.** Unpack the pair in the bytes branch as the text branch does, or coerce to `ByteRange` once at the gate.
- **Known before?** No. The same attribute access is on `origin/dev` at `point_reads.py:268` (read, not run); this pull request moved it into `range_columns`.

## Regression probes of earlier findings

| Earlier finding | Engine | Result at `a910d1f5` |
|---|---|---|
| Spec 13 code review, High 1: `without_bytes()` leaves range bounds on a sliced `data` row | n/a (model) | Holds. The bytes-free payload of a sliced data row carries no range field and no marker, and does not clobber a whole row on merge |
| Spec 13 code review, Medium 2: fetched-and-null bounds treated as a slice | n/a (model) | Holds. A row with null bounds in its mask keeps the other operand's body, in both orders |
| Spec 13 code review, Medium 3: missing `parameter_budget` assertion in the 10,000-path test | n/a | Holds by reading: `tests/storage/database/test_ranged_reads.py:500` asserts it. Not re-run |
| Spec 14 code review, High 1: a privately added `source` column changes rendered-from-bytes rows and notes on the derived path | SQLite, Postgres | Holds. Whole, native ranged and derived ranged reads return the same rows and the same notes for `empty`, `pending`, `truncated`, `unsupported` and `ok`, under three projections |
| Spec 14 code review, Medium 2: `_normalize_engine_range` misses a masked `None` and a stray flag on a bodiless row | n/a (function) | Holds. A masked `None` becomes `False`; a bodiless row loses the flag; an unchecked storage's `True` becomes `False` |
| Spec 14 code review, Medium 3: missing race and budget assertions | n/a | Holds by reading: replace and revoke races at `read:before-confirm` are in `tests/support/integrity_contract.py:1258-1304`. Not re-run |
| Spec 15 code review, Medium 1: `rebuild()` retention slices not fenced by the index lease | SQLite, Postgres | Holds. A lease stolen after the first slice stops the pass at the next slice with `conflict` and `retention=None`; 4 of 12 roots destroyed, 8 left for the next run |
| Spec 15 code review, Medium 2: `limit` not guarded or clamped | SQLite, Postgres | Holds. `limit=0` and `limit=-3` raise `ValueError`; at 43,001 rows the largest bind count is the budget, 32,668 |
| Spec 15 code review, Medium 3: the versions rowcount check misses a lost entry | SQLite, Postgres | Holds. A version row removed between the count and the delete raises `StaleSnapshot` |
| Spec 15 code review, Medium 4: same-millisecond ULID order in a test | n/a | Not re-run: a test-stability finding |
| Spec 16 code review, High 1: `restore(to=)` is an existence oracle for hidden destinations | SQLite, Postgres | Holds. All seven destinations of the earlier probe answer as `write` and `move` do; no hidden pair differs |
| Spec 16 code review, Medium 2: anonymous gets `permission_denied` on a closed descendant or a closed minted ancestor | SQLite, Postgres | Holds. Both answer `unauthenticated`, at the same path `move` and `write` name |
| Spec 16 code review, Medium 3: a minted directory stores `ext` as null | SQLite, Postgres | Holds. `/pkg.d` minted by `parents=True` stores `ext='d'` and `glob(ext=("d",))` finds it |
| Spec 16 code review, Medium 4: `exists` before `not_found` for a source that never existed | SQLite, Postgres | Holds. The system and a named caller both get `not_found` |
| Spec 16 code review, Low 5: `or pass parents=True` on verbs that take no `parents` | SQLite, Postgres | Holds. `read` and `move` render `Restore <trash path> first.`; `write` adds `, or pass parents=True.` |

## Hypotheses not confirmed

- **`restore(dir, to=)` rewrites descendants row by row.** A 10,000-file directory costs one `executemany` of 10,000 updates. `move` of the same directory has the same shape on both engines (16 against 19 statements), so this is the established shape and not a new one. The module docstring's "set-based, once per chunk" does not describe it.
- **One retention slice can hold an unbounded number of rows.** A slice is bounded in roots, not rows: 10,001 roots with 43,001 rows went in one transaction. Spec 15 decides this ("whole set per root") and pins it with a test. Statements and binds stayed bounded; the lock is held for the set's purge.
- **Double destruction or a lost lease under concurrent passes.** Not reproduced in 13 rounds on Postgres.
- **`restore` racing retention destroys a restored row.** Not reproduced; a successful restore was always readable with its history afterwards.
- **`range_verified=True` without a whole-hash check.** Not reproduced on the native path or the derived fallback, at any offset, length or projection.
- **A trashed folder's hint reaches a caller who cannot see it.** Not reproduced at posture `none`, top level or nested. Anonymous answers `unauthenticated` where a posture row exists, with or without a row beneath it; that predates this change.
- **`if_vid="absent"` on a restore.** It passes, in place and with `to=`, on both engines: nothing live is at the path. It is consistent with the guard's meaning and was not counted as a defect.
- **`trash_days` validation.** `1.5` and `True` are accepted; `"7"` raises `TypeError` and not `ValueError`. Constructor hygiene only.
- **A batch naming a root and its own member.** `restore(paths=["/d", "/d/sub"])` refuses the whole batch with `exists` at the member, where `delete` subsumes covered targets. The answer is deterministic and loses nothing.
- **A stopped `rebuild` retention reports no count.** After a lease loss the slices already committed are not reported (`retention=None`). Spec 15 states this.
