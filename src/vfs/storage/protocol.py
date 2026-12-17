"""Storage backend protocols — the composed seam beneath the router.

A :class:`~vfs.base.AsyncVirtualFileSystem` mounts storage rather than other
routers: every mount-table entry binds a :class:`StorageBackend` object,
and the router's one dispatch funnel calls these methods and nothing else.
Protocols are grouped by op family so a partial backend implements only
what it genuinely supports, and every backend *declares* its op set
through ``capabilities()`` — self-declaration, never structural sniffing,
so an adapter or wire client answers with its real set rather than its
method surface.

    class SnapshotStorage:          # the read family = the verb minimum
        name = "snapshot"
        description = "Read-only rows from a frozen snapshot"

        def capabilities(self): return frozenset({"read", "stat", "ls", "tree"})
        async def read(self, *, path=None, paths=None, columns=None, authority=None): ...
        async def stat(self, ...): ...
        async def ls(self, ...): ...
        async def tree(self, ...): ...

    fs = AsyncVirtualFileSystem(storage=SnapshotStorage())

Every path a backend method receives is already gated and terminal-relative,
and it arrives as a branded :class:`~vfs.paths.Path` — the router resolves,
gates, and rebases first. A bare ``str`` at this seam is out of contract:
backends assume the branded type and may fail on anything else arbitrarily
(string-holding callers go through the router, which resolves them). The one
exception is the members the kernel alone calls, for a session's folder and
for a rewind's reads: no caller's verb reaches them, so they take the plain
``str`` the kernel built from segments it checked. Every
path a backend *returns* is likewise terminal-relative and normalized — the
funnel validates and rebases on the way out.  Every op method returns an answer
— the single classified failure channel.  The answer is of the type its verb
answers with, as ``vfs.results.ANSWERS`` names it; the router holds it to that
type and raises ``TypeError`` for another, as for any bug in an in-process
backend; ``exec`` alone may answer with a type of its own, which the router
lifts to a ``Run``.  A raw exception from an in-process backend is a bug and
propagates as one; a *wire* backend
raises :class:`TransportError` for a dead or unreachable peer, which the
funnel normalizes to a ``backend_unavailable`` classification.
Transactions are backend-internal: a backend opens and commits its own
session inside these methods, and the router never sees it.

Two read semantics every backend implements identically: **enumeration
liveness** — default-scope enumeration (``ls``, ``tree``, ``glob``,
``grep``) hides the reserved ``/.vfs`` meta subtree, and direct meta
addressing (a target inside it; for the pattern-search verbs, a meta
literal prefix in a pattern) serves its own subtree, never the whole
scope; and **per-target
classification** — a missing target in a batch classifies through the
descent ladder beside the healthy targets' rows (partial results,
per-target errors, never all-or-nothing).  Scope crosses this seam
in one shape: the pattern channels are entry-wide, and every scope
root strictly beneath the entry rides beside the arms (a ``scope=``
:class:`~vfs.pattern_matching.ScopeChannel`), in the same one call
and snapshot per entry, with root assertions on the router's probe.
A backend reads the law from the scope and chooses its own
prefilter. Chained rows are filtered by the router without
reaching storage at all.

**The atomic unit.** One mutation call on one mount commits whole or
not at all, at any batch size. That covers every row the call writes,
in every table of the :term:`storage`, and the dirty flag that says the
search indexes no longer cover a row. The indexes catch up later, in
the transactions of ``rebuild`` and ``refresh``, and until then the
search verbs scan the dirty rows. The log and lock footprint of a
whole-batch call grows with its bytes, and vfs declares no batch cap.
A resumable call commits in more than one transaction behind a durable
mark, and the next call finishes what one left. :data:`METHOD_ATOMICITY`
names the model of each mutating method. The ``atomic_unit`` trait
lets a storage that cannot keep the promise say so. A batch that spans
two :term:`mounts <mount>` is atomic per mount only, because the
:term:`kernel` sends the rows of each mount as that mount's own call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, Protocol, get_args, runtime_checkable

from vfs.ops import (
    ACCEPT_BODY_OPS,
    GRANT_OPS,
    MODE_OPS,
    MUTATING_OPS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
)
from vfs.paths import Path

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy.engine import URL

    from vfs.authority import Authority
    from vfs.models import Change, Edge, EdgeChange, Entry, EntryRow, GrepHit
    from vfs.ops import ByteRange, CaseMode, GrepOutputMode, Op, Rung
    from vfs.paths import ObjectKind
    from vfs.pattern_matching import ScopeChannel
    from vfs.results import Grants, Graph, Maintenance, Outcome, Ranking, ResultError, Rows, Run, Rungs, Versions
    from vfs.storage.calls import ChangingCall, KeyedStorageCall
    from vfs.storage.grants import GrantLevel, Posture
    from vfs.storage.replace import EditOperation
    from vfs.storage.session_changes import (
        Beneath,
        ChangeCursor,
        ChangePage,
        EntryNow,
        PathNow,
        VersionReadTarget,
    )
    from vfs.vid import VidOrAbsent


# Declared operating-quality traits — how a backend serves its verbs, not
# which verbs it serves (that is ``capabilities()``). An absent key means
# the trait is not declared, never a default.
TraitKey = Literal[
    "grep_tier",
    "grep_staleness",
    "search_signals",
    "search_staleness",
    "version_encoding",
    "durability",
    "arbitration",
    "listing_cursor",
    "vid",
    "read_check",
    "read_range",
    "versions",
    "read_version",
    "atomic_unit",
    "replay",
    "transfer_replace",
    "session_changes",
]
TRAIT_KEYS: Final[frozenset[str]] = frozenset(get_args(TraitKey))

TRAIT_VALUES: Final[dict[str, frozenset[str]]] = {
    "grep_tier": frozenset({"indexed", "scan"}),
    "grep_staleness": frozenset({"none", "overlay"}),
    "search_signals": frozenset({"lexical", "vector", "hybrid"}),
    "search_staleness": frozenset({"none", "overlay"}),
    "version_encoding": frozenset({"per_entry64"}),
    "durability": frozenset({"full", "relaxed"}),
    "arbitration": frozenset({"upsert", "catch_retry"}),
    "listing_cursor": frozenset({"keyset"}),
    "vid": frozenset({"entry_version"}),
    "read_check": frozenset({"content_hash"}),
    "read_range": frozenset({"engine"}),
    "versions": frozenset({"kept"}),
    "read_version": frozenset({"verified"}),
    "atomic_unit": frozenset({"call", "mount", "row"}),
    "replay": frozenset({"keyed"}),
    "transfer_replace": frozenset({"undoable"}),
    "session_changes": frozenset({"recorded"}),
}
"""Per-key value vocabulary; the traits drift test pins declarations to it."""

Atomicity = Literal["whole_batch", "resumable"]
"""How one call of a mutating seam method commits: one transaction, or several behind a mark."""

METHOD_ATOMICITY: Final[dict[str, Atomicity]] = {
    "write": "whole_batch",
    "edit": "whole_batch",
    "mkdir": "whole_batch",
    "mkedge": "whole_batch",
    "rmedge": "whole_batch",
    "delete": "whole_batch",
    "restore": "whole_batch",
    "destroy": "resumable",
    "accept_body": "whole_batch",
    "move": "whole_batch",
    "copy": "whole_batch",
    "chmod": "whole_batch",
    "grant": "whole_batch",
    "revoke": "whole_batch",
    "add_member": "whole_batch",
    "remove_member": "whole_batch",
    "set_posture": "resumable",
    "rebuild": "resumable",
    "refresh": "resumable",
}
"""Each mutating seam method's model, keyed by its name.

``whole_batch`` commits the call as one transaction, or nothing.
``resumable`` commits in more than one transaction behind a durable
mark, so a call that fails part way leaves what it committed, and the
next call finishes the rest. A phase is not bounded by itself:
``rebuild`` builds and publishes an epoch over the whole corpus in one
transaction each, and ``refresh`` builds its delta in one.
``set_posture`` commits its posture row, then relabels one chunk a
transaction behind its relabel mark. ``rebuild`` and ``refresh`` take
the index lease, then run each phase in its own transactions. A method
with more than one arm carries the model of its weakest arm.
"""


class TransportError(Exception):
    """A wire backend's peer is dead or unreachable — an operating condition.

    Raised (or subclassed) only by backends whose storage lives across a
    process or network boundary; the router's funnel normalizes it into a
    ``backend_unavailable`` classification.  In-process backends never
    raise it — for them a raw exception remains a bug and propagates.
    """


class ResolvedPair(NamedTuple):
    """A gated, terminal-relative src/dest pair — what move/copy receive.

    Distinct from the caller-facing ``TwoPathOperation`` in ``vfs.ops`` so the
    annotation says which side of the resolve gate a pair is on: raw caller
    strings in, minted paths out.
    """

    src: Path
    dest: Path


# ---------------------------------------------------------------------------
# Op-family protocols
# ---------------------------------------------------------------------------


@runtime_checkable
class SupportsHistory(Protocol):
    """The history family: paged body-start version listings for live files."""

    async def versions(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        after: str | None = None,
        limit: int | None = None,
        authority: Authority | None = None,
    ) -> Versions: ...


@runtime_checkable
class SupportsAcceptBody(Protocol):
    """System-only repair: accept a file's stored body as found under a byte-exact lock."""

    async def accept_body(self, *, path: Path, authority: Authority | None = None) -> Rows[Change]: ...


@runtime_checkable
class SupportsRead(Protocol):
    """The read family: point reads and listings.

    ``ls`` of one path and ``tree`` take a page, ``after`` and ``limit``,
    as ``SupportsPatternSearch.glob`` does. The kernel passes them only to
    a storage that declares the ``listing_cursor`` trait, which then
    returns at most ``limit`` rows strictly after the key, in path order,
    and sets ``next_after`` to the last of them while more follow. Any
    other storage is asked for its whole listing and the kernel cuts the
    page, so a storage that cannot page never sees the two arguments.

    A backend that declares the ``read_check`` trait never serves from
    ``read`` a whole body that fails its recorded hash unless ``verify``
    is false: it reports the failure as ``vfs.unavailable.integrity`` at
    the path the caller named, or serves a mismatched or unhashed body
    with that warning under ``verify=False``. A backend that does not
    declare ``read_check`` is never sent ``verify``.

    The kernel passes ``range`` only to a storage that declares the
    ``read_range`` trait as ``engine``, which then serves each body's
    slice as :mod:`vfs.storage.slicing` says and stamps ``range_start``,
    ``range_length``, and ``range_verified``. Any other storage is asked for
    one ordinary read and the kernel cuts it, preserving the underlying
    read's verification verdict. Under ``read_check``, an engine cut still
    reports structural faults (``missing``, ``unhashed``) on any range,
    verifies complete windows against the recorded hash (``range_verified=True``),
    and marks proper partial slices ``range_verified=False``; renderings and
    unchecked storages always carry ``range_verified=False``.
    """

    async def read(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        verify: bool = True,
        range: ByteRange | None = None,
        version: int | None = None,
    ) -> Rows[EntryRow]: ...

    async def stat(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def ls(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def tree(
        self,
        *,
        path: Path,
        max_depth: int | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...


@runtime_checkable
class SupportsMutation(Protocol):
    """The mutation family: the write-gated ops on files, edges and the trash (``MUTATING_OPS`` less ``MODE_OPS``).

    ``mkedge`` and ``rmedge`` live here, not in the traversal family — they
    write the edge projection, and the family boundary follows the
    write gate. ``chmod`` is not here: it is :class:`SupportsModes`, so a
    storage that writes files and keeps no executable bit is still a whole
    mutating storage.

    A storage that keeps a trash keeps a record of each change to it,
    committed with the change. The database storage keeps that record in
    ``vfs_trash_history``, ``vfs_trash_history_subjects``, and
    ``vfs_trash_history_entries``.
    """

    async def write(
        self,
        *,
        entries: list[Entry],
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        if_absent: bool = False,
        append: bool = False,
        parents: bool = False,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def edit(
        self,
        *,
        edits: list[EditOperation],
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def delete(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        cascade: bool = True,
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def restore(
        self,
        *,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        to: Path | None = None,
        parents: bool = False,
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def destroy(
        self,
        *,
        path: Path,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def mkdir(
        self,
        *,
        path: Path,
        parents: bool = False,
        exist_ok: bool = False,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def move(
        self,
        *,
        operations: list[ResolvedPair],
        replace: bool = False,
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        if_dest_vids: Mapping[Path, VidOrAbsent] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def copy(
        self,
        *,
        operations: list[ResolvedPair],
        replace: bool = False,
        if_vids: Mapping[Path, VidOrAbsent] | None = None,
        if_dest_vids: Mapping[Path, VidOrAbsent] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...

    async def mkedge(
        self,
        *,
        edges: list[Edge],
        provenance: str = "system",
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]: ...

    async def rmedge(
        self,
        *,
        edges: list[Edge],
        authority: Authority | None = None,
    ) -> Rows[EdgeChange]: ...


@runtime_checkable
class SupportsModes(Protocol):
    """The mode family: a storage that keeps each file's executable bit (``MODE_OPS``).

    The bit is a mark that a file is meant to be run by naming it, never a
    right: who may read or write a file is a grant. A storage that does not
    satisfy this family declares no ``chmod``; the router then refuses
    ``chmod`` there, and refuses a write that states the bit, with
    ``unsupported``, and its rows carry no ``executable`` at all.

    ``chmod`` sets or clears the bit on every file the call names, at the
    rung of an edit, and commits whole or not at all.
    """

    async def chmod(
        self,
        *,
        executable: bool,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        authority: Authority | None = None,
    ) -> Rows[Change]: ...


@runtime_checkable
class SupportsPatternSearch(Protocol):
    """The pattern-search family: literal/regex matching over names and content.

    Namespace-wide queries.  Scoping crosses this seam in one shape.
    Glob's *patterns* batch and grep's ``globs``/``globs_not`` channels
    are entry-wide: they hold the caller's unscoped patterns, and the
    few roots whose text the router composes (the entry's whole side,
    a live root above the trash view's head, a root above the entry).
    Every root strictly beneath the entry rides beside the arms as
    *scope* (a :class:`~vfs.pattern_matching.ScopeChannel`): a row is
    admitted by an entry-wide pattern, or by a root strictly above it
    whose remainder or name matches an arm.  That is the law; which
    statement fetches the candidates is the backend's own choice, and
    it must not change an answer.  The call is answered
    in one transaction and one snapshot, with root assertions on the
    router's probe.  Glob returns rows matching
    **any** pattern, one refusable pattern refusing the call whole;
    grep's ``pattern`` is content-only and never a path.  Split from
    ranked search (:class:`SupportsRankedSearch`) because a lexical scan needs
    no retrieval index: partial backends routinely have one without the
    other.
    """

    async def glob(
        self,
        *,
        patterns: tuple[str, ...],
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        kind: ObjectKind | None = None,
        max_count: int | None = None,
        after: Path | None = None,
        limit: int | None = None,
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Rows[EntryRow]: ...

    async def grep(
        self,
        *,
        pattern: str,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        case_mode: CaseMode = "sensitive",
        fixed_strings: bool = False,
        word_regexp: bool = False,
        invert_match: bool = False,
        before_context: int = 0,
        after_context: int = 0,
        output_mode: GrepOutputMode = "lines",
        max_count: int | None = None,
        allow_scan: bool = False,
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Rows[GrepHit]: ...


@runtime_checkable
class SupportsRankedSearch(Protocol):
    """The ranked-search family: text in, one fused ranked list out.

    Its own family because it rides on retrieval indexes (vector, lexical,
    graph) a backend may not have even when it can glob/grep. Scoping
    crosses this seam exactly as grep's does — the ``globs``/``globs_not``
    channels entry-wide, every root strictly beneath the entry beside
    the arms (*scope*), the law read from the scope and the prefilter
    the backend's own — in the same one call and snapshot, with the
    ``ext`` channels verbatim.

    The answer is a :class:`~vfs.results.Ranking`: the router's merge of
    several mounts reads its ``legs`` and ``lexical_stats``, and an
    answer of another class raises there.
    """

    async def search(
        self,
        *,
        query: str,
        limit: int = 10,
        ext: tuple[str, ...] = (),
        ext_not: tuple[str, ...] = (),
        globs: tuple[str, ...] = (),
        globs_not: tuple[str, ...] = (),
        columns: frozenset[str] | None = None,
        scope: ScopeChannel | None = None,
        authority: Authority | None = None,
    ) -> Ranking: ...


@runtime_checkable
class SupportsTraversal(Protocol):
    """The traversal family: read-side traversals over the backend's own subgraph.

    A walk answers a :class:`~vfs.results.Graph`: the nodes it reached,
    each with its depth from the nearest start, and the edges among
    them, apart. A walk that reached nothing answers an empty graph.

    Two rules keep a storage's meta root ``/.vfs`` out of every walk that
    does not name it, and let a walk reach the anchor row the kernel keeps
    there for a tool. A seed may be a live stored row beneath ``/.vfs``,
    but never ``/.vfs`` itself or a path of the trash view beneath it,
    which is refused as ``invalid``. A far end beneath ``/.vfs`` is reached
    by an authored edge and never by an ``fs`` edge, so a walk from ``/``
    by ``fs`` lists nothing beneath ``/.vfs``.
    """

    async def traverse(
        self,
        *,
        method: str,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
    ) -> Graph: ...


@runtime_checkable
class SupportsExec(Protocol):
    """The execution family: run the thing at a path, with words, input, a directory and an environment.

    The kernel passes every keyword on every call. ``path`` is the
    storage's own, as every routed path is; ``args`` is a new tuple of the
    caller's words; ``arguments`` is the caller's own object as given, never
    turned into words, and a storage reads it and does not change it;
    ``stdin`` is passed as given, so ``None`` (no input connected) and
    ``b""`` (input connected and empty) stay apart; ``cwd``
    is the kernel's full path, not the storage's, since a relative word
    names a path of the caller's namespace; ``env`` is a new ``dict`` of
    the caller's mapping, or ``None``.

    A storage that declares ``exec`` holds four obligations. (a) An object
    in ``arguments`` is the same call as the words ``("--json", <the object
    as JSON>)``: a storage that binds words to a schema answers both alike,
    and one with no schema for the thing answers ``invalid`` and runs
    nothing. (b) A thing that takes no input answers connected input with
    ``invalid`` and exit status 2 and runs nothing; unconnected input is
    never refused. (c) It judges the caller's rights at the path itself:
    the kernel asks no permission map for ``exec``. (d) It runs the thing
    once for each call it is sent; the verb takes no request key.
    """

    async def exec(
        self,
        *,
        path: Path,
        args: tuple[str, ...] = (),
        arguments: dict[str, Any] | None = None,
        stdin: bytes | None = None,
        cwd: Path,
        env: dict[str, str] | None = None,
        authority: Authority | None = None,
    ) -> Run: ...


@runtime_checkable
class SupportsGrants(Protocol):
    """The grant family: the rows that decide who sees and writes what.

    A grant names a principal (a ``sub`` or a ``group:`` id), a path
    prefix, and a level — a rung of the ladder ``list < read < add <
    contribute < read_write``; ``set_posture`` writes the everyone row that
    sets what a caller with no grant holds, named by the same rungs
    (``none`` included). Membership is mount-wide, so the
    membership verbs take no path. Each verb answers a
    :class:`~vfs.results.Grants`, which holds no rows, since a grant is
    not a row of the namespace: ``grant``, ``revoke``, ``grants`` and
    ``set_posture`` fill its ``grants``, ``add_member`` and
    ``remove_member`` its ``members``, and ``set_posture`` its
    ``relabel`` once the labels beneath the path are rewritten.

    A storage that keeps grants keeps a record of each change to them,
    committed with the change. The database storage keeps that record in
    ``vfs_rights_history`` and ``vfs_rights_history_subjects``.
    """

    async def grant(
        self,
        *,
        path: Path,
        principal: str,
        level: GrantLevel,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def revoke(
        self,
        *,
        path: Path,
        principal: str,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def grants(
        self,
        *,
        path: Path,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def set_posture(
        self,
        *,
        path: Path,
        posture: Posture,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def add_member(
        self,
        *,
        group: str,
        member: str,
        authority: Authority | None = None,
    ) -> Grants: ...

    async def remove_member(
        self,
        *,
        group: str,
        member: str,
        authority: Authority | None = None,
    ) -> Grants: ...


HOLDS: Final = "holds"
"""The name the rights question carries on its answer. It is not a routed verb."""


@runtime_checkable
class SupportsHolds(Protocol):
    """The rights question, which a storage that keeps grants answers for one caller, level and path.

    ``holds`` reads the rights and writes nothing. It answers the bare
    :class:`~vfs.results.Outcome`, which says only whether it failed. A
    successful answer means the caller holds ``level`` at ``path``. A failed
    answer says why it does not, in the same words a verb would use. The path
    need not hold a row, because a grant or a posture above it decides. For
    many paths at once, see :class:`SupportsRungsAt` and its ``rungs_at``
    method.

    This is not a routed verb. The :term:`kernel` asks it before it changes
    a :term:`mount`, so that a mount change needs ``read_write`` at the
    mount point.
    """

    async def holds(
        self,
        *,
        path: Path,
        level: Rung,
        authority: Authority | None = None,
    ) -> Outcome: ...


RUNGS_AT: Final = "rungs_at"
"""The name the many-path rights question carries on its answer. It is not a routed verb."""


@runtime_checkable
class SupportsRungsAt(Protocol):
    """The many-path rights question: for one caller and many paths, the highest rung held at each.

    ``rungs_at`` reads the rights and writes nothing. Each path is in the
    storage's own coordinates and need not hold a row, because a grant or a
    posture above it decides. On success, ``rungs`` maps every distinct path
    asked to the highest rung the caller holds there, in first-input order,
    with ``none`` present for any path the caller holds nothing at; an empty
    sequence answers an empty mapping. Success means only that the question
    was answered and authorizes nothing — callers must compare each rung by
    rank against what they need. A failure carries ``rungs=None`` and never
    publishes a partial mapping.

    For example, listing three names at ``/.vfs/bin/a``, ``/.vfs/bin/b`` and
    ``/.vfs/bin/c`` asks one ``rungs_at`` call and gets back ``none``,
    ``list`` and ``read``: the listing leaves the first out, shows the
    second bare, and serves the third its manual.

    This is not a routed verb. The :term:`kernel` asks it in process to
    filter catalogues whose names hold no stored row. A storage that
    serves it also takes the kernel's ``held`` on its edge verbs and its
    walk, as :class:`SupportsHeldEnds` says.
    """

    async def rungs_at(
        self,
        *,
        paths: Sequence[Path],
        authority: Authority | None = None,
    ) -> Rungs: ...


Held = frozenset[Path]
"""Seam addresses the kernel hands a storage as held: at each, a named caller is judged to hold ``contribute``."""


@runtime_checkable
class SupportsHeldEnds(Protocol):
    """The edge verbs and the walk of a root storage that serves ``rungs_at``, each taking the kernel's ``held``.

    A word vfs ships is held at ``contribute`` by every named caller, by
    the kernel's catalogue and by no row of any storage. Where the kernel
    proved that rung itself, it hands the root storage the seam address
    as one path of ``held``. At a path in ``held`` the storage asks no
    rung and judges a named caller as holding ``contribute`` there, that
    exact path alone; every other path, the far ends of an edge among
    them, it judges as it does with ``held`` empty. A caller with no name
    and the system are judged as with ``held`` empty. ``held`` is a seam
    keyword: no face has it, and no policy is shown it.

    The kernel passes ``held`` only to a root storage that serves
    :class:`SupportsRungsAt`, and only when it is not empty, so a storage
    that serves ``rungs_at`` takes this keyword on all three methods. A
    storage that keeps no grants is never handed it.
    """

    async def mkedge(
        self,
        *,
        edges: list[Edge],
        provenance: str = "system",
        authority: Authority | None = None,
        held: Held = frozenset(),
    ) -> Rows[EdgeChange]: ...

    async def rmedge(
        self,
        *,
        edges: list[Edge],
        authority: Authority | None = None,
        held: Held = frozenset(),
    ) -> Rows[EdgeChange]: ...

    async def traverse(
        self,
        *,
        method: str,
        path: Path | None = None,
        paths: Sequence[Path] | None = None,
        depth: int | None = TRAVERSE_DEPTH_DEFAULT,
        edge_types: tuple[str, ...] = (),
        edge_types_not: tuple[str, ...] = (),
        minimal: bool = False,
        limit: int | None = TRAVERSE_LIMIT_DEFAULT,
        columns: frozenset[str] | None = None,
        authority: Authority | None = None,
        held: Held = frozenset(),
    ) -> Graph: ...


ADMITS: Final = "admits"
"""The name the pre-flight judgement method carries in ANSWERS. It is not a routed verb."""


@runtime_checkable
class SupportsAdmits(Protocol):
    """Pre-flight rights judgement for a changing verb, without mutating or taking a lock.

    ``admits`` runs the verb's own judgement function inside an unfenced read
    session and returns an :class:`~vfs.results.Outcome` carrying
    ``ops=(call.op,)``. A successful answer means the caller's rights pass on
    that read snapshot; a failed answer carries the exact refusals the verb
    would return up to the rights boundary, in order. Rights are revalidated
    against the mount's revisions in the read session; between ``admits`` and
    the subsequent verb call, concurrent rights changes may still commit, and
    the verb always re-checks inside its own transaction. The sole
    single-snapshot exception is a chained multi-pair ``move`` or ``copy``
    batch whose later pair acts on rows created or moved by an earlier pair of
    the same call, which remains judged and rolled back in the transfer body.
    """

    async def admits(
        self,
        call: ChangingCall,
        *,
        authority: Authority | None = None,
    ) -> Outcome: ...


@runtime_checkable
class SupportsReplayLookup(Protocol):
    """Read-only, lock-free lookup of a kept answer for one of ``KEYED_OPS``.

    ``lookup_replay`` inspects stored answers without opening a writer
    transaction, taking a lock, or claiming the key. It returns the kept
    answer (carrying ``vfs.replayed``) on a hit, a replay refusal
    (``vfs.invalid`` on changed arguments, ``vfs.internal`` on damaged pages,
    or ``vfs.unsupported`` / ``vfs.invalid`` when the storage keeps no answers
    or rejects the key), or ``None`` on a miss.
    """

    async def lookup_replay(
        self,
        call: KeyedStorageCall,
        *,
        request_key: str,
        authority: Authority | None = None,
    ) -> Outcome | None: ...


@runtime_checkable
class SupportsOpenPostures(Protocol):
    """Optional startup inspection: list anonymously writable posture rows on a storage.

    Returns every stored everyone-posture row whose level allows writes
    (``add``, ``contribute``, or ``read_write``), ordered by ``path_prefix``
    with relative :class:`~vfs.paths.Path` prefixes. This is a host-side check
    and is not a routed verb or capability.
    """

    async def open_postures(self) -> Sequence[tuple[Path, Rung]]: ...


FolderLeft = Literal["empty", "deleted_rows", "live_folder"]
"""What a purge slice left at its path: nothing, deleted rows still to remove, or a live row that stops it."""

NO_LIFE: Final = ""
"""The life answered for a live directory at a folder's path that no session's make wrote a life on."""


@runtime_checkable
class SupportsHomes(Protocol):
    """Optional: a root storage that keeps a home beneath ``/home`` for each caller that has one.

    The kernel calls ``keep_homes`` once, when it is built with homes on, and no caller's verb
    reaches it. From then on the storage gives each named subject ``read_write`` at its own
    home, ``/home/<owner's segment>``, by a rule its rights compile applies and that stores no
    row. It makes a caller's home the first time that caller writes beneath it, sealing ``/home``
    to everyone the first time a home is made, and a named caller's retention pass takes nothing
    beneath ``/home``. A storage may keep homes and keep no session folders.
    """

    def keep_homes(self) -> None:
        """Give each named subject its home from now on; called once, with no I/O."""
        ...


TOOL_HEADS: Final[tuple[str, str]] = ("/bin", "/mcp")
"""The two directories of a root storage beneath which a tool's entry stands."""


class ToolText(NamedTuple):
    """A tool's entry to write: its path strictly beneath one of :data:`TOOL_HEADS`, and its manual's text."""

    path: str
    text: str


class StoredTool(NamedTuple):
    """What is stored at a tool's path: the row's kind, the sha256 of its text, its executable bit and its mark.

    ``content_hash`` is the hash :class:`~vfs.models.Entry` measures, so a process compares the hash
    of its own manual with it and reads no manual; a directory holds ``None``. ``tool`` is true only
    on a row the system's write of tools wrote and nothing has moved since.
    """

    kind: ObjectKind
    content_hash: str | None
    executable: bool
    tool: bool


@runtime_checkable
class SupportsToolEntries(Protocol):
    """Optional: a root storage that keeps the entries of tools beneath ``/bin`` and ``/mcp``.

    The kernel calls ``keep_tools`` once, on its root storage, and no caller's verb reaches it.
    From then on no authority but the system holds a rung above ``read`` at or beneath either
    of :data:`TOOL_HEADS`, whatever the posture or a grant there or above gives; below ``read``
    the posture and the grants decide as they do everywhere. A storage mounted anywhere else is
    never told, and a ``bin`` directory in it is an ordinary directory.
    """

    def keep_tools(self) -> None:
        """Hold every caller but the system at ``read`` or below beneath the heads from now on; no I/O."""
        ...

    async def stored_tools(self, paths: Sequence[str]) -> dict[str, StoredTool] | ResultError:
        """What the live row at each of *paths* holds, as the system, reading no body; a path with none is absent."""
        ...

    async def write_tools(self, texts: Sequence[ToolText]) -> Rows[Change]:
        """Write each text as the system, executable, and mark each row a tool's; whole or not at all."""
        ...


@runtime_checkable
class SupportsSessionFolders(Protocol):
    """Optional: a root storage that keeps each session's folder under ``/tmp``.

    The kernel calls these five members and no caller's verb reaches
    them. ``keep_session_folders`` is called once, when the kernel is
    built, and from then on the storage keeps every caller out of
    ``/tmp`` except through the folder its authority names. A folder is
    the directory ``/tmp/<owner's segment>/<id>``, and its life is the
    life of the session row it was made for. A live directory at a
    folder's path that carries no life, which only the system authority
    can make, is answered as :data:`NO_LIFE` and is deleted by it: it
    is no session's, and it is ended like a folder of an ended life. A
    classified failure of a read or a make is returned as a
    :class:`~vfs.results.ResultError`, never raised.
    """

    def keep_session_folders(self) -> None:
        """Seal ``/tmp`` from every caller that reaches it through no session; called once, with no I/O."""
        ...

    async def session_folder_life(self, folder: str) -> str | ResultError | None:
        """The life of the live folder at *folder*: ``None`` for no live row, ``NO_LIFE`` for a row with no life."""
        ...

    async def make_session_folder(self, folder: str, *, life: str) -> str | ResultError | None:
        """Make the folder for *life* where no row stands at or beneath it, and answer the life that stands.

        A live folder is left as it is and its own life is answered.
        ``None`` says deleted rows stand at or beneath the path and
        nothing was made. ``/tmp`` and the owner's directory are made
        with it when they are missing.
        """
        ...

    async def delete_session_folder(self, folder: str, *, life: str) -> Rows[Change]:
        """Delete the live folder at *folder* and every row beneath it when it carries *life*; else change nothing."""
        ...

    async def purge_session_folder(self, path: str, *, limit: int) -> tuple[Rows[Change], FolderLeft]:
        """Remove for good at most *limit* deleted rows at or beneath *path*, deepest first.

        A live row at *path* stops the slice before it removes a row,
        and the answer says ``live_folder``. Live rows beneath a path
        with no live row of its own are left.
        """
        ...


@runtime_checkable
class SupportsSessionChanges(Protocol):
    """Optional: a storage that keeps the record of what sessions changed on it.

    A storage that declares the trait ``session_changes`` as
    ``recorded`` takes the keyword ``filing`` on each changing method
    and writes one row for each entry the change touched, in the
    change's own transaction. The kernel calls these members and no
    caller's verb reaches them: the first two keep and end the record,
    and the other three are what a rewind that puts files back reads.
    """

    async def session_changes(
        self, *, life: str, from_turn: int, after: ChangeCursor | None = None, limit: int
    ) -> ChangePage | ResultError:
        """One page of what the session of *life* changed in turns numbered *from_turn* and later, newest first.

        ``ValueError`` is raised for a *limit* outside 1 to
        ``CHANGES_PAGE_MAX`` and for a negative *from_turn*. A storage
        that cannot be read answers its fact in place of a page.
        """
        ...

    async def end_session_changes(self, lives: Sequence[str]) -> Mapping[str, ResultError]:
        """Remove every row of each of *lives*, and answer each life that could not be ended with why."""
        ...

    async def find_entries(
        self,
        *,
        entries: Sequence[tuple[str, int]],
        paths: Sequence[str],
        members: Sequence[tuple[str, str]] = (),
        authority: Authority | None = None,
    ) -> tuple[Mapping[str, EntryNow], Mapping[str, PathNow], Mapping[tuple[str, str], str]] | ResultError:
        """Where each of *entries*, an entry id and a version, stands, and the live entry at each of *paths*.

        Each of *members* is the root of a trash set and a path, and is
        answered with the id of the set's row at that path, where it
        holds one. An entry, a path or a member *authority* may not
        list is answered as absent. A storage that cannot be read
        answers its fact.
        """
        ...

    async def read_versions(
        self, *, targets: Sequence[VersionReadTarget], authority: Authority | None = None
    ) -> Rows[EntryRow]:
        """Each target's entry as it was at the version named, judged as ``read`` judges *authority* at its path."""
        ...

    async def entries_beneath(
        self, *, entry_id: str, after: str | None = None, limit: int
    ) -> tuple[Sequence[Beneath], str | None] | ResultError:
        """One page, by path, of the entries that go with the directory *entry_id* when it is deleted.

        The second value is where the next page begins, or ``None`` at
        the end. Every entry is answered, whoever may list it.
        """
        ...


@runtime_checkable
class StorageBackend(SupportsRead, Protocol):
    """What a mount-table entry binds: identity, declared capability, read verbs.

    The read family is the *verb* minimum — a backend that cannot even be
    read is not a storage backend — and three identity members are required
    besides: ``name`` and ``description`` say what this backend is (mount
    administration reads the live ``description``), and
    ``capabilities()`` declares the ops it honestly answers.  Declaration
    beats inference: an adapter's method surface says nothing about what
    its wrapped namespace supports, and a wire client's set is whatever
    the far side advertises.  Site legality has no probe — ``mkdir`` and
    the other mutation verbs check and act in one call.
    """

    name: str
    description: str

    def capabilities(self) -> frozenset[Op]: ...


@runtime_checkable
class SupportsTraits(Protocol):
    """Optional declared operating qualities — how the verbs are served.

    ``capabilities()`` says which ops a backend answers; ``traits()`` says
    with what qualities — grep's tier and staleness window, the version
    encoding, the durability tier, the atomic unit, the create-arbitration mode. Keys come
    from :data:`TRAIT_KEYS`, values from :data:`TRAIT_VALUES`; an absent
    key is "not declared," never an implied default. Declaration beats
    discovery: staleness and durability are contracts a caller must be
    able to read, not surprises to probe for.

    ``durability`` says what a commit that returned survives: ``full``, a
    crash of the engine's host, process, operating system or power;
    ``relaxed``, such a crash may lose it. A database storage reads it
    from the engine's own settings on its live connection once, at first
    touch: SQLite's ``synchronous`` of the mount's database, ``full`` at
    FULL or EXTRA; Postgres's ``synchronous_commit`` and ``fsync``, ``full``
    only when the first is not ``off`` and the second is ``on``. It reports
    the engine's own commit-flush settings, not whether the platform's flush
    reaches the disk (macOS without ``fullfsync``), nor Postgres's
    ``full_page_writes``, which is safely off on storage that never tears a
    page. The key is absent before first touch, in memory and on an engine
    vfs does not tune, and a setting changed later is not seen.

    ``atomic_unit`` says how much of one mutation call commits whole or
    not at all: ``call``, the whole call at any batch size; ``mount``,
    the part of the call on each mount, for a storage that wraps another
    kernel; ``row``, each row by itself, for a peer with no batch
    transaction. A database storage declares ``call`` on SQLite and
    Postgres, whose rollback the conformance legs prove, and nothing on
    an engine vfs does not tune. An absent key is not declared, and a
    caller then assumes no more than ``row``.

    ``vid``, declared as ``entry_version``, is four promises: every row
    the backend returns with a version carries a vid of the public shape
    (:func:`vfs.vid.is_vid`); two of its rows carry equal vids when, and
    only when, they are the same entry at the same version; and no vid of
    another storage equals one of its own, short of a digest collision.
    And it honours ``if_vids`` (and ``if_dest_vids`` on ``move`` and
    ``copy``), the mark ``ABSENT`` included, inside the transaction that
    changes the row. A backend that does not declare it
    fills no vid, its rows carry a version alone, and the kernel refuses
    a change that requires a vid there with ``unsupported`` before the
    backend is called. A backend that wants to declare it may mint with
    :class:`vfs.vid.VidMint` over any identity that is its own.

    ``read_check``, declared as ``content_hash``, promises that a read
    serving a whole body with a recorded hash checks it, refuses one that
    fails as ``integrity`` once a second read agrees, and serves a
    mismatched or unhashed body with that warning under ``verify=False``.
    Combined with ``read_range`` (declared as ``engine``), ranged reads
    still report structural faults on any range, verify complete windows
    (``range_verified=True``), and mark proper partial slices and
    renderings ``range_verified=False``. A backend without ``read_check``
    serves its bodies unchecked and stamps ``range_verified=False`` on
    every delivered slice.

    ``replay``, declared as ``keyed``, promises that the backend takes a
    keyword-only ``request_key`` on each method of ``KEYED_OPS`` it serves,
    and that a call that committed, sent again with the same key, by the
    same caller, with the same arguments, within the time the backend keeps
    answers, gets its first answer back and changes nothing. A call that was
    refused keeps no answer, so sent again it runs again and is judged
    afresh. A mount whose storage does not
    declare it refuses a keyed call with ``unsupported`` before the storage
    is called. A backend that declares it does so from construction, never
    only after its first touch as ``durability`` is, because the kernel
    reads it before the backend is first called.

    ``transfer_replace``, declared as ``undoable``, promises that ``move`` and
    ``copy`` accept ``replace=True`` for file-over-file pairs: a replacing move
    keeps the moved file's identity and tombstones the occupant restorably, and
    a replacing copy updates the occupant in place while archiving its old body.
    """

    def traits(self) -> Mapping[str, str]: ...


@runtime_checkable
class SupportsRebuild(Protocol):
    """Optional index maintenance: a backend with a built search tier exposes ``rebuild`` and ``refresh``.

    The contract both share: idempotent-cheap when nothing is dirty, safe
    under rivals — one runner at a time holds the index lease, a live rival
    refuses with a retryable ``conflict``, a publish that loses its race
    classifies ``conflict`` — and never required for correctness but in one
    case: between passes ``grep`` and ``search`` serve correct results from
    their scan tier. The case is an upgrade of vfs that changes the gram
    options: until a ``rebuild`` publishes, a ``grep`` that reads the index
    answers ``unavailable``, and every other call is served.

    ``rebuild`` is the full pass, O(corpus): it renders the binaries whose
    stamp misses, re-splits and rebuilds the whole index into one epoch,
    folds every delta back into it, re-converges the path segments, the
    edges and the directory flags, recomputes the ranking priors, fills
    missing vectors, and runs the mount's sliced trash retention pass (and
    expired replay reclaim) so expired deleted entries are removed without
    a separate ``destroy`` call. It never refuses for want of a published
    index.

    ``refresh`` is the incremental pass, O(dirty): it renders, chunks and
    indexes only what writes changed since the last pass into a delta that
    readers union with the published index, flips without re-posting an
    entry whose chunks are already indexed, and fills the vectors of the
    chunks it split; it runs no segment, edge, flag, prior, or retention
    pass, so a prior is up to one rebuild old. It refuses, ``unavailable``
    and naming ``rebuild``, when no index is published yet, the published
    one holds no text, or it was built under other index options. A file a
    refresh left unembedded (a refused text, a provider outage, slices
    committed before a lost lease, files written while the stored model
    identity is stale) is ranked by the lexical leg alone until the next
    rebuild, and no answer marks such a hit.
    Start refreshes at least four thirds of the search wall apart, or a
    search on an engine without a snapshot pin can exhaust its retries.

    Each pass answers a :class:`~vfs.results.Maintenance`, which holds no
    rows: ``rendering`` is what the pass rendered, ``embedding`` what it
    embedded, and ``retention`` what a completed ``rebuild`` reclaimed
    (``None`` on ``refresh``), each ``None`` when the pass did not run or
    touch that step, and its warnings and failure are the answer's errors.
    """

    async def rebuild(self) -> Maintenance: ...

    async def refresh(self) -> Maintenance: ...


@runtime_checkable
class SupportsClose(Protocol):
    """Optional disposal: a backend that owns an engine or session exposes ``close``.

    The router's ``close()`` walks its table and disposes each bound
    backend through this (identity-deduped, ``owned``-gated).  The
    contract: ``close`` is idempotent — a second call is a no-op, not an
    error — and dead-peer-tolerant — a wire backend whose peer is already
    gone swallows the transport failure and completes its own teardown.
    """

    async def close(self) -> None: ...


@runtime_checkable
class SupportsInstallExtensions(Protocol):
    """Optional install: a backend whose database needs software put in place exposes ``install_extensions``.

    The router's ``install_extensions(path)`` reaches it through this. It is a developer's act, not an
    operation: no capability declares it and no mask hides it. The contract: the call is idempotent,
    first touch never makes it, and every outcome, a role that may not install among them, is the bare
    :class:`~vfs.results.Outcome`, which says only whether it failed, and never a raise.
    """

    async def install_extensions(self) -> Outcome: ...


@dataclass(frozen=True, slots=True)
class RecordPlace:
    """The database the kernel keeps its records in: sessions, turns, jobs, and what they saw.

    A file system keeps its records in the place its root storage names
    through ``record_place``. ``url`` is a SQLAlchemy URL of SQLite or of
    Postgres, as text or as SQLAlchemy's ``URL``, and the kernel builds an
    engine of its own on it, beside the storage's, with
    ``engine_arguments`` and in ``schema``. ``label`` is how a message
    names the place, a file's path or a schema's name, and never a URL,
    which can hold a password. ``durable`` is false for a database in
    memory, whose records end with the process.

    A place is printed with its label, its schema and ``durable``, and
    never with its URL or its arguments, so a log or a traceback shows
    no password.
    """

    url: str | URL = field(repr=False)
    label: str
    engine_arguments: Mapping[str, Any] | None = field(default=None, repr=False, hash=False)
    schema: str | None = None
    durable: bool = True

    @classmethod
    def in_memory(cls) -> RecordPlace:
        """A private SQLite database in memory, which no other process sees and which ends with this one."""
        return cls(url="sqlite+aiosqlite://", label="memory", durable=False)


@runtime_checkable
class SupportsRecordPlace(Protocol):
    """Optional: the database where the kernel keeps its records, when this storage is the root.

    ``record_place`` is read once, when the file system is made, and does
    no I/O. A storage that has no such attribute, or returns ``None``,
    has its file system keep its records in memory. A storage that
    returns a :class:`RecordPlace` names a SQLite file or a Postgres
    database, and writes no table and no statement for it: the kernel
    makes and writes its own tables there. It is not a capability,
    because no verb reaches a record.
    """

    @property
    def record_place(self) -> RecordPlace | None: ...


# ---------------------------------------------------------------------------
# Target shaping — the protocol-level addressing rules every backend shares
# ---------------------------------------------------------------------------


def targets_of(
    path: Path | None,
    paths: Sequence[Path] | None,
    *,
    default: Path | None = None,
) -> list[Path]:
    """The paths an op addresses: the single path, the batch's paths, or *default*."""
    if path is not None:
        return [path]
    if paths is not None:
        return list(paths)
    return [default] if default is not None else []


# ---------------------------------------------------------------------------
# Capability self-derivation
# ---------------------------------------------------------------------------

_FAMILY_OPS: Final[tuple[tuple[type, frozenset[Op]], ...]] = (
    (SupportsRead, frozenset({"read", "stat", "ls", "tree"})),
    (SupportsHistory, frozenset({"versions"})),
    (SupportsPatternSearch, frozenset({"glob", "grep"})),
    (SupportsRankedSearch, frozenset({"search"})),
    (SupportsMutation, MUTATING_OPS - MODE_OPS - ACCEPT_BODY_OPS),
    (SupportsModes, MODE_OPS),
    (SupportsAcceptBody, ACCEPT_BODY_OPS),
    (SupportsTraversal, frozenset({"traverse"})),
    (SupportsExec, frozenset({"exec"})),
    (SupportsGrants, GRANT_OPS),
)


def storage_ops(storage: object) -> frozenset[Op]:
    """Derive an op set from the ``Supports*`` families *storage* satisfies.

    A convenience for *implementing* ``capabilities()`` on an in-process
    backend whose method surface is its truth — ``return storage_ops(self)``
    stays in sync as families are added.  The router never calls this: the
    gate consults only the declared ``capabilities()``.  Indirection must
    not use it — an adapter or wire client defines every verb method
    regardless of what its far side supports, so its surface lies; those
    backends forward the wrapped router's set or derive from the peer's
    advertised tools instead.
    """
    ops: set[Op] = set()
    for family, family_ops in _FAMILY_OPS:
        if isinstance(storage, family):
            ops |= family_ops
    return frozenset(ops)
