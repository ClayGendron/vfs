"""The second read's attack on decision 15: every way a class, a mock or a copy is made against the amended module.

Usage, from the repository root: ``uv run --no-project --python <3.11|3.12|3.13> python
agents/<this work directory>/probes/the_subclass_hook_against_every_way_a_class_is_made.py src/vfs/authority.py``.
The module is built as the amended spec says: decisions 1 to 4 by ``door_token_applied.py``, then an empty
``_REBUILD_DOORS``, a docstring-bearing ``__init_subclass__`` (decision 15) and a class docstring line. Each case
prints REFUSED, DEFINED or what it returned. A case marked EDGE built an object that is ``isinstance(..., Authority)``
with ``provenance == "edge"``.
"""

from __future__ import annotations

import abc
import copy
import dataclasses
import pickle
import sys
import types
import typing
from unittest import mock

from door_token_applied import applied, load

HOOK_ANCHOR = "    def __post_init__(self, door: object) -> None:\n"
HOOK = (
    "    def __init_subclass__(cls, **kwargs: object) -> None:\n"
    '        """Refuse every subclass with ``TypeError`` naming the doors."""\n'
    "        msg = f\"Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}\"\n"
    "        raise TypeError(msg)\n\n"
)
TUPLE_ANCHOR = '"Authority.anonymous")\n'


def build() -> str:
    text = applied(sys.argv[1])
    text = text.replace(HOOK_ANCHOR, HOOK + HOOK_ANCHOR)
    return text.replace(TUPLE_ANCHOR, TUPLE_ANCHOR + "_REBUILD_DOORS: Final[tuple[str, ...]] = ()\n")


m = load(build(), "amended_authority")
A, P = m.Authority, m.Principal
alice = P("alice")


def edge_post_init(self: object, door: object = None) -> None:
    return None


class Unchained:
    """A mixin whose ``__init_subclass__`` does not call ``super()``, as a registry mixin often is written."""

    __slots__ = ()
    registry: typing.ClassVar[list[type]] = []

    def __init_subclass__(cls, **kwargs: object) -> None:
        Unchained.registry.append(cls)


class Meta(type):
    pass


def case(label: str, make: typing.Callable[[], object]) -> None:
    try:
        made = make()
    except TypeError as exc:
        print(f"{label:58} REFUSED names_every_door={all(d in str(exc) for d in m._DOORS)}")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"{label:58} {type(exc).__name__}: {str(exc)[:70]}")
        return
    if isinstance(made, type):
        try:
            inst = made(frozenset({alice}), alice, "edge")
            tag = "EDGE" if isinstance(inst, A) and inst.provenance == "edge" else "built"
            print(f"{label:58} DEFINED, instance {tag}")
        except TypeError as exc:
            print(f"{label:58} DEFINED, instance refused: {str(exc)[:50]}")
        return
    print(f"{label:58} {made!r}"[:150])


print(f"python {sys.version.split()[0]}")
print("-- class creation")
case("class statement, __post_init__ overridden", lambda: type("Sub", (A,), {"__slots__": (), "__post_init__": edge_post_init}))
case("@dataclass(frozen, slots) subclass", lambda: dataclasses.dataclass(frozen=True, slots=True)(type("Sub", (A,), {})))
case("types.new_class", lambda: types.new_class("Sub", (A,), {}, lambda ns: ns.update({"__slots__": ()})))
case("custom metaclass", lambda: Meta("Sub", (A,), {"__slots__": (), "__post_init__": edge_post_init}))
case("abc.ABC mixin first", lambda: type("Sub", (abc.ABC, A), {"__slots__": (), "__post_init__": edge_post_init}))
case(
    "mixin whose __init_subclass__ skips super(), listed first",
    lambda: type("Sub", (Unchained, A), {"__slots__": (), "__post_init__": edge_post_init}),
)
case(
    "same mixin listed after Authority",
    lambda: type("Sub", (A, Unchained), {"__slots__": (), "__post_init__": edge_post_init}),
)


def bases_swap() -> type:
    class Look:
        __slots__ = ("subjects", "actor", "provenance", "narrowing", "source_identity")

    class Sub(Look):
        __slots__ = ()

        def __post_init__(self, door: object = None) -> None:
            return None

    Sub.__bases__ = (A,)
    return Sub


case("__bases__ reassigned after definition", bases_swap)


def class_swap() -> object:
    class Look:
        __slots__ = ("subjects", "actor", "provenance", "narrowing", "source_identity")

    obj = Look()
    obj.__class__ = A
    return "EDGE-able: __class__ assignment accepted" if isinstance(obj, A) else obj


case("__class__ reassigned on a lookalike instance", class_swap)
print("-- Authority itself and its doors")
print(f"{'hook in vars(Authority)':58} {'__init_subclass__' in vars(A)}; bases {A.__bases__}")
doors = [A.of(alice), A.on_behalf_of({alice, P("bob")}, actor=P("bot", kind="service"), source_identity="x"), A.system(), A.anonymous()]
print(f"{'doors build':58} {len(doors)}")
trips = sum(
    1
    for v in doors
    for x in [copy.copy(v), copy.deepcopy(v), copy.deepcopy([v])[0]]
    + [pickle.loads(pickle.dumps(v, p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)]
    if x == v and hash(x) == hash(v) and type(x) is A
)
print(f"{'equal round trips (copy, deepcopy, in a list, pickle 0..N)':58} {trips} of {len(doors) * (pickle.HIGHEST_PROTOCOL + 4)}")
print(f"{'pickle of the class by reference':58} {pickle.loads(pickle.dumps(A)) is A}")
case("dataclasses.replace", lambda: dataclasses.replace(doors[0]))
if sys.version_info >= (3, 13):
    case("copy.replace", lambda: copy.replace(doors[0]))
case("dataclasses.asdict", lambda: sorted(dataclasses.asdict(doors[0])))
print("-- typing and aliasing")
case("typing.get_type_hints(Authority)", lambda: sorted(typing.get_type_hints(A)))
case("typing.get_type_hints(Authority.__init__)", lambda: sorted(typing.get_type_hints(A.__init__)))
case("generic aliases", lambda: (list[A], type[A], A | None, typing.Optional[A], typing.Annotated[A, "x"]))
print("-- unittest.mock")
for label, make in (
    ("Mock(spec=Authority)", lambda: mock.Mock(spec=A)),
    ("MagicMock(spec_set=Authority)", lambda: mock.MagicMock(spec_set=A)),
    ("create_autospec(Authority)", lambda: mock.create_autospec(A)),
    ("create_autospec(Authority, instance=True)", lambda: mock.create_autospec(A, instance=True)),
):
    try:
        made = make()
        print(f"{label:58} made; isinstance(.., Authority)={isinstance(made, A)}")
    except Exception as exc:  # noqa: BLE001
        print(f"{label:58} {type(exc).__name__}: {str(exc)[:70]}")
with mock.patch.object(A, "of", autospec=True) as patched:
    A.of(alice)
    label = 'patch.object(Authority, "of", autospec=True)'
    print(f"{label:58} called={patched.call_count}")
try:
    import pydantic
except ImportError:
    print("-- pydantic not installed")
else:
    print(f"-- pydantic {pydantic.VERSION}")

    class Holder(pydantic.BaseModel):
        model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)
        authority: A

    case("BaseModel field typed Authority, given an instance", lambda: Holder(authority=doors[0]).authority == doors[0])
    case(
        "BaseModel field typed Authority, given a dict with edge",
        lambda: Holder.model_validate({"authority": {"subjects": [alice], "actor": alice, "provenance": "edge"}}),
    )
    case("TypeAdapter(Authority) schema", lambda: pydantic.TypeAdapter(A).validate_python(doors[0]) == doors[0])
    case(
        "TypeAdapter(Authority).validate_python(dict with edge)",
        lambda: pydantic.TypeAdapter(A).validate_python({"subjects": [alice], "actor": alice, "provenance": "edge"}),
    )
