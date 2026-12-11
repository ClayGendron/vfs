"""Scale contract for cross-mount copy: 10,000 files bounded in memory, offloaded hashing, 1 INFO record."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage, Path
from vfs import pairs as pairs_mod
from vfs.authority import Authority, Principal
from vfs.results import ErrorKind, Severity

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.models import Change, EntryRow
    from vfs.results import Rows

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))


class _CountingStorage(InMemoryStorage):
    def __init__(self) -> None:
        super().__init__()
        self.read_calls = 0
        self.write_calls = 0
        self.max_write_batch_bytes = 0

    async def read(
        self, path: Path | None = None, paths: Sequence[Path] | None = None, **kwargs: Any
    ) -> Rows[EntryRow]:
        self.read_calls += 1
        return await super().read(path=path, paths=paths, **kwargs)

    async def write(self, entries: list[Entry], **kwargs: Any) -> Rows[Change]:
        self.write_calls += 1
        batch_bytes = sum(e.size_bytes or 0 for e in entries)
        self.max_write_batch_bytes = max(self.max_write_batch_bytes, batch_bytes)
        return await super().write(entries=entries, **kwargs)


@pytest.mark.slow
async def test_ten_thousand_files_copy_across_mounts_bounded_and_offloaded(monkeypatch: pytest.MonkeyPatch) -> None:
    n = 10_000
    body = "x" * 1024  # 1 KiB each -> ~10 MiB total -> 2 pages at 8 MiB TRANSFER_PAGE_BYTES
    src = _CountingStorage()
    dst = _CountingStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(src, "/src", authority=SYSTEM)
    await fs.add_mount(dst, "/dst", authority=SYSTEM)

    entries = [Entry(path=f"/src/f_{i:05d}.txt", content=body) for i in range(n)]
    assert (await fs.write(entries=entries, authority=SYSTEM)).success

    src.read_calls = 0
    dst.write_calls = 0
    dst.max_write_batch_bytes = 0

    offload_calls = 0
    real_offloaded = pairs_mod.offloaded_per_call

    async def spy_offloaded(*args: Any, **kwargs: Any) -> Any:
        nonlocal offload_calls
        offload_calls += 1
        return await real_offloaded(*args, **kwargs)

    monkeypatch.setattr(pairs_mod, "offloaded_per_call", spy_offloaded)

    pairs = [(f"/src/f_{i:05d}.txt", f"/dst/f_{i:05d}.txt") for i in range(n)]
    res = await fs.copy(copies=pairs, authority=ALICE)
    assert res.success is True, res.error_message
    assert len(res.rows) == n

    expected_pages = math.ceil((n * len(body)) / pairs_mod.TRANSFER_PAGE_BYTES)
    assert src.read_calls == 1 + expected_pages  # 1 sizing + 1 text body read per page
    assert dst.write_calls == expected_pages
    assert offload_calls == expected_pages
    assert dst.max_write_batch_bytes <= pairs_mod.TRANSFER_PAGE_BYTES

    info = [e for e in res.errors if e.kind is ErrorKind.cross_mount]
    assert len(info) == 1
    assert info[0].severity is Severity.info
    assert info[0].data == {"copied": n, "pairs": n, "vfs.target": "/src"}
    await fs.close()
