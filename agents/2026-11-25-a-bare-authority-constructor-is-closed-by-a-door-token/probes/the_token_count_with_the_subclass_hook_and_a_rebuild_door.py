"""What the counting pin of decision 10 reads once the amendment's ``__init_subclass__`` and a private rebuild door exist.

Usage, from the repository root: ``uv run --no-project --python <3.11|3.12|3.13> python
agents/<this work directory>/probes/the_token_count_with_the_subclass_hook_and_a_rebuild_door.py src/vfs/authority.py``.
The door token of decisions 1 to 4 is applied by ``door_token_applied.py``. The probe then adds a docstring-bearing
``__init_subclass__`` that raises ``TypeError`` naming the doors, an empty ``_REBUILD_DOORS``, and loads the result
twice: once as this unit builds it, and once with a stand-in private rebuild door listed in ``_REBUILD_DOORS``. For
each it prints the count of ``\\b_DOOR\\b`` in the source, the count of ``_DOOR`` name tokens, the expected
``len(_DOORS) + len(_REBUILD_DOORS) + 2``, the per-door count, and what a subclass, the doors, a ``replace`` and the
round trips give.
"""

from __future__ import annotations

import copy
import dataclasses
import inspect
import io
import pickle
import re
import sys
import tokenize

from door_token_applied import applied, load

HOOK_ANCHOR = "    def __post_init__(self, door: object) -> None:\n"
HOOK = (
    "    def __init_subclass__(cls, **kwargs: object) -> None:\n"
    '        """Refuse every subclass, so no override of the check can build an authority without the token."""\n'
    "        msg = f\"Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}\"\n"
    "        raise TypeError(msg)\n\n"
)
TUPLE_ANCHOR = '"Authority.anonymous")\n'
REBUILD_EMPTY = TUPLE_ANCHOR + "_REBUILD_DOORS: Final[tuple[str, ...]] = ()\n"
REBUILD_ONE = TUPLE_ANCHOR + '_REBUILD_DOORS: Final[tuple[str, ...]] = ("_authority_from_stored",)\n'
STAND_IN = '''

def _authority_from_stored(record: dict[str, object]) -> Authority:
    """Stand-in for a rebuild door: the decoded stored record whole, never a provenance on its own."""
    return Authority(
        subjects=frozenset(Principal(s) for s in record["subjects"]),
        actor=Principal(record["actor"]),
        provenance=record["provenance"],
        door=_DOOR,
    )
'''


def build(with_rebuild_door: bool) -> str:
    text = applied(sys.argv[1])
    assert HOOK_ANCHOR in text and TUPLE_ANCHOR in text
    text = text.replace(HOOK_ANCHOR, HOOK + HOOK_ANCHOR)
    text = text.replace(TUPLE_ANCHOR, REBUILD_ONE if with_rebuild_door else REBUILD_EMPTY)
    return text + STAND_IN if with_rebuild_door else text


def name_tokens(text: str) -> int:
    return sum(
        1
        for t in tokenize.generate_tokens(io.StringIO(text).readline)
        if t.type == tokenize.NAME and t.string == "_DOOR"
    )


def resolve(m, entry: str):
    return getattr(m.Authority, entry.split(".", 1)[1]) if entry.startswith("Authority.") else getattr(m, entry)


print(f"python {sys.version.split()[0]}")
for label, with_rebuild in (("as this unit builds it", False), ("with a stand-in rebuild door", True)):
    text = build(with_rebuild)
    m = load(text, f"probe_{int(with_rebuild)}")
    A, P = m.Authority, m.Principal
    expected = len(m._DOORS) + len(m._REBUILD_DOORS) + 2
    regex = len(re.findall(r"\b_DOOR\b", text))
    per_door = [inspect.getsource(resolve(m, e)).count("door=_DOOR") for e in m._DOORS + m._REBUILD_DOORS]
    print(f"[{label}] regex={regex} name_tokens={name_tokens(text)} expected={expected} per_door={per_door}")
    for sub_label, define in (
        ("plain subclass", lambda: type("Sub", (A,), {"__slots__": ()})),
        ("dataclass subclass", lambda: dataclasses.dataclass(frozen=True, slots=True)(type("Sub", (A,), {}))),
    ):
        try:
            define()
            print(f"  {sub_label:20} DEFINED")
        except TypeError as exc:
            print(f"  {sub_label:20} REFUSED names_every_door={all(d in str(exc) for d in m._DOORS)}")
    public_classmethods = sorted(
        n for n, v in vars(A).items() if isinstance(v, classmethod) and not n.startswith("_")
    )
    print(f"  public classmethods: {public_classmethods}")
    try:
        dataclasses.replace(A.of(P("alice")))
        print("  replace BUILT")
    except TypeError as exc:
        print(f"  replace REFUSED names_every_door={all(d in str(exc) for d in m._DOORS)}")
    values = [A.of(P("alice")), A.on_behalf_of({P("alice")}, actor=P("alice")), A.system(), A.anonymous()]
    if with_rebuild:
        values.append(m._authority_from_stored({"subjects": ["alice"], "actor": "alice", "provenance": "edge"}))
    trips = sum(
        1
        for v in values
        for x in [copy.copy(v), copy.deepcopy(v)]
        + [pickle.loads(pickle.dumps(v, p)) for p in range(pickle.HIGHEST_PROTOCOL + 1)]
        if x == v and type(x) is A
    )
    print(f"  doors build: {len(values)}; equal round trips: {trips} of {len(values) * (pickle.HIGHEST_PROTOCOL + 3)}")
