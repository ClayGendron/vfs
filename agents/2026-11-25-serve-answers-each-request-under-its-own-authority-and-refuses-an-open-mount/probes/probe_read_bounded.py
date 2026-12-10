"""Probe 3: Prototype read_bounded SQL query on live SQLite DatabaseStorage."""

from __future__ import annotations

import asyncio
import base64

from sqlalchemy import LargeBinary, cast, func, select, update

from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, Principal
from vfs.models import CONTENT_KINDS
from vfs.paths import Path, TRASH_ROOT
from vfs.results import ErrorKind, Rows, classified, refused, wrong_kind
from vfs.storage.backends.database.reads import (
    effective_columns,
    mappings_by_path,
    observe_for,
    screen,
)
from vfs.storage.backends.database.rights import denied


async def read_bounded_proto(
    storage: DatabaseStorage,
    *,
    path: Path,
    byte_budget: int,
    authority: Authority,
):
    """Prototype DatabaseStorage.read_bounded(): single snapshot metadata + size/length-guarded body fetch."""
    host = storage._host

    async def build(session, view):
        tables = host.tables
        meta_cols = effective_columns(frozenset({"source", "mime_type", "size_bytes", "content_hash"}), content=False)
        found = await mappings_by_path(
            session,
            tables,
            host.profile,
            host.membership_budget,
            [path],
            meta_cols,
            with_entry_id=True,
            judged=view is not None,
        )
        shown, road, missing = await screen(
            session, tables, host.profile, host.membership_budget, [path], found, view
        )
        mapping = shown.get(path)
        if mapping is None:
            if path in road or path == TRASH_ROOT:
                return refused("read", wrong_kind("directory", path))
            return refused("read", missing[path])
        kind = mapping["kind"]
        if kind not in CONTENT_KINDS:
            return refused("read", wrong_kind(kind, path))
        if view is not None and not view.reads(mapping):
            return refused("read", denied(path))

        size_bytes = mapping["size_bytes"]
        source = mapping["source"]
        if size_bytes is None or size_bytes < 0 or source not in {"text", "bytes"}:
            return refused("read", classified(ErrorKind.unavailable, path, detail="unusable resource metadata"))
        if size_bytes > byte_budget:
            return refused(
                "read",
                classified(
                    ErrorKind.budget_exhausted,
                    path,
                    detail="resource exceeds byte budget",
                    data={"size_bytes": size_bytes, "budget": byte_budget},
                ),
            )

        entry_id = mapping["entry_id"]
        if source == "bytes":
            # SQLite: length(data); Postgres: octet_length(data)
            length_expr = func.length(tables.blobs.c.data)
            body_stmt = select(tables.blobs.c.data.label("body")).where(
                tables.blobs.c.entry_id == entry_id,
                length_expr <= byte_budget,
            )
            body_field = "data"
        else:
            # SQLite: length(CAST(content AS BLOB)); Postgres: octet_length(content)
            length_expr = func.length(cast(tables.content.c.content, LargeBinary))
            body_stmt = select(tables.content.c.content.label("body")).where(
                tables.content.c.entry_id == entry_id,
                length_expr <= byte_budget,
            )
            body_field = "content"

        row = (await session.execute(body_stmt)).mappings().one_or_none()
        if row is None or row["body"] is None:
            return refused(
                "read",
                classified(ErrorKind.unavailable, path, detail="resource body unavailable within byte budget"),
            )
        combined = dict(mapping)
        combined[body_field] = row["body"]
        observed = observe_for(view, combined, meta_cols | {body_field}, host.mint)
        return Rows(ops=("read",), rows=[observed])

    return await storage._viewed("read", authority, [str(path)], build, Rows)


async def main() -> None:
    storage = DatabaseStorage(url="sqlite+aiosqlite:///:memory:", posture="none")
    fs = AsyncVirtualFileSystem(storage=storage)
    sys_auth = Authority.system()
    alice = Authority.of(Principal("alice"))
    bob = Authority.of(Principal("bob"))

    assert (await fs.grant("/", "alice", "read_write", authority=sys_auth)).success
    assert (await fs.grant("/listed", "bob", "list", authority=sys_auth)).success

    # 1. Multibyte text 'éé' (2 chars, 4 UTF-8 bytes)
    assert (await fs.write(path="/utf8.txt", content="éé", authority=alice)).success
    # 2. Binary 4 bytes
    raw_blob = b"\xfb\xff!."
    assert (await fs.write(path="/bin.dat", data=raw_blob, authority=alice)).success
    # 3. Empty text and empty bytes
    assert (await fs.write(path="/empty.txt", content="", authority=alice)).success
    assert (await fs.write(path="/empty.bin", data=b"", authority=alice)).success
    # 4. Listed-only file for bob
    assert (await fs.mkdir("/listed", authority=sys_auth)).success
    assert (await fs.write(path="/listed/bare.txt", content="secret", authority=alice)).success
    # 5. Directory
    assert (await fs.mkdir("/dir", authority=sys_auth)).success

    print("=== UTF-8 multibyte 'éé' (4 bytes) ===")
    for b in (3, 4, 5):
        res = await read_bounded_proto(storage, path=Path("/utf8.txt"), byte_budget=b, authority=alice)
        print(f"  budget={b}: success={res.success} content={res.rows[0].content if res.rows else None!r} errors={[(e.kind, e.data) for e in res.errors]}")

    print("\n=== Binary b'\\xfb\\xff!.' (4 bytes) ===")
    for b in (3, 4, 5):
        res = await read_bounded_proto(storage, path=Path("/bin.dat"), byte_budget=b, authority=alice)
        b64 = base64.b64encode(res.rows[0].data).decode("ascii") if res.rows and res.rows[0].data is not None else None
        print(f"  budget={b}: success={res.success} b64={b64!r} errors={[(e.kind, e.data) for e in res.errors]}")

    print("\n=== Empty text & empty bytes ===")
    for p in ("/empty.txt", "/empty.bin"):
        res = await read_bounded_proto(storage, path=Path(p), byte_budget=0, authority=alice)
        row = res.rows[0] if res.rows else None
        print(f"  {p} budget=0: success={res.success} source={row.source if row else None} content={row.content if row else None!r} data={row.data if row else None!r}")

    print("\n=== TOCTOU race: stat sees 2B 'é', replaced by 16B 'é'*8 before read_bounded(4) ===")
    assert (await fs.write(path="/race.txt", content="é", authority=alice)).success
    st = await fs.stat("/race.txt", authority=alice)
    print("  stat size_bytes:", st.rows[0].size_bytes)
    assert (await fs.write(path="/race.txt", content="é" * 8, authority=alice)).success
    res_race = await read_bounded_proto(storage, path=Path("/race.txt"), byte_budget=4, authority=alice)
    print("  after replace, read_bounded(4):", res_race.success, [(e.kind, e.data) for e in res_race.errors])

    print("\n=== Corrupt stored size_bytes (claims 2, actual body is 16 bytes) ===")
    async with storage._host.session_factory() as session:
        t = storage._host.tables.entry
        await session.execute(update(t).where(t.c.path == "/race.txt").values(size_bytes=2))
        await session.commit()
    res_corrupt = await read_bounded_proto(storage, path=Path("/race.txt"), byte_budget=4, authority=alice)
    print("  corrupt size_bytes=2, actual=16, budget=4:", res_corrupt.success, [(e.kind, e.message) for e in res_corrupt.errors])

    print("\n=== Bytes file with text rendering: selects only vfs_blobs.data, never vfs_content ===")
    from datetime import UTC, datetime
    from sqlalchemy import event, insert
    assert (await fs.write(path="/doc.bin", data=b"ABCD", authority=alice)).success
    async with storage._host.session_factory() as session:
        t_entry = storage._host.tables.entry
        t_content = storage._host.tables.content
        eid = (await session.execute(select(t_entry.c.entry_id).where(t_entry.c.path == "/doc.bin"))).scalar_one()
        now = datetime.now(UTC)
        await session.execute(
            insert(t_content).values(entry_id=eid, content="RENDERED TEXT THAT MUST NOT BE READ", created_at=now)
        )
        await session.commit()
    sql_log: list[str] = []
    event.listen(storage.engine.sync_engine, "before_cursor_execute", lambda c, cu, s, p, ctx, em: sql_log.append(s))
    res_doc = await read_bounded_proto(storage, path=Path("/doc.bin"), byte_budget=10, authority=alice)
    print("  bytes-with-rendering:", res_doc.success, "data:", res_doc.rows[0].data, "content:", res_doc.rows[0].content)
    print("  any SQL touched vfs_content:", any("vfs_content" in s for s in sql_log))
    print("  body SQL:", [s for s in sql_log if "vfs_blobs" in s])

    print("\n=== Rights & visibility checks ===")
    for label, p, who in [
        ("missing (alice)", "/nope.txt", alice),
        ("hidden (bob)", "/utf8.txt", bob),
        ("list-only bare (bob)", "/listed/bare.txt", bob),
        ("directory (alice)", "/dir", alice),
    ]:
        res = await read_bounded_proto(storage, path=Path(p), byte_budget=100, authority=who)
        print(f"  {label}: success={res.success} errors={[(e.kind, e.message) for e in res.errors]}")

    await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
