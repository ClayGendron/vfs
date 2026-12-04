"""The derived verbs against their definitions: ``tree`` is ``ls`` repeated, ``edit`` a guarded rewrite, on every leg.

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

The ``edit`` rows build twin files of one history, one under ``/n`` that the
storage's own ``edit`` answers and one under ``/o`` that the oracle answers,
and compare the two answers and the two files afterwards, at the system
actor and at ``writer``, who holds ``read_write`` on both. The rungs below,
``reader``, ``lister`` and ``stranger``, are compared only where both sides
judge the rung first; the rest is pinned as named differences.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Protocol

import pytest

from tests.support.documents import pdf_bytes
from tests.support.oracles import derived
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import TRASH_ROOT, Path
from vfs.results import ErrorKind, Result, ResultError
from vfs.storage import StorageBackend, SupportsGrants, SupportsMutation, SupportsRead, SupportsRebuild
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.models import Observation
    from vfs.storage.grants import GrantLevel
    from vfs.vid import VidOrAbsent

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


# ---------------------------------------------------------------------------
# The edit world: twin files, one for the storage's edit and one for the oracle
# ---------------------------------------------------------------------------

NATIVE = Path("/n")
ORACLE = Path("/o")
BODY = "hello world"
EDIT_CALLERS = {
    "system": SYSTEM,
    "writer": Authority.of(Principal("writer")),
    "reader": Authority.of(Principal("reader")),
    "lister": Authority.of(Principal("lister")),
    "stranger": Authority.of(Principal("stranger")),
}
EDIT_GRANTS: tuple[tuple[str, GrantLevel], ...] = (("writer", "read_write"), ("reader", "read"), ("lister", "list"))

Shape = Literal["text", "markdown", "bytes", "directory", "missing", "deleted"]


class EditCase(NamedTuple):
    """One edit asked of twin targets: the target's shape, the edits, the vid required, and what both answer.

    *body* is the text both files hold afterwards, written out by hand, for every case that edits one.
    """

    shape: Shape
    edits: tuple[EditOperation, ...]
    vid: Literal["read", "stale", "absent"] | None
    answer: str
    body: str | None = None


def _ops(*pairs: tuple[str, str]) -> tuple[EditOperation, ...]:
    return tuple(EditOperation(old, new) for old, new in pairs)


EDIT_CASES = {
    "two-in-sequence": EditCase("text", _ops(("hello", "hi"), ("hi world", "hi there")), None, "updated", "hi there"),
    "a-later-edit-misses": EditCase("text", _ops(("hello", "hi"), ("nope", "x")), None, ErrorKind.invalid),
    "a-nul-result": EditCase("text", _ops(("hello", "he\x00llo")), None, ErrorKind.invalid),
    "old-equals-new": EditCase("text", _ops(("hello", "hello")), None, ErrorKind.invalid),
    "the-body-restored": EditCase("text", _ops(("hello", "bye"), ("bye", "hello")), None, "unchanged", BODY),
    "an-old-that-matches-twice": EditCase("text", _ops(("o", "0")), None, ErrorKind.invalid, BODY),
    "replace-all": EditCase("text", (EditOperation("o", "0", replace_all=True),), None, "updated", "hell0 w0rld"),
    "markdown-kept": EditCase("markdown", _ops(("hello", "hi")), None, "updated", "hi world"),
    "a-bytes-file": EditCase("bytes", _ops(("PDF", "x")), None, ErrorKind.wrong_kind),
    "a-directory": EditCase("directory", _ops(("a", "b")), None, ErrorKind.wrong_kind),
    "a-missing-path": EditCase("missing", _ops(("a", "b")), None, ErrorKind.not_found),
    "a-deleted-file": EditCase("deleted", _ops(("hello", "hi")), None, ErrorKind.not_found),
    "the-reads-vid": EditCase("text", _ops(("hello", "hi")), "read", "updated", "hi world"),
    "a-stale-vid-and-a-miss": EditCase("text", _ops(("nope", "x")), "stale", ErrorKind.conflict),
    "absent-over-a-file": EditCase("text", _ops(("hello", "hi")), "absent", ErrorKind.conflict),
}
"""Each case both sides answer alike, at a caller who holds ``read_write``."""

EDIT_ROWS = [(caller, case) for caller in ("system", "writer") for case in EDIT_CASES]
EDIT_ROWS += [("reader", "two-in-sequence"), ("lister", "two-in-sequence"), ("stranger", "two-in-sequence")]
EDIT_RUNG_ANSWERS = {"reader": ErrorKind.permission_denied, "lister": ErrorKind.permission_denied}
EDIT_RUNG_ANSWERS |= {"stranger": ErrorKind.not_found}

BELOW_READ_WRITE = [
    *[("reader", case) for case in ("a-later-edit-misses", "a-nul-result", "old-equals-new", "a-bytes-file")],
    *[("reader", case) for case in ("a-directory", "a-stale-vid-and-a-miss", "absent-over-a-file")],
    ("lister", "a-directory"),
]
"""The rows where the native ``edit`` refuses at the rung and the oracle, which reads first, answers otherwise."""


async def _edit_world(storage: DerivedBackend) -> None:
    """``/n`` and ``/o`` under posture ``none`` at ``/``, each granted alike to ``writer``, ``reader``, ``lister``."""
    for side in (NATIVE, ORACLE):
        assert (await storage.mkdir(path=side, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
    for side in (NATIVE, ORACLE):
        for principal, level in EDIT_GRANTS:
            granted = await storage.grant(path=side, principal=principal, level=level, authority=SYSTEM)
            assert granted.success is True, granted.errors


async def _twin(storage: DerivedBackend, name: str, case: EditCase) -> tuple[Path, Path, dict[Path, VidOrAbsent]]:
    """The case's target built under both sides with one history, and the vid each side requires, if any."""
    native, oracle = Path(f"{NATIVE}/{name}"), Path(f"{ORACLE}/{name}")
    required: dict[Path, VidOrAbsent] = {}
    for path in (native, oracle):
        await _build(storage, path, case.shape)
        if case.vid == "absent":
            required[path] = ABSENT
        elif case.vid is not None:
            required[path] = await _stat_vid(storage, path)
        if case.vid == "stale":
            assert (await storage.write(entries=[Entry(path=path, content="hello again")])).success is True
    return native, oracle, required


async def _build(storage: DerivedBackend, path: Path, shape: Shape) -> None:
    if shape == "directory":
        assert (await storage.mkdir(path=path)).success is True
    elif shape != "missing":
        entry = {
            "bytes": Entry(path=path, data=b"%PDF-1.4"),
            "markdown": Entry(path=path, content=BODY, mime_type="text/markdown"),
        }.get(shape, Entry(path=path, content=BODY))
        assert (await storage.write(entries=[entry])).success is True
    if shape == "deleted":
        assert (await storage.delete(path=path)).success is True


async def _both(
    storage: DerivedBackend, name: str, case: EditCase, authority: Authority
) -> tuple[Result, Result, Path, Path]:
    """The storage's own ``edit`` of the native twin and the oracle's of the other, at *authority*."""
    native, oracle, required = await _twin(storage, name, case)
    if_vids = {native: required[native]} if native in required else None
    actual = await storage.edit(path=native, edits=list(case.edits), if_vids=if_vids, authority=authority)
    expected = await derived.edit(storage, oracle, list(case.edits), if_vid=required.get(oracle), authority=authority)
    return actual, expected, native, oracle


async def _stat_vid(storage: DerivedBackend, path: Path) -> str:
    stat = await storage.stat(path=path, authority=SYSTEM)
    assert stat.success is True, stat.errors
    vid = stat.observations[0].vid
    assert vid is not None
    return vid


async def _after(storage: DerivedBackend, path: Path) -> tuple[Any, ...]:
    """The file at *path* as a read at the system actor finds it afterwards, or the read's refusal kinds."""
    read = await storage.read(path=path, authority=SYSTEM)
    if not read.success:
        return tuple(error.kind for error in read.errors)
    row = read.observations[0]
    return (row.content, row.content_hash, row.mime_type, row.source, row.version)


def _below(path: Path | None, side: Path) -> str | None:
    """*path* read below *side*: the part after it, or the whole path when it lies elsewhere."""
    if path is None or not (path == side or str(path).startswith(f"{side}/")):
        return None if path is None else str(path)
    return str(path)[len(str(side)) :]


async def _refusal(storage: DerivedBackend, error: ResultError, side: Path) -> tuple[Any, ...]:
    """What is compared of one refusal: its kind, where it points below *side*, and the data a caller keys on."""
    target = (error.data or {}).get("vfs.target")
    where = (error.kind, _below(error.path, side), _below(None if target is None else Path(target), side))
    if error.kind in (ErrorKind.wrong_kind, ErrorKind.invalid):
        return (*where, error.data)
    if error.kind == ErrorKind.conflict:
        assert error.data is not None and error.path is not None
        return (*where, error.data["version"], error.data["vid"] == await _stat_vid(storage, error.path))
    return where


def _answer(result: Result) -> str:
    """The one status of a single-row answer, or the one kind of a single refusal."""
    rows = [row.status for row in result.observations] if result.success else [e.kind for e in result.errors]
    assert len(rows) == 1, result
    return str(rows[0])


async def _assert_alike(storage: DerivedBackend, actual: Result, expected: Result) -> None:
    """The storage's ``edit`` and the oracle answer alike, row for row and refusal for refusal."""
    assert actual.success is expected.success, (actual.errors, expected.errors)
    shapes = [
        [(r.status, r.version, r.kind, r.size_bytes, r.populated) for r in x.observations] for x in (actual, expected)
    ]
    assert shapes[0] == shapes[1]
    for row in (*actual.observations, *expected.observations):
        assert row.vid is not None and row.vid == await _stat_vid(storage, row.path)
    native = [await _refusal(storage, error, NATIVE) for error in actual.errors]
    assert native == [await _refusal(storage, error, ORACLE) for error in expected.errors]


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

    @pytest.mark.parametrize(("caller", "case"), EDIT_ROWS, ids=[f"{caller}-{case}" for caller, case in EDIT_ROWS])
    @needs("grant", "edit", "read", "stat")
    async def test_edit_equals_read_then_a_guarded_write(self, storage: DerivedBackend, caller: str, case: str) -> None:
        """Guards: a status, version, size, mask, vid, body, media type or refusal other than the composition's.

        Both sides must also give the case's own answer and its own body, written out in the case, so two
        that went wrong alike, through the edit semantics they share, are not alike.
        """
        await _edit_world(storage)
        actual, expected, native, oracle = await _both(storage, case, EDIT_CASES[case], EDIT_CALLERS[caller])
        await _assert_alike(storage, actual, expected)
        answer = EDIT_RUNG_ANSWERS.get(caller, EDIT_CASES[case].answer)
        assert _answer(actual) == _answer(expected) == str(answer)
        assert await _after(storage, native) == await _after(storage, oracle)
        if caller not in EDIT_RUNG_ANSWERS and EDIT_CASES[case].body is not None:
            bodies = [(await _after(storage, path))[0] for path in (native, oracle)]
            assert bodies == [EDIT_CASES[case].body] * 2

    @needs("write", "edit", "read")
    async def test_a_rendered_bytes_file_is_never_edited_through_its_rendering(self, storage: DerivedBackend) -> None:
        """A read of a rendered bytes file returns text; guards: an oracle that writes that text back over the bytes."""
        assert isinstance(storage, SupportsRebuild)
        body = pdf_bytes(["hello world"])
        twins = [Path("/n/r.pdf"), Path("/o/r.pdf")]
        assert (await storage.write(entries=[Entry(path=p, data=body) for p in twins], parents=True)).success is True
        assert (await storage.rebuild()).success is True
        rendered = (await storage.read(path=twins[1])).observations[0].content
        assert rendered is not None and "hello" in rendered
        edits = [EditOperation("hello", "bye")]
        actual = await storage.edit(path=twins[0], edits=edits)
        expected = await derived.edit(storage, twins[1], edits)
        await _assert_alike(storage, actual, expected)
        assert _answer(expected) == str(ErrorKind.wrong_kind)
        for path in twins:
            back = (await storage.read(path=path, columns=frozenset({"data", "source"}))).observations[0]
            assert (back.data, back.source) == (body, "bytes")

    @needs("write", "edit", "read", "stat")
    async def test_the_oracle_refuses_a_rival_write_between_its_read_and_its_write(
        self, storage: DerivedBackend
    ) -> None:
        """Guards: an oracle whose write requires no vid, which would write over the rival's body."""
        path = Path("/r.txt")
        assert (await storage.write(entries=[Entry(path=path, content=BODY)])).success is True

        async def rival() -> None:
            assert (await storage.write(entries=[Entry(path=path, content="rival body")])).success is True

        result = await derived.edit(storage, path, [EditOperation("hello", "hi")], between=rival)
        now = {"version": 2, "vid": await _stat_vid(storage, path)}
        assert [(error.kind, error.data) for error in result.errors] == [(ErrorKind.conflict, now)]
        assert (await storage.read(path=path)).observations[0].content == "rival body"

    @pytest.mark.parametrize(
        ("caller", "case"), BELOW_READ_WRITE, ids=[f"{caller}-{case}" for caller, case in BELOW_READ_WRITE]
    )
    @needs("grant", "edit", "read", "stat")
    async def test_below_read_write_the_native_edit_refuses_before_it_reads_the_text(
        self, storage: DerivedBackend, caller: str, case: str
    ) -> None:
        """The native gate judges the rung before the miss, the vid, the bytes, the text and the kind.

        The oracle reads first. Guards: the native judging the rung later, or the oracle growing a
        rights check no seam verb offers.
        """
        await _edit_world(storage)
        actual, expected, native, oracle = await _both(storage, case, EDIT_CASES[case], EDIT_CALLERS[caller])
        assert _answer(actual) == str(ErrorKind.permission_denied)
        assert _answer(expected) == str(EDIT_CASES[case].answer)
        built = 2 if EDIT_CASES[case].vid == "stale" else 1
        for path in (native, oracle):
            assert (await storage.stat(path=path)).observations[0].version == built
        assert await _after(storage, native) == await _after(storage, oracle)

    @pytest.mark.parametrize("caller", ["reader", "lister"])
    @needs("grant", "edit", "read", "delete", "ls")
    async def test_below_read_write_the_native_edit_judges_a_deleted_file_the_trash_view_names(
        self, storage: DerivedBackend, caller: str
    ) -> None:
        """A deleted file whose directory is live is ``permission_denied`` to ``edit`` and ``not_found`` to ``read``.

        When the directory is deleted too, both answer ``not_found``. The trash view lists the file to the
        same caller, so the refusal names nothing it cannot list.
        Guards: the native gate passing a deleted row over, or the trash view hiding it.
        """
        await _edit_world(storage)
        authority = EDIT_CALLERS[caller]
        edits = [EditOperation("hello", "hi")]
        for path in (Path("/n/gone.txt"), Path("/o/gone.txt")):
            await _build(storage, path, "deleted")
        never = await storage.edit(path=Path("/n/never.txt"), edits=edits, authority=authority)
        gone = await storage.edit(path=Path("/n/gone.txt"), edits=edits, authority=authority)
        assert (_answer(never), _answer(gone)) == (str(ErrorKind.not_found), str(ErrorKind.permission_denied))
        for path in (Path("/o/never.txt"), Path("/o/gone.txt")):
            assert _answer(await derived.edit(storage, path, edits, authority=authority)) == str(ErrorKind.not_found)
        trash = await storage.ls(path=Path(TRASH_ROOT), authority=authority)
        assert {"/n/gone.txt", "/o/gone.txt"} <= {str(row.path) for row in trash.observations}

    @needs("write", "edit", "read", "stat")
    async def test_the_oracle_answers_unchanged_to_a_rival_that_wrote_the_body_it_carries(
        self, storage: DerivedBackend
    ) -> None:
        """A ``write`` drops an equal body before it compares the vid it requires, so the rival's vid is never judged.

        Guards: the write judging the vid before the body, which would answer ``conflict``, as the native
        ``edit`` answers a stale vid.
        """
        path = Path("/r.txt")
        assert (await storage.write(entries=[Entry(path=path, content=BODY)])).success is True

        async def rival() -> None:
            assert (await storage.write(entries=[Entry(path=path, content="hi world")])).success is True

        result = await derived.edit(storage, path, [EditOperation("hello", "hi")], between=rival)
        assert result.success is True, result.errors
        assert [(row.status, row.version) for row in result.observations] == [("unchanged", 2)]
        assert result.observations[0].vid == await _stat_vid(storage, path)
        assert (await storage.read(path=path)).observations[0].content == "hi world"
