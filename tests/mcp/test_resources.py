"""Tests for ``vfs.mcp.resources``: discovery, leak-free errors, and bounded reads."""

from __future__ import annotations

import base64
import importlib
import sys
from datetime import UTC, datetime
from typing import Any

import mcp_types
import mcp_types.methods
import pytest
from mcp.shared.exceptions import MCPError
from sqlalchemy import insert, select

from tests.support.database_helpers import begin_as_writer
from vfs import AsyncVirtualFileSystem, DatabaseStorage
from vfs.authority import Authority, Principal
from vfs.mcp.adapter import STRUCTURED_REVISIONS, TEXT_ONLY_REVISIONS
from vfs.mcp.resources import (
    RESOURCE_READ_BYTE_BUDGET,
    VFS_RESOURCE_TEMPLATE,
    list_resource_templates,
    list_resources,
    read_resource,
)
from vfs.mcp.uri import vfs_uri
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, classified, refused
from vfs.storage.protocol import TransportError

SYSTEM = Authority.system()
ALICE = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))
LISTER = Authority.on_behalf_of({Principal("lister")}, actor=Principal("service:mcp", kind="service"))
BOB = Authority.on_behalf_of({Principal("bob")}, actor=Principal("service:mcp", kind="service"))


class _ReadlessStorage:
    name = "readless"
    description = "Storage omitting read capability"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("read", classified(ErrorKind.unsupported))

    async def stat(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("stat", classified(ErrorKind.not_found))

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=[])


class _UnboundedStorage:
    name = "unbounded"
    description = "Custom storage without SupportsReadBounded"

    def capabilities(self) -> frozenset[Any]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(self, **_kwargs: Any) -> Rows[EntryRow]:
        return refused("read", classified(ErrorKind.not_found))

    async def stat(self, *, path: Path | None = None, **_kwargs: Any) -> Rows[EntryRow]:
        target = path or Path("/a.txt")
        row = EntryRow.model_validate(
            {
                "path": target,
                "kind": "file",
                "version": 1,
                "source": "text",
                "mime_type": "text/plain",
                "size_bytes": 2,
                "populated": frozenset({"path", "kind", "version", "source", "mime_type", "size_bytes"}),
            }
        )
        return Rows[EntryRow](ops=("stat",), rows=[row])

    async def ls(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",), rows=[])

    async def tree(self, **_kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",), rows=[])


class _FailingTransportStorage(_UnboundedStorage):
    name = "broken"

    async def read_bounded(self, **_kwargs: Any) -> Rows[EntryRow]:
        raise TransportError("peer disconnected")


async def test_resources_discovery_errors_and_byte_budget(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    assert RESOURCE_READ_BYTE_BUDGET == 12 * 1024 * 1024
    assert VFS_RESOURCE_TEMPLATE.uri_template == "vfs:///{+path}"

    # Discovery replies carry private zero-TTL hints on 2026-07-28 and strip them on pre-2026.
    listed = list_resources()
    templates = list_resource_templates()
    assert listed.resources == []
    assert templates.resource_templates == [VFS_RESOURCE_TEMPLATE]
    for rev in sorted(STRUCTURED_REVISIONS | TEXT_ONLY_REVISIONS):
        wire_list = mcp_types.methods.serialize_server_result(
            "resources/list", rev, listed.model_dump(by_alias=True, exclude_none=True)
        )
        wire_tpl = mcp_types.methods.serialize_server_result(
            "resources/templates/list", rev, templates.model_dump(by_alias=True, exclude_none=True)
        )
        if rev == "2026-07-28":
            assert wire_list["ttlMs"] == 0 and wire_list["cacheScope"] == "private"
            assert wire_tpl["ttlMs"] == 0 and wire_tpl["cacheScope"] == "private"
        else:
            assert "ttlMs" not in wire_list and "cacheScope" not in wire_list
            assert "ttlMs" not in wire_tpl and "cacheScope" not in wire_tpl

    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path / 'res.db'}", posture="none")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        assert (await fs.write(path="/notes/utf8.txt", content="éé", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/notes/bin.dat", data=b"\xfb\xff!.", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/notes/empty.txt", content="", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/notes/empty.bin", data=b"", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/notes/rendered.bin", data=b"\x89PNG", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/secret/hidden.txt", content="top secret", parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/notes", "alice", "read", authority=SYSTEM)).success
        assert (await fs.grant("/notes", "lister", "list", authority=SYSTEM)).success

        # Add a rendering row for /notes/rendered.bin and verify bytes source takes precedence.
        tables = storage._host.tables
        async with storage._host.session_factory() as session:
            conn = await begin_as_writer(session)
            rid = (
                await conn.execute(select(tables.entry.c.entry_id).where(tables.entry.c.path == "/notes/rendered.bin"))
            ).scalar_one()
            await conn.execute(
                insert(tables.content).values(entry_id=rid, content="SHOULD NOT APPEAR", created_at=datetime.now(UTC))
            )
            await session.commit()

        await fs.add_mount(_ReadlessStorage(), "/noread", authority=SYSTEM)
        await fs.add_mount(_UnboundedStorage(), "/unbounded", authority=SYSTEM)
        await fs.add_mount(_FailingTransportStorage(), "/broken", authority=SYSTEM)

        # Malformed URIs fail with -32602 "invalid resource URI".
        for bad_uri in ("http://example.com/a", "vfs://host/a", "vfs:///a?x=1", "vfs:///a#frag", "vfs:///../x"):
            with pytest.raises(MCPError) as exc_info:
                await read_resource(fs, bad_uri, authority=ALICE)
            assert (exc_info.value.code, exc_info.value.message, exc_info.value.data) == (
                -32602,
                "invalid resource URI",
                {"uri": bad_uri},
            )

        # Missing, hidden, denied, bare-listed, and read-less mount all return the EXACT same -32602 error.
        leak_cases = [
            (vfs_uri("/notes/missing.txt"), ALICE),
            (vfs_uri("/secret/hidden.txt"), ALICE),
            (vfs_uri("/notes/utf8.txt"), BOB),
            (vfs_uri("/notes/utf8.txt"), LISTER),
            (vfs_uri("/noread/anything.txt"), ALICE),
        ]
        for uri, who in leak_cases:
            with pytest.raises(MCPError) as exc_info:
                await read_resource(fs, uri, authority=who)
            assert (exc_info.value.code, exc_info.value.message, exc_info.value.data) == (
                -32602,
                "resource not found",
                {"uri": uri},
            )

        # Readable directory returns -32602 with reason="directory".
        dir_uri = vfs_uri("/notes")
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, dir_uri, authority=ALICE)
        assert (exc_info.value.code, exc_info.value.message, exc_info.value.data) == (
            -32602,
            "resource is a directory",
            {"uri": dir_uri, "reason": "directory"},
        )

        # UTF-8 text and binary B-1 / B / B+1 checks, plus single-stat zero-body-fetch on initial oversize.
        bounded_calls: list[Path] = []
        orig_bounded = fs._read_bounded

        async def spy_bounded(path: Path, *, byte_budget: int, authority: Authority) -> Rows[EntryRow]:
            bounded_calls.append(path)
            return await orig_bounded(path, byte_budget=byte_budget, authority=authority)

        monkeypatch.setattr(fs, "_read_bounded", spy_bounded)

        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE, byte_budget=3)
        assert (exc_info.value.code, exc_info.value.message, exc_info.value.data) == (
            -32603,
            "resource exceeds byte budget",
            {"size_bytes": 4, "budget": 3},
        )
        assert bounded_calls == [], "initial oversize must stop after stat with zero body fetch"

        res_text = await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE, byte_budget=4)
        assert len(res_text.contents) == 1
        item_t = res_text.contents[0]
        assert isinstance(item_t, mcp_types.TextResourceContents)
        assert item_t.uri == "vfs:///notes/utf8.txt" and item_t.text == "éé"

        res_bin = await read_resource(fs, vfs_uri("/notes/bin.dat"), authority=ALICE, byte_budget=4)
        item_b = res_bin.contents[0]
        assert isinstance(item_b, mcp_types.BlobResourceContents)
        assert item_b.uri == "vfs:///notes/bin.dat"
        assert item_b.blob == base64.b64encode(b"\xfb\xff!.").decode("ascii")
        assert item_b.mime_type == "application/octet-stream"

        # Empty text and empty binary succeed at budget 0.
        empty_t = await read_resource(fs, vfs_uri("/notes/empty.txt"), authority=ALICE, byte_budget=0)
        assert isinstance(empty_t.contents[0], mcp_types.TextResourceContents) and empty_t.contents[0].text == ""
        empty_b = await read_resource(fs, vfs_uri("/notes/empty.bin"), authority=ALICE, byte_budget=0)
        assert isinstance(empty_b.contents[0], mcp_types.BlobResourceContents) and empty_b.contents[0].blob == ""

        # Bytes-sourced file with a rendering row serves only its raw bytes.
        res_render = await read_resource(fs, vfs_uri("/notes/rendered.bin"), authority=ALICE)
        assert isinstance(res_render.contents[0], mcp_types.BlobResourceContents)
        assert base64.b64decode(res_render.contents[0].blob) == b"\x89PNG"

        # Custom storage without SupportsReadBounded and broken transport return generic -32603.
        for bad_mount_uri in (vfs_uri("/unbounded/a.txt"), vfs_uri("/broken/a.txt")):
            with pytest.raises(MCPError) as exc_info:
                await read_resource(fs, bad_mount_uri, authority=ALICE)
            assert (exc_info.value.code, exc_info.value.message, exc_info.value.data) == (
                -32603,
                "resource unavailable",
                None,
            )

        # TOCTOU races between stat and _read_bounded map cleanly to budget_exhausted / not_found / wrong_kind.
        monkeypatch.setattr(fs, "_read_bounded", orig_bounded)

        async def fake_oversize(*_a: Any, **_kw: Any) -> Rows[EntryRow]:
            return refused(
                "read",
                classified(ErrorKind.budget_exhausted, Path("/notes/utf8.txt"), data={"size_bytes": 99, "budget": 4}),
            )

        monkeypatch.setattr(fs, "_read_bounded", fake_oversize)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE, byte_budget=4)
        assert (exc_info.value.code, exc_info.value.data) == (-32603, {"size_bytes": 99, "budget": 4})

        async def fake_dir(*_a: Any, **_kw: Any) -> Rows[EntryRow]:
            return refused("read", classified(ErrorKind.wrong_kind, Path("/notes/utf8.txt")))

        monkeypatch.setattr(fs, "_read_bounded", fake_dir)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE, byte_budget=4)
        assert (exc_info.value.code, exc_info.value.data) == (
            -32602,
            {"uri": "vfs:///notes/utf8.txt", "reason": "directory"},
        )

        async def fake_revoked(*_a: Any, **_kw: Any) -> Rows[EntryRow]:
            return refused("read", classified(ErrorKind.not_found, Path("/notes/utf8.txt")))

        monkeypatch.setattr(fs, "_read_bounded", fake_revoked)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE, byte_budget=4)
        assert (exc_info.value.code, exc_info.value.message) == (-32602, "resource not found")
    finally:
        await fs.close()

    # Closed router returns -32603 "resource unavailable".
    with pytest.raises(MCPError) as exc_info:
        await read_resource(fs, vfs_uri("/notes/utf8.txt"), authority=ALICE)
    assert (exc_info.value.code, exc_info.value.message) == (-32603, "resource unavailable")


async def test_resources_defensive_branches_and_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/x.txt", content="ok", authority=SYSTEM)).success

        # Locate returning a mount missing from the initial snapshot -> -32603.
        orig_mounts = fs.mounts
        calls = 0

        def flaky_mounts() -> Any:
            nonlocal calls
            calls += 1
            return orig_mounts()

        monkeypatch.setattr(fs, "mounts", flaky_mounts)
        orig_locate = fs.locate

        async def mismatched_locate(p: str) -> Any:
            loc = await orig_locate(p)
            return loc.__class__(
                path=loc.path,
                mount="/vanished",
                storage_name=loc.storage_name,
                storage_type=loc.storage_type,
                storage_path=loc.storage_path,
            )

        monkeypatch.setattr(fs, "locate", mismatched_locate)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, "vfs:///x.txt", authority=ALICE)
        assert exc_info.value.code == -32603
        monkeypatch.setattr(fs, "locate", orig_locate)

        # stat returning non-not_found error -> -32603.
        async def fail_stat(*_a: Any, **_kw: Any) -> Rows[EntryRow]:
            return refused("stat", classified(ErrorKind.backend_unavailable))

        monkeypatch.setattr(fs, "stat", fail_stat)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, "vfs:///x.txt", authority=ALICE)
        assert exc_info.value.code == -32603

        # stat returning corrupted metadata (size_bytes=None) -> -32603.
        async def bad_meta_stat(*_a: Any, **_kw: Any) -> Rows[EntryRow]:
            row = EntryRow.model_validate(
                {
                    "path": Path("/x.txt"),
                    "kind": "file",
                    "version": 1,
                    "source": "text",
                    "size_bytes": None,
                    "populated": frozenset({"path", "kind", "version", "source", "size_bytes"}),
                }
            )
            return Rows[EntryRow](ops=("stat",), rows=[row])

        monkeypatch.setattr(fs, "stat", bad_meta_stat)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, "vfs:///x.txt", authority=ALICE)
        assert exc_info.value.code == -32603

        # Restore real stat and exercise malformed _read_bounded responses.
        monkeypatch.undo()
        for fake_result in (
            Rows[EntryRow](ops=("read",), rows=[], errors=[]),
            refused("read", classified(ErrorKind.budget_exhausted, Path("/x.txt"), data={})),
            Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow.model_validate(
                        {
                            "path": Path("/x.txt"),
                            "kind": "file",
                            "version": 1,
                            "source": "bytes",
                            "data": None,
                            "populated": frozenset({"path", "kind", "version", "source", "data"}),
                        }
                    )
                ],
            ),
            Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow.model_validate(
                        {
                            "path": Path("/x.txt"),
                            "kind": "file",
                            "version": 1,
                            "source": "text",
                            "content": None,
                            "populated": frozenset({"path", "kind", "version", "source", "content"}),
                        }
                    )
                ],
            ),
            Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow.model_validate(
                        {
                            "path": Path("/x.txt"),
                            "kind": "file",
                            "version": 1,
                            "source": None,
                            "populated": frozenset({"path", "kind", "version", "source"}),
                        }
                    )
                ],
            ),
        ):

            async def fake_bounded(*_a: Any, _res: Rows[EntryRow] = fake_result, **_kw: Any) -> Rows[EntryRow]:
                return _res

            monkeypatch.setattr(fs, "_read_bounded", fake_bounded)
            with pytest.raises(MCPError) as exc_info:
                await read_resource(fs, "vfs:///x.txt", authority=ALICE)
            assert exc_info.value.code == -32603
        # Invalid byte_budget raises ValueError up front.
        for bad_budget in (-1, True):
            with pytest.raises(ValueError, match="byte_budget"):
                await read_resource(fs, "vfs:///x.txt", authority=ALICE, byte_budget=bad_budget)

        # Narrow close race where fs.locate raises ValueError after fs.mounts() -> -32603.
        async def closed_locate(_p: str) -> Any:
            raise ValueError("closed")

        monkeypatch.setattr(fs, "locate", closed_locate)
        with pytest.raises(MCPError) as exc_info:
            await read_resource(fs, "vfs:///x.txt", authority=ALICE)
        assert (exc_info.value.code, exc_info.value.message) == (-32603, "resource unavailable")
        monkeypatch.undo()

        # Direct _read_bounded on a read-less mount -> unsupported.
        await fs.add_mount(_ReadlessStorage(), "/noread", authority=SYSTEM)
        readless_res = await fs._read_bounded(Path("/noread/a.txt"), byte_budget=10, authority=ALICE)
        assert not readless_res.success and readless_res.errors[0].kind == ErrorKind.unsupported

        # Direct _read_bounded where storage closes router and returns failure -> backend_unavailable refusal.
        root_storage = fs._mounts[Path("/")].storage

        async def close_and_fail(**_kw: Any) -> Rows[EntryRow]:
            await fs.close()
            return refused("read", classified(ErrorKind.not_found, Path("/x.txt")))

        monkeypatch.setattr(root_storage, "read_bounded", close_and_fail)
        closed_mid = await fs._read_bounded(Path("/x.txt"), byte_budget=10, authority=ALICE)
        assert not closed_mid.success and closed_mid.errors[0].kind == ErrorKind.backend_unavailable
    finally:
        await fs.close()

    # Direct _read_bounded on an already-closed router -> backend_unavailable refusal.
    closed_before = await fs._read_bounded(Path("/x.txt"), byte_budget=10, authority=ALICE)
    assert not closed_before.success and closed_before.errors[0].kind == ErrorKind.backend_unavailable

    monkeypatch.setitem(sys.modules, "mcp_types", None)
    monkeypatch.delitem(sys.modules, "vfs.mcp.resources", raising=False)
    with pytest.raises(ImportError, match=r"vfs-py\[mcp\]"):
        importlib.import_module("vfs.mcp.resources")
