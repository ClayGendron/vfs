# Pull request 129: correctness and security review by executed probes, pieces 3 and 4

Diff reviewed: `origin/dev...a910d1f5` (merge base `4cfbc4a2`). Pieces covered: 3 and 4, specs 07 to 12 (replacing transfers, destination `if_vids`, cross-mount copy and shell transfers, the replay table and occupant records, multi-mount keyed replay and edge finiteness, append delta history and the edit row lock).

The transfer, replay and rights behaviour held under attack on both engines. No probe overwrote a file without leaving it restorable, leaked an occupant below `read`, applied a keyed call twice, lost a concurrent append or edit, or made a read wait on a writer. One High finding stands: after one archived row of an append chain is damaged at rest, later appends store healthy versions as tails on that chain, and those versions cannot be read back. One Medium finding is a regression: `edit` with an unencodable `new` raises out of the verb where the merge base answered `invalid`. Two Low findings follow: the shell's `cp -n -f` differs from spec 09, and the storage seam stores a non-finite edge differently on each engine.

Method. Every claim below comes from a script that was executed. 34 probe scripts and 4 repro scripts ran, from the repository root, each under a timeout; scripts that wait on locks carry their own deadline. Nothing in `src/`, `tests/` or `crates/` was changed. The code under `src/`, `tests/` and `crates/` at the current branch head is identical to `a910d1f5`; the later commits add review files only. Two probes also ran the merge base's Python source, extracted with `git archive origin/dev src/vfs` into a scratch directory outside the repository.

Engines. SQLite ran on a file database per probe. The designated Postgres server on port 15416 stopped at 11:22 UTC with `could not open file "global/pg_control": Permission denied`. The Postgres probes after that ran against a separate Postgres 16.16 instance with pgvector 0.8.1 on port 15426, default settings apart from `max_connections=120`. Other Postgres major versions were not run. The Rust crate tests were not run, because a build in the tree was out of bounds.

## What was attacked and held

| # | Probe | Engine(s) | Result |
|---|---|---|---|
| 1 | `move` and `copy` with `replace=True` over a file, a directory, a directory over a file, itself, an ancestor, a descendant, the mount root, a path under a file (12 shapes each) | SQLite, Postgres | Same answers on both. File over file lands. Every other shape refuses (`exists`, `wrong_kind`, `busy`, `invalid`) and leaves state unchanged |
| 2 | The occupant displaced by a replacing move | SQLite, Postgres | Tombstone at version + 1. `restore` while occupied answers `exists`. `restore(to=)` returns the body, owner, exec bit, both versions and the authored edges |
| 3 | A replacing copy against a plain write over an indexed file | SQLite, Postgres | Same result rows, version rows, live body, grep and search. Only the index stamps differ, as specified |
| 4 | `rebuild` after a replacing copy and a replacing move | SQLite, Postgres | Chunks replaced, none duplicated. An identical-body copy answers `unchanged` |
| 5 | Existence oracle: rung `none` to `read_write` × destination absent, occupied, tombstoned, directory × 12 calls, named and anonymous | SQLite | Below `add` the answers are identical for every destination state. Occupant keys appear only from `add` up |
| 6 | Batch shapes under `replace=True`: duplicate destination, chain, swap, three-cycle, self pairs, duplicate source, new then replaced, success then failure, empty | SQLite, Postgres | Same on both. A refused batch writes nothing. Chains apply in order. A destination the call already made is refused `invalid` |
| 7 | Destination `if_vids`, 24 cases for `move` and 21 for `copy`: stale, wrong, `ABSENT` over an occupant, vid over nothing, over a directory, unknown key, key named twice, key that is both source and destination, malformed values, mixed with a source vid | SQLite, Postgres | Stale and wrong vid answer `conflict`. `ABSENT` over an occupant answers `exists`. A vid over nothing answers `not_found`. Malformed maps answer `invalid`. Nothing is written on refusal |
| 8 | 10,000-pair `move(replace=True)`, over 10,000 occupants and onto free names | SQLite | Lands. 10,000 tombstones. 120,021 statements, 12 a pair, the same rate as at 500 and 1,000 pairs and as without occupants. Widest statement 10,003 binds |
| 9 | 10,000-pair `copy(replace=True)` over 10,000 occupants; 500 and 1,000 pairs of both verbs | Postgres (10,000), both (500, 1,000) | Lands. 140,009 statements, 14 a pair, linear from 500 and 1,000. Widest statement 10,003 binds |
| 10 | 10,000-pair `move` whose sources are all absent and whose destinations are live | SQLite, Postgres | Named caller: 10 or 11 statements, one of them the destination probe, 10,000 records attached. System actor: 30,003 statements, 3 a pair from the per-pair ladder plus the one probe |
| 11 | LIKE-wildcard and odd names (`%`, `_`, `[`, `\`, space, non-ASCII) in replacing transfers of files and directories | SQLite, Postgres | Only the named entry moves or is replaced. Siblings are untouched |
| 12 | Three displacements at one path | SQLite, Postgres | Three tombstones. `restore(to=)` returns them newest first. A fourth restore answers `not_found` |
| 13 | Cross-mount copy of 14 bodies: empty, CRLF, CR, BOM, U+2028, a 70 KB line, bytes with NUL and 0xFF | SQLite to Postgres, Postgres to SQLite, SQLite to SQLite, Postgres to Postgres | Byte-equal, with the same hash, size, lines, source and exec bit. One INFO record a mount pair. Cross-mount `move`, directory copy and keyed copy answer `vfs.cross_mount` |
| 14 | Cross-mount rights: source rung × destination rung, named and anonymous, with and without `replace` and destination vids | SQLite to Postgres | Below `read` on the source and below `add` on the destination the refusal is uniform and nothing is written. Replacing needs `contribute` |
| 15 | Cross-mount partial failure with 40-byte pages: an occupied destination in page 3, a damaged source in page 2, a source changed between the sizing read and the body read | both directions | The failing page writes nothing. Earlier pages stay. The INFO `copied` count matches. The damaged source is refused `unavailable.integrity`. Drift answers a retryable `conflict` |
| 16 | Shell `mv` and `cp`, 37 lines: default overwrite, `-n`, `-f`, `--force`, directories, same file, cross-mount, rights | SQLite + SQLite mounts, SQLite + Postgres mounts | Identical output on both. Cross-mount `mv` and `cp -r` exit 1 with `Invalid cross-device link`. Overwritten files are restorable. The one deviation is CB-3 |
| 17 | `restore` onto a live occupant by rung, with the occupant present or absent | SQLite, Postgres | `none`: `not_found`. `list`: bare `exists`. `read` and up: `exists` with the record. Anonymous: `unauthenticated` either way |
| 18 | Keyed replay of 15 forms: resend, changed arguments, a second caller, anonymous | SQLite, Postgres | Same answer plus one `replayed` record. Changed arguments answer `invalid`. The second caller gets its own answer. Anonymous is refused `invalid` |
| 19 | A keyed call refused, the cause fixed, the call resent; a two-mount keyed write with one mount refused; a keyed two-mount delete | all four engine pairings | The refused call runs fresh. The committed mount replays and the other runs once. A third send replays both |
| 20 | The destination record on a `move` miss: a hidden source, an absent source under a hidden directory, an absent source in a readable directory | all four engine pairings | Hidden and absent answer identically. The record appears only when the miss is at the source and the destination is readable |
| 21 | `edit` `new_present` | SQLite, Postgres | Present only when `old` is missing and `new` is in the text |
| 22 | Non-finite `Edge.weight` and `Edge.distance` through `fs.mkedge` and `fs.rmedge`, keyless and keyed: constructor, `model_construct`, `model_copy`, attribute assignment, JSON, strings, `Decimal`, `1e309`, `10**400` | SQLite, Postgres | All refused `invalid`. Extreme finite values round-trip |
| 23 | Model-based append history: 6 seeds × 70 steps of text and bytes appends, writes, edits, `chmod`, moves, replacing copies, delete and restore | SQLite, Postgres | Every listed version reads back equal to the model. Row and tail counts are the same on both |
| 24 | The append source-change guard: non-UTF-8 bytes onto text at `add`, `contribute`, owner and anonymous; keyed, `if_vid` and batch forms | SQLite, Postgres | At `add` the append is refused (`permission_denied`, `unauthenticated`) and the file is untouched. `contribute` and the owner may flip the source |
| 25 | Concurrency: 24 appenders; 16 single-target edits; 8 crossing two-file edits; edit, append, `chmod`, move, replacing copy and delete mixed on one file; racing identical keyed appends and keyed replacing transfers | Postgres, SQLite | Nothing lost. No deadlock inside the deadline. Keyed races apply once |
| 26 | The row lock of a single-target edit held open: read, stat, ls, glob, grep, versions, edit and append of another file, a new sibling; system, named and anonymous | Postgres | All return. Only an edit of the locked file waits |
| 27 | Damaged live bases (mismatch, missing, unhashed): append, empty append, single and two-file edit, replacing transfers onto and from | SQLite, Postgres | Appends and edits refuse `unavailable.integrity` and write nothing. Replacing transfers do not launder |
| 28 | Ingress shapes, 47 calls: non-boolean `replace`, malformed `if_vids`, malformed pairs, append flag mixes, edit mixes, edge values | SQLite | 45 classified refusals or lawful answers, nothing written on refusal. One Python `TypeError` for an unknown keyword. One escape is CB-2 |
| 29 | Lone surrogates through 18 ingress calls, at this head and at the merge base | SQLite | Identical except `edit` (CB-2) |
| 30 | Differential run of 55 `edit`, append, `move` and `copy` calls, at this head and at the merge base | SQLite | 51 identical. 4 differ as specified: the occupant record on `exists`, and the `Wrong kind: directory` wording |

## Findings

### CB-1 (High). Appends made after one archived row of a tail chain is damaged store healthy versions that cannot be read back

- **Claim:** An append stores the replaced body as a tail when the row below it is a tail, without reading any stored byte of the chain. If one archived row of the chain was damaged at rest, each later append still succeeds with no warning. Each stores its healthy, verified pre-image as a tail on the damaged chain. `read(version=N)` of those versions answers `mismatch`, and `read(version=N, verify=False)` returns a body the file never had. Up to 8 later versions are lost this way for one damaged row. The short version: damage to one old row spreads to versions written after it.
- **Class:** correctness (lost history).
- **Where:** `src/vfs/storage/backends/database/versions.py:700-722` (`_tail_anchor`). Line 718 asks for the anchor to be verified only when `tails_above == 0`. `versions.py:586-612` skips `_verify_snapshot_anchor` whenever that value is `None`.
- **Repro:** engines SQLite and Postgres 16.16. Command: `cd /home/user/vfs && VFS_TEST_POSTGRES_URL=postgresql+asyncpg://<user>:<password>@<host>:<port>/<database> timeout 180 uv run python <scratch>/cb1_tail_chain.py`. Without the variable the script runs the SQLite leg alone.

```python
"""CB-1 repro: appends made after one archived row is damaged at rest are stored as tails on the damaged chain."""
import asyncio
import os
import sys
import tempfile
from contextlib import asynccontextmanager

from sqlalchemy import update

sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage  # noqa: E402
from vfs import AsyncVirtualFileSystem  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM, ALICE, PATH = Authority.system(), Authority.of(Principal("alice")), "/m/log.txt"


@asynccontextmanager
async def mounted(engine):
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
            try:
                yield storage
            finally:
                await storage.close()
    else:
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage


async def readable(fs, last):
    out = {}
    for number in range(1, last + 1):
        answer = await fs.read(PATH, version=number, authority=SYSTEM)
        out[number] = "ok" if answer.success else (answer.errors[0].data or {}).get("reason")
    return out


async def run(engine, damaged):
    async with mounted(engine) as storage:
        fs = AsyncVirtualFileSystem()
        await fs.add_mount(storage, "/m", authority=SYSTEM, owned=False)
        await fs.write(path=PATH, content="L0\n", authority=ALICE)
        for i in range(1, 5):
            await fs.write(path=PATH, content=f"L{i}\n", append=True, authority=ALICE)
        versions = storage._host.tables.versions
        async with storage._host.engine.begin() as connection:  # damage one archived row at rest
            await connection.execute(update(versions).where(versions.c.version_number == damaged).values(content="ZZ\n"))
        print(f"[{engine}] archived row v{damaged} damaged at rest; live is v5")
        print("  readable before the next appends:", await readable(fs, 5))
        warnings = []
        for i in range(5, 9):
            answer = await fs.write(path=PATH, content=f"L{i}\n", append=True, authority=ALICE)
            warnings += [(answer.success, [e.kind.value for e in answer.errors])]
        print("  four more appends (success, errors):", warnings)
        async with storage._host.engine.connect() as connection:
            rows = (await connection.execute(versions.select().order_by(versions.c.version_number))).all()
        print("  rows (version, is_snapshot):", [(r.version_number, r.is_snapshot) for r in rows])
        live = (await fs.read(PATH, authority=SYSTEM)).rows[0]
        print("  live body whole:", live.content == "".join(f"L{i}\n" for i in range(9)), "at version", live.version)
        print("  readable after:", await readable(fs, 9))
        salvage = await fs.read(PATH, version=6, verify=False, authority=SYSTEM)
        print("  read(version=6, verify=False):", repr(salvage.rows[0].content if salvage.rows else None), "expected", repr("".join(f"L{i}\n" for i in range(6))))
        await fs.close()


async def main():
    engines = ["sqlite"] + (["postgres"] if os.environ.get("VFS_TEST_POSTGRES_URL") else [])
    for engine in engines:
        for damaged in (3, 1):
            await run(engine, damaged)


asyncio.run(main())
```

- **Observed:** the Postgres leg printed the same lines as the SQLite leg.

```
[sqlite] archived row v3 damaged at rest; live is v5
  readable before the next appends: {1: 'ok', 2: 'ok', 3: 'mismatch', 4: 'mismatch', 5: 'ok'}
  four more appends (success, errors): [(True, []), (True, []), (True, []), (True, [])]
  rows (version, is_snapshot): [(1, True), (2, False), (3, False), (4, False), (5, False), (6, False), (7, False), (8, False), (9, True)]
  live body whole: True at version 9
  readable after: {1: 'ok', 2: 'ok', 3: 'mismatch', 4: 'mismatch', 5: 'mismatch', 6: 'mismatch', 7: 'mismatch', 8: 'mismatch', 9: 'ok'}
  read(version=6, verify=False): 'L0\nL1\nZZ\nL3\nL4\nL5\n' expected 'L0\nL1\nL2\nL3\nL4\nL5\n'
[sqlite] archived row v1 damaged at rest; live is v5
  readable before the next appends: {1: 'mismatch', 2: 'mismatch', 3: 'mismatch', 4: 'mismatch', 5: 'ok'}
  four more appends (success, errors): [(True, []), (True, []), (True, []), (True, [])]
  rows (version, is_snapshot): [(1, True), (2, False), (3, False), (4, False), (5, False), (6, False), (7, False), (8, False), (9, True)]
  live body whole: True at version 9
  readable after: {1: 'mismatch', 2: 'mismatch', 3: 'mismatch', 4: 'mismatch', 5: 'mismatch', 6: 'mismatch', 7: 'mismatch', 8: 'mismatch', 9: 'ok'}
  read(version=6, verify=False): 'ZZ\nL1\nL2\nL3\nL4\nL5\n' expected 'L0\nL1\nL2\nL3\nL4\nL5\n'
```

- **Expected:** versions 5 to 8 were healthy and verified when they were replaced, so they should stay readable. [overview.md](../overview.md) says an append "preserves append tails as delta rows (rejecting source flips before joining bodies and verifying tail anchors)". [Spec 12](../12-append-delta-history-and-edit-row-lock.md), outcome 1, stores a tail only while "valid tail rows stand above a matching-source snapshot anchor". At the merge base every replaced body was a whole snapshot (`"is_snapshot": True`, `"version_diff": None` in `versions.py` on `origin/dev`), so damage to one row touched that row alone.
- **Impact:** the loss of versions 3 and 4 is the cost of a delta chain and is accepted by the spec. The loss of versions 5 to 8 is not: the whole healthy body was in hand at each append. An append-heavy file such as a log is the case the delta rows exist for, and it is the case this reaches. The write gives no warning, so the loss is found only when a version is read. The live body is never affected, and the chain heals at the next snapshot, at most 9 rows on.
- **Direction:** two options. First, when the row below is a tail, reconstruct the chain down to its anchor and verify it against `prev["content_hash"]` before a tail is stored, and store a snapshot when the proof fails. The read is bounded at `SNAPSHOT_INTERVAL` rows; the append already reads and hashes the whole live body, so the cost is about one more body-sized read an append. Second, keep the metadata walk and accept the spread, and say so in the `_tail_anchor` docstring and in spec 12. Either way a test should damage a tail and the anchor with tails above it, append, and read every version.
- **Known before?** Partly. The [spec 12 code review](2026-12-09-spec-12-code-review.md), finding 1 (High), reported the same loss when the first tail is anchored on a damaged snapshot. Its fix verifies the anchor when `tails_above == 0`, and that case holds (regression table below). The case where the row below is itself a tail was not raised. The [pieces 1 and 2 review](2026-12-10-pr-129-correctness-security-review-pieces-1-2.md), probe 16, tampered an anchor and read back; it did not append between the damage and the next snapshot.

### CB-2 (Medium). `edit` with a lone surrogate in `new` raises `UnicodeEncodeError` out of the verb

- **Claim:** `fs.edit(path, old=..., new="\ud800")` raises a plain `UnicodeEncodeError` to the caller. `write` and `write(append=True)` refuse the same text as `vfs.invalid`. The merge base's `edit` also answered `vfs.invalid`. The single-target, multi-target and keyed forms all raise, on both engines. Nothing is written and no lock is left behind: a later edit runs.
- **Class:** correctness (wrong error kind on reachable input; a regression against the merge base).
- **Where:** `src/vfs/storage/backends/database/write_checks.py:189-191` (`_verify_and_apply_edits`). `measure_text(text)` runs before `validated_edit(...)`, and `measure_text` encodes the text (`src/vfs/models/version.py:88`). The validation that classifies the bad text is `src/vfs/storage/editing.py:42-49`, one line too late.
- **Repro:** engines SQLite and Postgres 16.16. Command: `cd /home/user/vfs && VFS_TEST_POSTGRES_URL=postgresql+asyncpg://<user>:<password>@<host>:<port>/<database> timeout 150 uv run python <scratch>/cb2_edit_surrogate.py`.

```python
"""CB-2 repro: edit with a lone surrogate in ``new`` raises out of the verb; write refuses the same text as invalid."""
import asyncio
import os
import sys
import tempfile
from contextlib import asynccontextmanager

sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage  # noqa: E402
from vfs import AsyncVirtualFileSystem, Entry  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM, ALICE = Authority.system(), Authority.of(Principal("alice"))


@asynccontextmanager
async def mounted(engine):
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
            try:
                yield storage
            finally:
                await storage.close()
    else:
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage


async def attempt(label, call):
    try:
        answer = await asyncio.wait_for(call, 20)
        print(f"  {label:28} answered success={answer.success} {[(e.kind.value, e.message[:44]) for e in answer.errors]}")
    except Exception as exc:  # the escape under test
        print(f"  {label:28} RAISED {type(exc).__name__}: {str(exc)[:70]}")


async def main():
    engines = ["sqlite"] + (["postgres"] if os.environ.get("VFS_TEST_POSTGRES_URL") else [])
    for engine in engines:
        print(f"[{engine}]")
        async with mounted(engine) as storage:
            fs = AsyncVirtualFileSystem()
            await fs.add_mount(storage, "/m", authority=SYSTEM, owned=False)
            await fs.write(entries=[Entry(path="/m/a", content="a\n"), Entry(path="/m/b", content="a\n")], authority=ALICE)
            await attempt("write content=surrogate", fs.write(path="/m/a", content="\ud800", authority=ALICE))
            await attempt("append content=surrogate", fs.write(path="/m/a", content="\ud800", append=True, authority=ALICE))
            await attempt("edit new=surrogate", fs.edit("/m/a", old="a", new="\ud800", authority=ALICE))
            await attempt("edit two files", fs.edit(paths=["/m/a", "/m/b"], old="a", new="\ud800", authority=ALICE))
            await attempt("edit keyed", fs.edit("/m/a", old="a", new="\ud800", request_key="k1", authority=ALICE))
            await attempt("a later healthy edit", fs.edit("/m/a", old="a", new="A", authority=ALICE))
            await fs.close()


asyncio.run(main())
```

- **Observed:** the Postgres leg printed the same lines.

```
[sqlite]
  write content=surrogate      answered success=False [('vfs.invalid', "Invalid: Value error, 'utf-8' codec can't en")]
  append content=surrogate     answered success=False [('vfs.invalid', "Invalid: Value error, 'utf-8' codec can't en")]
  edit new=surrogate           RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 0: surrogate
  edit two files               RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 0: surrogate
  edit keyed                   RAISED UnicodeEncodeError: 'utf-8' codec can't encode character '\ud800' in position 0: surrogate
  a later healthy edit         answered success=True []
```

The same `edit` call against the merge base's source (`git archive origin/dev src/vfs`, extracted outside the repository) printed:

```
edit new surrogate                 answered ok=False [('invalid', "Invalid: Value error, 'utf-8' codec can't encode")]
edit replace_all new surrogate     answered ok=False [('invalid', "Invalid: Value error, 'utf-8' codec can't encode")]
```

- **Expected:** a classified `vfs.invalid`, as `write` gives and as `edit` gave at the merge base. [AGENTS.md](../../../AGENTS.md), "Code smells": bad input becomes "a classified `Result`".
- **Impact:** a lone surrogate reaches `edit` from any JSON caller, because Python's `json` decodes `"\ud800"` to one. A tool call with a broken escape then gets an exception where every other write verb gives a refusal it can read. A front end that does not catch it fails the whole request.
- **Direction:** validate before measuring, or catch the encode error in `_verify_and_apply_edits` and classify it as `invalid` at the target. The answer of the merge base is the one to restore. A test should send `new="\ud800"` through the single, multi-target and keyed forms.
- **Known before?** No. The [pieces 1 and 2 review](2026-12-10-pr-129-correctness-security-review-pieces-1-2.md), probe 2, notes that the diff kernel raises on a lone surrogate as a pure function. It does not report the raise through `fs.edit`.

### CB-3 (Low). The shell's `cp -n -f` keeps the destination; spec 09 says the last of `-n` and `-f` wins

- **Claim:** `cp -n -f a b` and `cp -n --force a b` leave an existing `b` in place and exit 0. `mv -n -f a b` overwrites. Spec 09 states one rule for both programs: the last of `-n` and `-f` wins.
- **Class:** correctness (contract and behaviour disagree).
- **Where:** `crates/vfs-shell/src/programs/files/manage.rs:24-26`. `-f` clears `no_clobber` only `if moving`. The file is unchanged by this diff; the rule it disagrees with is new in [spec 09](../09-cross-mount-copy-and-shell-transfers.md), outcome line 11 and decision 5.
- **Repro:** engine SQLite (the flag parsing is engine-independent). Command: `cd /home/user/vfs && timeout 120 uv run python <scratch>/cb3_cp_force.py`.

```python
"""CB-3 repro: which of -n and -f wins for the shell's cp and mv."""
import asyncio
import tempfile

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import DatabaseStorage

ALICE = Authority.of(Principal("alice"))


async def main():
    with tempfile.TemporaryDirectory() as folder:
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
        fs = AsyncVirtualFileSystem()
        await fs.add_mount(storage, "/a", authority=Authority.system(), owned=False)
        for command in ("cp -f", "cp -n -f", "cp -n --force", "cp -f -n", "mv -f", "mv -n -f", "mv -n --force", "mv -f -n"):
            line = f"echo SRC > /a/s; echo DST > /a/d; {command} /a/s /a/d; echo status=$?; cat /a/d"
            run = await fs.cli(line, authority=ALICE)
            print(f"{command:14} /a/s /a/d  ->", repr(run.stdout), repr(run.stderr))
        await fs.close()
        await storage.close()


asyncio.run(main())
```

- **Observed:**

```
cp -f          /a/s /a/d  -> 'status=0\nSRC\n' ''
cp -n -f       /a/s /a/d  -> 'status=0\nDST\n' ''
cp -n --force  /a/s /a/d  -> 'status=0\nDST\n' ''
cp -f -n       /a/s /a/d  -> 'status=0\nDST\n' ''
mv -f          /a/s /a/d  -> 'status=0\nSRC\n' ''
mv -n -f       /a/s /a/d  -> 'status=0\nSRC\n' ''
mv -n --force  /a/s /a/d  -> 'status=0\nSRC\n' ''
mv -f -n       /a/s /a/d  -> 'status=0\nDST\n' ''
```

- **Expected:** [spec 09](../09-cross-mount-copy-and-shell-transfers.md), outcome: "`mv a b` and `cp a b` overwrite an existing destination file `b` by default (unless `-n` is passed; last of `-n`/`-f` wins)". Decision 5: "support `'f'` / `"--force"` setting `no_clobber = false` (last of `-n`/`-f` wins, matching `rm`)". By that rule `cp -n -f` prints `SRC`.
- **Impact:** small. The destination is kept, never lost, and the exit status is 0, so a script that relies on the spec's rule copies nothing and is not told. The shell's behaviour matches GNU `cp`, where `-n` overrides `-f`.
- **Direction:** decide which is meant. If GNU's rule is meant for `cp`, correct the two sentences of spec 09 and name the difference from `mv` in the `cp` manual entry. If the spec's rule is meant, drop the `if moving` guard. The spec's test list names `mv -n -f` and `cp --force` only, so neither choice is pinned for `cp -n -f` today.
- **Known before?** No. The [spec 09 code review](2026-12-09-spec-09-code-review.md) does not mention it.

### CB-4 (Low). The storage seam stores a non-finite edge, and the two engines store different values

- **Claim:** `fs.mkedge` refuses a non-finite weight or distance, as spec 11 requires. `DatabaseStorage.mkedge` called directly with `Edge.model_construct(..., weight=inf, distance=nan)` succeeds. SQLite stores `(inf, NULL)` and Postgres stores `(inf, NaN)`. A finite `-0.0` sent through `fs.mkedge` reads back `0.0` from SQLite and `-0.0` from Postgres.
- **Class:** parity.
- **Where:** `src/vfs/storage/backends/database/backend.py:1167` (`mkedge` trusts the model). The kernel's re-validation is `src/vfs/base.py:2930` (`_route_edge_batch`); the validator is `src/vfs/models/edge.py:45-48`.
- **Repro:** engines SQLite and Postgres 16.16. Command: `cd /home/user/vfs && VFS_TEST_POSTGRES_URL=postgresql+asyncpg://<user>:<password>@<host>:<port>/<database> timeout 150 uv run python <scratch>/cb4_storage_edge.py`.

```python
"""CB-4 repro: a non-finite edge handed to the storage seam is stored, and the two engines store different values."""
import asyncio
import os
import sys
import tempfile
from contextlib import asynccontextmanager

from sqlalchemy import select

sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage  # noqa: E402
from vfs import AsyncVirtualFileSystem, Entry, Path  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.models.edge import Edge  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

SYSTEM, ALICE = Authority.system(), Authority.of(Principal("alice"))


@asynccontextmanager
async def mounted(engine):
    if engine == "sqlite":
        with tempfile.TemporaryDirectory() as folder:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{folder}/vfs.sqlite")
            try:
                yield storage
            finally:
                await storage.close()
    else:
        async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
            yield storage


async def stored(storage):
    edges = storage._host.tables.edges
    async with storage._host.engine.connect() as connection:
        rows = await connection.execute(select(edges.c.edge_type, edges.c.weight, edges.c.distance).where(edges.c.edge_type != "fs").order_by(edges.c.edge_type))
        return [tuple(row) for row in rows]


async def main():
    engines = ["sqlite"] + (["postgres"] if os.environ.get("VFS_TEST_POSTGRES_URL") else [])
    for engine in engines:
        async with mounted(engine) as storage:
            fs = AsyncVirtualFileSystem()
            await fs.add_mount(storage, "/m", authority=SYSTEM, owned=False)
            await fs.write(entries=[Entry(path="/m/a.md", content="a\n"), Entry(path="/m/b.md", content="b\n")], authority=ALICE)
            through_kernel = Edge.model_construct(source="/m/a.md", target="/m/b.md", edge_type="kernel", weight=float("inf"), distance=float("nan"))
            answer = await fs.mkedge(edges=[through_kernel], authority=ALICE)
            print(f"[{engine}] fs.mkedge(inf, nan):      success={answer.success} {[e.kind.value for e in answer.errors]}")
            at_seam = Edge.model_construct(source=Path("/a.md"), target=Path("/b.md"), edge_type="seam", weight=float("inf"), distance=float("nan"))
            answer = await storage.mkedge(edges=[at_seam], authority=ALICE)
            print(f"[{engine}] storage.mkedge(inf, nan): success={answer.success} {[e.kind.value for e in answer.errors]}")
            answer = await fs.mkedge(edges=[Edge(source="/m/a.md", target="/m/b.md", edge_type="zero", weight=-0.0, distance=-0.0)], authority=ALICE)
            print(f"[{engine}] fs.mkedge(-0.0, -0.0):    success={answer.success}")
            print(f"[{engine}] stored (type, weight, distance): {await stored(storage)}")
            await fs.close()


asyncio.run(main())
```

- **Observed:**

```
[sqlite] fs.mkedge(inf, nan):      success=False ['vfs.invalid']
[sqlite] storage.mkedge(inf, nan): success=True []
[sqlite] fs.mkedge(-0.0, -0.0):    success=True
[sqlite] stored (type, weight, distance): [('seam', inf, None), ('zero', 0.0, 0.0)]
[postgres] fs.mkedge(inf, nan):      success=False ['vfs.invalid']
[postgres] storage.mkedge(inf, nan): success=True []
[postgres] fs.mkedge(-0.0, -0.0):    success=True
[postgres] stored (type, weight, distance): [('seam', inf, nan), ('zero', -0.0, -0.0)]
```

- **Expected:** [spec 11](../11-multi-mount-keyed-replay-and-edge-finiteness.md), outcome 3: the refusal exists "so in-process values, SQLite/Postgres storage, and JSON wire payloads are always one identical value". The kernel path meets that for non-finite values. The storage seam does not, and `-0.0` differs by sign bit between the engines.
- **Impact:** small. No verb of `AsyncVirtualFileSystem` reaches the seam with an unvalidated edge; a caller that holds a storage object directly can. `-0.0 == 0.0` in every numeric comparison, so only a bit-exact consumer sees the sign.
- **Direction:** leave as is and state the seam's trust in the `mkedge` docstring, or re-validate at the seam, which costs one `isfinite` an edge. For `-0.0`, a sentence in the `Edge` docstring is enough.
- **Known before?** Yes. The [spec 11 code review](2026-12-09-spec-11-code-review.md) lists both as Low 3 and Low 4 and left them as they are. That review did not note that the two engines store a different value for NaN.

## Regression probes of earlier findings

Every High and Medium finding of the code reviews of specs 07 to 12 was run again at `a910d1f5`.

| Earlier finding | Engine(s) | Result |
|---|---|---|
| Spec 07, High 1: a damaged or unhashed source whose bytes equal a healthy occupant corrupts version 1 on the next write | SQLite, Postgres | Holds. The copy mints version 2, the next write warns about version 2, and `read(version=1)` returns the body |
| Spec 07, High 2: `[(a, a), (b, a)]` under `replace=True` reports a wrong first row | SQLite, Postgres | Holds. The batch is refused `invalid` for `move` and `copy`, with nothing written |
| Spec 07, Medium 3: stale markdown links after an indexed `.md` occupant is replaced by an unhashed source | SQLite, Postgres | Holds. After `rebuild` the occupant's link edges are the new body's |
| Spec 07, Medium 4: large bodies hashed on the event loop in a replacing copy | SQLite, Postgres | Holds. Two 100 KB digests ran off the loop thread, none on it |
| Spec 08, Medium 1: no test that the sync facade forwards `copy(if_vids=)` | test | Holds. The `copy` arm exists in `tests/test_sync.py` and passes |
| Spec 09, High 1: delete and recreate at version 1 between the sizing read and the body read copies a stale exec bit | SQLite to Postgres, Postgres to SQLite | Holds. The copy answers a retryable `conflict` and writes nothing |
| Spec 09, Medium 2: a failing destination `stat` silently strips `+x` | SQLite to Postgres, Postgres to SQLite | Holds. The copy fails `unavailable` and writes nothing |
| Spec 10, High 1: a destination `if_vids` miss borrows another pair's `vfs.target` and `dest` | SQLite, Postgres | Holds. At the kernel the original call is now refused `invalid` (a key that is both a source and a destination). At the storage seam, as the system actor, the destination miss stays bare and only the genuine source miss carries the record |
| Spec 10, Medium 2: a later pair's destination suppresses the record on an earlier source miss | SQLite, Postgres | Holds. The earlier miss carries `vfs.target` and `dest` |
| Spec 11, Medium 1: the two-mount replay test asserts too little | SQLite, Postgres (test) | Holds. The test pins zero mutations and `counted(...) == ["SELECT"]`, and passes on both |
| Spec 11, Medium 2: no test for `model_copy(update=)` or for finite extremes | test | Holds. Both tests exist and pass |
| Spec 12, High 1: an append after a recovery overwrite of a mismatch-damaged file corrupts the healthy version | SQLite, Postgres | Holds for the reported case. Does not hold when the row below is a tail: CB-1 |
| Spec 12, High 2: a tail anchored on a row with no payload | SQLite, Postgres | Holds. `read(version=2)` returns the body |
| Spec 12, Medium 3: a refused `add`-rung source-flip append joins a body table | SQLite, Postgres | Holds. No statement of the refused call names `vfs_content` or `vfs_blobs` |
| Spec 12, Medium 4: `Version.stored_payload()` and `Version.reconstruct()` fail on tail rows | test | Holds. The tail-row tests in `tests/models/test_models.py` pass |

## Hypotheses not confirmed

- A replacing copy leaves stale or duplicated chunk rows. Not shown; rebuild replaced them (probe 4).
- A hidden occupant that the caller may still create over, outside a label below the posture. No such state was reachable through the verbs.
- A deadlock between the edit row lock and `move`, `delete` or `append` on Postgres. None inside a 90-second deadline (probe 25).
- A lost update in crossing multi-target edits. None; all landed.
- A shared request key discloses another caller's receipt. Not shown.
- The rival-probe `exists` sites (`_classify_arbitration_loss`, `_resolve_rows`) disclose occupant keys below `read`. They are reached only inside a race window, which no probe drove.
- The in-memory shell host (`crates/vfs-shell/src/host/memory.rs`) disagrees with the Python host on `replace`. The crate tests were not run.
- A 10,000-pair replacing `move` on Postgres or replacing `copy` on SQLite breaks a cap. Only the 500- and 1,000-pair legs ran for those two; their counts were linear and matched the other engine.
- The 12 and 14 statements a pair of a transfer batch grew with this diff. Not measured at the merge base. The merge base's module docstring already describes per-pair reads, and the count is the same with and without `replace`.
- A version row is inserted between a tail and the row it is anchored on. No producer was found.
- Version pruning breaks a chain. Only the destroy path deletes version rows, and it deletes them all.
- `mkedge` stores a lone surrogate in `context` on SQLite. It does, and it did at the merge base; outside this diff.
- `edit` rewrites every CRLF of a file to LF. It does, and it did at the merge base (probe 30).
- `versions()` of a trash path answers `not_found`. Observed once; outside pieces 3 and 4.
- An owner restores an own tombstone into a directory whose posture is `none`. Observed in probe 17; not compared with the merge base.
