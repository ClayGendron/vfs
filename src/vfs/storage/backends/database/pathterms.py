"""Glob text to nomination terms — the term compiler and the allow-list seam.

The compiler turns each admission glob's canonical anchored form, per
brace expansion arm, into the facts nomination can use: literal path
components in directory position each contribute one **segment term**
(a lookup key into the segment posting table), and the arm's tail
contributes **column predicates** — the derived-extension fact and a
basename literal or stem-prefix name fact — for SQL pushdown into the
candidate fetch. Wildcard and class components contribute nothing.
An arm literal in every component, with a directory above its leaf,
also names its one path: ``/src/app`` from a root, or a caller's own
``/src/app/main.py``.

Soundness is the one law every product obeys: a path matched by the
glob necessarily has every literal directory component among its
ancestor segments, its derived extension (or dot-suffix name) where
the tail pins one, and its leaf name equal to or prefixed by the
tail's literal — so the term conjunction **over-approximates** the
glob, position and order staying the compiled authority's job. A
literal arm's path is exact rather than a superset: the language has
no escape and matches case-sensitively, so the arm matches the one
path equal to its text.
Nomination built on these terms may over-nominate and never
under-nominates; every survivor is re-checked by the compiled
``GlobFilter``. Exclusion channels never enter this module — pruning
by a superset of an exclusion would under-nominate — so the seam has
no exclusion input at all.

The allow-list: the admissions channel is an OR, so the entry-id set
is the union of per-arm sets, and it exists only while *every* arm
carries at least one segment term. One arm without segment terms
voids pruning for the whole call (its ``ext``/``name`` facts remain
compiled here for the fetch pushdown). A top-level literal such as
``/Makefile`` is such an arm on purpose: a top-level directory is the
widest scope there is, and bounding it would hold that scope's ids in
memory where the call otherwise holds none. Ids are the entries-table
surrogate ids — the doc-id space the gram postings already speak. A
literal arm is found by its path: every literal arm of the call shares
one membership on the entries table's ``path``, so a scoped call pays
for its root's own row and never for the root's parent. Every other
arm is found through the segment posting table, one rarest-first
self-join per arm, so only each arm's intersection ever leaves the
database; a term that posts nothing yields an honestly empty arm.

Known profile, acknowledged: the union materializes in Python as id
sets, so its memory is corpus-width when the scope is — measured
~10 MB and sub-second at the linux benchmark's scale, ~103 MB traced
peak (+360 MB RSS) and ~5.5 s at a 1M-entry scope — before any
downstream budget can truncate. This is a suboptimality, not a limit:
no corpus size is refused. The named future direction is pushing the
allow-list join into the candidate fetch as a SQL predicate (temp
table, VALUES join, or array by dialect), activated if a workload
shows corpus-width scopes under tight budgets.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Final, NamedTuple

from sqlalchemy import func, select

from vfs.pattern_matching import canonical_pattern, derive_ext, expand_pattern
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.membership import membership

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.deadline import Deadline
    from vfs.models.rows import VFSTables
    from vfs.pattern_matching import DerivedExt
    from vfs.storage.backends.database.dialects import DialectProfile

# Characters that make a pattern component non-literal: wildcards and
# the class opener (an unclosed "[" reads literally, but conservatively
# dropping the term only widens the superset).
_PATTERN_CHARS: Final = frozenset("*?[")

# Rarest-first join width — like the gram ladder's, selectivity
# saturates fast; dropping the commonest terms only widens the superset.
_INTERSECT_TERMS: Final = 4

DocIds = Annotated[list[int], "sorted entries-table surrogate ids - the posting doc-id space"]


class NameFact(NamedTuple):
    """The leaf-name fact an arm's tail pins.

    ``prefix=False`` pins the whole name (``name = text``);
    ``prefix=True`` pins a literal head (``name LIKE text%``, sargable
    on the bytewise column).
    """

    text: str
    prefix: bool


@dataclass(frozen=True)
class ArmTerms:
    """One brace-free arm's nomination terms — always an over-approximation.

    ``segments`` are the literal directory-position components — every
    match carries each of them among its ancestor segments.  ``ext``
    and ``name`` are the tail's column facts for SQL pushdown.  An arm
    with no segment terms cannot be bounded by the posting table
    (``segment_bounded`` false) and voids the channel's allow-list.

    ``literal_path`` is the arm's canonical text when every component,
    the leaf included, is literal and a directory stands above the leaf;
    ``None`` otherwise. Such an arm matches the one path equal to its
    text, since the language has no escape and matches case-sensitively,
    so the allow-list finds its rows by that path and not its segments.
    A top-level literal (``/Makefile``) has no segment term and names no
    path: it stays unbounded, as every arm without a segment term does.
    """

    pattern: str
    segments: frozenset[str]
    ext: DerivedExt | None
    name: NameFact | None
    literal_path: str | None

    @property
    def segment_bounded(self) -> bool:
        return bool(self.segments)


@dataclass(frozen=True)
class ChannelTerms:
    """The admissions channel compiled: an OR of arms, deduped in order.

    ``prunable`` is the allow-list's existence condition: at least one
    arm, and every arm segment-bounded — one unbounded arm voids
    pruning for the call, because the union would be unbounded.
    """

    arms: tuple[ArmTerms, ...]

    @property
    def prunable(self) -> bool:
        return bool(self.arms) and all(arm.segment_bounded for arm in self.arms)


# ---------------------------------------------------------------------------
# Term compilation — glob text to (segments, predicates)
# ---------------------------------------------------------------------------


def compile_terms(pattern: str) -> tuple[ArmTerms, ...]:
    """Compile one defect-free admission glob, one ``ArmTerms`` per brace arm.

    Input contract matches :func:`~vfs.pattern_matching.compile_glob`:
    the pattern is defect-gated upstream. Callers that pre-expand
    braces lose nothing — a brace-free pattern is its own single arm.
    """
    return tuple(_arm_terms(arm) for arm in expand_pattern(pattern))


def leaf_name_fact(pattern: str) -> NameFact | None:
    """The name fact of one canonical, brace-free pattern's leaf: a whole literal, a literal head, or nothing."""
    return _name_fact(pattern.rsplit("/", 1)[-1])


def compile_channel(patterns: Sequence[str]) -> ChannelTerms:
    """Compile the whole admissions channel, patterns and arms deduped in order."""
    arms: dict[ArmTerms, None] = {}
    for pattern in dict.fromkeys(patterns):
        for arm in compile_terms(pattern):
            arms.setdefault(arm)
    return ChannelTerms(arms=tuple(arms))


# ---------------------------------------------------------------------------
# The allow-list seam — entry-id sets from the compiled channel
# ---------------------------------------------------------------------------


async def allow_list_ids(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    channel: ChannelTerms,
    *,
    fan_arms: int,
    deadline: Deadline,
) -> DocIds | None:
    """The channel's nomination allow-list, or ``None`` when pruning is void.

    ``None`` — never an empty list — means the channel cannot bound
    nomination: no admission glob at all, or some arm without a segment
    term. Otherwise the union over arms of each arm's ids, returned
    sorted and deduped in the surrogate doc-id space. The set is a
    superset by law — ``ext``/``name`` facts and the compiled authority
    narrow later.

    The statements run in a fixed order: the count, the lookup, the
    joins. The literal arms (``literal_path`` set) take no part in the
    count; all of them resolve together as one membership on the
    entries table's ``path``, chunked by *membership_budget* — every
    row at each path, deleted rows included, since the fetch keeps the
    side the call searches. A root's own row so costs one index seek,
    never its parent's subtree. Every other arm resolves by its segment
    postings: one grouped count prices their terms first (an indexed
    aggregate, no ids shipped), a zero-count term empties its arm
    without a fetch, and each surviving arm resolves as **one**
    rarest-first self-join on the segment table — the engine walks the
    rarest term's posting and probes the ``(segment, entry_id)`` key for
    the rest, so only the intersection ever crosses the wire.

    The work is bounded twice: a channel wider than *fan_arms* voids
    pruning outright — the joins spend one statement per arm, so their
    count would otherwise grow with caller input; the figure is the
    caller's channel fan, derived once from the dialect's arm budget —
    and *deadline* is consulted before each chunk of the lookup and
    before each join. Both bounds void whole — a partial union would
    under-nominate, the forbidden false negative.
    """
    if not channel.prunable or len(channel.arms) > fan_arms:
        return None
    paths = [arm.literal_path for arm in channel.arms if arm.literal_path is not None]
    joined = [arm for arm in channel.arms if arm.literal_path is None]
    # Single-term arms need no ordering and no count: their join is
    # already minimal, and a dead term comes back honestly empty.
    counts: dict[str, int] | None = None
    if any(len(arm.segments) > 1 for arm in joined):
        terms = {term for arm in joined for term in arm.segments}
        counts = await _term_counts(session, tables, profile, membership_budget, terms)
    admitted: set[int] = set()
    for chunk in chunked(paths, membership_budget):
        if deadline.expired():
            return None
        admitted |= await _path_ids(session, tables, profile, chunk)
    for arm in joined:
        if deadline.expired():
            return None
        if counts is not None and not all(counts[term] for term in arm.segments):
            continue
        admitted |= await _arm_ids(session, tables, arm, counts)
    return sorted(admitted)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _arm_terms(arm: str) -> ArmTerms:
    """One brace-free arm's terms off its canonical anchored form."""
    canonical = canonical_pattern(arm)
    if "/" in canonical:
        components = canonical.split("/")
        directories = components[1:-1]
        leaf = components[-1]
    else:
        # A floating name-arm pattern matches leaf names at any depth.
        directories = []
        leaf = canonical
    segments = frozenset(component for component in directories if _is_literal(component))
    literal = bool(directories) and all(_is_literal(component) for component in (*directories, leaf))
    return ArmTerms(
        pattern=canonical,
        segments=segments,
        ext=derive_ext(canonical),
        name=_name_fact(leaf),
        literal_path=canonical if literal else None,
    )


def _is_literal(component: str) -> bool:
    return bool(component) and not (_PATTERN_CHARS & set(component))


def _name_fact(leaf: str) -> NameFact | None:
    """The leaf's name fact: a whole literal, a literal head, or nothing.

    ``**`` spans whole segments and pins no name; a leaf with no
    literal head pins nothing. The head stops at the first wildcard or
    class opener — a class matching one literal character is treated
    as a wildcard, which only widens the superset.
    """
    if leaf == "**":
        return None
    if _is_literal(leaf):
        return NameFact(text=leaf, prefix=False)
    head = leaf[: min(index for index, char in enumerate(leaf) if char in _PATTERN_CHARS)]
    if not head:
        return None
    return NameFact(text=head, prefix=True)


async def _term_counts(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, terms: set[str]
) -> dict[str, int]:
    """``term → posting row count``, one grouped indexed aggregate per chunk.

    A term the table has never seen counts zero — its arm is honestly
    empty and never pays a fetch.
    """
    segments = tables.segments
    counts = dict.fromkeys(terms, 0)
    for chunk in chunked(sorted(terms), membership_budget):
        stmt = (
            select(segments.c.segment, func.count())
            .where(membership(segments.c.segment, chunk, profile))
            .group_by(segments.c.segment)
        )
        for segment, count in await session.execute(stmt):
            counts[segment] = count
    return counts


async def _path_ids(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, paths: Sequence[str]
) -> set[int]:
    """The doc ids of every row at one of *paths*, whatever its side: one membership on the indexed ``path``.

    No liveness term: a lookup with none cannot drop a row, and the
    candidate fetch keeps the side the call searches, as it does for the
    deleted rows a segment join returns.
    """
    entry = tables.entry
    stmt = select(entry.c.id).where(membership(entry.c.path, paths, profile))
    return {row.id for row in await session.execute(stmt)}


async def _arm_ids(session: AsyncSession, tables: VFSTables, arm: ArmTerms, counts: dict[str, int] | None) -> set[int]:
    """One arm's doc ids: a single rarest-first self-join on the segment table.

    Term order seeds the engines that plan joins in written order with
    the rarest posting as the driving side; width is capped at the
    rarest ``_INTERSECT_TERMS`` — dropped terms only widen the superset.
    *counts* is ``None`` only when every joined arm is single-term:
    nothing to order, nothing to cap.
    """
    segments, entry = tables.segments, tables.entry
    ranked = sorted(arm.segments) if counts is None else sorted(arm.segments, key=lambda term: counts[term])
    ordered = ranked[:_INTERSECT_TERMS]
    anchor = segments.alias()
    joined = anchor.join(entry, anchor.c.entry_id == entry.c.entry_id)
    conditions = [anchor.c.segment == ordered[0]]
    for term in ordered[1:]:
        other = segments.alias()
        joined = joined.join(other, other.c.entry_id == anchor.c.entry_id)
        conditions.append(other.c.segment == term)
    stmt = select(entry.c.id).select_from(joined).where(*conditions)
    return {row.id for row in await session.execute(stmt)}
