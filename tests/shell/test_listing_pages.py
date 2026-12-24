"""A listing in a line comes a page at a time: the host answers each of the machine's listing requests
with one ``ls`` of ``LISTING_PAGE`` rows after the key it was asked with, as the caller, so a directory
costs one verb call a page consumed and a reader that leaves stops the listing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.models.entry import Entry
from vfs.shell import host as host_module

if TYPE_CHECKING:
    from vfs.models import EntryRow
    from vfs.results import Rows

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
FILES = 2_500
"""Children of the listed directory: two full pages and a half one at the host's page."""


async def _directory(count: int) -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem()
    # Written last name first, so the order printed is the listing's, not the writes'.
    files = [Entry(path=f"/d/f{at:05}", content="") for at in reversed(range(count))]
    assert (await fs.write(files, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read", authority=SYSTEM)).success
    return fs


def _spied(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch) -> list[tuple[dict[str, Any], Rows[EntryRow]]]:
    calls: list[tuple[dict[str, Any], Rows[EntryRow]]] = []
    real_ls = fs.ls

    async def spy(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        result = await real_ls(*args, **kwargs)
        calls.append(({"path": args[0] if args else kwargs.get("path"), **kwargs}, result))
        return result

    monkeypatch.setattr(fs, "ls", spy)
    return calls


def _names(count: int) -> str:
    return "".join(f"f{at:05}\n" for at in range(count))


async def test_a_listing_is_asked_a_page_at_a_time_each_after_the_last(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _directory(FILES)
    calls = _spied(fs, monkeypatch)
    result = await fs.cli("ls /d | wc -l", authority=ADA)
    assert result.stdout == f"{FILES}\n"
    assert result.statuses == ((0, 0),)
    pages = -(-FILES // host_module.LISTING_PAGE)
    assert len(calls) == pages
    after = None
    for asked, page in calls:
        assert asked["path"] == "/d"
        assert asked["limit"] == host_module.LISTING_PAGE
        assert asked["authority"] == ADA
        assert asked["after"] == after
        assert len(page.rows) <= host_module.LISTING_PAGE
        after = None if page.next_after is None else str(page.next_after)
    assert after is None


async def test_a_reader_that_stops_ends_its_listing_after_one_page(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _directory(FILES)
    calls = _spied(fs, monkeypatch)
    result = await fs.cli("ls /d | head -3", authority=ADA)
    assert result.stdout == _names(3)
    assert result.statuses == ((141, 0),)
    assert result.success is True
    assert list(result.errors) == []
    assert len(calls) == 1


async def test_a_while_read_loop_gets_every_name_once_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _directory(FILES)
    calls = _spied(fs, monkeypatch)
    result = await fs.cli("ls /d | while IFS= read -r line; do printf '%s\\n' \"$line\"; done", authority=ADA)
    assert result.stdout == _names(FILES)
    assert result.stderr == ""
    assert result.statuses == ((0, 0),)
    assert len(calls) == -(-FILES // host_module.LISTING_PAGE)


@pytest.mark.slow
async def test_ten_thousand_names_are_ten_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await _directory(10_000)
    calls = _spied(fs, monkeypatch)
    result = await fs.cli("ls /d | while IFS= read -r line; do printf '%s\\n' \"$line\"; done", authority=ADA)
    assert result.stdout == _names(10_000)
    assert result.statuses == ((0, 0),)
    assert [len(page.rows) for _, page in calls] == [host_module.LISTING_PAGE] * 10


@pytest.mark.parametrize("page", [1, 2, 3])
async def test_a_listing_prints_the_same_at_any_page(monkeypatch: pytest.MonkeyPatch, page: int) -> None:
    fs = AsyncVirtualFileSystem()
    names = ["-x", "!e", "#h", ".h", "B", "Z", "_u", "a", "z", "~t", "t/s/e", "t/b", "t/.c"]
    files = [Entry(path=f"/w/{name}", content="x\n") for name in names]
    assert (await fs.write(files, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read", authority=SYSTEM)).success
    line = "cd /w; ls -a; ls -A; ls -r; ls -R; ls -p; echo *; find . | sort; grep -r x . | sort"
    whole = await fs.cli(line, authority=ADA)
    assert whole.stdout.startswith("!e\n#h\n-x\n.\n..\n.h\nB\n")
    monkeypatch.setattr(host_module, "LISTING_PAGE", page)
    paged = await fs.cli(line, authority=ADA)
    assert (paged.stdout, paged.stderr, paged.exit_code) == (whole.stdout, whole.stderr, whole.exit_code)


async def test_a_revoke_between_pages_shows_no_name_past_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(host_module, "LISTING_PAGE", 2)
    fs = AsyncVirtualFileSystem()
    assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
    assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
    files = [Entry(path=f"/d/f{at}", content="") for at in range(5)]
    assert (await fs.write(files, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/d", "ada", "read", authority=SYSTEM)).success
    real_ls = fs.ls
    calls = 0

    async def revoking(*args: Any, **kwargs: Any) -> Rows[EntryRow]:
        nonlocal calls
        calls += 1
        if calls == 2:
            assert (await fs.revoke("/d", "ada", authority=SYSTEM)).success
        return await real_ls(*args, **kwargs)

    monkeypatch.setattr(fs, "ls", revoking)
    result = await fs.cli("ls /d", authority=ADA)
    assert result.stdout == "f0\nf1\n"
    assert result.stderr.startswith("ls: reading directory '/d': ")
    assert result.exit_code == 2
    assert len(result.errors) == 1


async def test_a_page_answers_with_the_key_of_the_next() -> None:
    fs = await _directory(3)
    host = host_module._Host(fs, ADA, 10)
    assert await host.answer("list", {"path": "/d", "after": "/d/f00000"}) == (
        "entries",
        ([("f00001", "file", False, True, True), ("f00002", "file", False, True, True)], None),
    )
    assert await host.answer("list", {"path": "/d"}) == (
        "entries",
        (
            [
                ("f00000", "file", False, True, True),
                ("f00001", "file", False, True, True),
                ("f00002", "file", False, True, True),
            ],
            None,
        ),
    )
