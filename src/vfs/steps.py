# ruff: noqa: RUF009
"""Typed verb step classes — the single source of truth for every verb's arguments.

Each verb in :data:`~vfs.ops.Op` has one frozen dataclass here,
carrying its parameter rows via :func:`param`. :data:`vfs.params.PARAMS` is
built from :data:`STEPS` at import time so verb parameters are never written
twice.

Adding a parameter means adding one :func:`param` field on its step class and
updating ``tests/fixtures/params/table.json``. Adding a verb means adding its
name to :data:`~vfs.ops.Op`, declaring its step class here (subclassing
:class:`Mutation` when the verb belongs to :data:`~vfs.ops.WRITE_GATED_OPS`,
else :class:`Step`), registering it in :data:`STEPS` in ``Op`` order,
recording its rows in ``tests/fixtures/params/table.json``, naming the
paths it acts on in ``_raw_reach_of``, and listing it in ``_SUBTREE_VERBS``
when it reaches everything beneath those paths. A field keeps the name of
the verb's parameter, ``paths`` included, and the type the verb gives it.

``param()`` and its shared row factories return ``dataclasses.field(...)``
descriptors whose runtime defaults are immutable scalars or empty tuples,
never mutable instances; ``RUF009`` is disabled at file scope for that reason.
"""

from __future__ import annotations

from collections.abc import (  # noqa: TC003 — get_type_hints resolves step annotations at runtime
    Callable,
    Iterable,
    Mapping,
)
from dataclasses import InitVar, dataclass, field, fields
from types import MappingProxyType
from typing import Any, ClassVar, Final, Literal, NamedTuple, assert_never, cast, get_args

from vfs.authority import Authority  # noqa: TC001 — get_type_hints resolves step annotations at runtime
from vfs.models import Edge, Entry  # noqa: TC001 — get_type_hints resolves step annotations at runtime
from vfs.ops import (
    KEYED_OPS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
    TRAVERSE_METHODS,
    AuthoredProvenance,
    ByteRange,
    CaseMode,
    GrepOutputMode,
    Op,
    TwoPathOperation,
)
from vfs.paths import ROOT, ObjectKind, Path, address_of, resolve_path, strip_trash_head
from vfs.storage.grants import GRANTABLE_LEVELS, GrantLevel, Posture
from vfs.storage.replace import EditOperation  # noqa: TC001 — get_type_hints resolves step annotations at runtime
from vfs.vid import Vid  # noqa: TC001 — get_type_hints resolves step annotations at runtime

# ---------------------------------------------------------------------------
# Parameter row types, constants, and descriptor
# ---------------------------------------------------------------------------

ParamKind = Literal[
    "path",  # gated downstream by resolve_path — presence checked here only
    "str",
    "bytes",
    "int",
    "bool",
    "dict",
    "vid",  # a vid, the 20 characters a result carries, or the mark ABSENT
    "vids",  # mapping of a path to the vid required there, or to the mark ABSENT
    "str_seq",  # tuple or list of str; str/bytes/iterables rejected
    "str_set",  # frozenset/set/tuple/list of str
    "str_map",  # mapping of str to str
    "path_seq",  # tuple or list of str naming a batch's entries; an empty one is an empty batch
    "entries",  # model kinds: declared for drift/schema, validated
    "edits",  # downstream where their classes live
    "pairs",
    "edges",
    "authority",  # the verified Authority value; never on the wire
    "range",  # a pair of integers (offset, length), each inside the int domain
    "request_key",  # 1 to 255 characters from ! to ~, never shown in a refusal
    "version_key",  # "<version>.<vid>" continuation token for versions(after=...)
]

# The shared ceiling on every int channel: the tightest integer all of
# vfs's seams carry alike — 32-bit FFI paths, SQL INT columns, JSON.
INT_CEILING: Final = 2**31 - 1

CASE_MODES: Final[frozenset[str]] = frozenset(get_args(CaseMode))
OUTPUT_MODES: Final[frozenset[str]] = frozenset(get_args(GrepOutputMode))
OBJECT_KINDS: Final[frozenset[str]] = frozenset(get_args(ObjectKind))
GRANTABLE: Final[frozenset[str]] = frozenset(GRANTABLE_LEVELS)
POSTURES: Final[frozenset[str]] = frozenset(get_args(Posture))
PROVENANCES: Final[frozenset[str]] = frozenset(get_args(AuthoredProvenance))


class ParamSpec(NamedTuple):
    """One parameter's ingress contract — type kind, domain, and schema facts.

    ``nullable`` mirrors the signature: ``None`` passes only where the
    annotation says ``| None`` — a JSON ``null`` against anything else
    classifies through the kind's own type message.
    """

    name: str
    kind: ParamKind
    required: bool = False
    nullable: bool = True
    minimum: int | None = None
    maximum: int | None = None
    choices: frozenset[str] | None = None
    default: object = None
    doc: str = ""


_ROW_META: Final = "vfs.param"

AUTHORITY_ROW: Final = ParamSpec(
    "authority",
    "authority",
    doc="the verified authority behind the call; never on the wire",
)
REQUEST_KEY_ROW: Final = ParamSpec(
    "request_key",
    "request_key",
    doc="a name for this call, so that the same call sent again after it committed gets its first answer back",
)


def param(
    kind: ParamKind,
    *,
    name: str | None = None,
    required: bool = False,
    nullable: bool = True,
    minimum: int | None = None,
    maximum: int | None = None,
    choices: frozenset[str] | None = None,
    default: object = None,
    doc: str = "",
) -> Any:
    """Declare one verb parameter field carrying its :class:`ParamSpec` row in field metadata."""
    spec = ParamSpec(
        name=name or "",
        kind=kind,
        required=required,
        nullable=nullable,
        minimum=minimum,
        maximum=maximum,
        choices=choices,
        default=None if required else default,
        doc=doc,
    )
    if required:
        return field(metadata={_ROW_META: spec})
    return field(default=default, metadata={_ROW_META: spec})


# Shared row factories — one call per class so no dataclass Field is shared across classes.


def _columns() -> Any:
    return param("str_set", doc="row fields to fetch and render")


def _batch_paths() -> Any:
    return param("path_seq", doc="batch form: the entries addressed, each by its path")


def _scope_paths() -> Any:
    return param(
        "str_seq",
        doc="the roots to look beneath; None reaches every mount, and an empty sequence finds nothing",
    )


def _after() -> Any:
    return param("path", doc="resume after this row's path: the previous page's next_after")


def _limit() -> Any:
    return param("int", minimum=1, maximum=INT_CEILING, doc="most rows on one page; None lists every row")


def _principal() -> Any:
    return param("str", required=True, doc="a user's sub or a group:<name> id")


def _group() -> Any:
    return param("str", required=True, doc="the group id, group:<name>")


def _member() -> Any:
    return param("str", required=True, doc="a user's sub or a nested group:<name> id")


def _mount_path() -> Any:
    return param("path", nullable=False, default="/", doc="any path on the mount whose memberships change")


def _edges() -> Any:
    return param("edges", doc="batch form: validated Edge models")


def _edge_source() -> Any:
    return param("path", doc="sugar form: edge tail endpoint")


def _edge_target() -> Any:
    return param("path", doc="sugar form: edge head endpoint")


def _edge_type() -> Any:
    return param("str", doc="sugar form: edge label, one path segment")


# ---------------------------------------------------------------------------
# Base classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Line:
    """One shell line that invoked a step."""

    text: str
    cwd: str


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Step:
    """Base class of every verb step.

    ``reach`` holds every path the step acts on; a step's own ``paths``
    field, where its verb has one, is the caller's argument as given.
    A policy decides on ``touches()`` or ``reach``, never on ``paths``:
    ``paths`` is ``None`` on a call that names one path and absent on a
    step class whose verb takes no such argument, and the original path
    of a trash address and a destination are in ``reach`` only.

    A trash address on any mount, ``<mount>/.vfs/trash/<rest>``, adds the
    original path ``<mount>/<rest>`` beside itself, so ``touches`` matches
    both names.
    The bare trash root of a mount, ``<mount>/.vfs/trash``, adds the
    mount's root path, so a listing there is judged as the same listing
    of the mount's root is, and a step that reaches nothing beneath its
    reach touches the root alone. A ``destroy`` there is the retention
    pass and adds nothing.

    Which mount holds a path is asked of ``mount_of``, a
    construction-only argument that returns the path of the deepest
    mount at or above a path; the kernel fills it from its mount table.
    A step made by hand without it is read as one root mount, where only
    ``/.vfs/trash`` is a trash head; the text ``/.vfs/trash/`` deeper in
    a path is a trash address only where ``mount_of`` names a mount that
    ends just before it.
    """

    verb: ClassVar[Op]
    authority: Authority
    via: Line | None = None
    reach: tuple[Path, ...] = field(init=False)
    subtree: bool = field(init=False)
    mount_of: InitVar[Callable[[Path], Path] | None] = None

    def __post_init__(self, mount_of: Callable[[Path], Path] | None) -> None:
        object.__setattr__(self, "reach", _reach_of(self, _root_mount if mount_of is None else mount_of))
        object.__setattr__(self, "subtree", _subtree_of(self))

    def touches(self, path: str | Path) -> bool:
        """Whether this step reaches *path* (itself, beneath it, or above it when ``subtree`` is true)."""
        if isinstance(path, str) and not path.startswith("/"):
            msg = f"touches requires an absolute path starting with '/': {path!r}"
            raise ValueError(msg)
        resolved = resolve_path(path)
        if resolved.path is None:
            raise ValueError(resolved.error or f"invalid path: {path!r}")
        target = resolved.path
        for candidate in self.reach:
            if candidate == target or _is_under(candidate, target):
                return True
            if self.subtree and _is_under(target, candidate):
                return True
        return False

    def __repr__(self) -> str:
        count = len(self.reach)
        first = str(self.reach[0]) if count else ""
        noun = "path" if count == 1 else "paths"
        return f"{type(self).__name__}({first}, {count} {noun}, {self.authority.actor.kind})"


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Mutation(Step):
    """Base class of every write-gated verb step (``WRITE_GATED_OPS``)."""


# ---------------------------------------------------------------------------
# Verb step classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class ReadStep(Step):
    """A ``read`` that is about to run."""

    verb: ClassVar[Op] = "read"
    path: Path | None = param("path", doc="the entry to read")
    paths: tuple[Path, ...] | None = _batch_paths()
    columns: frozenset[str] | None = _columns()
    verify: bool = param(
        "bool",
        nullable=False,
        default=True,
        doc="check each served body against its recorded hash; False serves a damaged body with a warning",
    )
    range: ByteRange | None = param(
        "range", minimum=0, maximum=INT_CEILING, doc="(offset, length) in bytes of each body"
    )
    version: int | None = param(
        "int",
        minimum=1,
        maximum=INT_CEILING,
        doc="read one file at version N (resolving to the newest stored body at or below N)",
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class StatStep(Step):
    """A ``stat`` that is about to run."""

    verb: ClassVar[Op] = "stat"
    path: Path | None = param("path", doc="the entry to stat")
    paths: tuple[Path, ...] | None = _batch_paths()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class VersionsStep(Step):
    """A ``versions`` that is about to run."""

    verb: ClassVar[Op] = "versions"
    path: Path | None = param("path", doc="the file whose versions to list")
    paths: tuple[Path, ...] | None = _batch_paths()
    after: str | None = param(
        "version_key", doc="resume after this version key: the previous page's next_versions[path]"
    )
    limit: int | None = _limit()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class LsStep(Step):
    """An ``ls`` that is about to run."""

    verb: ClassVar[Op] = "ls"
    path: Path | None = param("path", doc="the directory to list")
    paths: tuple[Path, ...] | None = _batch_paths()
    after: Path | None = _after()
    limit: int | None = _limit()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class TreeStep(Step):
    """A ``tree`` that is about to run."""

    verb: ClassVar[Op] = "tree"
    path: Path = param("path", required=True, doc="the region root")
    max_depth: int | None = param("int", minimum=1, maximum=INT_CEILING, doc="depth budget; None is unbounded")
    after: Path | None = _after()
    limit: int | None = _limit()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class WriteStep(Mutation):
    """A ``write`` that is about to run."""

    verb: ClassVar[Op] = "write"
    entries: tuple[Entry, ...] | None = param("entries", doc="batch form: entries route by their own paths")
    path: Path | None = param("path", doc="single form: the file to write")
    content: str | None = param("str", doc="single form: the file's text body")
    data: bytes | None = param("bytes", doc="single form: the file's bytes body; its text is a rendering")
    if_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form: the vid of the file the write replaces, or ABSENT"
    )
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named file's path, or ABSENT"
    )
    if_absent: bool = param("bool", nullable=False, default=False, doc="create only: refuse a path that is held")
    append: bool = param("bool", nullable=False, default=False, doc="single form: add the body to the file's end")
    parents: bool = param("bool", nullable=False, default=False, doc="mint missing ancestors, mkdir -p style")
    executable: bool | None = param("bool", doc="single form: set or clear the file's executable bit; None keeps it")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class ChmodStep(Mutation):
    """A ``chmod`` that is about to run."""

    verb: ClassVar[Op] = "chmod"
    path: Path | None = param("path", doc="the file whose executable bit is set or cleared")
    paths: tuple[Path, ...] | None = _batch_paths()
    executable: bool = param(
        "bool",
        required=True,
        nullable=False,
        doc="True sets the file's executable bit, False clears it",
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class EditStep(Mutation):
    """An ``edit`` that is about to run."""

    verb: ClassVar[Op] = "edit"
    path: Path | None = param("path", doc="the file to edit")
    old: str | None = param("str", doc="sugar form: text to find")
    new: str | None = param("str", doc="sugar form: replacement text")
    edits: tuple[EditOperation, ...] | None = param("edits", doc="native form: sequential, atomic EditOperation list")
    paths: tuple[Path, ...] | None = _batch_paths()
    replace_all: bool = param("bool", nullable=False, default=False, doc="replace every match of old")
    if_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form: the vid of the file the edit changes, or ABSENT"
    )
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named row's path, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class DeleteStep(Mutation):
    """A ``delete`` that is about to run."""

    verb: ClassVar[Op] = "delete"
    path: Path | None = param("path", doc="the entry to delete")
    paths: tuple[Path, ...] | None = _batch_paths()
    cascade: bool = param("bool", nullable=False, default=True, doc="delete the subtree beneath a directory")
    if_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form: the vid of the entry the delete changes, or ABSENT"
    )
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named row's path, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class RestoreStep(Mutation):
    """A ``restore`` that is about to run."""

    verb: ClassVar[Op] = "restore"
    path: Path | None = param("path", doc="the original path — or the exact trash-side path — of the row to restore")
    paths: tuple[Path, ...] | None = _batch_paths()
    to: Path | None = param("path", doc="optional destination path on the same mount for a single restored entry")
    parents: bool = param(
        "bool",
        nullable=False,
        default=False,
        doc="create missing live ancestor directories along the destination path",
    )
    if_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form: the vid of the tombstone the restore changes, or ABSENT"
    )
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named row's path, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class DestroyStep(Mutation):
    """A ``destroy`` that is about to run."""

    verb: ClassVar[Op] = "destroy"
    path: Path = param(
        "path",
        nullable=False,
        default="/.vfs/trash",
        doc="the trash view's head runs retention; a trash path beneath it destroys the newest deleted root there",
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class AcceptBodyStep(Mutation):
    """An ``accept_body`` that is about to run."""

    verb: ClassVar[Op] = "accept_body"
    path: Path = param("path", required=True, doc="the file whose stored body to accept")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class MkdirStep(Mutation):
    """A ``mkdir`` that is about to run."""

    verb: ClassVar[Op] = "mkdir"
    path: Path = param("path", required=True, doc="the directory to create")
    parents: bool = param("bool", nullable=False, default=False, doc="mint missing ancestors")
    exist_ok: bool = param("bool", nullable=False, default=False, doc="forgive an existing directory")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class MkedgeStep(Mutation):
    """A ``mkedge`` that is about to run."""

    verb: ClassVar[Op] = "mkedge"
    edges: tuple[Edge, ...] | None = _edges()
    source: Path | None = _edge_source()
    target: Path | None = _edge_target()
    edge_type: str | None = _edge_type()
    provenance: AuthoredProvenance = param(
        "str",
        nullable=False,
        default="system",
        choices=PROVENANCES,
        doc="author class stamped on every edge in the call; 'extracted' is reserved to rebuild",
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class RmedgeStep(Mutation):
    """An ``rmedge`` that is about to run."""

    verb: ClassVar[Op] = "rmedge"
    edges: tuple[Edge, ...] | None = _edges()
    source: Path | None = _edge_source()
    target: Path | None = _edge_target()
    edge_type: str | None = _edge_type()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class MoveStep(Mutation):
    """A ``move`` that is about to run."""

    verb: ClassVar[Op] = "move"
    src: Path | None = param("path", doc="single form: source path")
    dest: Path | None = param("path", doc="single form: destination path")
    moves: tuple[TwoPathOperation, ...] | None = param("pairs", doc="batch form: (src, dest) pairs")
    replace: bool = param(
        "bool",
        nullable=False,
        default=False,
        doc="land on an occupied file: a move deletes it, restorably; a copy writes over it",
    )
    if_vid: Vid | Literal["absent"] | None = param("vid", doc="single form: the vid required at the source, or ABSENT")
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named source, or ABSENT"
    )
    if_dest_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form (with replace=True): the vid required at the destination, or ABSENT"
    )
    if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form (with replace=True): the vid required at each named destination, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class CopyStep(Mutation):
    """A ``copy`` that is about to run."""

    verb: ClassVar[Op] = "copy"
    src: Path | None = param("path", doc="single form: source path")
    dest: Path | None = param("path", doc="single form: destination path")
    copies: tuple[TwoPathOperation, ...] | None = param("pairs", doc="batch form: (src, dest) pairs")
    replace: bool = param(
        "bool",
        nullable=False,
        default=False,
        doc="land on an occupied file: a move deletes it, restorably; a copy writes over it",
    )
    if_vid: Vid | Literal["absent"] | None = param("vid", doc="single form: the vid required at the source, or ABSENT")
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named source, or ABSENT"
    )
    if_dest_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form (with replace=True): the vid required at the destination, or ABSENT"
    )
    if_dest_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form (with replace=True): the vid required at each named destination, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GlobStep(Step):
    """A ``glob`` that is about to run."""

    verb: ClassVar[Op] = "glob"
    pattern: str = param(
        "str", required=True, doc="glob: * within a segment, ** across; a / anchors at each scope root"
    )
    paths: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    case_mode: CaseMode = param("str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity")
    kind: ObjectKind | None = param("str", choices=OBJECT_KINDS, doc="keep only rows of this kind; None keeps both")
    max_count: int | None = param("int", minimum=1, maximum=INT_CEILING, doc="bound per entry and on the merged result")
    after: Path | None = _after()
    limit: int | None = _limit()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GrepStep(Step):
    """A ``grep`` that is about to run."""

    verb: ClassVar[Op] = "grep"
    pattern: str = param("str", required=True, doc="regex (or literal with fixed_strings)")
    paths: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only paths matching these globs")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    case_mode: CaseMode = param("str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity")
    fixed_strings: bool = param("bool", nullable=False, default=False, doc="treat pattern as a literal")
    word_regexp: bool = param("bool", nullable=False, default=False, doc="match whole words only")
    invert_match: bool = param("bool", nullable=False, default=False, doc="report non-matching lines")
    before_context: int = param(
        "int",
        nullable=False,
        minimum=0,
        maximum=INT_CEILING,
        default=0,
        doc="context lines before a match",
    )
    after_context: int = param(
        "int",
        nullable=False,
        minimum=0,
        maximum=INT_CEILING,
        default=0,
        doc="context lines after a match",
    )
    output_mode: GrepOutputMode = param("str", nullable=False, choices=OUTPUT_MODES, default="lines", doc="row shape")
    max_count: int | None = param("int", minimum=1, maximum=INT_CEILING, doc="matches per file, ripgrep's -m")
    allow_scan: bool = param("bool", nullable=False, default=False, doc="opt into an unindexed scan tier")
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class SearchStep(Step):
    """A ``search`` that is about to run."""

    verb: ClassVar[Op] = "search"
    query: str = param("str", required=True, doc="ranked-search text")
    limit: int = param(
        "int",
        nullable=False,
        minimum=1,
        maximum=INT_CEILING,
        default=10,
        doc="bound per entry and on the merged result",
    )
    paths: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only paths matching these globs")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class TraverseStep(Step):
    """A ``traverse`` that is about to run.

    ``subtree`` is ``True``. Walks other than ``method="outbound"`` over ``edge_types=("fs",)`` alone can leave a
    seed's subtree, so ``reach`` includes each seed's mount root alongside the seed paths.
    """

    verb: ClassVar[Op] = "traverse"
    method: str = param(
        "str",
        required=True,
        choices=TRAVERSE_METHODS,
        doc="inbound, outbound or neighborhood from the seeds; meet joins them",
    )
    path: Path | None = param("path", doc="the seed node")
    paths: tuple[Path, ...] | None = _batch_paths()
    depth: int | None = param(
        "int",
        minimum=1,
        maximum=INT_CEILING,
        default=TRAVERSE_DEPTH_DEFAULT,
        doc="hops from the nearest seed; None walks until nothing new is reached",
    )
    edge_types: tuple[str, ...] = param(
        "str_seq",
        nullable=False,
        default=(),
        doc="follow only these edge types; empty follows every authored type; name fs to follow the tree",
    )
    edge_types_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="never follow these edge types")
    minimal: bool = param(
        "bool",
        nullable=False,
        default=False,
        doc="meet only: prune to the nodes needed to keep the seeds connected",
    )
    limit: int | None = param(
        "int",
        minimum=1,
        maximum=INT_CEILING,
        default=TRAVERSE_LIMIT_DEFAULT,
        doc="nodes to return, nearest first; None returns every node",
    )
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class ExecStep(Step):
    """An ``exec`` that is about to run."""

    verb: ClassVar[Op] = "exec"
    path: Path = param("path", required=True, doc="the thing to run, a full path that is never searched for")
    args: tuple[str, ...] = param(
        "str_seq", nullable=False, default=(), doc="the words handed to it, without its own name"
    )
    arguments: Mapping[str, Any] | None = param(
        "dict",
        doc="an object for a thing with a schema; the same call as the words --json and the object as JSON",
    )
    stdin: bytes | None = param("bytes", doc="the input; None leaves it unconnected and b'' connects it empty")
    cwd: Path = param(
        "path", nullable=False, default="/", doc="the directory it runs in, a path of the whole file system"
    )
    env: Mapping[str, str] | None = param("str_map", doc="its environment, names to values; None hands none")

    @property
    def tool(self) -> str:
        """The tool's name: the last segment of ``path``."""
        return Path(self.path).name


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GrantStep(Mutation):
    """A ``grant`` that is about to run."""

    verb: ClassVar[Op] = "grant"
    path: Path = param("path", required=True, doc="the prefix the grant covers, itself and below")
    principal: str = _principal()
    level: GrantLevel = param("str", required=True, choices=GRANTABLE, doc="what the principal may do there")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class RevokeStep(Mutation):
    """A ``revoke`` that is about to run."""

    verb: ClassVar[Op] = "revoke"
    path: Path = param("path", required=True, doc="the prefix whose grant is removed")
    principal: str = _principal()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GrantsStep(Step):
    """A ``grants`` that is about to run."""

    verb: ClassVar[Op] = "grants"
    path: Path = param("path", required=True, doc="list the grants on this path and its ancestors")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class SetPostureStep(Mutation):
    """A ``set_posture`` that is about to run."""

    verb: ClassVar[Op] = "set_posture"
    path: Path = param("path", required=True, doc="the prefix whose everyone row is set")
    posture: Posture = param("str", required=True, choices=POSTURES, doc="what everyone holds there and below")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class AddMemberStep(Mutation):
    """An ``add_member`` that is about to run."""

    verb: ClassVar[Op] = "add_member"
    group: str = _group()
    member: str = _member()
    path: Path = _mount_path()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class RemoveMemberStep(Mutation):
    """A ``remove_member`` that is about to run."""

    verb: ClassVar[Op] = "remove_member"
    group: str = _group()
    member: str = _member()
    path: Path = _mount_path()


# ---------------------------------------------------------------------------
# Registry and row extraction
# ---------------------------------------------------------------------------

STEPS: Final[dict[Op, type[Step]]] = {
    "read": ReadStep,
    "write": WriteStep,
    "edit": EditStep,
    "delete": DeleteStep,
    "restore": RestoreStep,
    "destroy": DestroyStep,
    "accept_body": AcceptBodyStep,
    "stat": StatStep,
    "versions": VersionsStep,
    "mkdir": MkdirStep,
    "mkedge": MkedgeStep,
    "rmedge": RmedgeStep,
    "move": MoveStep,
    "copy": CopyStep,
    "chmod": ChmodStep,
    "ls": LsStep,
    "tree": TreeStep,
    "glob": GlobStep,
    "grep": GrepStep,
    "search": SearchStep,
    "traverse": TraverseStep,
    "exec": ExecStep,
    "grant": GrantStep,
    "revoke": RevokeStep,
    "grants": GrantsStep,
    "set_posture": SetPostureStep,
    "add_member": AddMemberStep,
    "remove_member": RemoveMemberStep,
}


def rows_of(step_type: type[Step]) -> tuple[ParamSpec, ...]:
    """The parameter rows declared on *step_type*, in field order, ignoring non-row fields."""
    rows: list[ParamSpec] = []
    for item in fields(step_type):
        spec = item.metadata.get(_ROW_META)
        if spec is None:
            continue
        rows.append(spec if spec.name else spec._replace(name=item.name))
    return tuple(rows)


def build_params() -> dict[Op, tuple[ParamSpec, ...]]:
    """Build ``PARAMS`` from ``STEPS``, appending the call rows in order."""
    table: dict[Op, tuple[ParamSpec, ...]] = {}
    for op, step_type in STEPS.items():
        tail = (REQUEST_KEY_ROW, AUTHORITY_ROW) if op in KEYED_OPS else (AUTHORITY_ROW,)
        table[op] = (*rows_of(step_type), *tail)
    return table


def build(
    op: Op,
    call: Mapping[str, object],
    *,
    authority: Authority,
    via: Line | None = None,
    mount_of: Callable[[Path], Path] | None = None,
) -> Step:
    """Construct the frozen :class:`Step` for *op* from the kernel's gated *call* arguments.

    *mount_of* is the kernel's mount route; the step reads each trash
    address in the coordinates of the mount it names, as :class:`Step` says.
    """
    step_type = STEPS[op]
    kwargs: dict[str, Any] = {}
    for item in fields(step_type):
        spec: ParamSpec | None = item.metadata.get(_ROW_META)
        if spec is None:
            continue
        row_name = spec.name or item.name
        if row_name not in call:
            continue
        kwargs[item.name] = _convert_field(spec, row_name, call[row_name])
    return step_type(authority=authority, via=via, mount_of=mount_of, **kwargs)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_SUBTREE_VERBS: Final[frozenset[Op]] = frozenset(
    {
        "restore",
        "destroy",
        "move",
        "copy",
        "grant",
        "revoke",
        "set_posture",
        "ls",
        "tree",
        "glob",
        "grep",
        "search",
        "traverse",
    }
)


def _is_under(child: Path, ancestor: Path) -> bool:
    """Whether *child* lies strictly beneath *ancestor* on whole path segments."""
    if ancestor == "/":
        return child != "/"
    return child.startswith(f"{ancestor}/")


def _canonical_path(value: object) -> Path:
    """Canonicalize an already-gated path string or :class:`Path`."""
    if isinstance(value, Path):
        return value
    # A str is resolved as the routes resolve it, by its own text; str() of a subclass may name another path.
    resolved = resolve_path(value if isinstance(value, str) else str(value))
    assert resolved.path is not None
    return resolved.path


def _root_mount(path: Path) -> Path:
    """The mount route of a namespace with one mount: the root holds every path."""
    return ROOT


def _trash_original(path: Path, mount_of: Callable[[Path], Path], *, head_names_root: bool) -> Path | None:
    """The original path a trash address names, or ``None`` for any other path.

    The trash head is read in the coordinates of the mount *mount_of*
    names, so the text of a head inside a path no mount ends before is
    an ordinary name. A mount's bare trash root (or an ancestor holding
    the trash head, such as ``/.vfs``) names the mount's root path while
    *head_names_root* holds, and nothing otherwise.
    """
    mount = mount_of(path)
    local = path.without_mount(mount)
    stored = strip_trash_head(local)
    if stored is None:
        return mount if head_names_root and address_of(str(local)).holds_trash_head else None
    if stored == ROOT and not head_names_root:
        return None
    return Path(stored).with_mount(mount)


def _with_trash_originals(
    paths: tuple[Path, ...], mount_of: Callable[[Path], Path], *, head_names_root: bool
) -> tuple[Path, ...]:
    """Append the original path of every trash address in *paths*, each once, after the caller's own paths."""
    extra: list[Path] = []
    present = set(paths)
    for path in paths:
        original = _trash_original(path, mount_of, head_names_root=head_names_root)
        if original is not None and original not in present:
            extra.append(original)
            present.add(original)
    return paths if not extra else (*paths, *extra)


def _raw_reach_of(step: Step) -> tuple[Path, ...]:
    """Every path *step* acts on as addressed by the caller, canonicalized in caller order."""
    if isinstance(step, RestoreStep):
        if step.path is not None:
            src = _canonical_path(step.path)
            return (src, _canonical_path(step.to)) if step.to is not None else (src,)
        return tuple(_canonical_path(p) for p in (step.paths or ()))
    if isinstance(step, (ReadStep, StatStep, VersionsStep, LsStep, ChmodStep, EditStep, DeleteStep, TraverseStep)):
        if step.path is not None:
            return (_canonical_path(step.path),)
        return tuple(_canonical_path(p) for p in (step.paths or ()))
    if isinstance(step, WriteStep):
        if step.path is not None:
            return (_canonical_path(step.path),)
        return tuple(_canonical_path(e.path) for e in (step.entries or ()))
    if isinstance(step, MoveStep):
        if step.src is not None and step.dest is not None:
            return (_canonical_path(step.src), _canonical_path(step.dest))
        return tuple(p for pair in (step.moves or ()) for p in (_canonical_path(pair.src), _canonical_path(pair.dest)))
    if isinstance(step, CopyStep):
        if step.src is not None and step.dest is not None:
            return (_canonical_path(step.src), _canonical_path(step.dest))
        return tuple(p for pair in (step.copies or ()) for p in (_canonical_path(pair.src), _canonical_path(pair.dest)))
    if isinstance(step, (MkedgeStep, RmedgeStep)):
        if step.source is not None and step.target is not None:
            return (_canonical_path(step.source), _canonical_path(step.target))
        return tuple(
            p for edge in (step.edges or ()) for p in (_canonical_path(edge.source), _canonical_path(edge.target))
        )
    if isinstance(step, (GlobStep, GrepStep, SearchStep)):
        if step.paths is not None:
            return tuple(_canonical_path(r) for r in step.paths)
        return (ROOT,)
    # Single-path verbs: tree, destroy, accept_body, mkdir, exec, grant, revoke, grants, set_posture, memberships.
    assert isinstance(
        step,
        (
            TreeStep,
            DestroyStep,
            AcceptBodyStep,
            MkdirStep,
            ExecStep,
            GrantStep,
            RevokeStep,
            GrantsStep,
            SetPostureStep,
            AddMemberStep,
            RemoveMemberStep,
        ),
    )
    return (_canonical_path(step.path),)


def _reach_of(step: Step, mount_of: Callable[[Path], Path]) -> tuple[Path, ...]:
    """Every path *step* acts on, adding the original path of each trash address on the mount that holds it.

    A ``destroy`` of a mount's bare trash root is the retention pass over
    what is already deleted, so it alone adds no root path there. A
    ``traverse`` that can leave its seed's subtree (anything other than
    outbound ``fs`` edges alone) also reaches each seed's mount root.
    """
    raw = _raw_reach_of(step)
    reached = _with_trash_originals(raw, mount_of, head_names_root=not isinstance(step, DestroyStep))
    if isinstance(step, TraverseStep) and not (step.method == "outbound" and step.edge_types == ("fs",)):
        extra: list[Path] = []
        present = set(reached)
        for seed in raw:
            mount = mount_of(seed)
            if mount not in present:
                extra.append(mount)
                present.add(mount)
        if extra:
            return (*reached, *extra)
    return reached


def _subtree_of(step: Step) -> bool:
    """Whether *step* reaches everything beneath the paths it reaches."""
    if isinstance(step, DeleteStep):
        return step.cascade
    return step.verb in _SUBTREE_VERBS


def _convert_field(spec: ParamSpec, row_name: str, raw: object) -> object:
    """Convert one gated argument value to the frozen step field type declared for *spec*."""
    if raw is None:
        return None
    kind = spec.kind
    if kind == "path":
        return _canonical_path(raw)
    if kind in ("dict", "str_map", "vids"):
        return MappingProxyType(dict(cast("Mapping[Any, Any]", raw)))
    if kind == "path_seq" or (kind == "str_seq" and row_name == "paths"):
        return tuple(_canonical_path(item) for item in cast("Iterable[object]", raw))
    if kind == "str_seq":
        return tuple(cast("Iterable[str]", raw))
    if kind == "str_set":
        return frozenset(cast("Iterable[str]", raw))
    if kind == "pairs":
        return tuple(
            TwoPathOperation(src=str(_canonical_path(pair.src)), dest=str(_canonical_path(pair.dest)))
            for pair in cast("Iterable[TwoPathOperation]", raw)
        )
    if kind == "range":
        return raw if isinstance(raw, ByteRange) else ByteRange(*cast("tuple[int, int]", raw))
    if kind in ("entries", "edits", "edges"):
        return tuple(cast("Iterable[Any]", raw))
    if kind in ("str", "bytes", "int", "bool", "vid", "authority", "request_key", "version_key"):
        return raw
    assert_never(kind)
