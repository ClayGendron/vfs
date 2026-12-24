"""Row grants — the levels, the rows, and the resolver's range algebra.

A grant row says *principal holds level at and below path_prefix*. Rows
only widen: there is no deny row, and a subject's level on a path is the
maximum over every row that covers it — its own, its groups', and the
everyone rows (principal ``*``) that carry a mount's posture. A subject
set holds a right only when every member does, so the set's coverage is
the meet (intersection) of the members' coverage, computed per member
first and never over a pooled bag of everyone's groups.

The everyone rows never enter a caller's compiled rights. What everyone
holds at a path — the deepest covering posture row's level,
:func:`level_at` — is stored on the entry row itself, so a caller's
:class:`Rights` hold only its own prefixes and grow with its grants,
never with the number of other principals on the mount. The posture
rows are consulted here only to label rows (:func:`posture_regions`),
by the storage layer when a row is written, and for the one exception:
a posture row whose relabel has not settled compiles the old way
(:func:`inflight_regions`), as a cover or a hole over the rows it is
still rewriting, so a reader sees the new posture before the labels do.

Coverage travels as *range sets*: sorted, disjoint, half-open spans
``[lo, hi)`` over path strings in bytewise order. ``[p, p + "\\x00")`` is
exactly the path ``p``, because no lawful path holds NUL, and
``[p + "/", p + "0")`` is everything beneath it, because ``0`` is the byte
after ``/``. Every operation — the union within a member, the meet across
members, the owner floor, one row's lookup — is one pass or one bisect
over sorted input, so the cost follows the number of rows, never their
product. The sentinel never leaves this module: :func:`pieces` turns
spans into exact paths and open ranges whose bounds are ``/``, ``0``,
``p``, ``p/`` or ``p0`` for a stored prefix ``p``.

Two kinds carry an ordering the operations rely on, and each is a brand
the type checker enforces: a :data:`RangeSet` is minted only by the
functions that leave it in normal form, and a :data:`Covering` only by
the ones that leave it minimised and in tree order. A brand records who
minted the value and validates nothing; the parity tests remain the
referee of the algebra.

This module is the pure half of the enforcement spine: no I/O, no SQL.
The database backend reads the rows and the membership closures, hands
them to :func:`resolve`, and compiles the :class:`Rights` it gets back
into predicates; :meth:`Rights.admits` is the same decision in Python,
exact for any number of grants, and the authority every row passes.

    rows = [GrantRow("group:eng", "/eng", "read_write")]
    rights = resolve({"ann": frozenset({"group:eng"})}, rows, "read")
    rights.admits("/eng/spec.md", owner_id=None, everyone_level=0)   # True — a grant
    rights.admits("/pub/faq.md", owner_id=None, everyone_level=2)    # True — everyone reads there
    rights.admits("/hr/case.md", owner_id=None, everyone_level=1)   # False — everyone only lists there
    rights.admits("/hr/case.md", owner_id="ann", everyone_level=0)   # True — the owner floor
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final, NamedTuple, NewType, get_args

from vfs.authority import EVERYONE_NAME
from vfs.ops import RUNGS, Rung
from vfs.paths import ROOT, parent_of

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

# ---------------------------------------------------------------------------
# Module constants and shared types
# ---------------------------------------------------------------------------

GrantLevel = Rung
"""A rung on the ladder, as a grant row stores it. ``none`` is stored only on
everyone rows, where it narrows a posture; a principal's row states a
positive level."""

GRANT_LEVELS: Final[frozenset[str]] = frozenset(get_args(GrantLevel))

GRANTABLE_LEVELS: Final[tuple[GrantLevel, ...]] = tuple(rung for rung in RUNGS if rung != "none")
"""The levels a principal's row may state, lowest first: every rung but ``none``."""

Rank = NewType("Rank", int)
"""A level's position on the ladder — what an entry row stores as its everyone level."""

LEVEL_RANK: Final[dict[GrantLevel, Rank]] = {rung: Rank(rank) for rank, rung in enumerate(RUNGS)}
"""The ladder's order, dense from zero: ``none < list < read < add < contribute < read_write``."""

Posture = GrantLevel
"""What a mount gives everyone at a path, named by the rung everyone holds there."""

MAX_GROUP_DEPTH: Final = 8
"""The deepest group nesting a membership write may create; the read-side
walk refuses past it rather than truncating."""

PostureRows = Mapping[str, GrantLevel]
"""The posture rows as ``prefix → level``: what everyone holds, by deepest covering prefix."""

GroupClosures = Mapping[str, frozenset[str]]
"""Each subject's groups, nesting flattened — the closure the resolver walks per member."""

Bound = str
"""A span edge: a path, a path plus the sentinel, or one ending in ``/`` or ``0`` — never a ``Path``."""

Span = tuple[Bound, Bound]
"""A half-open span ``[lo, hi)`` of path strings, in bytewise order."""

RangeSet = NewType("RangeSet", tuple[Span, ...])
"""Spans sorted, disjoint and not touching — the normal form every operation keeps.

Minted only by the functions that establish it; a raw tuple is not one."""

Open = tuple[Bound, Bound]
"""An open range as :class:`Pieces` carries it: exclusive at both ends, never a sentinel inside."""

Covering = NewType("Covering", tuple[str, ...])
"""The subtree roots one holder is granted: minimised (no root beneath another) and in tree order.

Minted only by :func:`minimise` and the meets; a raw tuple is not one."""

# Appended to a path, the least string above it: no lawful path holds NUL,
# so ``[p, p + _NEXT)`` is exactly ``p``. Internal only — never a bound.
_NEXT: Final = "\x00"

NO_SPANS: Final = RangeSet(())
"""The empty range set."""

FULL: Final = RangeSet(((ROOT, "0"),))
"""The whole mount: every lawful path starts with ``/``, and ``0`` is the byte above it."""

NO_PREFIXES: Final = Covering(())
"""The empty covering."""

ROOT_COVERING: Final = Covering((ROOT,))
"""The covering of the whole mount — the meet of no sets."""


class GrantRow(NamedTuple):
    """One stored grant: *principal_id* holds *level* on *path_prefix* and below."""

    principal_id: str
    path_prefix: str
    level: GrantLevel


# ---------------------------------------------------------------------------
# Coverage and the prefix algebra
# ---------------------------------------------------------------------------


def covers(prefix: str, path: str) -> bool:
    """Whether *path* is *prefix* itself or lies beneath it."""
    return prefix == ROOT or path == prefix or path.startswith(prefix + "/")


def ancestors_and_self(path: str) -> list[str]:
    """*path*, its parent, and so on up to the root, deepest first."""
    out = [path]
    while path != ROOT:
        path = parent_of(path)
        out.append(path)
    return out


def postures_of(rows: Iterable[GrantRow]) -> dict[str, GrantLevel]:
    """The posture rows among *rows*, as ``prefix → level``; every other row is passed over."""
    return {row.path_prefix: row.level for row in rows if row.principal_id == EVERYONE_NAME}


def level_at(postures: PostureRows, path: str) -> GrantLevel:
    """The everyone level at *path*: the deepest posture row covering it, ``none`` when none does.

    Only the ancestors of *path* (and *path* itself) are consulted, so a
    map holding exactly those rows answers as the whole table would.
    """
    for ancestor in ancestors_and_self(path):
        level = postures.get(ancestor)
        if level is not None:
            return level
    return "none"


def tree_key(prefix: str) -> tuple[str, ...]:
    """The sort key of *tree order*: a prefix, then everything beneath it, then its next sibling.

    Plain string order puts ``/a-b`` between ``/a`` and ``/a/b``; comparing
    segment by segment keeps a subtree one contiguous run, which is what
    lets :func:`minimise` and :func:`meet` finish in one pass.
    """
    return () if prefix == ROOT else tuple(prefix.split("/")[1:])


def _tree_order_key(prefix: str) -> str:
    """Order-isomorphic string key for :func:`tree_key` without splitting into tuples."""
    return "" if prefix == ROOT else prefix.replace("/", _NEXT)


def minimise(prefixes: Iterable[str]) -> Covering:
    """The smallest prefix set with the same coverage, in tree order: a prefix under another is dropped."""
    kept: list[str] = []
    last = ""
    last_slash = ""
    for prefix in sorted(set(prefixes), key=_tree_order_key):
        if last == ROOT or (last and (prefix == last or prefix.startswith(last_slash))):
            continue
        kept.append(prefix)
        last = prefix
        last_slash = prefix + "/"
    return Covering(tuple(kept))


def meet(left: Covering, right: Covering) -> Covering:
    """The covering of exactly what both *left* and *right* cover.

    Both are minimised and in tree order, so one merge decides: where one
    prefix covers the other the deeper is the meet there, and the shallower
    may still meet what follows; otherwise the earlier one has nothing in
    common with anything beyond and is passed.
    """
    out: list[str] = []
    i = j = 0
    n_left, n_right = len(left), len(right)
    while i < n_left and j < n_right:
        a, b = left[i], right[j]
        if covers(a, b):
            out.append(b)
            j += 1
        elif covers(b, a):
            out.append(a)
            i += 1
        elif _tree_order_key(a) < _tree_order_key(b):
            i += 1
        else:
            j += 1
    return Covering(tuple(out))


def meet_all(sets: Sequence[Covering]) -> Covering:
    """The meet of every covering; the meet of none is the whole mount."""
    if len(sets) == 1:
        return sets[0]
    acc = ROOT_COVERING
    for prefixes in sets:
        acc = meet(acc, prefixes)
    return acc


# ---------------------------------------------------------------------------
# Range sets
# ---------------------------------------------------------------------------


def cover(prefix: str) -> RangeSet:
    """*prefix* and everything beneath it: the exact path, then the open subtree.

    Two spans, because bytes below ``/`` (such as ``-``) sort between a
    prefix and its children: ``/a-b`` lies between ``/a`` and ``/a/``.
    """
    if prefix == ROOT:
        return FULL
    return RangeSet(((prefix, prefix + _NEXT), (prefix + "/", prefix + "0")))


def cover_all(prefixes: Iterable[str]) -> RangeSet:
    """The union of every prefix's cover."""
    spans: list[Span] = []
    for prefix in prefixes:
        if prefix == ROOT:
            return FULL
        spans.append((prefix, prefix + _NEXT))
        spans.append((prefix + "/", prefix + "0"))
    return normalise(spans)


def normalise(spans: Iterable[Span]) -> RangeSet:
    """*spans* (each non-empty) sorted, with overlapping and touching spans joined."""
    ordered = sorted(spans)
    if not ordered:
        return NO_SPANS
    out: list[Span] = [ordered[0]]
    last_lo, last_hi = ordered[0]
    for lo, hi in ordered[1:]:
        if lo <= last_hi:
            if hi > last_hi:
                last_hi = hi
                out[-1] = (last_lo, last_hi)
        else:
            last_lo, last_hi = lo, hi
            out.append((lo, hi))
    return RangeSet(tuple(out))


def union(left: RangeSet, right: RangeSet) -> RangeSet:
    """Every path in either set; two sorted runs merge in one pass."""
    return normalise((*left, *right))


def subtract(keep: RangeSet, cut: RangeSet) -> RangeSet:
    """The parts of *keep* that no span of *cut* reaches — one two-pointer pass."""
    out: list[Span] = []
    j = 0
    for lo, hi in keep:
        while j < len(cut) and cut[j][1] <= lo:
            j += 1
        k = j
        while k < len(cut) and cut[k][0] < hi:
            cut_lo, cut_hi = cut[k]
            if cut_lo > lo:
                out.append((lo, cut_lo))
            lo = max(lo, cut_hi)
            if cut_hi >= hi:
                break
            k += 1
        if lo < hi:
            out.append((lo, hi))
    return RangeSet(tuple(out))


def intersect(left: RangeSet, right: RangeSet) -> RangeSet:
    """The paths in both sets — one two-pointer pass."""
    out: list[Span] = []
    i = j = 0
    while i < len(left) and j < len(right):
        lo = max(left[i][0], right[j][0])
        hi = min(left[i][1], right[j][1])
        if lo < hi:
            out.append((lo, hi))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return RangeSet(tuple(out))


def above(spans: RangeSet, path: str) -> RangeSet:
    """The part of *spans* strictly past *path*: every path at or before it removed.

    A relabel's cursor: ``path`` is the last path a chunk rewrote, and
    the next chunk starts from what this leaves.
    """
    return subtract(spans, _up_to(path))


def through(spans: RangeSet, path: str) -> RangeSet:
    """The part of *spans* at or before *path* — what :func:`above` leaves out."""
    return intersect(spans, _up_to(path))


def end(spans: tuple[Span, ...]) -> str:
    """A path every path in the non-empty *spans* lies at or before, with no sentinel.

    The last upper bound: the path itself when the span runs through it,
    else the bound as it is — no lawful path sits between it and the
    span, so ``above(spans, end(spans))`` is empty.
    """
    assert spans, "an empty range set has no end"
    return spans[-1][1].removesuffix(_NEXT)


def contains(spans: tuple[Span, ...], path: str) -> bool:
    """Whether *path* lies in some span — one bisect.

    The last span whose ``lo <= path`` is the only candidate, and no
    string sits strictly between ``path`` and ``path + "\\x00"``, so a
    one-element tuple keys the search. Declared on the base tuple: the
    bisect protocol does not see through the brand.
    """
    i = bisect_left(spans, (path + _NEXT,)) - 1
    return i >= 0 and spans[i][0] <= path < spans[i][1]


def posture_regions(postures: PostureRows) -> dict[GrantLevel, RangeSet]:
    """The paths each level holds everyone at: every posture row's cover minus its posture children's.

    Posture rows in tree order, the nearest posture parent found by a
    stack, so every row is a child of exactly one parent and the
    subtractions total one pass. A level no row carries maps to an
    empty set; paths no row covers are in no region (the level there is
    ``none``, as :func:`level_at` answers).
    """
    children = _posture_children(postures)
    parts: dict[GrantLevel, list[Span]] = {level: [] for level in get_args(GrantLevel)}
    for prefix, below in children.items():
        parts[postures[prefix]].extend(subtract(cover(prefix), cover_all(below)))
    return {level: normalise(spans) for level, spans in parts.items()}


class Inflight(NamedTuple):
    """What the posture rows still being relabelled add at a rank, and what they withhold."""

    widened: RangeSet
    narrowed: RangeSet


def inflight_regions(postures: PostureRows, pending: Iterable[str], need: Rank) -> Inflight:
    """The regions the posture rows still being relabelled widen to rank *need*, and the ones they narrow below it.

    A pending row's region is its cover minus its posture children's —
    exactly the rows its relabel rewrites, whose stored labels cannot be
    trusted until it settles. A reader admits a region outright when the
    row's new level reaches *need* and ignores the label inside it when
    the level does not (a hole); the deeper posture rows keep their own
    effect through their own labels. *postures* holds every pending row
    and every posture row beneath one; the sets are sized by those rows,
    never by the mount.
    """
    children = _posture_children(postures)
    widened: list[Span] = []
    narrowed: list[Span] = []
    for prefix in pending:
        region = subtract(cover(prefix), cover_all(children[prefix]))
        (widened if LEVEL_RANK[postures[prefix]] >= need else narrowed).extend(region)
    return Inflight(normalise(widened), normalise(narrowed))


# ---------------------------------------------------------------------------
# Resolved rights
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OwnerArm:
    """Rows *owner* owns that lie under one of *prefixes* — one member's owner floor."""

    owner: str
    prefixes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Rights:
    """What an authority holds at one level by its own grants: the covered spans plus per-member owner arms.

    ``spans`` is every path the authority's own rows reach outright;
    ``roots`` are the covered prefixes whose parent is not covered, so
    every row the grants reach lies beneath one of them or under an
    owner arm. What everyone holds is not here: it is read off each row
    as its ``everyone_level`` and compared with ``need``. ``whole``
    means the grants alone admit every row, so a caller may skip the
    predicate entirely. ``empty`` means the authority holds no grant of
    its own, and only the everyone level admits.

    ``holes`` are the regions whose stored labels cannot be trusted at
    this level while a posture row is being relabelled beneath them
    (:func:`inflight_regions`): a row inside one passes by the spans or
    the owner floor alone. The regions a relabel widens to this level
    are already in ``spans``. Both are empty except during a relabel,
    so ``holes`` is empty at rest.

    ``sealed`` is a region no stored right reaches, for good: no label
    admits a row inside it and no owner floor does, and
    :meth:`sealed_at` has cut it out of the spans. The one thing that
    admits inside it is a span added after the seal, which is how a
    call made through a session holds its own folder
    (:meth:`with_folder`). It is empty unless the storage keeps session
    folders or tools.

    ``widened`` and ``joined`` say how ``spans`` differs from the plain
    union of the stored rows' covers, so a statement that reads the rows
    itself can restate it: ``spans`` is that union and ``widened`` (the
    regions a relabel in flight opens at this level, and what the caller
    holds by no stored row, its home), less ``sealed``, and then
    ``joined`` (a session's folder, added after the seal).
    """

    level: GrantLevel
    spans: RangeSet = NO_SPANS
    owner_arms: tuple[OwnerArm, ...] = ()
    roots: tuple[str, ...] = ()
    holes: RangeSet = NO_SPANS
    sealed: RangeSet = NO_SPANS
    widened: RangeSet = NO_SPANS
    joined: RangeSet = NO_SPANS
    _owned: dict[str, RangeSet] = field(init=False, repr=False, compare=False, hash=False)
    _ranges_box: list[Ranges | None] = field(init=False, repr=False, compare=False, hash=False)
    _sorted_roots: tuple[str, ...] | None = field(init=False, default=None, repr=False, compare=False, hash=False)
    _road_owners: tuple[tuple[str, Pieces], ...] | None = field(
        init=False, default=None, repr=False, compare=False, hash=False
    )
    _span_pieces: Pieces | None = field(init=False, default=None, repr=False, compare=False, hash=False)

    def __post_init__(self) -> None:
        # Each owner arm less the sealed region; spans are already checked before _owned in admits().
        owned = {
            arm.owner: subtract(cover_all(arm.prefixes), self.sealed) if self.sealed else cover_all(arm.prefixes)
            for arm in self.owner_arms
        }
        object.__setattr__(self, "_owned", owned)
        object.__setattr__(self, "_ranges_box", [None])

    @classmethod
    def everything(cls, level: GrantLevel) -> Rights:
        """Every row, at *level* — the system actor's rights and the open fast path."""
        return cls(level, FULL, roots=(ROOT,))

    @classmethod
    def nothing(cls, level: GrantLevel) -> Rights:
        """No row at all."""
        return cls(level)

    def at_level(self, level: GrantLevel) -> Rights:
        """These rights restated at *level*, every compiled piece shared.

        Lawful where no row sits at exactly this level between the two:
        the rows at or above *level* are then the rows at or above the
        level compiled, so the spans, arms, roots, holes, the owned sets
        and the pieces are the same objects — only the rank a row's label
        is compared with moves.
        """
        twin = Rights.__new__(Rights)
        object.__setattr__(twin, "level", level)
        object.__setattr__(twin, "spans", self.spans)
        object.__setattr__(twin, "owner_arms", self.owner_arms)
        object.__setattr__(twin, "roots", self.roots)
        object.__setattr__(twin, "holes", self.holes)
        object.__setattr__(twin, "sealed", self.sealed)
        object.__setattr__(twin, "widened", self.widened)
        object.__setattr__(twin, "joined", self.joined)
        object.__setattr__(twin, "_owned", self._owned)
        object.__setattr__(twin, "_ranges_box", self._ranges_box)
        object.__setattr__(twin, "_sorted_roots", self._sorted_roots)
        object.__setattr__(twin, "_road_owners", self._road_owners)
        object.__setattr__(twin, "_span_pieces", self._span_pieces)
        return twin

    def restates(self, other: Rights) -> bool:
        """Whether these rights are *other* at another level: the same spans, arms, roots, holes and seal."""
        return (
            self.spans is other.spans
            and self.owner_arms is other.owner_arms
            and self.holes is other.holes
            and self.sealed is other.sealed
            and self.roots == other.roots
        )

    def sealed_at(self, prefix: str) -> Rights:
        """These rights with *prefix* and everything beneath it sealed: out of the spans, the roots and every floor.

        A grant at the root or at *prefix* then covers nothing at or
        beneath *prefix*, and the paths beside it, ``/tmp-x`` and
        ``/tmp0`` beside ``/tmp``, are held as before.
        """
        region = cover(prefix)
        roots = tuple(root for root in self.roots if not covers(prefix, root))
        return Rights(
            self.level,
            subtract(self.spans, region),
            self.owner_arms,
            roots,
            self.holes,
            union(self.sealed, region),
            self.widened,
            subtract(self.joined, region),
        )

    def unstored_at(self, prefix: str) -> Rights:
        """These rights, *prefix* and everything beneath it named as held by no stored row.

        The spans hold the prefix already: only :attr:`widened` changes, so a
        statement that reads the stored rows itself is told of it as a value.
        """
        return Rights(
            self.level,
            self.spans,
            self.owner_arms,
            self.roots,
            self.holes,
            self.sealed,
            union(self.widened, cover(prefix)),
            self.joined,
        )

    def with_folder(self, folder: str, *, itself: bool) -> Rights:
        """These rights joined with one folder: everything beneath *folder*, and the folder too when *itself*.

        The one or two spans are inserted at their place in the sorted
        spans and *folder* joins the roots, so the names on the road to
        it are shown and nothing else of them is. The owned sets are
        shared: a folder lies inside the sealed region, which no owner
        floor reaches.
        """
        own = ((folder, folder + _NEXT), (folder + "/", folder + "0")) if itself else ((folder + "/", folder + "0"),)
        at = bisect_left(self.spans, own[0])
        after = at == 0 or self.spans[at - 1][1] < own[0][0]
        before = at == len(self.spans) or own[-1][1] < self.spans[at][0]
        if after and before:
            spans = RangeSet((*self.spans[:at], *own, *self.spans[at:]))
        else:
            spans = union(self.spans, RangeSet(own))
        roots = tuple(sorted({*self.roots, folder}, key=_tree_order_key))
        joined = Rights.__new__(Rights)
        object.__setattr__(joined, "level", self.level)
        object.__setattr__(joined, "spans", spans)
        object.__setattr__(joined, "owner_arms", self.owner_arms)
        object.__setattr__(joined, "roots", roots)
        object.__setattr__(joined, "holes", self.holes)
        object.__setattr__(joined, "sealed", self.sealed)
        object.__setattr__(joined, "widened", self.widened)
        object.__setattr__(joined, "joined", union(self.joined, RangeSet(own)))
        object.__setattr__(joined, "_owned", self._owned)
        object.__setattr__(joined, "_ranges_box", [None])
        object.__setattr__(joined, "_sorted_roots", None)
        object.__setattr__(joined, "_road_owners", self._road_owners)
        object.__setattr__(joined, "_span_pieces", None)
        return joined

    @property
    def need(self) -> Rank:
        """The rank a row's everyone level must reach to pass on its own."""
        return LEVEL_RANK[self.level]

    @property
    def whole(self) -> bool:
        return self.spans == FULL

    @property
    def empty(self) -> bool:
        """Whether the everyone level alone decides every row: no span, no owner arm and no sealed region."""
        return not self.spans and not self.owner_arms and not self.sealed

    @property
    def unlabelled(self) -> RangeSet:
        """Where a stored label admits nothing: the holes of a relabel in flight and the sealed region."""
        return union(self.holes, self.sealed) if self.sealed else self.holes

    def sorted_roots(self) -> tuple[str, ...]:
        """``roots`` in bytewise order (excluding root), cached for bisect lookups."""
        if self._sorted_roots is None:
            ordered = tuple(sorted(prefix for prefix in self.roots if prefix != ROOT))
            object.__setattr__(self, "_sorted_roots", ordered)
        assert self._sorted_roots is not None
        return self._sorted_roots

    def span_pieces(self) -> Pieces:
        """``spans`` as path pieces, cached without forcing full owner-subtracted range compilation."""
        if self._span_pieces is None:
            computed = pieces(self.spans) if self.spans else Pieces((), ())
            object.__setattr__(self, "_span_pieces", computed)
        assert self._span_pieces is not None
        return self._span_pieces

    def hole_pieces(self) -> Pieces:
        """The unlabelled region as path pieces, without forcing full range compilation."""
        holes = self.unlabelled
        if not holes:
            return Pieces((), ())
        return pieces(holes)

    def owner_road_pieces(self) -> tuple[tuple[str, Pieces], ...]:
        """Each owner arm's pieces less the sealed region, without subtracting spans (for road checks)."""
        if self._road_owners is None:
            computed = tuple((arm.owner, pieces(self._owned[arm.owner])) for arm in self.owner_arms)
            object.__setattr__(self, "_road_owners", computed)
        assert self._road_owners is not None
        return self._road_owners

    def covers(self, path: str) -> bool:
        """Whether the spans cover *path*."""
        return contains(self.spans, path)

    def reaches(self, path: str, everyone_level: int) -> bool:
        """Whether *path* passes by the everyone level there or by the spans — what a creation is judged by.

        The level does not count for a path in the sealed region.
        """
        return (everyone_level >= self.need and not contains(self.sealed, path)) or self.covers(path)

    def judged_by_rows(self, paths: Iterable[str]) -> set[str]:
        """The *paths* whose road the stored rows alone decide: the grants, the owners and the labels as they stand.

        A path is left out when the spans cover it, or when it or
        anything beneath it lies where the final rights differ from the
        rows: a region a relabel in flight widens or leaves unlabelled,
        the sealed region, or a folder joined after the seal. A
        statement that settles roads from the rows is right for the
        paths returned and is not asked about the others.
        """
        restated = union(union(self.unlabelled, self.widened), self.joined)
        return {
            path
            for path in paths
            if not contains(self.spans, path) and not (restated and intersect(cover(path), restated))
        }

    def covers_subtree(self, path: str) -> bool:
        """Whether the spans cover *path* and everything beneath it, no gap inside."""
        return all(_contains_span(self.spans, lo, hi) for lo, hi in cover(path))

    def admits(self, path: str, owner_id: str | None, everyone_level: int) -> bool:
        """Whether the row at *path*, owned by *owner_id* and labelled *everyone_level*, passes — the one authority.

        *everyone_level* is the row's stored label: it decides unless the
        path lies in a hole, where only the spans and the owner floor do,
        or in the sealed region, where only the spans do.
        """
        if everyone_level >= self.need and not contains(self.unlabelled, path):
            return True
        if self.covers(path):
            return True
        if owner_id is None:
            return False
        owned = self._owned.get(owner_id)
        return owned is not None and contains(owned, path)

    def ranges(self) -> Ranges:
        """These rights as path pieces, computed once: the spans', each owner arm's by owner, and the holes'.

        Inside a hole the label is ignored, so the parts of the spans and
        of each owner arm that lie in one are carried separately: they
        admit a row whose label would otherwise have placed it in the
        everyone leg. The sealed region is handed over with the holes,
        so a statement reads the two as one.
        """
        found = self._ranges_box[0]
        if found is None:
            holes = self.unlabelled
            owners: list[tuple[str, Pieces]] = []
            holed_owners: list[tuple[str, Pieces]] = []
            for arm in self.owner_arms:
                disjoint = subtract(self._owned[arm.owner], self.spans) if self.spans else self._owned[arm.owner]
                owners.append((arm.owner, pieces(disjoint)))
                if holes:
                    holed = pieces(intersect(disjoint, holes))
                    if holed.points or holed.opens:
                        holed_owners.append((arm.owner, holed))
            found = Ranges(
                pieces(self.spans),
                tuple(owners),
                pieces(holes) if holes else Pieces((), ()),
                pieces(intersect(self.spans, holes)) if holes else Pieces((), ()),
                tuple(holed_owners),
            )
            self._ranges_box[0] = found
        return found


# ---------------------------------------------------------------------------
# Rights as path pieces
# ---------------------------------------------------------------------------


class Pieces(NamedTuple):
    """Rows matched exactly (``path = p``) or strictly between two bounds (``lo < path < hi``).

    Sorted and disjoint, in bytewise order — which is code point order,
    the order UTF-8 preserves. Every bound is ``/``, ``0``, or a stored
    prefix ``p``, ``p/`` or ``p0``: never a path plus a low byte, which
    Postgres refuses.
    """

    points: tuple[str, ...]
    opens: tuple[Open, ...]


class Ranges(NamedTuple):
    """One authority's rights as pieces: the spans', each member's owner arm's, and the holes'.

    ``holes`` is where the stored label is ignored; ``holed_arms`` and
    ``holed_owners`` are the spans' and each owner arm's parts inside
    it. All three are empty outside a relabel.
    """

    arms: Pieces
    owners: tuple[tuple[str, Pieces], ...]
    holes: Pieces = Pieces((), ())
    holed_arms: Pieces = Pieces((), ())
    holed_owners: tuple[tuple[str, Pieces], ...] = ()


def pieces(spans: tuple[Span, ...]) -> Pieces:
    """*spans* as exact paths and open ranges, with no sentinel in any bound.

    Per span ``[lo, hi)``: ``hi == lo + "\\x00"`` is the exact path ``lo``.
    A lower bound ending in the sentinel is the path just above
    ``lo[:-1]``, so the open range starts (exclusively) at ``lo[:-1]``; a
    lawful ``lo`` is a point beside the open range; one ending in ``/``
    names no row, so it bounds the range as it is. An upper bound ending
    in the sentinel means the span runs *through* ``hi[:-1]``: the open
    range ends there and ``hi[:-1]`` is a point — a merge produces this
    edge whenever a subtree ends where its sibling begins (``/v1`` beside
    ``/v10``).

        pieces(subtract(cover("/a"), cover("/a/b")))
        # Pieces(points=('/a', '/a/b0'), opens=(('/a/', '/a/b'), ('/a/b', '/a/b/'), ('/a/b0', '/a0')))
    """
    points: list[str] = []
    opens: list[Open] = []
    for lo, hi in spans:
        if hi == lo + _NEXT:
            points.append(lo)
            continue
        low = lo[:-1] if lo.endswith(_NEXT) else lo
        if low == lo and (lo == ROOT or not lo.endswith("/")):
            points.append(lo)
        high = hi[:-1] if hi.endswith(_NEXT) else hi
        opens.append((low, high))
        if high != hi:
            points.append(high)
    return Pieces(tuple(points), tuple(opens))


# ---------------------------------------------------------------------------
# The resolver
# ---------------------------------------------------------------------------


def resolve(
    closures: GroupClosures,
    rows: Sequence[GrantRow],
    level: GrantLevel,
    *,
    owner_floor: bool = True,
    pending: Iterable[str] = (),
) -> Rights:
    """An authority's rights at *level*, from its members' group closures and the rows.

    *closures* maps each subject's ``sub`` to every group it belongs to,
    directly or by nesting, and names at least one subject; *rows* holds
    every row that names a subject or one of their groups, keyed by
    ``(principal_id, path_prefix)``. Per member: the union of its own and
    its groups' rows at *level*, then the meet across members. The owner
    floor gives each member one owner arm — the other members' meet,
    trimmed to what the shared prefixes do not already cover;
    *owner_floor* is off for an authority that owns nothing (anonymous).

    An everyone row is ignored — the everyone level is read off each
    entry row instead — except at a prefix in *pending*, a posture row
    whose relabel has not settled: *rows* then also holds every everyone
    row beneath it, and the region it is rewriting joins the spans when
    its level reaches *level* and the holes otherwise
    (:func:`inflight_regions`).
    """
    assert closures, "an authority names at least one subject"
    need = LEVEL_RANK[level]
    postures = postures_of(rows)
    by_principal: dict[str, list[str]] = {}
    for row in rows:
        if row.principal_id != EVERYONE_NAME and LEVEL_RANK[row.level] >= need:
            by_principal.setdefault(row.principal_id, []).append(row.path_prefix)
    members = list(closures)
    covering = [minimise(p for pid in (sub, *closures[sub]) for p in by_principal.get(pid, ())) for sub in members]
    shared = meet_all(covering)
    unsettled = sorted(pending)
    if unsettled:
        inflight = inflight_regions(postures, unsettled, need)
        spans = union(cover_all(shared), inflight.widened) if inflight.widened else cover_all(shared)
    else:
        inflight = Inflight(NO_SPANS, NO_SPANS)
        spans = cover_all(shared)
    if spans == FULL:
        return Rights.everything(level)
    owner_arms: list[OwnerArm] = []
    if owner_floor:
        if len(members) == 1:
            trimmed = _uncovered(ROOT_COVERING, shared)
            if trimmed:
                owner_arms.append(OwnerArm(members[0], trimmed))
        else:
            for sub, rest in zip(members, _meet_all_but_each(covering), strict=True):
                trimmed = _uncovered(rest, shared)
                if trimmed:
                    owner_arms.append(OwnerArm(sub, trimmed))
    if unsettled:
        widening = [prefix for prefix in unsettled if LEVEL_RANK[postures[prefix]] >= need]
        roots = _roots(spans, (*shared, *widening))
    else:
        roots = tuple(shared)
    return Rights(level, spans, tuple(owner_arms), roots, inflight.narrowed, widened=inflight.widened)


def resolve_rungs(
    closures: GroupClosures,
    rows: Sequence[GrantRow],
    *,
    owner_floor: bool = True,
    pending: Sequence[str] = (),
) -> dict[GrantLevel, Rights]:
    """Compile every grantable rung top-down in one pass over *rows*, aliasing untouched rungs."""
    assert closures, "an authority names at least one subject"
    if pending:
        present = {row.level for row in rows if row.principal_id != EVERYONE_NAME or row.path_prefix in pending}
        by_rung: dict[GrantLevel, Rights] = {}
        above: Rights | None = None
        for level in reversed(GRANTABLE_LEVELS):
            if above is None or level in present:
                above = resolve(closures, rows, level, owner_floor=owner_floor, pending=pending)
            else:
                above = above.at_level(level)
            by_rung[level] = above
        return by_rung

    # No inflight relabels: partition principal grants once by level and grow coverings top-down.
    by_level: dict[GrantLevel, dict[str, list[str]]] = {}
    for row in rows:
        if row.principal_id != EVERYONE_NAME:
            by_level.setdefault(row.level, {}).setdefault(row.principal_id, []).append(row.path_prefix)

    members = list(closures)
    member_ids = [(sub, (sub, *closures[sub])) for sub in members]
    acc_covering: list[Covering] = [NO_PREFIXES for _ in members]
    by_rung = {}
    above = None
    for level in reversed(GRANTABLE_LEVELS):
        added = by_level.get(level)
        if above is not None and added is None:
            above = above.at_level(level)
            by_rung[level] = above
            continue
        if added is not None:
            for idx, (_sub, pids) in enumerate(member_ids):
                new_prefixes = [p for pid in pids for p in added.get(pid, ())]
                if new_prefixes:
                    acc_covering[idx] = minimise((*acc_covering[idx], *new_prefixes))
        shared = meet_all(acc_covering)
        spans = cover_all(shared)
        if spans == FULL:
            above = Rights.everything(level)
        else:
            owner_arms: list[OwnerArm] = []
            if owner_floor:
                if len(members) == 1:
                    trimmed = _uncovered(ROOT_COVERING, shared)
                    if trimmed:
                        owner_arms.append(OwnerArm(members[0], trimmed))
                else:
                    for sub, rest in zip(members, _meet_all_but_each(acc_covering), strict=True):
                        trimmed = _uncovered(rest, shared)
                        if trimmed:
                            owner_arms.append(OwnerArm(sub, trimmed))
            above = Rights(level, spans, tuple(owner_arms), tuple(shared), NO_SPANS)
        by_rung[level] = above
    return by_rung


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _up_to(path: str) -> RangeSet:
    """Every path at or before *path*: one span from the root through it."""
    return RangeSet(((ROOT, path + _NEXT),))


def _posture_children(postures: PostureRows) -> dict[str, list[str]]:
    """Each posture prefix's nearest posture rows beneath it, the prefixes in tree order.

    A stack over the tree-ordered prefixes finds every row's nearest
    posture parent in one pass.
    """
    ordered = sorted(postures, key=_tree_order_key)
    children: dict[str, list[str]] = {prefix: [] for prefix in ordered}
    stack: list[str] = []
    for prefix in ordered:
        while stack and not covers(stack[-1], prefix):
            stack.pop()
        if stack:
            children[stack[-1]].append(prefix)
        stack.append(prefix)
    return children


def _contains_span(spans: tuple[Span, ...], lo: str, hi: str) -> bool:
    """Whether ``[lo, hi)`` lies whole inside one span; on the base tuple, as :func:`contains` is."""
    i = bisect_left(spans, (lo + _NEXT,)) - 1
    return i >= 0 and spans[i][0] <= lo and hi <= spans[i][1]


def _meet_all_but_each(sets: Sequence[Covering]) -> list[Covering]:
    """For each covering, the meet of every other one — prefix and suffix meets, three per set."""
    before = [ROOT_COVERING]
    for prefixes in sets[:-1]:
        before.append(meet(before[-1], prefixes))
    after = [ROOT_COVERING]
    for prefixes in reversed(sets[1:]):
        after.append(meet(prefixes, after[-1]))
    return [meet(before[i], after[len(sets) - 1 - i]) for i in range(len(sets))]


def _uncovered(prefixes: Covering, by: Covering) -> Covering:
    """The prefixes of *prefixes* that no prefix of *by* covers, in tree order."""
    if not by:
        return prefixes
    out: list[str] = []
    j = -1
    n_by = len(by)
    by_keys = [_tree_order_key(p) for p in by]
    for prefix in prefixes:
        key = _tree_order_key(prefix)
        while j + 1 < n_by and by_keys[j + 1] <= key:
            j += 1
        if j < 0 or not covers(by[j], prefix):
            out.append(prefix)
    return Covering(tuple(out))


def _roots(spans: RangeSet, candidates: Iterable[str]) -> tuple[str, ...]:
    """The covered *candidates* whose parent is not covered, in tree order.

    A hidden directory with a visible row beneath it is a proper ancestor
    of one of these, so they are what the road is computed from.
    """
    return tuple(
        p for p in sorted(set(candidates), key=_tree_order_key) if p == ROOT or not contains(spans, parent_of(p))
    )
