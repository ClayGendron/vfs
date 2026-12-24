"""Per-op parameter table — the router's ingress contract, declared once.

:data:`PARAMS` is built at import time from the typed step classes in
:mod:`vfs.steps`, with one :class:`ParamSpec` row per public-verb parameter
and one :class:`ShapeRule` set per op here. Three consumers read the table:
the router's ingress gate (``AsyncVirtualFileSystem._gate_params``), the
signature drift test, and the wire dialect's schema projection.

    param_violation("tree", {"max_depth": "2"})
    # → "tree max_depth must be an integer >= 1 and <= 2147483647, got '2'"
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING, Final, NamedTuple, TypeGuard, cast, get_args

from vfs.authority import Authority
from vfs.models.entry import APPEND_STATES_NO_BIT
from vfs.paths import validate_segment
from vfs.results.paging import PAGE_BESIDE_MAX_COUNT
from vfs.steps import (
    CASE_MODES as CASE_MODES,
)
from vfs.steps import (
    GRANTABLE as GRANTABLE,
)
from vfs.steps import (
    INT_CEILING,
    ParamSpec,
    build_params,
)
from vfs.steps import (
    OBJECT_KINDS as OBJECT_KINDS,
)
from vfs.steps import (
    OUTPUT_MODES as OUTPUT_MODES,
)
from vfs.steps import (
    POSTURES as POSTURES,
)
from vfs.steps import (
    ParamKind as ParamKind,
)
from vfs.storage.request_keys import request_key_violation
from vfs.storage.slicing import one_body_violation, range_violation
from vfs.vid import ABSENT, is_vid, version_key_violation

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from vfs.ops import Op

# ---------------------------------------------------------------------------
# Module constants and rule types
# ---------------------------------------------------------------------------

# What a vid is, as a refusal describes it, and how much of a refused text a refusal shows.
_VID_SHAPE: Final = "the 20 characters a result carries"
_SHOWN_CHARACTERS: Final = 32
# The one character no word and no environment entry of a process may hold.
_NUL: Final = "\x00"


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


PARAMS: Final[dict[Op, tuple[ParamSpec, ...]]] = build_params()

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


def normalize_columns(columns: AbstractSet[str] | Sequence[str] | None) -> frozenset[str] | None:
    """Return *columns* as a ``frozenset`` (or ``None`` when omitted), preserving an existing ``frozenset``."""
    if columns is None or isinstance(columns, frozenset):
        return columns
    return frozenset(columns)


# ---------------------------------------------------------------------------
# Kind coverage
# ---------------------------------------------------------------------------


def require_all_param_kinds(name: str, table: Iterable[str]) -> None:
    """Verify *table* has one entry for every member of :data:`ParamKind` and nothing else."""
    expected = frozenset(get_args(ParamKind))
    actual = frozenset(table)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        msg = f"{name} must match ParamKind exactly (missing={missing}, extra={extra})"
        raise ValueError(msg)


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
    checker = _VALUE_CHECKERS.get(spec.kind)
    if checker is None:
        msg = f"unsupported parameter kind {spec.kind!r}"
        raise ValueError(msg)
    return checker(op, spec, value)


def _check_passthrough(_op: Op, _spec: ParamSpec, _value: object) -> str | None:
    return None


def _check_authority(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, Authority):
        return f"{op} {spec.name} must be an Authority, got {type(value).__name__}"
    return None


def _check_str(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, str):
        return f"{op} {spec.name} must be a string, got {type(value).__name__}"
    if spec.choices is not None and value not in spec.choices:
        return f"{op} {spec.name} must be one of {sorted(spec.choices)}, got {value!r}"
    return None


def _check_bytes(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, bytes):
        return f"{op} {spec.name} must be bytes, got {type(value).__name__}"
    return None


def _check_int(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not _in_int_domain(spec, value):
        return f"{op} {spec.name} must be an integer{_int_bounds(spec)}, got {value!r}"
    return None


def _check_range(op: Op, spec: ParamSpec, value: object) -> str | None:
    problem = range_violation(value, INT_CEILING)
    return None if problem is None else f"{op} {spec.name} {problem}"


def _check_request_key(op: Op, spec: ParamSpec, value: object) -> str | None:
    problem = request_key_violation(value)
    return None if problem is None else f"{op} {spec.name} {problem}"


def _check_version_key(op: Op, spec: ParamSpec, value: object) -> str | None:
    problem = version_key_violation(value)
    return None if problem is None else f"{op} {spec.name} {problem}"


def _check_bool(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, bool):
        return f"{op} {spec.name} must be a boolean, got {type(value).__name__}"
    return None


def _check_dict(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, dict):
        return f"{op} {spec.name} must be a dict, got {type(value).__name__}"
    return None


def _check_vid(op: Op, spec: ParamSpec, value: object) -> str | None:
    return None if _vid_or_mark(value) else f"{op} {spec.name} must be a vid, {_VID_SHAPE}, got {_shown(value)}"


def _check_str_seq(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not isinstance(value, (tuple, list)):
        return f"{op} {spec.name} must be a tuple of strings, got {type(value).__name__}"
    return _check_items(op, spec, value)


def _is_str_set_container(value: object) -> TypeGuard[AbstractSet[object] | Sequence[object]]:
    """Whether *value* is a set or non-string/bytes sequence admitted for a ``str_set`` parameter."""
    return isinstance(value, AbstractSet) or (
        isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray, memoryview))
    )


def _check_str_set(op: Op, spec: ParamSpec, value: object) -> str | None:
    if not _is_str_set_container(value):
        return f"{op} {spec.name} must be a set or sequence of strings, got {type(value).__name__}"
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


_VALUE_CHECKERS: Final[dict[ParamKind, Callable[[Op, ParamSpec, object], str | None]]] = {
    "path": _check_passthrough,
    "str": _check_str,
    "bytes": _check_bytes,
    "int": _check_int,
    "bool": _check_bool,
    "dict": _check_dict,
    "vid": _check_vid,
    "vids": _check_vids,
    "str_seq": _check_str_seq,
    "str_set": _check_str_set,
    "str_map": _check_str_map,
    "path_seq": _check_str_seq,
    "entries": _check_passthrough,
    "edits": _check_passthrough,
    "pairs": _check_passthrough,
    "edges": _check_passthrough,
    "authority": _check_authority,
    "range": _check_range,
    "request_key": _check_request_key,
    "version_key": _check_version_key,
}
require_all_param_kinds("vfs.params._VALUE_CHECKERS", _VALUE_CHECKERS)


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
        if params.get(rule.param) is None or not _is_str_set_container(columns):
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
