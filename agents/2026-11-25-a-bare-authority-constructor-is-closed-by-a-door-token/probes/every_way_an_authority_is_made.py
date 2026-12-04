"""Every way an Authority is made, run against a changed copy of ``vfs/authority.py``.

Usage, from the repository root: ``uv run --no-project --python <3.11|3.12|3.13|3.14> python
agents/<this work directory>/probes/every_way_an_authority_is_made.py src/vfs/authority.py``. The door token of
decisions 1 to 4 is applied to a copy by ``door_token_applied.py``. Each line printed is one construction path and
what it gave: ``REFUSED <exception>`` or ``BUILT <provenance> type=<name> isinstance=<bool>``.
"""

from __future__ import annotations

import copy
import copyreg
import dataclasses
import pickle
import sys

from door_token_applied import applied, load

m = load(applied(sys.argv[1]), "authority_with_the_door_token")

Authority, Principal, Narrowing = m.Authority, m.Principal, m.Narrowing
ALICE = Principal("alice")
BOB = Principal("bob")
BOT = Principal("bot", kind="service", scopes=frozenset({"read"}))


def show(label: str, build: object) -> None:
    try:
        made = build()  # type: ignore[operator]
    except Exception as exc:  # noqa: BLE001
        names = all(door in str(exc) for door in m._DOORS)
        print(f"{label:58} REFUSED {type(exc).__name__} names_every_door={names}")
        return
    print(f"{label:58} BUILT {made.provenance} type={type(made).__name__} isinstance={isinstance(made, Authority)}")


print(f"python {sys.version.split()[0]}")
print("fields", [f.name for f in dataclasses.fields(Authority)], "slots", Authority.__slots__)
print("repr has door:", "door" in repr(Authority.system()), "| class attribute Authority.door =", Authority.door)

show("bare keywords, provenance=edge", lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge"))
show("bare positional", lambda: Authority(frozenset({ALICE}), ALICE, "edge"))
show("bare door=None", lambda: Authority(subjects=frozenset({ALICE}), actor=ALICE, provenance="edge", door=None))
show("bare door=object()", lambda: Authority(frozenset({ALICE}), ALICE, "edge", door=object()))
show("sixth positional argument", lambda: Authority(frozenset({ALICE}), ALICE, "edge", Narrowing.NONE, None, m._DOOR))
show("bare illegal shape (user actor, system provenance)", lambda: Authority(frozenset({ALICE}), ALICE, "system"))
show("dataclasses.replace with a change", lambda: dataclasses.replace(Authority.of(ALICE), provenance="edge"))
show("dataclasses.replace with no change", lambda: dataclasses.replace(Authority.of(ALICE)))
if sys.version_info >= (3, 13):
    show("copy.replace", lambda: copy.replace(Authority.of(ALICE), provenance="edge"))
show("type(a)(...)", lambda: type(Authority.of(ALICE))(frozenset({ALICE}), ALICE, "edge"))
show("imported _DOOR (decision 7, deliberate)", lambda: Authority(frozenset({ALICE}), ALICE, "edge", door=m._DOOR))
show(
    "dataclasses.replace with imported _DOOR",
    lambda: dataclasses.replace(Authority.of(ALICE), provenance="edge", door=m._DOOR),
)


def new_and_setattr() -> Authority:
    forged = object.__new__(Authority)
    for name, value in (
        ("subjects", frozenset({ALICE})),
        ("actor", ALICE),
        ("provenance", "edge"),
        ("narrowing", Narrowing.NONE),
        ("source_identity", None),
    ):
        object.__setattr__(forged, name, value)
    return forged


show("object.__new__ + object.__setattr__ (decision 7)", new_and_setattr)


class Forge:
    """Pickles as an Authority whose state says ``edge``: the bytes a hand could write."""

    def __reduce__(self):  # noqa: ANN204
        return (copyreg.__newobj__, (Authority,), (frozenset({ALICE}), ALICE, "edge", Narrowing.NONE, None))


def hand_written_pickle() -> Authority:
    return pickle.loads(pickle.dumps(Forge(), protocol=1))


show("hand-written pickle bytes (decision 7)", hand_written_pickle)
show(
    "Authority.__setstate__ on a fresh object",
    lambda: (lambda a: (a.__setstate__((frozenset({ALICE}), ALICE, "edge", Narrowing.NONE, None)), a)[1])(
        object.__new__(Authority)
    ),
)


class OverridingSubclass(Authority):
    __slots__ = ()

    def __post_init__(self, door: object = None) -> None:
        pass


show(
    "subclass overriding __post_init__ (not named by decision 7)",
    lambda: OverridingSubclass(frozenset({ALICE}), ALICE, "edge"),
)


@dataclasses.dataclass(frozen=True, slots=True)
class DataclassSubclass(Authority):
    def __post_init__(self, door: object = None) -> None:
        pass


show("dataclass subclass overriding __post_init__", lambda: DataclassSubclass(frozenset({ALICE}), ALICE, "edge"))
sub = OverridingSubclass(frozenset({ALICE}), ALICE, "edge")
print(f"{'  subclass instance == Authority.of(alice):':58} {sub == Authority.of(ALICE)}; is_system={sub.is_system}")
show("subclass of a subclass, plain dataclasses.replace", lambda: dataclasses.replace(sub, provenance="edge"))

doors = [
    Authority.of(ALICE),
    Authority.on_behalf_of({ALICE}, actor=ALICE),
    Authority.system(),
    Authority.anonymous(),
    Authority.on_behalf_of({ALICE, BOB}, actor=BOT, source_identity="issuer|alice"),
]
trips = bad = 0
for original in doors:
    copies = [copy.copy(original), copy.deepcopy(original)]
    copies += [pickle.loads(pickle.dumps(original, protocol=p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)]
    for made in copies:
        trips += 1
        if not (made == original and hash(made) == hash(original) and type(made) is Authority):
            bad += 1
print(f"copy/deepcopy/pickle 0..{pickle.HIGHEST_PROTOCOL}: {trips} round trips, {bad} unequal")
cached = copy.deepcopy({"k": doors[4]})
print("deepcopy inside a container keeps it equal:", cached["k"] == doors[4])
