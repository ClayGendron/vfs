"""Cross-mount file copy: read on source mount, write on destination mount."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, cast

import pytest
from sqlalchemy import update

from tests.support.base_doubles import RecorderStorage
from tests.support.database_helpers import begin_as_writer
from tests.support.integrity_contract import plant_hash
from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage, Path
from vfs import pairs as pairs_mod
from vfs.authority import Authority, Principal
from vfs.models import Change, EntryRow
from vfs.models.entry import BodyMetrics
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.vid import Vid

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))
LEVELS = ("none", "list", "read", "add", "contribute", "read_write")


async def _two_mounts(
    *,
    src_storage: Any | None = None,
    dst_storage: Any | None = None,
    src_permissions: Any = "read_write",
    dst_permissions: Any = "read_write",
    src_deny_ops: tuple[Any, ...] = (),
    dst_deny_ops: tuple[Any, ...] = (),
) -> tuple[AsyncVirtualFileSystem, Any, Any]:
    fs = AsyncVirtualFileSystem()
    src = src_storage if src_storage is not None else InMemoryStorage()
    dst = dst_storage if dst_storage is not None else InMemoryStorage()
    await fs.add_mount(src, "/src", permissions=src_permissions, deny_ops=src_deny_ops, authority=SYSTEM)
    await fs.add_mount(dst, "/dst", permissions=dst_permissions, deny_ops=dst_deny_ops, authority=SYSTEM)
    return fs, src, dst


class _CustomSourceStorage(RecorderStorage):
    """Minimal read-only source storage with scriptable sizing and body answers."""

    def __init__(self, handler: Any, *, caps: frozenset[Any] | None = None) -> None:
        super().__init__(caps=caps if caps is not None else frozenset({"read", "stat"}))
        self._handler = handler

    async def read(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[EntryRow]:
        paths = kwargs.get("paths", [])
        columns = kwargs.get("columns")
        self.calls.append(("read", {"paths": list(paths), "columns": columns, "verify": kwargs.get("verify", True)}))
        return await self._handler(list(paths), columns)


class _SpyStorage(InMemoryStorage):
    """InMemoryStorage recording every read, stat, and write call made to it."""

    def __init__(self, *, omit_caps: frozenset[str] = frozenset(), transfer_replace: bool = True) -> None:
        super().__init__()
        self._omit_caps = omit_caps
        self._transfer_replace = transfer_replace
        self.log: list[tuple[str, dict[str, Any]]] = []

    def capabilities(self) -> frozenset[Any]:
        return frozenset(c for c in super().capabilities() if c not in self._omit_caps)

    def traits(self) -> dict[str, Any]:
        t = dict(super().traits())
        if not self._transfer_replace:
            t.pop("transfer_replace", None)
        return t

    async def read(
        self, path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        self.log.append(
            ("read", {"paths": list(paths) if paths is not None else [path], "columns": kwargs.get("columns")})
        )
        return await super().read(path=path, paths=paths, **kwargs)

    async def stat(
        self, path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        self.log.append(
            ("stat", {"paths": list(paths) if paths is not None else [path], "columns": kwargs.get("columns")})
        )
        return await super().stat(path=path, paths=paths, **kwargs)

    async def write(self, entries: list[Entry], **kwargs: Any) -> Rows[Change]:
        self.log.append(
            (
                "write",
                {
                    "paths": [e.path for e in entries],
                    "if_absent": kwargs.get("if_absent"),
                    "if_vids": kwargs.get("if_vids"),
                    "executables": [e.executable for e in entries],
                    "external_ids": [e.external_id for e in entries],
                },
            )
        )
        return await super().write(entries=entries, **kwargs)


# ---------------------------------------------------------------------------
# Basic text, bytes, executable, and metadata semantics
# ---------------------------------------------------------------------------


async def test_cross_mount_copy_text_and_bytes_with_single_info_record() -> None:
    dst = _SpyStorage()
    fs, src, _ = await _two_mounts(dst_storage=dst)
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    assert (await fs.write(path="/src/a.txt", content="hello", authority=SYSTEM)).success
    # A write stores no external_id, so the source's is set in its row.
    entry = src._host.tables.entry
    async with src._host.session_factory() as session, session.begin():
        await begin_as_writer(session)
        named = await session.execute(update(entry).where(entry.c.path == "/a.txt").values(external_id="ext-1"))
    assert named.rowcount == 1
    assert (await fs.write(path="/src/b.bin", data=png, authority=SYSTEM)).success
    assert (await fs.mkedge(source="/src/a.txt", target="/src/b.bin", edge_type="refs", authority=SYSTEM)).success

    res = await fs.copy(copies=[("/src/a.txt", "/dst/a.txt"), ("/src/b.bin", "/dst/b.bin")], authority=ALICE)
    assert res.success is True, res.error_message
    assert res.ops == ("copy",)
    assert [r.path for r in res.rows] == [Path("/dst/a.txt"), Path("/dst/b.bin")]

    # Exactly one INFO cross_mount record for the mount pair.
    info_records = [e for e in res.errors if e.kind is ErrorKind.cross_mount]
    assert len(info_records) == 1
    info = info_records[0]
    assert info.severity is Severity.info
    assert info.path == Path("/dst")
    assert info.source == Path("/dst")
    assert info.data == {"copied": 2, "pairs": 2, "vfs.target": "/src"}
    assert "2 of 2 pairs copied" in info.message
    assert "Only a file copy crosses a mount boundary" in str(res)

    # Text and bytes round-trip accurately; bytes starts pending; external_id & edges stay behind.
    read_txt = await fs.read("/dst/a.txt", columns=frozenset({"content"}), authority=ALICE)
    assert read_txt.rows[0].content == "hello"
    # Held on what the destination is asked to write, since a write drops an external_id it is given.
    assert [kwargs["external_ids"] for op, kwargs in dst.log if op == "write"] == [[None, None]]
    read_bin = await fs.read("/dst/b.bin", columns=frozenset({"data", "render_status", "source"}), authority=ALICE)
    assert read_bin.rows[0].data == png
    assert read_bin.rows[0].source == "bytes"
    assert read_bin.rows[0].render_status == "pending"
    edges = await fs.traverse("outbound", "/dst/a.txt", authority=ALICE)
    assert edges.edges == ()
    await fs.close()


async def test_cross_mount_copy_executable_bit_rules() -> None:
    src = _SpyStorage()
    dst = _SpyStorage()
    no_chmod = _SpyStorage(omit_caps=frozenset({"chmod"}))
    no_stat = _SpyStorage(omit_caps=frozenset({"stat"}))
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)
    await fs.add_mount(no_chmod, "/nochmod", authority=SYSTEM)
    await fs.add_mount(no_stat, "/nostat", authority=SYSTEM)

    assert (await fs.write(path="/src/run.sh", content="#!/bin/sh\n", executable=True, authority=SYSTEM)).success
    assert (await fs.write(path="/src/plain.txt", content="plain", executable=False, authority=SYSTEM)).success
    assert (await fs.write(path="/dst/existing.sh", content="old", executable=False, authority=SYSTEM)).success
    assert (await fs.write(path="/dst/keep_x.sh", content="oldx", executable=True, authority=SYSTEM)).success

    # 1. replace=False preserves +x on new file, zero stat calls on dst.
    dst.log.clear()
    r1 = await fs.copy("/src/run.sh", "/dst/new1.sh", authority=ALICE)
    assert r1.success is True
    assert [op for op, _ in dst.log] == ["write"]
    assert (await fs.stat("/dst/new1.sh", authority=ALICE)).rows[0].executable is True

    # 2. replace=True with non-exec source issues zero stat calls and preserves existing +x.
    dst.log.clear()
    r2 = await fs.copy("/src/plain.txt", "/dst/keep_x.sh", replace=True, authority=ALICE)
    assert r2.success is True
    assert [op for op, _ in dst.log] == ["write"]
    assert (await fs.stat("/dst/keep_x.sh", authority=ALICE)).rows[0].executable is True

    # 3. replace=True with +x source: new dest gets +x, existing dest keeps non-exec, via one stat.
    dst.log.clear()
    r3 = await fs.copy(
        copies=[("/src/run.sh", "/dst/new2.sh"), ("/src/run.sh", "/dst/existing.sh")],
        replace=True,
        authority=ALICE,
    )
    assert r3.success is True
    assert [op for op, _ in dst.log] == ["stat", "write"]
    assert (await fs.stat("/dst/new2.sh", authority=ALICE)).rows[0].executable is True
    assert (await fs.stat("/dst/existing.sh", authority=ALICE)).rows[0].executable is False

    # 3b. replace=True with +x source onto an already-existing dest (stat succeeds with all rows present).
    dst.log.clear()
    r3b = await fs.copy("/src/run.sh", "/dst/existing.sh", replace=True, authority=ALICE)
    assert r3b.success is True
    assert [op for op, _ in dst.log] == ["stat", "write"]
    assert (await fs.stat("/dst/existing.sh", authority=ALICE)).rows[0].executable is False

    # 4. replace=True with +x source and if_dest_vids={dest: ABSENT} skips stat and sets +x.
    dst.log.clear()
    r4 = await fs.copy(
        copies=[("/src/run.sh", "/dst/new3.sh")],
        replace=True,
        if_dest_vids={"/dst/new3.sh": ABSENT},
        authority=ALICE,
    )
    assert r4.success is True
    assert [op for op, _ in dst.log] == ["write"]
    assert (await fs.stat("/dst/new3.sh", authority=ALICE)).rows[0].executable is True

    # 5. Dest lacking chmod omits executable (succeeds without unsupported).
    r5 = await fs.copy("/src/run.sh", "/nochmod/run.sh", authority=ALICE)
    assert r5.success is True
    assert no_chmod.log[-1][1]["executables"] == [None]

    # 6. Dest lacking stat under replace=True skips stat and omits executable.
    r6 = await fs.copy("/src/run.sh", "/nostat/run.sh", replace=True, authority=ALICE)
    assert r6.success is True
    assert [op for op, _ in no_stat.log] == ["write"]
    assert no_stat.log[-1][1]["executables"] == [None]
    await fs.close()


# ---------------------------------------------------------------------------
# Up-front endpoint gates, keyed copy, duplicates, and move refusal
# ---------------------------------------------------------------------------


async def test_cross_mount_copy_source_and_dest_gates() -> None:
    # Read-only source mount & copy-masked source mount succeed!
    fs_ro, _src, _dst = await _two_mounts(src_permissions="read", src_deny_ops=("copy",))
    # Seed via underlying storage directly since mount is read-only.
    assert (await _src.write(entries=[Entry(path="/a.txt", content="hi")], authority=SYSTEM)).success
    res = await fs_ro.copy("/src/a.txt", "/dst/a.txt", authority=ALICE)
    assert res.success is True
    assert (await fs_ro.read("/dst/a.txt", authority=ALICE)).rows[0].content == "hi"
    await fs_ro.close()

    # Refusals before any storage call:
    src_rec, dst_rec = RecorderStorage(), RecorderStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src_rec, "/src", authority=SYSTEM)
    await fs.add_mount(dst_rec, "/ro", permissions="read", authority=SYSTEM)
    await fs.add_mount(RecorderStorage(), "/nowrite", deny_ops=("write",), authority=SYSTEM)
    await fs.add_mount(RecorderStorage(), "/nocopy", deny_ops=("copy",), authority=SYSTEM)
    await fs.add_mount(
        _CustomSourceStorage(lambda *_a: None, caps=frozenset({"stat"})),
        "/noread",
        authority=SYSTEM,
    )

    r_ro = await fs.copy("/src/a.txt", "/ro/a.txt", authority=ALICE)
    assert r_ro.errors[0].kind is ErrorKind.read_only
    r_nw = await fs.copy("/src/a.txt", "/nowrite/a.txt", authority=ALICE)
    assert r_nw.errors[0].kind is ErrorKind.unsupported and r_nw.errors[0].path == Path("/nowrite")
    r_nc = await fs.copy("/src/a.txt", "/nocopy/a.txt", authority=ALICE)
    assert r_nc.errors[0].kind is ErrorKind.unsupported and r_nc.errors[0].path == Path("/nocopy")
    r_nr = await fs.copy("/noread/a.txt", "/src/a.txt", authority=ALICE)
    assert r_nr.errors[0].kind is ErrorKind.unsupported and r_nr.errors[0].path == Path("/noread")
    r_trash = await fs.copy("/trash/src/a.txt", "/ro/a.txt", authority=ALICE)
    assert r_trash.errors[0].kind is ErrorKind.invalid and r_trash.errors[0].path == Path("/trash/src/a.txt")
    r_dst_vfs = await fs.copy("/src/a.txt", "/trash/ro/a.txt", authority=ALICE)
    assert r_dst_vfs.errors[0].kind is ErrorKind.invalid and r_dst_vfs.errors[0].path == Path("/trash/ro/a.txt")
    assert src_rec.calls == [] and dst_rec.calls == []
    await fs.close()


async def test_move_and_keyed_copy_across_mounts_refused_before_storage() -> None:
    src = RecorderStorage(replay=False)
    dst = RecorderStorage(replay=False)
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)

    mv = await fs.move("/src/a.txt", "/dst/a.txt", authority=ALICE)
    assert mv.success is False
    assert mv.errors[0].kind is ErrorKind.cross_mount
    assert "a move stays within one mount" in mv.errors[0].message
    assert mv.errors[0].path == Path("/src/a.txt")
    assert (mv.errors[0].data or {}).get("vfs.target") == "/dst/a.txt"

    # Keyed cross-mount copy refuses cross_mount BEFORE reading replay trait!
    cp_keyed = await fs.copy("/src/a.txt", "/dst/a.txt", request_key="k1", authority=ALICE)
    assert cp_keyed.success is False
    assert cp_keyed.errors[0].kind is ErrorKind.cross_mount
    assert "keyed copy stays within one mount" in cp_keyed.errors[0].message
    assert src.calls == [] and dst.calls == []
    await fs.close()


async def test_duplicate_destination_across_mounts_refused_up_front() -> None:
    src, dst = RecorderStorage(), RecorderStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)

    # Both cross-mount, replace=False -> bare exists at dest, target = later src.
    r1 = await fs.copy(copies=[("/src/a.txt", "/dst/out.txt"), ("/src/b.txt", "/dst/out.txt")], authority=ALICE)
    assert r1.success is False
    assert r1.errors[0].kind is ErrorKind.exists
    assert r1.errors[0].path == Path("/dst/out.txt")
    assert r1.errors[0].data == {"vfs.target": "/src/b.txt"}

    # Mixed in-mount + cross-mount (in-mount first, then cross-mount), replace=True -> invalid.
    r2 = await fs.copy(
        copies=[("/dst/local.txt", "/dst/out.txt"), ("/src/a.txt", "/dst/out.txt")],
        replace=True,
        authority=ALICE,
    )
    assert r2.success is False
    assert r2.errors[0].kind is ErrorKind.invalid
    assert r2.errors[0].path == Path("/dst/out.txt")
    assert "duplicate destination" in r2.errors[0].message

    # Mixed cross-mount first, then in-mount, replace=False -> bare exists.
    r3 = await fs.copy(
        copies=[("/src/a.txt", "/dst/out.txt"), ("/dst/local.txt", "/dst/out.txt")],
        authority=ALICE,
    )
    assert r3.success is False
    assert r3.errors[0].kind is ErrorKind.exists
    assert r3.errors[0].path == Path("/dst/out.txt")
    assert r3.errors[0].data == {"vfs.target": "/dst/local.txt"}
    assert src.calls == [] and dst.calls == []
    await fs.close()


# ---------------------------------------------------------------------------
# Occupied / tombstoned / replace=True / if_vids / write-delegation semantics
# ---------------------------------------------------------------------------


async def test_occupied_tombstoned_and_replace_across_mounts() -> None:
    src = _SpyStorage()
    # Destination explicitly omits transfer_replace trait — cross-mount copy uses write, not copy!
    dst = _SpyStorage(transfer_replace=False)
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)

    assert (await fs.write(path="/src/a.txt", content="new-body", authority=SYSTEM)).success
    assert (await fs.write(path="/dst/occ.txt", content="old-body", authority=BOB)).success
    assert (await fs.write(path="/dst/gone.txt", content="trashed-body", authority=BOB)).success
    assert (await fs.delete("/dst/gone.txt", authority=SYSTEM)).success

    # Occupied with replace=False -> exists.
    refused_occ = await fs.copy("/src/a.txt", "/dst/occ.txt", authority=ALICE)
    assert refused_occ.success is False
    assert refused_occ.errors[0].kind is ErrorKind.exists

    # Tombstoned with replace=False creates a new file and leaves the tombstone restorable.
    over_tomb = await fs.copy("/src/a.txt", "/dst/gone.txt", authority=ALICE)
    assert over_tomb.success is True
    assert (await fs.read("/dst/gone.txt", authority=ALICE)).rows[0].content == "new-body"
    assert (await fs.read("/trash/dst/gone.txt", authority=SYSTEM)).rows[0].content == "trashed-body"

    # replace=True updates occupant in place keeping entry_id/owner, archiving old body as version,
    # even without transfer_replace trait on dst.
    before = (await fs.stat("/dst/occ.txt", authority=SYSTEM)).rows[0]
    replaced = await fs.copy("/src/a.txt", "/dst/occ.txt", replace=True, authority=ALICE)
    assert replaced.success is True
    after = (await fs.stat("/dst/occ.txt", authority=SYSTEM)).rows[0]
    assert after.version == (before.version or 0) + 1
    assert (await fs.read("/dst/occ.txt", authority=ALICE)).rows[0].content == "new-body"
    vers = await fs.versions("/dst/occ.txt", authority=SYSTEM)
    assert len(vers.rows) == 2

    # Replacing a damaged occupant preserves integrity warning on write.
    assert (await fs.write(path="/dst/dmg.txt", content="clean", authority=SYSTEM)).success
    await plant_hash(dst, "/dmg.txt", "0" * 64)
    dmg_res = await fs.copy("/src/a.txt", "/dst/dmg.txt", replace=True, authority=ALICE)
    assert dmg_res.success is True
    assert any(e.kind is ErrorKind.integrity and e.severity is Severity.warning for e in dmg_res.errors)
    await fs.close()


async def test_cross_mount_replace_if_vids_and_write_delegation() -> None:
    fs, _src, _dst = await _two_mounts()
    assert (await fs.write(path="/src/a.txt", content="alpha", authority=SYSTEM)).success
    assert (await fs.write(path="/dst/occ.txt", content="beta", authority=SYSTEM)).success
    assert (await fs.write(path="/dst/same.txt", content="alpha", authority=SYSTEM)).success
    assert (await fs.write(path="/dst/local.txt", content="local", authority=SYSTEM)).success
    assert (await fs.mkdir("/dst/dir", authority=SYSTEM)).success

    occ_vid = (await fs.stat("/dst/occ.txt", authority=SYSTEM)).rows[0].vid
    same_vid = (await fs.stat("/dst/same.txt", authority=SYSTEM)).rows[0].vid
    assert occ_vid is not None and same_vid is not None
    wrong_vid = cast("Vid", "a" * 20)

    # Stale vid refuses conflict.
    stale = await fs.copy(
        copies=[("/src/a.txt", "/dst/occ.txt")], replace=True, if_dest_vids={"/dst/occ.txt": wrong_vid}, authority=ALICE
    )
    assert stale.success is False and stale.errors[0].kind is ErrorKind.conflict

    # ABSENT on occupied refuses exists (carrying occupant vid/version).
    occ_abs = await fs.copy(
        copies=[("/src/a.txt", "/dst/occ.txt")], replace=True, if_dest_vids={"/dst/occ.txt": ABSENT}, authority=ALICE
    )
    assert occ_abs.success is False and occ_abs.errors[0].kind is ErrorKind.exists

    # Matching vid succeeds.
    matched = await fs.copy(
        copies=[("/src/a.txt", "/dst/occ.txt")], replace=True, if_dest_vids={"/dst/occ.txt": occ_vid}, authority=ALICE
    )
    assert matched.success is True

    # Mixed in-mount + cross-mount if_dest_vids targeting the same destination mount routes cleanly!
    occ_vid2 = (await fs.stat("/dst/occ.txt", authority=SYSTEM)).rows[0].vid
    assert occ_vid2 is not None
    mixed = await fs.copy(
        copies=[("/dst/local.txt", "/dst/in_dest.txt"), ("/src/a.txt", "/dst/occ.txt")],
        replace=True,
        if_dest_vids={"/dst/in_dest.txt": ABSENT, "/dst/occ.txt": occ_vid2},
        authority=ALICE,
    )
    assert mixed.success is True

    # Write-delegation: live directory at dest -> wrong_kind("directory") without if_dest_vids, conflict with vid.
    dir_plain = await fs.copy("/src/a.txt", "/dst/dir", replace=True, authority=ALICE)
    assert dir_plain.success is False and dir_plain.errors[0].kind is ErrorKind.wrong_kind
    assert (dir_plain.errors[0].data or {}).get("kind") == "directory"
    dir_vid = await fs.copy(
        copies=[("/src/a.txt", "/dst/dir")], replace=True, if_dest_vids={"/dst/dir": wrong_vid}, authority=ALICE
    )
    assert dir_vid.success is False and dir_vid.errors[0].kind is ErrorKind.conflict

    # Write-delegation: identical-body dest with stale if_dest_vids answers unchanged.
    idem = await fs.copy(
        copies=[("/src/a.txt", "/dst/same.txt")],
        replace=True,
        if_dest_vids={"/dst/same.txt": wrong_vid},
        authority=ALICE,
    )
    assert idem.success is True and idem.rows[0].status == "unchanged"

    # Destination mount without vid trait refuses unsupported up front.
    no_vid = RecorderStorage(vid=False)
    await fs.add_mount(no_vid, "/novid", authority=SYSTEM)
    unvidded = await fs.copy(
        copies=[("/src/a.txt", "/novid/out.txt")],
        replace=True,
        if_dest_vids={"/novid/out.txt": ABSENT},
        authority=ALICE,
    )
    assert unvidded.success is False
    assert unvidded.errors[0].kind is ErrorKind.unsupported and unvidded.errors[0].path == Path("/novid")
    assert no_vid.calls == []
    await fs.close()


# ---------------------------------------------------------------------------
# Directory source, duplicate source, reserved /.agents, and non-DB edge cases
# ---------------------------------------------------------------------------


async def test_directory_source_duplicate_source_and_reserved_agents() -> None:
    src, dst = _SpyStorage(), _SpyStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)
    assert (await fs.mkdir("/src/sub", authority=SYSTEM)).success
    assert (await fs.write(path="/src/f.txt", content="hi", authority=SYSTEM)).success

    # Single and duplicate directory source -> one cross_mount per pair, zero writes.
    dst.log.clear()
    d_res = await fs.copy(copies=[("/src/sub", "/dst/a"), ("/src/sub", "/dst/b")], authority=ALICE)
    assert d_res.success is False
    assert len(d_res.errors) == 2
    assert all(e.kind is ErrorKind.cross_mount and e.path == Path("/src/sub") for e in d_res.errors)
    assert {(e.data or {}).get("vfs.target") for e in d_res.errors} == {"/dst/a", "/dst/b"}
    assert dst.log == []

    # Parent-is-a-file wrong_kind("file") stays wrong_kind, never rewritten to cross_mount.
    pf = await fs.copy("/src/f.txt/child", "/dst/child", authority=ALICE)
    assert pf.success is False and pf.errors[0].kind is ErrorKind.wrong_kind

    # Duplicate source in one group reads once and writes both destinations.
    src.log.clear()
    dst.log.clear()
    dup_src = await fs.copy(copies=[("/src/f.txt", "/dst/c1.txt"), ("/src/f.txt", "/dst/c2.txt")], authority=ALICE)
    assert dup_src.success is True
    assert [r.path for r in dup_src.rows] == [Path("/dst/c1.txt"), Path("/dst/c2.txt")]
    assert len([c for c in src.log if c[0] == "read"]) == 2  # 1 sizing + 1 body read
    assert all(c[1]["paths"] == [Path("/f.txt")] for c in src.log if c[0] == "read")

    # /.agents is an ordinary path: copying onto /dst/.agents succeeds and reads back.
    ag = await fs.copy("/src/f.txt", "/dst/.agents", authority=ALICE)
    assert ag.success is True
    assert (await fs.read("/dst/.agents", authority=ALICE)).one().content == "hi"
    await fs.close()


def test_dest_entry_converts_validation_error_into_invalid_at_global_dest() -> None:
    """Mutant: drop the except arm of _dest_entry, and a raw ValidationError escapes on a bad dest entry."""
    pair = pairs_mod.CrossPair(
        src_full=Path("/src/f.txt"), src_rel=Path("/f.txt"), dest_full=Path("/dst"), dest_rel=Path("/")
    )
    err = pairs_mod._dest_entry(pair, {"content": "hi"}, BodyMetrics(size_bytes=2, lines=1, content_hash="0" * 64))
    assert isinstance(err, ResultError)
    assert (err.kind, err.path) == (ErrorKind.invalid, Path("/dst"))


async def test_gate_cross_copy_refuses_a_destination_its_mount_reserves_in_the_face_words() -> None:
    """Mutant: drop the destination check, and a pair a direct caller built under ``/.vfs`` reaches the write gate.

    It calls the module function directly: a direct caller can reach this guard, while the router's own
    mutation grammar and meta guard refuse such a destination before it.
    """
    fs, _src, _dst = await _two_mounts()
    src_mount = fs._resolve_terminal(Path("/src/f.txt")).mount
    dest_mount = fs._resolve_terminal(Path("/dst/x")).mount
    for dest_rel, words in (
        ("/.vfs/x", "Cannot mutate beneath the reserved tree '/.vfs'"),
        ("/.vfs/trash/x", "Cannot write beneath '/trash': vfs serves what is there"),
    ):
        pair = pairs_mod.CrossPair(Path("/src/f.txt"), Path("/f.txt"), Path(f"/dst{dest_rel}"), Path(dest_rel))
        err = pairs_mod.gate_cross_copy(src_mount, dest_mount, pair, [])
        assert err is not None
        assert (err.kind, err.path) == (ErrorKind.invalid, Path(f"/dst{dest_rel}"))
        assert words in str(err.message)
    await fs.close()


async def test_cross_copy_refusal_answers_invalid_for_a_first_page_destination_no_file_can_take() -> None:
    """Mutant: drop the blank entry's refusal arm, and a destination at a mount's root reaches the write judgement.

    It calls the module function directly with a pair it builds: a direct caller can reach this guard, while
    the router never sends such a pair, refusing a copy onto a mount's root as busy before any proof runs.
    """
    fs, _src, _dst = await _two_mounts()
    assert (await fs.write(path="/src/f.txt", content="hi", authority=SYSTEM)).success
    src_mount = fs._resolve_terminal(Path("/src/f.txt")).mount
    dest_mount = fs._resolve_terminal(Path("/dst/x")).mount
    pair = pairs_mod.CrossPair(Path("/src/f.txt"), Path("/f.txt"), Path("/dst"), Path("/"))
    noted: list[str] = []
    answer = await pairs_mod.cross_copy_refusal(
        pairs_mod.CrossMountGroup(src_mount, dest_mount, [pair]),
        fs._dispatch_entry,
        SYSTEM,
        replace=False,
        src_vids={},
        dest_vids={},
        authority=SYSTEM,
        note_mount=noted.append,
    )
    assert answer is not None and answer.success is False
    assert [(e.kind, e.path) for e in answer.errors] == [(ErrorKind.invalid, Path("/dst"))]
    assert noted == []
    await fs.close()


async def test_non_db_source_edge_cases() -> None:
    async def run_case(handler: Any, pairs: list[tuple[str, str]]) -> Any:
        fs = AsyncVirtualFileSystem()
        src = _CustomSourceStorage(handler)
        dst = InMemoryStorage()
        await fs.add_mount(src, "/src", authority=SYSTEM)
        await fs.add_mount(dst, "/dst", authority=SYSTEM)
        try:
            return await fs.copy(copies=pairs, authority=ALICE), dst
        finally:
            await fs.close()

    # 1. source=None treated as text, sizing warning preserved!
    async def h_source_none(paths: list[Path], columns: frozenset[str] | None) -> Rows[EntryRow]:
        if columns and "kind" in columns:
            warn = classified(ErrorKind.truncated, severity=Severity.warning, detail="soft note")
            return Rows[EntryRow](
                ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source=None, size_bytes=3),), errors=[warn]
            )
        return Rows[EntryRow](ops=("read",), rows=(EntryRow(path=paths[0], kind="file", content="abc", source=None),))

    res1, _ = await run_case(h_source_none, [("/src/x.txt", "/dst/x.txt")])
    assert res1.success is True
    assert any(e.kind is ErrorKind.truncated and e.severity is Severity.warning for e in res1.errors)

    # 2. Directory row in sizing.rows translated to cross_mount.
    async def h_dir_row(paths: list[Path], _cols: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("read",), rows=(EntryRow(path=paths[0], kind="directory"),))

    res2, _ = await run_case(h_dir_row, [("/src/d", "/dst/d")])
    assert res2.success is False and res2.errors[0].kind is ErrorKind.cross_mount

    # 3. Missing sizing row -> not_found.
    async def h_empty(_paths: list[Path], _cols: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("read",), rows=())

    res3, _ = await run_case(h_empty, [("/src/missing.txt", "/dst/missing.txt")])
    assert res3.success is False and res3.errors[0].kind is ErrorKind.not_found

    # 4. Missing body row -> not_found.
    async def h_missing_body(paths: list[Path], columns: frozenset[str] | None) -> Rows[EntryRow]:
        if columns and "kind" in columns:
            return Rows[EntryRow](
                ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", size_bytes=2),)
            )
        return Rows[EntryRow](ops=("read",), rows=())

    res4, _ = await run_case(h_missing_body, [("/src/a.txt", "/dst/a.txt")])
    assert res4.success is False and res4.errors[0].kind is ErrorKind.not_found

    # 5. None body -> unavailable (never written as "").
    async def h_none_body(paths: list[Path], columns: frozenset[str] | None) -> Rows[EntryRow]:
        if columns and "kind" in columns:
            return Rows[EntryRow](
                ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", size_bytes=2),)
            )
        return Rows[EntryRow](ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", content=None),))

    res5, _ = await run_case(h_none_body, [("/src/a.txt", "/dst/a.txt")])
    assert res5.success is False and res5.errors[0].kind is ErrorKind.unavailable

    # 6. version=None drift (source changes text->bytes with version=None) -> retryable conflict, data=None.
    async def h_none_ver_drift(paths: list[Path], columns: frozenset[str] | None) -> Rows[EntryRow]:
        if columns and "kind" in columns:
            return Rows[EntryRow](
                ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", version=None, size_bytes=2),)
            )
        return Rows[EntryRow](
            ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="bytes", version=None, content="ab"),)
        )

    res6, _ = await run_case(h_none_ver_drift, [("/src/a.txt", "/dst/a.txt")])
    assert res6.success is False and res6.errors[0].kind is ErrorKind.conflict
    assert res6.errors[0].retryable is True and res6.errors[0].data is None

    # 7. NUL byte in text content from non-DB source -> invalid (caught ValidationError).
    async def h_nul(paths: list[Path], columns: frozenset[str] | None) -> Rows[EntryRow]:
        if columns and "kind" in columns:
            return Rows[EntryRow](
                ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", size_bytes=3),)
            )
        return Rows[EntryRow](
            ops=("read",), rows=(EntryRow(path=paths[0], kind="file", source="text", content="a\x00b"),)
        )

    res7, _ = await run_case(h_nul, [("/src/nul.txt", "/dst/nul.txt")])
    assert res7.success is False and res7.errors[0].kind is ErrorKind.invalid
    assert res7.errors[0].path == Path("/dst/nul.txt")


# ---------------------------------------------------------------------------
# Paging, drift, integrity, close(), and cancellation
# ---------------------------------------------------------------------------


async def test_paging_preserves_order_and_stops_cleanly_on_failure_or_close(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pairs_mod, "TRANSFER_PAGE_BYTES", 10)
    src, dst = _SpyStorage(), _SpyStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)

    # Interleaved text and bytes across 2 pages: [t1(4), b1(4)] = 8 <= 10, [t2(5), b2(5)] = 10 <= 10.
    assert (await fs.write(path="/src/t1.txt", content="aaaa", authority=SYSTEM)).success
    assert (await fs.write(path="/src/b1.bin", data=b"\x80\x81\x82\x83", authority=SYSTEM)).success
    assert (await fs.write(path="/src/t2.txt", content="bbbbb", authority=SYSTEM)).success
    assert (await fs.write(path="/src/b2.bin", data=b"\x90\x91\x92\x93\x94", authority=SYSTEM)).success

    res = await fs.copy(
        copies=[
            ("/src/t1.txt", "/dst/t1.txt"),
            ("/src/b1.bin", "/dst/b1.bin"),
            ("/src/t2.txt", "/dst/t2.txt"),
            ("/src/b2.bin", "/dst/b2.bin"),
        ],
        authority=ALICE,
    )
    assert res.success is True
    # Exact caller row order preserved despite split text/bytes reads per page!
    assert [r.path for r in res.rows] == [
        Path("/dst/t1.txt"),
        Path("/dst/b1.bin"),
        Path("/dst/t2.txt"),
        Path("/dst/b2.bin"),
    ]
    assert len([c for c in dst.log if c[0] == "write"]) == 2
    info = [e for e in res.errors if e.kind is ErrorKind.cross_mount]
    assert len(info) == 1 and info[0].data == {"copied": 4, "pairs": 4, "vfs.target": "/src"}

    # Failed page 2 keeps page 1 rows and emits INFO with exact copied/pairs.
    assert (await fs.write(path="/dst/p2_conflict.txt", content="already", authority=SYSTEM)).success
    partial = await fs.copy(
        copies=[
            ("/src/t1.txt", "/dst/p1_ok.txt"),
            ("/src/t2.txt", "/dst/p1_ok2.txt"),
            ("/src/b2.bin", "/dst/p2_conflict.txt"),
        ],
        authority=ALICE,
    )
    assert partial.success is False
    assert [r.path for r in partial.rows] == [Path("/dst/p1_ok.txt"), Path("/dst/p1_ok2.txt")]
    assert any(e.kind is ErrorKind.exists and e.path == Path("/dst/p2_conflict.txt") for e in partial.errors)
    p_info = [e for e in partial.errors if e.kind is ErrorKind.cross_mount]
    assert len(p_info) == 1 and p_info[0].data == {"copied": 2, "pairs": 3, "vfs.target": "/src"}

    # Mid-copy fs.close() stops group after page 1, keeping page 1 and emitting INFO.
    orig_write = dst.write
    writes_seen = 0

    async def closing_write(entries: list[Entry], **kwargs: Any) -> Rows[Change]:
        nonlocal writes_seen
        writes_seen += 1
        out = await orig_write(entries, **kwargs)
        if writes_seen == 1:
            await fs.close()
        return out

    monkeypatch.setattr(dst, "write", closing_write)
    closed_res = await fs.copy(
        copies=[("/src/t1.txt", "/dst/c1.txt"), ("/src/t2.txt", "/dst/c2.txt"), ("/src/b2.bin", "/dst/c3.txt")],
        authority=ALICE,
    )
    assert closed_res.success is False
    assert [r.path for r in closed_res.rows] == [Path("/dst/c1.txt"), Path("/dst/c2.txt")]
    assert any(e.kind is ErrorKind.backend_unavailable for e in closed_res.errors)
    c_info = [e for e in closed_res.errors if e.kind is ErrorKind.cross_mount]
    assert len(c_info) == 1 and c_info[0].data == {"copied": 2, "pairs": 3, "vfs.target": "/src"}


async def test_drift_between_sizing_and_body_read_returns_retryable_conflict(monkeypatch: pytest.MonkeyPatch) -> None:
    fs, src, dst = await _two_mounts(src_storage=_SpyStorage(), dst_storage=_SpyStorage())
    assert (await fs.write(path="/src/v.txt", content="v1", authority=SYSTEM)).success
    assert (await fs.write(path="/src/dirswap.txt", content="file", authority=SYSTEM)).success

    # 1. Version drift between sizing and body read.
    orig_read = src.read
    read_count = 0

    async def bumping_read(
        path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        nonlocal read_count
        read_count += 1
        out = await orig_read(path=path, paths=paths, **kwargs)
        if read_count == 1:
            assert (await fs.write(path="/src/v.txt", content="v2", authority=SYSTEM)).success
        return out

    monkeypatch.setattr(src, "read", bumping_read)
    drift = await fs.copy("/src/v.txt", "/dst/v.txt", authority=ALICE)
    assert drift.success is False
    assert drift.errors[0].kind is ErrorKind.conflict
    assert drift.errors[0].retryable is True
    assert drift.errors[0].path == Path("/src/v.txt")
    assert drift.errors[0].data is not None
    assert drift.errors[0].data["version"] == 2 and "vid" in drift.errors[0].data
    assert [c for c in dst.log if c[0] == "write"] == []

    # 2. File replaced by directory between sizing and body read -> retryable conflict.
    read_count = 0

    async def dirswap_read(
        path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        nonlocal read_count
        read_count += 1
        out = await orig_read(path=path, paths=paths, **kwargs)
        if read_count == 1:
            assert (await fs.delete("/src/dirswap.txt", authority=SYSTEM)).success
            assert (await fs.mkdir("/src/dirswap.txt", authority=SYSTEM)).success
        return out

    monkeypatch.setattr(src, "read", dirswap_read)
    dir_drift = await fs.copy("/src/dirswap.txt", "/dst/dirswap.txt", authority=ALICE)
    assert dir_drift.success is False
    assert dir_drift.errors[0].kind is ErrorKind.conflict
    assert dir_drift.errors[0].retryable is True
    assert dir_drift.errors[0].path == Path("/src/dirswap.txt")
    assert [c for c in dst.log if c[0] == "write"] == []
    await fs.close()


async def test_damaged_source_fails_integrity_and_writes_nothing() -> None:
    fs, src, dst = await _two_mounts(src_storage=_SpyStorage(), dst_storage=_SpyStorage())
    assert (await fs.write(path="/src/bad.txt", content="corrupt-me", authority=SYSTEM)).success
    await plant_hash(src, "/bad.txt", "f" * 64)
    res = await fs.copy("/src/bad.txt", "/dst/bad.txt", authority=ALICE)
    assert res.success is False
    assert res.errors[0].kind is ErrorKind.integrity
    assert [c for c in dst.log if c[0] == "write"] == []
    await fs.close()


async def test_cancellation_keeps_committed_pages_and_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pairs_mod, "TRANSFER_PAGE_BYTES", 5)
    fs, _src, dst = await _two_mounts(dst_storage=_SpyStorage())
    assert (await fs.write(path="/src/p1.txt", content="12345", authority=SYSTEM)).success
    assert (await fs.write(path="/src/p2.txt", content="67890", authority=SYSTEM)).success

    page1_done = asyncio.Event()
    gate = asyncio.Event()
    orig_write = dst.write
    calls = 0

    async def gated_write(entries: list[Entry], **kwargs: Any) -> Rows[Change]:
        nonlocal calls
        calls += 1
        out = await orig_write(entries, **kwargs)
        if calls == 1:
            page1_done.set()
            await gate.wait()
        return out

    monkeypatch.setattr(dst, "write", gated_write)
    task = asyncio.create_task(
        fs.copy(copies=[("/src/p1.txt", "/dst/p1.txt"), ("/src/p2.txt", "/dst/p2.txt")], authority=ALICE)
    )
    await page1_done.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # Page 1 committed; page 2 never ran.
    assert calls == 1
    assert (await fs.read("/dst/p1.txt", authority=SYSTEM)).rows[0].content == "12345"
    assert (await fs.stat("/dst/p2.txt", authority=SYSTEM)).success is False
    await fs.close()


# ---------------------------------------------------------------------------
# 36-level rights-parity matrix (named and anonymous callers)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("caller", [ALICE, None], ids=["named", "anonymous"])
async def test_cross_mount_copy_rights_parity_36_matrix(caller: Authority | None) -> None:
    fs, _src, _dst = await _two_mounts()
    assert (await fs.write(path="/src/f.txt", content="secret", authority=SYSTEM)).success
    for src_level in LEVELS:
        if caller is None:
            assert (await fs.set_posture("/src", src_level, authority=SYSTEM)).success
        else:
            assert (await fs.set_posture("/src", "none", authority=SYSTEM)).success
            if src_level != "none":
                assert (await fs.grant("/src", "alice", src_level, authority=SYSTEM)).success
            else:
                await fs.revoke("/src", "alice", authority=SYSTEM)
        for dst_level in LEVELS:
            dest_path = f"/dst/out_{src_level}_{dst_level}.txt"
            ref_path = f"/dst/ref_{src_level}_{dst_level}.txt"
            if caller is None:
                assert (await fs.set_posture("/dst", dst_level, authority=SYSTEM)).success
            else:
                assert (await fs.set_posture("/dst", "none", authority=SYSTEM)).success
                if dst_level != "none":
                    assert (await fs.grant("/dst", "alice", dst_level, authority=SYSTEM)).success
                else:
                    await fs.revoke("/dst", "alice", authority=SYSTEM)

            # Manual read + write oracle.
            r_read = await fs.read("/src/f.txt", authority=caller)
            if not r_read.success:
                expected_ok = False
                expected_kind = r_read.errors[0].kind
            else:
                r_write = await fs.write(
                    path=ref_path, content=r_read.rows[0].content or "", if_absent=True, authority=caller
                )
                expected_ok = r_write.success
                expected_kind = None if r_write.success else r_write.errors[0].kind

            res = await fs.copy("/src/f.txt", dest_path, authority=caller)
            assert res.success is expected_ok, f"src={src_level}, dst={dst_level}, caller={caller}: {res.errors}"
            if not expected_ok:
                assert res.failures[0].kind is expected_kind, f"src={src_level}, dst={dst_level}"
    await fs.close()


async def test_delete_and_recreate_at_v1_between_sizing_and_body_read_is_conflict() -> None:
    """Deleting and recreating a v1 file between sizing and body read fails conflict via vid drift."""
    fs = AsyncVirtualFileSystem()
    dst = InMemoryStorage()
    swapped = False

    class SwapOnBodyRead(_SpyStorage):
        async def read(
            self, path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
        ) -> Rows[EntryRow]:
            nonlocal swapped
            cols = kwargs.get("columns")
            if cols and "content" in cols and not swapped:
                swapped = True
                assert (await self.delete(path=Path("/swap.sh"), authority=SYSTEM)).success
                assert (
                    await self.write(
                        entries=[Entry(path=Path("/swap.sh"), content="NOT A SCRIPT", executable=False)],
                        authority=SYSTEM,
                    )
                ).success
            return await super().read(path=path, paths=paths, **kwargs)

    src = SwapOnBodyRead()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)
    assert (
        await fs.write(path="/src/swap.sh", content="#!/bin/sh\necho ok\n", executable=True, authority=SYSTEM)
    ).success

    res = await fs.copy("/src/swap.sh", "/dst/swap.sh", authority=ALICE)
    assert res.success is False
    assert res.errors[0].kind is ErrorKind.conflict
    assert res.errors[0].retryable is True
    assert res.errors[0].data is not None and "vid" in res.errors[0].data
    assert (await fs.stat("/dst/swap.sh", authority=SYSTEM)).success is False
    await fs.close()


async def test_probe_absent_fatal_stat_error_aborts_before_hashing_and_writing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-not_found fatal error from _probe_absent stops the page before hashing or writing."""
    fs = AsyncVirtualFileSystem()
    src = InMemoryStorage()

    class FailingStatDest(_SpyStorage):
        async def stat(
            self, path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
        ) -> Rows[EntryRow]:
            self.log.append(("stat", {"path": path, "paths": paths, **kwargs}))
            return Rows[EntryRow](
                ops=("stat",),
                errors=[classified(ErrorKind.unavailable, detail="transient stat failure")],
            )

    dst = FailingStatDest()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)
    assert (await fs.write(path="/src/run.sh", content="#!/bin/sh\n", executable=True, authority=SYSTEM)).success

    hashed = 0
    real_measure = pairs_mod.measure_body

    def count_measure(body: str | bytes) -> Any:
        nonlocal hashed
        hashed += 1
        return real_measure(body)

    monkeypatch.setattr(pairs_mod, "measure_body", count_measure)
    res = await fs.copy("/src/run.sh", "/dst/run.sh", replace=True, authority=ALICE)
    assert res.success is False
    assert res.errors[0].kind is ErrorKind.unavailable
    assert hashed == 0
    assert not any(op == "write" for op, _ in dst.log)
    assert (await fs.stat("/dst/run.sh", authority=SYSTEM)).success is False
    await fs.close()


async def test_duplicate_sources_in_one_page_are_hashed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Copying one source to k destinations in one page measures/hashes that body once."""
    fs, _src, _dst = await _two_mounts()
    assert (await fs.write(path="/src/a.txt", content="shared body", authority=SYSTEM)).success
    hashed = 0
    real_measure = pairs_mod.measure_body

    def count_measure(body: str | bytes) -> Any:
        nonlocal hashed
        hashed += 1
        return real_measure(body)

    monkeypatch.setattr(pairs_mod, "measure_body", count_measure)
    res = await fs.copy(
        copies=[("/src/a.txt", "/dst/d1.txt"), ("/src/a.txt", "/dst/d2.txt"), ("/src/a.txt", "/dst/d3.txt")],
        authority=ALICE,
    )
    assert res.success is True and len(res.rows) == 3
    assert hashed == 1
    await fs.close()


async def test_cross_mount_copy_keyless_replay() -> None:
    """Cross-mount copy replayed without a key returns occupant exists (plain) or unchanged (replace=True)."""
    fs, _src, _dst = await _two_mounts()
    assert (await fs.write(path="/src/a.txt", content="hello\n", authority=ALICE)).success

    first = await fs.copy("/src/a.txt", "/dst/a.txt", authority=ALICE)
    assert first.success is True and first.rows[0].status == "created"
    dst_stat = (await fs.stat("/dst/a.txt", authority=ALICE)).one()

    plain_replay = await fs.copy("/src/a.txt", "/dst/a.txt", authority=ALICE)
    assert plain_replay.success is False
    assert [(e.kind, e.path, e.data) for e in plain_replay.errors] == [
        (
            ErrorKind.exists,
            "/dst/a.txt",
            {
                "kind": "file",
                "version": dst_stat.version,
                "vid": dst_stat.vid,
                "content_hash": dst_stat.content_hash,
            },
        )
    ]

    replace_replay = await fs.copy("/src/a.txt", "/dst/a.txt", replace=True, authority=ALICE)
    assert replace_replay.success is True and replace_replay.rows[0].status == "unchanged"
    await fs.close()


async def test_cross_mount_copy_named_source_and_dest_preconditions() -> None:
    """Single and batch cross-mount copy enforce if_vid/if_vids on source and if_dest_vid/if_dest_vids on dest."""
    fs, src_storage, _dst_storage = await _two_mounts()
    assert (await fs.write(path="/src/a.txt", content="alpha", authority=ALICE)).success
    assert (await fs.write(path="/dst/b.txt", content="beta", authority=ALICE)).success
    src_vid = (await fs.stat("/src/a.txt", authority=SYSTEM)).one().vid
    dst_vid = (await fs.stat("/dst/b.txt", authority=SYSTEM)).one().vid
    assert src_vid is not None and dst_vid is not None
    wrong = cast("Vid", "a" * 20)

    # 1. Single-form copy with stale if_vid refuses conflict and never touches destination.
    stale_src = await fs.copy("/src/a.txt", "/dst/new.txt", if_vid=wrong, authority=ALICE)
    assert stale_src.success is False
    assert [(e.kind, e.path, e.retryable) for e in stale_src.errors] == [(ErrorKind.conflict, "/src/a.txt", False)]
    assert stale_src.errors[0].data == {"version": 1, "vid": src_vid}
    assert (await fs.stat("/dst/new.txt", authority=SYSTEM)).success is False

    # 2. Single-form copy with if_dest_vid without replace=True refuses invalid.
    no_replace = await fs.copy("/src/a.txt", "/dst/b.txt", if_dest_vid=dst_vid, authority=ALICE)
    assert no_replace.success is False and no_replace.errors[0].kind is ErrorKind.invalid

    # 3. Single-form copy with matching if_vid and if_dest_vid succeeds under replace=True.
    ok_single = await fs.copy(
        "/src/a.txt", "/dst/b.txt", replace=True, if_vid=src_vid, if_dest_vid=dst_vid, authority=ALICE
    )
    assert ok_single.success is True and ok_single.one().status == "updated"

    # 4. Source mount lacking vid trait refuses unsupported up front; invalid dest key outranks unsupported.
    no_vid = RecorderStorage(vid=False)
    await fs.add_mount(no_vid, "/novid", authority=SYSTEM)
    unvidded_src = await fs.copy("/novid/a.txt", "/dst/out.txt", if_vid=wrong, authority=ALICE)
    assert unvidded_src.success is False and unvidded_src.errors[0].kind is ErrorKind.unsupported
    invalid_first = await fs.copy(
        copies=[("/novid/a.txt", "/dst/out.txt")],
        replace=True,
        if_vids={"/novid/a.txt": wrong},
        if_dest_vids={"/dst/bogus.txt": dst_vid},
        authority=ALICE,
    )
    assert invalid_first.success is False and invalid_first.errors[0].kind is ErrorKind.invalid

    # 5. Mid-copy drift on a guarded source returns non-retryable stale_vid conflict.
    real_read = src_storage.read
    reads = 0

    async def mutating_read(*args: Any, **kwargs: Any) -> Any:
        nonlocal reads
        reads += 1
        if reads == 2:
            assert (await src_storage.write(entries=[Entry(path=Path("/a.txt"), content="drifted")])).success
        return await real_read(*args, **kwargs)

    src_storage.read = mutating_read  # type: ignore[method-assign]
    drifted = await fs.copy("/src/a.txt", "/dst/drift.txt", if_vid=src_vid, authority=ALICE)
    assert drifted.success is False
    assert [(e.kind, e.path, e.retryable) for e in drifted.errors] == [(ErrorKind.conflict, "/src/a.txt", False)]
    assert (await fs.stat("/dst/drift.txt", authority=SYSTEM)).success is False

    # 6. Batch cross-mount copy with partial + duplicate source keys deduplicates stale errors and skips unguarded srcs.
    assert (await fs.write(path="/src/u.txt", content="unguarded", authority=ALICE)).success
    dedup = await fs.copy(
        copies=[("/src/a.txt", "/dst/d1.txt"), ("/src/a.txt", "/dst/d2.txt"), ("/src/u.txt", "/dst/d3.txt")],
        if_vids={"/src/a.txt": wrong},
        authority=ALICE,
    )
    assert dedup.success is False
    assert [(e.kind, e.path) for e in dedup.errors] == [(ErrorKind.conflict, "/src/a.txt")]

    # 7. Mid-copy replacement of a guarded source by a directory returns non-retryable conflict.
    assert (await fs.write(path="/src/swap.txt", content="orig", authority=ALICE)).success
    swap_vid = (await fs.stat("/src/swap.txt", authority=SYSTEM)).one().vid
    assert swap_vid is not None
    swap_reads = 0

    async def swap_to_dir_read(*args: Any, **kwargs: Any) -> Any:
        nonlocal swap_reads
        swap_reads += 1
        if swap_reads == 2:
            assert (await src_storage.delete(paths=[Path("/swap.txt")], authority=SYSTEM)).success
            assert (await src_storage.mkdir(path=Path("/swap.txt"), authority=SYSTEM)).success
        return await real_read(*args, **kwargs)

    src_storage.read = swap_to_dir_read  # type: ignore[method-assign]
    swapped = await fs.copy("/src/swap.txt", "/dst/swapped.txt", if_vid=swap_vid, authority=ALICE)
    assert swapped.success is False
    assert [(e.kind, e.path, e.retryable) for e in swapped.errors] == [(ErrorKind.conflict, "/src/swap.txt", False)]
    src_storage.read = real_read  # type: ignore[method-assign]

    # 8. Single-form copy("/", "/backup", if_vid=...) reaches root-directory refusal, not key-membership error.
    root_fs = AsyncVirtualFileSystem()
    root_err = await root_fs.copy("/", "/backup", if_vid=wrong, authority=SYSTEM)
    assert root_err.success is False and root_err.errors[0].kind is ErrorKind.invalid
    assert "root directory" in root_err.errors[0].message
    await root_fs.close()
    await fs.close()
