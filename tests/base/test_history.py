"""Router, four-face, param-validation and shell-builtin tests for ``versions``."""

from __future__ import annotations

import pytest

from vfs import AsyncVirtualFileSystem, VirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind
from vfs.storage.backends.memory import InMemoryStorage

ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))


async def test_versions_param_validation_rejects_malformed_inputs() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.versions()).errors[0].kind == ErrorKind.invalid
    assert (await fs.versions("/a.md", paths=["/a.md"])).errors[0].kind == ErrorKind.invalid
    assert (await fs.versions(paths=["/a.md"], after=f"1.{'a' * 20}")).errors[0].kind == ErrorKind.invalid
    assert (await fs.versions("/a.md", limit=0)).errors[0].kind == ErrorKind.invalid
    assert (await fs.versions("/a.md", limit=True)).errors[0].kind == ErrorKind.invalid  # type: ignore[arg-type]
    for bad_after in ("", "0." + "a" * 20, "01." + "a" * 20, "1.notavid", "abc." + "a" * 20, "1." + "A" * 20):
        res = await fs.versions("/a.md", after=bad_after)
        assert res.success is False and res.errors[0].kind == ErrorKind.invalid, bad_after
    await fs.close()


async def test_versions_routes_across_mounts_and_all_four_faces() -> None:
    root = InMemoryStorage()
    docs = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(docs, path="/docs")

    assert (await fs.write(path="/top.md", content="t1\n", authority=ALICE)).success
    assert (await fs.write(path="/top.md", content="t2\n", authority=BOB)).success
    assert (await fs.write(path="/docs/sub.md", content="s1\n", authority=ALICE)).success
    assert (await fs.write(path="/docs/sub.md", content="s2\n", authority=BOB)).success

    # Interleaved multi-mount batch preserves caller input order and rebases paths + next_versions.
    batch = await fs.versions(paths=["/docs/sub.md", "/top.md"], authority=ALICE)
    assert batch.success is True
    assert [(str(r.path), r.version, r.actor) for r in batch.rows] == [
        ("/docs/sub.md", 2, "bob"),
        ("/top.md", 2, "bob"),
    ]
    assert set(batch.next_versions) == {Path("/docs/sub.md"), Path("/top.md")}

    # Follow continuation token through the nested mount.
    next_page = await fs.versions("/docs/sub.md", after=batch.next_versions[Path("/docs/sub.md")], authority=ALICE)
    assert next_page.success is True
    assert [(str(r.path), r.version, r.actor) for r in next_page.rows] == [("/docs/sub.md", 1, "alice")]

    # AsyncSession carries its bound authority.
    sess = fs.session(authority=ALICE)
    s_ans = await sess.versions("/docs/sub.md")
    assert [(r.version, r.actor) for r in s_ans.rows] == [(2, "bob"), (1, "alice")]

    # Read-family ops like versions cannot be masked via deny_ops.
    with pytest.raises(ValueError, match="versions"):
        await fs.update_mount("/docs", deny_ops=frozenset({"versions"}))

    # A mount whose storage lacks SupportsHistory returns vfs.unsupported with zero storage calls.
    class _NoHistoryStorage(InMemoryStorage):
        def __init__(self) -> None:
            super().__init__()
            self.called = False

        def capabilities(self) -> frozenset:  # type: ignore[override]
            return super().capabilities() - {"versions"}

        async def versions(self, *args, **kwargs):  # type: ignore[override]
            self.called = True
            return await super().versions(*args, **kwargs)

    bare = _NoHistoryStorage()
    await fs.add_mount(bare, path="/bare")
    refused = await fs.versions("/bare/a.md", authority=ALICE)
    assert refused.success is False and refused.errors[0].kind == ErrorKind.unsupported
    assert bare.called is False
    await fs.close()


def test_sync_faces_expose_versions() -> None:
    with VirtualFileSystem() as fs:
        assert fs.write(path="/a.md", content="one\n", authority=ALICE).success
        assert fs.write(path="/a.md", content="two\n", authority=BOB).success
        ans = fs.versions("/a.md", authority=ALICE)
        assert [(r.version, r.actor) for r in ans.rows] == [(2, "bob"), (1, "alice")]
        s_ans = fs.session(authority=ALICE).versions("/a.md")
        assert [(r.version, r.actor) for r in s_ans.rows] == [(2, "bob"), (1, "alice")]


async def test_versions_shell_builtin_matches_plan9_headerless_tsv() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/notes.md", content="a\nb\n", authority=ALICE)).success
    assert (await fs.write(path="/notes.md", content="a\nb\nc\n", authority=BOB)).success
    assert (await fs.write(path="/notes.md", content="a\nB\nc\n", authority=ALICE)).success
    assert (await fs.write(entries=[Entry(path=Path("/pic.bin"), data=b"\x00\x01\x02")], authority=ALICE)).success

    # Headerless TSV: 3 lines for 3 versions, no hash noise, wc -l == 3.
    run = await fs.cli("versions /notes.md", authority=ALICE)
    assert run.exit_code == 0, run.stderr
    lines = run.stdout.splitlines()
    assert len(lines) == 3
    cols0 = lines[0].split("\t")
    assert len(cols0) == 5
    assert cols0[0] == "v3" and cols0[2] == "alice" and cols0[3] == "+1 -1" and cols0[4].endswith("B")
    assert run.stderr == ""

    # Pipe-safe: wc -l counts versions directly without header stripping.
    counted = await fs.cli("versions /notes.md | wc -l", authority=ALICE)
    assert counted.exit_code == 0 and counted.stdout.strip() == "3"

    # Binary file prints "-" in DIFF column.
    bin_run = await fs.cli("versions /pic.bin", authority=ALICE)
    assert bin_run.exit_code == 0
    assert bin_run.stdout.splitlines()[0].split("\t")[3] == "-"

    # Paging with -n 2 writes continuation hint to stderr and resumes cleanly with --after.
    p1 = await fs.cli("versions -n 2 /notes.md", authority=ALICE)
    assert p1.exit_code == 0 and len(p1.stdout.splitlines()) == 2
    assert "versions: more: after=" in p1.stderr
    token = p1.stderr.strip().split("after=")[1]
    p2 = await fs.cli(f"versions --after={token} /notes.md", authority=ALICE)
    assert p2.exit_code == 0 and [line.split("\t")[0] for line in p2.stdout.splitlines()] == ["v1"]
    assert p2.stderr == ""

    # --help exits 0; misuse exits 2; missing file exits 1.
    help_run = await fs.cli("versions --help", authority=ALICE)
    assert help_run.exit_code == 0 and "Usage: versions" in help_run.stdout
    bad = await fs.cli("versions", authority=ALICE)
    assert bad.exit_code == 2
    miss = await fs.cli("versions /nope.md", authority=ALICE)
    assert miss.exit_code == 1 and "versions: /nope.md:" in miss.stderr
    await fs.close()


@pytest.mark.parametrize("bad_n", ["0", "-1", "abc"])
async def test_versions_shell_builtin_rejects_bad_limit(bad_n: str) -> None:
    fs = AsyncVirtualFileSystem()
    res = await fs.cli(f"versions -n {bad_n} /a.md", authority=ALICE)
    assert res.exit_code == 2
    await fs.close()
