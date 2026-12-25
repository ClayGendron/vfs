"""A prototype of the field and of the printing function, held beside the live types.

The prototype is a principal with a fourth field left out of comparison. The probe answers what a set of two
spellings of one person keeps, what the live keys of a caller are computed from, what a pickle made before the field
restores to, and what the function prints for each case the decisions name.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from vfs.authority import Authority, Principal, owner_key
from vfs.storage.request_keys import request_id_of


@dataclass(frozen=True, slots=True)
class Named:
    sub: str
    kind: str = "user"
    scopes: frozenset[str] = field(default_factory=frozenset)
    name: str | None = field(default=None, compare=False)


def printed_name(principal: Named | str, among: Iterable[Named]) -> str:
    named = [p for p in among if p.name is not None]
    sub = str.__str__(principal if isinstance(principal, str) else principal.sub)
    own = None if isinstance(principal, str) else principal.name
    held = {own} if own is not None else {p.name for p in named if p.sub == sub}
    if len(held) != 1:
        return sub
    (name,) = held
    if name == sub:
        return sub
    folded = name.casefold()
    others = [p for p in among if p.sub != sub]
    shared = any(folded in (p.sub.casefold(), (p.name or "").casefold()) for p in others)
    return f"{name} ({sub})" if shared else name


ada, bob = Named("u-1", name="ada"), Named("u-2", name="bob")
print("## Equality\n")
print(f"- equal with and without a name: {ada == Named('u-1')}; one hash: {hash(ada) == hash(Named('u-1'))}")
print(f"- `frozenset([named, bare])` keeps: {[p.name for p in frozenset([ada, Named('u-1')])]}")
print(f"- `frozenset([bare, named])` keeps: {[p.name for p in frozenset([Named('u-1'), ada])]}")
print(f"- repr: `{ada!r}`")

print("\n## The live keys of a caller\n")
caller = Authority.of(Principal("u-1"))
with_scope = Authority.of(Principal("u-1", scopes=frozenset({"files:read"})))
print(f"- the owner key moves with a scope: {owner_key(caller) != owner_key(with_scope)}")
print(f"- the id of a kept answer moves with a scope: {request_id_of(caller, 'k') != request_id_of(with_scope, 'k')}")

print("\n## A pickle made before the field\n")
restored = object.__new__(Named)
restored.__setstate__(Principal("u-1").__getstate__())
try:
    print(f"- its name: {restored.name}")
except AttributeError as gone:
    print(f"- reading its name raises AttributeError: {gone}")

print("\n## What the function prints\n")
twin = Named("u-9", name="Ada")
idle = Named("ada")
odd = Named("u-1", name="lovelace")
cases = {
    "a name, alone": (ada, [ada]),
    "a name, beside another name": (ada, [ada, bob]),
    "no name": (Named("u-3"), [ada, Named("u-3")]),
    "two of one name, the first": (ada, [ada, twin]),
    "two of one name, the second": (twin, [ada, twin]),
    "a name that is another's id": (ada, [ada, idle]),
    "the id that is another's name": (idle, [ada, idle]),
    "a name equal to its own id": (Named("ada", name="ada"), [Named("ada", name="ada")]),
    "an id whose principal is among them": ("u-1", [ada, bob]),
    "an id nobody carries": ("u-7", [ada, bob]),
    "a bare principal whose named twin is among them": (Named("u-1"), [ada]),
    "an id with two names among them": ("u-1", [ada, odd]),
    "nobody among them": (ada, []),
    "the system": (Named("system", "system"), []),
}
for what, (who, among) in cases.items():
    print(f"- {what}: `{printed_name(who, among)}`")
