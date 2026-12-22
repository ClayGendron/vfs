"""Host-registered tools: the ``@tool`` decorator, :class:`Tool` descriptor, schema compiler, and manual renderer.

A host marks a Python function (plain ``def``, ``async def``, or a callable
object with an explicit ``name=``) with :func:`tool` to produce a frozen
:class:`Tool` descriptor. Decorating calls nothing and publishes nothing;
registering the descriptor on a file system through ``add_tool`` resolves
its type annotations, checks its name against the shell's own command tables,
compiles its Pydantic input model and JSON schemas, and renders its UTF-8
:term:`manual` once.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import math
import re
import sys
import types
import typing
import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, overload

from pydantic import (
    BaseModel,
    ConfigDict,
    EncodedBytes,
    PydanticUserError,
    TypeAdapter,
    create_model,
)
from pydantic.dataclasses import is_pydantic_dataclass
from pydantic.fields import FieldInfo
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue

from vfs.binding import INPUT_HINT_LINE, BindingTable
from vfs.models.version import measure_text
from vfs.native import extension
from vfs.paths import MAX_SEGMENT_LENGTH, Path
from vfs.programs.store import PROGRAM_WORDS
from vfs.shell.manuals import DOT, SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.shell.unavailable import REFUSED_PROGRAMS
from vfs.tool_context import AsyncToolContext, ToolContext

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping

    from pydantic_core import core_schema

if sys.version_info >= (3, 14):  # pragma: no cover - Python 3.14+ PEP 649 lazy annotation support
    import annotationlib

    def _signature_no_eval(fn: Callable[..., Any]) -> inspect.Signature:
        return inspect.signature(fn, annotation_format=annotationlib.Format.FORWARDREF)

    def _raw_annotations(target: Any) -> Mapping[str, Any]:
        return annotationlib.get_annotations(target, format=annotationlib.Format.STRING)
else:

    def _signature_no_eval(fn: Callable[..., Any]) -> inspect.Signature:
        return inspect.signature(fn)

    def _raw_annotations(target: Any) -> Mapping[str, Any]:
        return getattr(target, "__annotations__", {})


# ASCII command-word grammar for tool names; fullmatch rejects trailing newlines.
_TOOL_NAME_RE: Final = re.compile(r"\A[A-Za-z_][A-Za-z0-9_-]*\Z", re.ASCII)

# Pydantic warning emitted when a parameter name shadows a BaseModel attribute such as schema or copy.
_SHADOW_WARNING_RE: Final = r'Field name ".*" shadows an attribute in parent "BaseModel"'

# Pydantic warning emitted when a field default is dropped because it is not JSON-serializable.
_DEFAULT_WARNING_RE: Final = r"Default value .* is not JSON serializable"

# What Pydantic raises for a type it cannot write a schema for; its own errors all share one parent.
_SCHEMA_ERRORS: Final = (PydanticUserError, TypeError, ValueError)

# The two settings of a Pydantic config that say how bytes are read from JSON and written to it.
_BytesSetting = Literal["val_json_bytes", "ser_json_bytes"]

# Keys of a core schema whose values are no schemas of what is written, and of what is read.
_NOT_WRITTEN: Final = frozenset({"config", "default", "function", "metadata", "serialization"})
_NOT_READ: Final = _NOT_WRITTEN | {"computed_fields"}

# Shared logger for host tool execution and background tool threads/tasks ("vfs.tools").
TOOLS_LOGGER: Final = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public error, descriptor, and decorator
# ---------------------------------------------------------------------------


class ToolError(Exception):
    """Domain failure raised by a registered :term:`tool` and shown to the caller on standard error.

    Raising ``ToolError("no such target")`` inside a tool exits the ``exec``
    call with status ``1``, prints the message followed by a newline on
    standard error, and leaves ``success`` true. Any other exception answers
    status ``1`` with ``<name>: tool failed`` and logs its traceback on the
    ``vfs.tools`` logger instead of exposing host internals to an agent.
    """


@dataclass(frozen=True, slots=True)
class Tool:
    """A frozen descriptor for a Python function registered as a :term:`tool`.

    Returned by :func:`tool`. Holding a ``Tool`` does not register it on any
    file system; pass it to :meth:`~vfs.AsyncVirtualFileSystem.add_tool` or
    :meth:`~vfs.VirtualFileSystem.add_tool`. Calling a ``Tool`` directly calls
    its wrapped ``function`` with the arguments given, so host code and tests
    can call the decorated function as before.
    """

    name: str
    function: Callable[..., Any]
    is_async: bool
    deadline: float | None = None
    stdin: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            msg = f"tool name must be a str, got {type(self.name).__name__}"
            raise TypeError(msg)
        if not isinstance(self.is_async, bool):
            msg = f"tool is_async must be a bool, got {type(self.is_async).__name__}"
            raise TypeError(msg)
        if self.stdin is not None and not isinstance(self.stdin, str):
            msg = f"tool stdin must be a str or None, got {type(self.stdin).__name__}"
            raise TypeError(msg)
        checked_deadline = _validate_deadline(self.deadline)
        if checked_deadline != self.deadline or type(checked_deadline) is not type(self.deadline):
            object.__setattr__(self, "deadline", checked_deadline)
        _, expected_async = _validate_callable(
            self.function, name=self.name, require_explicit_name=False, stdin=self.stdin
        )
        if self.is_async is not expected_async:
            msg = f"tool {self.name!r}: is_async={self.is_async} does not match the wrapped callable"
            raise ValueError(msg)

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Call the wrapped function with the arguments given."""
        return self.function(*args, **kwargs)


@overload
def tool(function: Callable[..., Any], /) -> Tool: ...


@overload
def tool(
    *,
    name: str | None = None,
    deadline: float | None = None,
    stdin: str | None = None,
) -> Callable[[Callable[..., Any]], Tool]: ...


def tool(
    function: Callable[..., Any] | None = None,
    /,
    *,
    name: str | None = None,
    deadline: float | None = None,
    stdin: str | None = None,
) -> Tool | Callable[[Callable[..., Any]], Tool]:
    """Mark a Python function or callable object as a VFS :term:`tool`.

    Use bare as ``@tool`` (taking the function's own ``__name__``) or with
    options as ``@tool(name="...", deadline=seconds, stdin="param")``. Accepts
    plain ``def``, ``async def``, and callable objects (which require
    ``name=``); refuses classes, ``functools.partial``, generators, async
    generators, unannotated parameters, positional-only parameters, ``*args``,
    ``**kwargs``, and parameters whose names begin with ``_`` or ``model_``.
    ``deadline``, when given, must be a positive finite number of seconds
    (never a ``bool``); when omitted, calls use the file system's
    ``shell_deadline_ms`` ceiling. ``stdin``, when given, names the parameter
    that receives connected standard input on word calls; naming no parameter
    raises ``ValueError`` here, and naming a parameter whose schema is not a
    string, base64 string, array, or object raises ``TypeError`` at
    installation.

    Decorating resolves no type hints and calls nothing; pass the returned
    :class:`Tool` to ``add_tool`` on a file system to compile its schema and
    publish its :term:`manual` under ``/bin``.
    """
    if name is not None and not isinstance(name, str):
        msg = f"tool name must be a str, got {type(name).__name__}"
        raise TypeError(msg)
    if stdin is not None and not isinstance(stdin, str):
        msg = f"tool stdin must be a str or None, got {type(stdin).__name__}"
        raise TypeError(msg)
    checked_deadline = _validate_deadline(deadline)
    if function is None:

        def _wrap(target: Callable[..., Any]) -> Tool:
            return _build_descriptor(target, name=name, deadline=checked_deadline, stdin=stdin)

        return _wrap
    return _build_descriptor(function, name=name, deadline=checked_deadline, stdin=stdin)


# ---------------------------------------------------------------------------
# Compilation — run once on installation (add_tool)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompiledTool:
    """A compiled host tool stored inside one file system's catalogue snapshot.

    ``field_defaults`` names the parameters whose default in the signature is a Pydantic ``Field(...)``
    with a default of its own. Python would hand the function the ``Field`` object, so an ``exec`` hands
    it the model's value for these; every other argument left out is the function's own default.
    """

    descriptor: Tool
    name: str
    face: Path
    input_model: type[BaseModel]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    binding: BindingTable
    manual: str
    content_hash: str
    context_param: str | None = None
    field_defaults: frozenset[str] = frozenset()


def check_tool_name_available(name: str, existing: Collection[str]) -> None:
    """Raise ``ValueError`` if *name* is in *existing*, the registered names, or is a word of the shell or a program.

    Every word wasiverse answers to is refused, whether or not its program is downloaded, so what an application
    may add does not depend on the machine it runs on.
    """
    if name in existing:
        msg = f"cannot register tool {name!r}: clashes with another registered tool"
        raise ValueError(msg)
    clash = _shell_clash(name)
    if clash is not None:
        msg = f"cannot register tool {name!r}: clashes with {clash}"
        raise ValueError(msg)
    if name in PROGRAM_WORDS:
        msg = f"cannot register tool {name!r}: clashes with a wasiverse program"
        raise ValueError(msg)


def shipped_words() -> tuple[str, ...]:
    """Every command word vfs ships in ``/bin``, in order: bash's builtins, the shell's and host's programs, spellings.

    Every builtin of bash is among them but ``.``, a name no path can hold beneath ``/bin``: bash runs it as
    ``source``, so it is held wherever ``source`` is.
    """
    builtins, _keywords, library = _native_shell_sets()
    return tuple(sorted({*(builtins - {DOT}), *library, *PROGRAMS, *SPELLINGS}))


def compile_tool(descriptor: Tool) -> CompiledTool:
    """Resolve hints, build the Pydantic input model, schemas, binding table, and rendered manual."""
    fn = descriptor.function
    hint_target, doc, sig = _callable_parts(fn)
    hints = _resolve_hints(descriptor.name, hint_target, sig)
    context_param = _find_context_parameter(descriptor, sig, hints)
    if descriptor.stdin is not None and descriptor.stdin == context_param:
        msg = f"tool {descriptor.name!r}: stdin={descriptor.stdin!r} cannot name the context parameter"
        raise TypeError(msg)

    param_names = tuple(name for name in sig.parameters if name != context_param)
    fields: dict[str, Any] = {}
    has_default: dict[str, bool] = {}
    field_defaults: set[str] = set()
    for param_name in param_names:
        param = sig.parameters[param_name]
        if param.default is inspect.Parameter.empty:
            fields[param_name] = (hints[param_name], ...)
            has_default[param_name] = False
        else:
            fields[param_name] = (hints[param_name], param.default)
            is_field = isinstance(param.default, FieldInfo)
            if is_field and param.default.default_factory is not None:
                msg = (
                    f"tool {descriptor.name!r}: parameter {param_name!r} uses default_factory, "
                    "which a tool does not take; give the default itself"
                )
                raise TypeError(msg)
            has_default[param_name] = not (is_field and param.default.is_required())
            if is_field and has_default[param_name]:
                field_defaults.add(param_name)

    model, input_schema = _build_input_schema(descriptor.name, fields, param_names)
    props = input_schema.get("properties", {})
    for param_name in param_names:
        if param_name not in props:
            msg = f"tool {descriptor.name!r}: parameter {param_name!r} uses an unsupported field alias"
            raise TypeError(msg)
    _check_defaults(descriptor.name, input_schema, has_default)
    binding = BindingTable.from_schema(descriptor.name, input_schema, stdin_property=descriptor.stdin)
    _refuse_wrong_bytes(descriptor.name, model.__pydantic_core_schema__, "val_json_bytes", arguments=model)
    output_schema = _build_output_schema(descriptor.name, hints)
    manual = _render_manual(doc, param_names, input_schema, output_schema, has_default, binding)
    return CompiledTool(
        descriptor=descriptor,
        name=descriptor.name,
        face=Path(f"/bin/{descriptor.name}"),
        input_model=model,
        input_schema=input_schema,
        output_schema=output_schema,
        binding=binding,
        manual=manual,
        content_hash=measure_text(manual).content_hash,
        context_param=context_param,
        field_defaults=frozenset(field_defaults),
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _ToolJsonSchema(GenerateJsonSchema):
    """Pydantic schema generator: strip auto-generated field titles and publish bytes as base64."""

    def field_title_should_be_set(self, schema: Any) -> bool:
        return False

    def bytes_schema(self, schema: core_schema.BytesSchema) -> JsonSchemaValue:
        return {"type": "string", "contentEncoding": "base64"}


def _validate_deadline(deadline: Any) -> float | None:
    """Validate that *deadline* is ``None`` or a positive finite number (never a ``bool``)."""
    if deadline is None:
        return None
    if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
        msg = f"tool deadline must be a positive finite number of seconds, got {deadline!r}"
        raise ValueError(msg)
    try:
        value = float(deadline)
    except OverflowError:
        msg = f"tool deadline must be a positive finite number of seconds, got {deadline!r}"
        raise ValueError(msg) from None
    if not math.isfinite(value) or value <= 0:
        msg = f"tool deadline must be a positive finite number of seconds, got {deadline!r}"
        raise ValueError(msg)
    return value


def _validate_name(name: str) -> None:
    """Validate that *name* is an ASCII command word within ``MAX_SEGMENT_LENGTH`` bytes."""
    if not name or len(name.encode("utf-8")) > MAX_SEGMENT_LENGTH or _TOOL_NAME_RE.fullmatch(name) is None:
        msg = (
            f"invalid tool name {name!r}: must match [A-Za-z_][A-Za-z0-9_-]* "
            f"and be at most {MAX_SEGMENT_LENGTH} ASCII bytes"
        )
        raise ValueError(msg)


def _validate_callable(
    fn: Any,
    *,
    name: str | None,
    require_explicit_name: bool,
    stdin: str | None = None,
) -> tuple[str, bool]:
    """Validate *fn*'s kind, name, and raw signature without evaluating annotations."""
    if isinstance(fn, type):
        msg = f"cannot decorate class {fn.__name__!r} with @tool; pass a function or callable object"
        raise TypeError(msg)
    if isinstance(fn, functools.partial):
        msg = "functools.partial cannot be decorated with @tool; wrap it in a function"
        raise TypeError(msg)
    if not callable(fn):
        msg = f"@tool expects a callable, got {type(fn).__name__}"
        raise TypeError(msg)

    if inspect.isfunction(fn) or inspect.ismethod(fn):
        target = fn.__func__ if inspect.ismethod(fn) else fn
        raw_name = fn.__name__ if name is None else name
        is_gen = inspect.isgeneratorfunction(target) or inspect.isasyncgenfunction(target)
        is_async = inspect.iscoroutinefunction(target)
        sig = _signature_no_eval(fn)
    else:
        call_attr = type(fn).__call__
        if not inspect.isfunction(call_attr):
            msg = f"cannot decorate {type(fn).__name__!r} with @tool; pass a Python function or callable object"
            raise TypeError(msg)
        if name is None and require_explicit_name:
            msg = f"callable object of type {type(fn).__name__!r} requires an explicit name= in @tool(name=...)"
            raise TypeError(msg)
        assert name is not None
        raw_name = name
        is_gen = inspect.isgeneratorfunction(call_attr) or inspect.isasyncgenfunction(call_attr)
        is_async = inspect.iscoroutinefunction(call_attr)
        sig = _signature_no_eval(fn)

    if is_gen:
        msg = f"tool {raw_name!r} cannot be a generator or async generator"
        raise TypeError(msg)

    _validate_name(raw_name)

    for param in sig.parameters.values():
        if param.kind is inspect.Parameter.POSITIONAL_ONLY:
            msg = f"tool {raw_name!r}: positional-only parameter {param.name!r} is not allowed"
            raise TypeError(msg)
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            msg = f"tool {raw_name!r}: variadic *{param.name} is not allowed"
            raise TypeError(msg)
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            msg = f"tool {raw_name!r}: variadic **{param.name} is not allowed"
            raise TypeError(msg)
        if param.annotation is inspect.Parameter.empty:
            msg = f"tool {raw_name!r}: parameter {param.name!r} must have a type annotation"
            raise TypeError(msg)
        if param.name.startswith("_") or param.name.startswith("model_"):
            msg = f"tool {raw_name!r}: parameter name {param.name!r} may not begin with '_' or 'model_'"
            raise TypeError(msg)

    if stdin is not None and stdin not in sig.parameters:
        msg = f"tool {raw_name!r}: stdin={stdin!r} is not a parameter"
        raise ValueError(msg)

    return raw_name, is_async


def _build_descriptor(
    fn: Any,
    *,
    name: str | None,
    deadline: float | None = None,
    stdin: str | None = None,
) -> Tool:
    """Validate a callable's kind, name, and raw signature at decoration without resolving hints."""
    raw_name, is_async = _validate_callable(fn, name=name, require_explicit_name=True, stdin=stdin)
    return Tool(name=raw_name, function=fn, is_async=is_async, deadline=deadline, stdin=stdin)


def _callable_parts(fn: Callable[..., Any]) -> tuple[Any, str | None, inspect.Signature]:
    """Return ``(hint_target, docstring, bound_signature)`` for a function, method, or callable object."""
    if inspect.isfunction(fn):
        return fn, fn.__doc__, _signature_no_eval(fn)
    if inspect.ismethod(fn):
        return fn.__func__, fn.__doc__, _signature_no_eval(fn)
    call_fn = type(fn).__call__
    return call_fn, call_fn.__doc__, _signature_no_eval(fn)


def _resolve_hints(tool_name: str, hint_target: Any, sig: inspect.Signature) -> dict[str, Any]:
    """Resolve all annotations on *hint_target*; on failure name the first failing parameter or return."""
    target = inspect.unwrap(hint_target)
    try:
        hints = typing.get_type_hints(target, include_extras=True)
    except Exception:
        raw_annotations = _raw_annotations(target)
        globalns = getattr(target, "__globals__", None)
        resolved: dict[str, Any] = {}
        for param_name, param in sig.parameters.items():
            raw = raw_annotations.get(param_name, param.annotation)
            try:
                resolved[param_name] = _resolve_one_hint(param_name, raw, globalns)
            except Exception as exc:
                msg = f"tool {tool_name!r}: cannot resolve annotation for parameter {param_name!r}: {exc}"
                raise TypeError(msg) from exc
        if "return" in raw_annotations:
            try:
                resolved["return"] = _resolve_one_hint("return", raw_annotations["return"], globalns)
            except Exception as exc:
                msg = f"tool {tool_name!r}: cannot resolve the return annotation: {exc}"
                raise TypeError(msg) from exc
        return resolved
    for param_name in sig.parameters:
        if param_name not in hints:
            msg = (
                f"tool {tool_name!r}: parameter {param_name!r} is in the signature but has no annotation "
                "on the function itself; a decorator that sets __signature__ sets __annotations__ too"
            )
            raise TypeError(msg)
    return hints


def _resolve_one_hint(name: str, annotation: Any, globalns: dict[str, Any] | None) -> Any:
    """Resolve one raw annotation through ``typing.get_type_hints`` against *globalns*."""

    class _SingleHint:
        pass

    _SingleHint.__annotations__ = {name: annotation}
    return typing.get_type_hints(_SingleHint, globalns=globalns, include_extras=True)[name]


def _unwrap_annotated(hint: Any) -> Any:
    """Strip outer ``Annotated[...]`` wrappers from *hint*."""
    while typing.get_origin(hint) is typing.Annotated:
        hint = typing.get_args(hint)[0]
    return hint


def _is_context_type(hint: Any) -> bool:
    """Whether *hint* is exactly :class:`ToolContext` or :class:`AsyncToolContext` (never a subclass)."""
    return hint is ToolContext or hint is AsyncToolContext


def _nested_context_type(hint: Any) -> type[ToolContext] | type[AsyncToolContext] | None:
    """Return the first exact context type nested inside a union or container hint, or ``None``."""
    base = _unwrap_annotated(hint)
    if _is_context_type(base):
        return base
    origin = typing.get_origin(base)
    if origin is None:
        return None
    for arg in typing.get_args(base):
        if isinstance(arg, list):
            for sub in arg:
                if (found := _nested_context_type(sub)) is not None:
                    return found
        elif (found := _nested_context_type(arg)) is not None:
            return found
    return None


def _find_context_parameter(
    descriptor: Tool,
    sig: inspect.Signature,
    hints: Mapping[str, Any],
) -> str | None:
    """Find and validate the optional context parameter of *descriptor*, returning its name or ``None``."""
    tool_name = descriptor.name
    found: list[tuple[str, type[ToolContext] | type[AsyncToolContext]]] = []
    for param_name, param in sig.parameters.items():
        base = _unwrap_annotated(hints[param_name])
        if _is_context_type(base):
            if param.default is not inspect.Parameter.empty:
                msg = f"tool {tool_name!r}: context parameter {param_name!r} cannot have a default"
                raise TypeError(msg)
            found.append((param_name, base))
            continue
        origin = typing.get_origin(base)
        if origin in (typing.Union, types.UnionType):
            args = tuple(_unwrap_annotated(a) for a in typing.get_args(base))
            ctx_arms = [a for a in args if _is_context_type(a)]
            none_arms = [a for a in args if a is type(None)]
            if len(ctx_arms) == 1 and len(none_arms) == 1 and len(args) == 2:
                msg = f"tool {tool_name!r}: context parameter {param_name!r} cannot be optional"
                raise TypeError(msg)
        nested = _nested_context_type(base)
        if nested is not None:
            msg = f"tool {tool_name!r}: parameter {param_name!r} cannot contain {nested.__name__} inside another type"
            raise TypeError(msg)

    if not found:
        return None
    if len(found) > 1:
        names = ", ".join(repr(name) for name, _ in found)
        msg = f"tool {tool_name!r}: declared multiple context parameters ({names})"
        raise TypeError(msg)

    ctx_name, ctx_type = found[0]
    expected = AsyncToolContext if descriptor.is_async else ToolContext
    if ctx_type is not expected:
        kind_word = "async" if descriptor.is_async else "plain"
        msg = (
            f"tool {tool_name!r}: {kind_word} tool parameter {ctx_name!r} "
            f"must be typed {expected.__name__}, not {ctx_type.__name__}"
        )
        raise TypeError(msg)
    return ctx_name


def _build_input_schema(
    tool_name: str,
    fields: dict[str, Any],
    param_names: tuple[str, ...],
) -> tuple[type[BaseModel], dict[str, Any]]:
    """Build the tool's Pydantic input model and JSON schema, naming the first failing parameter on error."""
    config = ConfigDict(
        extra="forbid",
        val_json_bytes="base64",
        ser_json_bytes="base64",
        protected_namespaces=(),
        allow_inf_nan=False,
    )
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=_SHADOW_WARNING_RE, category=UserWarning)
            warnings.filterwarnings("ignore", message=_DEFAULT_WARNING_RE, category=UserWarning)
            model = create_model(tool_name, __config__=config, **fields)
            schema = model.model_json_schema(schema_generator=_ToolJsonSchema)
    except _SCHEMA_ERRORS as orig_exc:
        failing = _first_failing_parameter(tool_name, config, fields, param_names)
        msg = f"tool {tool_name!r}: Pydantic cannot build a schema for parameter {failing!r}: {orig_exc}"
        raise TypeError(msg) from orig_exc
    schema.pop("title", None)
    return model, schema


def _first_failing_parameter(
    tool_name: str, config: ConfigDict, fields: Mapping[str, Any], param_names: tuple[str, ...]
) -> str:
    """Return the first parameter in declaration order whose individual Pydantic schema build fails."""
    for param_name in param_names:
        try:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message=_SHADOW_WARNING_RE, category=UserWarning)
                warnings.filterwarnings("ignore", message=_DEFAULT_WARNING_RE, category=UserWarning)
                probe = create_model(tool_name, __config__=config, **{param_name: fields[param_name]})
                probe.model_json_schema(schema_generator=_ToolJsonSchema)
        except _SCHEMA_ERRORS:
            return param_name
    return param_names[0]  # pragma: no cover


def _check_defaults(tool_name: str, input_schema: dict[str, Any], has_default: Mapping[str, bool]) -> None:
    """Refuse any default value that Pydantic dropped or that cannot be encoded as strict JSON."""
    props: dict[str, Any] = input_schema.get("properties", {})
    for param_name, defaulted in has_default.items():
        if not defaulted:
            continue
        prop = props.get(param_name, {})
        if "default" not in prop:
            msg = f"tool {tool_name!r}: default for parameter {param_name!r} cannot be written as JSON"
            raise TypeError(msg)
        try:
            _compact_json(prop["default"])
        except (TypeError, ValueError) as exc:
            msg = f"tool {tool_name!r}: default for parameter {param_name!r} cannot be written as JSON: {exc}"
            raise TypeError(msg) from exc


def _build_output_schema(tool_name: str, hints: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return the JSON schema for the return annotation, or ``None`` if absent or inexpressible.

    An expressible one is refused where a model in it writes bytes as text, or as base64 twice.
    """
    if "return" not in hints:
        return None
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=_DEFAULT_WARNING_RE, category=UserWarning)
            adapter = TypeAdapter(hints["return"])
            schema = adapter.json_schema(schema_generator=_ToolJsonSchema)
        _compact_json(schema)
    except _SCHEMA_ERRORS:
        return None
    _refuse_wrong_bytes(tool_name, adapter.core_schema, "ser_json_bytes")
    return schema


class _BytesPlace(NamedTuple):
    """The model and the field a walk of a core schema stands in, and whether bytes there are base64."""

    model: type
    field: str
    is_base64: bool


def _refuse_wrong_bytes(
    tool_name: str, schema: Any, setting: _BytesSetting, *, arguments: type[BaseModel] | None = None
) -> None:
    """Refuse a tool that would read or write bytes as text, or as base64 twice, where its schema names base64.

    The tool's own config, which *arguments* runs under, has bytes as base64. A Pydantic model runs under its
    own config alone, whose default is text: base64 sent to it would arrive undecoded, and bytes that are no
    UTF-8 could not be written. A type that decodes base64 itself is right there and wrong under the other.
    """
    place = _wrong_bytes_place(schema, setting, None)
    if place is None:
        return
    model, reads = place.model.__name__, setting == "val_json_bytes"
    if place.is_base64:
        where = (
            f"parameter {place.field!r}" if place.model is arguments else f"field {place.field!r} of model {model!r}"
        )
        done, again = ("decoded from", "decodes") if reads else ("encoded to", "encodes")
        there = "read from base64 there" if reads else "written as base64 there"
        msg = (
            f"tool {tool_name!r}: {where} would be {done} base64 twice: bytes are {there} already, "
            f"and a type such as Base64Bytes {again} them again; use bytes"
        )
    else:
        msg = (
            f"tool {tool_name!r}: model {model!r} {'reads' if reads else 'writes'} its bytes field {place.field!r} "
            f"as text, not as the base64 its schema names; set {setting}='base64' in the model's config"
        )
    raise TypeError(msg)


def _wrong_bytes_place(node: Any, setting: _BytesSetting, place: _BytesPlace | None) -> _BytesPlace | None:
    """Return the first place under core schema *node* where bytes are text, or base64 twice, or ``None``.

    *place* is where *node* stands, ``None`` outside every class. A core schema is a finite tree in which a
    model that holds itself is a reference, so the walk ends.
    """
    children: list[tuple[str | None, Any]]
    if isinstance(node, (list, tuple)):
        children = [(None, child) for child in node]
    elif isinstance(node, dict) and isinstance(node.get("type"), str):
        if _is_bytes_coder(node.get("function" if setting == "val_json_bytes" else "serialization")):
            return place if place is not None and place.is_base64 else None
        if setting == "ser_json_bytes" and _is_written_by_its_own_code(node):
            return None
        place = _bytes_place_of(node, setting, place)
        if node["type"] == "bytes":
            return None if place is None or place.is_base64 else place
        unread = _NOT_WRITTEN if setting == "ser_json_bytes" else _NOT_READ
        children = [(None, child) for key, child in node.items() if key not in unread]
    elif isinstance(node, dict):  # a map of names to schemas; a name may be any schema's own key
        children = list(node.items())
    else:
        return None
    for name, child in children:
        is_field = isinstance(child, dict) and child.get("type") in ("model-field", "typed-dict-field")
        at = place._replace(field=name) if is_field and name is not None and place is not None else place
        if (found := _wrong_bytes_place(child, setting, at)) is not None:
            return found
    return None


def _bytes_place_of(node: dict[str, Any], setting: _BytesSetting, place: _BytesPlace | None) -> _BytesPlace | None:
    """Return the place of what core schema *node* holds: a class with a config of its own, a field, or *place*.

    A return is written from its value. A ``TypedDict`` is a ``dict`` there and has no config, and a plain
    dataclass outside every model is written by the call's own conversion, which has bytes as base64.
    """
    kind = node["type"]
    if (
        kind == "model"
        or (kind == "dataclass" and (place is not None or is_pydantic_dataclass(node["cls"])))
        or (kind == "typed-dict" and setting == "val_json_bytes")
    ):
        field = "root" if node.get("root_model") else "__pydantic_extra__"
        return _BytesPlace(node["cls"], field, node.get("config", {}).get(setting) == "base64")
    if place is not None and kind in ("dataclass-field", "computed-field"):
        return place._replace(field=node["name"] if kind == "dataclass-field" else node["property_name"])
    return place


def _is_bytes_coder(step: Any) -> bool:
    """Whether *step*, a core schema's function or serializer, is Pydantic's ``Base64Bytes`` coder or one like it."""
    return isinstance(step, dict) and isinstance(getattr(step.get("function"), "__self__", None), EncodedBytes)


def _is_written_by_its_own_code(node: Mapping[str, Any]) -> bool:
    """Whether core schema *node* is written by a serializer of its author's, or is left out of what is written."""
    serializer = node.get("serialization")
    has_own = isinstance(serializer, dict) and serializer.get("type") == "function-plain"
    return has_own or bool(node.get("serialization_exclude"))


@functools.cache
def _native_shell_sets() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Frozen sets of the shell's builtins, reserved words, and library programs from the extension."""
    native = extension()
    return (
        frozenset(native.SHELL_BUILTINS),
        frozenset(native.SHELL_KEYWORDS),
        frozenset(native.SHELL_PROGRAMS),
    )


def _shell_clash(name: str) -> str | None:
    """Return why *name* clashes with a live shell command table, or ``None`` if clear."""
    builtins, keywords, library = _native_shell_sets()
    if name in builtins:
        return "a bash builtin"
    if name in keywords:
        return "a shell reserved word"
    if name in library:
        return "a library shell program"
    if name in PROGRAMS:
        return "a host shell program"
    if name in SPELLINGS:
        return "a shell short spelling"
    if name in REFUSED_PROGRAMS:
        return "a refused shell program"
    return None


def _compact_json(value: Any) -> str:
    """Serialize *value* as strict compact JSON with sorted keys on one line."""
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _type_word(prop: Mapping[str, Any]) -> str:
    """One-word type summary for an argument row: ``type``, ``t1|t2`` for ``anyOf`` of types, else ``json``."""
    prop_type = prop.get("type")
    if isinstance(prop_type, str):
        return prop_type
    any_of = prop.get("anyOf")
    if (
        isinstance(any_of, list)
        and any_of
        and all(isinstance(member, dict) and isinstance(member.get("type"), str) for member in any_of)
    ):
        return "|".join(member["type"] for member in any_of)
    return "json"


def _one_line(text: str) -> str:
    """Fold *text* to one line: each line is stripped, blank lines dropped, the rest joined by one space."""
    return " ".join(line.strip() for line in text.splitlines() if line.strip())


def _render_manual(
    doc: str | None,
    param_names: tuple[str, ...],
    input_schema: Mapping[str, Any],
    output_schema: Mapping[str, Any] | None,
    has_default: Mapping[str, bool],
    binding: BindingTable,
) -> str:
    """Render the UTF-8 manual text ending with one newline and no trailing line spaces.

    An argument's description is folded to one line, so every argument is one row and no line
    of a description can begin a block of the manual.
    """
    blocks: list[str] = []
    cleaned = inspect.cleandoc(doc) if doc else ""
    if cleaned:
        blocks.append(cleaned)

    usage_lines = [binding.usage_line]
    fillable = any(row.required and row.stdin_kind is not None for row in binding.properties.values())
    if binding.stdin_property is None and fillable:
        usage_lines.append(INPUT_HINT_LINE)
    blocks.append("\n".join(usage_lines))

    props: Mapping[str, Any] = input_schema.get("properties", {})
    if param_names:
        cells: list[tuple[str, str, str, str]] = []
        for param_name in param_names:
            prop = props.get(param_name, {})
            pb = binding.properties[param_name]
            if pb.display_option is not None:
                if pb.spec.kind == "boolean" and pb.display_negation is not None:
                    spelling = f"{pb.display_option}, {pb.display_negation}"
                else:
                    spelling = pb.display_option
            else:
                spelling = param_name
            word = _type_word(prop)
            status = f"default {_compact_json(prop['default'])}" if has_default[param_name] else "required"
            if pb.json_only:
                status = f"{status} (by --json only)"
            if param_name == binding.stdin_property:
                status = f"{status} (takes connected input)"
            raw_desc = prop.get("description")
            desc = _one_line(raw_desc) if isinstance(raw_desc, str) else ""
            cells.append((spelling, word, status, desc))
        w1 = max(len(c[0]) for c in cells)
        w2 = max(len(c[1]) for c in cells)
        lines = [
            f"  {c1:<{w1}}  {c2:<{w2}}  {c3}  {c4}" if c4 else f"  {c1:<{w1}}  {c2:<{w2}}  {c3}"
            for c1, c2, c3, c4 in cells
        ]
        blocks.append("Arguments:\n" + "\n".join(lines))

    blocks.append("Input schema:\n" + _compact_json(input_schema))
    if output_schema is not None:
        blocks.append("Output schema:\n" + _compact_json(output_schema))
    return "\n\n".join(blocks) + "\n"
