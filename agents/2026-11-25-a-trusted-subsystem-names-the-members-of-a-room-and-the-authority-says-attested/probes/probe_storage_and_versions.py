"""Probe 2: Live multi-subject rights meet, version attribution, and SQL/Pydantic checks on dev@4cfbc4a."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path as FSPath

from pydantic import ValidationError
from sqlalchemy import select, update

from vfs.authority import Authority, Principal
from vfs.models.entry import Entry, EntryRow
from vfs.models.rows import build_vfs_tables
from vfs.models.version import Version
from vfs.paths import Path
from vfs.result_errors import ErrorKind
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.backends.memory import InMemoryStorage


async def _read_versions(storage: DatabaseStorage, path: str) -> list[dict[str, object]]:
    tables = storage._host.tables
    async with storage._host.session_factory() as session:
        entry_id = await session.scalar(
            select(tables.entry.c.entry_id).where(tables.entry.c.path == path, tables.entry.c.deleted_at.is_(None))
        )
        assert entry_id is not None
        rows = (
            await session.execute(
                select(
                    tables.versions.c.version_number,
                    tables.versions.c.actor,
                    tables.versions.c.provenance,
                    tables.versions.c.source_identity,
                    tables.versions.c.content,
                )
                .where(tables.versions.c.entry_id == entry_id)
                .order_by(tables.versions.c.version_number)
            )
        ).mappings()
        out = [dict(r) for r in rows]
        for row in out:
            subs = (
                await session.execute(
                    select(tables.version_subjects.c.principal_id).where(
                        tables.version_subjects.c.entry_id == entry_id,
                        tables.version_subjects.c.version_number == row["version_number"],
                    )
                )
            ).scalars()
            row["subjects"] = sorted(subs)
    return out


async def _run_backend(label: str, storage: DatabaseStorage) -> None:
    print(f"\n=== Backend: {label} ({type(storage).__name__}) ===")
    sys_auth = Authority.system()
    bridge = Principal("bridge", kind="service", scopes=frozenset({"vfs:attest-members"}))
    room_ab = Authority.on_behalf_of({Principal("a"), Principal("b")}, actor=bridge, source_identity="bridge")
    room_abc = Authority.on_behalf_of(
        {Principal("a"), Principal("b"), Principal("unseen-c")}, actor=bridge, source_identity="bridge"
    )
    room_a_only = Authority.on_behalf_of({Principal("a")}, actor=bridge, source_identity="bridge")

    # Root posture none, /public posture read
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=sys_auth)).success
    assert (await storage.mkdir(path=Path("/public"), authority=sys_auth)).success
    assert (await storage.set_posture(path=Path("/public"), posture="read", authority=sys_auth)).success

    # Create files: shared, a-only, bridge-only, public
    entries = [
        Entry(path=Path("/shared.txt"), content="v1-shared"),
        Entry(path=Path("/only_a.txt"), content="secret-a"),
        Entry(path=Path("/only_bridge.txt"), content="secret-bridge"),
        Entry(path=Path("/public/readme.txt"), content="hello-everyone"),
    ]
    assert (await storage.write(entries=entries, authority=sys_auth)).success

    # Grant /shared.txt read_write to a and b; /only_a.txt read to a; /only_bridge.txt read_write to bridge
    for path, principal, level in (
        ("/shared.txt", "a", "read_write"),
        ("/shared.txt", "b", "read_write"),
        ("/only_a.txt", "a", "read"),
        ("/only_bridge.txt", "bridge", "read_write"),
    ):
        assert (await storage.grant(path=Path(path), principal=principal, level=level, authority=sys_auth)).success

    # 1. Room {a, b}: sees /shared.txt and /public/readme.txt, NOT /only_a.txt or /only_bridge.txt
    r_shared = await storage.read(path=Path("/shared.txt"), authority=room_ab)
    r_only_a = await storage.read(path=Path("/only_a.txt"), authority=room_ab)
    r_only_bridge = await storage.read(path=Path("/only_bridge.txt"), authority=room_ab)
    r_missing = await storage.read(path=Path("/does_not_exist.txt"), authority=room_ab)
    ls_root = await storage.ls(path=Path("/"), authority=room_ab)

    print("  room {a,b} read /shared.txt:", r_shared.success, [row.content for row in r_shared.rows])
    print("  room {a,b} read /only_a.txt:", r_only_a.success, [e.kind.value for e in r_only_a.errors])
    print("  room {a,b} read /only_bridge.txt:", r_only_bridge.success, [e.kind.value for e in r_only_bridge.errors])
    print("  room {a,b} read /does_not_exist.txt:", r_missing.success, [e.kind.value for e in r_missing.errors])
    print("  room {a,b} ls /:", [str(row.path) for row in ls_root.rows])
    assert r_shared.success and r_shared.rows[0].content == "v1-shared"
    assert not r_only_a.success and r_only_a.errors[0].kind is ErrorKind.not_found
    assert not r_only_bridge.success and r_only_bridge.errors[0].kind is ErrorKind.not_found
    assert [str(row.path) for row in ls_root.rows] == ["/public", "/shared.txt"]

    # 2. Unseen 3rd subject {a, b, unseen-c}: hides /shared.txt, keeps /public/readme.txt visible
    r_abc_shared = await storage.read(path=Path("/shared.txt"), authority=room_abc)
    r_abc_public = await storage.read(path=Path("/public/readme.txt"), authority=room_abc)
    print("  room {a,b,unseen-c} read /shared.txt:", r_abc_shared.success, [e.kind.value for e in r_abc_shared.errors])
    print("  room {a,b,unseen-c} read /public/readme.txt:", r_abc_public.success, [row.content for row in r_abc_public.rows])
    assert not r_abc_shared.success and r_abc_shared.errors[0].kind is ErrorKind.not_found
    assert r_abc_public.success and r_abc_public.rows[0].content == "hello-everyone"

    # 3. Single-subject room owns new row; multi-subject room owns nothing
    assert (await storage.mkdir(path=Path("/rooms"), authority=sys_auth)).success
    assert (await storage.grant(path=Path("/rooms"), principal="a", level="read_write", authority=sys_auth)).success
    assert (await storage.grant(path=Path("/rooms"), principal="b", level="read_write", authority=sys_auth)).success
    assert (await storage.write(entries=[Entry(path=Path("/rooms/one.txt"), content="1")], authority=room_a_only)).success
    assert (await storage.write(entries=[Entry(path=Path("/rooms/two.txt"), content="2")], authority=room_ab)).success
    async with storage._host.session_factory() as session:
        t = storage._host.tables.entry
        owners = dict(
            (await session.execute(select(t.c.path, t.c.owner_id).where(t.c.path.in_(["/rooms/one.txt", "/rooms/two.txt"])))).all()
        )
    print("  created row owners:", owners)
    assert owners == {"/rooms/one.txt": "a", "/rooms/two.txt": None}

    # 4. Overwrite /shared.txt under room_ab, then identical rewrite
    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v2-shared")], authority=room_ab)).success
    assert (await storage.write(entries=[Entry(path=Path("/shared.txt"), content="v2-shared")], authority=room_ab)).success
    versions = await _read_versions(storage, "/shared.txt")
    print("  versions after overwrite + identical rewrite:", versions)
    assert len(versions) == 1
    assert versions[0]["actor"] == "bridge"
    assert versions[0]["source_identity"] == "bridge"
    assert versions[0]["provenance"] == "constructed"
    assert versions[0]["subjects"] == ["a", "b"]

    # 5. Store and read back literal 'attested' directly in vfs_versions.provenance (String(16))
    tables = storage._host.tables
    prov_col = tables.versions.c.provenance
    print(f"  vfs_versions.provenance column type: {prov_col.type!r} (length={prov_col.type.length})")
    async with storage._host.session_factory() as session:
        async with session.begin():
            await session.execute(
                update(tables.versions)
                .where(tables.versions.c.version_number == 1)
                .values(provenance="attested")
            )
    versions_after = await _read_versions(storage, "/shared.txt")
    print("  SQL round-trip with provenance='attested':", versions_after[0]["provenance"])
    assert versions_after[0]["provenance"] == "attested"

    await storage.close()


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db_url = f"sqlite+aiosqlite:///{FSPath(tmp) / 'probe.db'}"
        await _run_backend("SQLite DatabaseStorage", DatabaseStorage(url=db_url))
    await _run_backend("InMemoryStorage", InMemoryStorage())

    print("\n=== Pydantic Version & EntryRow checks on dev@4cfbc4a ===")
    print("  EntryRow has provenance field:", "provenance" in EntryRow.model_fields)
    print("  Version.provenance annotation:", Version.model_fields["provenance"].annotation)
    for prov in ("edge", "constructed", "system", None):
        v = Version(
            file=Path("/shared.txt"),
            number=1,
            is_snapshot=True,
            content="hi",
            content_hash="a" * 64,
            actor="bridge",
            subjects=("a", "b"),
            provenance=prov,  # type: ignore[arg-type]
            source_identity="bridge",
        )
        assert v.provenance == prov
    print("  Version accepts existing Provenance values ('edge', 'constructed', 'system', None): OK")

    try:
        Version.model_validate({
            "file": "/shared.txt",
            "number": 1,
            "is_snapshot": True,
            "content": "hi",
            "content_hash": "a" * 64,
            "actor": "bridge",
            "subjects": ("a", "b"),
            "provenance": "attested",
            "source_identity": "bridge",
        })
        print("  Version accepts 'attested': UNEXPECTED")
    except ValidationError as exc:
        print(f"  Version rejects 'attested' on dev@4cfbc4a as expected: {exc.errors()[0]['msg']}")

    tables = build_vfs_tables()
    print(f"  vfs_versions.provenance SQLAlchemy type: {tables.versions.c.provenance.type!r}")
    print(f"  vfs_edges.provenance SQLAlchemy type: {tables.edges.c.provenance.type!r}")


if __name__ == "__main__":
    asyncio.run(main())
