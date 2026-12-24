"""Tests for ``@tool``, :class:`Tool`, registration on file systems, schemas, and manuals."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import functools
import inspect
import json
import logging
import pathlib
import threading
import warnings
from collections.abc import Callable  # noqa: TC003 - evaluated at runtime by get_type_hints
from dataclasses import dataclass
from typing import Annotated, Any, Literal, NamedTuple

import pytest
from pydantic import (
    Base64Bytes,
    Base64Str,
    Base64UrlBytes,
    Base64UrlStr,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    computed_field,
    field_serializer,
)
from pydantic.dataclasses import dataclass as pydantic_dataclass
from typing_extensions import TypedDict

from vfs import (
    AsyncToolContext,
    AsyncVirtualFileSystem,
    Authority,
    Principal,
    Tool,
    ToolContext,
    ToolError,
    VirtualFileSystem,
    tool,
)
from vfs import offload as offload_module
from vfs.deadline import Deadline
from vfs.models import Entry, Version
from vfs.native import extension
from vfs.offload import (
    PlaceBorrow,
    ToolPlaces,
    _wake_tool_waiter,
    forwarded_tool_place,
    held_tool_place,
    run_in_tool_thread,
)
from vfs.paths import MAX_SEGMENT_LENGTH, Path
from vfs.programs.store import PROGRAM_WORDS
from vfs.shell.manuals import SPELLINGS
from vfs.shell.programs import PROGRAMS
from vfs.shell.unavailable import REFUSED_PROGRAMS, UNKNOWN_PROGRAMS
from vfs.tools import shipped_words

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


# ---------------------------------------------------------------------------
# Module-level fixtures (including postponed forward references)
# ---------------------------------------------------------------------------


@tool
def _forward_ref_tool(target: _DefinedLater) -> _DefinedLater:
    """Resolve a type declared later in the module."""
    return target


class _DefinedLater(BaseModel):
    label: str


class _OpaqueType:
    """A custom class Pydantic cannot turn into a JSON schema."""


class _Target(BaseModel):
    """Where a report is published."""

    site: str
    draft: bool = False


@tool
def _publish_probe(
    title: str,
    target: _Target,
    body: bytes,
    tags: list[str],
    level: Literal["low", "high"] = "low",
    retries: Annotated[int, Field(ge=0, le=5, description="How many times to try again.")] = 2,
    note: str | None = None,
) -> dict[str, int]:
    """Publish a report.

    The report is rendered and sent to the target. A second
    paragraph is kept as written.
    """
    return {"sent": 1}


def _unresolved_two_fn(first: Any, second: Any) -> int:
    """Two unresolved parameter hints."""
    return 0


_unresolved_two_fn.__annotations__ = {"first": "MissingFirst", "second": "MissingSecond", "return": "int"}
_unresolved_two = tool(name="_unresolved_two")(_unresolved_two_fn)


def _unresolved_return_fn(text: str) -> Any:
    """Unresolved return annotation."""
    return text


_unresolved_return_fn.__annotations__ = {"text": "str", "return": "MissingReturn"}
_unresolved_return = tool(name="_unresolved_return")(_unresolved_return_fn)


@tool
def _opaque_param(item: _OpaqueType) -> int:
    """A parameter type Pydantic cannot express."""
    return 1


@tool
def _opaque_second(good: str, item: _OpaqueType) -> int:
    """A valid first parameter followed by one Pydantic cannot express."""
    return len(good)


@tool
def _opaque_return(text: str) -> _OpaqueType:
    """A return type Pydantic cannot express."""
    return _OpaqueType()


_UNSERIALIZABLE_DEFAULT = object()


@tool
def _bad_default_object(at: Any = _UNSERIALIZABLE_DEFAULT) -> int:
    """A default Pydantic cannot serialize to JSON."""
    return 1


@tool
def _bad_default_inf(limit: float = float("inf")) -> int:
    """A non-finite float default is not valid JSON."""
    return 1


@tool
def _bad_default_nan(limit: float = float("nan")) -> int:
    """NaN is not valid JSON."""
    return 1


@tool
def _shadow_params(schema: str, json: int, copy: bool, validate: str) -> str:
    """Parameter names that shadow BaseModel attributes."""
    return schema


# ---------------------------------------------------------------------------
# Registration, lifecycle, and descriptor rules
# ---------------------------------------------------------------------------


async def test_decorator_descriptor_explicit_add_tool_and_sync_async_parity() -> None:
    """Mutant: auto-register on @tool, accept tools= in __init__, or diverge sync/async."""
    calls = 0

    @tool
    def beta(text: str) -> int:
        nonlocal calls
        calls += 1
        return len(text)

    @tool(name="alpha")
    async def something_else(x: int) -> int:
        nonlocal calls
        calls += 1
        return x + 1

    assert isinstance(beta, Tool)
    assert isinstance(something_else, Tool)
    assert beta.name == "beta"
    assert something_else.name == "alpha"
    assert calls == 0

    # Direct calls invoke the wrapped function as before.
    assert beta("hello") == 5
    assert await something_else(4) == 5
    assert calls == 2

    # Constructor refuses tools= with TypeError.
    with pytest.raises(TypeError):
        AsyncVirtualFileSystem(tools=[beta])  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        VirtualFileSystem(tools=[beta])  # type: ignore[call-arg]

    # Decorating publishes nothing to any file system until add_tool is called.
    afs = AsyncVirtualFileSystem()
    assert afs.tools() == ()
    assert (await afs.ls("/bin", authority=SYSTEM)).paths == tuple(Path(f"/bin/{word}") for word in shipped_words())

    afs.add_tool(beta)
    afs.add_tool(something_else)
    assert [t.name for t in afs.tools()] == ["alpha", "beta"]
    assert afs.tools() == (something_else, beta)
    await afs.close()


def test_sync_virtual_file_system_tool_registration_closed_and_session() -> None:
    """Mutant: diverge VirtualFileSystem tool methods from AsyncVirtualFileSystem or expose on Session."""

    @tool
    def beta(text: str) -> int:
        return len(text)

    @tool(name="alpha")
    async def something_else(x: int) -> int:
        return x + 1

    vfs = VirtualFileSystem()
    assert vfs.tools() == ()
    assert vfs.ls("/bin", authority=SYSTEM).paths == tuple(Path(f"/bin/{word}") for word in shipped_words())
    vfs.add_tool(beta)
    vfs.add_tool(something_else)
    assert [t.name for t in vfs.tools()] == ["alpha", "beta"]

    sync_session = vfs.session("s2", principal="ann")
    for attr in ("add_tool", "remove_tool", "tools"):
        assert not hasattr(sync_session, attr)

    vfs.close()
    with pytest.raises(ValueError, match="closed"):
        vfs.add_tool(beta)
    with pytest.raises(RuntimeError, match="closed"):
        vfs.remove_tool("alpha")


def test_decorator_refusals_raise_at_decoration() -> None:
    """Mutant: defer signature checks to add_tool or admit forbidden callables/params."""
    with pytest.raises(TypeError):

        @tool
        def gen(x: int) -> Any:
            yield x

    with pytest.raises(TypeError):

        @tool
        async def agen(x: int) -> Any:
            yield x

    with pytest.raises(TypeError):

        @tool
        def posonly(x: int, /) -> int:
            return x

    with pytest.raises(TypeError):

        @tool
        def varargs(*args: int) -> int:
            return len(args)

    with pytest.raises(TypeError):

        @tool
        def varkw(**kwargs: int) -> int:
            return len(kwargs)

    with pytest.raises(TypeError):

        @tool
        def unannotated(x) -> int:  # type: ignore[no-untyped-def]
            return 0

    for bad_param in ("_private", "model_config", "model_fields", "model_extra"):
        ns: dict[str, Any] = {}
        exec(f"def fn({bad_param}: str) -> str:\n    return {bad_param}\n", ns)
        with pytest.raises(TypeError):
            tool(ns["fn"])

    # Invalid names raise ValueError; non-string names raise TypeError.
    bad_name_val: Any = 123
    with pytest.raises(TypeError):
        tool(name=bad_name_val)

    for bad_name in ("", "1bad", "-bad", "bad name", "bad/name", "café", "a" * (MAX_SEGMENT_LENGTH + 1)):
        with pytest.raises(ValueError):

            @tool(name=bad_name)
            def _valid(x: int) -> int:
                return x

    # Boundary: 255-byte ASCII name is accepted.
    max_name = "a" * MAX_SEGMENT_LENGTH

    def _typed(x: str) -> str:
        return x

    longest = tool(name=max_name)(_typed)
    assert longest.name == max_name

    # Non-callable, C builtin, class, partial, and callable object without name= are refused.
    not_callable: Any = "not callable"
    with pytest.raises(TypeError):
        tool(not_callable)

    with pytest.raises(TypeError):
        tool(name="length")(len)

    class _NotATool:
        def __init__(self, x: int) -> None:
            self.x = x

    with pytest.raises(TypeError):
        tool(_NotATool)

    def _base(a: int, b: int) -> int:
        return a + b

    with pytest.raises(TypeError):
        tool(name="part")(functools.partial(_base, 1))

    class _CallableObj:
        """Compute length of text."""

        def __call__(self, text: str) -> int:
            return len(text)

    with pytest.raises(TypeError):
        tool(_CallableObj())


async def test_callable_objects_sync_and_async_install_from_dunder_call() -> None:
    """Mutant: inspect the object or class docstring instead of type(obj).__call__, or drop async detection."""

    class _SyncCounter:
        """Internal host class docstring that must never appear in the manual."""

        def __init__(self, offset: int) -> None:
            self.offset = offset

        def __call__(self, text: str) -> int:
            """Count characters."""
            return len(text) + self.offset

    class _AsyncEcho:
        """Internal async host class docstring."""

        async def __call__(self, text: str) -> str:
            return text

    @dataclass
    class _DataclassCallable:
        api_key_slot: str

        def __call__(self, query: str) -> str:
            return query

    class _BoundHost:
        def __init__(self, prefix: str) -> None:
            self.prefix = prefix

        def tag(self, text: str) -> str:
            """Prefix text with the host tag."""
            return f"{self.prefix}{text}"

    sync_tool = tool(name="char_count")(_SyncCounter(10))
    async_tool = tool(name="echo_obj")(_AsyncEcho())
    dc_tool = tool(name="dc_search")(_DataclassCallable(api_key_slot="secret"))
    bound_tool = tool(_BoundHost("ok:").tag)
    assert sync_tool.is_async is False
    assert async_tool.is_async is True
    assert dc_tool.is_async is False
    assert bound_tool.is_async is False
    assert sync_tool("abc") == 13
    assert await async_tool("hi") == "hi"
    assert bound_tool("hi") == "ok:hi"

    fs = AsyncVirtualFileSystem()
    fs.add_tool(sync_tool)
    fs.add_tool(async_tool)
    fs.add_tool(dc_tool)
    fs.add_tool(bound_tool)
    manual = (await fs.read("/bin/char_count", authority=SYSTEM)).one().content
    assert manual is not None
    assert "Count characters." in manual
    assert "Internal host class" not in manual
    assert "self" not in manual
    assert '"properties":{"text":{"type":"string"}}' in manual
    echo_manual = (await fs.read("/bin/echo_obj", authority=SYSTEM)).one().content
    assert echo_manual is not None and echo_manual.startswith("Usage: echo_obj <text> [options]\n")
    dc_manual = (await fs.read("/bin/dc_search", authority=SYSTEM)).one().content
    assert dc_manual is not None and "api_key_slot" not in dc_manual
    assert dc_manual.startswith("Usage: dc_search <query> [options]\n")
    bound_manual = (await fs.read("/bin/tag", authority=SYSTEM)).one().content
    assert bound_manual is not None and "Prefix text with the host tag." in bound_manual
    bad_stdin: Any = 123
    with pytest.raises(TypeError, match="stdin"):
        Tool(name="bad_stdin", function=lambda x: x, is_async=False, stdin=bad_stdin)
    await fs.close()


async def test_direct_tool_invariants_self_hint_unwrap_and_no_future_annotations() -> None:
    """Mutant: bypass invariants via direct Tool(...), blame return on self hint, or fail to unwrap __wrapped__."""

    def good(x: str) -> str:
        return x

    async def good_async(x: str) -> str:
        return x

    def unannotated(x) -> int:  # type: ignore[no-untyped-def]
        return 0

    bad_name: Any = 123
    bad_async: Any = "no"
    with pytest.raises(TypeError):
        Tool(name=bad_name, function=good, is_async=False)
    with pytest.raises(TypeError):
        Tool(name="ok", function=good, is_async=bad_async)
    for bad in ("../etc/passwd", "a/b", ""):
        with pytest.raises(ValueError):
            Tool(name=bad, function=good, is_async=False)
    with pytest.raises(TypeError):
        Tool(name="unann", function=unannotated, is_async=False)
    with pytest.raises(ValueError, match="is_async"):
        Tool(name="mismatch", function=good_async, is_async=False)

    # Annotated self on a callable object that cannot be resolved in module globals does not break or blame return.
    class _SelfHintObj:
        def __call__(self: Any, text: str) -> int:
            return len(text)

    _SelfHintObj.__call__.__annotations__ = {"self": "MissingSelfType", "text": "str", "return": "int"}
    fs = AsyncVirtualFileSystem()
    fs.add_tool(tool(name="self_hint")(_SelfHintObj()))
    assert (await fs.read("/bin/self_hint", authority=SYSTEM)).success

    # Cross-namespace @functools.wraps unwraps __wrapped__ so the truly failing parameter is named.
    mod_ns: dict[str, Any] = {}
    exec(
        "from __future__ import annotations\n"
        "class AType:\n"
        "    pass\n"
        "def inner(x: AType, y: MissingY) -> int:\n"
        "    return 0\n",
        mod_ns,
    )
    inner = mod_ns["inner"]

    @functools.wraps(inner)
    def wrapped(x: Any, y: Any) -> int:
        return inner(x, y)

    with pytest.raises(TypeError) as exc_wrap:
        fs.add_tool(tool(name="cross_wrap")(wrapped))
    assert "'y'" in str(exc_wrap.value)

    # Wrapper setting __wrapped__ without copying __annotations__ falls back without KeyError.
    def bare_wrap(x: int) -> int:
        return x

    bare_ref: Any = bare_wrap
    bare_ref.__annotations__ = {}
    bare_ref.__wrapped__ = inner
    with pytest.raises(TypeError) as exc_bare:
        fs.add_tool(tool(name="bare_wrap")(bare_wrap))
    assert "'y'" in str(exc_bare.value)

    # Without `from __future__ import annotations`, forward refs work under PEP 649 (Python 3.14+) too.
    pep_ns: dict[str, Any] = {"tool": tool}
    exec(
        "@tool\ndef lazy_ref(item: 'LaterInt') -> int:\n    return 1\nLaterInt = int\n",
        pep_ns,
    )
    fs.add_tool(pep_ns["lazy_ref"])
    assert (await fs.read("/bin/lazy_ref", authority=SYSTEM)).success

    # remove_tool refuses non-string arguments with TypeError.
    bad_remove: Any = tool(good)
    with pytest.raises(TypeError):
        await fs.remove_tool(bad_remove)
    await fs.close()


async def test_install_time_hint_and_schema_resolution_and_refusals() -> None:
    """Mutant: resolve hints at decoration, mask failing param name, or fail on opaque return."""
    fs = AsyncVirtualFileSystem()

    # Forward ref declared after @tool installs cleanly.
    fs.add_tool(_forward_ref_tool)
    assert [t.name for t in fs.tools()] == ["_forward_ref_tool"]

    # First of two unresolved hints is named beside the tool name.
    with pytest.raises(TypeError) as exc_two:
        fs.add_tool(_unresolved_two)
    assert "_unresolved_two" in str(exc_two.value)
    assert "first" in str(exc_two.value)

    # Unresolved return annotation names the tool and "the return annotation".
    with pytest.raises(TypeError) as exc_ret:
        fs.add_tool(_unresolved_return)
    assert "_unresolved_return" in str(exc_ret.value)
    assert "the return annotation" in str(exc_ret.value)

    # Unexpressible parameter type names the tool and the first failing parameter.
    with pytest.raises(TypeError) as exc_opaque:
        fs.add_tool(_opaque_param)
    assert "_opaque_param" in str(exc_opaque.value)
    assert "item" in str(exc_opaque.value)

    with pytest.raises(TypeError) as exc_opaque2:
        fs.add_tool(_opaque_second)
    assert "_opaque_second" in str(exc_opaque2.value)
    assert "item" in str(exc_opaque2.value)

    # Unexpressible return type installs cleanly with no Output schema block.
    fs.add_tool(_opaque_return)
    manual = (await fs.read("/bin/_opaque_return", authority=SYSTEM)).one().content
    assert manual is not None
    assert "Output schema:" not in manual

    # Non-JSON defaults (object(), inf, nan) raise TypeError naming tool and parameter, with no warnings.
    for bad_tool, param in ((_bad_default_object, "at"), (_bad_default_inf, "limit"), (_bad_default_nan, "limit")):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with pytest.raises(TypeError) as exc_def:
                fs.add_tool(bad_tool)
        assert bad_tool.name in str(exc_def.value)
        assert param in str(exc_def.value)
        assert caught == []

    # S-L3: Field(alias=...) whose schema key differs from parameter name raises TypeError (not KeyError).
    @tool
    def _aliased(x: Annotated[str, Field(alias="y")]) -> str:
        return x

    with pytest.raises(TypeError, match="x"):
        fs.add_tool(_aliased)

    # Failed add_tool calls leave tools() unchanged.
    assert [t.name for t in fs.tools()] == ["_forward_ref_tool", "_opaque_return"]
    await fs.close()


class _Dangling(BaseModel):
    """A model that names a type defined nowhere."""

    later: _DefinedNowhere  # noqa: F821  # ty: ignore[unresolved-reference]


class _RawDefault(BaseModel):
    """A model with a default that no JSON schema can hold."""

    blob: Any = _UNSERIALIZABLE_DEFAULT


@tool
def _dangling_param(good: int, bad: _Dangling) -> int:
    """A parameter whose model is not complete."""
    return good


@tool
def _dangling_return() -> _Dangling:
    """A return whose model is not complete."""
    raise NotImplementedError


@tool
def _raw_default_return() -> _RawDefault:
    """A return whose schema leaves a default out."""
    return _RawDefault()


def _signature_only(fn: Callable[..., Any]) -> Callable[..., Any]:
    """A decorator that copies a function's signature and not its annotations."""

    def call(*args: Any, **kwargs: Any) -> Any:
        return fn(*args, **kwargs)

    call.__signature__ = inspect.signature(fn)  # ty: ignore[missing-attribute]
    return call


async def test_a_refusal_at_install_names_the_parameter_and_the_cause() -> None:
    """Mutant: leak Pydantic's or a dict's own error, or call a default factory a default no JSON can hold."""
    made: Any = Field(default_factory=list)

    @tool
    def factory(hosts: list[str] = made) -> int:
        return len(hosts)

    def _signed(text: str, limit: int) -> str:
        return text

    signed = tool(name="signed")(_signature_only(_signed))
    fs = AsyncVirtualFileSystem()
    for bad, message in (
        (factory, "tool 'factory': parameter 'hosts' uses default_factory, which a tool does not take; "),
        (_dangling_param, "tool '_dangling_param': Pydantic cannot build a schema for parameter 'bad': "),
        (signed, "tool 'signed': parameter 'text' is in the signature but has no annotation on the function itself"),
    ):
        with pytest.raises(TypeError) as refused:
            fs.add_tool(bad)
        assert str(refused.value).startswith(message)
    assert fs.tools() == ()

    # A return Pydantic cannot express, or can only express in part, installs with no warning and no error.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        fs.add_tool(_dangling_return)
        fs.add_tool(_raw_default_return)
    manual = (await fs.read("/bin/_dangling_return", authority=SYSTEM)).one().content
    assert manual is not None and "Output schema:" not in manual
    manual = (await fs.read("/bin/_raw_default_return", authority=SYSTEM)).one().content
    assert manual is not None and "Output schema:" in manual
    await fs.close()


_BASE64: ConfigDict = ConfigDict(val_json_bytes="base64", ser_json_bytes="base64")


class _BareBlob(BaseModel):
    """A model whose own config reads and writes its bytes as text."""

    size: int = 0
    data: bytes


class _Blob(_BareBlob):
    """The same model with bytes as base64."""

    model_config = _BASE64


class _Holder(BaseModel):
    """A model whose config is lawful, about a model whose config is not."""

    model_config = _BASE64
    own: bytes = b""
    inner: _BareBlob


class _Tree(BaseModel):
    """A model that holds itself."""

    kids: list[_Tree] = []
    leaf: bytes = b""


class _BareRoot(RootModel[bytes]):
    """A model that is one value."""


class _BareExtras(BaseModel):
    """A model that takes any other key as bytes."""

    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, bytes]  # ty: ignore[incompatible-mutable-override]


class _SchemaWords(BaseModel):
    """Fields named as the keys of Pydantic's own schemas."""

    type: int = 0
    default: _BareBlob
    metadata: int = 0


class _Plain(TypedDict):
    data: bytes


class _OwnConfig(TypedDict):
    __pydantic_config__ = ConfigDict(extra="allow")  # ty: ignore[invalid-typed-dict-statement]
    data: bytes


class _BareAround(BaseModel):
    inner: _Plain


class _Pair(NamedTuple):
    name: str
    data: bytes


@dataclass
class _Record:
    """A plain dataclass, which has the tool's own config."""

    data: bytes


@dataclass
class _RecordOfBlob:
    inner: _BareBlob


@pydantic_dataclass
class _BareRecord:
    """Pydantic's dataclass, which has a config of its own."""

    data: bytes


class _Encoded(BaseModel):
    """Bytes that Pydantic's own encoder reads and writes, whatever the config."""

    encoded: Base64Bytes


class _SelfWritten(_Encoded):
    """Bytes that are never written, or written by the model's own code."""

    hidden: bytes = Field(default=b"\xff", exclude=True)
    counted: bytes = b"\xff"

    @field_serializer("counted")
    def _count(self, value: bytes) -> int:
        return len(value)


class _Computed(BaseModel):
    size: int = 0

    @computed_field
    @property
    def body(self) -> bytes:
        return b"\xff" * self.size


def _typed_tool(name: str, takes: Any, returns: Any) -> Tool:
    """A tool named *name* that returns its one argument, with live annotations."""

    def echo(x: Any) -> Any:
        return x

    echo.__annotations__ = {"x": takes, "return": returns}
    return tool(name=name)(echo)


@pytest.mark.parametrize(
    ("hint", "model", "field"),
    [
        pytest.param(_BareBlob, "_BareBlob", "data", id="itself"),
        pytest.param(list[_BareBlob], "_BareBlob", "data", id="list"),
        pytest.param(dict[str, tuple[int, _BareBlob]], "_BareBlob", "data", id="dict-of-tuple"),
        pytest.param(_BareBlob | None, "_BareBlob", "data", id="optional"),
        pytest.param(int | list[str] | _BareBlob, "_BareBlob", "data", id="union"),
        pytest.param(Annotated[_BareBlob, Field(description="A blob.")], "_BareBlob", "data", id="annotated"),
        pytest.param(_Holder, "_BareBlob", "data", id="in-a-lawful-model"),
        pytest.param(_RecordOfBlob, "_BareBlob", "data", id="in-a-dataclass"),
        pytest.param(_SchemaWords, "_BareBlob", "data", id="under-a-field-named-default"),
        pytest.param(_Tree, "_Tree", "leaf", id="recursive"),
        pytest.param(_BareRoot, "_BareRoot", "root", id="root-model"),
        pytest.param(_BareExtras, "_BareExtras", "__pydantic_extra__", id="extras"),
        pytest.param(_BareRecord, "_BareRecord", "data", id="pydantic-dataclass"),
        pytest.param(list[Entry], "Entry", "data", id="vfs-entry"),
        pytest.param(Version, "Version", "data", id="vfs-version"),
    ],
)
def test_a_model_whose_bytes_are_not_base64_is_refused(hint: Any, model: str, field: str) -> None:
    """Mutant: publish base64 for a model that reads and writes text, or miss it inside another type."""
    fs = AsyncVirtualFileSystem()
    for takes, returns, verb, setting in (
        (hint, int, "reads", "val_json_bytes"),
        (int, hint, "writes", "ser_json_bytes"),
    ):
        with pytest.raises(TypeError) as refused:
            fs.add_tool(_typed_tool("carry", takes, returns))
        assert str(refused.value) == (
            f"tool 'carry': model {model!r} {verb} its bytes field {field!r} as text, "
            f"not as the base64 its schema names; set {setting}='base64' in the model's config"
        )
    assert fs.tools() == ()


async def test_a_model_whose_bytes_are_base64_goes_in_and_out_whole() -> None:
    """Mutant: refuse a lawful model, a plain dataclass or bytes with a form of their own, or change a byte."""
    raw = b"\xff\x00\xfe"
    word = base64.urlsafe_b64encode(raw).decode("ascii")
    fs = AsyncVirtualFileSystem()
    for index, (hint, sent) in enumerate(
        (
            (_Blob, {"size": 1, "data": word}),
            (list[_Blob | None], [{"size": 1, "data": word}, None]),
            (_Record, {"data": word}),
            (_Plain, {"data": word}),
            (_Pair, ["n", word]),
        )
    ):
        fs.add_tool(_typed_tool(f"echo{index}", hint, hint))
        r = await fs.exec(f"/bin/echo{index}", arguments={"x": sent}, authority=ANN)
        assert (r.exit_code, r.stderr) == (0, ""), hint
        assert json.loads(r.stdout) == sent, hint

    # Bytes that Pydantic's own encoder reads and writes keep their form under any config.
    @tool
    def own_form(x: _Encoded) -> _SelfWritten:
        return _SelfWritten(encoded=base64.b64encode(x.encoded))

    fs.add_tool(own_form)
    standard = base64.b64encode(raw).decode("ascii")
    r = await fs.exec("/bin/own_form", arguments={"x": {"encoded": standard}}, authority=ANN)
    assert (r.exit_code, json.loads(r.stdout)) == (0, {"encoded": standard, "counted": 1})

    # A TypedDict with a config of its own is read by it; returned it is a dict, written as the call writes one.
    with pytest.raises(TypeError, match="model '_OwnConfig' reads its bytes field 'data' as text"):
        fs.add_tool(_typed_tool("configured", _OwnConfig, int))
    fs.add_tool(_typed_tool("made", _Plain, _OwnConfig))
    r = await fs.exec("/bin/made", arguments={"x": {"data": word}}, authority=ANN)
    assert (r.exit_code, json.loads(r.stdout)) == (0, {"data": word})
    # Inside a model a TypedDict is written under the model's config, so the model is the one named.
    with pytest.raises(TypeError, match="model '_BareAround' writes its bytes field 'data' as text"):
        fs.add_tool(_typed_tool("around", int, _BareAround))

    # A computed field is written and never read, so only a return is refused for it.
    fs.add_tool(_typed_tool("sized", _Computed, int))
    with pytest.raises(TypeError, match="model '_Computed' writes its bytes field 'body' as text"):
        fs.add_tool(_typed_tool("bodied", int, _Computed))
    await fs.close()


class _EncodedTwice(_Encoded):
    """Base64Bytes under a config that has bytes as base64 already."""

    model_config = _BASE64


@dataclass
class _EncodedRecord:
    """Base64Bytes in a plain dataclass, which has the tool's own config."""

    encoded: Base64Bytes


@pytest.mark.parametrize(
    ("hint", "place"),
    [
        pytest.param(Base64Bytes, "parameter 'x'", id="itself"),
        pytest.param(Base64UrlBytes, "parameter 'x'", id="url-safe"),
        pytest.param(dict[str, list[Base64Bytes]] | None, "parameter 'x'", id="in-containers"),
        pytest.param(_EncodedRecord, "field 'encoded' of model '_EncodedRecord'", id="in-a-dataclass"),
        pytest.param(list[_EncodedTwice], "field 'encoded' of model '_EncodedTwice'", id="in-a-base64-model"),
    ],
)
def test_bytes_that_would_be_decoded_twice_are_refused(hint: Any, place: str) -> None:
    """Mutant: install a type that decodes base64 where the config decodes it too, so the function gets no bytes."""
    fs = AsyncVirtualFileSystem()
    with pytest.raises(TypeError) as refused:
        fs.add_tool(_typed_tool("carry", hint, int))
    assert str(refused.value) == (
        f"tool 'carry': {place} would be decoded from base64 twice: bytes are read from base64 there already, "
        "and a type such as Base64Bytes decodes them again; use bytes"
    )
    assert fs.tools() == ()


async def test_base64_types_that_are_decoded_once_are_taken() -> None:
    """Mutant: refuse every type of Pydantic's that names base64, or let a return encode its bytes twice."""
    raw = b"\xff\x00\xfe\xfb"
    text = "hi\xe9?>~"
    seen: list[Any] = []

    def carry(x: Any) -> Any:
        seen.append(x)
        return x

    fs = AsyncVirtualFileSystem()
    encoded_text = base64.b64encode(text.encode()).decode("ascii")
    encoded_url_text = base64.urlsafe_b64encode(text.encode()).decode("ascii")
    encoded = {"encoded": base64.b64encode(raw).decode("ascii")}
    for name, hint, sent, value in (
        ("model", _Encoded, encoded, _Encoded.model_construct(encoded=raw)),
        ("text", Base64Str, encoded_text, text),
        ("url_text", Base64UrlStr, encoded_url_text, text),
    ):
        carry.__annotations__ = {"x": hint, "return": hint}
        fs.add_tool(tool(name=name)(carry))
        r = await fs.exec(f"/bin/{name}", arguments={"x": sent}, authority=ANN)
        assert (r.exit_code, seen.pop()) == (0, value), name
        assert r.stdout == text or json.loads(r.stdout) == sent, name

    # A plain dataclass is written by the call's own conversion, which writes bytes once whatever their type.
    fs.add_tool(_typed_tool("record", int, _EncodedRecord))
    with pytest.raises(TypeError) as refused:
        fs.add_tool(_typed_tool("twice", int, _EncodedTwice))
    assert str(refused.value) == (
        "tool 'twice': field 'encoded' of model '_EncodedTwice' would be encoded to base64 twice: bytes are written "
        "as base64 there already, and a type such as Base64Bytes encodes them again; use bytes"
    )
    await fs.close()


def test_name_table_clashes_read_from_live_shell_tables_and_hinted_names_allowed() -> None:
    """Mutant: hardcode reserved names or refuse hinted names like git."""
    native = extension()
    assert len(native.SHELL_BUILTINS) > 0
    assert len(native.SHELL_KEYWORDS) > 0
    assert len(native.SHELL_PROGRAMS) > 0

    clashing_tables: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("builtin", tuple(native.SHELL_BUILTINS)),
        ("keyword", tuple(native.SHELL_KEYWORDS)),
        ("library", tuple(native.SHELL_PROGRAMS)),
        ("host", tuple(PROGRAMS)),
        ("spelling", tuple(SPELLINGS)),
        ("refused", tuple(REFUSED_PROGRAMS)),
    )
    fs = AsyncVirtualFileSystem()
    # Every valid command-word name in every live shell table is refused.
    for label, names in clashing_tables:
        assert len(names) > 0, label
        for name in names:
            if not name[0].isalpha() and name[0] != "_":
                continue
            if not all(ch.isalnum() or ch in ("_", "-") for ch in name):
                continue

            @tool(name=name)
            def _fn(x: str) -> str:
                return x

            with pytest.raises(ValueError) as exc:
                fs.add_tool(_fn)
            assert name in str(exc.value), (label, name)

    # Explicitly pin trav and curl.
    def _plain(x: str) -> str:
        return x

    for pinned in ("trav", "curl"):
        with pytest.raises(ValueError, match=pinned):
            fs.add_tool(tool(name=pinned)(_plain))

    # Hinted names (e.g. git) are allowed.
    assert "git" in UNKNOWN_PROGRAMS

    @tool(name="git")
    def _git_tool(repo: str) -> str:
        """Inspect a repository."""
        return repo

    fs.add_tool(_git_tool)
    assert [t.name for t in fs.tools()] == ["git"]


def test_add_tool_refuses_every_wasiverse_word_with_nothing_downloaded() -> None:
    """Guards a name that an application may add on one machine and not on another."""

    def _plain(x: str) -> str:
        return x

    assert len(PROGRAM_WORDS) == 31
    for word in PROGRAM_WORDS:
        with pytest.raises(ValueError, match=f"cannot register tool '{word}': clashes with ") as refused:
            AsyncVirtualFileSystem().add_tool(tool(name=word)(_plain))
        # sed is the shell's own word as well, and that is asked first.
        assert str(refused.value).endswith("clashes with a wasiverse program") is (word != "sed")


async def test_registry_atomicity_threads_remove_independence_closed_and_sessions() -> None:
    """Mutant: mutate snapshot in place, share state across fs, or expose tools on sessions."""

    @tool
    def one(x: int) -> int:
        return x

    @tool
    def two(x: int) -> int:
        return x * 2

    fs1 = AsyncVirtualFileSystem()
    fs2 = AsyncVirtualFileSystem()
    fs1.add_tool(one)
    assert fs2.tools() == ()

    # Same Tool object added twice and another Tool with the same name both raise and leave tools() intact.
    with pytest.raises(ValueError, match="one"):
        fs1.add_tool(one)

    @tool(name="one")
    def duplicate(x: int) -> int:
        return x

    with pytest.raises(ValueError, match="one"):
        fs1.add_tool(duplicate)
    assert fs1.tools() == (one,)

    # remove_tool of absent name raises; removed name can be registered again.
    with pytest.raises(ValueError, match="missing"):
        await fs1.remove_tool("missing")
    await fs1.remove_tool("one")
    assert fs1.tools() == ()
    fs1.add_tool(duplicate)
    assert fs1.tools() == (duplicate,)

    # Two threads concurrently adding distinct tools leave both registered.
    barrier = threading.Barrier(2)

    @tool
    def thread_a(x: int) -> int:
        return x

    @tool
    def thread_b(x: int) -> int:
        return x

    errors: list[BaseException] = []

    def _worker(item: Tool) -> None:
        try:
            barrier.wait(timeout=5.0)
            fs2.add_tool(item)
        except BaseException as exc:
            errors.append(exc)

    t1 = threading.Thread(target=_worker, args=(thread_a,))
    t2 = threading.Thread(target=_worker, args=(thread_b,))
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)
    assert errors == []
    assert [t.name for t in fs2.tools()] == ["thread_a", "thread_b"]

    # Sessions have none of add_tool, remove_tool, tools.
    session = await fs1.session("s1", principal="ann")
    for attr in ("add_tool", "remove_tool", "tools"):
        assert not hasattr(session, attr)

    # Closed async fs refuses add_tool and remove_tool with ValueError.
    await fs1.close()
    await fs2.close()
    with pytest.raises(ValueError, match="closed"):
        fs1.add_tool(two)
    with pytest.raises(ValueError, match="closed"):
        await fs1.remove_tool("one")


def test_add_tool_refuses_non_tool_objects_including_langchain_shape() -> None:
    """Mutant: duck-type foreign tool objects in add_tool."""

    class _LangChainLike:
        name = "search_web"
        description = "Search the web."

        def __init__(self) -> None:
            self.args_schema = {"type": "object"}

        def run(self, query: str) -> str:
            return query

    def plain(x: str) -> str:
        return x

    fs = AsyncVirtualFileSystem()
    foreign_inputs: tuple[Any, ...] = (plain, _LangChainLike(), {"name": "x"}, "x", 42)
    for foreign in foreign_inputs:
        with pytest.raises(TypeError):
            fs.add_tool(foreign)
    assert fs.tools() == ()


async def test_shadowing_basemodel_param_names_keep_all_properties_with_zero_warnings() -> None:
    """Mutant: let Pydantic drop or warn on schema/json/copy/validate parameters."""
    fs = AsyncVirtualFileSystem()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fs.add_tool(_shadow_params)
    assert caught == []
    manual = (await fs.read("/bin/_shadow_params", authority=SYSTEM)).one().content
    assert manual is not None
    schema_line = manual.split("Input schema:\n", 1)[1].splitlines()[0]
    schema = json.loads(schema_line)
    assert set(schema["properties"]) == {"schema", "json", "copy", "validate"}
    assert schema["required"] == ["schema", "json", "copy", "validate"]
    await fs.close()


# ---------------------------------------------------------------------------
# Manual formatting and schema pinning
# ---------------------------------------------------------------------------


async def test_word_count_manual_matches_spec_byte_for_byte() -> None:
    """Mutant: alter spacing, title stripping, key order, or trailing newline in manual rendering."""

    @tool
    def word_count(text: str, unique: bool = False) -> int:
        """Count the words of a text."""
        return len(set(text.split()) if unique else text.split())

    expected = (
        "Count the words of a text.\n"
        "\n"
        "Usage: word_count <text> [options]\n"
        "Input: bound to the one required argument the words leave unset, "
        "where it is text, base64, an array or an object.\n"
        "\n"
        "Arguments:\n"
        "  --text                 string   required\n"
        "  --unique, --no-unique  boolean  default false\n"
        "\n"
        "Input schema:\n"
        '{"additionalProperties":false,"properties":{"text":{"type":"string"},'
        '"unique":{"default":false,"type":"boolean"}},"required":["text"],"type":"object"}\n'
        "\n"
        "Output schema:\n"
        '{"type":"integer"}\n'
    )
    fs = AsyncVirtualFileSystem()
    fs.add_tool(word_count)
    read = await fs.read("/bin/word_count", authority=SYSTEM)
    assert read.success
    row = read.one()
    assert row.content == expected
    assert row.size_bytes == len(expected.encode("utf-8"))
    await fs.close()


async def test_manual_rules_types_padding_titles_defaults_docstrings_bytes_and_no_return() -> None:
    """Mutant: break any manual formatting rule (column padding, type words, titles, defaults, trailing spaces)."""

    @tool
    def aligned(
        a: int | None,
        longer_name: _Target,
        mid: Annotated[str, Field(title="Body", description="The payload.  ")] = "hi",
        blank_desc: Annotated[str, Field(description="   ")] = "ok",
        where: pathlib.Path = pathlib.Path("/tmp/out"),
        pair: tuple[int, int] = (1, 2),
        blob: bytes = b"hi",
    ):
        return None

    fs = AsyncVirtualFileSystem()
    fs.add_tool(aligned)
    manual = (await fs.read("/bin/aligned", authority=SYSTEM)).one().content
    assert manual is not None

    # No docstring -> starts at Usage:
    assert manual.startswith("Usage: aligned <a> [options]\n")
    # No return annotation -> no Output schema block.
    assert "Output schema:" not in manual
    # No line ends with a space.
    for line in manual.splitlines():
        assert not line.endswith(" "), repr(line)

    arg_lines = manual.split("\n\nInput schema:\n", 1)[0].split("Arguments:\n", 1)[1].splitlines()
    assert arg_lines == [
        "  --a            integer|null  required",
        "  --longer-name  json          required",
        '  --mid          string        default "hi"  The payload.',
        '  --blank-desc   string        default "ok"',
        '  --where        string        default "/tmp/out"',
        "  --pair         array         default [1,2]",
        '  --blob         string        default "aGk="',
    ]

    schema_line = manual.split("Input schema:\n", 1)[1].splitlines()[0]
    schema = json.loads(schema_line)
    # Author's Field(title=...) is kept; generated object and field titles are absent.
    assert "title" not in schema
    assert schema["properties"]["mid"]["title"] == "Body"
    assert "title" not in schema["properties"]["a"]
    assert "title" not in schema["properties"]["where"]
    # bytes argument is published as base64 string.
    assert schema["properties"]["blob"]["type"] == "string"
    assert schema["properties"]["blob"]["contentEncoding"] == "base64"

    # Two-paragraph docstring is kept whole.
    fs.add_tool(_publish_probe)
    pub_manual = (await fs.read("/bin/_publish_probe", authority=SYSTEM)).one().content
    assert pub_manual is not None
    assert pub_manual.startswith(
        "Publish a report.\n\n"
        "The report is rendered and sent to the target. A second\n"
        "paragraph is kept as written.\n\n"
        "Usage: _publish_probe <title> <body> <tags>... [options]\n"
    )
    await fs.close()


async def test_a_manual_speaks_of_input_only_where_an_argument_can_take_it() -> None:
    """Mutant: print the Input: line for every tool, or for an optional argument no input is bound to."""

    @tool
    def ping() -> str:
        return "pong"

    @tool
    def add(a: int, b: int) -> int:
        return a + b

    @tool
    def pad(width: int, note: str = "") -> str:
        return note.ljust(width)

    @tool
    def repeat(times: int, body: str) -> str:
        return body * times

    fs = AsyncVirtualFileSystem()
    said: dict[str, tuple[bool, int]] = {}
    for made, words in ((ping, []), (add, ["1"]), (pad, ["1"]), (repeat, ["2"])):
        fs.add_tool(made)
        manual = (await fs.read(f"/bin/{made.name}", authority=SYSTEM)).one().content
        assert manual is not None
        run = await fs.exec(f"/bin/{made.name}", words, stdin=b"x", authority=ANN)
        said[made.name] = ("\nInput: " in manual, run.exit_code)
    assert said == {"ping": (False, 2), "add": (False, 2), "pad": (False, 2), "repeat": (True, 0)}
    await fs.close()


async def test_seven_argument_probe_schema_order_required_and_properties() -> None:
    """Mutant: reorder required fields, drop $defs/bounds/enum, or omit additionalProperties:false."""
    fs = AsyncVirtualFileSystem()
    fs.add_tool(_publish_probe)
    manual = (await fs.read("/bin/_publish_probe", authority=SYSTEM)).one().content
    assert manual is not None

    arg_block = manual.split("\n\nInput schema:\n", 1)[0].split("Arguments:\n", 1)[1]
    arg_names = [line.strip().split()[0] for line in arg_block.splitlines()]
    assert arg_names == ["--title", "--target", "--body", "--tags", "--level", "--retries", "--note"]

    input_line = manual.split("Input schema:\n", 1)[1].splitlines()[0]
    output_line = manual.split("Output schema:\n", 1)[1].splitlines()[0]
    schema = json.loads(input_line)
    assert schema["required"] == ["title", "target", "body", "tags"]
    assert schema["additionalProperties"] is False
    assert sorted(schema["$defs"]) == ["_Target"]
    assert schema["properties"]["body"] == {"contentEncoding": "base64", "type": "string"}
    assert schema["properties"]["tags"] == {"items": {"type": "string"}, "type": "array"}
    assert schema["properties"]["level"] == {"default": "low", "enum": ["low", "high"], "type": "string"}
    assert schema["properties"]["retries"] == {
        "default": 2,
        "description": "How many times to try again.",
        "maximum": 5,
        "minimum": 0,
        "type": "integer",
    }
    assert schema["properties"]["note"] == {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None}
    assert schema["properties"]["target"] == {"$ref": "#/$defs/_Target"}
    assert json.loads(output_line) == {"additionalProperties": {"type": "integer"}, "type": "object"}
    await fs.close()


def test_tool_deadline_validation_and_tool_error_export() -> None:
    """Mutant: accept non-positive, non-finite, or bool deadline on @tool or Tool(...)."""
    assert issubclass(ToolError, Exception)

    @tool(deadline=2)
    def int_deadline(x: str) -> str:
        return x

    @tool(deadline=0.25)
    def float_deadline(x: str) -> str:
        return x

    direct_int = Tool(name="direct_int", function=int_deadline.function, is_async=False, deadline=3)
    assert direct_int.deadline == 3.0 and isinstance(direct_int.deadline, float)
    assert int_deadline.deadline == 2.0 and isinstance(int_deadline.deadline, float)
    assert float_deadline.deadline == 0.25

    bad_deadlines: tuple[Any, ...] = (0, -1, -0.5, float("inf"), float("-inf"), float("nan"), True, False, "5", 10**400)
    for bad in bad_deadlines:
        with pytest.raises(ValueError):

            @tool(deadline=bad)
            def _fn(x: str) -> str:
                return x

        def _plain(x: str) -> str:
            return x

        with pytest.raises(ValueError):
            Tool(name="bad_dl", function=_plain, is_async=False, deadline=bad)


async def test_tool_places_and_run_in_tool_thread_edges(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mutant: leak places across loop close or wake/cancel races, ignore expired deadlines, or drop worker errors."""
    places = ToolPlaces(1)

    # Already-expired deadline while full returns False immediately without queuing.
    assert await places.acquire(Deadline.never())
    expired = Deadline(at=-1.0)
    assert await places.acquire(expired) is None
    assert places.waiting_count == 0

    # Waiter with unbounded Deadline.never() is woken by release() and takes the place.
    waiter_task = asyncio.create_task(places.acquire(Deadline.never()))
    await asyncio.sleep(0)
    assert places.waiting_count == 1
    places.release()
    assert await waiter_task is places
    assert places.held_count == 1 and places.waiting_count == 0

    # release() skips waiters whose loop is closed or future is already done, then wakes next live waiter
    # while keeping a second waiter on the same loop queued.
    closed_loop = asyncio.new_event_loop()
    dead_fut = closed_loop.create_future()
    closed_loop.close()
    running_loop = asyncio.get_running_loop()
    done_fut: asyncio.Future[None] = running_loop.create_future()
    done_fut.set_result(None)
    places._waiters.append(offload_module._ToolWaiter(closed_loop, dead_fut))
    places._waiters.append(offload_module._ToolWaiter(running_loop, done_fut))
    live_task1 = asyncio.create_task(places.acquire(Deadline.after(2.0)))
    live_task2 = asyncio.create_task(places.acquire(Deadline.after(2.0)))
    await asyncio.sleep(0)
    places.release()
    assert await live_task1 is places
    assert places.held_count == 1 and places.waiting_count == 1
    places.release()
    assert await live_task2 is places
    assert places.held_count == 1 and places.waiting_count == 0

    # Leaving when already passed over and waking a waiter that already left change nothing.
    ghost = offload_module._ToolWaiter(running_loop, running_loop.create_future())
    ghost.future.set_result(None)
    places._leave(ghost)
    _wake_tool_waiter(ghost.future)
    assert places.held_count == 1 and places.waiting_count == 0
    places.release()
    assert places.held_count == 0

    # C-H4 regression: waiter's loop closes after release() schedules wake -> zero permit leak, no RuntimeError.
    def _run_closed_waiter_loop() -> None:
        loop1 = asyncio.new_event_loop()
        task1 = loop1.create_task(places.acquire(Deadline.after(5.0)))
        loop1.run_until_complete(asyncio.sleep(0))
        assert places.waiting_count == 1
        places.release()
        # Close loop1 before _wake_tool_waiter executes on loop1!
        task1.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            loop1.run_until_complete(task1)
        loop1.close()

    assert await places.acquire(Deadline.never())
    await asyncio.to_thread(_run_closed_waiter_loop)
    assert places.held_count == 0
    assert await places.acquire(Deadline.after(1.0)) is places
    places.release()
    assert places.held_count == 0

    # run_in_tool_thread: unbounded deadline, synchronous exception propagation, post-acquire expiry, late exception.
    assert await run_in_tool_thread(places, lambda: 42, Deadline.never()) == 42

    def _boom() -> int:
        msg = "worker boom"
        raise ValueError(msg)

    with pytest.raises(ValueError, match="worker boom"):
        await run_in_tool_thread(places, _boom, Deadline.after(2.0))

    # Deadline expired right after acquire() releases the place and raises TimeoutError without starting thread.
    with pytest.raises(TimeoutError):
        await run_in_tool_thread(places, lambda: 1, Deadline(at=-1.0))
    assert places.held_count == 0

    # Late exception raised by a timed-out tool thread is dropped and logged at DEBUG.
    gate = threading.Event()
    finished = threading.Event()

    def _late_boom() -> int:
        gate.wait(timeout=2.0)
        try:
            msg = "late thread boom"
            raise RuntimeError(msg)
        finally:
            finished.set()

    with caplog.at_level(logging.DEBUG, logger="vfs.tools"):
        caplog.clear()
        with pytest.raises(TimeoutError):
            await run_in_tool_thread(places, _late_boom, Deadline.after(0.02), logger=logging.getLogger("vfs.tools"))
        gate.set()
        await asyncio.to_thread(finished.wait, 2.0)
        for _ in range(50):
            if any("late error" in rec.getMessage() for rec in caplog.records):
                break
            await asyncio.sleep(0.005)
        assert any("late error" in rec.getMessage() for rec in caplog.records)
        assert [rec.getMessage() for rec in caplog.records if rec.levelno > logging.DEBUG] == [
            "a tool thread outlived its call; its thread keeps one of the file system's places until it returns"
        ]

    # Late value dropped on a closed loop invokes on_drop cleanly.
    dropped_closed: list[str] = []
    closed_gate = threading.Event()
    closed_done = threading.Event()

    def _late_closed_val() -> str:
        closed_gate.wait(timeout=2.0)
        return "closed-drop"

    def _record_drop(val: str) -> None:
        dropped_closed.append(val)
        closed_done.set()

    def _run_tmp_loop_drop() -> None:
        tmp_loop = asyncio.new_event_loop()
        try:
            with pytest.raises(TimeoutError):
                tmp_loop.run_until_complete(
                    run_in_tool_thread(
                        places,
                        _late_closed_val,
                        Deadline.after(0.02),
                        logger=logging.getLogger("vfs.tools"),
                        on_drop=_record_drop,
                    )
                )
        finally:
            tmp_loop.close()

    await asyncio.to_thread(_run_tmp_loop_drop)
    closed_gate.set()
    await asyncio.to_thread(closed_done.wait, 2.0)
    assert dropped_closed == ["closed-drop"]


async def _wait_for_as_3_11_has_it(future: Any, timeout: float | None) -> Any:
    """``asyncio.wait_for`` of Python 3.11: a cancel that finds the wait already answered is dropped."""
    try:
        await asyncio.wait({future}, timeout=timeout)
    except asyncio.CancelledError:
        if not future.done():
            raise
    if not future.done():
        future.cancel()
        raise TimeoutError
    return future.result()


async def test_a_cancel_that_lands_with_a_place_or_an_answer_is_raised_on_every_python(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guards a cancelled caller that goes on, as Python 3.11 let one whose place or answer had just come."""
    monkeypatch.setattr(asyncio, "wait_for", _wait_for_as_3_11_has_it)
    places = ToolPlaces(1)

    # The place is handed over, and the cancel lands before the caller runs again.
    assert await places.acquire(Deadline.never()) is places
    waiting = asyncio.create_task(places.acquire(Deadline.after(3_600)))
    await asyncio.sleep(0)
    places.release()
    (handed,) = places._handed
    handed.future.add_done_callback(lambda _done: waiting.cancel())
    await asyncio.wait({waiting})
    assert waiting.cancelled()
    assert (places.held_count, places.waiting_count) == (0, 0)

    # The tool's answer arrives, and the cancel lands before the caller runs again: the answer is handed to on_drop.
    deliver = offload_module._deliver_tool_result
    dropped: list[str] = []

    def _deliver_then_cancel(*delivery: Any) -> None:
        deliver(*delivery)
        calling.cancel()

    monkeypatch.setattr(offload_module, "_deliver_tool_result", _deliver_then_cancel)
    for deadline in (Deadline.after(3_600), Deadline.never()):
        dropped.clear()
        calling = asyncio.create_task(run_in_tool_thread(places, lambda: "late", deadline, on_drop=dropped.append))
        await asyncio.wait({calling})
        assert calling.cancelled()
        assert dropped == ["late"]
    assert places.held_count == 0


async def test_a_given_back_place_goes_to_the_longest_waiter_and_a_leaver_passes_it_on() -> None:
    """Mutant: let a newcomer take a place a waiter is owed, requeue a woken waiter, or strand a handed place."""
    places = ToolPlaces(1)
    order: list[str] = []

    async def _wait(name: str, deadline: Deadline) -> None:
        if await places.acquire(deadline):
            order.append(name)

    async def _settle() -> None:
        for _ in range(5):
            await asyncio.sleep(0)

    # Each round gives the place back and a newcomer arrives in the same tick: the place goes in arrival order.
    assert await places.acquire(Deadline.never())
    waiters = [
        asyncio.create_task(_wait("W1", Deadline.never())),
        asyncio.create_task(_wait("W2", Deadline.after(5.0))),
    ]
    await _settle()
    newcomers = []
    for round_no in range(50):
        places.release()
        newcomers.append(asyncio.create_task(_wait(f"N{round_no}", Deadline.after(5.0))))
        await _settle()
    assert order == ["W1", "W2", *(f"N{n}" for n in range(48))]
    assert places.held_count == 1 and places.waiting_count == 2
    places.release()
    places.release()
    places.release()
    await asyncio.gather(*waiters, *newcomers)
    assert places.held_count == 0 and places.waiting_count == 0

    # A waiter handed the place but cancelled before it runs passes it on to the next waiter in line.
    order.clear()
    assert await places.acquire(Deadline.never())
    first = asyncio.create_task(_wait("first", Deadline.after(5.0)))
    second = asyncio.create_task(_wait("second", Deadline.never()))
    await _settle()
    places.release()
    first.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await first
    await second
    assert order == ["second"] and places.held_count == 1 and places.waiting_count == 0

    # A waiter cancelled while queued leaves the queue; one whose deadline passes answers False and leaves it too.
    unbounded = asyncio.create_task(_wait("unbounded", Deadline.never()))
    last = asyncio.create_task(_wait("last", Deadline.never()))
    bounded = asyncio.create_task(_wait("bounded", Deadline.after(0.05)))
    await _settle()
    unbounded.cancel()
    places.release()
    with contextlib.suppress(asyncio.CancelledError):
        await unbounded
    await last
    assert order == ["second", "last"] and places.held_count == 1
    late = asyncio.create_task(_wait("late", Deadline.after(0.05)))
    await bounded
    assert await places.acquire(Deadline.after(0.01)) is None
    await late
    assert order == ["second", "last"] and places.held_count == 1 and places.waiting_count == 0

    # A place handed to a waiter whose loop then closes before it runs is taken back by the next caller.
    def _strand_on_a_closed_loop() -> asyncio.Task[Any]:
        other = asyncio.new_event_loop()
        stranded = other.create_task(places.acquire(Deadline.never()))
        other.run_until_complete(asyncio.sleep(0))
        places.release()
        other.close()
        return stranded

    stranded = await asyncio.to_thread(_strand_on_a_closed_loop)
    assert places.held_count == 1 and places.waiting_count == 0
    assert await places.acquire(Deadline.after(1.0)) is places
    places.release()
    assert places.held_count == 0
    # The stranded waiter's coroutine closed afterwards gives back nothing a second time.
    coro = stranded.get_coro()
    assert coro is not None
    coro.close()
    assert places.held_count == 0 and places.waiting_count == 0


async def test_a_lent_place_goes_back_once_and_a_hop_lends_only_while_live() -> None:
    """Mutant: give a lent place back while it is borrowed, give it back twice, or let a revoked hop lend it."""
    places = ToolPlaces(2)

    # An owner that finishes while its slot is lent keeps the place held until the borrower releases it.
    # An unrelated held place makes a second give-back visible, since the count never drops below zero.
    assert await places.acquire(Deadline.after(1.0))
    lease = PlaceBorrow(places)
    assert lease.try_acquire()
    assert await run_in_tool_thread(places, lambda: "owner", Deadline.after(2.0), lends=lease) == "owner"
    assert places.held_count == 2
    assert not lease.try_acquire()
    lease.release()
    assert places.held_count == 1
    lease.release()
    assert places.held_count == 1
    places.release()
    assert places.held_count == 0
    places = ToolPlaces(1)

    # An owner whose slot is not lent gives the place back as it finishes.
    idle = PlaceBorrow(places)
    assert await run_in_tool_thread(places, lambda: "idle", Deadline.after(2.0), lends=idle) == "idle"
    assert places.held_count == 0 and not idle.try_acquire()

    # A hop lends its parent's slot one borrower at a time, never while the parent is lent elsewhere.
    parent = PlaceBorrow(places)
    hop = PlaceBorrow(places, parent=parent)
    assert hop.try_acquire() and not hop.try_acquire() and not parent.try_acquire()
    hop.release()
    assert parent.try_acquire() and not hop.try_acquire()
    parent.release()
    hop.revoke()
    assert not hop.try_acquire() and parent.try_acquire()
    parent.release()

    # Through the context: a hop is bound only over an existing lease, and nested runs borrow through it.
    with forwarded_tool_place(places) as none_hop:
        assert none_hop is None
    assert await places.acquire(Deadline.after(1.0))
    with held_tool_place(places) as owner, forwarded_tool_place(places) as bound:
        assert bound is not None and bound.parent is owner
        assert await run_in_tool_thread(places, lambda: "nested", Deadline.after(2.0)) == "nested"
        assert places.held_count == 1
        bound.revoke()
        with pytest.raises(TimeoutError):
            await run_in_tool_thread(places, lambda: "late", Deadline.after(0.05))
    places.release()
    assert places.held_count == 0


async def _lent(places: ToolPlaces) -> PlaceBorrow:
    """A lease on the one place of *places*, which it lends to a call that is running."""
    assert await places.acquire(Deadline.never()) is places
    lease = PlaceBorrow(places)
    assert lease.try_acquire()
    return lease


async def _queued(places: ToolPlaces, lease: PlaceBorrow | None, deadline: Deadline | None = None) -> asyncio.Task[Any]:
    """A call that waits for a place, in the queue before this returns."""
    before = places.waiting_count
    waiting = asyncio.create_task(places.acquire(deadline or Deadline.never(), lease))
    await asyncio.sleep(0)
    assert places.waiting_count == before + 1
    return waiting


async def test_a_call_beneath_a_lent_place_takes_that_place_or_a_shared_one_whichever_comes_first() -> None:
    """Mutant: wait for one of the two alone, take both, or let a sibling that came later go first."""
    places = ToolPlaces(1)
    lease = await _lent(places)
    first, stranger, second = [await _queued(places, each) for each in (lease, None, PlaceBorrow(places, lease))]

    # The lent place goes to the calls beneath the lease in the order they came, and never to a stranger.
    lease.release()
    assert await first is lease
    lease.release()
    assert await second is lease and not stranger.done()
    lease.release()
    assert places.waiting_count == places.held_count == 1 and lease.try_acquire()

    # A shared place goes to the longest waiter of all, and one that waits beneath the lease may be that.
    third = await _queued(places, lease)
    places.release()
    assert await stranger is places
    places.release()
    assert await third is places
    lease.release()
    assert not lease.waiters and places.waiting_count == 0
    places.release()
    assert places.held_count == 0


async def test_a_lent_place_is_handed_to_no_call_whose_lease_has_ended() -> None:
    """Mutant: hand the place to a task an ``async`` body left behind, or lose that task's turn for a shared one."""
    places = ToolPlaces(1)
    lease = await _lent(places)
    hop = PlaceBorrow(places, lease)
    left, beneath, stranger = [await _queued(places, each) for each in (hop, lease, None)]
    hop.revoke()
    lease.release()
    assert await beneath is lease and not left.done()

    # The owner ends while its place is lent: the place goes back once, to the longest waiter of all.
    lease.retire(places.release)
    assert places.held_count == 1 and not left.done()
    lease.release()
    assert await left is places and not stranger.done()
    assert not PlaceBorrow(places, lease).try_acquire(), "a hop above an owner that ended lends nothing"
    places.release()
    assert await stranger is places
    places.release()
    assert places.held_count == 0


async def test_a_call_that_gives_up_beneath_a_lent_place_passes_on_what_it_was_handed() -> None:
    """Mutant: a waiter that leaves stays in one of its two queues, or keeps the lent place it never used."""
    places = ToolPlaces(1)
    lease = await _lent(places)
    assert await places.acquire(Deadline.after(0.01), lease) is None
    assert not lease.waiters and places.waiting_count == 0

    # Handed the lent place and cancelled before it ran, the first passes the place to the second.
    first, second = await _queued(places, lease), await _queued(places, lease)
    lease.release()
    first.cancel()
    assert await second is lease
    with pytest.raises(asyncio.CancelledError):
        await first
    lease.release()

    def _strand_beneath_the_lease() -> asyncio.Task[Any]:
        other = asyncio.new_event_loop()
        stranded = other.create_task(places.acquire(Deadline.never(), lease))
        other.run_until_complete(asyncio.sleep(0))
        lease.release()
        other.close()
        return stranded

    # Handed to a waiter whose loop then closes before it runs, the lent place goes back to the lease, once.
    assert lease.try_acquire()
    stranded = await asyncio.to_thread(_strand_beneath_the_lease)
    assert not lease.try_acquire()
    assert await places.acquire(Deadline.after(0.01)) is None
    assert lease.try_acquire()
    coro = stranded.get_coro()
    assert coro is not None
    coro.close()
    assert not lease.try_acquire()
    lease.release()
    places.release()
    assert places.held_count == 0


async def test_context_parameter_positions_exclusion_and_refusals() -> None:
    """Mutant: expose context param in schema/manual/options or miss install-time refusals."""

    # Found at first, middle, and last positions under three names; excluded from schema, manual, and options.
    @tool
    def ctx_first(vfs_ctx: ToolContext, a: str, b: int = 1) -> str:
        """First position context."""
        return f"{a}:{b}:{vfs_ctx.cwd}"

    @tool
    async def ctx_mid(a: str, caller: AsyncToolContext, b: int = 2) -> str:
        """Middle position context."""
        return f"{a}:{b}:{caller.cwd}"

    @tool
    def ctx_last(a: str, b: int = 3, *, env_ctx: Annotated[ToolContext, "note"]) -> str:
        """Last position Annotated context."""
        return f"{a}:{b}:{env_ctx.cwd}"

    @tool
    def ctx_only(only_ctx: ToolContext) -> str:
        """Only a context parameter."""
        return str(only_ctx.cwd)

    fs = AsyncVirtualFileSystem()
    for t in (ctx_first, ctx_mid, ctx_last, ctx_only):
        fs.add_tool(t)

    for name, ctx_name in (
        ("ctx_first", "vfs_ctx"),
        ("ctx_mid", "caller"),
        ("ctx_last", "env_ctx"),
        ("ctx_only", "only_ctx"),
    ):
        compiled = fs._catalogue.tool(name)
        assert compiled.context_param == ctx_name
        assert ctx_name not in compiled.input_schema.get("properties", {})
        assert ctx_name not in compiled.binding.properties
        assert ctx_name not in compiled.manual
        assert f"--{ctx_name.replace('_', '-')}" not in compiled.manual

        # Passing the context parameter name in arguments= or as a word option is refused as unknown.
        bad_args = {"a": "x", ctx_name: "bad"} if name != "ctx_only" else {ctx_name: "bad"}
        r_obj = await fs.exec(f"/bin/{name}", arguments=bad_args, authority=SYSTEM)
        assert not r_obj.success and r_obj.exit_code == 2 and "extra_forbidden" in r_obj.stderr
        r_word = await fs.exec(f"/bin/{name}", [f"--{ctx_name}", "bad"], authority=SYSTEM)
        assert not r_word.success and r_word.exit_code == 2 and "unknown option" in r_word.stderr

    # Decision 2 refusals raised at installation (add_tool), naming tool, param(s), and right type.
    @tool
    def two_ctx(first_c: ToolContext, second_c: ToolContext) -> str:
        return f"{first_c.cwd}{second_c.cwd}"

    with pytest.raises(TypeError) as exc_two:
        fs.add_tool(two_ctx)
    assert "two_ctx" in str(exc_two.value) and "first_c" in str(exc_two.value) and "second_c" in str(exc_two.value)

    @tool
    def opt_ctx(c: ToolContext | None) -> str:
        return str(c)

    with pytest.raises(TypeError) as exc_opt:
        fs.add_tool(opt_ctx)
    assert "opt_ctx" in str(exc_opt.value) and "c" in str(exc_opt.value)

    @tool
    async def opt_async_ctx(ac: AsyncToolContext | None) -> str:
        return str(ac)

    with pytest.raises(TypeError) as exc_opt_a:
        fs.add_tool(opt_async_ctx)
    assert "opt_async_ctx" in str(exc_opt_a.value) and "ac" in str(exc_opt_a.value)

    default_val: Any = None

    @tool
    def default_ctx(c: ToolContext = default_val) -> str:
        return str(c)

    with pytest.raises(TypeError) as exc_def:
        fs.add_tool(default_ctx)
    assert "default_ctx" in str(exc_def.value) and "c" in str(exc_def.value)

    @tool
    def plain_wants_async(bad_c: AsyncToolContext) -> str:
        return str(bad_c.cwd)

    with pytest.raises(TypeError) as exc_pa:
        fs.add_tool(plain_wants_async)
    msg_pa = str(exc_pa.value)
    assert "plain_wants_async" in msg_pa and "bad_c" in msg_pa and "ToolContext" in msg_pa

    @tool
    async def async_wants_plain(bad_c: ToolContext) -> str:
        return str(bad_c.cwd)

    with pytest.raises(TypeError) as exc_ap:
        fs.add_tool(async_wants_plain)
    msg_ap = str(exc_ap.value)
    assert "async_wants_plain" in msg_ap and "bad_c" in msg_ap and "AsyncToolContext" in msg_ap

    class _AsyncCallableWrong:
        async def __call__(self, bad_c: ToolContext) -> str:
            return str(bad_c.cwd)

    with pytest.raises(TypeError) as exc_obj_ap:
        fs.add_tool(tool(name="async_obj_wrong")(_AsyncCallableWrong()))
    msg_obj_ap = str(exc_obj_ap.value)
    assert "async_obj_wrong" in msg_obj_ap and "bad_c" in msg_obj_ap and "AsyncToolContext" in msg_obj_ap

    class _SyncCallableWrong:
        def __call__(self, bad_c: AsyncToolContext) -> str:
            return str(bad_c.cwd)

    with pytest.raises(TypeError) as exc_obj_pa:
        fs.add_tool(tool(name="sync_obj_wrong")(_SyncCallableWrong()))
    msg_obj_pa = str(exc_obj_pa.value)
    assert "sync_obj_wrong" in msg_obj_pa and "bad_c" in msg_obj_pa and "ToolContext" in msg_obj_pa

    # Context inside a container or non-optional union is refused at install time naming tool and parameter.
    @tool
    def list_ctx(items: list[ToolContext]) -> int:
        return len(items)

    with pytest.raises(TypeError) as exc_list:
        fs.add_tool(list_ctx)
    assert "list_ctx" in str(exc_list.value) and "items" in str(exc_list.value)

    @tool
    def cb_ctx(cb: Callable[[ToolContext], str]) -> str:
        return str(cb)

    with pytest.raises(TypeError) as exc_cb:
        fs.add_tool(cb_ctx)
    assert "cb_ctx" in str(exc_cb.value) and "cb" in str(exc_cb.value)

    @tool
    def union_ctx(mixed: ToolContext | str) -> str:
        return str(mixed)

    with pytest.raises(TypeError) as exc_union:
        fs.add_tool(union_ctx)
    assert "union_ctx" in str(exc_union.value) and "mixed" in str(exc_union.value)

    @tool
    def both_ctx_union(both: ToolContext | AsyncToolContext) -> str:
        return str(both)

    with pytest.raises(TypeError) as exc_both:
        fs.add_tool(both_ctx_union)
    assert "both_ctx_union" in str(exc_both.value) and "both" in str(exc_both.value)

    # A subclass of ToolContext / AsyncToolContext is NOT a context type.
    ns_sub: dict[str, Any] = {"tool": tool, "ToolContext": ToolContext}
    exec(
        "class _SubCtx(ToolContext):\n    pass\n@tool\ndef sub_ctx_tool(sub: _SubCtx) -> str:\n    return str(sub)\n",
        ns_sub,
    )
    with pytest.raises(TypeError) as exc_sub:
        fs.add_tool(ns_sub["sub_ctx_tool"])
    assert "sub_ctx_tool" in str(exc_sub.value) and "sub" in str(exc_sub.value)
    assert "Pydantic" in str(exc_sub.value)

    # stdin= naming the context parameter is refused at installation with TypeError.
    @tool(stdin="c")
    def stdin_is_ctx(c: ToolContext) -> str:
        return str(c.cwd)

    with pytest.raises(TypeError) as exc_stdin:
        fs.add_tool(stdin_is_ctx)
    assert "stdin_is_ctx" in str(exc_stdin.value) and "c" in str(exc_stdin.value)

    # Postponed evaluation (from __future__ import annotations): resolves at install time;
    # TYPE_CHECKING-only import fails hint resolution at install time naming tool and param.
    ns_postponed: dict[str, Any] = {"tool": tool, "ToolContext": ToolContext}
    exec(
        "from __future__ import annotations\n@tool\ndef postponed_ok(c: ToolContext, x: int) -> int:\n    return x\n",
        ns_postponed,
    )
    fs.add_tool(ns_postponed["postponed_ok"])
    assert fs._catalogue.tool("postponed_ok").context_param == "c"

    ns_tc: dict[str, Any] = {"tool": tool}
    exec(
        "from __future__ import annotations\n"
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from vfs import AsyncToolContext\n"
        "@tool\n"
        "async def tc_only(hidden_ctx: AsyncToolContext) -> str:\n"
        "    return 'x'\n",
        ns_tc,
    )
    with pytest.raises(TypeError) as exc_tc:
        fs.add_tool(ns_tc["tc_only"])
    assert "tc_only" in str(exc_tc.value) and "hidden_ctx" in str(exc_tc.value)

    await fs.close()
