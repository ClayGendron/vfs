"""The derived verbs against their definitions: a storage's ``tree`` is ``ls`` repeated, on every engine leg.

``DerivedContract`` mixes into each conformance class beside the storage,
grants, cursor and vid contracts. Each row builds one fixed world through
the seam and compares the storage's own ``tree``, asked whole or drained
a page at a time, with the oracle of ``tests.support.oracles.derived``,
row for row: every field, the populated mask and the vid. It asks at the
system actor and at ``bob``, who sees part of the tree. The world holds a
sibling that sorts before ``/`` (``a-x``), a file beside a directory of the
same stem, a non-ASCII name, a road directory (``/t/h``) with listed
siblings that sort just after it (``h.1``, ``h.2``), a list-only file and
directory, a bytes body, tombstones inside the range, and a grant on a
file since deleted (``/t/d/x.txt``) beside a listed ``/t/d.1``. Nothing is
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
    from collections.abc import Awaitable, Callable

    from vfs.models import Observation
    from vfs.storage.grants import GrantLevel

needs = pytest.mark.needs

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
CALLERS = {"system": SYSTEM, "bob": BOB}

ROOT = Path("/t")
TEXT_FILES = (
    "/t/a/b/c.txt",
    "/t/a/b.txt",
    "/t/a-x/é.md",
    "/t/h/secret.txt",
    "/t/h/pub/ok.txt",
    "/t/h.1",
    "/t/h.2",
    "/t/d/x.txt",
    "/t/d.1",
    "/t/z.txt",
)
BOB_READS = ("/t/a", "/t/h/pub")
BOB_LISTS = ("/t/a-x", "/t/z.txt", "/t/h.1", "/t/h.2", "/t/d.1")
GONE_GRANT = "/t/d/x.txt"
"""A file bob is granted ``read`` on and that is deleted after: ``ls`` draws ``/t/d`` as a road to it."""
BARE = frozenset({"path", "kind"})


class DerivedBackend(StorageBackend, SupportsRead, SupportsMutation, SupportsGrants, Protocol):
    """The verb surface the derived contract calls."""


async def _world(storage: DerivedBackend) -> None:
    """The fixed world, as the system actor: posture ``none`` at ``/``, bob's grants, one on a file deleted after."""
    entries = [Entry(path=Path(path), content=f"body of {path}") for path in TEXT_FILES]
    entries += [Entry(path=Path("/t/bin.dat"), data=b"\x00\x01"), Entry(path=Path("/t/f0.txt"), content="gone")]
    entries += [Entry(path=Path("/t/gone/f.txt"), content="f"), Entry(path=Path("/t/gone/g/h.txt"), content="h")]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success is True
    assert (await storage.mkdir(path=Path("/t/empty"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/t/gone"), authority=SYSTEM)).success is True
    assert (await storage.delete(path=Path("/t/f0.txt"), authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    grants: list[tuple[str, GrantLevel]] = [(prefix, "read") for prefix in (*BOB_READS, GONE_GRANT)]
    grants += [(prefix, "list") for prefix in BOB_LISTS]
    for prefix, level in grants:
        granted = await storage.grant(path=Path(prefix), principal="bob", level=level, authority=SYSTEM)
        assert granted.success is True, granted.errors
    assert (await storage.delete(path=Path(GONE_GRANT), authority=SYSTEM)).success is True


def _held(caller: str) -> Callable[[Path], bool]:
    """Whether *caller* holds ``list`` or more on a path of the fixed world."""
    if caller == "system":
        return lambda path: True
    prefixes = (*BOB_READS, *BOB_LISTS)
    return lambda path: any(str(path) == prefix or str(path).startswith(prefix + "/") for prefix in prefixes)


def _roots(caller: str) -> dict[str, bool]:
    """Each grant root *caller* holds at ``list`` or more, and whether its row is live."""
    if caller == "system":
        return {}
    return {root: root != GONE_GRANT for root in (*BOB_READS, *BOB_LISTS, GONE_GRANT)}


def _compared(rows: list[Observation], caller: str, max_depth: int | None) -> list[Observation]:
    """The oracle's rows less the two differences, the road to a deleted grant first, then the bound."""
    held = _held(caller)
    rows = derived.without_roads_through_deleted_grants(rows, held, _roots(caller))
    return derived.without_roads_past_the_bound(rows, held, ROOT, max_depth)


async def _tree(storage: DerivedBackend, path: Path, *, limit: int | None, **kwargs: Any) -> Result:
    """The storage's own ``tree``, asked whole when *limit* is ``None``, else drained page after page."""

    def listing(*, after: Path | None = None, limit: int | None = None) -> Awaitable[Result]:
        return storage.tree(path=path, after=after, limit=limit, **kwargs)

    result = await derived.drain(listing, limit)
    assert result.success is True, result.errors
    return result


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

        The system actor holds every row, so at it neither rule may drop one: a row ``tree`` lost
        there cannot hide behind a rule.
        """
        await _world(storage)
        authority = CALLERS[caller]
        actual = await _tree(storage, ROOT, max_depth=max_depth, limit=limit, authority=authority)
        expected = await derived.tree(storage, ROOT, max_depth=max_depth, limit=limit, authority=authority)
        assert expected.success is True, expected.errors
        compared = _compared(expected.observations, caller, max_depth)
        if caller == "system":
            assert compared == expected.observations
        assert _rows(actual) == [row.model_dump() for row in compared]

    @needs("grant", "ls", "tree")
    async def test_tree_under_a_depth_bound_omits_a_road_that_leads_past_it(self, storage: DerivedBackend) -> None:
        """``ls /t`` names ``/t/h`` bare for bob, the road to ``/t/h/pub``; ``tree /t`` at depth 1 does not.

        Guards: the rule widened to drop a directory bob holds, or a road inside the bound, such as
        ``/t/d``, which only the deleted-grant rule may drop; or the native difference gone unseen.
        """
        await _world(storage)
        listed = await storage.ls(path=ROOT, authority=BOB)
        assert [row.populated for row in listed.observations if str(row.path) == "/t/h"] == [BARE]
        shallow = ["/t/a", "/t/a-x", "/t/d.1", "/t/h.1", "/t/h.2", "/t/z.txt"]
        assert _paths(await _tree(storage, ROOT, max_depth=1, limit=None, authority=BOB)) == shallow
        assert _paths(await _tree(storage, ROOT, max_depth=1, limit=1, authority=BOB)) == shallow
        oracle = (await derived.tree(storage, ROOT, max_depth=1, authority=BOB)).observations
        assert [str(row.path) for row in oracle] == sorted([*shallow, "/t/d", "/t/h"])
        unbounded = derived.without_roads_through_deleted_grants(oracle, _held("bob"), _roots("bob"))
        kept = derived.without_roads_past_the_bound(unbounded, _held("bob"), ROOT, 1)
        assert [str(row.path) for row in unbounded if row not in kept] == ["/t/h"]
        deeper = derived.without_roads_through_deleted_grants(
            (await derived.tree(storage, ROOT, max_depth=2, authority=BOB)).observations, _held("bob"), _roots("bob")
        )
        assert "/t/h" in _paths(await _tree(storage, ROOT, max_depth=2, limit=None, authority=BOB))
        assert derived.without_roads_past_the_bound(deeper, _held("bob"), ROOT, 2) == deeper
        alone = (await derived.tree(storage, ROOT, max_depth=2, authority=BOB)).observations
        assert "/t/d" in _paths(Result(observations=derived.without_roads_past_the_bound(alone, _held("bob"), ROOT, 2)))
        everything = (await derived.tree(storage, ROOT, max_depth=1, authority=SYSTEM)).observations
        native = await _tree(storage, ROOT, max_depth=1, limit=None, authority=SYSTEM)
        assert _rows(native) == [row.model_dump() for row in everything]
        assert len(everything) == 10

    @pytest.mark.parametrize("limit", [None, 1], ids=["whole", "paged"])
    @needs("grant", "ls", "tree")
    async def test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not(
        self, storage: DerivedBackend, limit: int | None
    ) -> None:
        """``ls /t`` names ``/t/d`` bare for bob, above his grant on the deleted ``/t/d/x.txt``; ``tree /t`` does not.

        Guards: the rule widened to drop a road above a live grant, or the native difference gone unseen.
        """
        await _world(storage)
        listed = await storage.ls(path=ROOT, authority=BOB)
        assert [row.populated for row in listed.observations if str(row.path) == "/t/d"] == [BARE]
        inside = await storage.ls(path=Path("/t/d"), authority=BOB)
        assert inside.success is True and inside.observations == []
        assert "/t/d" not in _paths(await _tree(storage, ROOT, limit=limit, authority=BOB))
        oracle = (await derived.tree(storage, ROOT, limit=limit, authority=BOB)).observations
        kept = derived.without_roads_through_deleted_grants(oracle, _held("bob"), _roots("bob"))
        assert [str(row.path) for row in oracle if row not in kept] == ["/t/d"]
        alive = {**_roots("bob"), GONE_GRANT: True}
        assert derived.without_roads_through_deleted_grants(oracle, _held("bob"), alive) == oracle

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
        assert expected.success is True, expected.errors
        assert _rows(actual) == [row.model_dump() for row in _compared(expected.observations, caller, None)]
        assert any("size_bytes" in row.populated for row in actual.observations)
