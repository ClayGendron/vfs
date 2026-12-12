"""A batch ``ls`` under a row ceiling and under the wall: read in pages, cut where it must be, and never silently.

With an ambient row ceiling a batch listing reads each chunk of parents
in keyset pages and counts only the rows the caller is shown. These
tests lower the page size so a small tree spans several pages, and
compare the paged answer with the one read under no ceiling, for the
system actor and for a caller whose rights are partial: hidden files
between visible ones, and a hidden directory that stays as a bare name
on the road to a grant. The wall is driven by a counted clock, never the
runner's. The trash view's head reads its deadline in places of its own,
before its statement and before each stream of a paged read under a
view, and has its own tests of them.
"""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import event

from tests.support.clocks import answers_cut_at_each_read
from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.deadline import row_ceiling
from vfs.models import Entry
from vfs.offload import at_the_wall
from vfs.paths import Path
from vfs.results import ErrorKind, Severity
from vfs.storage.backends.database import listings
from vfs.storage.backends.database.engine import EngineHost
from vfs.storage.backends.memory import InMemoryStorage

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.models import EntryRow
    from vfs.results import Rows

SYSTEM = Authority.system()
BOB = Authority.of(Principal("bob"))
CALLERS = [pytest.param(SYSTEM, id="the system actor"), pytest.param(BOB, id="a caller with partial rights")]

PAGE = 5
BIG, WIDE, GONE = 23, 17, 12
TARGETS = [
    Path(path) for path in ("/big", "/wide", "/big/closed", "/", "/.vfs", "/.vfs/trash/gone", "/.vfs/trash/gone/sub")
]
HEAD = [Path("/.vfs/trash")]
TRASHED_ROOTS = 9
FAR_ABOVE = 1_000_000
# Deleted folders, most of which bob reaches by a grant on each, and a bind budget that splits his view in several.
DELETED_FOLDERS = 20
STARVED_BINDS = 56


@pytest.fixture
async def storage(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[InMemoryStorage]:
    """A tree whose directories each span several pages of ``PAGE`` rows, live and deleted, with rows bob cannot see."""
    # A count pin never reads the runner's clock: a loaded machine must not end a listing at its wall.
    monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0)
    monkeypatch.setattr(listings, "LISTING_FILL_CEILING", PAGE)
    storage = InMemoryStorage()
    files = [Entry(path=Path(f"/big/f{n:02d}.txt"), content="b") for n in range(BIG)]
    files += [Entry(path=Path(f"/wide/f{n:02d}.txt"), content="w") for n in range(WIDE)]
    files += [Entry(path=Path(f"/gone/f{n:02d}.txt"), content="g") for n in range(GONE)]
    files += [
        Entry(path=Path("/gone/sub/deep.txt"), content="g"),
        Entry(path=Path("/big/closed/deep/mine.txt"), content="m"),
    ]
    files += [Entry(path=Path(f"/old{n}/a.txt"), content="o") for n in range(TRASHED_ROOTS - 1)]
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
    assert (await storage.set_posture(path=Path("/"), posture="read", authority=SYSTEM)).success is True
    for hidden in [f"/big/f{n:02d}.txt" for n in range(0, BIG, 3)] + ["/big/closed", "/old1"]:
        assert (await storage.set_posture(path=Path(hidden), posture="none", authority=SYSTEM)).success is True
    granted = await storage.grant(path=Path("/big/closed/deep"), principal="bob", level="read", authority=SYSTEM)
    assert granted.success is True
    doomed = [Path("/gone"), *(Path(f"/old{n}") for n in range(TRASHED_ROOTS - 1))]
    assert (await storage.delete(paths=doomed, cascade=True, authority=SYSTEM)).success is True
    yield storage
    await storage.close()


def _shown(answer: Rows[EntryRow]) -> list[tuple[str, str]]:
    return [(str(row.path), str(row.kind)) for row in answer.rows]


def _cut_warnings(answer: Rows[EntryRow]) -> list[str]:
    return [error.message for error in answer.errors if error.kind is ErrorKind.truncated]


def _wall_alone(answer: Rows[EntryRow]) -> bool:
    """Whether the one cut *answer* tells of is the wall's, as a warning that says what to do, and not the ceiling's."""
    told = [error for error in answer.errors if error.kind is ErrorKind.truncated]
    wall = (True, Severity.warning, True)
    return [(at_the_wall(e), e.severity, e.message.endswith("narrow the path")) for e in told] == [wall]


async def _listed(storage: InMemoryStorage, targets: list[Path], who: Authority, ceiling: int | None) -> Rows[EntryRow]:
    with row_ceiling(ceiling):
        return await storage.ls(paths=targets, authority=who)


def _children_statements(storage: InMemoryStorage) -> list[str]:
    """Every statement *storage* sends from now on that reads children by their parent or by a path range."""
    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany) -> None:
        if "ORDER BY vfs_entries.parent_id" in statement or "ORDER BY vfs_entries.path, vfs_entries.id" in statement:
            seen.append(statement)

    event.listen(storage._host.engine.sync_engine, "before_cursor_execute", record)
    return seen


@pytest.mark.parametrize("who", CALLERS)
async def test_a_batch_listing_read_in_several_pages_is_the_listing_read_whole(
    storage: InMemoryStorage, who: Authority
) -> None:
    """Guards the keyset of the paged read: a row dropped or repeated at a page's edge, live or deleted.

    The paged read sends more children statements than the whole one, so the cursor is
    known to have moved; without that count a page that never fills would pass.
    """
    whole = await storage.ls(paths=TARGETS, authority=who)
    statements = _children_statements(storage)
    with row_ceiling(FAR_ABOVE):
        paged = await storage.ls(paths=TARGETS, authority=who)
    assert _shown(paged) == _shown(whole)
    assert _cut_warnings(paged) == []
    assert [error.kind for error in paged.errors] == [error.kind for error in whole.errors]
    assert len(statements) >= (BIG + WIDE + GONE) // PAGE


@pytest.mark.parametrize("who", CALLERS)
async def test_a_row_ceiling_cuts_a_batch_listing_at_that_many_shown_rows_and_says_so(
    storage: InMemoryStorage, who: Authority
) -> None:
    """Guards the count: a hidden row counted toward the ceiling, a row repeated across a page, a cut left unsaid.

    At a ceiling equal to the whole listing nothing the caller can see is left out, and no warning is given.
    """
    whole = _shown(await storage.ls(paths=TARGETS, authority=who))
    for ceiling in (1, PAGE + 2, len(whole) - 1):
        with row_ceiling(ceiling):
            cut = await storage.ls(paths=TARGETS, authority=who)
        shown = _shown(cut)
        assert len(shown) == ceiling
        assert len(set(shown)) == ceiling and set(shown) <= set(whole)
        assert _cut_warnings(cut) == [f"Truncated: ls reached the {ceiling}-row ceiling; narrow the path"]
    with row_ceiling(len(whole)):
        exact = await storage.ls(paths=TARGETS, authority=who)
    assert _shown(exact) == whole
    assert _cut_warnings(exact) == []


async def test_a_ceiling_counts_the_rows_of_the_answer_and_not_only_the_children_read(storage: InMemoryStorage) -> None:
    """Guards the cut made as the answer is put together: a file target and a directory named twice add rows."""
    targets = [Path("/wide/f00.txt"), Path("/wide"), Path("/wide")]
    with row_ceiling(WIDE):
        cut = await storage.ls(paths=targets, authority=SYSTEM)
    assert [str(row.path) for row in cut.rows] == ["/wide/f00.txt", *(f"/wide/f{n:02d}.txt" for n in range(WIDE - 1))]
    assert _cut_warnings(cut) == [f"Truncated: ls reached the {WIDE}-row ceiling; narrow the path"]


@pytest.mark.parametrize("who", CALLERS)
async def test_a_row_ceiling_cuts_the_roots_of_the_trash_head_in_path_order(
    storage: InMemoryStorage, who: Authority
) -> None:
    """Guards the trash head's own bound, with a view and without: roots past the ceiling are left out and said so."""
    head = [Path("/.vfs/trash")]
    whole = _shown(await storage.ls(paths=head, authority=who))
    assert len(whole) == TRASHED_ROOTS - (0 if who.is_system else 1)
    for ceiling in (1, PAGE + 1, len(whole) - 1):
        with row_ceiling(ceiling):
            cut = await storage.ls(paths=head, authority=who)
        assert _shown(cut) == whole[:ceiling]
        assert _cut_warnings(cut) == [f"Truncated: ls reached the {ceiling}-row ceiling; narrow the path"]
    with row_ceiling(len(whole)):
        exact = await storage.ls(paths=head, authority=who)
    assert (_shown(exact), _cut_warnings(exact)) == (whole, [])


@pytest.mark.parametrize("who", CALLERS)
@pytest.mark.parametrize("ceiling", [None, FAR_ABOVE], ids=["no row ceiling", "a row ceiling"])
async def test_a_listing_the_wall_ends_part_way_keeps_what_it_read_and_says_it_was_cut(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, who: Authority, ceiling: int | None
) -> None:
    """Guards the deadline read before each page of children: a cut that raises, invents a row, or goes unsaid.

    The clock goes late at each read in turn. A listing cut before its last row carries the
    wall's warning and only rows of the whole listing; one cut after its last row is whole.
    The reads the trash head makes itself are guarded by the two tests below.
    """
    listed = partial(_listed, storage, [*TARGETS, *HEAD], who, ceiling)
    whole = _shown(await listed())
    cuts = await answers_cut_at_each_read(monkeypatch, listed)
    sizes = [len(cut.rows) for cut in cuts]
    assert min(sizes) < len(whole)
    for cut in cuts:
        assert cut.success is False  # one target of the batch is not found, cut or whole
        assert set(_shown(cut)) <= set(whole)
        if len(cut.rows) < len(whole):
            assert _wall_alone(cut)
    if ceiling is not None:
        assert len(set(sizes)) > 2  # a paged listing is cut between pages, with the rows of the pages before


@pytest.mark.parametrize("who", CALLERS)
@pytest.mark.parametrize("ceiling", [None, FAR_ABOVE], ids=["no row ceiling", "a row ceiling"])
async def test_a_trash_head_the_wall_ends_before_it_is_read_shows_no_root_and_says_so(
    storage: InMemoryStorage, monkeypatch: pytest.MonkeyPatch, who: Authority, ceiling: int | None
) -> None:
    """Guards the deadline the head reads before its own statement, with a view and without, paged and whole.

    Listed alone, a head the wall ends shows no root and says the wall cut it. Listed after a
    directory the wall ended among, it is not read: a head that read on would show its roots.
    """
    for targets in (HEAD, [Path("/wide"), *HEAD]):
        cuts = await answers_cut_at_each_read(monkeypatch, partial(_listed, storage, targets, who, ceiling))
        assert len(cuts) > 0
        for cut in cuts:
            assert [path for path, _ in _shown(cut) if not path.startswith("/wide/")] == []
            assert _wall_alone(cut)


@pytest.mark.parametrize("ceiling", [3, FAR_ABOVE], ids=["a low row ceiling", "a row ceiling far above"])
async def test_a_paged_trash_head_the_wall_ends_between_two_streams_keeps_the_streams_before_and_says_so(
    monkeypatch: pytest.MonkeyPatch, ceiling: int
) -> None:
    """Guards the deadline read before each stream of a paged head under a view: a stream read on past the wall.

    With no range source and a starved bind budget the view is several statements, and the
    head reads each as a stream. A cut before the first shows no root; a cut between two
    shows the roots of the streams before it, never more than the ceiling, and says the wall.
    """
    monkeypatch.setattr(deadline_module, "monotonic", lambda: 0.0)
    storage = InMemoryStorage()
    try:
        folders = [Path(f"/f{n:02d}") for n in range(DELETED_FOLDERS)]
        files = [Entry(path=Path(f"{folder}/doc.md"), content="d") for folder in folders]
        assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success is True
        assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success is True
        granted = [*folders[::2], *folders[15:]]
        for folder in granted:
            assert (await storage.grant(path=folder, principal="bob", level="read", authority=SYSTEM)).success
        assert (await storage.delete(paths=folders, cascade=True, authority=SYSTEM)).success is True
        joined = _shown(await storage.ls(paths=HEAD, authority=BOB))
        unjoined = replace(storage._host.profile, range_source=None)
        monkeypatch.setattr(EngineHost, "profile", property(lambda _self: unjoined))
        monkeypatch.setattr(EngineHost, "parameter_budget", property(lambda _self: STARVED_BINDS))
        everything = _shown(await storage.ls(paths=HEAD, authority=BOB))
        assert everything == joined and len(everything) == len(set(granted))
        cuts = await answers_cut_at_each_read(monkeypatch, partial(_listed, storage, HEAD, BOB, ceiling))
        sizes = [len(cut.rows) for cut in cuts]
        assert sizes[0] == 0 and max(sizes) > 0
        for cut in cuts:
            assert set(_shown(cut)) <= set(everything) and len(cut.rows) <= ceiling
            assert _wall_alone(cut)
        if ceiling == FAR_ABOVE:
            # Each stream is read whole, so a cut after the first leaves the roots of the later ones out.
            assert any(0 < size < len(everything) for size in sizes)
    finally:
        await storage.close()
