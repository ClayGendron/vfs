"""Read-family and glob statement builders for ``DatabaseStorage``.

Column selects narrowed by the caller's projection, reconstructed into
:class:`~vfs.models.EntryRow` rows with an explicit populated mask
(``populated == (requested and servable) + {path, kind, version}``,
fetched-and-null included; a requested field with no backing column is
dropped from the mask, never reported as fetched). Every function takes
the op's live ``AsyncSession`` and only executes SELECTs; none begins
or commits — the protocol method in ``backend.py`` owns its one
transaction.

The shapes: point reads are ``path IN`` column selects, content joined
from the content table, and the fetch and verdict they share with the
listings of ``listings.py`` live here. Glob executes the batched pattern contract: every
pattern contributes one self-contained OR-arm (its sargable ``LIKE``
prefilter with all ext and liveness facts inside the arm), every scope
root one root clause (its strict-descendant ``LIKE``), arms and clauses
chunk by the dialect's budgets in one snapshot, and the compiled
segment-aware patterns (``vfs.pattern_matching``) verify every candidate
authoritatively, in path order on the binary-collated ``path`` column,
byte-identical across engines; a page of it seeks strictly after a key.

A deleted row stays at its path with a tombstone, and every read here
reads around it: a point read classifies a tombstoned row as absent
with the trashed hint, and every glob carries the liveness term.
The ``/.vfs/trash`` head is a view over the tombstoned rows: a target
or pattern under it is stripped to the path it names, the liveness
term flips, and each row answers at its own path with ``deleted_at``
projected. ``/.vfs/trash`` itself is a synthesized directory, never a
stored row.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from pydantic_core import PydanticUndefined
from sqlalchemy import LargeBinary, and_, cast, or_, select, type_coerce

from vfs.deadline import WALL_TIME_BUDGET, Deadline, current_row_ceiling
from vfs.models import CONTENT_KINDS, EntryRow
from vfs.models.rows import ULIDBytes, vid_at
from vfs.offload import judge_rows, wall_truncation
from vfs.paths import (
    ROOT,
    TMP_ROOT,
    TRASH_ROOT,
    Address,
    Path,
    _under_meta_root,
    address_of,
    normalize_ext_channel,
    trash_path_of,
)
from vfs.pattern_matching import (
    ROW_GATE_FIELDS,
    GlobFilter,
    GlobGates,
    PatternError,
    ScopeChannel,
    compile_filter,
    compile_gates,
    composed_pattern,
    derive_ext,
    expand_channel,
)
from vfs.results import ErrorKind, ResultError, Rows, Severity, classified, refused, wrong_kind
from vfs.storage.backends.database import dialects
from vfs.storage.backends.database.addressing import address_channel, literal_prefix
from vfs.storage.backends.database.descent import (
    LIKE_ESCAPE,
    body_join_guard,
    classify_unresolved,
    descendant_filter,
    escape_like,
    liveness_filters,
    reported_path,
    rows_by_path,
    targets_with_ancestors,
)
from vfs.storage.backends.database.dialects import arm_budget, chunked
from vfs.storage.backends.database.keyset import (
    filled,
    first_unjudged,
    keyed,
    merged_statements,
    page_order,
    seek,
    statement_streams,
)
from vfs.storage.backends.database.likes import folded_terms, glob_like
from vfs.storage.backends.database.membership import membership
from vfs.storage.backends.database.pathterms import ChannelTerms, compile_channel
from vfs.storage.backends.database.rights import RIGHTS_FIELDS
from vfs.storage.backends.database.rights_materialization import (
    OVERFLOW_COL,
    ROAD_CONFIRMED_COL,
    ROAD_HINT_COL,
    road_hint_column,
    visible_children_select,
)
from vfs.storage.backends.database.slices import cut_projection_columns
from vfs.storage.grants import LEVEL_RANK

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from concurrent.futures import Executor

    from sqlalchemy import ColumnElement, FromClause, Table
    from sqlalchemy.engine import RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.models.rows import EntryId, VFSTables
    from vfs.ops import ByteRange
    from vfs.pattern_matching import Body, GlobChannel
    from vfs.storage.backends.database.dialects import BodySlice, DialectProfile
    from vfs.storage.backends.database.rights import Visibility
    from vfs.vid import Vid, VidMint

# Entry-row fields served directly by entries-table columns (the two
# vocabularies share these names by construction). A file's current version
# label IS its version (one per-entry sequence); version_number surfaces
# only on Version rows, never from the entries table.
ENTRY_OBSERVATION_FIELDS: Final[frozenset[str]] = frozenset(
    {"path", "kind", "version", "content_hash", "mime_type", "size_bytes", "executable"}
    | {"source", "render_status", "created_at", "updated_at", "deleted_at"},
)

# The entry-row fields homed in a body table, served only by the verbs
# that carry bodies: ``content`` by default, ``data`` only when projected.
BODY_FIELDS: Final[frozenset[str]] = frozenset({"content", "data"})

# Entry-row fields worked out from a fetched row, with no column of their own: the
# vid is minted from the entry id, selected as its stored bytes, and the version.
DERIVED_FIELDS: Final[frozenset[str]] = frozenset({"vid"})

# Identity fields every entry row carries regardless of projection.
ALWAYS_ON_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind", "version", "vid"})

# The label the entry id's stored bytes are selected under, for the mint.
ENTRY_KEY: Final = "entry_key"
BODY_PRESENT: Final = "body_present"
"""The label of a ranged read's body-row key: null when no body row joined, since a slice cannot tell."""

# What a row shows to a caller holding ``list`` on it — a granted ``list``
# row or a directory only on the road: its name and kind, nothing else.
LIST_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind"})
ROAD_FIELDS: Final = LIST_FIELDS

_BARE_CONTENT_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind", "populated"})
_BARE_NON_CONTENT_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind", "size_bytes", "executable", "populated"})
_ENTRY_ROW_DEFAULTS: Final[dict[str, Any]] = {
    name: field.default for name, field in EntryRow.model_fields.items() if field.default is not PydanticUndefined
}


# ---------------------------------------------------------------------------
# Projection
# ---------------------------------------------------------------------------


def effective_columns(columns: frozenset[str] | None, *, content: bool) -> frozenset[str]:
    """The entry-row fields this op fetches — also the populated mask.

    ``None`` means no push-down: every entry-backed field (plus content
    when the verb carries it; never the bytes, which only an explicit
    projection fetches). A concrete projection narrows to the
    requested ∩ servable fields, identity fields always on; a requested
    field with no backing column yet is simply not in the mask.
    """
    if columns is None:
        fetched = set(ENTRY_OBSERVATION_FIELDS | DERIVED_FIELDS)
        if content:
            fetched.add("content")
        return frozenset(fetched)
    fetched = set((columns & ENTRY_OBSERVATION_FIELDS) | ALWAYS_ON_FIELDS)
    if content:
        fetched |= columns & BODY_FIELDS
    return frozenset(fetched)


# ---------------------------------------------------------------------------
# Row screening — the fetch and the verdict point reads and listings share
# ---------------------------------------------------------------------------


class Fetched(NamedTuple):
    """The point fetch: the row each target addresses, keyed by the target, and every row fetched, by stored path.

    *rows* are the live rows of every target and its ancestors; *gone* the
    newest deleted row at each stored path of a trash-view target and of
    its ancestors.
    """

    by_target: dict[str, RowMapping]
    rows: dict[str, RowMapping]
    gone: dict[str, RowMapping]


async def mappings_by_path(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    fetched: frozenset[str],
    *,
    with_entry_id: bool,
    judged: bool = False,
    checked: bool = False,
    span: ByteRange | None = None,
    view: Visibility | None = None,
    road_hint: bool = False,
) -> Fetched:
    """One bounded fetch a side for the batch and its ancestor chain; *judged* rows carry the rights fields.

    Every row carries its tombstone beside *fetched*. A live target reads
    the live side; a trash-view target reads the newest deleted row at
    the path beneath the head, the one the view shows, and the deleted
    side is read only when a target addresses it. The targets' ancestors
    ride in the same fetch, so the descent ladder classifies every miss
    from it, and only a refusal asks for the trashed hint.
    A *checked* fetch carries what the body check reads beside a body; a *span* cuts each body in the engine.
    """
    checks, cut = profile if checked else None, None if span is None else (span, profile.body_slice)
    wanted = fetched | {"deleted_at"}
    addresses = {str(target): address_of(str(target)) for target in targets}
    stored = targets_with_ancestors(Path._brand(address.stored) for address in addresses.values())
    trashed = targets_with_ancestors(Path._brand(a.stored) for a in addresses.values() if a.trashed) - {str(ROOT)}
    guard, guard_binds = _read_body_guard(
        tables.entry, view, addresses, fetched, profile, membership_budget, max(len(stored), len(trashed))
    )
    columns, source = _entry_projection(
        tables, wanted, with_entry_id=with_entry_id, checked=checks, cut=cut, body_guard=guard
    )
    if judged:
        columns = [*columns, *(tables.entry.c[field] for field in sorted(RIGHTS_FIELDS))]
    entry, budget = tables.entry, max(1, membership_budget - guard_binds)
    live_columns = columns
    live_budget = budget
    if road_hint and view is not None and view.materialized is not None and view.derives_road:
        live_columns = [*columns, road_hint_column(entry, tables, view.materialized)]
        live_budget = max(1, budget - 3)
    rows = await rows_by_path(session, entry, stored, live_columns, profile, live_budget, side="live", source=source)
    newest = partial(rows_by_path, session, entry, trashed, columns, profile, budget, side="newest_deleted")
    gone = await newest(source=source) if trashed else {}
    by_target = {
        key: side[address.stored]
        for key, address in addresses.items()
        if address.stored in (side := gone if address.trashed else rows)
    }
    return Fetched(by_target, rows, gone)


async def screen(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    found: Fetched,
    view: Visibility | None,
) -> tuple[dict[str, RowMapping], set[str], dict[Path, ResultError]]:
    """Split fetched targets into shown rows and road directories, and classify the rest.

    A row shows only on the side of the tombstone its target addresses:
    a live target's tombstoned row is a miss, a trash-view target's live
    row a plain one. With no view every row on its side shows; under a
    view a hidden row is a miss too, and a hidden directory shows as a
    bare name when it is on the road. Every miss then climbs the descent
    ladder on its own side, so a hidden row and an absent one answer at
    the same component and the hint rides only on a tombstone the view
    admits. The view's head is synthesized, never fetched: the callers
    answer it themselves.
    """
    candidates: dict[Path, RowMapping] = {}
    unresolved: list[Path] = []
    for target in dict.fromkeys(targets):
        key = str(target)
        if key == TRASH_ROOT:
            continue
        mapping = found.by_target.get(key)
        if mapping is not None and (mapping["deleted_at"] is not None) == address_of(key).trashed:
            candidates[target] = mapping
        else:
            unresolved.append(target)
    road: set[str] = set()
    if view is None:
        shown = {str(target): mapping for target, mapping in candidates.items()}
    else:
        shown = {str(target): mapping for target, mapping in candidates.items() if view.shows(mapping)}
        hidden = {target: address_of(str(target)) for target in candidates if str(target) not in shown}
        for trashed in (False, True):
            stored = {address.stored: target for target, address in hidden.items() if address.trashed == trashed}
            doors = [path for path, target in stored.items() if candidates[target]["kind"] == "directory"]
            if doors and not trashed:
                confirmed = [path for path in doors if candidates[stored[path]].get(ROAD_HINT_COL)]
                road |= {str(stored[path]) for path in confirmed}
                doors = [path for path in doors if not candidates[stored[path]].get(ROAD_HINT_COL)]
            if doors:
                road |= {str(stored[path]) for path in await view.road(session, doors, trashed=trashed)}
        unresolved.extend(target for target in hidden if str(target) not in road)
    entry, budget = tables.entry, membership_budget
    misses = await classify_unresolved(session, entry, profile, budget, found.rows, found.gone, unresolved, view)
    return shown, road, misses


async def admit_live_files(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    targets: Sequence[Path],
    fields: frozenset[str],
    view: Visibility | None,
) -> tuple[dict[Path, RowMapping], dict[Path, ResultError]]:
    """Screen live file *targets* at ``read``, returning admitted mappings and per-target refusals."""
    unique = list(dict.fromkeys(targets))
    live_targets = [target for target in unique if not address_of(str(target)).trashed]
    shown: dict[str, RowMapping] = {}
    road: set[str] = set()
    misses: dict[Path, ResultError] = {}
    if live_targets:
        found = await mappings_by_path(
            session,
            tables,
            profile,
            membership_budget,
            live_targets,
            fields,
            with_entry_id=True,
            judged=view is not None,
        )
        shown, road, misses = await screen(session, tables, profile, membership_budget, live_targets, found, view)

    admitted: dict[Path, RowMapping] = {}
    refusals: dict[Path, ResultError] = {}
    for target in unique:
        key = str(target)
        if address_of(key).trashed:
            refusals[target] = classified(ErrorKind.not_found, target)
        elif target in misses:
            refusals[target] = misses[target]
        elif key in road:
            refusals[target] = wrong_kind("directory", target)
        else:
            mapping = shown[key]
            if mapping["kind"] not in CONTENT_KINDS:
                refusals[target] = wrong_kind(mapping["kind"], target)
            elif view is not None and not view.reads(mapping):
                refusals[target] = classified(ErrorKind.permission_denied, target)
            else:
                admitted[target] = mapping
    return admitted, refusals


def observe_for(view: Visibility | None, mapping: RowMapping, fetched: frozenset[str], mint: VidMint) -> EntryRow:
    """The row whole when *view* reads it (or there is no view), else bare: path and kind, no ``deleted_at``."""
    if view is None or view.reads(mapping):
        return observe(mapping, fetched, mint)
    return bare_observation(reported_path(mapping), mapping["kind"])


def observe(mapping: RowMapping, fetched: frozenset[str], mint: VidMint) -> EntryRow:
    """The fetched row as an entry row, its mask the fields fetched; a deleted row adds ``deleted_at``.

    A deleted row reports its trash path, the address it is read at.
    """
    # A tombstoned row reaches here only through the trash view, which projects when it was deleted.
    if mapping.get("deleted_at") is not None:
        fetched = fetched | {"deleted_at"}
    # Stored paths are canonical by invariant: re-brand, never re-gate.
    values: dict[str, Any] = {field: mapping[field] for field in fetched - DERIVED_FIELDS}
    values["path"] = Path._brand(reported_path(mapping))
    if "vid" in fetched:
        values["vid"] = vid_of(mint, mapping)
    kind = values.get("kind")
    if kind is not None and kind not in CONTENT_KINDS:
        values["size_bytes"] = None
        values["executable"] = None
    values["populated"] = fetched
    return EntryRow.model_construct(_fields_set=set(values), **{**_ENTRY_ROW_DEFAULTS, **values})


def vid_of(mint: VidMint, mapping: Mapping[Any, Any]) -> Vid:
    """The vid of a fetched row: its id's stored bytes where it selected them, else its id's text, at its version."""
    if ENTRY_KEY in mapping:
        return mint.mint(mapping[ENTRY_KEY], mapping["version"])
    return vid_at(mint, mapping["entry_id"], mapping["version"])


def entry_key_column(entry: Table) -> ColumnElement[bytes]:
    """The entry id selected as its 16 stored bytes, under the label the mint reads."""
    return type_coerce(entry.c.entry_id, ULIDBytes()).label(ENTRY_KEY)


def entry_columns(entry: Table, fetched: frozenset[str]) -> list[ColumnElement[Any]]:
    """The entries-table columns that serve the fields in *fetched*, the body fields left to their own tables.

    A derived field selects what it is worked out from: the vid, the id's stored bytes.
    """
    columns: list[ColumnElement[Any]] = [entry.c[field] for field in sorted(fetched - BODY_FIELDS - DERIVED_FIELDS)]
    if "vid" in fetched:
        columns.append(entry_key_column(entry))
    return columns


# ---------------------------------------------------------------------------
# Glob — one OR fan of self-contained pattern arms, compiled authority
# ---------------------------------------------------------------------------

# Ceiling of one arm's non-ext bind slots: the root-row exclusion, the
# prefilter LIKE, the derived-ext pair, the meta-liveness three (its row and
# its subtree's pair), and the kind fact.
ARM_FIXED_BINDS: Final = 8

# Ceiling of one scope root clause's fixed bind slots: the root-row exclusion,
# the strict-descendant pair, the kind fact, the meta-liveness three.
ROOT_ARM_BINDS: Final = 7

# The bind a page's key adds to each arm and each root clause; charged on every streaming call.
PAGE_KEY_BINDS: Final = 1

# The newest-tombstone subquery's LIMIT/OFFSET binds; charged on trashed arms and root clauses.
TRASH_NEWEST_BINDS: Final = 2

# At most this many composed patterns on a side, a scope prefilters as composition did:
# within one statement's measured OR-fan sweet spot, and a tighter fetch than the roots alone.
COMPOSED_PREFILTER_LIMIT: Final = 200

# Ceiling of one channel arm's bind slots: the ext pair and the name fact.
CHANNEL_ARM_BINDS: Final = 3

# What shrinks a storage glob that reached its wall.
GLOB_REFINE_GUIDANCE: Final = "narrow the pattern or its exclusions, add ext filters, or scope with paths"


async def glob_rows(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    executor: Executor,
    *,
    patterns: tuple[str, ...],
    globs_not: tuple[str, ...],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    kind: str | None,
    max_count: int | None,
    columns: frozenset[str] | None,
    wall_seconds: float = WALL_TIME_BUDGET,
    view: Visibility | None = None,
    scope: AdmittedScope | None = None,
    after: Path | None = None,
    limit: int | None = None,
    mint: VidMint,
    fold: bool = False,
) -> Rows[EntryRow]:
    """Rows matching **any** pattern, one snapshot, statements chunked by budget; or one page of them.

    Scoping arrives in one shape. *patterns* and *globs_not* are the
    entry-wide channel, and every root strictly beneath the entry rides
    beside the arms as *scope*, already admitted at the seam (see
    :func:`admit_scope`). The law is the scope's: the arms are judged
    once against each row's remainder under every covering root. The
    prefilter that fetches the candidates is this call's own choice,
    made per side of the tombstone by :meth:`AdmittedScope.composed`.
    Up to the composed prefilter's limit, the side's roots composed with
    the arms join the pattern fan, the tighter fetch. Past it, or with
    no arm, one root clause per root, chunked, fetches the rows strictly
    beneath its root, with the arms' leaf facts beside the OR where the
    profile declares ``scope_facts_beside_fan``. Either plan runs in
    this one call and snapshot beside the entry-wide arms, the
    candidates merged by path, and neither changes an answer that is
    not truncated. So the rule that hides ``/.vfs`` is the law's as well
    as each arm's: a row beneath the meta root is admitted only by a
    pattern or a root that names the meta subtree, whichever arm or
    clause fetched it. Root assertions stay the router's. The
    seam admits the full pattern language through the shared admission
    call (a brace pattern arriving unexpanded alternates, never a
    silent literal), and one refusable pattern refuses the whole call
    before any row is touched. Exclusions never prefilter in SQL — an over-approximating ``NOT
    LIKE`` would wrongly exclude, the forbidden false negative — so
    ``globs_not`` and ``ext_not`` gate candidates beside the compiled
    authority; ``kind`` is an exact fact and rides inside every arm. Under
    a partial *view*, dialects with a range source push
    :meth:`~vfs.storage.backends.database.rights.Visibility.row_predicate`
    onto each statement (admitting hidden directories when directories can
    match, while keeping SQLite's multi-index OR plan intact), and every
    candidate still passes the view in app code — bare where the caller
    holds only ``list``, and a hidden directory matches as a bare name
    only when it is on the road.

    The candidates of each side of the tombstone are judged in one hop
    on *executor*, under a wall of *wall_seconds* read when the call
    starts, so the candidate fetch counts against it. A row the engine
    did not judge before the wall is dropped, since it may match an
    exclusion, and the call carries one ``truncated`` warning; which
    rows are missing then depends on scheduling. *max_count* cuts the
    judged rows by path order, and the warning stays whatever it cuts.

    With *after* or *limit* the call serves one page in path order; the
    storage has refused a page beside *max_count* before any read. The key rides inside every arm and every root
    clause as ``path > :after``, never beside the fan, and each chunk
    statement is a stream ordered by path with its own limit, filled as
    :mod:`~vfs.storage.backends.database.keyset` says. The ``LIKE``
    prefilter over-admits and a pattern with no literal prefix has no
    path range, so a page visits the candidates in its path range, not
    ``limit + 1`` rows: a sparse pattern over a large corpus reads many
    rows per page, as one whole call does, and each candidate about once
    across a listing. One branch per arm, each with its own limit, would
    bound a prefixed arm, and waits for a measured need.

    Under *fold* the patterns and exclusions match under case folding,
    and every root is still read exactly: the side fetches by root
    clauses, never composed, with no fact beside them. A folded arm
    keeps only the facts no fold falsifies (see :func:`folded_terms`),
    so an arm with no scope root, no caseless directory below the root
    and no ``ext=`` reads its side once, filtered by the engine's
    lowering where the profile declares it: rows visited in proportion
    to the side, rows shipped in proportion to what the residual keeps.
    A stored folded name key with its own index is the direction.
    """
    paged = after is not None or limit is not None
    cap = current_row_ceiling()
    streaming = paged or max_count is not None or cap is not None
    try:
        addresses = address_channel("pattern", patterns)
        excluded = address_channel("globs_not", globs_not)
    except PatternError as exc:
        return refused("glob", classified(ErrorKind.invalid, detail=str(exc)))
    deadline = Deadline.after(wall_seconds)
    fetched = effective_columns(columns, content=False)
    entry = tables.entry
    wanted = normalize_ext_channel(ext)
    include_dirs = kind is None or kind == "directory"
    vis_filter = None if view is None else view.row_predicate(include_directories=include_dirs)
    vis_cap = max(0, parameter_budget - ARM_FIXED_BINDS - PAGE_KEY_BINDS - TRASH_NEWEST_BINDS) // 2
    if vis_filter is not None and vis_filter[1] > vis_cap:
        vis_filter = None
    vis_pred, vis_binds = vis_filter if vis_filter is not None else (None, 0)
    effective_budget = parameter_budget - vis_binds
    effective_membership = min(membership_budget, dialects.membership_budget(profile, effective_budget))
    # A pattern under the trash head gates the tombstoned rows at the paths
    # beneath it, every other the live rows; exclusions side the same way.
    sides = {
        trashed: _side_gates(
            addresses, excluded, ext, ext_not, trashed=trashed, scope=side_scope(scope, trashed=trashed), fold=fold
        )
        for trashed in (False, True)
    }
    facts = NO_SCOPE_FACTS
    if scope is not None and (scope.live or scope.trashed) and not fold:
        facts = scope_facts(entry, profile, effective_budget, effective_membership, scope.channel.arms)
    ride = ext_membership(entry, wanted, effective_membership)
    keyed_binds = PAGE_KEY_BINDS if streaming else 0

    # One builder per statement of the fan, so a stream rebuilds its own arms alone at each position it reads from.
    builders: list[Callable[[str | None], ColumnElement[bool]]] = []
    live_arms: list[tuple[GlobFilter, bool, ColumnElement[bool]]] = []
    for trashed, gates in sides.items():
        prefilter = list(gates.admissions)
        composed = None if scope is None or fold else scope.composed(trashed=trashed)
        if composed is not None:
            prefilter += [compile_filter(pattern) for pattern in composed]
        elif scope is not None:
            roots = scope.roots(trashed=trashed)
            side_facts = _fitting_facts(
                entry, profile, effective_budget, effective_membership, facts, wanted, trashed=trashed, keyed=streaming
            )
            per_statement = scope_chunk(
                entry,
                profile,
                effective_budget,
                effective_membership,
                side_facts,
                wanted,
                trashed=trashed,
                keyed=streaming,
            )
            budgets = (effective_budget, effective_membership)
            builders += [
                partial(_scope_where, entry, profile, budgets, part, side_facts, wanted, kind, trashed, streaming)
                for part in chunked(list(roots), per_statement)
            ]
        for glob in prefilter:
            arm = pattern_arm(entry, glob, wanted, profile, effective_membership, kind=kind, trashed=trashed, fold=fold)
            if arm is not None:
                live_arms.append((glob, trashed, arm))
    trash_binds = TRASH_NEWEST_BINDS if any(t for _glob, t, _arm in live_arms) else 0
    chunk = arm_budget(profile, effective_budget, ARM_FIXED_BINDS + ride.binds + keyed_binds + trash_binds)
    arm_parts = list(chunked(live_arms, chunk))
    arm_builders = [
        partial(_arms_where, entry, part, wanted, profile, effective_membership, kind, fold) for part in arm_parts
    ]
    # A statement whose arms span both sides can return a live row and its trash twin; the generation orders them.
    twinned = [len({trashed for _glob, trashed, _arm in part}) == 2 for part in arm_parts]
    twinned += [False] * len(builders)
    builders = [*arm_builders, *builders]
    if vis_pred is not None:
        builders = [partial(_with_visibility, build, vis_pred) for build in builders]

    # name and ext ride for the row-fact gate; the row's mask stays
    # the caller's `fetched`, so a narrow columns= never leaks the ride.
    queried = fetched | ROW_GATE_FIELDS | {"deleted_at"} | (RIGHTS_FIELDS if view is not None else frozenset())
    finished = [True]
    # The first path the batch judged last left unjudged at the wall, on either side: where a page's fill stops.
    cut: list[str | None] = [None]

    async def judged(candidates: Sequence[RowMapping]) -> list[EntryRow]:
        """The candidates the compiled patterns and the view admit, in path order, roads included."""
        cut[0] = None
        matched: dict[str, RowMapping] = {}
        confirmed_roads: set[str] = set()
        hidden: dict[bool, list[str]] = {False: [], True: []}
        for trashed, gates in sides.items():
            side = [mapping for mapping in candidates if (mapping["deleted_at"] is not None) == trashed]
            if not side or not (gates.admissions or gates.scoped):
                continue
            rows = [(mapping["path"], mapping["name"]) for mapping in side]
            verdicts, completed = await judge_rows(executor, gates, rows, deadline=deadline)
            finished[0] = finished[0] and completed
            cut[0] = first_unjudged(cut[0], side, verdicts)
            for mapping, verdict in zip(side, verdicts, strict=True):
                if not gates.admits(verdict, mapping["ext"], marked_only=_under_meta_root(mapping["path"])):
                    continue
                if view is None or view.shows(mapping):
                    matched.setdefault(reported_path(mapping), mapping)
                elif mapping["kind"] == "directory":
                    if not trashed and mapping.get(ROAD_CONFIRMED_COL):
                        confirmed_roads.add(mapping["path"])
                    else:
                        hidden[trashed].append(mapping["path"])
        observed = {path: observe_for(view, mapping, fetched, mint) for path, mapping in matched.items()}
        observed |= {path: road_observation(path) for path in confirmed_roads}
        for trashed, paths in hidden.items():
            if view is not None and paths:
                roads = await view.road(session, paths, trashed=trashed)
                reported = [trash_path_of(path) if trashed else path for path in roads]
                observed |= {path: road_observation(path) for path in reported}
        return [observed[path] for path in sorted(observed, key=page_order)]

    key: Path | None = None
    capped = False
    if paged:
        streams = statement_streams(session, entry, entry_columns(entry, queried), builders, twinned)
        found = await filled(streams, judged, after=after, limit=limit, cut=lambda: cut[0])
        served, key = keyed(found.rows, found.frontier, after=after, limit=limit)
    elif max_count is not None or cap is not None:
        bound = min(x for x in (max_count, cap) if x is not None)
        collected: list[EntryRow] = []

        async def judged_unpaged(candidates: Sequence[RowMapping]) -> list[EntryRow]:
            if not finished[0]:
                return []
            got = await judged(candidates)
            collected.extend(got)
            return got

        streams = statement_streams(session, entry, entry_columns(entry, queried), builders, twinned)
        found = await filled(streams, judged_unpaged, after=None, limit=bound, cut=lambda: cut[0])
        if finished[0]:
            served = found.rows[:bound]
        else:
            unique = {row.path: row for row in collected}
            served = [unique[path] for path in sorted(unique, key=page_order)][:bound]
        capped = (
            finished[0]
            and cap is not None
            and (max_count is None or cap < max_count)
            and (len(found.rows) > bound or found.frontier is not None)
        )
    else:
        single_parent = _single_dir_glob_parent(addresses, scope=scope, fold=fold, kind=kind, view=view)
        candidates: Sequence[RowMapping] | None = None
        if single_parent is not None and view is not None and view.materialized is not None:
            sided = list(liveness_filters(entry, profile, include_meta=False, trashed=False))
            fast_stmt = visible_children_select(
                entry,
                tables,
                profile,
                view.materialized,
                parent_path=single_parent,
                parent_id=None,
                wanted_cols=entry_columns(entry, queried),
                sided=sided,
                list_rank=int(LEVEL_RANK["list"]),
                owner_id=view.owner,
                include_meta=False,
                order_by_path=True,
            )
            fast_rows = (await session.execute(fast_stmt)).mappings().all()
            if not fast_rows or not fast_rows[0][OVERFLOW_COL]:
                candidates = fast_rows
        if candidates is None:
            wheres = [build(None) for build in builders]
            candidates = await merged_statements(session, entry_columns(entry, queried), wheres)
        served = await judged(candidates)
    errors = [] if finished[0] else [wall_truncation(GLOB_REFINE_GUIDANCE)]
    if capped and cap is not None:
        errors.append(
            classified(
                ErrorKind.truncated,
                severity=Severity.warning,
                detail=f"glob reached the {cap}-row ceiling; narrow the path or pattern",
            )
        )
    return Rows[EntryRow](ops=("glob",), rows=served, errors=errors, next_after=key)


def _single_dir_glob_parent(
    addresses: Sequence[Address],
    *,
    scope: AdmittedScope | None,
    fold: bool,
    kind: str | None,
    view: Visibility | None,
) -> str | None:
    """Return the shared literal parent directory when *addresses* is a live one-level wildcard glob."""
    if (
        view is None
        or view.materialized is None
        or not view.derives_road
        or scope is not None
        or fold
        or kind is not None
        or not addresses
    ):
        return None
    parent: str | None = None
    for addr in addresses:
        stored = addr.stored
        if addr.trashed or addr.meta or "**" in stored or not stored.startswith("/") or stored == "/":
            return None
        sep = stored.rfind("/")
        head = ROOT if sep == 0 else stored[:sep]
        tail = stored[sep + 1 :]
        if any(ch in _GLOB_META for ch in head) or not any(ch in _GLOB_META for ch in tail):
            return None
        if parent is None:
            parent = head
        elif parent != head:
            return None
    assert parent is not None
    if view.rights.covers_subtree(parent):
        return None
    if view.materialized.keeps_folders and (parent == TMP_ROOT or parent.startswith(TMP_ROOT + "/")):
        return None
    return parent


# ---------------------------------------------------------------------------
# The scope channel — roots beside the arms, admitted at the seam
# ---------------------------------------------------------------------------


class AdmittedScope(NamedTuple):
    """A scope admitted at the seam: its arms expanded, its roots addressed to their side of the tombstone.

    ``channel`` keeps the roots in entry coordinates, the trash head
    included, with the expanded arms; ``live`` and ``trashed`` hold the
    stored roots of each side, distinct, in the caller's order.
    """

    channel: ScopeChannel
    live: tuple[Path, ...]
    trashed: tuple[Path, ...]

    def roots(self, *, trashed: bool) -> tuple[Path, ...]:
        """The stored roots on one side of the tombstone."""
        return self.trashed if trashed else self.live

    def composed(self, *, trashed: bool) -> tuple[str, ...] | None:
        """One side's prefilter plan: its roots composed with the arms, or ``None`` to fetch by the roots.

        The one plan choice glob, grep and search share. While the
        side's roots times the arms number from one to
        :data:`COMPOSED_PREFILTER_LIMIT`, read when the call is made,
        the answer is each stored root composed with each arm, distinct,
        in root order then arm order: pattern text for the pattern fan.
        ``None`` (no root on the side, no arm, or a product past the
        limit) keeps the root clauses, so a scope with no arm never
        fetches unrestricted; exclusion arms never prefilter in SQL and
        do not count. The choice changes what is fetched, never what is
        admitted: the verb's law judges every candidate under either.
        """
        roots = self.roots(trashed=trashed)
        arms = self.channel.arms
        if not 0 < len(roots) * len(arms) <= COMPOSED_PREFILTER_LIMIT:
            return None
        return tuple(dict.fromkeys(composed_pattern(root, arm) for root in roots for arm in arms))


def admit_scope(scope: ScopeChannel | None, arms_channel: GlobChannel) -> AdmittedScope | None:
    """*scope* admitted whole, or :class:`PatternError`: the arms gated, every root strictly beneath its side.

    The arms pass the same admission as the caller's entry-wide channel
    (*arms_channel*), the exclusion arms the ``globs_not`` one. A root
    the trash view's head lies at or beneath is refused, by the one test
    the router's planner reads, because its patterns belong on the
    entry-wide channel, composed. A root whose stored form is ``/`` (the
    entry's root, or the head itself) has nothing beneath it to cut a
    remainder from. A live root above the head (``/.vfs``) joins with an
    arm into text the view can claim, a meaning the root and the arm
    read apart do not carry.
    """
    if scope is None:
        return None
    arms = expand_channel(arms_channel, scope.arms)
    arms_not = expand_channel("globs_not", scope.arms_not)
    roots = tuple(dict.fromkeys(scope.roots))
    sides: dict[bool, list[Path]] = {False: [], True: []}
    for root in roots:
        address = address_of(str(root))
        if address.holds_trash_head:
            reason = "addresses the whole entry" if address.stored == "/" else "holds the trash view's head"
            raise PatternError(f"scope root {str(root)!r} {reason}; send its patterns on the entry-wide channel")
        sides[address.trashed].append(root.without_mount(TRASH_ROOT) if address.trashed else root)
    channel = ScopeChannel(roots=roots, arms=arms, arms_not=arms_not)
    return AdmittedScope(channel, tuple(dict.fromkeys(sides[False])), tuple(dict.fromkeys(sides[True])))


def side_scope(scope: AdmittedScope | None, *, trashed: bool) -> ScopeChannel | None:
    """The scope's channel on one side of the tombstone, its roots stored; ``None`` where no root sits there."""
    if scope is None:
        return None
    roots = scope.roots(trashed=trashed)
    if not roots:
        return None
    return ScopeChannel(roots, scope.channel.arms, scope.channel.arms_not)


class ScopeFacts(NamedTuple):
    """The arms' root-independent facts beside the root OR, paired with their binds; ``(None, 0)`` when declined."""

    predicate: ColumnElement[bool] | None
    binds: int


NO_SCOPE_FACTS: Final = ScopeFacts(None, 0)


def scope_facts(
    entry: Table, profile: DialectProfile, parameter_budget: int, membership_budget: int, arms: Sequence[str]
) -> ScopeFacts:
    """The arms' leaf-name and derived-extension facts as one OR, built once per call, or declined.

    A composed pattern's last component is its arm's, so these facts
    hold under any root. They ride only where the profile declares
    ``scope_facts_beside_fan`` (its plan pin proved the root OR keeps its
    index access with them beside it), when every arm pins a fact, when
    the arms number at most the channel fan, and when their binds fit
    half the membership budget. A declined statement fetches more
    candidates, never different rows.
    """
    if not profile.scope_facts_beside_fan or not arms:
        return NO_SCOPE_FACTS
    channel = compile_channel(arms)
    if len(channel.arms) > arm_budget(profile, parameter_budget, CHANNEL_ARM_BINDS):
        return NO_SCOPE_FACTS
    predicate, binds = channel_facts(entry, profile, channel)
    if predicate is None or binds > membership_budget // 2:
        return NO_SCOPE_FACTS
    return ScopeFacts(predicate, binds)


def scope_root_arm(
    entry: Table,
    root: str,
    wanted: frozenset[str],
    profile: DialectProfile,
    membership_budget: int,
    *,
    kind: str | None = None,
    trashed: bool = False,
    after: str | None = None,
) -> ColumnElement[bool]:
    """One scope root's clause: the rows strictly beneath *root*, with the call's per-row facts.

    The root-row exclusion, the root's strict descendants, the kind
    fact, the caller's wanted-ext membership and the liveness terms, the
    meta exclusion lifted when the root names the meta subtree:
    :func:`pattern_arm`'s facts without a pattern to translate. The
    descendants are a key range where the engine orders keys bytewise,
    so a plan cached without the root's value still seeks the path index.
    """
    terms: list[ColumnElement[bool]] = [entry.c.path != "/", descendant_filter(entry, root, profile)]
    if after is not None:
        terms.append(seek(entry.c.path, after, trashed=trashed))
    if kind is not None:
        terms.append(entry.c.kind == kind)
    ride = ext_membership(entry, wanted, membership_budget)
    if ride.predicate is not None:
        terms.append(ride.predicate)
    terms.extend(liveness_filters(entry, profile, include_meta=meta_scoped(root), trashed=trashed))
    return and_(*terms)


def scope_fan(
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    roots: Sequence[str],
    facts: ScopeFacts,
    wanted: frozenset[str],
    *,
    kind: str | None = None,
    trashed: bool = False,
    reserved: int = 0,
    after: str | None = None,
    keyed: bool = False,
) -> list[ColumnElement[bool]]:
    """One WHERE per statement: an OR of root clauses, chunked by budget, the arms' facts beside each OR.

    The facts' binds are charged once per statement and the root
    clause's per root, so the chunk is the arm budget over what the
    facts and the caller's *reserved* binds leave: no statement grows
    with the roots, on the least generous engine. *after* puts a page's
    key in every root clause, and *keyed* charges its bind on every page
    of a paged call, the first included, so the chunks never move.
    """
    if not roots:
        return []
    facts = _fitting_facts(
        entry,
        profile,
        parameter_budget,
        membership_budget,
        facts,
        wanted,
        trashed=trashed,
        reserved=reserved,
        keyed=keyed,
    )
    chunk = scope_chunk(
        entry,
        profile,
        parameter_budget,
        membership_budget,
        facts,
        wanted,
        trashed=trashed,
        reserved=reserved,
        keyed=keyed,
    )
    built = [
        scope_root_arm(entry, root, wanted, profile, membership_budget, kind=kind, trashed=trashed, after=after)
        for root in roots
    ]
    fans = [or_(*part) for part in chunked(built, chunk)]
    if facts.predicate is None:
        return fans
    return [and_(fan, facts.predicate) for fan in fans]


def scope_chunk(
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    facts: ScopeFacts,
    wanted: frozenset[str],
    *,
    trashed: bool = False,
    reserved: int = 0,
    keyed: bool = False,
) -> int:
    """The most root clauses one statement of :func:`scope_fan` holds, on what the facts and *reserved* leave."""
    ride = ext_membership(entry, wanted, membership_budget)
    per_root = _root_binds(ride.binds, trashed=trashed, keyed=keyed)
    return arm_budget(profile, parameter_budget - facts.binds - reserved, per_root)


# ---------------------------------------------------------------------------
# Pattern-arm machinery — shared by the glob fan and grep's scan side
# ---------------------------------------------------------------------------


class ExtMembership(NamedTuple):
    """The rideable half of the caller's ext facts: predicate paired with its binds."""

    predicate: ColumnElement[bool] | None
    binds: int


def ext_membership(entry: Table, wanted: frozenset[str], membership_budget: int) -> ExtMembership:
    """The wanted-ext set as one SQL membership fact, or ``(None, 0)``.

    Membership rides only when every member is a stored value — the
    empty extension is stored ``NULL``, which ``IN`` can never admit —
    and the set fits one membership chunk. Predicate and bind count
    travel together so the fan's budget arithmetic can never drift from
    the SQL the arms actually carry.
    """
    if wanted and "" not in wanted and len(wanted) <= membership_budget:
        return ExtMembership(entry.c.ext.in_(sorted(wanted)), len(wanted))
    return ExtMembership(None, 0)


class KindMembership(NamedTuple):
    """The content-kind gate: predicate paired with its bind charge."""

    predicate: ColumnElement[bool]
    binds: int


def kind_membership(entry: Table) -> KindMembership:
    """The content-bearing kinds as one sorted SQL membership fact.

    The one spelling every content-scoped statement rides — predicate
    and bind charge travel together, exactly as :func:`ext_membership`,
    so no consumer re-spells the set or re-counts its price.
    """
    return KindMembership(entry.c.kind.in_(sorted(CONTENT_KINDS)), len(CONTENT_KINDS))


# ---------------------------------------------------------------------------
# The index-side reads every content search shares
# ---------------------------------------------------------------------------


async def content_for_entries(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    entry_ids: Sequence[EntryId],
) -> dict[EntryId, Body]:
    """``entry_id → full body`` for one batch of the scan side.

    Where the profile declares ``content_bytes`` the body comes back as
    the column's UTF-8 bytes — the driver skips its decode and the
    consumer takes them as-is; only rows that answer ever decode.
    """
    content = tables.content
    body = cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content
    out: dict[EntryId, Body] = {}
    for chunk in chunked(sorted(set(entry_ids)), membership_budget):
        stmt = select(content.c.entry_id, body).where(membership(content.c.entry_id, chunk, profile))
        out.update({row.entry_id: row.content for row in await session.execute(stmt)})
    return out


def pattern_arm(
    entry: Table,
    glob: GlobFilter,
    wanted: frozenset[str],
    profile: DialectProfile,
    membership_budget: int,
    *,
    kind: str | None = None,
    trashed: bool = False,
    after: str | None = None,
    fold: bool = False,
) -> ColumnElement[bool] | None:
    """One pattern's self-contained OR-arm, or ``None`` when provably empty.

    Every fact rides inside the arm — the root-row exclusion, the
    prefilter LIKE, both ext facts, the liveness scope (the tombstone
    term, flipped under the trash view by *trashed*, and the meta
    exclusion), the kind fact — because the fan's plan survives only as
    a pure OR of self-contained arms: on SQLite, the engine the field
    study measured, one ``ext IN`` conjunct beside the fan demoted the
    multi-index OR to a scan (the scope fan's facts conjunct is a
    different shape, admitted per engine by its own plan pin). The caller's ext
    membership stands down when the empty extension (stored NULL) is
    wanted or the set outgrows one chunk; a derived ext contradicting
    the caller's set makes the arm dead. A folded arm carries
    :func:`folded_terms` in place of the case-bearing LIKE and derived
    extension, and is never dead by its derived extension.
    """
    subject = entry.c.path if glob.by_path else entry.c.name
    like = glob_like(glob.pattern)
    prefilter = like if like is not None else escape_like(literal_prefix(glob.pattern), profile) + "%"
    parent_dir = _direct_child_parent(glob, fold=fold, trashed=trashed)
    if parent_dir is not None:
        parent = _parent_alias(entry)
        parent_id = (
            select(parent.c.entry_id)
            .where(parent.c.path == parent_dir, parent.c.deleted_at.is_(None))
            .scalar_subquery()
        )
        # Root has parent_id IS NULL, so equality with a live entry_id excludes "/" at the same bind cost.
        terms: list[ColumnElement[bool]] = [entry.c.parent_id == parent_id]
    else:
        terms = [entry.c.path != "/"]
    terms += folded_terms(entry, glob, profile) if fold else [subject.like(prefilter, escape=LIKE_ESCAPE)]
    if after is not None:
        terms.append(seek(entry.c.path, after, trashed=trashed))
    if kind is not None:
        terms.append(entry.c.kind == kind)
    ride = ext_membership(entry, wanted, membership_budget)
    if ride.predicate is not None:
        terms.append(ride.predicate)
    derived = None if fold else derive_ext(glob.pattern)
    if derived is not None:
        if wanted and "" not in wanted and derived.ext not in wanted:
            return None
        # The dotfile arm rescues names like ".txt", whose stored ext is NULL.
        terms.append(or_(entry.c.ext == derived.ext, entry.c.name == derived.dot_suffix))
    terms.extend(liveness_filters(entry, profile, include_meta=meta_scoped(glob.pattern), trashed=trashed))
    return and_(*terms)


def channel_facts(
    entry: Table, profile: DialectProfile, channel: ChannelTerms
) -> tuple[ColumnElement[bool] | None, int]:
    """The channel's ``ext``/``name`` facts as one OR over arms, with binds.

    The channel is an OR, so the predicate is sound only when *every*
    arm pins at least one fact — an arm with none admits everything and
    makes the disjunction vacuous; the void returns ``(None, 0)``. Each
    ext fact carries the dotfile rescue (a stored NULL ext with the
    dot-suffix name), mirroring the scan tier's arm law.
    """
    arms: list[ColumnElement[bool]] = []
    binds = 0
    for arm in channel.arms:
        facts: list[ColumnElement[bool]] = []
        if arm.ext is not None:
            facts.append(or_(entry.c.ext == arm.ext.ext, entry.c.name == arm.ext.dot_suffix))
            binds += 2
        if arm.name is not None:
            if arm.name.prefix:
                prefix = escape_like(arm.name.text, profile) + "%"
                facts.append(entry.c.name.like(prefix, escape=LIKE_ESCAPE))
            else:
                facts.append(entry.c.name == arm.name.text)
            binds += 1
        if not facts:
            return None, 0
        arms.append(and_(*facts))
    if not arms:
        return None, 0
    return or_(*arms), binds


def meta_scoped(pattern: str) -> bool:
    """Whether the pattern's own head literally names the meta subtree.

    Only a whole literal ``/.vfs`` head lifts the exclusion — a
    wildcard-headed prefix (``/.v*``, ``/.vfs*``) never does, even
    though its extracted literal prefix reaches the meta root. The
    string law is the path layer's: a pattern with that head confines
    itself exactly as a meta path does.
    """
    return _under_meta_root(pattern)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_GLOB_META: Final[frozenset[str]] = frozenset("*?[]{}")
_PARENT_ALIAS_KEY: Final = "vfs_parent_alias"


def _parent_alias(entry: Table) -> Any:
    """Cached ``entry.alias("p")`` on ``entry.info``, released with the table family."""
    alias = entry.info.get(_PARENT_ALIAS_KEY)
    if alias is None:
        alias = entry.alias("p")
        entry.info[_PARENT_ALIAS_KEY] = alias
    return alias


def _direct_child_parent(glob: GlobFilter, *, fold: bool, trashed: bool) -> str | None:
    """The literal parent directory of a live, case-sensitive single-segment path glob, or ``None``."""
    if fold or trashed or not glob.by_path or meta_scoped(glob.pattern):
        return None
    sep = glob.pattern.rfind("/")
    tail = glob.pattern[sep + 1 :]
    # Character classes ([!x], [.-0], [z-a!]) can match "/", so only class-free single segments stay beneath head.
    if sep < 0 or not tail or "**" in tail or "[" in tail:
        return None
    head = glob.pattern[:sep] or "/"
    if not head.startswith("/") or any(ch in _GLOB_META for ch in head):
        return None
    return head


def _with_visibility(
    build: Callable[[str | None], ColumnElement[bool]],
    vis_pred: ColumnElement[bool],
    position: str | None,
) -> ColumnElement[bool]:
    """Attach *vis_pred* alongside a glob statement builder without altering its arm structure."""
    return and_(build(position), vis_pred)


def _root_binds(ext_binds: int, *, trashed: bool, keyed: bool) -> int:
    """Per-root bind charge for a scope root clause: fixed binds, ext ride, seek key, and trash newest subquery."""
    return ROOT_ARM_BINDS + ext_binds + (PAGE_KEY_BINDS if keyed else 0) + (TRASH_NEWEST_BINDS if trashed else 0)


def _fitting_facts(
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    facts: ScopeFacts,
    wanted: frozenset[str],
    *,
    trashed: bool = False,
    reserved: int = 0,
    keyed: bool = False,
) -> ScopeFacts:
    """*facts* when a single root clause with *facts* and *reserved* fits the bind budget; else ``NO_SCOPE_FACTS``."""
    if facts.predicate is None:
        return facts
    ride = ext_membership(entry, wanted, membership_budget)
    per_root = _root_binds(ride.binds, trashed=trashed, keyed=keyed)
    if facts.binds + reserved + per_root > dialects.membership_budget(profile, parameter_budget):
        return NO_SCOPE_FACTS
    return facts


def _side_gates(
    addresses: Sequence[Address],
    excluded: Sequence[Address],
    ext: tuple[str, ...],
    ext_not: tuple[str, ...],
    *,
    trashed: bool,
    scope: ScopeChannel | None = None,
    fold: bool = False,
) -> GlobGates:
    """One side's gates: its addressed patterns and exclusions, its scope, the ext channels, the meta heads marked."""
    return compile_gates(
        [address.stored for address in addresses if address.trashed == trashed],
        [address.stored for address in excluded if address.trashed == trashed],
        ext=ext,
        ext_not=ext_not,
        marked=meta_scoped,
        scope=scope,
        fold=fold,
    )


def road_observation(path: str) -> EntryRow:
    """A directory shown only because a row the caller may name lies beneath it: path and kind."""
    return bare_observation(path, "directory")


def bare_observation(path: str, kind: str) -> EntryRow:
    """A row the caller holds ``list`` on: its path and kind, nothing else populated."""
    fields = _BARE_CONTENT_FIELDS if kind in CONTENT_KINDS else _BARE_NON_CONTENT_FIELDS
    return EntryRow.model_construct(
        _fields_set=set(fields),
        **{**_ENTRY_ROW_DEFAULTS, "path": Path._brand(path), "kind": kind, "populated": LIST_FIELDS},
    )


def _arms_where(
    entry: Table,
    arms: Sequence[tuple[GlobFilter, bool, ColumnElement[bool]]],
    wanted: frozenset[str],
    profile: DialectProfile,
    membership_budget: int,
    kind: str | None,
    fold: bool,
    position: str | None,
) -> ColumnElement[bool]:
    """One statement's OR of pattern arms, each on its side of the tombstone, the key inside each; none is dead.

    Each arm comes built with no key, which serves a read from the start; a read from a key builds them again.
    """
    if position is None:
        return or_(*(arm for _glob, _trashed, arm in arms))
    built = [
        pattern_arm(
            entry, glob, wanted, profile, membership_budget, kind=kind, trashed=trashed, after=position, fold=fold
        )
        for glob, trashed, _arm in arms
    ]
    return or_(*(arm for arm in built if arm is not None))


def _scope_where(
    entry: Table,
    profile: DialectProfile,
    budgets: tuple[int, int],
    roots: Sequence[str],
    facts: ScopeFacts,
    wanted: frozenset[str],
    kind: str | None,
    trashed: bool,
    keyed: bool,
    position: str | None,
) -> ColumnElement[bool]:
    """One statement's root clauses: ``roots`` fit one statement of the scope fan, so it builds exactly one.

    ``budgets`` is the parameter budget and the membership budget, in that order.
    """
    parameter_budget, membership_budget = budgets
    [where] = scope_fan(
        entry,
        profile,
        parameter_budget,
        membership_budget,
        roots,
        facts,
        wanted,
        kind=kind,
        trashed=trashed,
        after=position,
        keyed=keyed,
    )
    return where


def _read_body_guard(
    entry: Table,
    view: Visibility | None,
    addresses: dict[str, Address],
    fetched: frozenset[str],
    profile: DialectProfile,
    membership_budget: int,
    path_count: int,
) -> tuple[ColumnElement[bool] | None, int]:
    """Conservative body-join predicate so unreadable rows never transfer body bytes."""
    bodies = fetched & BODY_FIELDS
    if view is None or not bodies:
        return None, 0
    read_rights = view.resolution.at("read")
    if read_rights.whole:
        return None, 0
    stored_targets = sorted({address.stored for address in addresses.values()})
    covered = [path for path in stored_targets if read_rights.covers(path)]
    if len(covered) == len(stored_targets):
        return None, 0
    owner_ids = sorted(arm.owner for arm in read_rights.owner_arms)
    binds = len(bodies) * (1 + len(covered) + len(owner_ids))
    if binds > min(256, membership_budget // 4) or path_count + binds > membership_budget:
        return None, 0
    return body_join_guard(entry, read_rights.need, covered, owner_ids, profile), binds


def _bodies_source(tables: VFSTables, *, content: bool, data: bool, guard: ColumnElement[bool] | None) -> FromClause:
    """Entries LEFT-joined to projected body tables, gated by *guard* when supplied."""
    if guard is None:
        return tables.bodies_joined(content=content, data=data)
    source: FromClause = tables.entry
    if content:
        source = source.outerjoin(tables.content, and_(tables.content.c.entry_id == tables.entry.c.entry_id, guard))
    if data:
        source = source.outerjoin(tables.blobs, and_(tables.blobs.c.entry_id == tables.entry.c.entry_id, guard))
    return source


def _entry_projection(
    tables: VFSTables,
    fetched: frozenset[str],
    *,
    with_entry_id: bool,
    checked: DialectProfile | None = None,
    cut: tuple[ByteRange, BodySlice | None] | None = None,
    body_guard: ColumnElement[bool] | None = None,
) -> tuple[list[ColumnElement[Any]], FromClause | None]:
    """The select list serving *fetched*, plus the FROM override when a body joins.

    A body *checked* under its profile adds its row's hash and source, and its text as bytes where the profile says.
    A *cut* selects each body's window under its form instead, its row's source, and the body row's key.
    """
    if cut is not None and cut[1] is not None and fetched & BODY_FIELDS:
        return _cut_projection(
            tables, fetched, cut[0], cut[1], with_entry_id=with_entry_id, checked=checked, body_guard=body_guard
        )
    entry = tables.entry
    columns: list[ColumnElement[Any]] = list(entry_columns(entry, fetched))
    if with_entry_id:
        columns = [entry.c.entry_id, *columns]
    bodies = fetched & BODY_FIELDS
    if not bodies:
        return columns, None
    if checked is not None:
        columns.extend(entry.c[field] for field in ("content_hash", "source") if field not in fetched)
    if "content" in bodies:
        text = tables.content.c.content
        columns.append(cast(text, LargeBinary).label("content") if checked and checked.content_bytes else text)
    if "data" in bodies:
        columns.append(tables.blobs.c.data)
    return columns, _bodies_source(tables, content="content" in bodies, data="data" in bodies, guard=body_guard)


def _cut_projection(
    tables: VFSTables,
    fetched: frozenset[str],
    span: ByteRange,
    form: BodySlice,
    *,
    with_entry_id: bool,
    checked: DialectProfile | None = None,
    body_guard: ColumnElement[bool] | None = None,
) -> tuple[list[ColumnElement[Any]], FromClause | None]:
    """The select list of a ranged read: the text window or raw slice, body-row key, and optional completeness probe."""
    entry, bodies = tables.entry, fetched & BODY_FIELDS
    columns: list[ColumnElement[Any]] = list(entry_columns(entry, fetched))
    columns = [entry.c.entry_id, *columns] if with_entry_id else columns
    columns.extend(entry.c[field] for field in ("content_hash", "source") if field not in fetched)
    is_text = "content" in bodies
    columns.extend(
        cut_projection_columns(
            tables,
            is_text=is_text,
            span=span,
            form=form,
            stored_length=checked.stored_length if checked is not None else None,
            body_present_label=BODY_PRESENT,
        )
    )
    return columns, _bodies_source(tables, content=is_text, data=not is_text, guard=body_guard)
