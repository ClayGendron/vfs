"""The listings ``ls`` and ``tree`` for ``DatabaseStorage``: whole, or a page at a time from a key.

``ls`` lists a directory by ``parent_id`` equality, never a prefix scan.
``tree`` lists a subtree by one sargable escaped ``LIKE`` on the path
cache, and a page of it adds the explicit half-open range ``(key,
root + "0")``, ``0`` being the byte after ``/``. Children order by the
binary-collated ``name`` column and subtrees by ``path``, byte-identical
across engines, and for siblings the two orders agree.

A page reads strictly after its key and fetches ``limit + 1`` rows to
know whether more follow, by the fill rule of
:mod:`~vfs.storage.backends.database.keyset`. The live side seeks the
partial indexes that hold live rows alone, so a page reads about
``limit`` rows however many tombstones lie in its range. Two listings
are not bounded that way and say so: the trash view's, whose rows are
the tombstones themselves, and a ``tree`` under ``max_depth``, whose
depth term filters the rows deeper than the bound after they are read.

Every function takes the op's live ``AsyncSession`` and only executes
SELECTs; none begins or commits.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import and_, func, or_, select

from vfs.deadline import WALL_TIME_BUDGET, Deadline, current_row_ceiling
from vfs.models import EntryRow
from vfs.models.rows import LIVE_CHILDREN_INDEX, LIVE_PATH_INDEX
from vfs.offload import wall_truncation
from vfs.paths import METADATA_ROOT, TMP_ROOT, TRASH_ROOT, Path, address_of, trash_path_of
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused
from vfs.storage.backends.database.descent import (
    descendant_filter,
    liveness_filters,
    reported_path,
    rows_by_path,
    tombstoned_roots,
)
from vfs.storage.backends.database.dialects import arms_within, chunked
from vfs.storage.backends.database.keyset import LISTING_FILL_CEILING, filled, keyed, seek, stored_order
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.reads import (
    effective_columns,
    entry_columns,
    mappings_by_path,
    observe,
    observe_for,
    road_observation,
    screen,
)
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.backends.database.rights_materialization import (
    OVERFLOW_COL,
    ROAD_CONFIRMED_COL,
    visible_children_select,
)
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from sqlalchemy import ColumnElement, Select, Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import EntryId, VFSTables
    from vfs.paths import Address
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.keyset import Emit, Fetch
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import VidMint

    # The statement of one stream, read strictly after a path and at most a batch of rows.
    Build = Callable[[str | None, int | None], Select[Any]]

# The binds of one directory's range one level down: its two bounds and its depth.
_LEVEL_BINDS: Final = 3

# ---------------------------------------------------------------------------
# ls
# ---------------------------------------------------------------------------


async def ls_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    columns: frozenset[str] | None,
    view: Visibility | None = None,
    *,
    after: Path | None = None,
    limit: int | None = None,
    mint: VidMint,
) -> Rows[EntryRow]:
    """Each directory target's children, each file target itself; or one page of one directory.

    Under a partial view a road directory lists like any directory, a
    row the caller holds only ``list`` on shows bare, and a hidden child
    directory shows as a bare name only when it is itself on the road; a
    hidden file never shows.

    A batch costs a fixed number of chunked statements and returns every
    child of every directory it names. With ``after`` or ``limit`` the
    call lists one page of one target, in name order, which is path
    order: the children strictly after the key, ``limit`` of them, and
    ``next_after`` set while more follow. The storage has refused,
    before any read, a key that names no child of the target and no row
    of the trash view's head, whose listing holds the tombstoned roots
    at every depth (:func:`~vfs.storage.backends.database.keyset.page_refused`).
    A page of that head is not bounded by its limit: it reads every
    tombstone of the mount, roots and their descendants alike, and sorts
    the roots among them by path, a set ``destroy`` bounds.
    """
    if after is not None or limit is not None:
        return await _ls_page(
            session, tables, profile, membership_budget, targets[0], columns, view, after, limit, mint
        )
    deadline = Deadline.after(WALL_TIME_BUDGET)
    cap = current_row_ceiling()
    fetched = effective_columns(columns, content=False)
    found = await mappings_by_path(
        session,
        tables,
        profile,
        membership_budget,
        targets,
        fetched,
        with_entry_id=True,
        judged=view is not None,
        view=view,
        road_hint=True,
    )
    shown, road, missing = await screen(session, tables, profile, membership_budget, targets, found, view)
    directories = [t for t in targets if t in road or ((f := shown.get(t)) is not None and f["kind"] == "directory")]
    children, capped, walled = await _children_by_parent(
        session,
        tables,
        profile,
        membership_budget,
        directories,
        found.by_target,
        fetched,
        view=view,
        mint=mint,
        row_limit=cap,
        deadline=deadline,
    )
    roots: list[EntryRow] | None = None
    rows: list[EntryRow] = []
    errors: list[ResultError] = []
    for target in targets:
        mapping = shown.get(target)
        if target == TRASH_ROOT:
            if roots is None:
                remaining = None if cap is None else max(0, cap - len(rows))
                roots, root_capped, root_walled = await _trash_roots(
                    session, tables, profile, fetched, view, mint, row_limit=remaining, deadline=deadline
                )
                capped = capped or root_capped
                walled = walled or root_walled
            rows.extend(roots)
        elif mapping is None and target not in road:
            errors.append(missing[target])
        elif mapping is not None and mapping["kind"] != "directory":
            rows.append(observe_for(view, mapping, fetched, mint))
        else:
            listed = list(children.get(found.by_target[target]["entry_id"], ()))
            if target == METADATA_ROOT:
                listed = _with_trash_view(listed)
            rows.extend(listed)
        if cap is not None and len(rows) > cap:
            rows = rows[:cap]
            capped = True
            break
    if walled:
        errors.append(wall_truncation("ls reached the wall-time budget; narrow the path"))
    elif capped and cap is not None:
        errors.append(
            classified(
                ErrorKind.truncated,
                severity=Severity.warning,
                detail=f"ls reached the {cap}-row ceiling; narrow the path",
            )
        )
    return Rows[EntryRow](ops=("ls",), rows=rows, errors=errors)


# ---------------------------------------------------------------------------
# tree
# ---------------------------------------------------------------------------


async def tree_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    path: Path,
    max_depth: int | None,
    columns: frozenset[str] | None,
    view: Visibility | None = None,
    *,
    after: Path | None = None,
    limit: int | None = None,
    mint: VidMint,
) -> Rows[EntryRow]:
    """Every row beneath *path*, in path order, to *max_depth* levels; or one page of them.

    Under a partial view the subtree read carries the visibility clauses
    at ``list`` (once per clause, merged), every row still passes the
    view — bare where the caller holds only ``list`` — and each named
    row's hidden ancestors inside the tree show as bare names, the road
    down to it.

    With ``after`` or ``limit`` the call lists one page: the rows
    strictly after the key, which lies beneath *path*, and ``next_after``
    set while more follow. Each clause of a view's pushdown pages as a
    stream of its own, and a page shows a road directory exactly once,
    on the page whose path range holds it. A road directory is a row of
    the page like any other: it counts toward ``limit`` and can be the
    key, which names only what the caller was shown. Under ``max_depth`` a page
    still reads the rows deeper than the bound in its range and drops
    them, so a shallow listing of a deep tree reads more rows than it
    returns.
    """
    fetched = effective_columns(columns, content=False)
    found = await mappings_by_path(
        session, tables, profile, membership_budget, [path], fetched, with_entry_id=False, judged=view is not None
    )
    shown, road, missing = await screen(session, tables, profile, membership_budget, [path], found, view)
    target = shown.get(path)
    if target is None and path not in road and path != TRASH_ROOT:
        return refused("tree", missing[path])
    if target is not None and target["kind"] != "directory":
        rows = [observe_for(view, target, fetched, mint)]
        page = rows if after is None and limit is None else keyed(rows, None, after=after, limit=limit)[0]
        return Rows[EntryRow](ops=("tree",), rows=page)
    address = address_of(str(path))
    wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if view is not None else frozenset())

    def subtree(position: str | None, batch: int | None) -> Select[Any]:
        stmt = _subtree(tables.entry, profile, address, wanted, max_depth)
        if position is None and batch is None:
            return stmt
        return _pinned(
            _ranged(stmt, tables.entry, address, position, batch), tables.entry, profile, address, LIVE_PATH_INDEX
        )

    if after is not None or limit is not None:
        page = _TreePage(session, tables.entry, profile, membership_budget, fetched, view, address, mint)
        return await page.read(subtree, after, limit)
    stmt = subtree(None, None)
    if view is None:
        rows = [observe(mapping, fetched, mint) for mapping in (await session.execute(stmt)).mappings()]
        return Rows[EntryRow](ops=("tree",), rows=rows)
    visible = await _visible_rows(session, stmt, view, address.stored)
    bare = {
        ancestor
        for mapping_path in visible
        for ancestor in _ancestors_below(mapping_path, address.stored)
        if ancestor not in visible
    }
    observed = {p: observe_for(view, m, fetched, mint) for p, m in visible.items()}
    observed |= {p: road_observation(trash_path_of(p) if address.trashed else p) for p in bare}
    return Rows[EntryRow](ops=("tree",), rows=[observed[p] for p in sorted(observed)])


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _ls_page(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    target: Path,
    columns: frozenset[str] | None,
    view: Visibility | None,
    after: Path | None,
    limit: int | None,
    mint: VidMint,
) -> Rows[EntryRow]:
    """One page of ``ls`` of one target: its children, the trash view's roots, or a file's own row."""
    fetched = effective_columns(columns, content=False)
    found = await mappings_by_path(
        session,
        tables,
        profile,
        membership_budget,
        [target],
        fetched,
        with_entry_id=True,
        judged=view is not None,
        view=view,
        road_hint=True,
    )
    shown, road, missing = await screen(session, tables, profile, membership_budget, [target], found, view)
    mapping = shown.get(target)
    entry = tables.entry
    wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if view is not None else frozenset())
    if target == TRASH_ROOT:
        roots = _trash_roots_statement(entry, profile, wanted)
        streams = _narrowed(session, lambda position, batch: _after(roots, entry, position, batch), view, None)
        found_rows = await filled(streams, _shown_by(view, fetched, mint), after=after, limit=limit)
        rows, key = keyed(found_rows.rows, found_rows.frontier, after=after, limit=limit)
    elif mapping is None and target not in road:
        return refused("ls", missing[target])
    elif mapping is not None and mapping["kind"] != "directory":
        rows, key = keyed([observe_for(view, mapping, fetched, mint)], None, after=after, limit=limit)
    else:
        address = address_of(str(target))
        parent = found.by_target[str(target)]["entry_id"]
        children = _children_page(session, entry, profile, parent, address, wanted)
        emit = _children_shown(session, view, fetched, mint, trashed=address.trashed)
        found_rows = await filled([children], emit, after=after, limit=limit)
        extras = [road_observation(TRASH_ROOT)] if target == METADATA_ROOT else []
        rows, key = keyed([*found_rows.rows, *extras], found_rows.frontier, after=after, limit=limit)
    return Rows[EntryRow](ops=("ls",), rows=rows, next_after=key)


def _children_page(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parent: EntryId,
    address: Address,
    wanted: frozenset[str],
) -> Fetch:
    """The children of one directory as a stream: ``parent_id`` equality, the live index, name order.

    The key's last segment is the bound, because siblings sort by name as
    they sort by path, so one index serves the equality, the bound and the
    order. Its binds are the parent, the bound, the two meta-exclusion
    literals and the limit, whatever the directory holds. A directory of
    the trash view lists the deleted rows one level beneath its stored
    path, by path, since a deleted row's ``parent_id`` is a record of
    where it was deleted; that page reads the deleted rows in its range.
    """

    async def fetch(position: str | None, batch: int | None) -> Sequence[RowMapping]:
        sided = liveness_filters(entry, profile, include_meta=address.meta, trashed=address.trashed)
        if address.trashed:
            stmt = select(*entry_columns(entry, wanted)).where(_one_level(entry, address.stored), *sided)
            stmt = _ranged(stmt.order_by(entry.c.path), entry, address, position, None)
        else:
            stmt = select(*entry_columns(entry, wanted)).where(entry.c.parent_id == parent, *sided)
            if position is not None:
                stmt = stmt.where(entry.c.name > position.rsplit("/", 1)[1])
            stmt = _pinned(stmt.order_by(entry.c.name), entry, profile, address, LIVE_CHILDREN_INDEX)
        return (await session.execute(stmt if batch is None else stmt.limit(batch))).mappings().all()

    return fetch


def _children_shown(
    session: AsyncSession, view: Visibility | None, fetched: frozenset[str], mint: VidMint, *, trashed: bool
) -> Emit:
    """The children a caller is shown from one fetched batch, as :func:`_children_by_parent` shows them."""

    async def emit(mappings: Sequence[RowMapping]) -> list[EntryRow]:
        if view is None:
            return [observe(mapping, fetched, mint) for mapping in mappings]
        hidden = [m["path"] for m in mappings if m["kind"] == "directory" and not view.shows(m)]
        road = await view.road(session, hidden, trashed=trashed) if hidden else set()
        return [
            observe_for(view, m, fetched, mint) if view.shows(m) else road_observation(reported_path(m))
            for m in mappings
            if view.shows(m) or m["path"] in road
        ]

    return emit


class _TreePage(NamedTuple):
    """What one page of a subtree reads with: the session, the entries table and its budget, the view, the root."""

    session: AsyncSession
    entry: Table
    profile: DialectProfile
    membership_budget: int
    fetched: frozenset[str]
    view: Visibility | None
    address: Address
    mint: VidMint

    async def read(self, subtree: Build, after: Path | None, limit: int | None) -> Rows[EntryRow]:
        """One page of the subtree: its rows after the key, and under a view the road directories in its range.

        A hidden directory shows on the page that holds its own path. It is
        the ancestor of a shown row in hand, or it holds no row in hand and
        the page's key lies between it and its first child, as ``/d/a.txt``
        lies between ``/d/a`` and ``/d/a/x``. The second kind is a prefix of
        the key, so the prefixes stored as directories are asked of the
        view by name, and the key moves back over what it finds until no
        such directory is left. A key with no such prefix costs nothing more.
        """
        view, stored, trashed = self.view, self.address.stored, self.address.trashed
        streams = _narrowed(self.session, subtree, view, stored)
        found = await filled(streams, _shown_by(view, self.fetched, self.mint), after=after, limit=limit)
        rows, key = keyed(found.rows, found.frontier, after=after, limit=limit)
        if view is None:
            return Rows[EntryRow](ops=("tree",), rows=rows, next_after=key)
        since = None if after is None else stored_order(after)
        have = {stored_order(row.path) for row in found.rows}
        roads = {
            ancestor
            for row in found.rows
            for ancestor in _ancestors_below(stored_order(row.path), stored)
            if ancestor not in have and (since is None or ancestor > since)
        }
        asked: set[str] = set()
        while True:
            shown_roads = (road_observation(trash_path_of(path) if trashed else path) for path in sorted(roads))
            everything = [*found.rows, *shown_roads]
            rows, key = keyed(everything, found.frontier, after=after, limit=limit)
            candidates = [
                prefix
                for prefix in _doors_before(None if key is None else stored_order(key), stored)
                if prefix not in have | roads | asked and (since is None or prefix > since)
            ]
            if not candidates:
                return Rows[EntryRow](ops=("tree",), rows=rows, next_after=key)
            asked |= set(candidates)
            roads |= await self._roads_among(subtree, candidates)

    async def _roads_among(self, subtree: Build, candidates: list[str]) -> set[str]:
        """The candidates the whole ``tree`` shows as road directories: each holds a row of the subtree shown here.

        One bounded fetch finds the candidates stored as directories on the
        root's side of the tombstone. Each of those then reads the subtree's
        own statement within its range, through the view, until one row is
        shown or none is left: the rule the whole listing applies, an
        ancestor of a row it returns, and no wider one.
        """
        entry, view = self.entry, self.view
        assert view is not None
        columns = [entry.c.path, entry.c.kind, entry.c.deleted_at]
        side = "newest_deleted" if self.address.trashed else "live"
        found = await rows_by_path(
            self.session, entry, candidates, columns, self.profile, self.membership_budget, side=side
        )
        doors = [p for p, row in found.items() if row["kind"] == "directory"]
        roads: set[str] = set()
        trashed = self.address.trashed
        for door in doors:

            def beneath(position: str | None, batch: int | None, door: str = door) -> Select[Any]:
                start = entry.c.path > door + "/" if position is None else seek(entry.c.path, position, trashed=trashed)
                stmt = subtree(None, None).where(start, entry.c.path < door + "0")
                return stmt if batch is None else stmt.limit(batch)

            streams = _narrowed(self.session, beneath, view, door)
            if (await filled(streams, _shown_by(view, self.fetched, self.mint), after=None, limit=1)).rows:
                roads.add(door)
        return roads


def _doors_before(key: str | None, root: str) -> list[str]:
    """The prefixes of ``key`` beneath ``root`` that sort at or before it and hold no path at or before it.

    Each is a prefix followed in ``key`` by a byte below ``/``: ``/d/a``
    for ``/d/a.txt``. Such a directory's first child sorts after the key.
    """
    if key is None:
        return []
    start = 1 if root == "/" else len(root) + 1
    return [key[:index] for index in range(start + 1, len(key)) if key[index] < "/" and key[index - 1] != "/"]


def _subtree(
    entry: Table, profile: DialectProfile, address: Address, wanted: frozenset[str], max_depth: int | None
) -> Select[Any]:
    """Every row strictly beneath the stored root, on its side of the tombstone, in path order."""
    stmt = (
        select(*entry_columns(entry, wanted))
        .where(
            descendant_filter(entry, address.stored, profile),
            *liveness_filters(entry, profile, include_meta=address.meta, trashed=address.trashed),
        )
        .order_by(entry.c.path)
    )
    if max_depth is not None:
        stmt = stmt.where(_slash_count(entry) <= _depth(address.stored) + max_depth)
    return stmt


def _ranged(stmt: Select[Any], entry: Table, address: Address, position: str | None, batch: int | None) -> Select[Any]:
    """``stmt`` read strictly after ``position`` within its root's half-open range, at most ``batch`` rows.

    The explicit bounds make the range sargable on every engine, beside
    the ``LIKE`` that stays as the correctness term.
    """
    if position is None:
        stmt = stmt.where(entry.c.path > address.stored)
    else:
        stmt = stmt.where(seek(entry.c.path, position, trashed=address.trashed))
    if address.stored != "/":
        stmt = stmt.where(entry.c.path < address.stored + "0")
    return stmt if batch is None else stmt.limit(batch)


def _pinned(stmt: Select[Any], entry: Table, profile: DialectProfile, address: Address, index: str) -> Select[Any]:
    """``stmt`` held to ``index``, a partial index over the live rows, where the profile declares a hint for it.

    Only a live page carries the pin: the index holds no tombstone, so a
    trash-view page could not be served by it.
    """
    if profile.live_index_hint is None or address.trashed:
        return stmt
    return stmt.with_hint(entry, profile.live_index_hint.format(index=index), profile.name)


def _after(stmt: Select[Any], entry: Table, position: str | None, batch: int | None) -> Select[Any]:
    """``stmt``, a statement of the deleted side, read strictly after ``position``, at most ``batch`` rows."""
    stmt = stmt if position is None else stmt.where(seek(entry.c.path, position, trashed=True))
    return stmt if batch is None else stmt.limit(batch)


def _narrowed(session: AsyncSession, build: Build, view: Visibility | None, scope: str | None) -> list[Fetch]:
    """One stream for each statement a view's pushdown turns the built statement into; one with no view."""
    count = 1 if view is None else len(view.narrow(build(None, None), scope))

    def stream(index: int) -> Fetch:
        async def fetch(position: str | None, batch: int | None) -> Sequence[RowMapping]:
            stmt = build(position, batch)
            statement = stmt if view is None else view.narrow(stmt, scope)[index]
            return (await session.execute(statement)).mappings().all()

        return fetch

    return [stream(index) for index in range(count)]


def _shown_by(view: Visibility | None, fetched: frozenset[str], mint: VidMint) -> Emit:
    """The rows of a pushed-down batch the caller is shown: each that passes the view's own verdict."""

    async def emit(mappings: Sequence[RowMapping]) -> list[EntryRow]:
        return [observe_for(view, m, fetched, mint) for m in mappings if view is None or view.holds(m, view.need)]

    return emit


def _deadline_fetch(fetch: Fetch, deadline: Deadline, walled: list[bool]) -> Fetch:
    """Wrap *fetch* so an expired *deadline* marks *walled* and ends the stream cleanly."""

    async def checked(position: str | None, batch: int | None) -> Sequence[RowMapping]:
        if deadline.expired():
            walled[0] = True
            return ()
        return await fetch(position, batch)

    return checked


def _children_chunk_statement(
    entry: Table,
    profile: DialectProfile,
    wanted: frozenset[str],
    chunk: Sequence[str],
    sided: Sequence[ColumnElement[bool]],
    *,
    trashed: bool,
    paged: bool,
    after: tuple[str, Any] | None,
) -> Select[Any]:
    """One chunked children query for *chunk* of parents, optionally resuming strictly past *after*."""
    if trashed:
        where = or_(*(_one_level(entry, stored) for stored in chunk))
        cols = (entry.c.id, *entry_columns(entry, wanted)) if paged else entry_columns(entry, wanted)
        stmt = select(*cols).where(where, *sided)
        if after is not None:
            last_path, last_id = after
            stmt = stmt.where(and_(entry.c.path >= last_path, or_(entry.c.path > last_path, entry.c.id > last_id)))
        return stmt.order_by(entry.c.path, entry.c.id) if paged else stmt.order_by(entry.c.path)
    stmt = select(entry.c.parent_id, *entry_columns(entry, wanted)).where(
        membership(entry.c.parent_id, chunk, profile), *sided
    )
    if after is not None:
        last_parent, last_name = after
        stmt = stmt.where(
            and_(
                entry.c.parent_id >= last_parent,
                or_(entry.c.parent_id > last_parent, entry.c.name > last_name),
            )
        )
    return stmt.order_by(entry.c.parent_id, entry.c.name)


async def _admit_children_batch(
    session: AsyncSession,
    raw_rows: Sequence[RowMapping],
    parents: dict[str, str],
    fetched: frozenset[str],
    view: Visibility | None,
    mint: VidMint,
    *,
    trashed: bool,
) -> list[tuple[str, EntryRow]]:
    """Filter one fetched batch of child rows through *view* (preserving road directories) in row order."""
    if view is None:
        return [
            (
                parents[(m["path"].rsplit("/", 1)[0] or "/") if trashed else m["parent_id"]],
                observe(m, fetched, mint),
            )
            for m in raw_rows
        ]
    confirmed = {
        m["path"]
        for m in raw_rows
        if not trashed and m["kind"] == "directory" and not view.shows(m) and m.get(ROAD_CONFIRMED_COL)
    }
    hidden = [
        m["path"] for m in raw_rows if m["kind"] == "directory" and not view.shows(m) and m["path"] not in confirmed
    ]
    road = confirmed | (await view.road(session, hidden, trashed=trashed) if hidden else set())
    emitted: list[tuple[str, EntryRow]] = []
    for mapping in raw_rows:
        parent_id = parents[(mapping["path"].rsplit("/", 1)[0] or "/") if trashed else mapping["parent_id"]]
        if view.shows(mapping):
            emitted.append((parent_id, observe_for(view, mapping, fetched, mint)))
        elif mapping["path"] in road:
            emitted.append((parent_id, road_observation(reported_path(mapping))))
    return emitted


async def _children_by_parent(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    directories: Sequence[Path],
    found: dict[str, RowMapping],
    fetched: frozenset[str],
    *,
    view: Visibility | None = None,
    mint: VidMint,
    row_limit: int | None = None,
    deadline: Deadline,
) -> tuple[dict[str, list[EntryRow]], bool, bool]:
    """Chunked ``parent_id IN`` children selects, regrouped per parent.

    One scope per liveness class: meta-addressed targets see meta rows,
    and trash-view targets see the deleted rows one level beneath the
    stored path of the directory beneath the head, by path, in chunks of
    path ranges, since a deleted row's ``parent_id`` is only a record. Chunks partition parents, so each
    parent's children arrive whole and name-ordered; the dict preserves
    that order per parent. Under a view a child the caller holds only
    ``list`` on shows bare, a hidden child directory stays in its place
    as a bare name when it is on the road, and every other hidden child
    drops. When *row_limit* is set, each chunk streams in bounded keyset
    pages and counts only admitted visible/road rows toward *row_limit*.
    """
    entry = tables.entry
    paged = row_limit is not None
    wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if view is not None else frozenset())
    if paged:
        wanted |= {"name"}
    scopes: dict[tuple[bool, bool], dict[str, str]] = {}
    parent_paths: dict[str, str] = {}
    for target in directories:
        address = address_of(str(target))
        entry_id = found[str(target)]["entry_id"]
        key = address.stored if address.trashed else entry_id
        scopes.setdefault((address.meta, address.trashed), {})[key] = entry_id
        if not address.trashed:
            parent_paths[entry_id] = address.stored
    children: dict[str, list[EntryRow]] = {}
    collected = 0
    capped = False
    walled = False
    for (include_meta, trashed), parents in sorted(scopes.items()):
        sided = liveness_filters(entry, profile, include_meta=include_meta, trashed=trashed)
        if (
            not trashed
            and row_limit is None
            and view is not None
            and view.materialized is not None
            and view.derives_road
            and len(parents) == 1
        ):
            (parent_id,) = tuple(parents)
            parent_path = parent_paths[parent_id]
            in_sealed_tmp = bool(view.materialized.keeps_folders) and (
                parent_path == TMP_ROOT or parent_path.startswith(TMP_ROOT + "/")
            )
            if not in_sealed_tmp and not view.rights.covers_subtree(parent_path):
                if deadline.expired():
                    walled = True
                    break
                fast_stmt = visible_children_select(
                    entry,
                    tables,
                    profile,
                    view.materialized,
                    parent_path=parent_path,
                    parent_id=parent_id,
                    wanted_cols=(entry.c.parent_id, *entry_columns(entry, wanted)),
                    sided=sided,
                    list_rank=int(LEVEL_RANK["list"]),
                    owner_id=view.owner,
                    include_meta=include_meta,
                )
                fast_rows = (await session.execute(fast_stmt)).mappings().all()
                if not fast_rows or not fast_rows[0][OVERFLOW_COL]:
                    emitted = await _admit_children_batch(
                        session, fast_rows, parents, fetched, view, mint, trashed=False
                    )
                    for pid, row in emitted:
                        children.setdefault(pid, []).append(row)
                        collected += 1
                    continue
        size = arms_within(profile, membership_budget, _LEVEL_BINDS) if trashed else membership_budget
        for chunk in chunked(sorted(parents), size):
            batch = None if row_limit is None else min(max(row_limit - collected + 1, 64), LISTING_FILL_CEILING)
            cursor_key: tuple[str, Any] | None = None
            while True:
                if deadline.expired():
                    walled = True
                    break
                stmt = _children_chunk_statement(
                    entry, profile, wanted, chunk, sided, trashed=trashed, paged=paged, after=cursor_key
                )
                if batch is not None:
                    stmt = stmt.limit(batch)
                raw_rows = (await session.execute(stmt)).mappings().all()
                if not raw_rows:
                    break
                emitted = await _admit_children_batch(session, raw_rows, parents, fetched, view, mint, trashed=trashed)
                for parent_id, row in emitted:
                    if row_limit is not None and collected >= row_limit:
                        capped = True
                        break
                    children.setdefault(parent_id, []).append(row)
                    collected += 1
                if capped or batch is None or len(raw_rows) < batch:
                    break
                last = raw_rows[-1]
                cursor_key = (last["path"], last["id"]) if trashed else (last["parent_id"], last["name"])
                batch = min(batch * 2, LISTING_FILL_CEILING)
            if walled or capped:
                break
        if walled or capped:
            break
    return children, capped, walled


async def _visible_rows(
    session: AsyncSession, stmt: Select[Any], view: Visibility, scope: str | None
) -> dict[str, RowMapping]:
    """*stmt* narrowed by the view (one statement, or one per clause), merged by path, every row passing it."""
    merged: dict[str, RowMapping] = {}
    for statement in view.narrow(stmt, scope):
        for mapping in (await session.execute(statement)).mappings():
            if view.holds(mapping, view.need):
                merged[mapping["path"]] = mapping
    return merged


def _ancestors_below(path: str, root: str) -> list[str]:
    """*path*'s proper ancestors strictly beneath *root*."""
    out: list[str] = []
    node = path.rsplit("/", 1)[0] or "/"
    while node != root and node != "/" and (root == "/" or node.startswith(root + "/")):
        out.append(node)
        node = node.rsplit("/", 1)[0] or "/"
    return out


def _trash_roots_statement(entry: Table, profile: DialectProfile, wanted: frozenset[str]) -> Select[Any]:
    """The tombstoned roots, at their own paths, in path order."""
    return (
        select(*entry_columns(entry, wanted))
        .where(tombstoned_roots(entry), *liveness_filters(entry, profile, include_meta=False, trashed=True))
        .order_by(entry.c.path)
    )


async def _trash_roots(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    fetched: frozenset[str],
    view: Visibility | None,
    mint: VidMint,
    *,
    row_limit: int | None = None,
    deadline: Deadline,
) -> tuple[list[EntryRow], bool, bool]:
    """``ls`` of the trash view's head: every tombstoned root, at its own path, in path order."""
    if deadline.expired():
        return [], False, True
    wanted = fetched | {"deleted_at"} | (RIGHTS_FIELDS if view is not None else frozenset())
    stmt = _trash_roots_statement(tables.entry, profile, wanted)
    if view is None:
        if row_limit is not None:
            stmt = stmt.limit(row_limit + 1)
        found = (await session.execute(stmt)).mappings().all()
        capped = row_limit is not None and len(found) > row_limit
        kept = found[:row_limit] if capped and row_limit is not None else found
        return [observe(mapping, fetched, mint) for mapping in kept], capped, False
    if row_limit is None:
        visible = await _visible_rows(session, stmt, view, None)
        return [observe_for(view, visible[path], fetched, mint) for path in sorted(visible)], False, False
    walled = [False]
    narrowed = _narrowed(session, lambda position, batch: _after(stmt, tables.entry, position, batch), view, None)
    streams = [_deadline_fetch(stream, deadline, walled) for stream in narrowed]
    found_rows = await filled(streams, _shown_by(view, fetched, mint), after=None, limit=row_limit)
    capped = not walled[0] and (len(found_rows.rows) > row_limit or found_rows.frontier is not None)
    return found_rows.rows[:row_limit], capped, walled[0]


def _with_trash_view(listed: list[EntryRow]) -> list[EntryRow]:
    """The meta root's listing with the synthesized trash view in its name order — no row is ever stored there."""
    return sorted([*listed, road_observation(TRASH_ROOT)], key=lambda row: row.path.name)


def _one_level(entry: Table, stored: str) -> ColumnElement[bool]:
    """The rows one level beneath *stored*, by path: its range, sargable on every engine, at one more segment."""
    return and_(entry.c.path > stored + "/", entry.c.path < stored + "0", _slash_count(entry) == _depth(stored) + 1)


def _depth(stored: str) -> int:
    """Segment depth of a stored path string: 0 for the root."""
    return 0 if stored == "/" else stored.count("/")


def _slash_count(entry: Table) -> ColumnElement[int]:
    """Portable segment-depth expression: slashes in the path column."""
    return func.char_length(entry.c.path) - func.char_length(func.replace(entry.c.path, "/", ""))
