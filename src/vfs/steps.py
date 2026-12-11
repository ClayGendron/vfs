# ruff: noqa: RUF009
"""Typed verb step classes — the single source of truth for every verb's arguments.

Each of the 26 verbs in :data:`~vfs.ops.Op` has one frozen dataclass here,
carrying its parameter rows via :func:`param`. :data:`vfs.params.PARAMS` is
built from :data:`STEPS` at import time so verb parameters are never written
twice.

Adding a parameter means adding one :func:`param` field on its step class and
updating ``tests/fixtures/params/table.json``. Adding a verb means adding its
name to :data:`~vfs.ops.Op`, declaring its step class here (subclassing
:class:`Mutation` when the verb belongs to :data:`~vfs.ops.WRITE_GATED_OPS`,
else :class:`Step`), registering it in :data:`STEPS` in ``Op`` order, and
recording its rows in ``tests/fixtures/params/table.json``.

``param()`` and its shared row factories return ``dataclasses.field(...)``
descriptors whose runtime defaults are immutable scalars or empty tuples,
never mutable instances; ``RUF009`` is disabled at file scope for that reason.
"""

from __future__ import annotations

from collections.abc import Mapping  # noqa: TC003
from dataclasses import dataclass, field, fields
from typing import Any, ClassVar, Final, Literal, NamedTuple, get_args

from vfs.models import Edge, Entry  # noqa: TC001
from vfs.ops import (
    KEYED_OPS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
    TRAVERSE_METHODS,
    ByteRange,
    CaseMode,
    GrepOutputMode,
    Op,
    TwoPathOperation,
)
from vfs.paths import ObjectKind, Path
from vfs.storage.grants import GRANTABLE_LEVELS, Posture
from vfs.storage.replace import EditOperation  # noqa: TC001
from vfs.vid import Vid  # noqa: TC001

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
]

# The shared ceiling on every int channel: the tightest integer all of
# vfs's seams carry alike — 32-bit FFI paths, SQL INT columns, JSON.
INT_CEILING: Final = 2**31 - 1

CASE_MODES: Final[frozenset[str]] = frozenset(get_args(CaseMode))
OUTPUT_MODES: Final[frozenset[str]] = frozenset(get_args(GrepOutputMode))
OBJECT_KINDS: Final[frozenset[str]] = frozenset(get_args(ObjectKind))
GRANTABLE: Final[frozenset[str]] = frozenset(GRANTABLE_LEVELS)
POSTURES: Final[frozenset[str]] = frozenset(get_args(Posture))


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


def _targets() -> Any:
    return param("path_seq", name="paths", doc="batch form: the entries addressed, each by its path")


def _scope_paths() -> Any:
    return param(
        "str_seq",
        name="paths",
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
class Step:
    """Base class of every verb step."""

    verb: ClassVar[Op]


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Mutation(Step):
    """Base class of every write-gated verb step (``WRITE_GATED_OPS``)."""


# ---------------------------------------------------------------------------
# The 26 verb step classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class ReadStep(Step):
    """A ``read`` that is about to run."""

    verb: ClassVar[Op] = "read"
    path: Path | None = param("path", doc="the entry to read")
    targets: tuple[Path, ...] | None = _targets()
    columns: frozenset[str] | None = _columns()
    range: ByteRange | None = param(
        "range", minimum=0, maximum=INT_CEILING, doc="(offset, length) in bytes of each body"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class StatStep(Step):
    """A ``stat`` that is about to run."""

    verb: ClassVar[Op] = "stat"
    path: Path | None = param("path", doc="the entry to stat")
    targets: tuple[Path, ...] | None = _targets()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class LsStep(Step):
    """An ``ls`` that is about to run."""

    verb: ClassVar[Op] = "ls"
    path: Path | None = param("path", doc="the directory to list")
    targets: tuple[Path, ...] | None = _targets()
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
    targets: tuple[Path, ...] | None = _targets()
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
    targets: tuple[Path, ...] | None = _targets()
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
    targets: tuple[Path, ...] | None = _targets()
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
    targets: tuple[Path, ...] | None = _targets()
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
    provenance: str = param(
        "str",
        nullable=False,
        default="system",
        choices=frozenset({"user", "agent", "system"}),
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
    if_vid: Vid | Literal["absent"] | None = param(
        "vid", doc="single form: the vid of the source the move changes, or ABSENT"
    )
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param(
        "vids", doc="batch form: the vid required at each named source's path, or ABSENT"
    )


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class CopyStep(Mutation):
    """A ``copy`` that is about to run."""

    verb: ClassVar[Op] = "copy"
    src: Path | None = param("path", doc="single form: source path")
    dest: Path | None = param("path", doc="single form: destination path")
    copies: tuple[TwoPathOperation, ...] | None = param("pairs", doc="batch form: (src, dest) pairs")


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GlobStep(Step):
    """A ``glob`` that is about to run."""

    verb: ClassVar[Op] = "glob"
    pattern: str = param(
        "str", required=True, doc="glob: * within a segment, ** across; a / anchors at each scope root"
    )
    roots: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    case_mode: str = param("str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity")
    kind: str | None = param("str", choices=OBJECT_KINDS, doc="keep only rows of this kind; None keeps both")
    max_count: int | None = param("int", minimum=1, maximum=INT_CEILING, doc="bound per entry and on the merged result")
    after: Path | None = _after()
    limit: int | None = _limit()
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GrepStep(Step):
    """A ``grep`` that is about to run."""

    verb: ClassVar[Op] = "grep"
    pattern: str = param("str", required=True, doc="regex (or literal with fixed_strings)")
    roots: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only paths matching these globs")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    case_mode: str = param("str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity")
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
    output_mode: str = param("str", nullable=False, choices=OUTPUT_MODES, default="lines", doc="row shape")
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
    roots: tuple[Path, ...] | None = _scope_paths()
    ext: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only these extensions")
    ext_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop these extensions")
    globs: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="keep only paths matching these globs")
    globs_not: tuple[str, ...] = param("str_seq", nullable=False, default=(), doc="drop paths matching these globs")
    columns: frozenset[str] | None = _columns()


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class TraverseStep(Step):
    """A ``traverse`` that is about to run."""

    verb: ClassVar[Op] = "traverse"
    method: str = param(
        "str",
        required=True,
        choices=TRAVERSE_METHODS,
        doc="inbound, outbound or neighborhood from the seeds; meet joins them",
    )
    path: Path | None = param("path", doc="the seed node")
    targets: tuple[Path, ...] | None = _targets()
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


@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class GrantStep(Mutation):
    """A ``grant`` that is about to run."""

    verb: ClassVar[Op] = "grant"
    path: Path = param("path", required=True, doc="the prefix the grant covers, itself and below")
    principal: str = _principal()
    level: str = param("str", required=True, choices=GRANTABLE, doc="what the principal may do there")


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
    posture: str = param("str", required=True, choices=POSTURES, doc="what everyone holds there and below")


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
    "stat": StatStep,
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
