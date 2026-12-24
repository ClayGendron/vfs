"""Router, multi-face, chained-grep, and shell EIO tests for salvage reads (``read(..., verify=False)``)."""

from __future__ import annotations

import functools
from typing import TYPE_CHECKING, Any, cast

from tests.support.base_doubles import NO_TOOLS
from tests.support.database_helpers import _url
from tests.support.integrity_contract import plant_rewrite
from vfs import AsyncVirtualFileSystem, Entry, VirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import EntryRow
from vfs.ops import Op
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Severity
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.slicing import read_through

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path as FsPath

ALICE = Authority.of(Principal("alice"))


class _LegacyReadStorage:
    """Minimal third-party read storage declaring no ``read_check`` trait and accepting no ``verify`` keyword."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    name = "legacy"
    description = "legacy read storage"

    def capabilities(self) -> frozenset[Op]:
        return frozenset({"read", "stat", "ls", "tree"})

    async def read(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]:
        self.calls.append({"path": path, "paths": paths, "columns": columns, "authority": authority})
        target = path or (paths[0] if paths else Path("/"))
        row = EntryRow(
            path=target,
            kind="file",
            version=1,
            content="legacy body",
            source="text",
            populated=frozenset({"path", "kind", "version", "content", "source"}),
        )
        return Rows[EntryRow](ops=("read",), rows=(row,))

    async def stat(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("stat",))

    async def ls(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("ls",))

    async def tree(self, **kwargs: Any) -> Rows[EntryRow]:
        return Rows[EntryRow](ops=("tree",))

    async def close(self) -> None:
        pass


async def test_router_sends_verify_only_to_read_check_mounts_and_validates_bool(tmp_path: FsPath) -> None:
    """Plain reads omit verify; verify=False reaches read_check mounts only; non-bool verify is invalid."""
    db = DatabaseStorage(url=_url(tmp_path))
    legacy = _LegacyReadStorage()
    fs = AsyncVirtualFileSystem(storage=db, default_authority=ALICE)
    await fs.add_mount(cast("Any", legacy), "/legacy")

    assert (await fs.write(path="/f.txt", content="clean")).success is True
    await plant_rewrite(db, "/f.txt", "tampered")

    # Non-boolean verify rejected before touching storage.
    for bad in (None, 0, "false"):
        ans = await fs.read("/f.txt", verify=cast("Any", bad))
        assert ans.success is False and ans.errors[0].kind == ErrorKind.invalid

    # Plain read on checked mount refuses; verify=False salvages with warning.
    refused = await fs.read("/f.txt")
    assert refused.success is False and refused.errors[0].kind == ErrorKind.integrity
    salvaged = await fs.read("/f.txt", verify=False)
    assert salvaged.success is True and salvaged.one().content == "tampered"
    assert (salvaged.errors[0].kind, salvaged.errors[0].severity) == (ErrorKind.integrity, Severity.warning)

    # AsyncSession forwards verify=False too.
    sess = await fs.session(authority=ALICE)
    sess_salvage = await sess.read("/f.txt", verify=False)
    assert sess_salvage.success is True and sess_salvage.one().content == "tampered"
    assert (sess_salvage.errors[0].kind, sess_salvage.errors[0].severity) == (ErrorKind.integrity, Severity.warning)

    # Third-party storage without read_check receives no verify kwarg on plain OR salvage reads (zero TypeError).
    leg_plain = await fs.read("/legacy/item.txt")
    leg_salvage = await fs.read("/legacy/item.txt", verify=False)
    assert leg_plain.success is True and leg_plain.one().content == "legacy body" and leg_plain.errors == []
    assert leg_salvage.success is True and leg_salvage.one().content == "legacy body" and leg_salvage.errors == []
    assert len(legacy.calls) == 2

    # Multi-mount batch mixing read_check mount and legacy mount under verify=False serves both cleanly.
    mixed = await fs.read(paths=["/f.txt", "/legacy/item.txt"], verify=False)
    assert mixed.success is True
    assert [(str(r.path), r.content) for r in mixed.rows] == [
        ("/f.txt", "tampered"),
        ("/legacy/item.txt", "legacy body"),
    ]
    assert len(mixed.errors) == 1 and (mixed.errors[0].kind, mixed.errors[0].severity) == (
        ErrorKind.integrity,
        Severity.warning,
    )

    # Direct read_through strips verify=True as well as verify=False on unchecked legacy storage.
    direct = await read_through(cast("Any", legacy), ALICE, {"path": Path("/item.txt"), "verify": True})
    assert direct.success is True and direct.one().content == "legacy body"

    await fs.close()


def test_sync_faces_propagate_verify_false(tmp_path: FsPath) -> None:
    """VirtualFileSystem and Session expose verify=False and salvage damaged bodies."""
    db = DatabaseStorage(url=_url(tmp_path))
    fs = VirtualFileSystem(storage=db, default_authority=ALICE)
    try:
        assert fs.write(path="/s.txt", content="v1").success is True
        assert fs.write(path="/s.txt", content="v2").success is True
        fs._submit(functools.partial(plant_rewrite, db, "/s.txt", "corrupted"))

        direct = fs.read("/s.txt", verify=False)
        assert direct.success is True and direct.one().content == "corrupted"
        assert (direct.errors[0].kind, direct.errors[0].severity) == (ErrorKind.integrity, Severity.warning)

        sess = fs.session(authority=ALICE)
        via_sess = sess.read("/s.txt", verify=False)
        assert via_sess.success is True and via_sess.one().content == "corrupted"
        assert (via_sess.errors[0].kind, via_sess.errors[0].severity) == (ErrorKind.integrity, Severity.warning)
    finally:
        fs.close()


async def test_chained_grep_and_shell_cat_on_damaged_file(tmp_path: FsPath) -> None:
    """Chained grep surfaces integrity errors; shell cat prints Unix Input/output error (EIO) and exits 1."""
    db = DatabaseStorage(url=_url(tmp_path))
    fs = AsyncVirtualFileSystem(storage=db, default_authority=ALICE)
    assert (
        await fs.write(
            entries=[
                Entry(path=Path("/ok.txt"), content="needle ok"),
                Entry(path=Path("/bad.txt"), content="needle bad"),
            ]
        )
    ).success is True
    await plant_rewrite(db, "/bad.txt", "needle corrupted")

    # grep is unverified (returns hits as pointers); following up with verified read refuses /bad.txt as integrity.
    hits = await fs.grep("needle", globs_not=NO_TOOLS, allow_scan=True)
    assert [str(r.path) for r in hits.rows] == ["/bad.txt", "/ok.txt"]
    verified = await fs.read(paths=hits.paths)
    assert [str(r.path) for r in verified.rows] == ["/ok.txt"]
    assert [(e.kind, str(e.path)) for e in verified.errors] == [(ErrorKind.integrity, "/bad.txt")]

    # Shell cat on damaged file exits 1 and prints Unix EIO ("Input/output error"), not "Invalid argument".
    cli = await fs.cli("cat /bad.txt")
    assert cli.exit_code == 1
    assert "Input/output error" in cli.stderr
    assert "Invalid argument" not in cli.stderr

    await fs.close()
