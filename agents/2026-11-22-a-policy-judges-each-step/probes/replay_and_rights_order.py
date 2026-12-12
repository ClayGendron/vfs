"""Probe 2: verify live PR #118 stored replay vs rights/gate ordering on dev@4cfbc4a."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FsPath
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, Path, Principal, SQLiteStorage
from vfs.result_errors import ErrorKind

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))


def attach_counter(storage: SQLiteStorage) -> list[str]:
    stmts: list[str] = []

    def before_cursor_execute(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        first = statement.strip().split(None, 1)[0].upper() if statement.strip() else ""
        if first in ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA", "ANALYZE"):
            return
        if "sqlite_stat" in statement:
            return
        stmts.append(first)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", before_cursor_execute)
    return stmts


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_a = FsPath(tmp) / "a.db"
        db_b = FsPath(tmp) / "b.db"
        store_a = SQLiteStorage(path=str(db_a))
        store_b = SQLiteStorage(path=str(db_b))
        fs = AsyncVirtualFileSystem(storage=store_a, default_authority=SYSTEM)
        await fs.add_mount(store_b, "/b", posture="none", authority=SYSTEM)

        # Setup /team on root with posture=none, grant alice read_write, create system-owned file
        await fs.mkdir("/team", authority=SYSTEM)
        await fs.set_posture("/team", "none", authority=SYSTEM)
        await fs.grant("/team", "alice", "read_write", authority=SYSTEM)
        await fs.write(path="/team/sys.txt", content="initial\n", authority=SYSTEM)

        stmts_a = attach_counter(store_a)
        stmts_b = attach_counter(store_b)

        print("=== 1. STORAGE REPLAY VS RIGHTS REVOCATION (non-owned file, move) ===")
        stmts_a.clear()
        r1 = await fs.move("/team/sys.txt", "/team/moved.txt", request_key="k-move-1", authority=ALICE)
        print(f"  first move: success={r1.success}, rows={len(r1.rows)}, sql={stmts_a}")

        # Revoke alice's grant on /team completely (posture is none)
        await fs.revoke("/team", "alice", authority=SYSTEM)

        # Resend the exact same keyed move
        stmts_a.clear()
        r2 = await fs.move("/team/sys.txt", "/team/moved.txt", request_key="k-move-1", authority=ALICE)
        print(
            f"  resend after revoke (same key): success={r2.success}, rows={len(r2.rows)}, "
            f"errors={[str(e.kind) for e in r2.errors]}, sql={stmts_a}"
        )

        # Same move WITHOUT key is refused not_found (hidden) or permission_denied
        stmts_a.clear()
        r_keyless = await fs.move("/team/moved.txt", "/team/moved2.txt", authority=ALICE)
        print(
            f"  keyless move after revoke: success={r_keyless.success}, "
            f"errors={[str(e.kind) for e in r_keyless.errors]}, sql={stmts_a}"
        )

        print("\n=== 2. CHANGED ARGS UNDER LIVE KEY AFTER REVOKE ===")
        stmts_a.clear()
        r_diff = await fs.move("/team/moved.txt", "/team/other.txt", request_key="k-move-1", authority=ALICE)
        print(
            f"  diff args same key after revoke: success={r_diff.success}, "
            f"errors={[(str(e.kind), e.message) for e in r_diff.errors]}, sql={stmts_a}"
        )

        print("\n=== 3. DIFFERENT CALLER WITH SAME KEY ===")
        stmts_a.clear()
        r_bob = await fs.move("/team/sys.txt", "/team/moved.txt", request_key="k-move-1", authority=BOB)
        print(
            f"  bob same key: success={r_bob.success}, "
            f"errors={[str(e.kind) for e in r_bob.errors]}, sql={stmts_a}"
        )

        print("\n=== 4. ROUTER GATE (READ-ONLY MAP) VS STORED REPLAY ===")
        await fs.grant("/b", "alice", "read_write", authority=SYSTEM)
        stmts_b.clear()
        rb1 = await fs.write(path="/b/doc.txt", content="v1", request_key="k-ro-1", authority=ALICE)
        print(f"  first write on /b: success={rb1.success}, sql={stmts_b}")
        await fs.update_mount("/b", permissions="read", authority=SYSTEM)
        stmts_b.clear()
        rb2 = await fs.write(path="/b/doc.txt", content="v1", request_key="k-ro-1", authority=ALICE)
        print(
            f"  resend after /b set read-only: success={rb2.success}, "
            f"errors={[str(e.kind) for e in rb2.errors]}, sql={stmts_b}"
        )
        # Re-open /b write permission and revoke Alice's grant -> replay still hits!
        await fs.update_mount("/b", permissions="read_write", authority=SYSTEM)
        await fs.revoke("/b", "alice", authority=SYSTEM)
        stmts_b.clear()
        rb3 = await fs.write(path="/b/doc.txt", content="v1", request_key="k-ro-1", authority=ALICE)
        print(
            f"  resend after /b reopened + grant revoked: success={rb3.success}, "
            f"errors={[str(e.kind) for e in rb3.errors]}, sql={stmts_b}"
        )

        print("\n=== 5. REFUSED FIRST SEND STORES NOTHING; RESEND AFTER GRANT SUCCEEDS ===")
        stmts_b.clear()
        rf1 = await fs.write(path="/b/new.txt", content="v1", request_key="k-refused-1", authority=ALICE)
        print(f"  first send (no grant): success={rf1.success}, errors={[str(e.kind) for e in rf1.errors]}")
        await fs.grant("/b", "alice", "read_write", authority=SYSTEM)
        stmts_b.clear()
        rf2 = await fs.write(path="/b/new.txt", content="v1", request_key="k-refused-1", authority=ALICE)
        print(
            f"  second send (after grant): success={rf2.success}, errors={[str(e.kind) for e in rf2.errors]}, "
            f"rows={len(rf2.rows)}"
        )

        print("\n=== 6. WRITE PRELUDE REFUSAL (APPEND + EXECUTABLE) VS STORED REPLAY ===")
        await fs.write(path="/b/app.txt", content="a", authority=SYSTEM)
        ra1 = await fs.write(path="/b/app.txt", content="b", append=True, request_key="k-app-1", authority=ALICE)
        print(f"  first append: success={ra1.success}, rows={len(ra1.rows)}")
        await fs.revoke("/b", "alice", authority=SYSTEM)
        stmts_b.clear()
        ra2 = await fs.write(path="/b/app.txt", content="b", append=True, request_key="k-app-1", authority=ALICE)
        print(
            f"  resend append after revoke: success={ra2.success}, "
            f"errors={[str(e.kind) for e in ra2.errors]}, sql={stmts_b}"
        )

        print("\n=== 7. KEYED WRITE WITH STALE IF_VID AFTER COMMIT (REPLAY WINS OVER STALE VID) ===")
        await fs.grant("/b", "alice", "read_write", authority=SYSTEM)
        st = await fs.stat("/b/app.txt", authority=ALICE)
        vid0 = st.rows[0].vid
        rv1 = await fs.write(
            path="/b/app.txt", content="c", if_vid=vid0, request_key="k-vid-1", authority=ALICE
        )
        assert rv1.success
        stmts_b.clear()
        rv2 = await fs.write(
            path="/b/app.txt", content="c", if_vid=vid0, request_key="k-vid-1", authority=ALICE
        )
        print(
            f"  resend with now-stale if_vid: success={rv2.success}, "
            f"errors={[str(e.kind) for e in rv2.errors]}, sql={stmts_b}"
        )

        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
