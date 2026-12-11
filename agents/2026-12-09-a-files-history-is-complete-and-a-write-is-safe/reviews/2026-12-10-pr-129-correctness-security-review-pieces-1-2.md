# Pull request 129: correctness and security review by executed probes, pieces 1 and 2

Diff reviewed: `origin/dev...a910d1f5` (merge base `4cfbc4a2`). Pieces covered: 1 and 2, specs 01 to 06 (body-start attribution and diff sizes, `versions()`, `read(version=N)`, salvage reads, non-laundering writes, `accept_body`).

The history and write-safety behaviour held under attack on both engines. No probe laundered a damaged body, lost or duplicated a version, leaked history across a delete and recreate, or let a caller other than the system actor accept a body. One High finding stands: on Postgres a `versions()` call that lists more than about 7,000 version rows fails, so the 10,000-file listing that spec 02 promises does not run there. Three smaller findings follow: a forged row in the rendered listing, a warning that names the wrong version after `accept_body`, and a kernel panic on a zero cap that an earlier review already reported.

Method. Every claim below comes from a script that was executed. 21 probe scripts and 4 repro scripts ran, from the repository root, each under a timeout. Nothing in `src/`, `tests/` or `crates/` was changed. The code under `src/`, `tests/` and `crates/` at the current branch head is identical to `a910d1f5`; the later commits add review files only.

Engines. SQLite ran on a file database per probe. The designated Postgres server on port 15416 was down when the probes started. The Postgres probes therefore ran against a separate Postgres 16.16 instance with default settings (`max_stack_depth` 2MB) and pgvector 0.8.1. Other Postgres major versions were not run.

## What was attacked and held

| # | Probe | Engine(s) | Result |
|---|---|---|---|
| 1 | Diff kernel against an independent LCS reference on 40,000 random and mutated pairs: CRLF, no trailing newline, empty bodies, multi-byte text, `U+2028`, form feed, NUL | pure function | 0 mismatches |
| 2 | Diff kernel edge cases: batch equals single for 3 and 64 pairs, empty batch, 11 named cases, a lone surrogate | pure function | Equal to the reference; the surrogate raises a plain `UnicodeEncodeError` |
| 3 | Diff kernel work on adversarial shapes: a Python replica of the loop counts line comparisons over 7 shape families at edit distance 128 | pure function | Replica and kernel agree; worst count is 1.17 × (D² + N); no superquadratic shape found |
| 4 | Model-based random walk: write, append, edit, move, chmod, copy, replacing copy, replacing move, delete, restore by 4 actors; after every step the listing, each `read(version=N)`, the diff sizes and the "one live-body row per file" invariant are checked against a model | SQLite, 7 seeds, 150 to 200 steps | 0 disagreements |
| 5 | The same walk | Postgres, 3 seeds, 150 steps | 0 disagreements |
| 6 | `accept_body` by every caller other than the system actor: owner, `read_write` grantee, delegated authority, anonymous, omitted authority, a named session, the storage called directly | SQLite, Postgres | Pathless `permission_denied` each time, identical to the answer for an absent path; the file stays damaged; the shell has no such command (exit 127) |
| 7 | `accept_body` by the system actor on a directory, the root, a healthy file, an absent path, a deleted name, a trash path, an unhashed body, a missing body, a mismatched body, and twice in a row | SQLite, Postgres | `wrong_kind`, `invalid`, `unchanged`, `not_found`, `not_found`, `invalid`, integrity error, integrity error, `updated` with `accepted_as_version` set, then `unchanged` |
| 8 | Overwrite of a damaged file: 3 fault kinds × 4 incoming bodies (original bytes, bytes as found, other bytes, bytes source), with and without a metadata gap | SQLite, Postgres | Output identical on both engines; each overwrite archives the pre-image under its old recorded hash and warns once, naming a label that `read(version, verify=False)` serves |
| 9 | Append, empty append, edit and chmod on a damaged file, 3 fault kinds | SQLite, Postgres | Append and edit refuse with an integrity error and change nothing; chmod keeps the fault |
| 10 | Transfers around damage: replacing copy and replacing move over a damaged destination, copy and move of a damaged source, delete then restore | SQLite, Postgres | The fault is preserved or archived; no path ends with a damaged body under a fresh hash |
| 11 | 24 concurrent callers on one file: overwrite, append, edit and mixed storms | SQLite, Postgres | No exception; version numbers unique and strictly ordered; every body matches its hash and size; diff sizes match the reference; attribution matches the body written; exactly one live row |
| 12 | Existence and damage oracles under posture `none`: 5 callers (no right, anonymous, `list`, `read` on the file, `read` on the directory) × 11 calls, a real path against an absent sibling, healthy and damaged | SQLite, Postgres | 0 differences for callers without `read`; no integrity data reaches a caller without the right |
| 13 | Rights changed both ways, and history across delete then recreate by another owner | SQLite, Postgres | After revoke the old token and `read(version=1)` answer `not_found`; after recreate the new owner sees one row, old labels answer `not_found`, and the old token is refused as belonging to another file |
| 14 | 10,000 files in one call: create, overwrite, `versions(paths=…)` at limit 1, limit 2 and limit 2³¹−1, directory copy, identical rewrite | SQLite | All succeed; 36, 35, 3, 4, 46 and 2 statements; at most 32,700 binds |
| 15 | 10,000 files in one call: create, overwrite, directory copy, identical rewrite | Postgres | All succeed; 30, 27, 33 and 2 statements. The listing does not: see CA-1 |
| 16 | Append chains: 30 appends to text and to bytes, every version read back, then the chain anchor tampered | SQLite, Postgres | Every version exact; the 10 versions that depend on the tampered anchor answer `mismatch` and salvage with a warning; the next snapshot and later appends are unaffected |
| 17 | `versions()` ingress and cursors: 6 bad limits, 9 malformed tokens, a forged vid, a token from another path, a token used by another caller after a newer write, `after` with `paths`, a batch with duplicates, an absent path and a directory | SQLite, Postgres | Every bad input is `invalid`; the stale token pages correctly; per-path errors sit beside good rows |
| 18 | `read(version=N)` ingress: 0, −1, `True`, `"1"`, `1.0`, 2³¹, 2³¹−1, with `range`, with `paths`, bad `verify` values | SQLite, Postgres | `invalid` for each bad shape; `not_found` for 2³¹−1 |
| 19 | Salvage through every face: router, anonymous, session, duplicate batch, column projections; the warning through `to_str` and a payload round trip | SQLite, Postgres | `success=True` with one warning per served body; a metadata-only projection fetches no body and warns of nothing, as a verified read does |
| 20 | Shell on a damaged file (`cat`, `head`, `wc`, `grep`, `>>`) and the `versions` builtin (rows, `-n`, bad options, absent path, directory, pipe, bytes rows) | SQLite, Postgres | "Input/output error" with exit 1 (`grep` exit 2); the builtin prints one line per row and the continuation on stderr |
| 21 | Attribution of delegated, anonymous and system writers | SQLite, Postgres | Subjects sorted; anonymous is `anon`; the system actor has no subjects |
| 22 | Keyed replay of an overwrite of a damaged file: same key again, same key with other arguments, same key by another caller, a refused edit retried after the heal | SQLite, Postgres | The replay returns the stored warning; no second evidence row; the refused edit succeeds once healed |
| 23 | Batch atomicity: a damaged overwrite beside a member with a stale `if_vid`; an edit batch with one damaged target | SQLite, Postgres | The whole batch fails; version row count unchanged; the damaged file is still damaged |
| 24 | 50 damaged files overwritten with their original bytes in one call, then the same call again | SQLite, Postgres | 50 warnings, 50 evidence rows, then `unchanged` with no warning |
| 25 | A second mount: continuation keys, a token carried to a same-named file on the other storage, salvage, `accept_body`, a batch across both mounts | SQLite, Postgres | Paths and keys are rebased to the mount; the foreign token is refused |
| 26 | Sync face and sessions: `versions`, `read(version=, verify=)`, `accept_body` by a named caller, by the system actor, in a session | SQLite | Same answers as the async face |
| 27 | 3.3 MiB bodies: two-sided rewrite, append, clean truncation, one-line prepend, exact read-back | SQLite, Postgres | Sizes are `None` only beyond the declared caps and render as `-`; one-sided changes are exact |
| 28 | `accept_body` under rivals: 6 concurrent calls; an overwrite inside the prepare-to-commit window; a second tamper inside the window | SQLite, Postgres | One call wins and five answer `conflict`; the rival overwrite wins and nothing is accepted; the second tamper is not accepted and the file stays damaged |
| 29 | Text that is not UTF-8 in a text column: verified read, salvage, edit, append, overwrite, salvage of the archived row | SQLite | `mismatch` without retry; salvage serves `U+FFFD` with a warning; edit and append refuse; the overwrite archives |
| 30 | `Versions.to_str(budget=b)` for every budget from 1 to the whole length, three answers | SQLite | Never longer than the whole; longer than the budget only below the 71 to 73 character truncation notice |
| 31 | History verbs on a deleted name, on its trash path, on an absent name | SQLite, Postgres | `not_found` alike |

Pre-existing behaviour seen and not counted: on Postgres, 24 concurrent unconditional overwrites of one file give 8 successes and 16 retryable `conflict` answers. The message and the retry loop are on `origin/dev`.

## Findings

### CA-1 (High). On Postgres, `versions()` fails once one call lists more than about 7,000 version rows

- **Claim:** A `versions()` call on Postgres answers `vfs.unsupported` with no rows when the page holds between 7,000 and 8,000 `(file, version)` pairs or more. A 10,000-file listing fails. So does one file with 8,000 versions at `limit=8000`. SQLite serves the same calls.
- **Class:** scale, parity.
- **Where:** `src/vfs/storage/backends/database/history.py:334-343` (`_fetch_subjects`). The same construct is at `src/vfs/storage/backends/database/version_reads.py:418-423` (`_version_pair_statements`).
- **Repro:** engine Postgres 16.16, default settings. Command: `cd /home/user/vfs && VFS_TEST_POSTGRES_URL=postgresql+asyncpg://<user>:<password>@<host>:<port>/<database> timeout 420 uv run python r1_pg_versions.py`.

```python
"""CA-1 repro: versions() on Postgres fails once one call lists about 7,000 (file, version) pairs."""
import asyncio
import os
import sys

from sqlalchemy import event, text

sys.path.insert(0, os.getcwd())
from tests.support.server_schemas import server_storage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.models import Entry  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage.protocol import PublicVersionTarget  # noqa: E402

ALICE = Authority.of(Principal("alice"))


def show(label, res):
    first = res.errors[0] if res.errors else None
    print(f"{label}: success={res.success} rows={len(res.rows)}" + (f" kind={first.kind} retryable={first.retryable}\n    message={' '.join(first.message.split())[:230]}" if first else ""))


async def main() -> None:
    async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
        await storage.first_touch()
        failed = []
        event.listen(storage._host.engine.sync_engine, "handle_error", lambda ctx: failed.append(" ".join(ctx.statement.split())))
        async with storage._host.engine.connect() as conn:
            print("server:", (await conn.execute(text("SHOW server_version"))).scalar_one(), "| max_stack_depth:", (await conn.execute(text("SHOW max_stack_depth"))).scalar_one())
        paths = [Path(f"/audit/f{i:05d}.txt") for i in range(10_000)]
        assert (await storage.write(entries=[Entry(path=p, content=f"one {i}\n") for i, p in enumerate(paths)], parents=True, authority=ALICE)).success
        for n in (6_000, 7_000, 8_000, 10_000):
            show(f"versions(paths={n:>6}) limit=1", await storage.versions(paths=paths[:n], authority=ALICE))
        print("failing statement:", failed[-1][:60], "...", failed[-1][failed[-1].index(" WHERE "):][:110], f"... ({len(failed[-1]):,} characters)")
        for _ in range(3):
            assert (await storage.write(entries=[Entry(path=p, content=f"again {_}\n") for p in paths[:2_500]], authority=ALICE)).success
        show("versions(paths=  2500) limit=4 (10,000 rows)", await storage.versions(paths=paths[:2_500], limit=4, authority=ALICE))
        hot = Path("/audit/hot.log")
        for k in range(0, 8_000, 500):
            for j in range(k, k + 500):
                assert (await storage.write(entries=[Entry(path=hot, content=f"{j}\n")], authority=ALICE)).success
        show("versions(path=one file with 8,000 versions, limit=8000)", await storage.versions(path=hot, limit=8_000, authority=ALICE))
        show("versions(same file, limit=1000)", await storage.versions(path=hot, limit=1_000, authority=ALICE))
        show("read_versions(7,999 historical targets), the private seam", await storage.read_versions(targets=[PublicVersionTarget(hot, k) for k in range(1, 8_000)], authority=ALICE))
        print("failing statement:", failed[-1][:44], "...", failed[-1][failed[-1].index(" WHERE "):][:90], "...")


asyncio.run(asyncio.wait_for(main(), 400))
```

- **Observed:**

```text
server: 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1) | max_stack_depth: 2MB
versions(paths=  6000) limit=1: success=True rows=6000
versions(paths=  7000) limit=1: success=True rows=7000
versions(paths=  8000) limit=1: success=False rows=0 kind=vfs.unsupported retryable=False
    message=Unsupported: versions exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded HINT: Increase the configuration parameter "max_stack_depth" (currently 2048kB), af
versions(paths= 10000) limit=1: success=False rows=0 kind=vfs.unsupported retryable=False
    message=Unsupported: versions exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded HINT: Increase the configuration parameter "max_stack_depth" (currently 2048kB), af
failing statement: SELECT vfs_t_1911e7e6f60c.vfs_version_subjects.entry_id, vfs ...  WHERE (vfs_t_1911e7e6f60c.vfs_version_subjects.entry_id, vfs_t_1911e7e6f60c.vfs_version_subjects.version_numb ... (169,389 characters)
versions(paths=  2500) limit=4 (10,000 rows): success=False rows=0 kind=vfs.unsupported retryable=False
    message=Unsupported: versions exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded HINT: Increase the configuration parameter "max_stack_depth" (currently 2048kB), af
versions(path=one file with 8,000 versions, limit=8000): success=False rows=0 kind=vfs.unsupported retryable=False
    message=Unsupported: versions exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded HINT: Increase the configuration parameter "max_stack_depth" (currently 2048kB), af
versions(same file, limit=1000): success=True rows=1000
read_versions(7,999 historical targets), the private seam: success=False rows=0 kind=vfs.unsupported retryable=False
    message=Unsupported: read exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded HINT: Increase the configuration parameter "max_stack_depth" (currently 2048kB), after
failing statement: SELECT vfs_t_1911e7e6f60c.vfs_versions.entry ...  WHERE (vfs_t_1911e7e6f60c.vfs_versions.entry_id, vfs_t_1911e7e6f60c.vfs_versions.version_ ...
```

  The same 10,000-file listing on SQLite returns 10,000 correct rows in 3 statements (probe 14).

- **Expected:** Spec 02, cost section: "Per batch (10,000-file default audit batch, `limit=1`): … 1 entry statement, 1 batch version seek statement, and 1 chunked subjects statement on SQLite and Postgres". Spec 02 also says a listing "must issue bounded set-based statements for batches". `AGENTS.md`, Production posture: "Batches of 10,000+ files in a single call are a supported contract" and "No statement may grow unboundedly with batch size".
- **Impact:** The cause is one statement shape. The subjects lookup sends every emitted pair in one row-value list, `(entry_id, version_number) IN ((…), (…), …)`. The slice is sized by bind parameters only, about 16,350 pairs. Postgres runs out of parser stack near 7,500 pairs at its default `max_stack_depth`. The limit counts rows, not files, so three shapes fail: a wide batch, a narrower batch with a larger `limit`, and one hot file with a long history. The answer is not retryable and blames a "single-value limit", which does not tell the caller to ask for less. Postgres is the production engine at the reference deployment, where the 10,000-file audit listing is the stated multiplier. The private `read_versions` seam fails the same way above about 7,500 historical targets; the public `read(version=N)` takes one path and is not affected. No test in `tests/storage/database/test_history.py`, `tests/support/history_contract.py` or `tests/storage/database/test_version_reads.py` runs a listing of this size on any engine.
- **Direction:** Bound the pair slice by the engine's expression depth as well as by binds, as `scope.py:324` and `arms_within` already do, or join a `VALUES` list as `batch_version_meta_statement` does on Postgres. A script-side patch that caps the slice at `expression_depth_budget - EXPRESSION_DEPTH_RESERVE` (936 pairs) made the 10,000-file listing succeed on Postgres with all subjects correct, in 11 subject statements. The same row-value list is at `indexing.py:936`, outside these pieces and not probed.
- **Known before?** No. The spec 02 code review recorded the 10,000-file listing as clean after running it on SQLite. The spec 03 code review's H2 fix introduced `_version_pair_statements` and pinned it on Postgres by compilation only. Neither ran the statement on a live Postgres.

### CA-2 (Medium). A writer's name with a newline forges rows and a continuation line in `Versions.to_str()`

- **Claim:** `Versions.to_str()` prints `actor` verbatim. A principal whose name holds a newline and pipes adds a full table row attributed to another writer, and a `more:` line with a made-up key, to the text every reader of that file's history receives.
- **Class:** security (output injection, forged attribution).
- **Where:** `src/vfs/results/versions.py:306-308` (`_render_row_line`, the fall-through `str(val)`).
- **Repro:** engine SQLite; the renderer is engine-independent. Command: `cd /home/user/vfs && timeout 90 uv run python r2_actor.py`.

```python
"""CA-2 repro: an actor name holding a newline forges rows in the rendered text of versions()."""
import asyncio
import tempfile

from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.storage.backends.database import DatabaseStorage

FORGED = "mallory |\n| /notes.md | v9 | 2026-01-01T00:00:00Z | alice | +0 -0 | 1B |\nmore: /notes.md after=9." + "a" * 20


async def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=f"sqlite+aiosqlite:///{d}/vfs.sqlite"))
        alice, system = Authority.of(Principal("alice")), Authority.system()
        assert (await fs.write(path="/notes.md", content="a\n", authority=Authority.of(Principal(FORGED)))).success
        assert (await fs.write(path="/notes.md", content="b\n", authority=alice)).success
        listed = await fs.versions("/notes.md", authority=alice)
        text = listed.to_str()
        print(f"rows returned: {len(listed.rows)}; table lines rendered: {sum(1 for ln in text.splitlines() if ln.startswith('| /notes.md'))}; next_versions: {dict(listed.next_versions)}")
        print(text)
        shell = await fs.cli("versions /notes.md", authority=alice)
        print(f"shell builtin, same history: {len(shell.stdout.splitlines())} lines")
        granted = await fs.grant("/notes.md", "eve |\n| forged | row |", "read", authority=system)
        print("sibling renderer, Grants.to_str():")
        print((await fs.grants("/notes.md", authority=system)).to_str() if granted.success else granted.errors)
        await fs.close()


asyncio.run(asyncio.wait_for(main(), 60))
```

- **Observed:**

```text
rows returned: 2; table lines rendered: 3; next_versions: {}
| path | version | created_at | actor | diff | size_bytes |
| --- | --- | --- | --- | --- | --- |
| /notes.md | v2 | 2026-12-10T11:46:03Z | alice | +1 -1 | 2B |
| /notes.md | v1 | 2026-12-10T11:46:03Z | mallory |
| /notes.md | v9 | 2026-01-01T00:00:00Z | alice | +0 -0 | 1B |
more: /notes.md after=9.aaaaaaaaaaaaaaaaaaaa | +1 -0 | 2B |
shell builtin, same history: 2 lines
sibling renderer, Grants.to_str():
| path_prefix | principal_id               | level      | granted_by | granted_at                 |
| ----------- | -------------------------- | ---------- | ---------- | -------------------------- |
| /           | *                          | read_write | system     | 2026-12-10 11:46:03.242533 |
| /notes.md   | eve \| \| forged \| row \| | read       | system     | 2026-12-10 11:46:04.878534 |
```

- **Expected:** One rendered line per returned row. Spec 02 decision 7 makes actor a default column of the text. The answer holds 2 rows and no continuation key; the text shows 3 rows and a continuation. The shell builtin for the same verb collapses whitespace in the actor (`src/vfs/shell/programs.py`), and `Grants.to_str()` escapes pipes and newlines in a principal.
- **Impact:** The rendered text is what a model-driven caller reads. A writer with `write` on a file can make the listing claim that another principal wrote a version that does not exist, and can plant a continuation key. The planted key is refused if used, so the damage is false attribution, not access. The precondition is a principal name with a newline: `Principal` accepts any non-empty string up to 255 characters, so whether it is reachable depends on where the embedding application takes names from. The stored row and the structured answer stay correct.
- **Direction:** Escape or collapse cell text in `_render_row_line` the way `Grants.to_str()` does; `subjects` takes the same path and needs the same treatment.
- **Known before?** Partly. The spec 02 code review raised L1 for the shell builtin's TSV output with the same hostile name. It was fixed there only. The Python text face was not raised.

### CA-3 (Low). After a metadata gap, the `accept_body` warning names a version that no read can find

- **Claim:** `accept_body` builds its warning from the entry version. After a move or chmod the evidence row keeps the older body-start label. `read(path, version=<warned version>, verify=False)` then answers `not_found`. The overwrite warning from spec 05 names the archived label and works.
- **Class:** correctness.
- **Where:** `src/vfs/storage/backends/database/acceptance.py:253-261` (`_commit_acceptance`, the `Finding` built from `candidate.version` and `candidate.vid`).
- **Repro:** engines SQLite and Postgres. Command: `cd /home/user/vfs && VFS_TEST_POSTGRES_URL=<url> timeout 150 uv run python r3_accept_gap.py` (without the variable only SQLite runs).

```python
"""CA-3 repro: after a metadata gap, accept_body's warning names a version no salvage read can find."""
import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.getcwd())
from tests.support.integrity_contract import plant_rewrite  # noqa: E402
from tests.support.server_schemas import server_storage  # noqa: E402
from vfs.authority import Authority, Principal  # noqa: E402
from vfs.models import Entry  # noqa: E402
from vfs.paths import Path  # noqa: E402
from vfs.storage import ResolvedPair  # noqa: E402
from vfs.storage.backends.database import DatabaseStorage  # noqa: E402

ALICE, SYSTEM = Authority.of(Principal("alice")), Authority.system()


async def scenario(name, storage, by_accept: bool) -> None:
    old, path = Path("/draft.md"), Path("/notes.md")
    assert (await storage.write(entries=[Entry(path=old, content="original\n")], authority=ALICE)).success  # v1
    assert (await storage.move(operations=[ResolvedPair(old, path)], authority=ALICE)).success  # v2, no body
    assert (await storage.chmod(path=path, executable=True, authority=ALICE)).success  # v3, no body
    await plant_rewrite(storage, "/notes.md", "as found\n")
    if by_accept:
        answer = await storage.accept_body(path=path, authority=SYSTEM)
    else:
        answer = await storage.write(entries=[Entry(path=path, content="replacement\n")], authority=ALICE)
    warning = answer.errors[0]
    named = warning.data["version"]
    listed = [(r.version, r.accepted_as_version) for r in (await storage.versions(path=path, authority=SYSTEM)).rows]
    at_named = await storage.read(path=path, version=named, verify=False, authority=SYSTEM)
    at_one = await storage.read(path=path, version=1, verify=False, authority=SYSTEM)
    print(f"[{name}] {'accept_body' if by_accept else 'overwrite  '}: warning names version {named}; history (version, accepted_as_version)={listed}")
    print(f"[{name}]   read(version={named}, verify=False): {[r.content for r in at_named.rows] or [x.message for x in at_named.errors]}")
    print(f"[{name}]   read(version=1, verify=False): {[r.content for r in at_one.rows] or [x.message for x in at_one.errors]}")


async def main() -> None:
    for by_accept in (True, False):
        with tempfile.TemporaryDirectory() as d:
            storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{d}/vfs.sqlite")
            await storage.first_touch()
            await scenario("sqlite", storage, by_accept)
            await storage.close()
        if os.environ.get("VFS_TEST_POSTGRES_URL"):
            async with server_storage("VFS_TEST_POSTGRES_URL") as storage:
                await storage.first_touch()
                await scenario("postgres", storage, by_accept)


asyncio.run(asyncio.wait_for(main(), 120))
```

- **Observed:**

```text
[sqlite] accept_body: warning names version 3; history (version, accepted_as_version)=[(4, None), (1, 4)]
[sqlite]   read(version=3, verify=False): ['Not found: no version 3']
[sqlite]   read(version=1, verify=False): ['as found\n']
[postgres] accept_body: warning names version 3; history (version, accepted_as_version)=[(4, None), (1, 4)]
[postgres]   read(version=3, verify=False): ['Not found: no version 3']
[postgres]   read(version=1, verify=False): ['as found\n']
[sqlite] overwrite  : warning names version 1; history (version, accepted_as_version)=[(4, None), (1, None)]
[sqlite]   read(version=1, verify=False): ['as found\n']
[sqlite]   read(version=1, verify=False): ['as found\n']
[postgres] overwrite  : warning names version 1; history (version, accepted_as_version)=[(4, None), (1, None)]
[postgres]   read(version=1, verify=False): ['as found\n']
[postgres]   read(version=1, verify=False): ['as found\n']
```

- **Expected:** Spec 05 says the damaged pre-image is "readable via `read(path, version=old, verify=False)`" and the warning names "the displaced version and `vid`". Spec 06 decision 5 says the `accept_body` warning carries "old `version=n`", written for the case where the body started at `n`. With a gap the two read differently, and the code follows the letter of spec 06.
- **Impact:** An `accept_body` call after a rename or a mode change returns a version number that leads nowhere. The evidence is intact at the older label and the listing shows it through `accepted_as_version`, so nothing is lost. Any file moved or chmod-ed since its last body write is affected.
- **Direction:** Name the completed row's label in the warning, as the overwrite path does, or state in spec 06 that the entry version is intended and which call finds the evidence.
- **Known before?** Partly. The spec 05 code review raised the same defect for the overwrite warning as H4, and it was fixed there (regression probe below holds). The `accept_body` warning arrived with spec 06 and was not raised.

### CA-4 (Low). A zero edit-distance cap panics the diff kernel

- **Claim:** `line_diff_stats(old, new, max_edit_distance=0)` on two bodies that differ in the middle panics in Rust. It reaches Python as `pyo3_runtime.PanicException`, which is not an `Exception`. The batch form fails the whole batch.
- **Class:** correctness.
- **Where:** `crates/vfs-core/src/diff.rs:74-82` (`v` has length `2 * limit + 1`; `v[idx + 1]` is read at `idx = limit`). Public wrappers at `src/vfs/models/versioning.py:67` and `:84`.
- **Repro:** pure function, no engine. Command: `cd /home/user/vfs && timeout 60 uv run python r4_diff_panic.py`.

```python
"""CA-4 repro: a zero edit-distance cap panics the diff kernel instead of answering None."""
from vfs.models.versioning import line_diff_stats, line_diff_stats_batch

for cap in (2, 1, 0):
    for label, call in (("single", lambda: line_diff_stats("a\n", "b\n", max_edit_distance=cap)), ("batch", lambda: line_diff_stats_batch([("same\n", "same\n"), ("a\n", "b\n")], max_edit_distance=cap))):
        try:
            print(f"max_edit_distance={cap} {label}: {call()}")
        except BaseException as exc:  # noqa: BLE001
            print(f"max_edit_distance={cap} {label}: raised {type(exc).__module__}.{type(exc).__name__} (an Exception subclass: {isinstance(exc, Exception)}): {str(exc)[:90]}")
```

- **Observed** (the two Rust backtraces on stderr are cut to their first lines):

```text
max_edit_distance=2 single: (1, 1)
max_edit_distance=2 batch: [(0, 0), (1, 1)]
max_edit_distance=1 single: None
max_edit_distance=1 batch: [(0, 0), None]

thread '<unnamed>' (29791) panicked at crates/vfs-core/src/diff.rs:81:18:
index out of bounds: the len is 1 but the index is 1
max_edit_distance=0 single: raised pyo3_runtime.PanicException (an Exception subclass: False): index out of bounds: the len is 1 but the index is 1

thread '<unnamed>' (29791) panicked at crates/vfs-core/src/diff.rs:81:18:
index out of bounds: the len is 1 but the index is 1
max_edit_distance=0 batch: raised pyo3_runtime.PanicException (an Exception subclass: False): index out of bounds: the len is 1 but the index is 1
```

- **Expected:** The docstring of `line_diff_stats`: "Returns `None` only when both trimmed middles remain non-empty and exceed `DIFF_MAX_CHANGED_BYTES` or *max_edit_distance*." A cap of 0 with a non-empty middle exceeds the cap, so the answer is `None`.
- **Impact:** No verb reaches it. The storage calls the batch form with the default cap of 4,096 (`versions.py`), and negative or oversized caps raise `OverflowError` at the binding. The blast radius is a direct caller of the public function.
- **Direction:** Return `None` when the cap is 0 and both middles are non-empty, or size the buffer for the read at `idx + 1`.
- **Known before?** Yes. The code style review of this pull request raised it as Q-24, and its validation confirmed it at Medium. It is unfixed at `a910d1f5`.

## Regression probes of earlier findings

Each High and Medium finding of the earlier per-spec code reviews was replayed against `a910d1f5`. A finding about coverage, documentation or test quality has no behaviour to replay; where a test was named as its fix, that test was run alone with `-n 0`.

| Earlier finding | Engine | Result |
|---|---|---|
| Spec 01 H1: repeated-line diff stalls the event loop | pure function; SQLite; Postgres | Holds. The 10,000-line pair answers `None` at once; the 450-pair overwrite commits with sizes (450, 450) |
| Spec 01 H2: fallback archival branch uncovered | SQLite | Holds. `test_missing_live_version_row_falls_back_for_text_and_bytes` passes |
| Spec 01 M1: line-terminator law, repeated trailing line, large append | pure function | Holds. `("a\nb", "a\nb\nb")` gives (1, 0); a 300 KB append gives (1, 0); probe 1 finds 0 mismatches |
| Spec 01 M2: Postgres never run live | Postgres | Holds. Probes 5, 8 to 13, 15, 16 ran live |
| Spec 01 M3: edit pages its pre-images | SQLite; Postgres | Holds. A 10,000-file edit succeeds in 24 and 26 statements, at most 10,003 and 19,894 binds; `test_edit_pages_in_hand_pre_images_and_text_completions` passes |
| Spec 02 H1: SQLite batch listing scans each whole history | SQLite | Holds. The plan seeks `(entry_id=? AND version_number>?)` |
| Spec 02 H2: bytes repr in a projected `data` cell | SQLite; Postgres | Holds. The cell is `[binary /h/bin.dat ? 3B v1]` |
| Spec 02 H3: budgeted rendering overshoots and lengthens | SQLite; Postgres | Holds. Never longer than the whole; over budget only for budgets below the truncation notice itself (probe 30) |
| Spec 02 H4, H5: uncovered statements, drifted tests and docs export | none | Not replayed. Gate matters with no behaviour to probe |
| Spec 02 M1: merged answer drops a branch's continuation key | SQLite; Postgres | Holds. Keys for both mounts survive beside a `not_found` on one of them |
| Spec 03 H1: non-UTF-8 stored text answers a retryable driver error with the bytes | SQLite | Holds. Non-retryable `mismatch`; the message carries no body bytes. Postgres text columns refuse such bytes |
| Spec 03 H2: one statement per version target | SQLite; Postgres | Holds at 1,000 targets: 12 and 5 statements. The statement the fix introduced fails on Postgres above about 7,500 historical pairs: CA-1 |
| Spec 03 H3: duplicate-path batch drops healthy rows and faults | SQLite; Postgres | Holds. Rows `[3]`; faults `chain` v1 twice and `mismatch` v4 |
| Spec 03 H4: many corrupted versions end as a retryable conflict | SQLite; Postgres | Holds. 8 corrupted versions give 8 non-retryable integrity errors |
| Spec 03 M1: uncovered refusal line | none | Not replayed. Probe 18 exercises the refusals through the storage |
| Spec 03 M2: hidden directory answers `wrong_kind` | SQLite; Postgres | Holds. Hidden directory, hidden file and absent path all answer `not_found` |
| Spec 04 H1: a held hash vouches for an unhashed live head; strict read fetches the body | SQLite; Postgres | Holds. `unhashed` error, no row, no statement selecting the body |
| Spec 04 M1: missing regression pins | none | Not replayed as tests. Probes 19 and 25 cover mixed salvage, multi-mount and projection cases |
| Spec 05 H1: a vid minted for every replaced row | SQLite | Holds. `test_a_required_vid_mints_twice_for_each_row` passes |
| Spec 05 H2: stored `lines` off by one | SQLite; Postgres | Holds. Stored counts `[3, 4, 5, 5, 2]` equal the law after write, append, edit and two overwrites |
| Spec 05 H3: dead code under the coverage gate | none | Not replayed. Gate matter |
| Spec 05 H4: overwrite warning after a metadata gap names an unreadable version | SQLite; Postgres | Holds for overwrite. The same shape is open for `accept_body`: CA-3 |
| Spec 05 H5: keyed write truth-tests an answer | SQLite; Postgres | Holds. Keyed writes by two callers answer without raising |
| Spec 05 M1, M2: docstrings, weakened arbitration tests | none | Not replayed. Probe 11 drives committed rivals on both engines |
| Spec 06 H1: row mirror omits `accepted_as_version` | no engine | Holds. `test_every_mirror_matches_its_owning_model_field_type` passes |
| Spec 06 H2: invalid-parameter branch uncovered | SQLite; Postgres | Holds. A non-string path and a non-authority both answer `invalid` |
| Spec 06 M1: `accept_body` accepts NUL bytes and BLOB-affinity text | SQLite | Holds. Both are refused with an integrity error; the version stays 1 |
| Spec 06 M2: Postgres byte conversion and commit retry | Postgres | Holds. A multi-byte body is accepted and then reads verified; a rival change in the window gives `conflict` (probe 28) |

## Hypotheses not confirmed

- A diff input shape that makes the kernel do more than O(D² + N) work: not found in 7 shape families.
- A write-shaped verb that stores a damaged body under a fresh hash without evidence: not found across write, append, edit, replacing move, replacing copy and restore.
- A caller without `read` telling a damaged file from a healthy or an absent one: not found.
- Two writers given the same version number, or a version lost, under 24 concurrent callers: not found.
- A delta chain serving bytes that differ from what was written: not found over 30 appends.
- `verify=False` serving a body to a caller who could not read it verified, or dropping its warning through a face: not found.
- `accept_body` reachable by a non-system caller through the async face, the sync face, a session, the storage or the shell: not found.
- `accept_body` accepting bytes other than those present at commit: not found; a tamper inside the window ends in `conflict`.
- A continuation key working on another path, another storage, or a recreated file: not found.
- A read waiting on a writer: not probed with a counted test; no probe hung, and every script ran under its own deadline.
- An empty-tail append with a stale `if_vid` telling a healthy file from a damaged one for a caller who holds `write`: allowed by spec 05 decision 2; not probed.
- A move carries the whole history to the destination, so a reader of the destination reads versions written at the source path: by design ("move transfers identity"); not probed as a defect.
- A copy of a damaged source over a healthy destination leaves the destination damaged with no warning: spec 05 says a transfer preserves a fault; the healthy pre-image is archived. Not counted.
- On SQLite a 10,000-file edit carries a `vfs.unavailable` warning, "a background planner-statistics pass after an earlier write failed", in most runs: the message and the mechanism are on `origin/dev`; outside this change.
- The row-value list at `indexing.py:936` failing on Postgres as in CA-1: same construct, outside these pieces, not probed.
- Postgres major versions other than 16, and a raised `max_stack_depth`, moving the CA-1 threshold: not run.
