"""Per-op parameter table — the router's ingress contract, declared once.

One :class:`ParamSpec` row per public-verb parameter and one
:class:`ShapeRule` set per op. Three consumers read the table: the router's
ingress gate (``AsyncVirtualFileSystem._gate_params``), the signature drift test,
and the wire dialect's schema projection. The module is a leaf — stdlib plus
the ``vfs.ops``, ``vfs.authority``, ``vfs.paths``, ``vfs.storage.grants``,
``vfs.storage.request_keys`` and ``vfs.storage.slicing`` value modules, and the one
refusal text ``vfs.results.paging`` shares with the storage — so schema consumers
never import the router.

    param_violation("tree", {"max_depth": "2"})
    # → "tree max_depth must be an integer >= 1 and <= 2147483647, got '2'"
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Final, Literal, NamedTuple, cast, get_args

from vfs.authority import Authority
from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.ops import TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT, TRAVERSE_METHODS, CaseMode, GrepOutputMode
from vfs.paths import ObjectKind, validate_segment
from vfs.results.paging import PAGE_BESIDE_MAX_COUNT
from vfs.storage.grants import GRANTABLE_LEVELS, Posture
from vfs.storage.request_keys import request_key_violation
from vfs.storage.slicing import one_body_violation, range_violation
from vfs.vid import ABSENT, is_vid, version_key_violation

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vfs.ops import Op

# ---------------------------------------------------------------------------
# Module constants and shared types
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
    "version_key",  # canonical "<version>.<vid>" continuation key from next_versions
]

_MODEL_KINDS: Final[frozenset[str]] = frozenset({"entries", "edits", "pairs", "edges"})

CASE_MODES: Final[frozenset[str]] = frozenset(get_args(CaseMode))
OUTPUT_MODES: Final[frozenset[str]] = frozenset(get_args(GrepOutputMode))
OBJECT_KINDS: Final[frozenset[str]] = frozenset(get_args(ObjectKind))
GRANTABLE: Final[frozenset[str]] = frozenset(GRANTABLE_LEVELS)
POSTURES: Final[frozenset[str]] = frozenset(get_args(Posture))

# What a vid is, as a refusal describes it, and how much of a refused text a refusal shows.
_VID_SHAPE: Final = "the 20 characters a result carries"
_SHOWN_CHARACTERS: Final = 32
# The one character no word and no environment entry of a process may hold.
_NUL: Final = "\x00"

# The shared ceiling on every int channel: the tightest integer all of
# vfs's seams carry alike — 32-bit FFI paths, SQL INT columns, JSON.
INT_CEILING: Final = 2**31 - 1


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


class ShapeRule(NamedTuple):
    """Input-shape rule over two parameter groups.

    A group is *present* when any member is supplied (see ``_present``).
    ``exactly_one=True`` demands exactly one group, fully supplied;
    ``False`` only forbids both (neither is fine).
    """

    groups: tuple[tuple[str, ...], tuple[str, ...]]
    exactly_one: bool
    msg_both: str
    msg_missing: str = ""


class OnlyWith(NamedTuple):
    """A value lawful only beside another: ``param == value`` demands ``other == allowed``."""

    param: str
    value: object
    other: str
    allowed: object
    msg: str


class NotBoth(NamedTuple):
    """Two flags that may not both be on. A flag that is left out is off."""

    left: str
    right: str
    msg: str


class NotWith(NamedTuple):
    """A value unlawful beside another: ``param == value`` forbids ``other == forbidden``."""

    param: str
    value: object
    other: str
    forbidden: object
    msg: str


class Disjoint(NamedTuple):
    """Two sequence parameters that may share no item."""

    left: str
    right: str
    msg: str


class Segments(NamedTuple):
    """A sequence parameter whose every item is one lawful path segment."""

    param: str


class OneBody(NamedTuple):
    """A range lawful only beside a projection of exactly one body field, ``content`` or ``data``."""

    param: str
    columns: str


class Words(NamedTuple):
    """A sequence parameter of argument words: no item may hold a NUL character, as no word of a process can."""

    param: str


class Environment(NamedTuple):
    """A mapping parameter that is a process's environment, with POSIX's rules for each entry.

    A name is non-empty and holds no ``=`` and no NUL character, and a value
    holds no NUL character, since no environment entry of any process can.
    """

    param: str


class Requires(NamedTuple):
    """A parameter lawful only beside another value: ``param is not None`` demands ``other == allowed``."""

    param: str
    other: str
    allowed: object
    msg: str


ValueRule = OnlyWith | Requires | NotWith | NotBoth | Disjoint | Segments | OneBody | Words | Environment


_AUTHORITY: Final = ParamSpec("authority", "authority", doc="the verified authority behind the call; never on the wire")
_REQUEST_KEY: Final = ParamSpec(
    "request_key",
    "request_key",
    doc="a name for this call, so that the same call sent again after it committed gets its first answer back",
)
_EDGES: Final = ParamSpec("edges", "edges", doc="batch form: validated Edge models")
_EDGE_SOURCE: Final = ParamSpec("source", "path", doc="sugar form: edge tail endpoint")
_EDGE_TARGET: Final = ParamSpec("target", "path", doc="sugar form: edge head endpoint")
_EDGE_TYPE: Final = ParamSpec("edge_type", "str", doc="sugar form: edge label, one path segment")
_COLUMNS: Final = ParamSpec("columns", "str_set", doc="row fields to fetch and render")
_PATHS: Final = ParamSpec("paths", "path_seq", doc="batch form: the entries addressed, each by its path")
_SCOPE_PATHS: Final = ParamSpec(
    "paths", "str_seq", doc="the roots to look beneath; None reaches every mount, and an empty sequence finds nothing"
)
_AFTER: Final = ParamSpec("after", "path", doc="resume after this row's path: the previous page's next_after")
_LIMIT: Final = ParamSpec(
    "limit", "int", minimum=1, maximum=INT_CEILING, doc="most rows on one page; None lists every row"
)
_PRINCIPAL: Final = ParamSpec("principal", "str", required=True, doc="a user's sub or a group:<name> id")
_GROUP: Final = ParamSpec("group", "str", required=True, doc="the group id, group:<name>")
_MEMBER: Final = ParamSpec("member", "str", required=True, doc="a user's sub or a nested group:<name> id")
_MOUNT_PATH: Final = ParamSpec(
    "path", "path", nullable=False, default="/", doc="any path on the mount whose memberships change"
)

PARAMS: Final[dict[Op, tuple[ParamSpec, ...]]] = {
    "read": (
        ParamSpec("path", "path", doc="the entry to read"),
        _PATHS,
        _COLUMNS,
        ParamSpec(
            "verify",
            "bool",
            nullable=False,
            default=True,
            doc="check each served body against its recorded hash; False serves a damaged body with a warning",
        ),
        ParamSpec("range", "range", minimum=0, maximum=INT_CEILING, doc="(offset, length) in bytes of each body"),
        ParamSpec(
            "version",
            "int",
            minimum=1,
            maximum=INT_CEILING,
            doc="read one file at version N (resolving to the newest stored body at or below N)",
        ),
        _AUTHORITY,
    ),
    "stat": (
        ParamSpec("path", "path", doc="the entry to stat"),
        _PATHS,
        _COLUMNS,
        _AUTHORITY,
    ),
    "versions": (
        ParamSpec("path", "path", doc="the file whose versions to list"),
        _PATHS,
        ParamSpec("after", "version_key", doc="resume after this version key: the previous page's next_versions[path]"),
        _LIMIT,
        _AUTHORITY,
    ),
    "ls": (
        ParamSpec("path", "path", doc="the directory to list"),
        _PATHS,
        _AFTER,
        _LIMIT,
        _COLUMNS,
        _AUTHORITY,
    ),
    "tree": (
        ParamSpec("path", "path", required=True, doc="the region root"),
        ParamSpec("max_depth", "int", minimum=1, maximum=INT_CEILING, doc="depth budget; None is unbounded"),
        _AFTER,
        _LIMIT,
        _COLUMNS,
        _AUTHORITY,
    ),
    "write": (
        ParamSpec("entries", "entries", doc="batch form: entries route by their own paths"),
        ParamSpec("path", "path", doc="single form: the file to write"),
        ParamSpec("content", "str", doc="single form: the file's text body"),
        ParamSpec("data", "bytes", doc="single form: the file's bytes body; its text is a rendering"),
        ParamSpec("if_vid", "vid", doc="single form: the vid of the file the write replaces, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named file's path, or ABSENT"),
        ParamSpec("if_absent", "bool", nullable=False, default=False, doc="create only: refuse a path that is held"),
        ParamSpec("append", "bool", nullable=False, default=False, doc="single form: add the body to the file's end"),
        ParamSpec("parents", "bool", nullable=False, default=False, doc="mint missing ancestors, mkdir -p style"),
        ParamSpec("executable", "bool", doc="single form: set or clear the file's executable bit; None keeps it"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "chmod": (
        ParamSpec("path", "path", doc="the file whose executable bit is set or cleared"),
        _PATHS,
        ParamSpec(
            "executable",
            "bool",
            required=True,
            nullable=False,
            doc="True sets the file's executable bit, False clears it",
        ),
        _AUTHORITY,
    ),
    "edit": (
        ParamSpec("path", "path", doc="the file to edit"),
        ParamSpec("old", "str", doc="sugar form: text to find"),
        ParamSpec("new", "str", doc="sugar form: replacement text"),
        ParamSpec("edits", "edits", doc="native form: sequential, atomic EditOperation list"),
        _PATHS,
        ParamSpec("replace_all", "bool", nullable=False, default=False, doc="replace every match of old"),
        ParamSpec("if_vid", "vid", doc="single form: the vid of the file the edit changes, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named row's path, or ABSENT"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "delete": (
        ParamSpec("path", "path", doc="the entry to delete"),
        _PATHS,
        ParamSpec("cascade", "bool", nullable=False, default=True, doc="delete the subtree beneath a directory"),
        ParamSpec("if_vid", "vid", doc="single form: the vid of the entry the delete changes, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named row's path, or ABSENT"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "restore": (
        ParamSpec("path", "path", doc="the original path — or the exact trash-side path — of the row to restore"),
        _PATHS,
        ParamSpec("to", "path", doc="optional destination path on the same mount for a single restored entry"),
        ParamSpec(
            "parents",
            "bool",
            nullable=False,
            default=False,
            doc="create missing live ancestor directories along the destination path",
        ),
        ParamSpec("if_vid", "vid", doc="single form: the vid of the tombstone the restore changes, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named row's path, or ABSENT"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "destroy": (
        ParamSpec(
            "path",
            "path",
            nullable=False,
            default="/.vfs/trash",
            doc="the trash view's head runs retention; a trash path beneath it destroys the newest deleted root there",
        ),
        _AUTHORITY,
    ),
    "accept_body": (
        ParamSpec("path", "path", required=True, doc="the file whose stored body to accept"),
        _AUTHORITY,
    ),
    "mkdir": (
        ParamSpec("path", "path", required=True, doc="the directory to create"),
        ParamSpec("parents", "bool", nullable=False, default=False, doc="mint missing ancestors"),
        ParamSpec("exist_ok", "bool", nullable=False, default=False, doc="forgive an existing directory"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "mkedge": (
        _EDGES,
        _EDGE_SOURCE,
        _EDGE_TARGET,
        _EDGE_TYPE,
        ParamSpec(
            "provenance",
            "str",
            nullable=False,
            default="system",
            choices=frozenset({"user", "agent", "system"}),
            doc="author class stamped on every edge in the call; 'extracted' is reserved to rebuild",
        ),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "rmedge": (
        _EDGES,
        _EDGE_SOURCE,
        _EDGE_TARGET,
        _EDGE_TYPE,
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "move": (
        ParamSpec("src", "path", doc="single form: source path"),
        ParamSpec("dest", "path", doc="single form: destination path"),
        ParamSpec("moves", "pairs", doc="batch form: (src, dest) pairs"),
        ParamSpec(
            "replace",
            "bool",
            nullable=False,
            default=False,
            doc="land on an occupied file: a move deletes it, restorably; a copy writes over it",
        ),
        ParamSpec("if_vid", "vid", doc="single form: the vid required at the source, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named source, or ABSENT"),
        ParamSpec(
            "if_dest_vid",
            "vid",
            doc="single form (with replace=True): the vid required at the destination, or ABSENT",
        ),
        ParamSpec(
            "if_dest_vids",
            "vids",
            doc="batch form (with replace=True): the vid required at each named destination, or ABSENT",
        ),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "copy": (
        ParamSpec("src", "path", doc="single form: source path"),
        ParamSpec("dest", "path", doc="single form: destination path"),
        ParamSpec("copies", "pairs", doc="batch form: (src, dest) pairs"),
        ParamSpec(
            "replace",
            "bool",
            nullable=False,
            default=False,
            doc="land on an occupied file: a move deletes it, restorably; a copy writes over it",
        ),
        ParamSpec("if_vid", "vid", doc="single form: the vid required at the source, or ABSENT"),
        ParamSpec("if_vids", "vids", doc="batch form: the vid required at each named source, or ABSENT"),
        ParamSpec(
            "if_dest_vid",
            "vid",
            doc="single form (with replace=True): the vid required at the destination, or ABSENT",
        ),
        ParamSpec(
            "if_dest_vids",
            "vids",
            doc="batch form (with replace=True): the vid required at each named destination, or ABSENT",
        ),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "glob": (
        ParamSpec(
            "pattern", "str", required=True, doc="glob: * within a segment, ** across; a / anchors at each scope root"
        ),
        _SCOPE_PATHS,
        ParamSpec("ext", "str_seq", nullable=False, default=(), doc="keep only these extensions"),
        ParamSpec("ext_not", "str_seq", nullable=False, default=(), doc="drop these extensions"),
        ParamSpec("globs_not", "str_seq", nullable=False, default=(), doc="drop paths matching these globs"),
        ParamSpec("case_mode", "str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity"),
        ParamSpec("kind", "str", choices=OBJECT_KINDS, doc="keep only rows of this kind; None keeps both"),
        ParamSpec("max_count", "int", minimum=1, maximum=INT_CEILING, doc="bound per entry and on the merged result"),
        _AFTER,
        _LIMIT,
        _COLUMNS,
        _AUTHORITY,
    ),
    "grep": (
        ParamSpec("pattern", "str", required=True, doc="regex (or literal with fixed_strings)"),
        _SCOPE_PATHS,
        ParamSpec("ext", "str_seq", nullable=False, default=(), doc="keep only these extensions"),
        ParamSpec("ext_not", "str_seq", nullable=False, default=(), doc="drop these extensions"),
        ParamSpec("globs", "str_seq", nullable=False, default=(), doc="keep only paths matching these globs"),
        ParamSpec("globs_not", "str_seq", nullable=False, default=(), doc="drop paths matching these globs"),
        ParamSpec("case_mode", "str", nullable=False, choices=CASE_MODES, default="sensitive", doc="case sensitivity"),
        ParamSpec("fixed_strings", "bool", nullable=False, default=False, doc="treat pattern as a literal"),
        ParamSpec("word_regexp", "bool", nullable=False, default=False, doc="match whole words only"),
        ParamSpec("invert_match", "bool", nullable=False, default=False, doc="report non-matching lines"),
        ParamSpec(
            "before_context",
            "int",
            nullable=False,
            minimum=0,
            maximum=INT_CEILING,
            default=0,
            doc="context lines before a match",
        ),
        ParamSpec(
            "after_context",
            "int",
            nullable=False,
            minimum=0,
            maximum=INT_CEILING,
            default=0,
            doc="context lines after a match",
        ),
        ParamSpec("output_mode", "str", nullable=False, choices=OUTPUT_MODES, default="lines", doc="row shape"),
        ParamSpec("max_count", "int", minimum=1, maximum=INT_CEILING, doc="matches per file, ripgrep's -m"),
        ParamSpec("allow_scan", "bool", nullable=False, default=False, doc="opt into an unindexed scan tier"),
        _COLUMNS,
        _AUTHORITY,
    ),
    "search": (
        ParamSpec("query", "str", required=True, doc="ranked-search text"),
        ParamSpec(
            "limit",
            "int",
            nullable=False,
            minimum=1,
            maximum=INT_CEILING,
            default=10,
            doc="bound per entry and on the merged result",
        ),
        _SCOPE_PATHS,
        ParamSpec("ext", "str_seq", nullable=False, default=(), doc="keep only these extensions"),
        ParamSpec("ext_not", "str_seq", nullable=False, default=(), doc="drop these extensions"),
        ParamSpec("globs", "str_seq", nullable=False, default=(), doc="keep only paths matching these globs"),
        ParamSpec("globs_not", "str_seq", nullable=False, default=(), doc="drop paths matching these globs"),
        _COLUMNS,
        _AUTHORITY,
    ),
    "traverse": (
        ParamSpec(
            "method",
            "str",
            required=True,
            choices=TRAVERSE_METHODS,
            doc="inbound, outbound or neighborhood from the seeds; meet joins them",
        ),
        ParamSpec("path", "path", doc="the seed node"),
        _PATHS,
        ParamSpec(
            "depth",
            "int",
            minimum=1,
            maximum=INT_CEILING,
            default=TRAVERSE_DEPTH_DEFAULT,
            doc="hops from the nearest seed; None walks until nothing new is reached",
        ),
        ParamSpec(
            "edge_types",
            "str_seq",
            nullable=False,
            default=(),
            doc="follow only these edge types; empty follows every authored type; name fs to follow the tree",
        ),
        ParamSpec("edge_types_not", "str_seq", nullable=False, default=(), doc="never follow these edge types"),
        ParamSpec(
            "minimal",
            "bool",
            nullable=False,
            default=False,
            doc="meet only: prune to the nodes needed to keep the seeds connected",
        ),
        ParamSpec(
            "limit",
            "int",
            minimum=1,
            maximum=INT_CEILING,
            default=TRAVERSE_LIMIT_DEFAULT,
            doc="nodes to return, nearest first; None returns every node",
        ),
        _COLUMNS,
        _AUTHORITY,
    ),
    "exec": (
        ParamSpec("path", "path", required=True, doc="the thing to run, a full path that is never searched for"),
        ParamSpec("args", "str_seq", nullable=False, default=(), doc="the words handed to it, without its own name"),
        ParamSpec(
            "arguments",
            "dict",
            doc="an object for a thing with a schema; the same call as the words --json and the object as JSON",
        ),
        ParamSpec("stdin", "bytes", doc="the input; None leaves it unconnected and b'' connects it empty"),
        ParamSpec(
            "cwd", "path", nullable=False, default="/", doc="the directory it runs in, a path of the whole file system"
        ),
        ParamSpec("env", "str_map", doc="its environment, names to values; None hands none"),
        _AUTHORITY,
    ),
    "grant": (
        ParamSpec("path", "path", required=True, doc="the prefix the grant covers, itself and below"),
        _PRINCIPAL,
        ParamSpec("level", "str", required=True, choices=GRANTABLE, doc="what the principal may do there"),
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "revoke": (
        ParamSpec("path", "path", required=True, doc="the prefix whose grant is removed"),
        _PRINCIPAL,
        _REQUEST_KEY,
        _AUTHORITY,
    ),
    "grants": (
        ParamSpec("path", "path", required=True, doc="list the grants on this path and its ancestors"),
        _AUTHORITY,
    ),
    "set_posture": (
        ParamSpec("path", "path", required=True, doc="the prefix whose everyone row is set"),
        ParamSpec("posture", "str", required=True, choices=POSTURES, doc="what everyone holds there and below"),
        _AUTHORITY,
    ),
    "add_member": (
        _GROUP,
        _MEMBER,
        _MOUNT_PATH,
        _AUTHORITY,
    ),
    "remove_member": (
        _GROUP,
        _MEMBER,
        _MOUNT_PATH,
        _AUTHORITY,
    ),
}

_ONE_TARGET: Final = ShapeRule(
    (("path",), ("paths",)),
    exactly_one=True,
    msg_both="Exactly one of path or paths must be provided",
    msg_missing="Exactly one of path or paths must be provided",
)
# A cursor pages one listing in path order: one directory, one subtree, or one search.
_ONE_LISTING: Final = ShapeRule(
    (("after", "limit"), ("paths",)),
    exactly_one=False,
    msg_both="after and limit page one listing; they take no paths",
)
# Each form of write has its own spelling of the required vid.
_VID_FORMS: Final = "write takes if_vid with path, and if_vids with entries"
_EDIT_VID_FORMS: Final = "edit takes if_vid with path, and if_vids with paths"
_DELETE_VID_FORMS: Final = "delete takes if_vid with path, and if_vids with paths"
_RESTORE_VID_FORMS: Final = "restore takes if_vid with path, and if_vids with paths"
_MOVE_VID_FORMS: Final = "move takes if_vid with src and dest, and if_vids with moves"
_MOVE_DEST_VID_FORMS: Final = "move takes if_dest_vid with src and dest, and if_dest_vids with moves"
_COPY_VID_FORMS: Final = "copy takes if_vid with src and dest, and if_vids with copies"
_COPY_DEST_VID_FORMS: Final = "copy takes if_dest_vid with src and dest, and if_dest_vids with copies"

RULES: Final[dict[Op, tuple[ShapeRule, ...]]] = {
    "read": (
        _ONE_TARGET,
        ShapeRule((("version",), ("paths",)), exactly_one=False, msg_both="read version takes one path, not paths"),
        ShapeRule((("version",), ("range",)), exactly_one=False, msg_both="read version takes no range"),
    ),
    "stat": (_ONE_TARGET,),
    "versions": (
        _ONE_TARGET,
        ShapeRule((("after",), ("paths",)), exactly_one=False, msg_both="after pages one file; it takes no paths"),
    ),
    "ls": (_ONE_TARGET, _ONE_LISTING),
    "delete": (
        _ONE_TARGET,
        ShapeRule((("if_vid",), ("paths",)), exactly_one=False, msg_both=_DELETE_VID_FORMS),
        ShapeRule((("if_vids",), ("path",)), exactly_one=False, msg_both=_DELETE_VID_FORMS),
    ),
    "restore": (
        _ONE_TARGET,
        ShapeRule((("to",), ("paths",)), exactly_one=False, msg_both="restore to applies to a single path, not paths"),
        ShapeRule((("if_vid",), ("paths",)), exactly_one=False, msg_both=_RESTORE_VID_FORMS),
        ShapeRule((("if_vids",), ("path",)), exactly_one=False, msg_both=_RESTORE_VID_FORMS),
    ),
    "traverse": (_ONE_TARGET,),
    "edit": (
        _ONE_TARGET,
        ShapeRule(
            (("edits",), ("old", "new")),
            exactly_one=True,
            msg_both="edit takes old/new or an edits list, not both",
            msg_missing="edit requires old and new strings, or an edits list",
        ),
        ShapeRule((("if_vid",), ("paths",)), exactly_one=False, msg_both=_EDIT_VID_FORMS),
        ShapeRule((("if_vids",), ("path",)), exactly_one=False, msg_both=_EDIT_VID_FORMS),
    ),
    "write": (
        ShapeRule(
            (("entries",), ("path", "content", "data")),
            exactly_one=False,
            msg_both="write takes entries or path/content, not both",
        ),
        ShapeRule(
            (("content",), ("data",)),
            exactly_one=False,
            msg_both="write takes content or data, not both",
        ),
        ShapeRule((("if_vid",), ("entries",)), exactly_one=False, msg_both=_VID_FORMS),
        ShapeRule((("if_vids",), ("path", "content", "data")), exactly_one=False, msg_both=_VID_FORMS),
        ShapeRule(
            (("executable",), ("entries",)),
            exactly_one=False,
            msg_both="write takes executable with path; an entry states its own",
        ),
    ),
    "chmod": (_ONE_TARGET,),
    "move": (
        ShapeRule(
            (("moves",), ("src", "dest")),
            exactly_one=True,
            msg_both="move takes src/dest or a batch list, not both",
            msg_missing="move requires src and dest, or a batch list",
        ),
        ShapeRule((("if_vid",), ("moves",)), exactly_one=False, msg_both=_MOVE_VID_FORMS),
        ShapeRule((("if_vids",), ("src", "dest")), exactly_one=False, msg_both=_MOVE_VID_FORMS),
        ShapeRule((("if_dest_vid",), ("moves",)), exactly_one=False, msg_both=_MOVE_DEST_VID_FORMS),
        ShapeRule((("if_dest_vids",), ("src", "dest")), exactly_one=False, msg_both=_MOVE_DEST_VID_FORMS),
    ),
    "copy": (
        ShapeRule(
            (("copies",), ("src", "dest")),
            exactly_one=True,
            msg_both="copy takes src/dest or a batch list, not both",
            msg_missing="copy requires src and dest, or a batch list",
        ),
        ShapeRule((("if_vid",), ("copies",)), exactly_one=False, msg_both=_COPY_VID_FORMS),
        ShapeRule((("if_vids",), ("src", "dest")), exactly_one=False, msg_both=_COPY_VID_FORMS),
        ShapeRule((("if_dest_vid",), ("copies",)), exactly_one=False, msg_both=_COPY_DEST_VID_FORMS),
        ShapeRule((("if_dest_vids",), ("src", "dest")), exactly_one=False, msg_both=_COPY_DEST_VID_FORMS),
    ),
    "glob": (
        ShapeRule(
            (("after", "limit"), ("max_count",)),
            exactly_one=False,
            msg_both=PAGE_BESIDE_MAX_COUNT,
        ),
    ),
    "mkedge": (
        ShapeRule(
            (("edges",), ("source", "target", "edge_type")),
            exactly_one=True,
            msg_both="mkedge takes edges or source/target/edge_type, not both",
            msg_missing="mkedge requires edges, or source, target, and edge_type",
        ),
    ),
    "rmedge": (
        ShapeRule(
            (("edges",), ("source", "target", "edge_type")),
            exactly_one=True,
            msg_both="rmedge takes edges or source/target/edge_type, not both",
            msg_missing="rmedge requires edges, or source, target, and edge_type",
        ),
    ),
    "exec": (
        ShapeRule(
            (("args",), ("arguments",)),
            exactly_one=False,
            msg_both="exec takes words in args or an object in arguments, not both",
        ),
    ),
}

# A write that only creates requires no file, and a file that is not there has no vid.
_ABSENT_HAS_NO_VID: Final = "write if_absent=True takes no if_vid or if_vids: an absent file has no vid"
_APPEND_CREATES: Final = "write takes append or if_absent, not both: an append to an absent path already creates it"

_MOVE_DEST_VID_REPLACE: Final = (
    "move takes if_dest_vid only with replace=True: a move without it lands only on a free path"
)
_MOVE_DEST_VIDS_REPLACE: Final = (
    "move takes if_dest_vids only with replace=True: a move without it lands only on a free path"
)
_COPY_DEST_VID_REPLACE: Final = (
    "copy takes if_dest_vid only with replace=True: a copy without it lands only on a free path"
)
_COPY_DEST_VIDS_REPLACE: Final = (
    "copy takes if_dest_vids only with replace=True: a copy without it lands only on a free path"
)

VALUE_RULES: Final[dict[Op, tuple[ValueRule, ...]]] = {
    "read": (OneBody("range", "columns"),),
    "move": (
        Requires("if_dest_vid", "replace", True, _MOVE_DEST_VID_REPLACE),
        Requires("if_dest_vids", "replace", True, _MOVE_DEST_VIDS_REPLACE),
    ),
    "copy": (
        Requires("if_dest_vid", "replace", True, _COPY_DEST_VID_REPLACE),
        Requires("if_dest_vids", "replace", True, _COPY_DEST_VIDS_REPLACE),
    ),
    "traverse": (
        OnlyWith("minimal", True, "method", "meet", "traverse minimal=True is lawful only with method='meet'"),
        Disjoint("edge_types", "edge_types_not", "traverse edge_types and edge_types_not must not share a type"),
        Segments("edge_types"),
        Segments("edge_types_not"),
    ),
    "write": (
        OnlyWith("if_absent", True, "if_vid", None, _ABSENT_HAS_NO_VID),
        OnlyWith("if_absent", True, "if_vids", None, _ABSENT_HAS_NO_VID),
        OnlyWith("append", True, "entries", None, "write append=True takes one file: path with content or data"),
        NotBoth("append", "if_absent", _APPEND_CREATES),
        NotWith("append", True, "if_vid", ABSENT, _APPEND_CREATES),
        OnlyWith("append", True, "executable", None, APPEND_STATES_NO_BIT),
    ),
    "exec": (Words("args"), Environment("env")),
}
"""Cross-parameter value rules, checked after the shape rules on typed values."""


# ---------------------------------------------------------------------------
# The check — types first, then input shape
# ---------------------------------------------------------------------------


def param_violation(op: Op, params: Mapping[str, object]) -> str | None:
    """First ingress violation for *op* against the supplied *params*.

    ``None`` means every supplied value is well-typed, in-domain, and the
    op's input shape holds. Types are checked before shape rules so garbage
    containers report as type errors and presence tests run on typed
    values. Pure and total — the router mints the classified refusal.
    """
    specs = PARAMS[op]
    for spec in specs:
        if spec.name not in params:
            continue
        problem = _check_value(op, spec, params[spec.name])
        if problem is not None:
            return problem
    by_name = {spec.name: spec for spec in specs}
    for rule in RULES.get(op, ()):
        problem = _check_shape(rule, by_name, params)
        if problem is not None:
            return problem
    for value_rule in VALUE_RULES.get(op, ()):
        problem = _check_value_rule(op, value_rule, params)
        if problem is not None:
            return problem
    return None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _check_value(op: Op, spec: ParamSpec, value: object) -> str | None:
    """Type and domain check for one supplied value.

    A ``None`` against a non-nullable spec falls through to the kind
    check, which names the expected type (``got NoneType``).
    """
    if value is None:
        if spec.required:
            return f"{op} {spec.name} is required"
        if spec.nullable:
            return None
    kind = spec.kind
    if kind == "path" or kind in _MODEL_KINDS:
        return None
    if kind == "authority":
        if not isinstance(value, Authority):
            return f"{op} {spec.name} must be an Authority, got {type(value).__name__}"
        return None
    if kind == "str":
        if not isinstance(value, str):
            return f"{op} {spec.name} must be a string, got {type(value).__name__}"
        if spec.choices is not None and value not in spec.choices:
            return f"{op} {spec.name} must be one of {sorted(spec.choices)}, got {value!r}"
        return None
    if kind == "bytes":
        if not isinstance(value, bytes):
            return f"{op} {spec.name} must be bytes, got {type(value).__name__}"
        return None
    if kind == "int":
        if not _in_int_domain(spec, value):
            return f"{op} {spec.name} must be an integer{_int_bounds(spec)}, got {value!r}"
        return None
    if kind == "range":
        problem = range_violation(value, INT_CEILING)
        return None if problem is None else f"{op} {spec.name} {problem}"
    if kind == "request_key":
        problem = request_key_violation(value)
        return None if problem is None else f"{op} {spec.name} {problem}"
    if kind == "version_key":
        problem = version_key_violation(value)
        return None if problem is None else f"{op} {spec.name} {problem}"
    if kind == "bool":
        if not isinstance(value, bool):
            return f"{op} {spec.name} must be a boolean, got {type(value).__name__}"
        return None
    if kind == "dict":
        if not isinstance(value, dict):
            return f"{op} {spec.name} must be a dict, got {type(value).__name__}"
        return None
    if kind == "vid":
        return None if _vid_or_mark(value) else f"{op} {spec.name} must be a vid, {_VID_SHAPE}, got {_shown(value)}"
    if kind == "vids":
        return _check_vids(op, spec, value)
    if kind in ("str_seq", "path_seq"):
        if not isinstance(value, (tuple, list)):
            return f"{op} {spec.name} must be a tuple of strings, got {type(value).__name__}"
        return _check_items(op, spec, value)
    if kind == "str_map":
        return _check_str_map(op, spec, value)
    if not isinstance(value, (frozenset, set, tuple, list)):  # str_set
        return f"{op} {spec.name} must be a set of strings, got {type(value).__name__}"
    return _check_items(op, spec, value)


def _check_vids(op: Op, spec: ParamSpec, value: object) -> str | None:
    """A mapping whose keys are text and whose values are vids or the mark."""
    if not isinstance(value, Mapping):
        return f"{op} {spec.name} must be a mapping of paths to vids, got {type(value).__name__}"
    for key, vid in value.items():
        if not isinstance(key, str):
            return f"{op} {spec.name} keys must be strings, got {type(key).__name__}"
        if not _vid_or_mark(vid):
            return f"{op} {spec.name} values must be vids, {_VID_SHAPE}, got {_shown(vid)}"
    return None


def _check_str_map(op: Op, spec: ParamSpec, value: object) -> str | None:
    """A mapping whose keys and values are text; the refusal names the first type that is not."""
    shape = f"{op} {spec.name} must be a mapping of strings to strings, got"
    if not isinstance(value, Mapping):
        return f"{shape} {type(value).__name__}"
    for key, item in value.items():
        for part in (key, item):
            if not isinstance(part, str):
                return f"{shape} {type(part).__name__}"
    return None


def _vid_or_mark(value: object) -> bool:
    """Whether *value* is what a precondition may require: a vid, or the mark."""
    return value == ABSENT or is_vid(value)


def _shown(value: object) -> str:
    """A refused value as a refusal names it: its type for a value that is no text, its first characters for text."""
    return repr(value[:_SHOWN_CHARACTERS]) if isinstance(value, str) else type(value).__name__


def _in_int_domain(spec: ParamSpec, value: object) -> bool:
    """Whether *value* is an integer, and no bool, inside the bounds *spec* declares."""
    return (
        not isinstance(value, bool)
        and isinstance(value, int)
        and (spec.minimum is None or value >= spec.minimum)
        and (spec.maximum is None or value <= spec.maximum)
    )


def _int_bounds(spec: ParamSpec) -> str:
    """The bounds *spec* declares as a refusal words them, with a leading space, or nothing."""
    bounds = [f">= {spec.minimum}"] if spec.minimum is not None else []
    if spec.maximum is not None:
        bounds.append(f"<= {spec.maximum}")
    return f" {' and '.join(bounds)}" if bounds else ""


def _check_items(op: Op, spec: ParamSpec, value: Iterable[object]) -> str | None:
    for item in value:
        if not isinstance(item, str):
            return f"{op} {spec.name} items must be strings, got {type(item).__name__}"
    return None


def _check_shape(
    rule: ShapeRule,
    by_name: Mapping[str, ParamSpec],
    params: Mapping[str, object],
) -> str | None:
    """Evaluate one shape rule; values are already type-checked."""
    first, second = rule.groups
    first_present = any(_present(by_name[name], params) for name in first)
    second_present = any(_present(by_name[name], params) for name in second)
    if first_present and second_present:
        return rule.msg_both
    if not rule.exactly_one:
        return None
    if not first_present and not second_present:
        return rule.msg_missing
    chosen = first if first_present else second
    if not all(_present(by_name[name], params) for name in chosen):
        return rule.msg_missing
    return None


def _check_value_rule(op: Op, rule: ValueRule, params: Mapping[str, object]) -> str | None:
    """Evaluate one cross-parameter value rule; values are already type-checked."""
    if isinstance(rule, OnlyWith):
        if params.get(rule.param) == rule.value and params.get(rule.other) != rule.allowed:
            return rule.msg
        return None
    if isinstance(rule, Requires):
        if params.get(rule.param) is not None and params.get(rule.other) != rule.allowed:
            return rule.msg
        return None
    if isinstance(rule, NotWith):
        return rule.msg if params.get(rule.param) == rule.value and params.get(rule.other) == rule.forbidden else None
    if isinstance(rule, NotBoth):
        return rule.msg if params.get(rule.left) is True and params.get(rule.right) is True else None
    if isinstance(rule, OneBody):
        columns = params.get(rule.columns)
        if params.get(rule.param) is None or not isinstance(columns, (frozenset, set, tuple, list)):
            return None
        problem = one_body_violation(columns)
        return None if problem is None else f"{op} {rule.param}: {problem}"
    if isinstance(rule, Disjoint):
        left = params.get(rule.left) or ()
        right = params.get(rule.right) or ()
        if isinstance(left, (tuple, list)) and isinstance(right, (tuple, list)) and set(left) & set(right):
            return rule.msg
        return None
    if isinstance(rule, Words):
        words = params.get(rule.param) or ()
        held = isinstance(words, (tuple, list)) and any(_NUL in str(word) for word in words)
        return f"{op} {rule.param} items must not hold a NUL character" if held else None
    if isinstance(rule, Environment):
        return _environment_violation(op, rule.param, params.get(rule.param))
    items = params.get(rule.param) or ()
    for item in items if isinstance(items, (tuple, list)) else ():
        try:
            validate_segment(str(item), f"{op} {rule.param} item")
        except ValueError as exc:
            return str(exc)
    return None


def _environment_violation(op: Op, param: str, env: object) -> str | None:
    """The first entry of a typed environment that breaks POSIX's rules, as a refusal words it.

    The kind check has already refused a key or a value that is no string, so each entry is text here.
    """
    if not isinstance(env, Mapping):
        return None
    for name, value in cast("Mapping[str, str]", env).items():
        if not name or "=" in name or _NUL in name:
            return f"{op} {param} names must be non-empty and hold no '=' or NUL character, got {_shown(name)}"
        if _NUL in value:
            return f"{op} {param} values must not hold a NUL character"
    return None


def _present(spec: ParamSpec, params: Mapping[str, object]) -> bool:
    """Whether a parameter was meaningfully supplied.

    ``None`` is absent everywhere, and an empty sequence of text is absent
    too: no filter, and no root. A finding verb handed no root finds nothing.
    """
    value = params.get(spec.name)
    if value is None:
        return False
    if spec.kind == "str_seq" and isinstance(value, (tuple, list)):
        return len(value) > 0
    return True
