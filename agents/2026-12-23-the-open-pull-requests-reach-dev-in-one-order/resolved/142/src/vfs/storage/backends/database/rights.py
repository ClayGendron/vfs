"""The enforcement spine's storage half — rights read, cached, compiled, and gated.

Every verb resolves its authority here, inside its own transaction: the
stamps of the subjects and the groups the cache knows them to be in (one
chunked read) and the relabels in flight (one read of a table that is
normally empty), then — only when the cache misses — the subjects' group
closures, every grant row naming a subject or one of its groups, the
root posture row, and the posture rows whose relabel is still in flight.
The closures are the subjects' rows of ``vfs_principal_closure``, which
the membership verbs keep, read whole in one statement whatever the
nesting; that statement also looks for a membership the closure lacks,
and only then, or under a budget too tight for it, are the memberships
walked, one chunked statement per nesting level. A cached compile is good
while no write has stamped one of its ids and the same relabels stand:
a grant retires its grantee's compile, a membership write its member's,
and a posture change nobody's — the labels decide — except for the span
of its relabel, which every reader compiles as a cover or a hole. The
pure resolver (:mod:`vfs.storage.grants`) turns the caller's own
rows into :class:`~vfs.storage.grants.Rights` at every rung a verb can
need — one compile per rung a row sits at, the rungs between restated
on the same pieces — caller-sized, never a word about other principals. What
everyone holds is not compiled at all — it sits on every entry row as
``everyone_level``, written with the row
(:mod:`~vfs.storage.backends.database.labels`) — except inside a region
a posture change is still rewriting, which the rights carry as a cover
or a hole until it settles. The system actor skips all of it and holds
everything.

The grant verbs lock before they decide: the revision bump is the first
statement of their transaction, the caller's rights are resolved under
it, uncached, and only then is the write gated — so a right revoked a
moment earlier is gone by the time the verb looks.

Reads filter through a :class:`Visibility`; mutations are checked by a
:class:`WriteGate`. Both read the verb's rungs from the one table in
:mod:`vfs.ops` and treat :meth:`Rights.admits` — Python, exact for any
number of grants, reading the row's label and bisecting the caller's
pieces — as the authority every row passes: a row the caller holds
``list`` on is named, one it holds ``read`` on is shown whole, and a
mutation compares the rung it holds with the slot the verb's entry
names. An anonymous caller is judged at the path it addresses, by the
posture rows on that path's chain. SQL predicates are pushdowns
that narrow toward it where a statement's shape needs one (a ``LIMIT``,
an aggregate, a subtree scan). Where the dialect declares a range
source, the pushdown is the three-seek join to the visible entries: the
everyone leg through the ``(everyone_level, path)`` index, the caller's
pieces as sorted path ranges in one bound value joined to the ``path``
index, and the owner floor through ``owner_id``
(:mod:`~vfs.storage.backends.database.ranges`). On Postgres one named
caller of more than :data:`SENT_RANGES` open ranges is not sent them:
the statement reads its grants itself, through the closure. Where no
range source is declared, and on the vector leg, it is a literal OR of
the same terms — the everyone level,
``path = p`` for an exact path, ``lo < path < hi`` for an open range,
each bound through the path column's type so every engine compares
bytewise; a fan too wide for a statement splits into clauses the way
glob's pattern fan does, each inside the dialect's bind and depth
budgets, and a caller runs its statement once per clause and merges.

A directory is *on the road* when a row the caller can see lies beneath
it: it shows as a bare name — path and kind, nothing else — so an agent
can walk down to what it may read, and it learns nothing its visible
rows' own paths do not already print. A write under a road-only
directory is refused on the directory, before the target name is
looked up, so the refusal never depends on what hides there.

A deleted row stays at its path with a tombstone, so permissions never
notice a delete: the row is judged at its own path by the label and the
pieces it already has. A row nobody but its owner could see stays that
way in the trash, the holder of a grant on its folder can still restore
it, and nothing reaches a tombstoned row through the ``/.vfs/trash``
view that could not reach it live. A read of a tombstoned row the
caller may see answers ``not_found`` with the trashed hint, and any
other verb at it is judged as at an occupied path; a tombstoned row the
caller may not see answers as any hidden row does — absent, with no
hint.
"""

from __future__ import annotations

import sys
from bisect import bisect_left
from collections import OrderedDict
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from sqlalchemy import (
    BigInteger,
    String,
    and_,
    bindparam,
    collate,
    column,
    delete,
    func,
    insert,
    literal,
    null,
    or_,
    select,
    text,
    true,
    union_all,
    update,
    values,
)
from sqlalchemy import cast as sa_cast

from vfs.authority import (
    ANONYMOUS_NAME,
    AUDIENCE_NAME_PREFIX,
    EVERYONE_NAME,
    GROUP_NAME_PREFIX,
    SYSTEM_NAME,
    describe_name,
    lawful_name,
)
from vfs.deadline import Deadline
from vfs.models.rows import TRASHED_PATH_INDEX
from vfs.ops import VERB_RUNGS, Needs
from vfs.paths import ROOT, TMP_ROOT, Path, home_path
from vfs.results import ErrorKind, Grant, Grants, Membership, ResultError, Severity, classified, refused
from vfs.storage.backends.database.descent import (
    ancestor_chain,
    classify_miss,
    descendant_filter,
    hinted,
    liveness_filters,
    reached_deleted,
    rows_by_path,
    targets_with_ancestors,
    tombstone_side,
)
from vfs.storage.backends.database.dialects import (
    arm_budget,
    chunked,
    membership_budget,
    rows_per_statement,
    upsert_constructor,
)
from vfs.storage.backends.database.labels import (
    Mark,
    inflight_marks,
    inflight_postures,
    label_of,
    open_relabel,
    posture_rows,
    posture_rows_for_chunks,
    remember_postures,
    watch_postures,
)
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.ranges import (
    INLINE_OPENS,
    GrantsRead,
    hole_free,
    in_pieces_counted,
    pinned,
    point_rows,
    row_visible,
    visible_entries,
    visible_entries_through,
)
from vfs.storage.backends.database.revision import (
    bump_revision,
    principal_revision,
    read_revision,
    stamp_principals,
)
from vfs.storage.backends.database.rights_history import RightsChange, prior_grant, record_change
from vfs.storage.backends.database.seams import seam
from vfs.storage.grants import (
    FULL,
    GRANTABLE_LEVELS,
    LEVEL_RANK,
    MAX_GROUP_DEPTH,
    GrantRow,
    GroupClosures,
    OwnerArm,
    Pieces,
    Rights,
    ancestors_and_self,
    contains,
    pieces,
    postures_of,
    resolve_rungs,
    subtract,
)
from vfs.storage.protocol import TOOL_HEADS
from vfs.storage.request_keys import plain

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from sqlalchemy import CTE, Column, ColumnElement, FromClause, Select, Subquery, Table
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.authority import Authority
    from vfs.models.rows import VFSTables
    from vfs.ops import Rung
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.grants import GrantLevel, Posture, PostureRows

SENT_RANGES: Final = INLINE_OPENS
"""The open ranges of its own a caller's statements are sent as values.

A caller that holds more has its grants read by the statement itself
(:attr:`Visibility.grants_read`). At or under it a statement spells the
ranges as terms of its own, which cost no read and a few hundred bytes.
"""

JOINED_FOLDERS: Final = 8
"""The joins with a session's folder one cached resolution remembers, oldest dropped."""

RIGHTS_CACHE: Final = 16_384
"""Resolved authorities remembered per mount at most, one per subject set."""

RIGHTS_CACHE_BYTES: Final = 64 * 2**20
"""The bytes the remembered authorities may hold together, by :func:`weight`.

An ordinary caller holds rows at one or two rungs, so its compiles at the
other rungs share pieces and weigh nothing extra: the entry ceiling binds
first for ordinary callers and the byte budget for heavy ones.
"""

RIGHTS_FIELDS: Final[frozenset[str]] = frozenset({"owner_id", "everyone_level"})
"""The entry columns every row a view judges must carry beside its path."""

RESERVED_PRINCIPALS: Final[frozenset[str]] = frozenset({EVERYONE_NAME, SYSTEM_NAME, ANONYMOUS_NAME})
"""Ids no grant or membership may name: posture belongs to ``set_posture``,
the system actor needs no grant, and anonymous holds only the posture."""

# Pieces per owner-arm unit: each is at most two binds and one OR level deep.
_OWNER_PIECES_PER_UNIT: Final = 50

# Pieces an owner's road check spells out as terms; past it they ride the range source, where the engine has one.
_OWNER_PIECES_SPELLED: Final = 10

# Unprobed grant roots a road check reads all at once; past it one root per candidate is read first,
# and the rest only for a candidate whose root is a dangling grant.
_ROOTS_PROBED_WHOLE: Final = 32

# The binds a test of a deleted row spends beside the rights: the meta exclusion's three and one limit, with room.
DELETED_TEST_BINDS: Final = 8

# Subtree rows read per page when a subtree mutation must check each row.
_SUBTREE_PAGE: Final = 1_000

# Everyone rows read per page when a grant or revoke checks beneath its path.
_POSTURE_PAGE: Final = 1_000

# Base CPython sizes used by weight() without recursive sys.getsizeof() traversal.
_TUPLE_BASE: Final = sys.getsizeof(())
_STR_BASE: Final = sys.getsizeof("")
_PTR_SIZE: Final = 8
_SPAN_OVERHEAD: Final = _PTR_SIZE + sys.getsizeof(("", "")) + 2 * _STR_BASE
_SPAN_ESTIMATE: Final = _SPAN_OVERHEAD + 64

# The exact piece form of FULL — every path beneath any candidate directory satisfies it.
_FULL_PIECES: Final = Pieces((ROOT,), ((ROOT, "0"),))
_MAX_RANK: Final = max(LEVEL_RANK.values())

# The session.info key authorized.fenced marks an attempt with: a marked gate's posture reads are watched and
# shared with labels_for, and an unmarked gate reads no opening revision.
_FENCED_KEY: Final = "vfs_fenced"

# Table.info keys for cached statement/alias objects released automatically with their VFSTables family.
_REVALIDATE_STMT_KEY: Final = "vfs_revalidate_stmt"
_ROAD_ALIAS_KEY: Final = "vfs_road_alias"

# Why an anonymous scoped call is refused whole when its posture gate reaches the wall.
POSTURE_WALL_DETAIL: Final = (
    "the anonymous posture check reached the wall-time budget; narrow the roots or the arms, or authenticate"
)

GateMode = Literal["modify", "upsert", "create", "read", "replace"]
"""What a mutation needs at a target: existing row (``modify``), change-or-create (``upsert``),
new row (``create``), replacing transfer destination (``replace``), or read-only target (``read``)."""


class Resolution:
    """One authority's rights at every rung a verb can need.

    One :class:`Rights` per grantable rung. Where no row of the caller's
    and no pending posture row sits at exactly a rung, the rows at or
    above it are the rows at or above the rung over it, so that compile
    is the one above restated at the lower rank on the same pieces
    (:meth:`Rights.at_level`): the object differs, because a ``Rights``
    admits by its own level, and the pieces are shared, so the cache
    weighs them once.

    :attr:`subject` names the one caller these rights were compiled
    for, where a statement may read that caller's grants itself: its
    groups are exactly its rows of the principal closure. It is ``None``
    for several subjects, for anonymous, and where the groups were
    walked from the memberships because the closure did not hold them.
    """

    __slots__ = ("_by_rung", "_joined", "subject")

    def __init__(self, by_rung: Mapping[GrantLevel, Rights], *, subject: str | None = None) -> None:
        self._by_rung: dict[GrantLevel, Rights] = dict(by_rung)
        self._joined: OrderedDict[str, Resolution] = OrderedDict()
        self.subject = subject

    @classmethod
    def compile(
        cls,
        closures: GroupClosures,
        rows: Sequence[GrantRow],
        *,
        owner_floor: bool,
        pending: Sequence[str],
        subject: str | None = None,
    ) -> Resolution:
        """The rungs compiled from ``read_write`` down, each lower rung aliased unless a row sits at it."""
        return cls(resolve_rungs(closures, rows, owner_floor=owner_floor, pending=pending), subject=subject)

    @classmethod
    def everything(cls) -> Resolution:
        """Every row at every rung — the system actor."""
        return cls({level: Rights.everything(level) for level in GRANTABLE_LEVELS})

    def at(self, rung: GrantLevel) -> Rights:
        """The rights at *rung*."""
        return self._by_rung[rung]

    @property
    def whole(self) -> bool:
        """Whether the grants alone admit every row at every rung, so no row needs judging."""
        return self._by_rung["read_write"].whole

    def compiled(self) -> tuple[Rights, ...]:
        """Every compile, highest rung first."""
        return tuple(self._by_rung[level] for level in reversed(GRANTABLE_LEVELS))

    def unstored_at(self, prefix: str) -> Resolution:
        """These rights, *prefix* named at every rung as held by no stored row (:meth:`Rights.unstored_at`)."""
        return self._restated(lambda rights: rights.unstored_at(prefix), lambda _level: None)

    def sealed_at(self, prefix: str) -> Resolution:
        """These rights with *prefix* and everything beneath it sealed at every rung (:meth:`Rights.sealed_at`)."""
        return self._restated(lambda rights: rights.sealed_at(prefix), lambda _level: None)

    def sealed_above(self, rung: GrantLevel, prefixes: Iterable[str]) -> Resolution:
        """These rights with each of *prefixes* and everything beneath it sealed at every rung above *rung*.

        A rung at or below *rung* is left as it is, so a posture or a grant
        there still decides it; above it no label, span or owner floor
        admits inside the prefixes (:meth:`Rights.sealed_at`).
        """
        cap = LEVEL_RANK[rung]

        def change(rights: Rights) -> Rights:
            if rights.need <= cap:
                return rights
            for prefix in prefixes:
                rights = rights.sealed_at(prefix)
            return rights

        return self._restated(change, lambda level: LEVEL_RANK[level] <= cap)

    def through(self, folder: str) -> Resolution:
        """These rights joined with *folder*, the folder of the session a call is made through.

        Everything beneath *folder* is held at every rung, and the
        folder itself at ``list`` and ``read`` alone, so a call through
        the session changes what is inside its folder and never the
        folder. The last :data:`JOINED_FOLDERS` joins are remembered,
        oldest dropped, so the calls of one handle in a row build the
        join once.
        """
        found = self._joined.get(folder)
        if found is not None:
            self._joined.move_to_end(folder)
            return found
        shown = LEVEL_RANK["read"]
        joined = self._restated(
            lambda rights: rights.with_folder(folder, itself=rights.need <= shown),
            lambda level: LEVEL_RANK[level] <= shown,
        )
        self._joined[folder] = joined
        while len(self._joined) > JOINED_FOLDERS:
            self._joined.popitem(last=False)
        return joined

    def remembers(self, folder: str) -> bool:
        """Whether the join with *folder* is among those remembered."""
        return folder in self._joined

    def joined(self) -> tuple[Resolution, ...]:
        """The joins remembered, oldest first."""
        return tuple(self._joined.values())

    def _restated(self, change: Callable[[Rights], Rights], apart: Callable[[GrantLevel], object]) -> Resolution:
        """Each rung's rights passed through *change*, a rung aliased to the one above it kept aliased.

        Two neighbouring rungs for which *apart* answers differently
        are changed separately even when one restates the other.
        """
        by_rung: dict[GrantLevel, Rights] = {}
        above: Rights | None = None
        changed: Rights | None = None
        for level in reversed(GRANTABLE_LEVELS):
            rights = self._by_rung[level]
            alias = above is not None and rights.restates(above) and apart(level) == apart(above.level)
            changed = changed.at_level(level) if alias and changed is not None else change(rights)
            by_rung[level] = changed
            above = rights
        return Resolution(by_rung, subject=self.subject)


class RightsKey(NamedTuple):
    """What a cached resolution is good for: its subjects, the greatest stamp over their ids, the relabels in flight."""

    subjects: tuple[str, ...]
    stamp: int
    marks: tuple[Mark, ...]


class Clause(NamedTuple):
    """One statement's share of a visibility predicate and the binds it spends."""

    predicate: ColumnElement[bool]
    binds: int


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


class _Cached(NamedTuple):
    """One remembered resolution: the ids whose stamps its key reads, the key, the value, its weight."""

    ids: tuple[str, ...]
    key: RightsKey
    resolution: Resolution
    weight: int


class RightsCache:
    """Resolved authorities, one per subject set, least recently used first out past either bound.

    An entry stays good while its key holds: no write has stamped one of
    its ids — the subjects and the groups they were in when it was made,
    which every grant, revoke or membership write that could change
    what they hold stamps — and the same relabels stand. A write never
    touches the entries; the key stops matching and the next call
    replaces the entry. *entries* caps how many are held and *budget*
    how many bytes, by :func:`weight`; the newest entry always stays.
    """

    def __init__(self, entries: int = RIGHTS_CACHE, budget: int = RIGHTS_CACHE_BYTES) -> None:
        self._entries = entries
        self._budget = budget
        self._held = 0
        self._cached: OrderedDict[tuple[str, ...], _Cached] = OrderedDict()

    @property
    def held(self) -> int:
        """The bytes the entries weigh together."""
        return self._held

    def ids(self, subjects: tuple[str, ...]) -> tuple[str, ...] | None:
        """The ids whose stamps decide whether *subjects*' entry still holds; ``None`` when none is held."""
        found = self._cached.get(subjects)
        return None if found is None else found.ids

    def get(self, key: RightsKey) -> Resolution | None:
        """The resolution held under exactly *key*; an entry held under another key for its subjects is dropped."""
        found = self._cached.get(key.subjects)
        if found is None:
            return None
        if found.key != key:
            self._drop(key.subjects)
            return None
        self._cached.move_to_end(key.subjects)
        return found.resolution

    def put(self, key: RightsKey, ids: Iterable[str], resolution: Resolution) -> None:
        """Remember *resolution* under *key*, keyed for revalidation on the stamps of *ids*."""
        self._drop(key.subjects)
        entry = _Cached(tuple(ids), key, resolution, weight(resolution))
        self._cached[key.subjects] = entry
        self._held += entry.weight
        while len(self._cached) > 1 and (len(self._cached) > self._entries or self._held > self._budget):
            self._drop(next(iter(self._cached)))

    def weigh_again(self, subjects: tuple[str, ...]) -> None:
        """Weigh the entry held for *subjects* again, after its resolution remembered another join."""
        found = self._cached.get(subjects)
        if found is None:
            return
        entry = found._replace(weight=weight(found.resolution))
        self._cached[subjects] = entry
        self._held += entry.weight - found.weight
        while len(self._cached) > 1 and self._held > self._budget:
            self._drop(next(iter(self._cached)))

    def _drop(self, subjects: tuple[str, ...]) -> None:
        gone = self._cached.pop(subjects, None)
        if gone is not None:
            self._held -= gone.weight


def weight(resolution: Resolution) -> int:
    """A byte estimate of *resolution*: its rights' spans, roots, holes, owner arms and deferred pieces.

    Shared tuples across aliased rungs are counted once, and joins the
    resolution remembers are counted with it. Lazy range-piece caches
    are budgeted directly from the spans and owner arms without forcing
    eager piece compilation on cold cache fills.
    """
    held = 0
    seen: set[int] = set()
    budgeted_ranges: set[tuple[int, int, int, int]] = set()
    for found in (resolution, *resolution.joined()):
        for rights in found.compiled():
            spans_size = _spans_weight(rights.spans, seen)
            held += spans_size
            held += _strings_weight(rights.roots, seen)
            holes_size = _spans_weight(rights.holes, seen)
            held += holes_size
            sealed_size = _spans_weight(rights.sealed, seen)
            held += sealed_size
            held += _spans_weight(rights.widened, seen) + _spans_weight(rights.joined, seen)
            arms_id = id(rights.owner_arms)
            if arms_id not in seen:
                seen.add(arms_id)
                held += _TUPLE_BASE + len(rights.owner_arms) * _PTR_SIZE
                for arm in rights.owner_arms:
                    held += _STR_BASE + len(arm.owner) + _strings_weight(arm.prefixes, seen)
            key = (id(rights.spans), arms_id, id(rights.holes), id(rights.sealed))
            if key not in budgeted_ranges:
                budgeted_ranges.add(key)
                # Budget the piece tuples ranges() will hold when materialized.
                raw_spans = len(rights.spans) * _SPAN_ESTIMATE
                held += (
                    raw_spans * (1 + len(rights.owner_arms)) + (len(rights.holes) + len(rights.sealed)) * _SPAN_ESTIMATE
                )
    return held


async def resolve_authority(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    authority: Authority,
    cache: RightsCache | None,
    *,
    keeps_folders: bool = False,
    keeps_homes: bool = False,
    keeps_tools: bool = False,
) -> Resolution | ResultError:
    """*authority*'s rights, from the cache or from the rows; a refusal when the walk breaks its bound.

    With *keeps_folders*, the storage keeps session folders: every
    authority but the system's is sealed out of ``/tmp`` before its
    compile is cached, and an authority that carries a session's folder
    is then joined with that one folder, in memory.

    With *keeps_homes*, the storage keeps homes: the compile of a named
    authority holds, for each of its subjects, ``read_write`` at that
    subject's home beneath ``/home``, a row made from the subjects alone
    and stored nowhere, so it costs no statement and the cache's key
    still says what the compile holds. A set of subjects holds each
    member's home in that member's rights, and the meet across members
    then holds beneath a home only what every member holds there.

    With *keeps_tools*, the storage keeps tools: every authority but the
    system's holds nothing above ``read`` at or beneath ``/bin`` and the
    storage's own ``/mcp``, sealed before its compile is cached, whatever
    its rows give. No connected server is held by that: the kernel keeps
    and asks the rights of its ``/mcp`` at ``/.vfs/mcp``, where the
    ordinary rules decide.

    A held entry is revalidated by its own ids' stamps and the relabel
    marks in one statement, reading one consistent snapshot. On a miss
    each subject's groups are its rows of ``vfs_principal_closure``, read
    in one statement whatever the nesting and never pooled: a member's
    groups are that member's own, and the meet across members runs after
    each member's union is finished. The rows are trusted, except that a
    membership they lack sends the call to a walk over the memberships,
    as a budget too tight for the one statement does. The walk alone holds
    the depth bound and refuses past it. Only the rows naming the
    subjects and their groups are read — the everyone rows live on the
    entry rows — plus the root posture row, which the anonymous refusal
    judges, and the posture rows still being relabelled, which compile
    as covers and holes until they settle. Anonymous holds the posture
    alone, so its key reads the everyone principal's stamp too. The
    mount revision is read first and last, and a compile the two reads
    disagree over is answered but not remembered: an admin write landed
    between its statements, and the next call reads settled state.
    *cache* is ``None`` for a resolution made inside an admin write: its
    transaction may yet roll back, and a compile keyed on stamps that
    never committed would serve rights that never held.
    """
    if authority.is_system:
        return Resolution.everything()
    found = await _sealed_resolution(
        session,
        tables,
        profile,
        membership_budget,
        authority,
        cache,
        keeps_folders=keeps_folders,
        homes=keeps_homes,
        tools=keeps_tools,
    )
    folder = authority.session_folder
    if isinstance(found, ResultError) or not keeps_folders or folder is None:
        return found
    remembered = found.remembers(folder)
    joined = found.through(folder)
    if cache is not None and not remembered:
        cache.weigh_again(authority.subject_names)
    return joined


async def _sealed_resolution(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    authority: Authority,
    cache: RightsCache | None,
    *,
    keeps_folders: bool,
    homes: bool,
    tools: bool,
) -> Resolution | ResultError:
    """A named or anonymous *authority*'s rights, with each subject's home where *homes*, sealed out of ``/tmp``.

    Where *tools*, every rung above ``read`` is sealed out of the two heads a tool's entry stands beneath.
    """
    subjects = authority.subject_names
    known = cache.ids(subjects) if cache is not None else None
    if cache is not None and known is not None:
        stamp, marks = await _revalidate(session, tables, profile, membership_budget, known)
        cached = cache.get(RightsKey(subjects, stamp, marks))
        if cached is not None:
            return cached
    stored = False
    if authority.is_anonymous:
        opened = await read_revision(session, tables)
        walked: dict[str, frozenset[str]] | ResultError = {sub: frozenset() for sub in subjects}
    elif len(subjects) * 3 + 4 <= membership_budget:
        opened, walked, stored = await _opened_and_closures(session, tables, profile, membership_budget, subjects)
    else:
        opened = await read_revision(session, tables)
        walked = await _closures(session, tables, profile, membership_budget, subjects)
    if isinstance(walked, ResultError):
        return walked
    await seam("rights:after-open")
    closures = walked
    ids = sorted({*subjects, *(group for groups in closures.values() for group in groups)})
    stamped = [*ids, EVERYONE_NAME] if authority.is_anonymous else ids
    if len(stamped) + len(ids) + 6 <= membership_budget:
        stamp, marks, rows, closed = await _fetch_cold_rights(
            session, tables, stamped, grant_ids=ids, include_closed=cache is not None
        )
    else:
        stamp, marks = await _revalidate(session, tables, profile, membership_budget, stamped)
        rows = await _grant_rows(session, tables, profile, membership_budget, ids)
        closed = await read_revision(session, tables) if cache is not None else opened
    postures = await inflight_postures(session, tables, profile, membership_budget, marks)
    rows += [GrantRow(EVERYONE_NAME, prefix, level) for prefix, level in postures.items()]
    if homes and not authority.is_anonymous:
        rows += [GrantRow(subject, home_path(subject), "read_write") for subject in subjects]
    pending = [mark.path for mark in marks]
    # One caller whose groups are its closure rows: the only kind a statement can read the grants of itself.
    subject = subjects[0] if stored and len(subjects) == 1 else None
    resolution = Resolution.compile(
        closures, rows, owner_floor=not authority.is_anonymous, pending=pending, subject=subject
    )
    if homes and subject is not None:
        resolution = resolution.unstored_at(home_path(subject))
    if keeps_folders:
        resolution = resolution.sealed_at(TMP_ROOT)
    if tools:
        resolution = resolution.sealed_above("read", TOOL_HEADS)
    if cache is not None and closed == opened:
        cache.put(RightsKey(subjects, stamp, marks), stamped, resolution)
    return resolution


def unauthenticated_at(authority: Authority, postures: PostureRows, path: str, rung: Rung) -> ResultError | None:
    """``unauthenticated`` when an anonymous call needs *rung* at *path* and the posture rows give everyone less.

    Judged at the addressed path: the deepest posture row on its chain,
    read from the posture rows (*postures* holds the chain's) and never
    from a stored label, which lags while a relabel runs. A named caller
    is never refused here; its rows decide.
    """
    if not authority.is_anonymous or label_of(postures, path) >= LEVEL_RANK[rung]:
        return None
    return classified(ErrorKind.unauthenticated, Path._brand(path))


def rung_at(authority: Authority, resolution: Resolution, postures: PostureRows, path: Path) -> Rung:
    """The highest rung *authority* holds at *path* from its compiled *resolution* and the chain's *postures*.

    Path-only judgement matching :func:`grant_refusal`: a stored row's
    owner, stale stored label, and visible descendants give nothing here.
    The system actor holds ``read_write`` everywhere; every other caller
    holds the highest grantable rung whose compiled rights reach *path* at
    the deepest posture at or above it, or ``none``. Inside a sealed
    region, :meth:`Rights.reaches` ignores the everyone level, so a caller
    with no name holds ``none`` there whatever posture stands.
    """
    if authority.is_system:
        return "read_write"
    key = str(path)
    everyone = label_of(postures, key)
    for level in reversed(GRANTABLE_LEVELS):
        if authority.is_anonymous and everyone < LEVEL_RANK[level]:
            continue
        if resolution.at(level).reaches(key, everyone):
            return level
    return "none"


async def unauthenticated_refusals(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    authority: Authority,
    paths: Iterable[str],
    rung: Rung,
) -> list[ResultError]:
    """The anonymous refusals for a read addressing *paths* at *rung* — one chunked read of the posture rows.

    The two pure steps around the read, :func:`posture_chain` and
    :func:`posture_refusals`, run here inline with no deadline; a caller
    that judges a large set runs them off the loop under a wall instead.
    """
    wanted = list(dict.fromkeys(paths))
    if not authority.is_anonymous or not wanted:
        return []
    chunks = posture_chain(wanted, membership_budget, deadline=Deadline.never())
    assert chunks is not None
    postures = await posture_rows_for_chunks(session, tables, profile, chunks, deadline=Deadline.never())
    assert postures is not None
    refusals = posture_refusals(authority, postures, wanted, rung, deadline=Deadline.never())
    assert refusals is not None
    return refusals


def posture_chain(paths: Sequence[str], membership_budget: int, *, deadline: Deadline) -> list[list[str]] | None:
    """Every judged path's ancestor chain, deduplicated, sorted and chunked; ``None`` past *deadline*.

    The posture read's input, built whole before any statement so the
    read in the session only issues the chunks as given. The deadline is
    read between chunks of paths; a walk it stopped short answers ``None``.
    """
    chain: set[str] = set()
    reached = 0
    for chunk in deadline.chunks(paths):
        for path in chunk:
            chain.update(ancestors_and_self(path))
        reached += len(chunk)
    if reached < len(paths):
        return None
    return [list(chunk) for chunk in chunked(sorted(chain), membership_budget)]


def posture_refusals(
    authority: Authority, postures: PostureRows, paths: Sequence[str], rung: Rung, *, deadline: Deadline
) -> list[ResultError] | None:
    """The anonymous refusals among *paths* under the chain's *postures*, in order; ``None`` past *deadline*.

    The rule is :func:`unauthenticated_at`'s, path by path, the deadline
    read between chunks of paths; a walk it stopped short answers ``None``.
    """
    refusals: list[ResultError] = []
    reached = 0
    for chunk in deadline.chunks(paths):
        for path in chunk:
            refusal = unauthenticated_at(authority, postures, path, rung)
            if refusal is not None:
                refusals.append(refusal)
        reached += len(chunk)
    if reached < len(paths):
        return None
    return refusals


def posture_wall_refusal() -> ResultError:
    """The one record of an anonymous posture gate that reached its wall: the call refused whole."""
    return classified(ErrorKind.unauthenticated, detail=POSTURE_WALL_DETAIL)


# ---------------------------------------------------------------------------
# Compilation
# ---------------------------------------------------------------------------


def visibility_clauses(
    entry: FromClause, rights: Rights, profile: DialectProfile, parameter_budget: int
) -> list[Clause] | None:
    """*rights* as OR-clauses on *entry*, each inside the budgets; ``None`` when every row passes.

    An empty list means no row passes. Clauses are disjunctive: a row is
    admitted when any clause admits it, so a caller runs once per clause
    and merges. Each clause spends at most half the membership budget,
    leaving the rest for the statement's own id list.
    """
    if rights.whole:
        return None
    bind_cap = max(1, membership_budget(profile, parameter_budget) // 2)
    count_cap = arm_budget(profile, parameter_budget, 1)
    units = _units(entry, rights, bind_cap)
    clauses: list[Clause] = []
    pending: list[Clause] = []
    spend = 0
    for unit in units:
        if pending and (spend + unit.binds > bind_cap or len(pending) >= count_cap):
            clauses.append(Clause(or_(*(p.predicate for p in pending)), spend))
            pending, spend = [], 0
        pending.append(unit)
        spend += unit.binds
    if pending:
        clauses.append(Clause(or_(*(p.predicate for p in pending)), spend))
    return clauses


# ---------------------------------------------------------------------------
# The read view
# ---------------------------------------------------------------------------


def judged_columns(entry: Table) -> list[Column[Any]]:
    """The columns a row the descent ladder judges carries: its path, kind and tombstone, and the rights fields."""
    return [entry.c.path, entry.c.kind, entry.c.deleted_at, *(entry.c[field] for field in sorted(RIGHTS_FIELDS))]


class Visibility:
    """What one read call may see: its rights at the verb's rung, the road beneath them, and their pushdown.

    *need* is the rung the verb's statements fetch at — ``list`` for the
    listing verbs, ``read`` for the ones that carry bodies — and
    :attr:`rights` is that compile. :meth:`holds` is the authority on
    each row (it needs the row's ``path``, ``owner_id`` and
    ``everyone_level`` — :data:`RIGHTS_FIELDS`): a row the caller
    :meth:`shows` is named, one it :meth:`reads` is shown whole, and
    :meth:`admits` answers the rung it holds. :meth:`road` names the
    hidden directories that lead to a row the caller may name; it runs
    at the ``list`` compile and is never derived for anonymous. *owner*
    is the named caller whose own deleted rows a refused lookup reaches.
    """

    def __init__(
        self,
        resolution: Resolution,
        need: Rung,
        tables: VFSTables,
        profile: DialectProfile,
        membership_budget: int,
        parameter_budget: int,
        *,
        road: bool = True,
        owner: str | None = None,
    ) -> None:
        self.resolution = resolution
        self.owner = owner
        self.need: Rung = need
        self.rights = resolution.at(need)
        self._listing = resolution.at("list")
        self._tables = tables
        self._profile = profile
        self._membership_budget = membership_budget
        self._parameter_budget = parameter_budget
        self._road = road
        self._root_exists: dict[bool, dict[str, bool]] = {}
        self._row_predicates: dict[bool, tuple[ColumnElement[bool], int]] = {}
        self._clauses: dict[Table, list[Clause] | None] = {}
        self._grants_read: list[GrantsRead | None] = []

    @property
    def derives_road(self) -> bool:
        """Whether this view names hidden directories on the road to a nameable row — never for anonymous."""
        return self._road

    @property
    def grants_read(self) -> GrantsRead | None:
        """What this view's statements read the caller's grants with, or ``None`` where they are sent its pieces.

        A statement reads the grants itself where the engine holds
        them as a range of paths, the one whose range source is
        ``unnest``: there the pieces a statement is sent cross a network
        and a read of the grants does not. Elsewhere nothing crosses a
        network, and a statement sent its pieces does less work on every
        candidate than one that reads them. It reads for one named
        caller whose groups are its closure rows
        (:attr:`Resolution.subject`) and whose own open ranges number
        more than :data:`SENT_RANGES`. The
        final rights must be the rows' covers but for a few pieces: what
        a relabel in flight widens, the sealed region and a session's
        folder inside it, each within what one statement spells inline.
        Every other caller is sent its pieces, as a caller of few grants
        always is. The verb's statements share one snapshot with the
        resolution that chose, so the choice opens no window.
        """
        if not self._grants_read:
            self._grants_read.append(self._reading())
        return self._grants_read[0]

    def listing_read(self, directory: str) -> GrantsRead | None:
        """What a listing of *directory* settles its roads with in the statement that reads the children, or ``None``.

        One named caller who owns by the plain rule, on an engine whose
        statements read the grants, however few it holds: a road check
        sent the caller's grant roots is two to four more statements.
        ``None`` where the caller derives no road, where its grants
        cover the directory and everything beneath it, and for every
        other caller: the listing then asks :meth:`road`.
        """
        listing, subject = self._listing, self.resolution.subject
        if subject is None or not self._road or self._profile.range_source != "unnest":
            return None
        if listing.whole or listing.owner_arms != (OwnerArm(subject, (ROOT,)),) or listing.covers_subtree(directory):
            return None
        tables = self._tables
        return GrantsRead(tables.grants, tables.principal_closure, subject, GRANTABLE_LEVELS)

    async def road_among(self, session: AsyncSession, verdicts: Mapping[str, bool | None]) -> set[str]:
        """The hidden directories of *verdicts* that are on the road, each with the verdict its statement gave it.

        A verdict stands where the rows alone decide the road
        (:meth:`~vfs.storage.grants.Rights.judged_by_rows`). A directory
        the statement did not judge, or one the rows do not decide,
        is asked of :meth:`road`.
        """
        decided = self._listing.judged_by_rows(path for path, verdict in verdicts.items() if verdict is not None)
        found = {path for path in decided if verdicts[path]}
        rest = [path for path in verdicts if path not in decided]
        return found | await self.road(session, rest) if rest else found

    def admits(self, mapping: Mapping[Any, Any]) -> Rung:
        """The highest rung the caller holds on the row — ``none`` when it may not even name it."""
        for rights in self.resolution.compiled():
            if rights.admits(mapping["path"], mapping["owner_id"], mapping["everyone_level"]):
                return rights.level
        return "none"

    def holds(self, mapping: Mapping[Any, Any], rung: Rung) -> bool:
        """Whether the caller holds *rung* on the row — one compile's verdict."""
        return self.resolution.at(rung).admits(mapping["path"], mapping["owner_id"], mapping["everyone_level"])

    def shows(self, mapping: Mapping[Any, Any]) -> bool:
        """Whether the row may be named: its path and kind shown."""
        return self.holds(mapping, "list")

    def reads(self, mapping: Mapping[Any, Any]) -> bool:
        """Whether the row may be shown whole: every field, its body included."""
        return self.holds(mapping, "read")

    async def hint(self, session: AsyncSession, errors: Sequence[ResultError]) -> list[ResultError]:
        """*errors*, each ``not_found`` at a path where the caller may list a deleted row carrying the hint."""
        entry, profile, budget = self._tables.entry, self._profile, self._membership_budget
        return await hinted(session, entry, errors, profile, budget, admits=self.shows, owner=self.owner)

    async def prepare(self, session: AsyncSession) -> None:
        """Issue the dialect's range-join settings in *session*'s transaction, before the first read."""
        for statement in self._profile.range_settings:
            await session.execute(text(statement))

    def clauses(self, entry: Table | None = None) -> list[Clause] | None:
        """This view's predicate on *entry* (the entries table by default), at the view's rung, built once per table."""
        target = self._tables.entry if entry is None else entry
        if target not in self._clauses:
            self._clauses[target] = visibility_clauses(target, self.rights, self._profile, self._parameter_budget)
        return self._clauses[target]

    def entries(self, scope: str | None = None) -> Subquery | CTE | None:
        """The admitted entries as a derived table of ``entry_id``, one statement for any rights.

        ``None`` where every row passes, where the dialect declares no
        range source, or where the caller holds no pieces of its own and
        the everyone level alone decides — the caller then takes
        :meth:`clauses`, which is one term there. *scope* narrows every
        branch to that path's strict descendants.
        """
        if self.rights.whole or self._profile.range_source is None or self.rights.empty:
            return None
        entry, rights, read = self._tables.entry, self.rights, self.grants_read
        if read is not None:
            return visible_entries_through(entry, read, rights.hole_pieces(), rights.need, self._profile, scope)
        return visible_entries(entry, rights.ranges(), rights.need, self._profile, scope)

    def narrow(self, stmt: Select[Any], scope: str | None = None) -> list[Select[Any]]:
        """*stmt*, which reads the entries table, as the statements that fetch only admitted rows.

        One statement joined to :meth:`entries` where the dialect can;
        otherwise one per clause, to be merged; ``[stmt]`` when every row
        passes. Fetched rows still pass :meth:`holds` at the view's rung.
        """
        visible = self.entries(scope)
        if visible is not None:
            return [stmt.join(visible, visible.c.entry_id == self._tables.entry.c.entry_id)]
        clauses = self.clauses()
        return [stmt] if clauses is None else [stmt.where(clause.predicate) for clause in clauses]

    def naming(self, entry: FromClause) -> list[ColumnElement[bool]]:
        """The tests, one a statement, that admit a row of *entry* the caller may name: this view's ``list`` compile."""
        clauses = visibility_clauses(entry, self._listing, self._profile, self._parameter_budget)
        return [true()] if clauses is None else [clause.predicate for clause in clauses]

    def _row_filter(self, *, fold_road: bool) -> tuple[ColumnElement[bool], int]:
        """Cached ``(predicate, binds)`` for :meth:`row_visible`, built once per view and *fold_road* flag."""
        cached = self._row_predicates.get(fold_road)
        if cached is None:
            cached = row_visible(
                self._tables.entry,
                self.rights.span_pieces(),
                self.rights.owner_road_pieces(),
                self.rights.hole_pieces(),
                self.rights.need,
                self._profile,
                include_directories=fold_road,
                read=self.grants_read,
            )
            self._row_predicates[fold_road] = cached
        return cached

    def _reading(self) -> GrantsRead | None:
        """:attr:`grants_read`, computed: the caller, the levels at or above the rung, and the restated pieces."""
        rights, subject = self.rights, self.resolution.subject
        if subject is None or self._profile.range_source != "unnest" or rights.whole:
            return None
        if rights.owner_arms != (OwnerArm(subject, (ROOT,)),) or len(rights.span_pieces().opens) <= SENT_RANGES:
            return None
        if subtract(rights.joined, rights.sealed):
            return None
        widened, sealed, joined = pieces(rights.widened), pieces(rights.sealed), pieces(rights.joined)
        if max(len(widened.opens), len(sealed.opens), len(joined.opens)) > INLINE_OPENS:
            return None
        levels = tuple(level for level in GRANTABLE_LEVELS if LEVEL_RANK[level] >= rights.need)
        tables = self._tables
        return GrantsRead(tables.grants, tables.principal_closure, subject, levels, widened, sealed, joined)

    def row_predicate(self, *, include_directories: bool = False) -> tuple[ColumnElement[bool], int] | None:
        """Single-statement ``(predicate, binds)`` for row filtering, or ``None`` for whole views/generic floor."""
        if self.rights.whole:
            return None
        if self._profile.range_source is not None or self.rights.empty:
            return self._row_filter(fold_road=include_directories and self._road)
        return None

    def filter_binds(self, *, include_directories: bool = False) -> int:
        """Maximum bind parameters :meth:`filter_rows` adds to any single statement."""
        if self.rights.whole:
            return 0
        if self._profile.range_source is not None or self.rights.empty:
            return self._row_filter(fold_road=include_directories and self._road)[1]
        clauses = self.clauses()
        assert clauses is not None
        return max((clause.binds for clause in clauses), default=0)

    def filter_rows(self, stmt: Select[Any], *, include_directories: bool = False) -> tuple[list[Select[Any]], bool]:
        """*stmt*, already selective on entries, filtered by a row predicate without materializing ``visible_entries``.

        Returns ``(statements, road_folded)``: when *include_directories* is
        true and the caller derives a road, the predicate admits hidden
        directories in the same query so callers need no separate road probe.
        On dialects without a range source (and non-empty grants), falls back
        to the clause fan with ``road_folded=False``.
        """
        if self.rights.whole:
            return [stmt], True
        if self._profile.range_source is not None or self.rights.empty:
            fold_road = include_directories and self._road
            predicate, _ = self._row_filter(fold_road=fold_road)
            return [stmt.where(predicate)], fold_road
        clauses = self.clauses()
        assert clauses is not None
        return [stmt.where(clause.predicate) for clause in clauses], False

    async def road(self, session: AsyncSession, candidates: Iterable[str], *, trashed: bool = False) -> set[str]:
        """The *candidates* (directory paths) a row the caller may name lies beneath; the root always.

        Three sources, each at the ``list`` compile: every existing root
        prefix is named, so its ancestors are on the road; a member's
        owned rows are named wherever its owner arm reaches, so a
        candidate holding one is too; and a candidate holding a row
        everyone may name is on the road to it. Live rows lead the way,
        or the tombstoned ones under the trash view (*trashed*). An
        anonymous caller derives no road: only the root.
        """
        wanted = set(candidates)
        found = wanted & {ROOT}
        wanted -= found
        if not wanted or not self._road:
            return found
        entry, budget, listing = self._tables.entry, self._membership_budget, self._listing
        found |= await self._road_from_roots(session, wanted, trashed=trashed)
        rest = wanted - found
        for owner, held in listing.owner_road_pieces():
            if not rest:
                break
            owned = await _owned_beneath(session, entry, self._profile, budget, owner, held, rest, trashed=trashed)
            found |= owned
            rest -= owned
        if rest:
            found |= await _open_beneath(session, entry, self._profile, budget, listing, rest, trashed=trashed)
        return found

    async def seen_kinds(self, session: AsyncSession, rows: Mapping[str, RowMapping]) -> dict[str, str]:
        """``path → kind`` over the live rows this view names: shown ones, road directories, the root.

        The descent ladder classifies against this map, so a hidden
        ancestor reads exactly as a missing one, and a tombstoned
        ancestor as an absent one.
        """
        live = {path: row for path, row in rows.items() if row["deleted_at"] is None}
        visible = {path: row["kind"] for path, row in live.items() if self.shows(row)}
        visible[ROOT] = "directory"
        if self._road:
            for path in list(visible):
                cur = path
                sep = cur.rfind("/")
                while sep > 0:
                    cur = cur[:sep]
                    if cur in visible:
                        break
                    if cur in live and live[cur]["kind"] == "directory":
                        visible[cur] = "directory"
                    sep = cur.rfind("/")
        hidden = [path for path, row in live.items() if path not in visible and row["kind"] == "directory"]
        if hidden:
            for path in await self.road(session, hidden):
                visible[path] = "directory"
        return visible

    async def _road_from_roots(self, session: AsyncSession, candidates: set[str], *, trashed: bool) -> set[str]:
        """The *candidates* strictly above an existing grant root on the requested side.

        Grant roots are bisected per candidate so candidates with no grant
        roots beneath them issue no read; when many unprobed roots lie under
        a candidate, one root per candidate is probed first and remaining
        roots are only queried if the first probe missed a dangling grant.
        """
        sorted_roots = self._listing.sorted_roots()
        if not sorted_roots:
            return set()
        cache = self._root_exists.setdefault(trashed, {})
        found: set[str] = set()
        pending: dict[str, list[str]] = {}
        for candidate in candidates:
            lo = bisect_left(sorted_roots, candidate + "/")
            hi = bisect_left(sorted_roots, candidate + "0")
            if lo == hi:
                continue
            unprobed: list[str] = []
            hit = False
            for root in sorted_roots[lo:hi]:
                known = cache.get(root)
                if known is True:
                    hit = True
                    break
                if known is None:
                    unprobed.append(root)
            if hit:
                found.add(candidate)
            elif unprobed:
                pending[candidate] = unprobed
        if not pending:
            return found

        entry, budget = self._tables.entry, self._membership_budget
        side: Literal["live", "newest_deleted"] = "newest_deleted" if trashed else "live"
        all_unprobed = {root for roots in pending.values() for root in roots}
        if len(all_unprobed) <= _ROOTS_PROBED_WHOLE:
            probe: set[str] = all_unprobed
        else:
            probe = set()
            # Process deeper candidates first so one root satisfies every ancestor candidate.
            for candidate in sorted(pending, key=len, reverse=True):
                roots = pending[candidate]
                if not any(root in probe for root in roots):
                    probe.add(roots[0])

        present = set(await rows_by_path(session, entry, probe, [entry.c.path], self._profile, budget, side=side))
        for root in probe:
            cache[root] = root in present
        for root in present:
            found.update(ancestor for ancestor in ancestors_and_self(root)[1:] if ancestor in candidates)

        if len(all_unprobed) > _ROOTS_PROBED_WHOLE:
            fallback = {
                root
                for candidate, roots in pending.items()
                if candidate not in found
                for root in roots
                if root not in cache
            }
            if fallback:
                extra = set(
                    await rows_by_path(session, entry, fallback, [entry.c.path], self._profile, budget, side=side)
                )
                for root in fallback:
                    cache[root] = root in extra
                for root in extra:
                    found.update(ancestor for ancestor in ancestors_and_self(root)[1:] if ancestor in candidates)
        return found


def deleted_shown(
    row: FromClause, profile: DialectProfile, view: Visibility | None, *, include_meta: bool
) -> list[ColumnElement[bool]]:
    """The tests, one a statement, of a deleted *row* the trash names to this caller: the newest at its path.

    Each spends at most half the membership budget and :data:`DELETED_TEST_BINDS` more.
    """
    sided = liveness_filters(row, profile, include_meta=include_meta, trashed=True)
    return [and_(named, *sided) for named in ([true()] if view is None else view.naming(row))]


async def trash_roads(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    candidates: set[str],
    view: Visibility | None,
) -> set[str]:
    """The *candidates*, stored paths, that a deleted row the trash names to this caller lies beneath.

    Such a path is a directory of the trash, shown as a bare name, whether
    or not a directory was deleted there, and to every caller alike, the
    system and anonymous among them. One above deleted rows the caller may
    not name is none, so it answers as an absent path does. The read is
    held to the deleted rows' path index: statistics taken while nothing
    was deleted count none in either index of them, and SQLite then
    walked every deleted row of the mount.
    """
    per_chunk = max(1, membership_budget // 2 - DELETED_TEST_BINDS)
    tests = deleted_shown(entry, profile, view, include_meta=False)
    return await _beneath(session, entry, profile, per_chunk, entry, tests, candidates, index=TRASHED_PATH_INDEX)


# ---------------------------------------------------------------------------
# The write gate
# ---------------------------------------------------------------------------


def denied(path: Path, *, target: Path | None = None) -> ResultError:
    """The ``permission_denied`` refusal for a path the caller can see but may not act on."""
    return classified(ErrorKind.permission_denied, path, target=target)


class WriteGate:
    """The point checks a mutation passes before its first write statement.

    One batched fetch of the targets and their ancestors, decided in app
    code: a batch of any size is one resolver call and a handful of
    chunked reads, never a statement per path. Any refusal fails the
    batch whole. The kinds keep hidden and missing indistinguishable: a
    target or ancestor the caller cannot name answers ``not_found``
    exactly as an absent one does, and a creation is judged by coverage
    alone, never by what occupies the name. *needs* is the verb's entry
    in the table: every leg that passes a row it has seen compares the
    rung the caller holds on it with the leg's slot.
    """

    def __init__(
        self,
        resolution: Resolution,
        needs: Needs,
        tables: VFSTables,
        profile: DialectProfile,
        membership_budget: int,
        parameter_budget: int,
        *,
        authority: Authority,
    ) -> None:
        self.resolution = resolution
        self.needs = needs
        self.authority = authority
        self._tables = tables
        self._profile = profile
        self._membership_budget = membership_budget
        self._parameter_budget = parameter_budget
        owner = None if authority.is_system else authority.owner_subject
        road = not authority.is_anonymous
        self.view = Visibility(
            resolution, "list", tables, profile, membership_budget, parameter_budget, road=road, owner=owner
        )
        # Rows the target checks fetched, so a subtree check skips known files.
        self._known: dict[str, RowMapping] = {}

    @property
    def whole(self) -> bool:
        return self.resolution.whole

    async def targets(
        self, session: AsyncSession, targets: Sequence[Path], mode: GateMode, *, parents: bool = False
    ) -> list[ResultError]:
        """Refusals for *targets* under *mode*; empty when every target may proceed."""
        if self.whole or not targets:
            return []
        entry, tables, profile, budget = self._tables.entry, self._tables, self._profile, self._membership_budget
        prefixes = targets_with_ancestors(targets)
        rows = await rows_by_path(session, entry, prefixes, judged_columns(entry), profile, budget, side="live")
        self._known.update(rows)
        seen = await self.view.seen_kinds(session, rows)
        # A change at a path with no live row is judged on the deleted row the caller reaches there.
        bare = [str(target) for target in targets if str(target) not in rows] if mode == "modify" else []
        unseen: dict[str, RowMapping] = {}
        reach = partial(reached_deleted, admits=self.view.shows, owner=self.view.owner, hidden=unseen)
        judged = await reach(session, entry, bare, judged_columns(entry), profile, budget)
        # A hidden directory is on the road when a deleted row the caller names lies beneath it.
        hidden = [p for p, r in rows.items() if r["kind"] == "directory" and p not in seen]
        hidden += [p for p, r in unseen.items() if r["kind"] == "directory"]
        for path in await self.view.road(session, hidden, trashed=True) if hidden else ():
            seen[path] = "directory"
        road = {path for path in seen if (path in rows and not self.view.shows(rows[path])) or path in unseen}
        # A creation at an uncovered path has no row to read the level from, and
        # anonymous is judged at the path it addresses: the posture rows decide.
        batch = {str(target) for target in targets}
        creating = mode in ("create", "upsert", "replace")
        minting = self.resolution.at(self._slot(mode)) if creating else None
        needs_create_postures = False
        if minting is not None:
            for target in targets:
                key = str(target)
                if (key not in seen and key not in judged and not minting.covers(key)) or any(
                    (anc := str(ancestor)) not in seen and (parents or anc in batch) and not minting.covers(anc)
                    for ancestor in ancestor_chain(target)
                ):
                    needs_create_postures = True
                    break
        wants_postures = self.authority.is_anonymous or needs_create_postures
        fenced = bool(session.info.get(_FENCED_KEY))
        if wants_postures:
            if needs_create_postures and fenced:
                await watch_postures(session, tables)
            postures = await posture_rows(session, tables, profile, budget, prefixes)
            if needs_create_postures and fenced:
                remember_postures(session, prefixes, postures)
        else:
            postures = {}
        errors: list[ResultError] = []
        for target in dict.fromkeys(targets):
            refusal = self._decide(target, rows, seen, judged, road, postures, batch, mode, parents=parents)
            if refusal is not None:
                errors.append(refusal)
        return await self.view.hint(session, errors) if errors else errors

    async def anonymous(self, session: AsyncSession, targets: Sequence[Path]) -> list[ResultError]:
        """The anonymous refusals for *targets* at the verb's primary rung — for a verb with a ladder of its own."""
        tables, profile, budget = self._tables, self._profile, self._membership_budget
        paths = [str(target) for target in targets]
        return await unauthenticated_refusals(
            session, tables, profile, budget, self.authority, paths, self.needs.primary
        )

    async def named(self, session: AsyncSession, targets: Sequence[Path]) -> set[str]:
        """The *targets* the caller may name — a row it holds ``list`` on, or a road directory — with no ladder.

        One point fetch of the targets alone: an ancestor's name never
        surfaces, so a target the caller cannot name answers exactly as
        an absent one wherever this set is consulted.
        """
        entry, profile, budget = self._tables.entry, self._profile, self._membership_budget
        wanted = {str(target) for target in targets}
        if self.whole:
            return wanted
        live = await rows_by_path(session, entry, wanted, judged_columns(entry), profile, budget, side="live")
        found = {path for path, row in live.items() if self.view.shows(row)}
        doors = [path for path, row in live.items() if path not in found and row["kind"] == "directory"]
        if doors:
            found |= await self.view.road(session, doors)
        return found

    async def subtrees(
        self,
        session: AsyncSession,
        roots: Sequence[Path],
        rung: Rung,
        *,
        trash_root_id: str | None = None,
    ) -> list[ResultError]:
        """``permission_denied`` for each root with a row beneath it this authority does not hold *rung* on.

        Scopes to live rows when *trash_root_id* is ``None``, or to the trashed delete set carrying
        *trash_root_id*. A root the caller's own pieces cover whole passes without a read; otherwise
        the rows beneath it that everyone does not hold at *rung* are read in pages — one seek of
        the composite index, empty under an open posture — and each is checked, stopping at the
        first refusal. Inside a hole the label decides nothing, so the rows there the label would
        have passed are paged too, a chunk of the hole's pieces at a time.
        """
        rights = self.resolution.at(rung)
        errors: list[ResultError] = []
        entry = self._tables.entry
        if trash_root_id is None:
            extra: list[ColumnElement[bool]] = [tombstone_side(entry, trashed=False)]
        else:
            extra = [entry.c.trash_root_id == trash_root_id, tombstone_side(entry, trashed=True)]
        per_chunk = arm_budget(self._profile, self._parameter_budget, 2)
        unlabelled = [entry.c.everyone_level < rights.need]
        unlabelled += [
            and_(entry.c.everyone_level >= rights.need, or_(*(unit.predicate for unit in chunk)))
            for chunk in chunked(_piece_units(entry.c.path, rights.hole_pieces()), per_chunk)
        ]
        for root in dict.fromkeys(roots):
            known = None if trash_root_id is not None else self._known.get(str(root))
            covered = rights.whole or rights.covers_subtree(str(root))
            if covered or (known is not None and known["kind"] != "directory"):
                continue
            for filtered in unlabelled:
                if await self._refused_beneath(session, root, rights, filtered, extra):
                    errors.append(denied(root))
                    break
        return errors

    async def _refused_beneath(
        self,
        session: AsyncSession,
        root: Path,
        rights: Rights,
        filtered: ColumnElement[bool],
        extra: Sequence[ColumnElement[bool]] = (),
    ) -> bool:
        """Whether a row under *root* passing *filtered* and *extra*, read in pages, fails *rights*."""
        entry = self._tables.entry
        last_path = str(root)
        last_id: int | None = None
        while True:
            cursor = (
                entry.c.path > last_path
                if last_id is None
                else and_(entry.c.path >= last_path, or_(entry.c.path > last_path, entry.c.id > last_id))
            )
            stmt = (
                select(entry.c.id, *judged_columns(entry))
                .where(descendant_filter(entry, str(root), self._profile), filtered, cursor, *extra)
                .order_by(entry.c.path, entry.c.id)
                .limit(_SUBTREE_PAGE)
            )
            page = (await session.execute(stmt)).mappings().all()
            if any(not rights.admits(row["path"], row["owner_id"], row["everyone_level"]) for row in page):
                return True
            if len(page) < _SUBTREE_PAGE:
                return False
            last_path = page[-1]["path"]
            last_id = page[-1]["id"]

    def row(
        self, named: Path, judged: str, owner_id: str | None, everyone_level: int, rung: Rung
    ) -> ResultError | None:
        """The check for one row the view already names, judged at its own path *judged* and refused as *named*.

        Visible-but-barred is denied; the refusal names *named*, the path
        the caller sent, never the one the row sits at.
        """
        if not self.resolution.at(rung).admits(judged, owner_id, everyone_level):
            return denied(named)
        return None

    async def missing(self, session: AsyncSession, target: Path) -> ResultError:
        """The refusal for a *target* this call cannot act on: hidden reads exactly as absent.

        The descent ladder runs over what the view names — a hidden
        ancestor is a missing one — so the payload names only a prefix
        of the path the caller sent, and never what hides at it; a
        deleted row the caller may list there carries its hint.
        """
        entry, profile, budget = self._tables.entry, self._profile, self._membership_budget
        paths = targets_with_ancestors([target])
        rows = await rows_by_path(session, entry, paths, judged_columns(entry), profile, budget, side="live")
        miss = classify_miss(target, await self.view.seen_kinds(session, rows))
        return (await self.view.hint(session, [miss]))[0]

    def _slot(self, mode: GateMode) -> Rung:
        """The rung this leg needs on a row it has seen: the verb's slot for *mode*."""
        if mode == "read":
            assert self.needs.passing is not None, "a read leg belongs to a verb with a passing slot"
            return self.needs.passing
        if mode == "modify":
            return self.needs.primary
        assert self.needs.create is not None, "a creation belongs to a verb with a create slot"
        return self.needs.create

    def _lowest(self, key: str, rows: Mapping[str, RowMapping], seen: Mapping[str, str], mode: GateMode) -> Rung:
        """The lowest rung the verb can need at *key* — what anonymous is judged against there."""
        if mode == "replace":
            if key in seen and rows[key]["kind"] == "file":
                assert self.needs.replaced is not None
                return self.needs.replaced
            return self._slot(mode)
        if mode == "read" or (mode in ("create", "upsert") and key not in rows):
            return self._slot(mode)
        return self.needs.primary

    def _decide(
        self,
        target: Path,
        rows: Mapping[str, RowMapping],
        seen: Mapping[str, str],
        judged: Mapping[str, RowMapping],
        road: set[str],
        postures: PostureRows,
        batch: set[str],
        mode: GateMode,
        *,
        parents: bool,
    ) -> ResultError | None:
        """One target's verdict; a missing ancestor the batch itself supplies is judged as its own target.

        *rows* are live rows; deleted-only paths are free to creation and judged via *judged* on modify.
        Visible occupied targets use the leg's slot (or ``needs.replaced`` for files in ``replace`` mode).
        """
        key = str(target)
        refusal = unauthenticated_at(self.authority, postures, key, self._lowest(key, rows, seen, mode))
        if refusal is not None:
            return refusal
        creating = mode in ("create", "upsert", "replace")
        minting = self.resolution.at(self._slot(mode)) if creating else None
        for ancestor in ancestor_chain(target):
            if str(ancestor) in seen:
                continue
            minted = minting is not None and (parents or str(ancestor) in batch)
            if minted and minting is not None and minting.reaches(str(ancestor), label_of(postures, str(ancestor))):
                continue
            if minted:
                return unauthenticated_at(self.authority, postures, str(ancestor), self._slot(mode)) or denied(
                    ancestor, target=target
                )
            return classify_miss(target, seen)
        slot = self._slot(mode)
        if key in road:
            # A road directory shows only its name: a leg wanting more may not act on it.
            return None if slot == "list" else denied(target)
        if key in seen:
            if mode == "replace" and rows[key]["kind"] == "file":
                assert self.needs.replaced is not None
                held = self.needs.replaced
            else:
                held = self.needs.primary if mode in ("modify", "upsert") else slot
            return None if self.view.holds(rows[key], held) else denied(target)
        if key in judged:
            return None if self.view.holds(judged[key], VERB_RUNGS["restore"].primary) else denied(target)
        if mode in ("modify", "read"):
            return classify_miss(target, seen)
        assert minting is not None
        if str(target.parent_dir) in road or not minting.reaches(key, label_of(postures, key)):
            return denied(target)
        return None


# ---------------------------------------------------------------------------
# The grant verbs
# ---------------------------------------------------------------------------


async def grant_refusal(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    op: str,
    gate: WriteGate,
    path: Path,
    principal: str | None,
    level: GrantLevel,
    *,
    subtree: bool,
) -> ResultError | None:
    """The shared gate of the grant verbs: a lawful principal and level, and the gate's rung on *path*.

    *path* need not hold a row, so its everyone level comes from the
    posture rows on its chain, as a creation's does; anonymous is judged
    there too. With *subtree* (grant and revoke, whose row reaches every
    path beneath), an everyone row beneath *path* narrower than the rung
    refuses unless the caller's own spans cover it, or no such row could
    add there what the caller lacks (:func:`_hole_beneath`); a posture
    changes labels only down to the next deeper everyone row, so it is
    judged at *path* alone.
    """
    if principal is not None and not _lawful_principal(principal):
        detail = f"{op}: {describe_name(principal)} is not a grantable principal id"
        return classified(ErrorKind.invalid, detail=detail)
    if level not in GRANTABLE_LEVELS and principal is not None:
        lawful = ", ".join(repr(rung) for rung in GRANTABLE_LEVELS)
        return classified(ErrorKind.invalid, detail=f"{op}: level must be one of {lawful}")
    postures = await posture_rows(session, tables, profile, membership_budget, ancestors_and_self(str(path)))
    label = label_of(postures, str(path))
    refusal = unauthenticated_at(gate.authority, postures, str(path), gate.needs.primary)
    if refusal is not None:
        return refusal
    rights = gate.resolution.at(gate.needs.primary)
    if rights.reaches(str(path), label):
        if subtree and await _hole_beneath(session, tables, gate, path, adds=op == "grant"):
            return denied(path)
        return None
    if gate.resolution.at("list").reaches(str(path), label):
        return denied(path)
    return classified(ErrorKind.not_found, path)


async def grant_refusal_for_grant(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    principal: str,
    level: GrantLevel,
) -> ResultError | None:
    """The refusal :func:`grant_refusal` gives ``grant`` of *level* to *principal* on *path* and beneath it."""
    clean_level = cast("GrantLevel", plain(level))
    return await grant_refusal(
        session, tables, profile, membership_budget, "grant", gate, path, plain(principal), clean_level, subtree=True
    )


async def grant_refusal_for_revoke(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    principal: str,
) -> ResultError | None:
    """The refusal :func:`grant_refusal` gives ``revoke`` of *principal*'s row on *path*, judged as ``grant`` is."""
    return await grant_refusal(
        session, tables, profile, membership_budget, "revoke", gate, path, plain(principal), "read", subtree=True
    )


async def grant_refusal_for_posture(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
) -> ResultError | None:
    """The refusal :func:`grant_refusal` gives ``set_posture`` on *path*, which names no principal and no subtree."""
    return await grant_refusal(
        session, tables, profile, membership_budget, "set_posture", gate, path, None, "read_write", subtree=False
    )


async def grant_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    principal: str,
    level: GrantLevel,
    authority: Authority,
    revision: int,
) -> Grants:
    """Write or replace *principal*'s row on *path*, stamped with *revision*; *principal* is stamped too.

    The granting authority must hold ``read_write`` on *path* and
    everywhere beneath it for every subject, so what it grants never
    exceeds its own level anywhere the row reaches. *gate*
    was resolved under the admin lock, which *revision* came from, so
    what it holds is what the committed rows say now. The stamp retires
    every cached compile *principal* is a subject or a group of.
    """
    refusal = await grant_refusal_for_grant(
        session, tables, profile, membership_budget, gate, path=path, principal=principal, level=level
    )
    if refusal is not None:
        return refused("grant", refusal)
    await stamp_principals(session, tables, [principal], revision)
    written = await _upsert_grant(session, tables, path, principal, level, authority, revision, verb="grant")
    return Grants(ops=("grant",), grants=(written,))


async def revoke_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    principal: str,
    authority: Authority,
    revision: int,
) -> Grants:
    """Remove *principal*'s row on *path*, under the same gate as ``grant``; a missing row is a warning.

    A removed row stamps *principal* with *revision*, retiring every
    cached compile it reaches, and appends a history row naming
    *authority* and the level and revision it took away.
    """
    refusal = await grant_refusal_for_revoke(
        session, tables, profile, membership_budget, gate, path=path, principal=principal
    )
    if refusal is not None:
        return refused("revoke", refusal)
    prefix = str(path)
    prior = await prior_grant(session, tables, principal, prefix)
    if prior is None:
        fact = classified(
            ErrorKind.not_found,
            path,
            severity=Severity.warning,
            detail=f"no grant held by {principal}",
            data={"principal_id": principal},
        )
        return Grants(ops=("revoke",), errors=[fact])
    grants = tables.grants
    await session.execute(delete(grants).where(grants.c.principal_id == principal, grants.c.path_prefix == prefix))
    await stamp_principals(session, tables, [principal], revision)
    change = RightsChange(
        verb="revoke",
        path_prefix=prefix,
        principal_id=principal,
        group_id=None,
        level=None,
        previous_level=prior.level,
        previous_revision=prior.revision,
    )
    await record_change(session, tables, change, authority, revision, datetime.now(UTC))
    return Grants(ops=("revoke",), grants=(Grant(principal_id=principal, path_prefix=prefix, level=None),))


async def list_grants(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    authority: Authority,
) -> Grants:
    """The rows on *path* and its ancestors this authority may see.

    Every row when it holds ``read_write`` on *path*; otherwise its own,
    its groups', and the everyone rows. A path it cannot read answers
    ``not_found``, as any hidden path does — a path it holds only
    ``list`` on included. "Read" here is what the everyone level and the
    caller's own pieces reach, not rows: a path reached only through the
    owner floor or as a road directory answers ``not_found`` too.
    """
    grants = tables.grants
    prefixes = [str(p) for p in reversed(ancestors_and_self(str(path)))]
    stmt = select(
        grants.c.principal_id, grants.c.path_prefix, grants.c.level, grants.c.granted_by, grants.c.granted_at
    ).where(membership(grants.c.path_prefix, prefixes, profile))
    rows = (await session.execute(stmt)).mappings().all()
    postures = postures_of(GrantRow(r["principal_id"], r["path_prefix"], r["level"]) for r in rows)
    label = label_of(postures, str(path))
    if (refusal := unauthenticated_at(authority, postures, str(path), gate.needs.primary)) is not None:
        return refused("grants", refusal)
    if not gate.resolution.at(gate.needs.primary).reaches(str(path), label):
        return refused("grants", classified(ErrorKind.not_found, path))
    if not gate.resolution.at("read_write").reaches(str(path), label):
        own = await _own_ids(session, tables, profile, membership_budget, authority)
        rows = [row for row in rows if row["principal_id"] in own]
    ordered = sorted(rows, key=lambda r: (r["path_prefix"], r["principal_id"]))
    return Grants(ops=("grants",), grants=tuple(Grant.model_validate(dict(row)) for row in ordered))


async def set_posture(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    gate: WriteGate,
    *,
    path: Path,
    posture: Posture,
    authority: Authority,
    revision: int,
) -> Grants:
    """Write the everyone row at *path*: the rung everyone holds from here down.

    The deepest everyone row covering a path decides what everyone holds
    there; principal and group rows still widen on top. The row lands
    marked in flight under *revision*, in force for every reader from
    this commit on; the labels beneath it are rewritten afterwards,
    chunk by chunk, by the verb that called this. No named caller's
    compile is retired — the labels and the mark decide — only the
    everyone principal is stamped, for the caller that holds the
    posture alone.
    """
    refusal = await grant_refusal_for_posture(session, tables, profile, membership_budget, gate, path=path)
    if refusal is not None:
        return refused("set_posture", refusal)
    await open_relabel(session, tables, profile, str(path), revision)
    written = await _upsert_grant(
        session, tables, path, EVERYONE_NAME, posture, authority, revision, verb="set_posture"
    )
    return Grants(ops=("set_posture",), grants=(written,))


async def add_member_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    group: str,
    member: str,
    authority: Authority,
) -> Grants:
    """Make *member* a direct member of *group* — the system actor only.

    The revision row is bumped first, so rival membership writes
    serialize behind it and the depth and cycle checks judge settled
    state. A nesting that would be cyclic or deeper than the declared
    bound is refused, never stored. A new row stamps *member*: its
    closure is what changed, and every caller whose closure holds it
    reads its stamp, so nested members are retired through it too.
    """
    if (refusal := membership_refusal("add_member", group, member, authority)) is not None:
        return refused("add_member", refusal)
    revision = await bump_revision(session, tables)
    above = await _walk(session, tables, profile, membership_budget, group, upward=True)
    below = await _walk(session, tables, profile, membership_budget, member, upward=False)
    if member == group or member in above.reached:
        detail = f"adding {member} to {group} would make the group nesting cyclic"
        return refused("add_member", classified(ErrorKind.authority_budget, detail=detail))
    if below.depth + 1 + above.depth > MAX_GROUP_DEPTH:
        detail = f"adding {member} to {group} would nest groups deeper than {MAX_GROUP_DEPTH}"
        return refused("add_member", classified(ErrorKind.authority_budget, detail=detail))
    memberships = tables.memberships
    exists = await session.execute(
        select(memberships.c.group_id).where(memberships.c.principal_id == member, memberships.c.group_id == group)
    )
    now = datetime.now(UTC)
    row = {
        "principal_id": member,
        "group_id": group,
        "granted_by": plain(authority.actor.sub),
        "granted_at": now,
    }
    if exists.first() is None:
        await stamp_principals(session, tables, [member], revision)
        await session.execute(insert(memberships).values(**row))
        closure_rows = [
            {"member_id": descendant, "ancestor_id": ancestor}
            for descendant in (below.reached | {member})
            for ancestor in (above.reached | {group})
        ]
        await _insert_closure_rows(session, tables, profile, membership_budget, closure_rows)
        change = RightsChange(
            verb="add_member",
            path_prefix=None,
            principal_id=member,
            group_id=group,
            level=None,
            previous_level=None,
            previous_revision=None,
        )
        await record_change(session, tables, change, authority, revision, now)
    return Grants(ops=("add_member",), members=(Membership.model_validate(row),))


async def remove_member_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    *,
    group: str,
    member: str,
    authority: Authority,
) -> Grants:
    """Remove *member*'s direct membership of *group* — the system actor only; a missing row is a warning.

    A removed row stamps *member*, as ``add_member`` does, and recomputes
    in the same transaction the ``vfs_principal_closure`` pairs the row can
    have supported: *member* and all beneath it, each with *group* and all
    above it. Every other pair stands unwritten. A row already missing is
    answered with the warning, and those pairs are recomputed all the same:
    reads trust the closure, so a pair the memberships no longer support
    would keep the member the group's rights with no verb to end them.
    A removal is never refused for depth: taking an edge out can lengthen
    the shortest road between the groups that stay past the bound
    ``add_member`` holds, and a member must still be able to leave.
    """
    if (refusal := membership_refusal("remove_member", group, member, authority)) is not None:
        return refused("remove_member", refusal)
    revision = await bump_revision(session, tables)
    memberships = tables.memberships
    removed = cast(
        "CursorResult[Any]",
        await session.execute(
            delete(memberships).where(memberships.c.principal_id == member, memberships.c.group_id == group)
        ),
    )
    cleared = await _recompute_closure_pairs(session, tables, profile, membership_budget, member=member, group=group)
    if removed.rowcount == 0:
        # A compile made from a pair just cleared is retired by the stamp, as a removal's is.
        if cleared:
            await stamp_principals(session, tables, [member], revision)
        fact = classified(
            ErrorKind.not_found,
            severity=Severity.warning,
            detail=f"{member} is not a direct member of {group}",
            data={"group_id": group, "principal_id": member},
        )
        return Grants(ops=("remove_member",), errors=[fact])
    await stamp_principals(session, tables, [member], revision)
    change = RightsChange(
        verb="remove_member",
        path_prefix=None,
        principal_id=member,
        group_id=group,
        level=None,
        previous_level=None,
        previous_revision=None,
    )
    await record_change(session, tables, change, authority, revision, datetime.now(UTC))
    return Grants(ops=("remove_member",), members=(Membership(principal_id=member, group_id=group),))


def posture_row(posture: Posture, now: datetime) -> dict[str, object]:
    """The everyone row first touch plants at the mount root."""
    return {
        "principal_id": EVERYONE_NAME,
        "path_prefix": ROOT,
        "level": posture,
        "granted_by": "system",
        "granted_at": now,
        "revision": 0,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_COLD_CLOSURE_STMT_KEY: Final = "vfs_cold_closure_stmt"
_COLD_RIGHTS_STMT_KEY: Final = "vfs_cold_rights_stmt"


async def _insert_closure_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    budget: int,
    rows: Sequence[Mapping[str, object]],
) -> None:
    """Idempotently insert transitive closure pairs into ``vfs_principal_closure`` within *budget*."""
    if not rows:
        return
    closure = tables.principal_closure
    per_stmt = rows_per_statement(budget, rows)
    if profile.arbitration == "upsert":
        stmt = (
            upsert_constructor(profile)(closure)
            .on_conflict_do_nothing()
            .execution_options(insertmanyvalues_page_size=per_stmt)
        )
        for chunk in chunked(rows, per_stmt):
            await session.execute(stmt, list(chunk))
        return
    members = sorted({str(r["member_id"]) for r in rows})
    existing: set[tuple[str, str]] = set()
    for chunk in chunked(members, budget):
        found = await session.execute(
            select(closure.c.member_id, closure.c.ancestor_id).where(membership(closure.c.member_id, chunk, profile))
        )
        existing.update((str(row.member_id), str(row.ancestor_id)) for row in found)
    missing = [r for r in rows if (str(r["member_id"]), str(r["ancestor_id"])) not in existing]
    for chunk in chunked(missing, per_stmt):
        await session.execute(insert(closure), list(chunk))


async def _recompute_closure_pairs(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    budget: int,
    *,
    member: str,
    group: str,
) -> bool:
    """Recompute the ``vfs_principal_closure`` pairs a membership of *member* in *group* can support.

    Those are *member* and all beneath it, each paired with *group* and all
    above it. They are cleared, and a pair another road still supports is
    written back. Who stands beneath *member* and what stands above *group*
    are each found by any road over the closure and the memberships together:
    a pair is written for whoever the memberships reached at the time, and
    since then each step of that road may stand in only one of the two.
    Neither side depends on the membership itself, so the call may follow
    its delete. The answer is whether any pair stood to be cleared.
    """
    members = sorted(await _connected(session, tables, profile, budget, member, upward=False))
    ancestors = await _connected(session, tables, profile, budget, group, upward=True)
    member_of, _ = await _climb(session, tables, profile, budget, members, bound=None)
    closure = tables.principal_closure
    cleared = False
    # Both lists share one statement's budget; the ancestors take at most half of it.
    for upper in chunked(sorted(ancestors), max(1, budget // 2)):
        for lower in chunked(members, budget - len(upper)):
            pairs = and_(
                membership(closure.c.member_id, lower, profile), membership(closure.c.ancestor_id, upper, profile)
            )
            gone = cast("CursorResult[Any]", await session.execute(delete(closure).where(pairs)))
            cleared = cleared or gone.rowcount > 0
    kept = [{"member_id": mid, "ancestor_id": anc} for mid in members for anc in _reach(member_of, mid) & ancestors]
    await _insert_closure_rows(session, tables, profile, budget, kept)
    return cleared


async def _connected(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, budget: int, start: str, *, upward: bool
) -> set[str]:
    """*start* and everyone above it, or beneath it, by any road over the memberships and the closure together.

    One road may take some steps from one table and some from the other.
    Each level is read from both, in chunked statements. No principal is
    read twice, so a cycle ends the walk.
    """
    memberships, closure = tables.memberships, tables.principal_closure
    member_group = [(memberships.c.principal_id, memberships.c.group_id), (closure.c.member_id, closure.c.ancestor_id)]
    known, frontier = {start}, {start}
    while frontier:
        nxt: set[str] = set()
        for lower, upper in member_group:
            source, target = (lower, upper) if upward else (upper, lower)
            for chunk in chunked(sorted(frontier), budget):
                found = await session.execute(select(target).where(membership(source, chunk, profile)))
                nxt.update(map(str, found.scalars()))
        frontier = nxt - known
        known |= frontier
    return known


async def _opened_and_closures(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    budget: int,
    subjects: Sequence[str],
) -> tuple[int, dict[str, frozenset[str]] | ResultError, bool]:
    """The grant revision and each subject's groups in one statement, and whether the closure table held them.

    A membership the closure does not hold sends the read to the walk
    over the memberships, and the answer then says the groups are not
    the closure's rows.
    """
    unique = sorted(set(subjects))
    closure = tables.principal_closure
    stmt = closure.info.get(_COLD_CLOSURE_STMT_KEY)
    if stmt is None:
        meta = tables.meta
        memberships = tables.memberships
        chk = closure.alias("vfs_cl_chk")
        c_anc = closure.alias("vfs_cl_anc")
        m_anc = memberships.alias("vfs_mb_anc")
        chk2 = closure.alias("vfs_cl_chk2")
        null_str = sa_cast(null(), String)
        null_rev = sa_cast(null(), BigInteger)
        drift_rev = sa_cast(literal(-1), BigInteger)
        rev_leg = select(
            null_str.label("member_id"),
            null_str.label("ancestor_id"),
            meta.c.grant_revision.label("rev"),
        ).where(meta.c.id == 1)
        closure_leg = select(
            closure.c.member_id.label("member_id"),
            closure.c.ancestor_id.label("ancestor_id"),
            null_rev.label("rev"),
        ).where(closure.c.member_id.in_(bindparam("subs", expanding=True)))
        missing_direct = (
            ~select(literal(1))
            .where(
                chk.c.member_id == memberships.c.principal_id,
                chk.c.ancestor_id == memberships.c.group_id,
            )
            .exists()
        )
        drift_leg = select(null_str, null_str, drift_rev).where(
            memberships.c.principal_id.in_(bindparam("subs", expanding=True)), missing_direct
        )
        missing_trans = (
            ~select(literal(1))
            .where(
                chk2.c.member_id == c_anc.c.member_id,
                chk2.c.ancestor_id == m_anc.c.group_id,
            )
            .exists()
        )
        trans_drift_leg = (
            select(null_str, null_str, drift_rev)
            .select_from(c_anc.join(m_anc, m_anc.c.principal_id == c_anc.c.ancestor_id))
            .where(c_anc.c.member_id.in_(bindparam("subs", expanding=True)), missing_trans)
        )
        stmt = union_all(rev_leg, closure_leg, drift_leg, trans_drift_leg)
        closure.info[_COLD_CLOSURE_STMT_KEY] = stmt
    opened = 0
    drifted = False
    closed_map: dict[str, set[str]] = {sub: set() for sub in unique}
    for row in await session.execute(stmt, {"subs": unique}):
        if row.member_id is not None:
            closed_map[str(row.member_id)].add(str(row.ancestor_id))
        elif row.rev == -1:
            drifted = True
        else:
            opened = int(row.rev or 0)
    if drifted:
        return opened, await _closures(session, tables, profile, budget, subjects), False
    return opened, {sub: frozenset(closed_map[sub]) for sub in subjects}, True


async def _fetch_cold_rights(
    session: AsyncSession,
    tables: VFSTables,
    stamped: Sequence[str],
    *,
    grant_ids: Sequence[str],
    include_closed: bool,
) -> tuple[int, tuple[Mark, ...], list[GrantRow], int]:
    """The principals' greatest stamp, every relabel mark, their grant rows and the closing revision: one statement.

    Three columns serve the four legs: the third is a grant's level, and the
    revision as text on the three small legs, so a grant row computes no
    value for a column another leg owns. A row is told by which of the first
    two is NULL.
    """
    grants = tables.grants
    cache_key = (_COLD_RIGHTS_STMT_KEY, include_closed)
    stmt = grants.info.get(cache_key)
    if stmt is None:
        revisions = tables.principal_revisions
        relabels = tables.relabels
        null_str = sa_cast(null(), String)
        stamp_leg = select(
            null_str.label("principal_id"),
            null_str.label("path_prefix"),
            sa_cast(func.max(revisions.c.revision), String).label("value"),
        ).where(revisions.c.principal_id.in_(bindparam("stamps", expanding=True)))
        legs = [
            stamp_leg,
            select(null_str, relabels.c.path_prefix, sa_cast(relabels.c.revision, String)),
            select(grants.c.principal_id, grants.c.path_prefix, grants.c.level).where(
                grants.c.principal_id.in_(bindparam("grants", expanding=True))
            ),
        ]
        if include_closed:
            meta = tables.meta
            closed_leg = select(sa_cast(literal(""), String), null_str, sa_cast(meta.c.grant_revision, String))
            legs.append(closed_leg.where(meta.c.id == 1))
        stmt = union_all(*legs)
        grants.info[cache_key] = stmt

    params: dict[str, object] = {"stamps": sorted(set(stamped)), "grants": sorted(set(grant_ids))}
    stamp = 0
    closed = 0
    marks: list[Mark] = []
    rows: list[GrantRow] = []
    for principal, prefix, value in await session.execute(stmt, params):
        if principal is None and prefix is None:
            stamp = int(value or 0)
        elif principal is None:
            marks.append(Mark(str(prefix), int(value)))
        elif prefix is None:
            closed = int(value or 0)
        else:
            rows.append(GrantRow(str(principal), str(prefix), value))
    marks.sort(key=lambda mark: mark.path)
    return stamp, tuple(marks), rows, closed


async def _closures(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, subjects: Sequence[str]
) -> dict[str, frozenset[str]] | ResultError:
    """Each subject's full group set: one chunked statement per nesting level, refused past the bound."""
    member_of, whole = await _climb(session, tables, profile, membership_budget, subjects, bound=MAX_GROUP_DEPTH)
    if not whole:
        detail = f"group nesting deeper than {MAX_GROUP_DEPTH}; the membership rows break their bound"
        return classified(ErrorKind.authority_budget, detail=detail)
    return {sub: frozenset(_reach(member_of, sub)) for sub in subjects}


async def _climb(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    subjects: Sequence[str],
    *,
    bound: int | None,
) -> tuple[dict[str, set[str]], bool]:
    """The direct groups of *subjects* and of every group above them, and whether *bound* let it end.

    One chunked statement per nesting level. With no *bound* the climb
    always ends: no group is read twice, so a cycle stops it too.
    """
    member_of: dict[str, set[str]] = {}
    frontier, seen, depth = set(subjects), set(subjects), 0
    while frontier:
        found = await _groups_of(session, tables, profile, membership_budget, frontier)
        for principal, groups in found.items():
            member_of.setdefault(principal, set()).update(groups)
        reached = {group for principal in frontier for group in found.get(principal, ())} - seen
        if reached and bound is not None and depth >= bound:
            return member_of, False
        depth += 1
        seen |= reached
        frontier = reached
    return member_of, True


async def _groups_of(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, principals: set[str]
) -> dict[str, set[str]]:
    memberships = tables.memberships
    found: dict[str, set[str]] = {}
    for chunk in chunked(sorted(principals), membership_budget):
        stmt = select(memberships.c.principal_id, memberships.c.group_id).where(
            membership(memberships.c.principal_id, chunk, profile)
        )
        for row in await session.execute(stmt):
            found.setdefault(row.principal_id, set()).add(row.group_id)
    return found


def _reach(member_of: Mapping[str, set[str]], start: str) -> set[str]:
    """Every group *start* belongs to, directly or through nesting; a visited set ends any cycle."""
    out: set[str] = set()
    frontier = set(member_of.get(start, ()))
    while frontier:
        out |= frontier
        frontier = {group for principal in frontier for group in member_of.get(principal, ())} - out - {start}
    return out


async def _grant_rows(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, ids: Sequence[str]
) -> list[GrantRow]:
    grants = tables.grants
    rows: list[GrantRow] = []
    for chunk in chunked(list(ids), membership_budget):
        stmt = select(grants.c.principal_id, grants.c.path_prefix, grants.c.level).where(
            membership(grants.c.principal_id, chunk, profile)
        )
        rows.extend(GrantRow(row.principal_id, row.path_prefix, row.level) for row in await session.execute(stmt))
    return rows


async def _revalidate(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    ids: Sequence[str],
) -> tuple[int, tuple[Mark, ...]]:
    """The greatest stamp over *ids* and every pending relabel mark — one statement within budget."""
    unique = sorted(set(ids))
    if not unique or len(unique) > membership_budget:
        stamp = await principal_revision(session, tables, profile, membership_budget, unique)
        return stamp, await inflight_marks(session, tables)
    revisions = tables.principal_revisions
    stmt = revisions.info.get(_REVALIDATE_STMT_KEY)
    if stmt is None:
        relabels = tables.relabels
        stamp_leg = select(
            null().label("path_prefix"),
            func.max(revisions.c.revision).label("revision"),
        ).where(revisions.c.principal_id.in_(bindparam("ids", expanding=True)))
        marks_leg = select(relabels.c.path_prefix, relabels.c.revision)
        stmt = union_all(stamp_leg, marks_leg)
        revisions.info[_REVALIDATE_STMT_KEY] = stmt
    stamp = 0
    marks: list[Mark] = []
    for row in await session.execute(stmt, {"ids": unique}):
        if row.path_prefix is None:
            stamp = int(row.revision or 0)
        else:
            marks.append(Mark(row.path_prefix, int(row.revision)))
    marks.sort(key=lambda mark: mark.path)
    return stamp, tuple(marks)


def _spans_weight(spans: tuple[tuple[str, str], ...], seen: set[int]) -> int:
    """Estimated bytes of a tuple of string pairs, counting each shared tuple once."""
    key = id(spans)
    if key in seen:
        return 0
    seen.add(key)
    return _TUPLE_BASE + len(spans) * _SPAN_OVERHEAD + sum(len(lo) + len(hi) for lo, hi in spans)


def _strings_weight(items: tuple[str, ...], seen: set[int]) -> int:
    """Estimated bytes of a tuple of strings, counting each shared tuple once."""
    key = id(items)
    if key in seen:
        return 0
    seen.add(key)
    return _TUPLE_BASE + len(items) * (_PTR_SIZE + _STR_BASE) + sum(len(item) for item in items)


def _units(entry: FromClause, rights: Rights, bind_cap: int) -> list[Clause]:
    """The everyone units, one unit per piece of the spans, and per slice of each owner arm's pieces under *bind_cap*.

    The everyone unit is the level alone; with holes in the rights it is
    the level on each piece of the mount outside them, so the fan still
    splits it across statements. Every piece is judged on ``path``.
    """
    ranges = rights.ranges()
    everyone = entry.c.everyone_level >= rights.need
    units = [Clause(everyone, 1)]
    if rights.unlabelled:
        outside = _piece_units(entry.c.path, pieces(subtract(FULL, rights.unlabelled)))
        units = [Clause(and_(unit.predicate, everyone), unit.binds + 1) for unit in outside]
    units += _piece_units(entry.c.path, ranges.arms)
    per_unit = max(1, min(_OWNER_PIECES_PER_UNIT, (bind_cap - 1) // 2))
    for owner, found in ranges.owners:
        for group in chunked(_piece_units(entry.c.path, found), per_unit):
            predicate = and_(entry.c.owner_id == owner, or_(*(unit.predicate for unit in group)))
            units.append(Clause(predicate, 1 + sum(unit.binds for unit in group)))
    return units


def _piece_units(column: ColumnElement[Any], found: Pieces) -> list[Clause]:
    """One clause per piece on *column*: an exact path spends one bind, an open range two.

    Each bound binds through the column's own type, so it compares in
    the column's collation.
    """
    points = [Clause(column == point, 1) for point in found.points]
    opens = [Clause(and_(column > lo, column < hi), 2) for lo, hi in found.opens]
    return [*points, *opens]


def _entry_road_alias(entry: Table) -> Any:
    """Cached ``entry.alias("r")`` on ``entry.info``, released with the table family."""
    alias = entry.info.get(_ROAD_ALIAS_KEY)
    if alias is None:
        alias = entry.alias("r")
        entry.info[_ROAD_ALIAS_KEY] = alias
    return alias


async def _owned_beneath(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    owner: str,
    found: Pieces,
    candidates: set[str],
    *,
    trashed: bool,
) -> set[str]:
    """The *candidates* holding a row *owner* owns whose path lies within the pieces *found*."""
    if not found.points and not found.opens:
        return set()
    row = _entry_road_alias(entry)
    base = and_(row.c.owner_id == owner, tombstone_side(row, trashed=trashed))
    if found == _FULL_PIECES:
        return await _beneath(session, entry, profile, max(1, membership_budget - 3), row, [base], candidates)
    if profile.range_source is not None and len(found.points) + len(found.opens) > _OWNER_PIECES_SPELLED:
        pred, pred_binds = in_pieces_counted(row.c.path, found, profile)
        test = and_(base, pred)
        return await _beneath(
            session, entry, profile, max(1, membership_budget - 4 - pred_binds), row, [test], candidates
        )
    tests = [
        and_(base, or_(*(unit.predicate for unit in group)))
        for group in chunked(_piece_units(row.c.path, found), _OWNER_PIECES_PER_UNIT)
    ]
    per_chunk = max(1, membership_budget - 3 - 2 * _OWNER_PIECES_PER_UNIT)
    return await _beneath(session, entry, profile, per_chunk, row, tests, candidates)


async def _open_beneath(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    membership_budget: int,
    rights: Rights,
    candidates: set[str],
    *,
    trashed: bool,
) -> set[str]:
    """The *candidates* holding a row everyone may see at the rights' level — one composite-index seek each.

    A row inside a hole does not count: its label is not yet the truth.
    """
    row = _entry_road_alias(entry)
    unholed = hole_free(row.c.path, rights.hole_pieces(), profile)
    levels = tuple(range(int(rights.need), int(_MAX_RANK) + 1))
    everyone = row.c.everyone_level == levels[0] if len(levels) == 1 else row.c.everyone_level.in_(levels)
    test = and_(everyone, tombstone_side(row, trashed=trashed), unholed)
    return await _beneath(session, entry, profile, max(1, membership_budget - 8), row, [test], candidates)


async def _beneath(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    per_chunk: int,
    row: FromClause,
    tests: Sequence[ColumnElement[bool]],
    candidates: set[str],
    *,
    index: str | None = None,
) -> set[str]:
    """The *candidates* (directory paths) with a *row* beneath them passing any one of *tests*.

    One ``EXISTS`` per test per chunk of candidates. The byte range
    ``(d/, d0)`` is every path under ``d`` in bytewise order — sargable
    where a LIKE on a joined column is not. Where the dialect declares a
    range source, candidates travel in one bound value unpacked into rows
    so statement text stays fixed at any candidate count; otherwise they
    ride as a ``VALUES`` CTE. No row at a candidate's own path is read,
    so the deleted rows a path holds cost nothing. *index* holds the read
    to one index in either form, where *row* is *entry* itself.
    """
    hits: set[str] = set()
    if profile.range_source is not None:
        for chunk in chunked(sorted(candidates), per_chunk):
            rows, door = point_rows(chunk, profile.range_source, alias="doors")
            raw = rows.c["value"]
            lo = collate(raw.concat("/"), "C") if profile.range_source == "unnest" else door.concat("/")
            hi = collate(raw.concat("0"), "C") if profile.range_source == "unnest" else door.concat("0")
            for test in tests:
                beneath = and_(row.c.path > lo, row.c.path < hi, test)
                seek = select(row.c.id).where(beneath)
                held = seek if index is None else pinned(seek, entry, profile, index)
                stmt = select(raw).select_from(rows).where(held.exists())
                hits.update((await session.execute(stmt)).scalars())
        return hits
    for chunk in chunked(sorted(candidates), per_chunk):
        directory = values(column("p", entry.c.path.type), name="candidates").data([(path,) for path in chunk])
        doors = directory.cte("doors")
        for test in tests:
            beneath = and_(row.c.path > doors.c.p.concat("/"), row.c.path < doors.c.p.concat("0"), test)
            rows = select(row.c.id).where(beneath)
            held = rows if index is None else pinned(rows, entry, profile, index)
            stmt = select(doors.c.p).where(held.exists())
            hits.update((await session.execute(stmt)).scalars())
    return hits


async def _hole_beneath(session: AsyncSession, tables: VFSTables, gate: WriteGate, path: Path, *, adds: bool) -> bool:
    """Whether a row on *path* would reach an everyone row beneath it that the caller may not decide.

    Such a row stands strictly beneath *path*, below the gate's rung, where the
    caller's own spans do not reach. Nothing is read when the spans cover
    *path*'s subtree whole. Otherwise the everyone rows below the rung are paged
    by prefix over the bytewise range ``(path/, path0)`` — every row but the
    root's, at the root — and the first hole answers true.

    A sealed region is held below the rung for every caller but the system, so a
    row there is judged by what the call could add. ``/tmp`` is sealed at every
    rung, and a grant adds nothing in it. A tool head is sealed above ``read``: a
    grant (*adds*) would open a row that stands below ``read`` there, and a
    revoke, which only takes away, opens none.
    """
    rights, rungs = gate.resolution.at(gate.needs.primary), gate.resolution.compiled()
    if rights.whole or rights.covers_subtree(str(path)):
        return False

    def is_hole(prefix: str, level: Rung) -> bool:
        if rights.covers_subtree(prefix):
            return False
        if not contains(rights.sealed, prefix):
            return True
        ceiling = max((each.need for each in rungs if not contains(each.sealed, prefix)), default=LEVEL_RANK["none"])
        return adds and LEVEL_RANK[level] < ceiling

    grants = tables.grants
    lower = [rung for rung, rank in LEVEL_RANK.items() if rank < rights.need]
    if path == ROOT:
        beneath = grants.c.path_prefix != str(ROOT)
    else:
        beneath = and_(grants.c.path_prefix > str(path) + "/", grants.c.path_prefix < str(path) + "0")
    last = str(path)
    while True:
        stmt = (
            select(grants.c.path_prefix, grants.c.level)
            .where(
                grants.c.principal_id == EVERYONE_NAME,
                grants.c.level.in_(lower),
                beneath,
                grants.c.path_prefix > last,
            )
            .order_by(grants.c.path_prefix)
            .limit(_POSTURE_PAGE)
        )
        page = (await session.execute(stmt)).all()
        if any(is_hole(prefix, level) for prefix, level in page):
            return True
        if len(page) < _POSTURE_PAGE:
            return False
        last = page[-1].path_prefix


def membership_refusal(op: str, group: str, member: str, authority: Authority) -> ResultError | None:
    if not authority.is_system:
        return classified(ErrorKind.permission_denied, detail=f"{op} is reserved to the system actor")
    group, member = plain(group), plain(member)
    if not group.startswith(GROUP_NAME_PREFIX) or len(group) == len(GROUP_NAME_PREFIX) or not _lawful_principal(group):
        return classified(ErrorKind.invalid, detail=f"{op}: a group id starts with {GROUP_NAME_PREFIX!r}")
    if not _lawful_principal(member):
        return classified(ErrorKind.invalid, detail=f"{op}: {describe_name(member)} cannot be a member")
    return None


def _lawful_principal(principal: object) -> bool:
    """Whether *principal* may be named on a row: a lawful name, not reserved, and no audience's id."""
    if not isinstance(principal, str) or not lawful_name(principal):
        return False
    text = str.__str__(principal)
    return text not in RESERVED_PRINCIPALS and not text.startswith(AUDIENCE_NAME_PREFIX)


async def _upsert_grant(
    session: AsyncSession,
    tables: VFSTables,
    path: Path,
    principal: str,
    level: GrantLevel,
    authority: Authority,
    revision: int,
    *,
    verb: Literal["grant", "set_posture"],
) -> Grant:
    """Replace the one row for *(principal, path)* and record its history; admin writes serialize on the revision."""
    grants = tables.grants
    prefix = str(path)
    clean_level = plain(level)
    prior = await prior_grant(session, tables, principal, prefix)
    now = datetime.now(UTC)
    row: dict[str, object] = {
        "principal_id": principal,
        "path_prefix": prefix,
        "level": clean_level,
        "granted_by": plain(authority.actor.sub),  # the answer echoes it, never a caller's own object
        "granted_at": now,
        "revision": revision,
    }
    if prior is None:
        await session.execute(insert(grants).values(**row))
    else:
        key = and_(grants.c.principal_id == principal, grants.c.path_prefix == prefix)
        await session.execute(update(grants).where(key).values(**row))
    change = RightsChange(
        verb=verb,
        path_prefix=prefix,
        principal_id=principal,
        group_id=None,
        level=clean_level,
        previous_level=None if prior is None else prior.level,
        previous_revision=None if prior is None else prior.revision,
    )
    await record_change(session, tables, change, authority, revision, now)
    return Grant.model_validate(row)


async def _own_ids(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, authority: Authority
) -> set[str]:
    """Every principal id the authority's rows may name: its subjects, their groups, everyone."""
    subjects = authority.subject_names
    walked = await _closures(session, tables, profile, membership_budget, subjects)
    groups = set() if isinstance(walked, ResultError) else {g for gs in walked.values() for g in gs}
    return {*subjects, *groups, EVERYONE_NAME}


class _Walk(NamedTuple):
    """A bounded membership walk from one principal: what it reached and how deep it went."""

    reached: set[str]
    depth: int


async def _walk(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    start: str,
    *,
    upward: bool,
) -> _Walk:
    """Walk memberships up (the groups *start* is in) or down (the members *start* has), one level per statement."""
    memberships = tables.memberships
    source, target = (
        (memberships.c.principal_id, memberships.c.group_id)
        if upward
        else (memberships.c.group_id, memberships.c.principal_id)
    )
    reached: set[str] = set()
    frontier, depth = {start}, 0
    while frontier and depth <= MAX_GROUP_DEPTH:
        nxt: set[str] = set()
        for chunk in chunked(sorted(frontier), membership_budget):
            nxt.update((await session.execute(select(target).where(membership(source, chunk, profile)))).scalars())
        nxt -= reached | {start}
        if not nxt:
            break
        depth += 1
        reached |= nxt
        frontier = nxt
    return _Walk(reached, depth)
