"""The derived verbs against their definitions: a storage's ``tree`` is ``ls`` repeated, on every engine leg.

``DerivedContract`` mixes into each conformance class beside the storage,
grants, cursor and vid contracts. Each row builds one fixed world through
the seam and compares the storage's own ``tree``, asked whole or drained
a page at a time, with the oracle of ``tests.support.oracles.derived``,
row for row: every field, the populated mask and the vid. It asks at the
system actor and at ``bob``, who sees part of the tree. The world holds a
sibling that sorts before ``/`` (``a-x``), a file beside a directory of the
same stem, a non-ASCII name, a road directory (``/t/h``), a list-only file
and directory, a bytes body and tombstones inside the range. Nothing is
timed; the work each comparison costs is the ``ls`` calls the oracle makes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

import pytest

from tests.support.oracles import derived
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Result
from vfs.storage import StorageBackend, SupportsGrants, SupportsMutation, SupportsRead

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.storage.grants import GrantLevel

needs = pytest.mark.needs

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
CALLERS = {"system": SYSTEM, "bob": BOB}

ROOT = Path("/t")
TEXT_FILES = ("/t/a/b/c.txt", "/t/a/b.txt", "/t/a-x/é.md", "/t/h/secret.txt", "/t/h/pub/ok.txt", "/t/z.txt")
BOB_READS = ("/t/a", "/t/h/pub")
BOB_LISTS = ("/t/a-x", "/t/z.txt")
BARE = frozenset({"path", "kind"})


class DerivedBackend(StorageBackend, SupportsRead, SupportsMutation, SupportsGrants, Protocol):
    """The verb surface the derived contract calls."""


async def _world(storage: DerivedBackend) -> None:
    """The fixed world, written as the system actor, with posture ``none`` at ``/`` and bob's four grants."""
    entries = [Entry(path=Path(path), content=f"body of {path}") for path in TEXT_FILES]
    entries += [Entry(path=Path("/t/bin.dat"), data=b"\x00\x01"), Entry(path=Path("/t/f0.txt"), content="gone")]
    entries += [Entry(path=Path("/t/gone/f.txt"), content="f"), Entry(path=Path("/t/gone/g/h.txt"), content="h")]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.mkdir(path=Path("/t/empty"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/t/gone"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/t/f0.txt"), authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    grants: list[tuple[str, GrantLevel]] = [(prefix, "read") for prefix in BOB_READS] + [
        (prefix, "list") for prefix in BOB_LISTS
    ]
    for prefix, level in grants:
        granted = await storage.grant(path=Path(prefix), principal="bob", level=level, authority=SYSTEM)
        assert granted.success is True, granted.errors


def _held(caller: str) -> Callable[[Path], bool]:
    """Whether *caller* holds ``list`` or more on a path of the fixed world."""
    if caller == "system":
        return lambda path: True
    prefixes = (*BOB_READS, *BOB_LISTS)
    return lambda path: any(str(path) == prefix or str(path).startswith(prefix + "/") for prefix in prefixes)


async def _tree(storage: DerivedBackend, path: Path, *, limit: int | None, **kwargs: Any) -> Result:
    """The storage's own ``tree``, asked whole when *limit* is ``None``, else drained page after page."""
    if limit is None:
        return await storage.tree(path=path, **kwargs)
    rows = []
    after: Path | None = None
    while True:
        page = await storage.tree(path=path, after=after, limit=limit, **kwargs)
        assert page.success is True, page.errors
        assert len(page.observations) <= limit
        rows += page.observations
        if page.next_after is None:
            return Result(ops=("tree",), observations=rows)
        after = page.next_after


def _rows(result: Result) -> list[dict[str, Any]]:
    assert result.success is True, result.errors
    return [row.model_dump() for row in result.observations]


def _refusals(result: Result) -> list[tuple[str, Path | None]]:
    assert result.success is False
    return [(error.kind, error.path) for error in result.errors]


def _paths(result: Result) -> list[str]:
    return [str(row.path) for row in result.observations]


class DerivedContract:
    """A storage's ``tree`` is ``ls`` of the path and of every directory beneath it, sorted by path."""

    @pytest.mark.parametrize("limit", [None, 1], ids=["whole", "paged"])
    @pytest.mark.parametrize("max_depth", [None, 1, 2], ids=["all", "depth1", "depth2"])
    @pytest.mark.parametrize("caller", ["system", "bob"])
    @needs("grant", "ls", "tree")
    async def test_tree_equals_ls_repeated(
        self, storage: DerivedBackend, caller: str, max_depth: int | None, limit: int | None
    ) -> None:
        """Guards: a row lost, added, reordered, or with a field or mask other than ``ls`` gives it.

        With no depth bound the road rule must leave the oracle's rows as they were, so the rule
        cannot hide a row ``tree`` lost.
        """
        await _world(storage)
        authority = CALLERS[caller]
        actual = await _tree(storage, ROOT, max_depth=max_depth, limit=limit, authority=authority)
        expected = await derived.tree(storage, ROOT, max_depth=max_depth, limit=limit, authority=authority)
        assert expected.success is True, expected.errors
        compared = derived.without_roads_past_the_bound(expected.observations, _held(caller))
        if max_depth is None:
            assert compared == expected.observations
        assert _rows(actual) == [row.model_dump() for row in compared]

    @needs("grant", "ls", "tree")
    async def test_tree_under_a_depth_bound_omits_a_road_that_leads_past_it(self, storage: DerivedBackend) -> None:
        """``ls /t`` names ``/t/h`` bare for bob, the road to ``/t/h/pub``; ``tree /t`` at depth 1 does not.

        Guards: the rule widened to drop a directory bob holds, or the native difference gone unseen.
        """
        await _world(storage)
        listed = await storage.ls(path=ROOT, authority=BOB)
        assert [row.populated for row in listed.observations if str(row.path) == "/t/h"] == [BARE]
        shallow = ["/t/a", "/t/a-x", "/t/z.txt"]
        assert _paths(await _tree(storage, ROOT, max_depth=1, limit=None, authority=BOB)) == shallow
        assert _paths(await _tree(storage, ROOT, max_depth=1, limit=1, authority=BOB)) == shallow
        oracle = (await derived.tree(storage, ROOT, max_depth=1, authority=BOB)).observations
        assert [str(row.path) for row in oracle] == ["/t/a", "/t/a-x", "/t/h", "/t/z.txt"]
        kept = derived.without_roads_past_the_bound(oracle, _held("bob"))
        assert [row for row in oracle if row not in kept] == [row for row in oracle if str(row.path) == "/t/h"]
        deeper = (await derived.tree(storage, ROOT, max_depth=2, authority=BOB)).observations
        assert "/t/h" in _paths(await _tree(storage, ROOT, max_depth=2, limit=None, authority=BOB))
        assert derived.without_roads_past_the_bound(deeper, _held("bob")) == deeper
        everything = (await derived.tree(storage, ROOT, max_depth=1, authority=SYSTEM)).observations
        native = await _tree(storage, ROOT, max_depth=1, limit=None, authority=SYSTEM)
        assert _rows(native) == [row.model_dump() for row in everything]
        assert len(everything) == 6

    @pytest.mark.parametrize(
        ("caller", "target"),
        [("system", "/t/a/b.txt"), ("bob", "/t/a/b.txt"), ("bob", "/t/z.txt")],
        ids=["system-file", "bob-file", "bob-bare-file"],
    )
    @needs("grant", "ls", "tree")
    async def test_tree_of_a_file_equals_ls_of_it(self, storage: DerivedBackend, caller: str, target: str) -> None:
        await _world(storage)
        authority = CALLERS[caller]
        actual = await storage.tree(path=Path(target), authority=authority)
        expected = await derived.tree(storage, Path(target), authority=authority)
        assert _paths(actual) == [target]
        assert _rows(actual) == _rows(expected)
        assert (actual.observations[0].populated == BARE) is (target == "/t/z.txt")

    @pytest.mark.parametrize(
        ("caller", "target"),
        [("system", "/t/nope"), ("bob", "/t/nope"), ("bob", "/t/h/secret.txt")],
        ids=["system-missing", "bob-missing", "bob-hidden"],
    )
    @needs("grant", "ls", "tree")
    async def test_tree_refusals_equal_ls_refusals(self, storage: DerivedBackend, caller: str, target: str) -> None:
        await _world(storage)
        authority = CALLERS[caller]
        actual = await storage.tree(path=Path(target), authority=authority)
        expected = await derived.tree(storage, Path(target), authority=authority)
        assert _refusals(actual) == _refusals(expected) == [(ErrorKind.not_found, target)]

    @pytest.mark.parametrize("caller", ["system", "bob"])
    @needs("grant", "ls", "tree")
    async def test_tree_with_columns_equals_ls_repeated_with_columns(
        self, storage: DerivedBackend, caller: str
    ) -> None:
        await _world(storage)
        columns = frozenset({"size_bytes"})
        authority = CALLERS[caller]
        actual = await storage.tree(path=ROOT, columns=columns, authority=authority)
        expected = await derived.tree(storage, ROOT, columns=columns, authority=authority)
        assert _rows(actual) == _rows(expected)
        assert any("size_bytes" in row.populated for row in actual.observations)
